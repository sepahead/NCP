//! Zenoh binding benchmark harness in Rust.
//!
//! Commands:
//!   ncp2-server SERVICE LISTEN_ENDPOINT
//!   ncp2-client CALLS WARMUP SPIKES SERVICE CONNECT_ENDPOINT
//!   raw-server LISTEN_ENDPOINT               (respects BENCH_SHA256=1)
//!   raw-client CALLS WARMUP SPIKES CONNECT_ENDPOINT (respects BENCH_SHA256=1)

use ncp::{declined, events, AppError, Array, Client, Contract, Handler, Invalid, Owner, Reply, Request};
use ncp_zenoh::{ServeOptions, Server, ZenohChannel};
use serde_json::json;
use sha2::{Digest, Sha256};
use std::collections::HashMap;
use std::io::{Read, Write};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};
use zenoh::{Config, Session, Wait};

const CONTRACT: &[u8] = br#"{"ncp_contract":1,"application":"echo","version":"1","operations":{"echo":{},"fail":{},"spikes":{}},"streams":{}}"#;
const RAW_KEY: &str = "bench/echo";

fn sealed() -> bool {
    std::env::var("BENCH_SHA256").as_deref() == Ok("1")
}

fn spikes_arrays(n: usize) -> (Array, Array) {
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

fn spikes_bytes(n: usize) -> Vec<u8> {
    let mut state = 0x2545_f491_4f6c_dd1d_u64;
    let mut out = Vec::with_capacity(12 * n);
    let mut times = Vec::with_capacity(8 * n);
    for _ in 0..n {
        state = state
            .wrapping_mul(6_364_136_223_846_793_005)
            .wrapping_add(1_442_695_040_888_963_407);
        out.extend_from_slice(&(((state >> 33) % 1000 + 1) as u32).to_le_bytes());
        times.extend_from_slice(&((((state >> 20) % 100) as f64 / 10.0 + 0.1)).to_le_bytes());
    }
    out.extend_from_slice(&times);
    out
}

fn peer_config(listen: Option<&str>, connect: Option<&str>) -> Config {
    let mut cfg = Config::default();
    cfg.insert_json5("mode", r#""peer""#).unwrap();
    cfg.insert_json5("scouting/multicast/enabled", "false")
        .unwrap();
    if let Some(ep) = listen {
        cfg.insert_json5("listen/endpoints", &format!(r#"["{ep}"]"#))
            .unwrap();
    }
    if let Some(ep) = connect {
        cfg.insert_json5("connect/endpoints", &format!(r#"["{ep}"]"#))
            .unwrap();
    }
    cfg
}

fn wait_for_peer(session: &Session) {
    let deadline = Instant::now() + Duration::from_secs(10);
    while Instant::now() < deadline {
        if session.info().peers_zid().wait().next().is_some() {
            return;
        }
        std::thread::sleep(Duration::from_millis(10));
    }
    panic!("timed out waiting for Zenoh peer");
}

struct SpikesHandler {
    cache: Arc<Mutex<HashMap<usize, (Array, Array)>>>,
}

impl Handler for SpikesHandler {
    fn validate(&mut self, request: &Request<'_>) -> Result<(), Invalid> {
        if request.op == "spikes" && request.body["n"].as_u64().is_none_or(|n| n > 1 << 22) {
            return Err(declined("n must be an integer from 0 to 2^22"));
        }
        Ok(())
    }

    fn execute(&mut self, request: &Request<'_>) -> Result<Reply, AppError> {
        match request.op {
            "spikes" => {
                let n = request.body["n"].as_u64().unwrap_or(0) as usize;
                if n == 0 {
                    return Ok(json!({"count": 13}).into());
                }
                let (senders, times) = {
                    let mut guard = self.cache.lock().unwrap();
                    guard.entry(n).or_insert_with(|| spikes_arrays(n)).clone()
                };
                let body = json!({"senders": senders.reference(0), "times": times.reference(1)});
                Ok(Reply {
                    body,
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

fn report(mut times: Vec<f64>, warmup: usize, spikes: usize, is_sealed: bool) {
    times.sort_by(f64::total_cmp);
    let pick = |q: f64| times[((times.len() - 1) as f64 * q).round() as usize];
    let mean = times.iter().sum::<f64>() / times.len() as f64;
    let quantiles: Vec<f64> = (0..=100).map(|i| pick(i as f64 / 100.0)).collect();
    let mut obj = json!({
        "calls": times.len(),
        "warmup": warmup,
        "spikes": spikes,
        "median_us": pick(0.5),
        "p05_us": pick(0.05),
        "p95_us": pick(0.95),
        "p99_us": pick(0.99),
        "mean_us": mean,
        "min_us": times[0],
        "max_us": *times.last().unwrap(),
        "quantiles_us": quantiles,
    });
    if is_sealed {
        obj["integrity"] = json!("SHA-256 at both ends");
    }
    println!("{obj}");
}

fn ncp2_server(service: &str, listen: &str) {
    let contract = Contract::from_bytes(CONTRACT.to_vec()).expect("contract");
    let session = zenoh::open(peer_config(Some(listen), None))
        .wait()
        .expect("open zenoh");
    let cache: Arc<Mutex<HashMap<usize, (Array, Array)>>> = Arc::new(Mutex::new(HashMap::new()));
    let make_owner = {
        let cache = cache.clone();
        move || {
            Owner::new(
                contract.clone(),
                SpikesHandler {
                    cache: cache.clone(),
                },
            )
            .with_max_bound(ncp::MAX_BOUND)
            .with_observer(Arc::new(events::Silent))
        }
    };
    let server = Server::declare(&session, service, make_owner, ServeOptions::default())
        .expect("declare server");
    println!("ready {listen}");
    std::io::stdout().flush().unwrap();
    let _ = std::io::stdin().read_to_end(&mut Vec::new());
    server.stop(Duration::ZERO);
    session.close().wait().unwrap();
}

fn ncp2_client(calls: usize, warmup: usize, spikes: usize, service: &str, connect: &str) {
    let contract = Contract::from_bytes(CONTRACT.to_vec()).expect("contract");
    let session = zenoh::open(peer_config(None, Some(connect)))
        .wait()
        .expect("open zenoh");
    wait_for_peer(&session);
    let channel = ZenohChannel::new(&session, service)
        .expect("channel")
        .with_timeout(Duration::from_secs(10));
    let bound = (spikes * 12 + 65_536)
        .next_power_of_two()
        .clamp(ncp::DEFAULT_BOUND, ncp::MAX_BOUND);
    let mut client = Client::new(channel, &contract).with_bound(bound);
    client.open().expect("open");
    let mut times = Vec::with_capacity(calls);
    for index in 0..warmup + calls {
        let started = Instant::now();
        let reply = client
            .call("spikes", json!({"step": index, "n": spikes}), &[])
            .expect("call");
        if spikes == 0 {
            assert_eq!(reply.message["body"]["count"], 13);
        } else {
            assert_eq!(reply.array_bytes(0).map(<[u8]>::len), Some(spikes * 4));
            assert_eq!(reply.array_bytes(1).map(<[u8]>::len), Some(spikes * 8));
        }
        if index >= warmup {
            times.push(started.elapsed().as_secs_f64() * 1e6);
        }
    }
    client.close().expect("close");
    drop(client);
    session.close().wait().unwrap();
    report(times, warmup, spikes, true);
}

fn raw_server(listen: &str) {
    let is_sealed = sealed();
    let session = zenoh::open(peer_config(Some(listen), None))
        .wait()
        .expect("open zenoh");
    let cache: Arc<Mutex<HashMap<usize, Vec<u8>>>> = Arc::new(Mutex::new(HashMap::new()));
    let queryable = session
        .declare_queryable(RAW_KEY)
        .callback(move |query| {
            let payload = query.payload().expect("payload").to_bytes();
            let body: &[u8] = if is_sealed {
                assert!(payload.len() >= 32);
                let (b, d) = payload.split_at(payload.len() - 32);
                let got: [u8; 32] = Sha256::digest(b).into();
                assert_eq!(got.as_slice(), d, "digest mismatch");
                b
            } else {
                &payload
            };
            let n = u64::from_le_bytes(body[8..16].try_into().unwrap()) as usize;
            let mut guard = cache.lock().unwrap();
            let data = guard.entry(n).or_insert_with(|| spikes_bytes(n));
            let mut out = Vec::with_capacity(16 + data.len() + if is_sealed { 32 } else { 0 });
            out.extend_from_slice(&body[..16]);
            out.extend_from_slice(data);
            if is_sealed {
                let d: [u8; 32] = Sha256::digest(&out).into();
                out.extend_from_slice(&d);
            }
            query.reply(RAW_KEY, out).wait().expect("reply");
        })
        .wait()
        .expect("queryable");
    println!("ready {listen}");
    std::io::stdout().flush().unwrap();
    let _ = std::io::stdin().read_to_end(&mut Vec::new());
    queryable.undeclare().wait().unwrap();
    session.close().wait().unwrap();
}

fn raw_client(calls: usize, warmup: usize, spikes: usize, connect: &str) {
    let is_sealed = sealed();
    let session = zenoh::open(peer_config(None, Some(connect)))
        .wait()
        .expect("open zenoh");
    wait_for_peer(&session);
    let querier = session
        .declare_querier(RAW_KEY)
        .timeout(Duration::from_secs(10))
        .wait()
        .expect("querier");
    let mut times = Vec::with_capacity(calls);
    for index in 0..warmup + calls {
        let started = Instant::now();
        let mut req = Vec::with_capacity(if is_sealed { 48 } else { 16 });
        req.extend_from_slice(&(index as u64).to_le_bytes());
        req.extend_from_slice(&(spikes as u64).to_le_bytes());
        if is_sealed {
            let d: [u8; 32] = Sha256::digest(&req).into();
            req.extend_from_slice(&d);
        }
        let replies = querier.get().payload(req.as_slice()).wait().expect("get");
        let reply = replies.recv().expect("recv");
        let payload = reply.result().expect("ok reply").payload().to_bytes();
        let body: &[u8] = if is_sealed {
            assert!(payload.len() >= 32);
            let (b, d) = payload.split_at(payload.len() - 32);
            let got: [u8; 32] = Sha256::digest(b).into();
            assert_eq!(got.as_slice(), d, "digest mismatch");
            b
        } else {
            &payload
        };
        assert_eq!(body.len(), 16 + 12 * spikes);
        assert_eq!(&body[..16], &req[..16]);
        if index >= warmup {
            times.push(started.elapsed().as_secs_f64() * 1e6);
        }
    }
    querier.undeclare().wait().unwrap();
    session.close().wait().unwrap();
    report(times, warmup, spikes, is_sealed);
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    match args[1].as_str() {
        "ncp2-server" => ncp2_server(&args[2], &args[3]),
        "ncp2-client" => ncp2_client(
            args[2].parse().unwrap(),
            args[3].parse().unwrap(),
            args[4].parse().unwrap(),
            &args[5],
            &args[6],
        ),
        "raw-server" => raw_server(&args[2]),
        "raw-client" => raw_client(
            args[2].parse().unwrap(),
            args[3].parse().unwrap(),
            args[4].parse().unwrap(),
            &args[5],
        ),
        other => panic!("unknown command: {other}"),
    }
}
