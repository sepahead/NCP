//! Layered DIY equivalent-semantics baseline in Rust vs NCP 2 over pipe.
//!
//! Layers:
//!   l0: raw binary request/reply over pipe
//!   l1: + SHA-256 integrity at both ends
//!   l2: + opening nonce, session ID, seq, ack of previous response digest,
//!         single-slot idempotency cache, ok/declined/rejected/ended outcomes,
//!         and client YES/NO/UNKNOWN verdict state machine
//!   l3: + hash-chained transcript written to disk and verified offline
//!
//! Commands:
//!   self-test
//!   sloc
//!   diy-server l0|l1|l2|l3
//!   diy-client l0|l1|l2|l3 CALLS WARMUP SPIKES -- SERVER_CMD...
//!   ncp2-client [--transcript] CALLS WARMUP SPIKES -- OWNER_CMD...

use ncp::transcript::{verify as verify_ncp_transcript, Tap};
use ncp::{Client, Contract};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::collections::HashMap;
use std::fs::File;
use std::io::{self, BufReader, BufWriter, Read, Write};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::Arc;
use std::time::Instant;

const CONTRACT: &[u8] = br#"{"ncp_contract":1,"application":"echo","version":"1","operations":{"echo":{},"fail":{},"spikes":{}},"streams":{}}"#;

// ── BEGIN SLOC: L0 ───────────────────────────────────────────────────────────
fn send_frame(w: &mut impl Write, payload: &[u8]) -> io::Result<()> {
    w.write_all(&(payload.len() as u32).to_be_bytes())?;
    w.write_all(payload)?;
    w.flush()
}

fn recv_frame(r: &mut impl Read) -> io::Result<Option<Vec<u8>>> {
    let mut len = [0u8; 4];
    match r.read_exact(&mut len) {
        Ok(()) => {}
        Err(e) if e.kind() == io::ErrorKind::UnexpectedEof => return Ok(None),
        Err(e) => return Err(e),
    }
    let mut buf = vec![0u8; u32::from_be_bytes(len) as usize];
    r.read_exact(&mut buf)?;
    Ok(Some(buf))
}
// ── END SLOC: L0 ─────────────────────────────────────────────────────────────

// ── BEGIN SLOC: L1 ───────────────────────────────────────────────────────────
fn sha256(bytes: &[u8]) -> [u8; 32] {
    let mut h = Sha256::new();
    h.update(bytes);
    h.finalize().into()
}

fn seal_sha256(payload: &[u8]) -> Vec<u8> {
    let digest = sha256(payload);
    let mut out = Vec::with_capacity(payload.len() + 32);
    out.extend_from_slice(payload);
    out.extend_from_slice(&digest);
    out
}

fn unseal_sha256(frame: &[u8]) -> Result<(&[u8], [u8; 32]), &'static str> {
    if frame.len() < 32 {
        return Err("truncated");
    }
    let (body, tail) = frame.split_at(frame.len() - 32);
    let got = sha256(body);
    if got.as_slice() != tail {
        return Err("sha256 mismatch");
    }
    Ok((body, got))
}
// ── END SLOC: L1 ─────────────────────────────────────────────────────────────

// ── BEGIN SLOC: L2 ───────────────────────────────────────────────────────────
fn to_hex(bytes: &[u8]) -> String {
    const HEX: &[u8; 16] = b"0123456789abcdef";
    let mut out = String::with_capacity(bytes.len() * 2);
    for &b in bytes {
        out.push(HEX[(b >> 4) as usize] as char);
        out.push(HEX[(b & 0xf) as usize] as char);
    }
    out
}

fn random_hex16() -> String {
    let mut b = [0u8; 16];
    getrandom::fill(&mut b).expect("random");
    to_hex(&b)
}

fn pack_msg(header: &Value, binary: &[u8]) -> (Vec<u8>, [u8; 32]) {
    let hdr = serde_json::to_vec(header).expect("json");
    let mut buf = Vec::with_capacity(4 + hdr.len() + binary.len() + 32);
    buf.extend_from_slice(&(hdr.len() as u32).to_be_bytes());
    buf.extend_from_slice(&hdr);
    buf.extend_from_slice(binary);
    let digest = sha256(&buf);
    buf.extend_from_slice(&digest);
    (buf, digest)
}

