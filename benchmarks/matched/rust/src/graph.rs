//! Local, ordered topology callbacks. Hex values here are fixture identities.
use super::{Fixture, Result};
use ncp::topology::{Failure, Owner, Port, Receipt, Route, Stamp, Topology};
use serde_json::Value;
use std::sync::Arc;

fn port() -> Port {
    Port {
        network: "vision".into(),
        population: "retina".into(),
        neuron: Some(7),
    }
}

fn identity(value: u64) -> Arc<str> {
    format!("{value:064x}").into()
}

fn kernel(i: u64, seed: u64) -> Owner {
    Owner::new(format!("k{i}"), move |stamp, inputs| {
        if !inputs.is_empty() {
            return Err(Failure::Invalid);
        }
        let count = seed + stamp.tick + i;
        Ok(Receipt {
            stamp: stamp.clone(),
            identity: identity(count),
            counts: [(port(), count as u32)].into(),
        })
    })
}

fn expected(run: &Arc<str>, t: u64, name: &str) -> Stamp {
    Stamp {
        run: run.clone(),
        tick: t,
        tick_us: 1000,
        owner: name.into(),
        lag_us: 0,
    }
}

fn world(j: u64, seed: u64, routes: Vec<Route>, run: Arc<str>) -> Owner {
    Owner::new(format!("w{j}"), move |stamp, inputs| {
        if inputs.len() != routes.len() {
            return Err(Failure::Invalid);
        }
        let mut value = j;
        for (i, (item, route)) in inputs.iter().zip(&routes).enumerate() {
            let count = seed + stamp.tick + i as u64;
            if item.route.as_ref() != route
                || item.identity != identity(count)
                || u64::from(item.count) != count
                || item.source != expected(&run, stamp.tick, &route.kernel)
            {
                return Err(Failure::Invalid);
            }
            value += (1 + i as u64) * u64::from(item.count);
        }
        Ok(Receipt {
            stamp: stamp.clone(),
            identity: identity(value),
            counts: Default::default(),
        })
    })
}

pub(super) fn run(fixture: &mut Fixture, job: &Value) -> Result<Value> {
    let n = job["inputs"].as_u64().ok_or("inputs")?;
    let m = job["outputs"].as_u64().ok_or("outputs")?;
    let s = job["seed"].as_u64().ok_or("seed")?;
    if job["layer"] == "direct" {
        return fixture.measure(|req| {
            let t = req[0].as_u64().ok_or("tick")?;
            let counts: Vec<_> = (0..n).map(|i| s + t + i).collect();
            let mut values = vec![Value::from(t)];
            values.extend(counts.iter().copied().map(Value::from));
            values.extend((0..m).map(|j| {
                Value::from(
                    j + counts
                        .iter()
                        .enumerate()
                        .map(|(i, x)| (i as u64 + 1) * x)
                        .sum::<u64>(),
                )
            }));
            Ok(Value::Array(values))
        });
    }
    let run: Arc<str> = format!("trial-{s}").into();
    let kernels = (0..n).map(|i| kernel(i, s)).collect();
    let names: Vec<_> = (0..n)
        .map(|i| format!("k{i}"))
        .chain((0..m).map(|j| format!("w{j}")))
        .collect();
    let mut edges = Vec::new();
    let mut worlds = Vec::new();
    for j in 0..m {
        let row: Vec<_> = (0..n)
            .map(|i| Route {
                kernel: format!("k{i}"),
                port: port(),
                world: format!("w{j}"),
                part: "arm".into(),
            })
            .collect();
        edges.extend_from_slice(&row);
        worlds.push(world(j, s, row, run.clone()));
    }
    let workers = job["layer"].as_str().ok_or("worker count")?.parse()?;
    let mut graph = Topology::new(run.clone(), 1000, edges, kernels, worlds, workers)?;
    fixture.measure(|req| {
        let t = req[0].as_u64().ok_or("tick")?;
        let report = graph.step(t)?;
        if !report.complete() || report.outcomes.len() != names.len() {
            return Err("incomplete topology tick".into());
        }
        let mut values = vec![Value::from(t)];
        for (i, (outcome, name)) in report.outcomes.iter().zip(&names).enumerate() {
            let stamp = expected(&run, t, name);
            let receipt = outcome
                .result
                .as_ref()
                .and_then(|r| r.as_ref().ok())
                .ok_or("missing receipt")?;
            let counts = if i < n as usize {
                [(port(), (s + t + i as u64) as u32)].into()
            } else {
                Default::default()
            };
            if outcome.stamp != stamp || receipt.stamp != stamp || receipt.counts != counts {
                return Err("receipt mismatch".into());
            }
            values.push(Value::from(u64::from_str_radix(&receipt.identity, 16)?));
        }
        Ok(Value::Array(values))
    })
}
