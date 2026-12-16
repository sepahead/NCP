//! The Rust programs of multi-agent protocol 2 (see ../../PROTOCOL-2.md), for revision 7 SDKs.
//!
//! multi2 owner WAIT_US                  NCP 2 echo owner on standard input and output; each echo
//!                                       first waits WAIT_US microseconds (a sleep)
//! multi2 raw-owner WAIT_US              the same without a protocol: a 4-byte little-endian length,
//!                                       then that many bytes, sent back after the wait
//! multi2 fanout N ROUNDS WARMUP MODE WAIT_US
//!                                       part F: one host, N owners (this binary)
//! multi2 world-owner PATH N             part R Rust Rounds owner (ncp::Rounds on Unix socket PATH)
//! multi2 agents N ROUNDS WARMUP PATH MODE
//!                                       part R: N agent threads on the world owner at PATH;
//!                                       MODE is rounds, rust-rounds, or arrival
//! multi2 spikes PATH SPIKES CALLS WARMUP
//!                                       part M: one session on the rank-0 owner at PATH
//!
//! Each run prints one JSON line. Times are in microseconds; a run fails on any wrong response.
use ncp::{
    rounds::{self, RoundRecord, Rounds},
    AppError, Client, Contract, Handler, Invalid, Limits, Owner, Reply, Request,
};
use serde_json::{json, Map, Value};
use sha2::{Digest, Sha256};
use std::collections::HashMap;
use std::io::{BufReader, Read, Write};
use std::process::{Child, ChildStdin, ChildStdout, Command, Stdio};
use std::sync::atomic::{AtomicBool, AtomicUsize, Ordering};
use std::sync::{Arc, Barrier, Mutex};
use std::time::{Duration, Instant};

const ECHO: &[u8] =
    br#"{"ncp_contract":1,"application":"echo","version":"1","operations":{"echo":{}},"streams":{}}"#;
const WORLD: &[u8] =
    br#"{"ncp_contract":1,"application":"world","version":"1","operations":{"act":{}},"streams":{}}"#;
const SPIKES: &[u8] = br#"{"ncp_contract":1,"application":"spikes","version":"1","operations":{"spikes":{}},"streams":{}}"#;
const SPIKE_BOUND: usize = 4 << 20;
/// The threads of the `split` mode of part F: half of the 16 cores of the benchmark computer,
/// leaving the other half to the owners.
const SPLIT_THREADS: usize = 8;

fn contract(bytes: &[u8]) -> Contract {
    Contract::from_bytes(bytes.to_vec()).expect("contract")
}

/// Order statistics of a sample, as the other benchmarks of this repository compute them.
fn summary(mut times: Vec<f64>) -> Value {
    times.sort_by(f64::total_cmp);
    let pick = |q: f64| times[((times.len() - 1) as f64 * q).round() as usize];
    let mean = times.iter().sum::<f64>() / times.len() as f64;
    json!({"n": times.len(), "median_us": pick(0.5), "p05_us": pick(0.05), "p95_us": pick(0.95),
           "p99_us": pick(0.99), "mean_us": mean, "max_us": times[times.len() - 1]})
}

fn micros(since: Instant) -> f64 {
    since.elapsed().as_secs_f64() * 1e6
}

fn wait(wait_us: u64) {
    if wait_us > 0 {
        std::thread::sleep(Duration::from_micros(wait_us));
    }
}

fn hex_lower(bytes: &[u8]) -> String {
    const HEX: &[u8; 16] = b"0123456789abcdef";
    let mut out = String::with_capacity(bytes.len() * 2);
    for &b in bytes {
        out.push(HEX[(b >> 4) as usize] as char);
        out.push(HEX[(b & 0x0f) as usize] as char);
    }
    out
}

struct WaitingEcho {
    wait_us: u64,
}

impl Handler for WaitingEcho {
    fn validate(&mut self, _request: &Request<'_>) -> Result<(), Invalid> {
        Ok(())
    }
    fn execute(&mut self, request: &Request<'_>) -> Result<Reply, AppError> {
        wait(self.wait_us);
        Ok(request.body.clone().into())
    }
}

