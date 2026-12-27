//! Full NCP exchange. Use the same contract, generator, timed operation and
//! nearest-rank-index rounding as rust/examples/{echo_owner,bench_client}.rs.

use ncp::{declined, AppError, Array, Client, Contract, Handler, Invalid, Owner, Reply, Request};
use ncp_iceoryx2::{connect, Server};
use serde_json::json;
use std::time::{Duration, Instant};

const CONTRACT: &[u8] = br#"{"ncp_contract":1,"application":"echo","version":"1","operations":{"echo":{},"fail":{},"spikes":{}},"streams":{}}"#;
const CAPACITY: usize = 2 << 20;
const LIMIT: Duration = Duration::from_secs(10);
const SIZES: [usize; 4] = [0, 127, 1788, 87381];

fn spikes(n: usize) -> (Array, Array) {
    let mut state = 0x2545_f491_4f6c_dd1d_u64;
    let (mut senders, mut times) = (Vec::with_capacity(n), Vec::with_capacity(n));
    for _ in 0..n {
        state = state
            .wrapping_mul(6_364_136_223_846_793_005)
            .wrapping_add(1_442_695_040_888_963_407);
        senders.push(((state >> 33) % 1000 + 1) as u32);
        times.push(((state >> 20) % 100) as f64 / 10.0 + 0.1);
    }
    (Array::from_u32(&senders), Array::from_f64(&times))
}

#[derive(Default)]
struct Echo(std::collections::HashMap<usize, (Array, Array)>);

impl Handler for Echo {
    fn validate(&mut self, request: &Request<'_>) -> Result<(), Invalid> {
        if request.op == "spikes"
            && !request.body["n"]
                .as_u64()
                .is_some_and(|n| SIZES.contains(&(n as usize)))
        {
            return Err(declined("use one of the four benchmark sizes"));
        }
        if request.op == "echo" && request.body["invalid"] == true {
            return Err(declined("invalid requested"));
        }
        Ok(())
    }

    fn execute(&mut self, request: &Request<'_>) -> Result<Reply, AppError> {
        match request.op {
            "fail" => Err("requested failure".into()),
            "spikes" => {
                let n = request.body["n"].as_u64().unwrap_or(0) as usize;
                if n == 0 {
                    return Ok(json!({"count":13}).into());
                }
                let (senders, times) = self.0.entry(n).or_insert_with(|| spikes(n)).clone();
                Ok(Reply {
                    body: json!({"senders": senders.reference(0), "times": times.reference(1)}),
                    arrays: vec![senders, times],
                })
            }
            _ => Ok(Reply {
                body: request.body.clone(),
                arrays: request.owned_arrays(),
            }),
        }
    }
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let args: Vec<_> = std::env::args().skip(1).collect();
    let contract = Contract::from_bytes(CONTRACT.to_vec())?;
    match args.as_slice() {
        [mode, name] if mode == "iox2-server" => {
            let server = Server::bind(name, CAPACITY, LIMIT)?;
            println!("ready {name}");
            server.serve_one(Owner::new(contract, Echo::default()).with_max_bound(CAPACITY))?;
        }
        [mode, calls, warmup, size, name] if mode == "iox2-client" => {
            let (calls, warmup, n) = (
                calls.parse::<usize>()?,
                warmup.parse::<usize>()?,
                size.parse::<usize>()?,
            );
            if calls == 0 || warmup.saturating_add(calls) > 10_000_000 || !SIZES.contains(&n) {
                return Err("invalid plan".into());
            }
            let bound = (12 * n + ncp::HANDSHAKE_BOUND)
                .next_power_of_two()
                .max(ncp::DEFAULT_BOUND);
            let mut client =
                Client::new(connect(name, CAPACITY, LIMIT)?, &contract).with_bound(bound);
            client.open()?;
            let mut times = Vec::with_capacity(calls);
            for step in 0..calls + warmup {
                let start = Instant::now();
                let reply = client.call("spikes", json!({"step":step,"n":n}), &[])?;
                let valid = if n == 0 {
                    reply.message["body"]["count"] == 13
                } else {
                    reply.array_bytes(0).map(<[u8]>::len) == Some(4 * n)
                        && reply.array_bytes(1).map(<[u8]>::len) == Some(8 * n)
                };
                if step >= warmup {
                    times.push(start.elapsed().as_secs_f64() * 1e6);
                }
                if !valid {
                    return Err("invalid response".into());
                }
            }
            client.close()?;
            times.sort_by(f64::total_cmp);
            let pick = |q: f64| times[((times.len() - 1) as f64 * q).round() as usize];
            let quantiles: Vec<_> = (0..=100).map(|i| pick(f64::from(i) / 100.0)).collect();
            println!(
                "{}",
                json!({"calls":calls, "warmup":warmup, "spikes":n, "keep_every":1, "kept":calls,
                "median_us":pick(0.5),"p05_us":pick(0.05),"p95_us":pick(0.95),"p99_us":pick(0.99),
                "mean_us": times.iter().sum::<f64>() / calls as f64,"min_us":times[0],"max_us":times[calls-1],"quantiles_us":quantiles,
                "stack":"NCP 2 over iceoryx2 0.11.0, SHA-256 at both ends"})
            );
        }
        _ => {
            return Err(
                "usage: exchange iox2-server NAME | iox2-client CALLS WARMUP SPIKES NAME".into(),
            )
        }
    }
    Ok(())
}