fn unpack_msg(frame: &[u8]) -> Result<(Value, &[u8], [u8; 32]), &'static str> {
    let (body, digest) = unseal_sha256(frame)?;
    if body.len() < 4 {
        return Err("missing hdr len");
    }
    let hlen = u32::from_be_bytes(body[..4].try_into().unwrap()) as usize;
    if 4 + hlen > body.len() {
        return Err("truncated hdr");
    }
    let hdr: Value = serde_json::from_slice(&body[4..4 + hlen]).map_err(|_| "bad json")?;
    Ok((hdr, &body[4 + hlen..], digest))
}

struct DiyOwner {
    session: Option<String>,
    high: u64,
    kept_req_id: Option<[u8; 32]>,
    kept_resp: Option<Vec<u8>>,
    kept_resp_id: Option<String>,
    ended: bool,
    cache: HashMap<usize, Vec<u8>>,
    exec_count: usize,
}

impl DiyOwner {
    fn new() -> Self {
        Self {
            session: None,
            high: 0,
            kept_req_id: None,
            kept_resp: None,
            kept_resp_id: None,
            ended: false,
            cache: HashMap::new(),
            exec_count: 0,
        }
    }

    fn reply(
        req: &Value,
        req_id: &[u8; 32],
        outcome: &str,
        code: Option<&str>,
        body: Value,
        binary: &[u8],
    ) -> (Vec<u8>, [u8; 32]) {
        let hdr = json!({
            "session": req["session"],
            "seq": req["seq"],
            "request": to_hex(req_id),
            "outcome": outcome,
            "code": code,
            "body": body,
        });
        pack_msg(&hdr, binary)
    }