fn owner(wait_us: u64) {
    let echo = contract(ECHO);
    let mut owner = Owner::new(echo, WaitingEcho { wait_us });
    ncp::serve_stdio(&mut owner).expect("serve");
}

fn raw_owner(wait_us: u64) {
    let mut input = BufReader::with_capacity(1 << 16, std::io::stdin().lock());
    let mut output = std::io::stdout().lock();
    let mut message = Vec::new();
    loop {
        let mut header = [0u8; 4];
        if input.read_exact(&mut header).is_err() {
            return; // the host closed the pipe
        }
        let length = u32::from_le_bytes(header) as usize;
        message.clear();
        message.extend_from_slice(&header);
        message.resize(4 + length, 0);
        input.read_exact(&mut message[4..]).expect("message");
        wait(wait_us);
        output.write_all(&message).expect("write");
        output.flush().expect("flush");
    }
}

fn body(round: usize, agent: usize) -> Value {
    json!({"round": round, "agent": agent})
}

fn spawn_self(role: &str, wait_us: u64) -> Command {
    let mut command = Command::new(std::env::current_exe().expect("own path"));
    command.args([role, &wait_us.to_string()]);
    command
}

/// One host and N owners. Returns the time of each round, warm-up included.
fn fanout(args: &[String]) {
    let n: usize = args[2].parse().expect("N");
    let rounds_n: usize = args[3].parse().expect("ROUNDS");
    let warmup: usize = args[4].parse().expect("WARMUP");
    let mode = args[5].as_str();
    let wait_us: u64 = args[6].parse().expect("WAIT_US");
    let total = warmup + rounds_n;
    let times = match mode {
        "raw" => fanout_raw(n, total, wait_us),
        "pool" => fanout_threads(n, total, wait_us, n),
        "split" => fanout_threads(n, total, wait_us, n.min(SPLIT_THREADS)),
        "all" | "sequential" => fanout_ncp(n, total, wait_us, mode == "all"),
        other => panic!("unknown mode {other}"),
    };
    println!(
        "{}",
        json!({"part": "F", "host": "rust", "mode": mode, "n": n, "wait_us": wait_us,
               "rounds": rounds_n, "warmup": warmup, "round": summary(times[warmup..].to_vec())})
    );
}

fn open_owners(n: usize, wait_us: u64) -> Vec<Client<ncp::binding::ChildChannel<ChildStdout, ChildStdin>>> {
    let echo = contract(ECHO);
    let mut clients = Vec::with_capacity(n);
    for _ in 0..n {
        let channel = ncp::spawn(spawn_self("owner", wait_us)).expect("spawn owner");
        let mut client = Client::new(channel, &echo);
        client.open().expect("open");
        clients.push(client);
    }
    clients
}

fn close_owners(clients: &mut [Client<ncp::binding::ChildChannel<ChildStdout, ChildStdin>>]) {
    for client in clients.iter_mut() {
        client.close().expect("close");
    }
    for client in clients.iter_mut() {
        let status = match client.channel_mut().exit_status() {
            Some(status) => status,
            None => client.channel_mut().child().wait().expect("owner exit"),
        };
        assert!(status.success(), "owner failed");
    }
}

fn fanout_ncp(n: usize, total: usize, wait_us: u64, all: bool) -> Vec<f64> {
    let mut clients = open_owners(n, wait_us);
    let mut times = Vec::with_capacity(total);
    for round in 0..total {
        let bodies: Vec<Value> = (0..n).map(|agent| body(round, agent)).collect();
        let started = Instant::now();
        let replies: Vec<_> = if all {
            ncp::call_all(&mut clients, "echo", bodies.clone())
        } else {
            clients
                .iter_mut()
                .zip(bodies.iter().cloned())
                .map(|(client, body)| client.call("echo", body, &[]))
                .collect()
        };
        times.push(micros(started));
        for (reply, expected) in replies.into_iter().zip(&bodies) {
            assert_eq!(
                &reply.expect("call").message["body"],
                expected,
                "wrong response"
            );
        }
    }
    close_owners(&mut clients);
    times
}

