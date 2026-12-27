//! One Rust NCP owner per CPython process, with direct in-process calls to PyNEST.
//! CPython owns interpreter startup and finalization (including PyNEST's MPI exit hook).
#[cfg(not(any(test, extension_module)))]
compile_error!("build with PYO3_BUILD_EXTENSION_MODULE=1 to load in CPython");

use ncp::{declined, AppError, Array, Contract, Handler, Invalid, Owner, Reply, Request};
use pyo3::exceptions::PyRuntimeError;
use pyo3::prelude::*;
use pyo3::types::PyBytes;
use serde_json::{json, Value};
use std::io::{self, Write};
use std::sync::atomic::{AtomicBool, Ordering};

const LIMIT: u32 = 100;
const CONTRACT: &[u8] = include_bytes!("../contract.json");

// The Python launcher saves a private pipe before redirecting C and Python stdout.
struct Output<'py>(Bound<'py, PyAny>);

impl Write for Output<'_> {
    fn write(&mut self, data: &[u8]) -> io::Result<usize> {
        let bytes = PyBytes::new(self.0.py(), data);
        self.0
            .call_method1("write", (bytes,))
            .and_then(|n| n.extract())
            .map_err(io::Error::other)
    }

    fn flush(&mut self) -> io::Result<()> {
        self.0
            .call_method0("flush")
            .map(drop)
            .map_err(io::Error::other)
    }
}

// Bound handles stay on the interpreter thread. No Send/Sync wrapper and no kernel pool.
struct Devices<'py> {
    recorder: Bound<'py, PyAny>,
    meter: Bound<'py, PyAny>,
}

enum State<'py> {
    New,
    Ready(Devices<'py>, u32),
    Done,
}

struct Simulation<'py> {
    setup: Bound<'py, PyAny>,
    nest: Bound<'py, PyAny>,
    config: Value,
    state: State<'py>,
}

fn columns(device: &Bound<'_, PyAny>, field: &str) -> Result<[Array; 3], AppError> {
    let events = device.call_method1("get", ("events",))?;
    let list = |key: &str| events.get_item(key)?.call_method0("tolist");
    let cells = list("senders")?.extract::<Vec<u32>>()?;
    let steps = list("times")?.extract::<Vec<i64>>()?;
    let values = list(field)?.extract::<Vec<f64>>()?;
    if cells.len() != steps.len()
        || cells.len() != values.len()
        || !values.iter().all(|v| v.is_finite())
    {
        return Err("invalid device columns".into());
    }
    Ok([
        Array::from_u32(&cells),
        Array::from_i64(&steps),
        Array::from_f64(&values),
    ])
}

impl Simulation<'_> {
    fn mark(&self, req: &Request<'_>, phase: &str, tick: u32) -> PyResult<()> {
        self.setup.call_method1(
            "mark",
            (phase, tick, req.session, req.nonce, req.seq, req.identity),
        )?;
        Ok(())
    }
}

fn validate_body(
    config: &Value,
    nonce: &str,
    op: &str,
    body: &Value,
    next: Option<(&str, u32)>,
) -> Result<(), Invalid> {
    // Check syntax and this process's fixed assignment before its mutable state.
    let tick = match op {
        "prepare" if body == &json!({"opening":nonce, "config":config}) => 0,
        "step" | "finish"
            if body["opening"] == nonce
                && body["model"] == config["model"]
                && body.as_object().is_some_and(|m| m.len() == 3) =>
        {
            body["tick"]
                .as_u64()
                .and_then(|n| u32::try_from(n).ok())
                .filter(|&n| if op == "step" { n < LIMIT } else { n == LIMIT })
                .ok_or_else(|| declined("invalid tick"))?
        }
        _ => return Err(declined("expected fixed configuration and opening")),
    };
    if next != Some((op, tick)) {
        return Err(ncp::conflict(
            "nest.phase",
            "operation or tick out of order",
        ));
    }
    Ok(())
}