    fn handle(&mut self, frame: &[u8]) -> Vec<u8> {
        let (req, _, req_id) = unpack_msg(frame).expect("valid request frame");
        let seq = req["seq"].as_u64();
        let op = req["op"].as_str().unwrap_or("");
        let sess = req["session"].as_str().unwrap_or("");
        if self.session.is_none() {
            if seq == Some(0) && op == "open" && req["ack"].is_null() {
                let nonce = random_hex16();
                let (resp, resp_id) =
                    Self::reply(&req, &req_id, "ok", None, json!({"nonce": nonce}), &[]);
                self.session = Some(sess.to_string());
                self.high = 0;
                self.kept_req_id = Some(req_id);
                self.kept_resp = Some(resp.clone());
                self.kept_resp_id = Some(to_hex(&resp_id));
                return resp;
            }
            let (outcome, code) = if seq.is_some_and(|s| s > 0) {
                ("ended", "session_expired")
            } else {
                ("rejected", "not_open")
            };
            return Self::reply(&req, &req_id, outcome, Some(code), json!({}), &[]).0;
        }
        if self.session.as_deref() != Some(sess) {
            return Self::reply(&req, &req_id, "rejected", Some("wrong_session"), json!({}), &[]).0;
        }
        let Some(seq) = seq else {
            return Self::reply(&req, &req_id, "rejected", Some("seq_stale"), json!({}), &[]).0;
        };
        if seq == self.high {
            if self.kept_req_id == Some(req_id) {
                return self.kept_resp.clone().unwrap();
            }
            return Self::reply(&req, &req_id, "rejected", Some("seq_conflict"), json!({}), &[]).0;
        }
        if seq < self.high {
            return Self::reply(&req, &req_id, "rejected", Some("seq_stale"), json!({}), &[]).0;
        }
        if seq > self.high + 1 {
            return Self::reply(&req, &req_id, "rejected", Some("seq_gap"), json!({}), &[]).0;
        }
        if self.ended {
            return Self::reply(&req, &req_id, "rejected", Some("session_ended"), json!({}), &[]).0;
        }
        if req["ack"].as_str() != self.kept_resp_id.as_deref() {
            return Self::reply(&req, &req_id, "rejected", Some("ack_mismatch"), json!({}), &[]).0;
        }
        let (resp, resp_id) = match op {
            "close" => {
                self.ended = true;
                Self::reply(&req, &req_id, "ok", None, json!({}), &[])
            }
            "spikes" => match req["body"]["n"].as_u64() {
                Some(n) if n <= (1 << 22) => {
                    self.exec_count += 1;
                    let n = n as usize;
                    if n == 0 {
                        Self::reply(&req, &req_id, "ok", None, json!({"count": 13}), &[])
                    } else {
                        let data = self.cache.entry(n).or_insert_with(|| spikes_bytes(n));
                        Self::reply(&req, &req_id, "ok", None, json!({"n": n}), data)
                    }
                }
                _ => Self::reply(&req, &req_id, "declined", Some("body_invalid"), json!({}), &[]),
            },
            _ => Self::reply(&req, &req_id, "declined", Some("unknown_op"), json!({}), &[]),
        };
        self.high = seq;
        self.kept_req_id = Some(req_id);
        self.kept_resp = Some(resp.clone());
        self.kept_resp_id = Some(to_hex(&resp_id));
        resp
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Verdict {
    Yes,
    No,
    Unknown,
}

struct DiyClient {
    session: String,
    seq: u64,
    ack: Option<String>,
    ended: bool,
}

impl DiyClient {
    fn new() -> Self {
        Self {
            session: random_hex16(),
            seq: 0,
            ack: None,
            ended: false,
        }
    }

    fn exchange<F>(
        &mut self,
        op: &str,
        body: Value,
        mut sr: F,
        mut transcript: Option<&mut DiyTranscript>,
    ) -> (Verdict, Value, Vec<u8>)
    where
        F: FnMut(&[u8]) -> io::Result<Vec<u8>>,
    {
        assert!(!self.ended, "session ended");
        let req_seq = if op == "open" { 0 } else { self.seq + 1 };
        let req_hdr = json!({
            "session": self.session,
            "seq": req_seq,
            "op": op,
            "ack": self.ack,
            "body": body,
        });
        let (frame, req_id) = pack_msg(&req_hdr, &[]);
        if let Some(t) = transcript.as_deref_mut() {
            t.record(b'Q', &frame).expect("transcript write");
        }
        let raw_resp = match sr(&frame) {
            Ok(r) => r,
            Err(_) => {
                self.ended = true;
                return (Verdict::Unknown, Value::Null, Vec::new());
            }
        };
        if let Some(t) = transcript {
            t.record(b'R', &raw_resp).expect("transcript write");
        }
        let Ok((resp, binary, resp_id)) = unpack_msg(&raw_resp) else {
            self.ended = true;
            return (Verdict::Unknown, Value::Null, Vec::new());
        };
        if resp["session"].as_str() != Some(self.session.as_str())
            || resp["seq"].as_u64() != Some(req_seq)
            || resp["request"].as_str() != Some(to_hex(&req_id).as_str())
        {
            self.ended = true;
            return (Verdict::Unknown, Value::Null, Vec::new());
        }
        match resp["outcome"].as_str() {
            Some("ok") => {
                self.seq = req_seq;
                self.ack = Some(to_hex(&resp_id));
                if op == "close" {
                    self.ended = true;
                }
                (Verdict::Yes, resp["body"].clone(), binary.to_vec())
            }
            Some("declined") => {
                self.seq = req_seq;
                self.ack = Some(to_hex(&resp_id));
                (Verdict::No, resp["body"].clone(), Vec::new())
            }
            Some("rejected") => {
                if op != "open" {
                    self.ended = true;
                    (Verdict::Unknown, resp["body"].clone(), Vec::new())
                } else {
                    (Verdict::No, resp["body"].clone(), Vec::new())
                }
            }
            _ => {
                self.ended = true;
                match resp["code"].as_str() {
                    Some("result_too_large") => (Verdict::Yes, resp["body"].clone(), Vec::new()),
                    Some("shutdown") => (Verdict::No, resp["body"].clone(), Vec::new()),
                    _ => (Verdict::Unknown, resp["body"].clone(), Vec::new()),
                }
            }
        }
    }
}
// ── END SLOC: L2 ─────────────────────────────────────────────────────────────

// ── BEGIN SLOC: L3 ───────────────────────────────────────────────────────────
struct DiyTranscript {
    writer: BufWriter<File>,
}

impl DiyTranscript {
    fn create(path: &Path) -> io::Result<Self> {
        Ok(Self {
            writer: BufWriter::with_capacity(65_536, File::create(path)?),
        })
    }

    fn record(&mut self, tag: u8, frame: &[u8]) -> io::Result<()> {
        self.writer.write_all(&[tag])?;
        self.writer.write_all(&(frame.len() as u32).to_be_bytes())?;
        self.writer.write_all(frame)
    }

    fn finish(mut self) -> io::Result<()> {
        self.writer.flush()
    }
}

fn verify_diy_transcript(path: &Path) -> (bool, usize) {
    let Ok(data) = std::fs::read(path) else {
        return (false, 0);
    };
    let mut pos = 0usize;
    let mut expected_seq = 0u64;
    let mut last_resp_id: Option<String> = None;
    let mut last_req_id: Option<String> = None;
    let mut last_op: Option<String> = None;
    let mut exchanges = 0usize;
    let mut ended = false;
    while pos < data.len() {
        if pos + 5 > data.len() {
            return (false, exchanges);
        }
        let tag = data[pos];
        let len = u32::from_be_bytes(data[pos + 1..pos + 5].try_into().unwrap()) as usize;
        pos += 5;
        if pos + len > data.len() {
            return (false, exchanges);
        }
        let frame = &data[pos..pos + len];
        pos += len;
        let Ok((hdr, _, digest)) = unpack_msg(frame) else {
            return (false, exchanges);
        };
        match tag {
            b'Q' => {
                if ended
                    || last_req_id.is_some()
                    || hdr["seq"].as_u64() != Some(expected_seq)
                    || hdr["ack"].as_str() != last_resp_id.as_deref()
                {
                    return (false, exchanges);
                }
                last_req_id = Some(to_hex(&digest));
                last_op = hdr["op"].as_str().map(str::to_string);
            }
            b'R' => {
                if last_req_id.is_none()
                    || hdr["request"].as_str() != last_req_id.as_deref()
                    || hdr["seq"].as_u64() != Some(expected_seq)
                {
                    return (false, exchanges);
                }
                let outcome = hdr["outcome"].as_str().unwrap_or("");
                if !matches!(outcome, "ok" | "declined" | "ended") {
                    return (false, exchanges);
                }
                last_resp_id = Some(to_hex(&digest));
                if outcome == "ended" || (last_op.as_deref() == Some("close") && outcome == "ok") {
                    ended = true;
                }
                expected_seq += 1;
                last_req_id = None;
                last_op = None;
                exchanges += 1;
            }
            _ => return (false, exchanges),
        }
    }
    (last_req_id.is_none() && exchanges > 0, exchanges)
}
// ── END SLOC: L3 ─────────────────────────────────────────────────────────────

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

fn report(mut times: Vec<f64>, warmup: usize, spikes: usize, verify_ms: Option<f64>) {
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
    if let Some(ms) = verify_ms {
        obj["verify_ms"] = json!((ms * 1000.0).round() / 1000.0);
    }
    println!("{obj}");
}

fn temp_transcript(prefix: &str) -> PathBuf {
    let mut dir = std::env::temp_dir();
    dir.push(format!("{prefix}-{}-{}.bin", std::process::id(), random_hex16()));
    dir
}

fn self_test() {
    let mut owner = DiyOwner::new();
    let mut client = DiyClient::new();
    let (v, b, _) = client.exchange("open", json!({}), |f| Ok(owner.handle(f)), None);
    assert_eq!(v, Verdict::Yes);
    assert!(b["nonce"].is_string());
    // Exact retransmission must NOT re-execute
    let (req1, _) = pack_msg(
        &json!({"session": client.session, "seq": 1, "op": "spikes", "ack": client.ack, "body": {"n": 0}}),
        &[],
    );
    let r1a = owner.handle(&req1);
    let r1b = owner.handle(&req1);
    assert_eq!(r1a, r1b);
    assert_eq!(owner.exec_count, 1);
    // Bad ack rejected
    let (bad, _) = pack_msg(
        &json!({"session": client.session, "seq": 2, "op": "spikes", "ack": "00".repeat(32), "body": {"n": 0}}),
        &[],
    );
    let (bad_hdr, _, _) = unpack_msg(&owner.handle(&bad)).unwrap();
    assert_eq!(bad_hdr["outcome"], "rejected");
    assert_eq!(bad_hdr["code"], "ack_mismatch");
    // Transcript verification + tamper detection
    let tpath = temp_transcript("diy-rs-selftest");
    let mut tr = DiyTranscript::create(&tpath).unwrap();
    let mut owner2 = DiyOwner::new();
    let mut c2 = DiyClient::new();
    assert_eq!(c2.exchange("open", json!({}), |f| Ok(owner2.handle(f)), Some(&mut tr)).0, Verdict::Yes);
    assert_eq!(c2.exchange("spikes", json!({"step": 0, "n": 127}), |f| Ok(owner2.handle(f)), Some(&mut tr)).0, Verdict::Yes);
    assert_eq!(c2.exchange("close", json!({}), |f| Ok(owner2.handle(f)), Some(&mut tr)).0, Verdict::Yes);
    tr.finish().unwrap();
    let (ok, count) = verify_diy_transcript(&tpath);
    assert!(ok && count == 3);
    let mut raw = std::fs::read(&tpath).unwrap();
    let last = raw.len() - 10;
    raw[last] ^= 1;
    std::fs::write(&tpath, &raw).unwrap();
    assert!(!verify_diy_transcript(&tpath).0);
    let _ = std::fs::remove_file(&tpath);
    println!("rust diy self-test ok");
}

fn count_sloc() {
    let src = include_str!("main.rs");
    let mut layers: HashMap<&str, usize> = HashMap::new();
    let mut current: Option<&str> = None;
    for line in src.lines() {
        let s = line.trim();
        if let Some(rest) = s.strip_prefix("// ── BEGIN SLOC: ") {
            let key = rest.split_whitespace().next().unwrap();
            current = Some(key);
            layers.insert(key, 0);
            continue;
        }
        if s.starts_with("// ── END SLOC: ") {
            current = None;
            continue;
        }
        if let Some(key) = current {
            if !s.is_empty() && !s.starts_with("//") {
                *layers.get_mut(key).unwrap() += 1;
            }
        }
    }
    let l0 = layers["L0"];
    let l1 = layers["L1"];
    let l2 = layers["L2"];
    let l3 = layers["L3"];
    println!(
        "{}",
        json!({
            "per_layer": {"L0": l0, "L1": l1, "L2": l2, "L3": l3},
            "cumulative": {"L0": l0, "L1": l0 + l1, "L2": l0 + l1 + l2, "L3": l0 + l1 + l2 + l3}
        })
    );
}

fn diy_server(layer: &str) {
    let mut stdin = BufReader::new(io::stdin().lock());
    let mut stdout = BufWriter::new(io::stdout().lock());
    let mut cache: HashMap<usize, Vec<u8>> = HashMap::new();
    let mut owner = DiyOwner::new();
    while let Some(frame) = recv_frame(&mut stdin).expect("recv") {
        let resp = match layer {
            "l0" | "l1" => {
                let body = if layer == "l1" {
                    unseal_sha256(&frame).expect("sha256").0
                } else {
                    &frame
                };
                let n = u64::from_le_bytes(body[8..16].try_into().unwrap()) as usize;
                let data = cache.entry(n).or_insert_with(|| spikes_bytes(n));
                let mut out = Vec::with_capacity(16 + data.len());
                out.extend_from_slice(&body[..16]);
                out.extend_from_slice(data);
                if layer == "l1" {
                    seal_sha256(&out)
                } else {
                    out
                }
            }
            "l2" | "l3" => owner.handle(&frame),
            _ => panic!("unknown layer"),
        };
        send_frame(&mut stdout, &resp).expect("send");
    }
}

fn diy_client(args: &[String]) {
    let layer = &args[0];
    let calls: usize = args[1].parse().expect("calls");
    let warmup: usize = args[2].parse().expect("warmup");
    let spikes: usize = args[3].parse().expect("spikes");
    assert_eq!(args[4], "--");
    let mut child = Command::new(&args[5])
        .args(&args[6..])
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()
        .expect("spawn");
    let mut w = BufWriter::new(child.stdin.take().unwrap());
    let mut r = BufReader::new(child.stdout.take().unwrap());

    let tpath = (layer == "l3").then(|| temp_transcript("diy-rs-tr"));
    let mut transcript = tpath.as_ref().map(|p| DiyTranscript::create(p).expect("tr"));
    let mut times = Vec::with_capacity(calls);

    if layer == "l0" || layer == "l1" {
        for index in 0..warmup + calls {
            let started = Instant::now();
            let mut req = [0u8; 16];
            req[..8].copy_from_slice(&(index as u64).to_le_bytes());
            req[8..16].copy_from_slice(&(spikes as u64).to_le_bytes());
            let wire = if layer == "l1" {
                seal_sha256(&req)
            } else {
                req.to_vec()
            };
            send_frame(&mut w, &wire).expect("send");
            let resp = recv_frame(&mut r).expect("recv").expect("eof");
            let body = if layer == "l1" {
                unseal_sha256(&resp).expect("sha256").0
            } else {
                &resp
            };
            assert!(body.len() == 16 + 12 * spikes && body[..16] == req);
            if index >= warmup {
                times.push(started.elapsed().as_secs_f64() * 1e6);
            }
        }
    } else {
        let mut client = DiyClient::new();
        let mut sr = |frame: &[u8]| -> io::Result<Vec<u8>> {
            send_frame(&mut w, frame)?;
            recv_frame(&mut r)?
                .ok_or_else(|| io::Error::new(io::ErrorKind::UnexpectedEof, "eof"))
        };
        assert_eq!(
            client
                .exchange("open", json!({}), &mut sr, transcript.as_mut())
                .0,
            Verdict::Yes
        );
        for index in 0..warmup + calls {
            let started = Instant::now();
            let (v, body, binary) = client.exchange(
                "spikes",
                json!({"step": index, "n": spikes}),
                &mut sr,
                transcript.as_mut(),
            );
            assert_eq!(v, Verdict::Yes);
            if spikes > 0 {
                assert_eq!(binary.len(), 12 * spikes);
            } else {
                assert_eq!(body["count"], 13);
            }
            if index >= warmup {
                times.push(started.elapsed().as_secs_f64() * 1e6);
            }
        }
        assert_eq!(
            client
                .exchange("close", json!({}), &mut sr, transcript.as_mut())
                .0,
            Verdict::Yes
        );
    }
    drop(w);
    drop(r);
    assert!(child.wait().expect("wait").success());

    let verify_ms = if let (Some(tr), Some(path)) = (transcript, tpath) {
        tr.finish().expect("finish");
        let t0 = Instant::now();
        let (ok, count) = verify_diy_transcript(&path);
        let ms = t0.elapsed().as_secs_f64() * 1000.0;
        let _ = std::fs::remove_file(&path);
        assert!(ok && count == calls + warmup + 2);
        Some(ms)
    } else {
        None
    };
    report(times, warmup, spikes, verify_ms);
}

fn ncp2_client(mut args: Vec<String>) {
    let with_transcript = args.first().is_some_and(|a| a == "--transcript");
    if with_transcript {
        args.remove(0);
    }
    let calls: usize = args[0].parse().expect("calls");
    let warmup: usize = args[1].parse().expect("warmup");
    let spikes: usize = args[2].parse().expect("spikes");
    assert_eq!(args[3], "--");
    let mut command = Command::new(&args[4]);
    command.args(&args[5..]);

    let tpath = with_transcript.then(|| temp_transcript("ncp2-rs-tr"));
    let tap = tpath
        .as_ref()
        .map(|p| Arc::new(Tap::create_buffered(p).expect("tap")));
    let mut channel = ncp::spawn(command).expect("spawn");
    if let Some(t) = tap.as_ref() {
        channel = channel.with_tap(t.clone());
    }
    let contract = Contract::from_bytes(CONTRACT.to_vec()).expect("contract");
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

    let verify_ms = if let (Some(t), Some(path)) = (tap, tpath) {
        t.close().expect("tap close");
        let t0 = Instant::now();
        let rep = verify_ncp_transcript(&path, None).expect("verify");
        let ms = t0.elapsed().as_secs_f64() * 1000.0;
        let _ = std::fs::remove_file(&path);
        assert!(rep.ok() && rep.sessions.len() == 1 && rep.sessions[0].complete);
        Some(ms)
    } else {
        None
    };
    report(times, warmup, spikes, verify_ms);
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    match args[1].as_str() {
        "self-test" => self_test(),
        "sloc" => count_sloc(),
        "diy-server" => diy_server(&args[2]),
        "diy-client" => diy_client(&args[2..]),
        "ncp2-client" => ncp2_client(args[2..].to_vec()),
        other => panic!("unknown command: {other}"),
    }
}