fn fanout_threads(n: usize, total: usize, wait_us: u64, threads: usize) -> Vec<f64> {
    let mut clients = open_owners(n, wait_us);
    let start = Arc::new(Barrier::new(threads + 1));
    let end = Arc::new(Barrier::new(threads + 1));
    let round = Arc::new(AtomicUsize::new(0));
    let stop = Arc::new(AtomicBool::new(false));
    let mut shares = Vec::with_capacity(threads);
    for j in (0..threads).rev() {
        let first = j * n / threads;
        shares.push((
            (first..clients.len()).collect::<Vec<usize>>(),
            clients.split_off(first),
        ));
    }
    let workers: Vec<_> = shares
        .into_iter()
        .map(|(agents, mut share)| {
            let (start, end, round, stop) =
                (start.clone(), end.clone(), round.clone(), stop.clone());
            std::thread::spawn(move || {
                loop {
                    start.wait();
                    if stop.load(Ordering::SeqCst) {
                        break;
                    }
                    let r = round.load(Ordering::SeqCst);
                    let expected: Vec<Value> = agents.iter().map(|agent| body(r, *agent)).collect();
                    let replies = if share.len() == 1 {
                        vec![share[0].call("echo", expected[0].clone(), &[])]
                    } else {
                        ncp::call_all(&mut share, "echo", expected.clone())
                    };
                    end.wait();
                    for (reply, expected) in replies.into_iter().zip(&expected) {
                        assert_eq!(
                            &reply.expect("call").message["body"],
                            expected,
                            "wrong response"
                        );
                    }
                }
                close_owners(&mut share);
            })
        })
        .collect();
    let mut times = Vec::with_capacity(total);
    for r in 0..total {
        round.store(r, Ordering::SeqCst);
        let started = Instant::now();
        start.wait();
        end.wait();
        times.push(micros(started));
    }
    stop.store(true, Ordering::SeqCst);
    start.wait();
    for worker in workers {
        worker.join().expect("worker");
    }
    times
}

fn fanout_raw(n: usize, total: usize, wait_us: u64) -> Vec<f64> {
    let mut children: Vec<Child> = Vec::with_capacity(n);
    let mut pipes: Vec<(ChildStdin, BufReader<ChildStdout>)> = Vec::with_capacity(n);
    for _ in 0..n {
        let mut child = spawn_self("raw-owner", wait_us)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .spawn()
            .expect("spawn raw owner");
        let input = child.stdin.take().expect("stdin");
        let output = BufReader::with_capacity(1 << 16, child.stdout.take().expect("stdout"));
        pipes.push((input, output));
        children.push(child);
    }
    let mut times = Vec::with_capacity(total);
    let mut received: Vec<Vec<u8>> = vec![Vec::new(); n];
    for round in 0..total {
        let messages: Vec<Vec<u8>> = (0..n)
            .map(|agent| {
                let payload = serde_json::to_vec(&body(round, agent)).expect("json");
                let mut message = (payload.len() as u32).to_le_bytes().to_vec();
                message.extend_from_slice(&payload);
                message
            })
            .collect();
        let started = Instant::now();
        for ((input, _), message) in pipes.iter_mut().zip(&messages) {
            input.write_all(message).expect("write");
        }
        for ((_, output), (message, buffer)) in
            pipes.iter_mut().zip(messages.iter().zip(&mut received))
        {
            buffer.resize(message.len(), 0);
            output.read_exact(buffer).expect("read");
        }
        times.push(micros(started));
        assert!(received == messages, "wrong response");
    }
    drop(pipes);
    for mut child in children {
        assert!(
            child.wait().expect("raw owner exit").success(),
            "raw owner failed"
        );
    }
    times
}