impl Handler for Simulation<'_> {
    fn validate(&mut self, req: &Request<'_>) -> Result<(), Invalid> {
        if !req.decoded.arrays.is_empty() {
            return Err(declined("no input arrays"));
        }
        let next = match self.state {
            State::New => Some(("prepare", 0)),
            State::Ready(_, LIMIT) => Some(("finish", LIMIT)),
            State::Ready(_, tick) => Some(("step", tick)),
            State::Done => None,
        };
        validate_body(&self.config, req.nonce, req.op, req.body, next)
    }

    fn execute(&mut self, req: &Request<'_>) -> Result<Reply, AppError> {
        // Any error after entry ends the session. There is no reset or resumed execution.
        let old = std::mem::replace(&mut self.state, State::Done);
        let (devices, tick) = match (old, req.op) {
            (State::New, "prepare") => {
                let (recorder, meter) = self.setup.call_method0("build")?.extract()?;
                self.state = State::Ready(Devices { recorder, meter }, 0);
                return Ok(req.body.clone().into());
            }
            (State::Ready(_, LIMIT), "finish") => return Ok(req.body.clone().into()),
            (State::Ready(devices, tick), "step") if tick < LIMIT => (devices, tick),
            _ => return Err("invalid execution state".into()),
        };
        self.mark(req, "start", tick)?;
        self.nest.call_method1("Simulate", (1.0,))?;
        self.mark(req, "return", tick)?;
        let spikes = columns(&devices.recorder, "offsets")?;
        let voltage = columns(&devices.meter, "V_m")?;
        let count: u64 = self
            .nest
            .call_method1("GetKernelStatus", ("local_spike_counter",))?
            .extract()?;
        if spikes[0].shape != [count] {
            return Err("spike counter mismatch".into());
        }
        let arrays = spikes.into_iter().chain(voltage).collect::<Vec<_>>();
        let mut body = req.body.clone();
        for (i, name) in [
            "senders",
            "steps",
            "offsets",
            "vm_senders",
            "vm_steps",
            "vm_values",
        ]
        .iter()
        .enumerate()
        {
            body[*name] = arrays[i].reference(i);
        }
        devices.recorder.setattr("n_events", 0)?;
        devices.meter.setattr("n_events", 0)?;
        self.state = State::Ready(devices, tick + 1);
        Ok(Reply { body, arrays })
    }
}

#[pyfunction]
fn serve<'py>(
    py: Python<'py>,
    setup: Bound<'py, PyAny>,
    output: Bound<'py, PyAny>,
) -> PyResult<()> {
    // NEST has one kernel per process. A failed first owner must not authorize a second one.
    static CLAIMED: AtomicBool = AtomicBool::new(false);
    let threading = py.import("threading")?;
    if !threading
        .call_method0("current_thread")?
        .is(&threading.call_method0("main_thread")?)
        || CLAIMED.swap(true, Ordering::AcqRel)
    {
        return Err(PyRuntimeError::new_err("one main-thread owner per process"));
    }
    let contract = Contract::from_bytes(CONTRACT.to_vec())
        .map_err(|e| PyRuntimeError::new_err(e.to_string()))?;
    let config = serde_json::from_str(&setup.getattr("config_json")?.extract::<String>()?)
        .map_err(|e| PyRuntimeError::new_err(e.to_string()))?;
    let handler = Simulation {
        nest: py.import("nest")?.into_any(),
        setup,
        config,
        state: State::New,
    };
    let mut channel = ncp::StreamChannel::new(io::stdin().lock(), Output(output)).local();
    let reason = ncp::serve(&mut Owner::new(contract, handler), &mut channel)?;
    if reason != "closed" {
        return Err(PyRuntimeError::new_err(format!("owner ended: {reason}")));
    }
    Ok(())
}

#[pymodule]
fn nest_owner(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(serve, module)?)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn distinguishes_invalid_data_from_stale_or_future_ticks() {
        let config = json!({"model":"precise"});
        let check = |tick: Value| {
            let body = json!({"opening":"a", "model":"precise", "tick":tick});
            validate_body(&config, "a", "step", &body, Some(("step", 1)))
        };
        assert!(check(json!(1)).is_ok());
        for tick in [json!(0), json!(2)] {
            assert!(
                matches!(check(tick), Err(Invalid::Declined(d)) if d.code == ncp::DeclineCode::Conflict)
            );
        }
        for tick in [json!(true), json!(1.0), json!(-1), json!(LIMIT)] {
            assert!(
                matches!(check(tick), Err(Invalid::Declined(d)) if d.code == ncp::DeclineCode::BodyInvalid)
            );
        }
    }

    #[test]
    fn a_fresh_owner_does_not_resume_an_old_opening() {
        let config = json!({"model":"precise"});
        let body = json!({"opening":"a", "model":"precise", "tick":0});
        for next in [None, Some(("prepare", 0)), Some(("step", 0))] {
            assert!(validate_body(&config, "b", "step", &body, next).is_err());
        }
    }
}