/// Rust Rounds world owner for Part R (`rust-rounds` mode): serves N agents on a Unix domain
/// socket using `ncp::Rounds` and computes the exact same SHA-256 chain as `world_owner.py`.
/// Stops cleanly when stdin reaches EOF and prints one JSON report line.
fn world_owner(args: &[String]) {
    let path = &args[2];
    let n: usize = args[3].parse().expect("N");
    let members: Vec<String> = (0..n).map(|i| format!("agent-{i:03}")).collect();
    let world = contract(WORLD);
    let state = Arc::new(Mutex::new([0u8; 32]));
    let step_state = state.clone();
    let rounds = Rounds::new(
        world,
        "act",
        members,
        Duration::from_secs(60),
        move |_number: u64, inputs: &[(String, Value)]| -> Result<HashMap<String, Reply>, AppError> {
            let pairs: Vec<Value> = inputs
                .iter()
                .map(|(agent, body)| json!([agent, body["action"]]))
                .collect();
            let encoded = serde_json::to_vec(&pairs).expect("compact json");
            let mut guard = step_state.lock().expect("state");
            let mut hasher = Sha256::new();
            hasher.update(*guard);
            hasher.update(&encoded);
            let next: [u8; 32] = hasher.finalize().into();
            *guard = next;
            let text = hex_lower(&next);
            let mut out = HashMap::with_capacity(inputs.len());
            for (agent, _) in inputs {
                out.insert(agent.clone(), Reply::from(json!({"state": text})));
            }
            Ok(out)
        },
    )
    .expect("rounds");

    let mut limits = Limits::default();
    limits.max_sessions = n.max(256) + 16;
    let rounds_serve = rounds.clone();
    let mut server = ncp::serve_unix(path, move || rounds_serve.owner(), limits).expect("serve_unix");
    println!("ready {path}");
    let _ = std::io::stdout().flush();

    // Wait for the runner to close stdin as the stop signal.
    let mut buf = [0u8; 16];
    while matches!(std::io::stdin().read(&mut buf), Ok(k) if k > 0) {}
    server.stop(Duration::from_secs(10));

    let final_hex = hex_lower(&*state.lock().expect("state"));
    let mut excluded: Vec<String> = rounds.excluded().into_keys().collect();
    excluded.sort();
    println!(
        "{}",
        json!({
            "mode": "rust-rounds",
            "n": n,
            "final_state": final_hex,
            "rounds_closed": rounds.closed(),
            "excluded": excluded,
        })
    );
}

/// N agents in lockstep on the world owner. Agent 0 measures the time of each round, from the
/// barrier that starts it to the barrier that starts the next one.
fn agents(args: &[String]) {
    let n: usize = args[2].parse().expect("N");
    let rounds_n: usize = args[3].parse().expect("ROUNDS");
    let warmup: usize = args[4].parse().expect("WARMUP");
    let path = args[5].clone();
    let mode = args[6].clone();
    let uses_rounds = matches!(mode.as_str(), "rounds" | "rust-rounds");
    assert!(
        uses_rounds || mode == "arrival",
        "unknown mode {mode}"
    );
    let total = warmup + rounds_n;
    let world = contract(WORLD);
    let barrier = Arc::new(Barrier::new(n));
    let states: Arc<Mutex<Vec<Vec<String>>>> = Arc::new(Mutex::new(vec![Vec::new(); n]));
    let mut round_features = Map::new();
    round_features.insert(rounds::FEATURE.to_owned(), rounds::parameters());

    let clients: Vec<_> = (0..n)
        .map(|_| {
            let channel = ncp::connect_unix(&path).expect("connect");
            let mut client = Client::new(channel, &world);
            if uses_rounds {
                client = client.with_features(round_features.clone());
            }
            client.open().expect("open");
            if uses_rounds {
                rounds::report(&client).expect("rounds report");
            }
            client
        })
        .collect();

    let handles: Vec<_> = clients
        .into_iter()
        .enumerate()
        .map(|(agent, mut client)| {
            let (barrier, states) = (barrier.clone(), states.clone());
            std::thread::spawn(move || {
                let name = format!("agent-{agent:03}");
                let mut marks = Vec::with_capacity(total + 1);
                let mut seen = Vec::with_capacity(total);
                let mut checked = 0usize;
                for round in 1..=total {
                    barrier.wait();
                    marks.push(Instant::now());
                    let action = json!([agent, round]);
                    let request = if uses_rounds {
                        json!({"ncp.round": {"agent": name, "round": round}, "action": action})
                    } else {
                        json!({"agent": name, "round": round, "action": action})
                    };
                    let reply = client.call("act", request, &[]).expect("call");
                    if uses_rounds {
                        RoundRecord::of(&reply, &name, Some(round as u64))
                            .expect("bad round record");
                        checked += 1;
                    }
                    seen.push(
                        reply.message["body"]["state"]
                            .as_str()
                            .expect("state")
                            .to_owned(),
                    );
                }
                barrier.wait();
                marks.push(Instant::now());
                client.close().expect("close");
                states.lock().expect("states")[agent] = seen;
                (marks, checked)
            })
        })
        .collect();
    let results: Vec<_> = handles
        .into_iter()
        .map(|h| h.join().expect("agent"))
        .collect();
    let marks = &results[0].0;
    let times: Vec<f64> = marks
        .windows(2)
        .map(|w| (w[1] - w[0]).as_secs_f64() * 1e6)
        .collect();
    let states = states.lock().expect("states");
    let agree = (0..total).all(|round| states.iter().all(|s| s[round] == states[0][round]));
    let checked: usize = results.iter().map(|r| r.1).sum();
    println!(
        "{}",
        json!({"part": "R", "mode": mode, "n": n, "rounds": rounds_n, "warmup": warmup,
               "round": summary(times[warmup..].to_vec()), "records_checked": checked,
               "states_agree": agree, "last_state_agent_0": states[0][total - 1]})
    );
}

fn expected_spikes(n: usize) -> (Vec<u32>, Vec<f64>) {
    (
        (0..n).map(|i| (i % 1000) as u32 + 1).collect(),
        (0..n).map(|i| (i % 100) as f64 / 10.0 + 0.1).collect(),
    )
}

fn spikes(args: &[String]) {
    let path = &args[2];
    let n: usize = args[3].parse().expect("SPIKES");
    let calls: usize = args[4].parse().expect("CALLS");
    let warmup: usize = args[5].parse().expect("WARMUP");
    let spikes = contract(SPIKES);
    let channel = ncp::connect_unix(path).expect("connect");
    let mut client = Client::new(channel, &spikes).with_bound(SPIKE_BOUND);
    client.open().expect("open");
    let (senders, times_ms) = expected_spikes(n);
    let mut times = Vec::with_capacity(calls);
    for call in 0..warmup + calls {
        let started = Instant::now();
        let reply = client.call("spikes", json!({"n": n}), &[]).expect("call");
        let elapsed = micros(started);
        let body = &reply.message["body"];
        let index = |name: &str| body[name]["ncp.array"]["att"].as_u64().expect("array") as usize;
        assert_eq!(
            reply.array_u32(index("senders")).as_ref(),
            Some(&senders),
            "wrong senders"
        );
        let got = reply.array_f64(index("times")).expect("times");
        assert!(
            got.len() == n
                && got
                    .iter()
                    .zip(&times_ms)
                    .all(|(a, b)| a.to_bits() == b.to_bits()),
            "wrong times"
        );
        if call >= warmup {
            times.push(elapsed);
        }
    }
    client.close().expect("close");
    println!(
        "{}",
        json!({"part": "M", "spikes": n, "calls": calls, "warmup": warmup, "call": summary(times),
               "spikes_checked": n * (warmup + calls)})
    );
}

fn main() {
    let default_hook = std::panic::take_hook();
    std::panic::set_hook(Box::new(move |info| {
        default_hook(info);
        std::process::exit(101);
    }));
    let args: Vec<String> = std::env::args().collect();
    match args.get(1).map(String::as_str) {
        Some("owner") => owner(args[2].parse().expect("WAIT_US")),
        Some("raw-owner") => raw_owner(args[2].parse().expect("WAIT_US")),
        Some("fanout") => fanout(&args),
        Some("world-owner") => world_owner(&args),
        Some("agents") => agents(&args),
        Some("spikes") => spikes(&args),
        _ => {
            eprintln!("usage: see the comment at the top of main.rs");
            std::process::exit(2);
        }
    }
}
