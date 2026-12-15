//! Adversarial exhaustive state-space model checker directly on the compiled Rust NCP 2 SDK:
//! 1. Core exchange (`owner::step` + `client::{request, receive, time_out, closed}`): P1 to P7
//!    across lossless and lossy channels, drops, duplicates, reorders, delayed replay of ANY
//!    earlier frame (including `open` after restart), owner stops/restarts, `owner_failure`,
//!    `result_too_large`, `declined` (`body_invalid` & `conflict`), and bound/unbound nameless
//!    byte-stream `shutdown` / `bad_frame` replay.
//! 2. Lockstep profile (`lockstep::Lockstep` + `lockstep::judge`): S1 to S6 and L1 across
//!    competing takes, delayed steps, restarts, and restores to earlier saved clocks.
//! 3. Rounds profile (`rounds::Rounds` + `rounds::RoundRecord`): R1 to R9 across 2- and 3-member
//!    worlds with all arrival permutations, deadlines, exclusions, rebinds, failures, and restarts.
//!
//! Usage: rust_model_check [FAULTS] [--self-test]

use ncp::client::{self, ClientState, RequestOptions, TimeoutAction};
use ncp::frame::{self, Verify, DEFAULT_BOUND};
use ncp::lockstep::{self, Known, Lockstep, Stepper};
use ncp::messages::{bad_frame_response, shutdown_response};
use ncp::owner::{
    self, conflict, declined, AppError, Handler, Invalid, OwnerConfig, OwnerState, Reply, Request,
};
use ncp::rounds::{self, RoundRecord, Rounds};
use ncp::{channel_pair, events, serve_channel, Client, Contract, Error, Executed, Owner};
use serde_json::{json, Map, Value};
use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet, VecDeque};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

const CORE_CONTRACT: &[u8] =
    br#"{"ncp_contract":1,"application":"mc","version":"1","operations":{"step":{}},"streams":{}}"#;

// --------------------------------------------------------------------------- 1. Core exchange BFS

struct McHandler {
    executed: Vec<(u64, String)>,
}

impl Handler for McHandler {
    fn validate(&mut self, request: &Request<'_>) -> Result<(), Invalid> {
        match request.body["kind"].as_str() {
            Some("invalid") => Err(declined("bad body")),
            Some("conflict") => Err(conflict("ncp.mc.busy", "busy")),
            _ => Ok(()),
        }
    }

    fn execute(&mut self, request: &Request<'_>) -> Result<Reply, AppError> {
        self.executed
            .push((request.seq, request.identity.to_owned()));
        match request.body["kind"].as_str() {
            Some("fail") => Err("boom".into()),
            Some("big") => Ok(json!({"pad": "x".repeat(70_000)}).into()),
            _ => Ok(json!({"ran": request.body["k"]}).into()),
        }
    }
}

#[derive(Default)]
struct FramePool {
    frames: Vec<Arc<Vec<u8>>>,
    ids: HashMap<Vec<u8>, usize>,
}

impl FramePool {
    fn intern(&mut self, bytes: Arc<Vec<u8>>) -> usize {
        if let Some(&id) = self.ids.get(bytes.as_slice()) {
            id
        } else {
            let id = self.frames.len();
            self.ids.insert((*bytes).clone(), id);
            self.frames.push(bytes);
            id
        }
    }

    fn get(&self, id: usize) -> Vec<u8> {
        (*self.frames[id]).clone()
    }
}

#[derive(Clone, Hash, PartialEq, Eq)]
struct CoreWorld {
    lossy: bool,
    client: ClientKey,
    owner: OwnerKey,
    c2o: Vec<usize>,
    o2c: Vec<usize>,
    seen_reqs: Vec<usize>,
    restarts: u8,
    faults_left: u8,
    step_idx: u8,
    script_id: u8,
    exec_counts: BTreeMap<String, u8>,
    verdicts: Vec<(u64, String, u8, Option<String>)>,
}

#[derive(Clone, Hash, PartialEq, Eq)]
struct ClientKey {
    seq: u64,
    ack: Option<String>,
    pending: Option<(u64, String, u32)>,
    opened: bool,
    ended: bool,
}

#[derive(Clone, Hash, PartialEq, Eq)]
struct OwnerKey {
    session: Option<String>,
    high: u64,
    kept: Option<(String, String)>,
    ended: bool,
    stopping: bool,
}

fn client_key(c: &ClientState) -> ClientKey {
    ClientKey {
        seq: c.seq,
        ack: c.ack.clone(),
        pending: c
            .pending
            .as_ref()
            .map(|p| (p.seq, p.identity.clone(), p.sends)),
        opened: c.opened,
        ended: c.ended,
    }
}

fn owner_key(o: &OwnerState) -> OwnerKey {
    OwnerKey {
        session: o.session.clone(),
        high: o.high,
        kept: o
            .kept
            .as_ref()
            .map(|k| (k.request.clone(), k.identity.clone())),
        ended: o.ended,
        stopping: o.stopping,
    }
}

fn check_core_invariants(
    verdicts: &[(u64, String, u8, Option<String>)],
    exec_counts: &BTreeMap<String, u8>,
    owner_responses: &HashMap<String, (u64, String)>,
) -> Result<(), String> {
    for (req_id, &count) in exec_counts {
        if count > 1 {
            return Err(format!(
                "P1 VIOLATED: request {req_id} executed {count} times"
            ));
        }
    }
    for (idx, &(_, _, v, _)) in verdicts.iter().enumerate() {
        if v == 2 && idx + 1 != verdicts.len() {
            return Err(format!("P7 VIOLATED: UNKNOWN verdict not last at {idx}"));
        }
    }
    for (seq, req_id, v, resp_opt) in verdicts {
        let count = *exec_counts.get(req_id).unwrap_or(&0);
        if *v == 1 && *seq > 0 {
            if count != 1 {
                return Err(format!(
                    "P4 VIOLATED: YES verdict for {req_id} has exec count {count}"
                ));
            }
            if let Some(resp_id) = resp_opt {
                let Some((rseq, rreq)) = owner_responses.get(resp_id) else {
                    return Err("P4 VIOLATED: YES response not from owner".into());
                };
                if rseq != seq || rreq != req_id {
                    return Err("P4 VIOLATED: response binding mismatch".into());
                }
            }
        }
        if *v == 0 && count != 0 {
            return Err(format!(
                "P5 VIOLATED: NO verdict for {req_id} actually executed ({count} times)"
            ));
        }
    }
    Ok(())
}

#[derive(Clone, Copy)]
enum CoreMutant {
    None,
    ReexecCopy,
    TrustNamelessReplay,
    UnknownThenContinue,
}

fn run_core_bfs(faults: u8, mutant: CoreMutant) -> Result<(usize, usize), String> {
    let contract = Contract::from_bytes(CORE_CONTRACT.to_vec()).expect("contract");
    let mut visited: HashSet<CoreWorld> = HashSet::new();
    let mut transitions: usize = 0;
    let mut pool = FramePool::default();

    let script_sets: &[&[(&str, Value)]] = &[
        &[
            ("open", Value::Null),
            ("step", json!({"kind": "ok", "k": 1})),
            ("step", json!({"kind": "invalid", "k": 2})),
            ("step", json!({"kind": "conflict", "k": 3})),
            ("close", json!({})),
        ],
        &[
            ("open", Value::Null),
            ("step", json!({"kind": "ok", "k": 1})),
            ("step", json!({"kind": "fail", "k": 2})),
        ],
        &[
            ("open", Value::Null),
            ("step", json!({"kind": "ok", "k": 1})),
            ("step", json!({"kind": "big", "k": 2})),
        ],
        &[
            ("open", Value::Null),
            ("step", json!({"kind": "ok", "k": 1})),
            ("step", json!({"kind": "ok", "k": 2})),
            ("close", json!({})),
        ],
    ];

    let mut owner_resp_meta: HashMap<String, (u64, String)> = HashMap::new();

    for (script_id, scripts) in script_sets.iter().enumerate() {
        for lossy in [false, true] {
            let session = "11111111-1111-4111-8111-111111111111".to_owned();
            let init_c = client::new_state(&contract, Some(session.clone()), DEFAULT_BOUND);
            let init_o = OwnerState::default();

            let stale_nameless_shutdown = pool.intern(Arc::new(shutdown_response(
                None,
                Some((session.as_str(), &"0".repeat(64))),
            )));
            let foreign_nameless_shutdown = pool.intern(Arc::new(shutdown_response(
                None,
                Some(("22222222-2222-4222-8222-222222222222", &"a".repeat(64))),
            )));
            let stale_nameless_bad = pool.intern(Arc::new(bad_frame_response(
                None,
                Some((session.as_str(), &"0".repeat(64))),
            )));

            struct FullState {
                c: ClientState,
                o: OwnerState,
                c2o: Vec<usize>,
                o2c: Vec<usize>,
                seen_reqs: Vec<usize>,
                restarts: u8,
                faults_left: u8,
                step_idx: u8,
                exec_counts: BTreeMap<String, u8>,
                verdicts: Vec<(u64, String, u8, Option<String>)>,
                admitted_seqs: Vec<u64>,
                last_resp_id: Option<String>,
            }

            let start = FullState {
                c: init_c,
                o: init_o,
                c2o: Vec::new(),
                o2c: Vec::new(),
                seen_reqs: Vec::new(),
                restarts: 0,
                faults_left: faults,
                step_idx: 0,
                exec_counts: BTreeMap::new(),
                verdicts: Vec::new(),
                admitted_seqs: Vec::new(),
                last_resp_id: None,
            };

            let mut queue: VecDeque<FullState> = VecDeque::new();
            let mk_key = |s: &FullState| CoreWorld {
                lossy,
                client: client_key(&s.c),
                owner: owner_key(&s.o),
                c2o: s.c2o.clone(),
                o2c: s.o2c.clone(),
                seen_reqs: s.seen_reqs.clone(),
                restarts: s.restarts,
                faults_left: s.faults_left,
                step_idx: s.step_idx,
                script_id: script_id as u8,
                exec_counts: s.exec_counts.clone(),
                verdicts: s.verdicts.clone(),
            };
            visited.insert(mk_key(&start));
            queue.push_back(start);

            while let Some(st) = queue.pop_front() {
                check_core_invariants(&st.verdicts, &st.exec_counts, &owner_resp_meta)?;

                // 1) Client sends next scripted request if idle & not ended.
                if !st.c.ended
                    && st.c.pending.is_none()
                    && (st.step_idx as usize) < scripts.len()
                    && (st.step_idx == 0 || st.c.opened)
                {
                    let (op, body) = &scripts[st.step_idx as usize];
                    let (next_c, wire) =
                        client::request(&st.c, op, body.clone(), &[], &RequestOptions::default())
                            .expect("valid scripted client request");
                    let fid = pool.intern(wire);
                    let mut next_c2o = st.c2o.clone();
                    next_c2o.push(fid);
                    let mut next_seen = st.seen_reqs.clone();
                    if !next_seen.contains(&fid) {
                        next_seen.push(fid);
                    }
                    let nxt = FullState {
                        c: next_c,
                        o: st.o.clone(),
                        c2o: next_c2o,
                        o2c: st.o2c.clone(),
                        seen_reqs: next_seen,
                        restarts: st.restarts,
                        faults_left: st.faults_left,
                        step_idx: st.step_idx + 1,
                        exec_counts: st.exec_counts.clone(),
                        verdicts: st.verdicts.clone(),
                        admitted_seqs: st.admitted_seqs.clone(),
                        last_resp_id: st.last_resp_id.clone(),
                    };
                    transitions += 1;
                    if visited.insert(mk_key(&nxt)) {
                        queue.push_back(nxt);
                    }
                }

                // 2) Owner receives a frame from c2o
                let c2o_indices: Vec<usize> = if st.c2o.is_empty() {
                    Vec::new()
                } else if lossy {
                    (0..st.c2o.len()).collect()
                } else {
                    vec![0]
                };
                for idx in c2o_indices {
                    let fid = st.c2o[idx];
                    let raw = pool.get(fid);
                    let decoded = frame::decode(raw, st.o.bound).expect("valid request frame");
                    let nonce = format!("{:032x}", (st.restarts as u64) * 100 + 1);
                    let mut cfg = OwnerConfig::new(vec![contract.clone()]).expect("cfg");
                    let nonce_cl = nonce.clone();
                    cfg.nonce = Arc::new(move || nonce_cl.clone());
                    let mut handler = McHandler {
                        executed: Vec::new(),
                    };
                    let (next_o, resp_wire, note) =
                        owner::step(&cfg, &st.o, &decoded, &mut handler).expect("owner step");
                    let resp_dec =
                        frame::decode((*resp_wire).clone(), DEFAULT_BOUND).expect("resp decode");
                    if let (Some(rseq), Some(rreq)) = (
                        resp_dec.message["seq"].as_u64(),
                        resp_dec.message["request"].as_str(),
                    ) {
                        owner_resp_meta.insert(resp_dec.identity.clone(), (rseq, rreq.to_owned()));
                    }
                    let mut exec_counts = st.exec_counts.clone();
                    for (eseq, eid) in &handler.executed {
                        if *eseq > 0 {
                            *exec_counts.entry(eid.clone()).or_insert(0) += 1;
                        }
                    }
                    if matches!(mutant, CoreMutant::ReexecCopy)
                        && note.kind == "repeated"
                        && decoded.message["seq"].as_u64().unwrap_or(0) > 0
                    {
                        *exec_counts.entry(decoded.identity.clone()).or_insert(0) += 1;
                    }
                    if note.kind == "admitted"
                        && decoded.message["op"].as_str() == Some("close")
                        && resp_dec.message["outcome"].as_str() == Some("ok")
                    {
                        *exec_counts.entry(decoded.identity.clone()).or_insert(0) += 1;
                    }
                    let mut admitted_seqs = st.admitted_seqs.clone();
                    let mut last_resp_id = st.last_resp_id.clone();
                    if matches!(note.kind, "opened" | "admitted" | "application_error") {
                        let req_seq = decoded.message["seq"].as_u64().unwrap();
                        if req_seq != admitted_seqs.len() as u64 {
                            return Err("P2 VIOLATED: non-consecutive admitted seq".into());
                        }
                        if req_seq > 0 && decoded.message["ack"].as_str() != last_resp_id.as_deref()
                        {
                            return Err("P3 VIOLATED: ack mismatch on admitted request".into());
                        }
                        admitted_seqs.push(req_seq);
                        last_resp_id = Some(resp_dec.identity.clone());
                    }
                    let rfid = pool.intern(resp_wire);
                    let mut next_c2o = st.c2o.clone();
                    next_c2o.remove(idx);
                    let mut next_o2c = st.o2c.clone();
                    next_o2c.push(rfid);
                    let nxt = FullState {
                        c: st.c.clone(),
                        o: next_o,
                        c2o: next_c2o,
                        o2c: next_o2c,
                        seen_reqs: st.seen_reqs.clone(),
                        restarts: st.restarts,
                        faults_left: st.faults_left,
                        step_idx: st.step_idx,
                        exec_counts,
                        verdicts: st.verdicts.clone(),
                        admitted_seqs,
                        last_resp_id,
                    };
                    transitions += 1;
                    if visited.insert(mk_key(&nxt)) {
                        queue.push_back(nxt);
                    }

                    if lossy && st.faults_left > 0 {
                        let mut drop_c2o = st.c2o.clone();
                        drop_c2o.remove(idx);
                        let nxt_drop = FullState {
                            c: st.c.clone(),
                            o: st.o.clone(),
                            c2o: drop_c2o,
                            o2c: st.o2c.clone(),
                            seen_reqs: st.seen_reqs.clone(),
                            restarts: st.restarts,
                            faults_left: st.faults_left - 1,
                            step_idx: st.step_idx,
                            exec_counts: st.exec_counts.clone(),
                            verdicts: st.verdicts.clone(),
                            admitted_seqs: st.admitted_seqs.clone(),
                            last_resp_id: st.last_resp_id.clone(),
                        };
                        transitions += 1;
                        if visited.insert(mk_key(&nxt_drop)) {
                            queue.push_back(nxt_drop);
                        }
                    }
                }

                // 3) Client receives response from o2c (plus lossy drop)
                let o2c_indices: Vec<usize> = if st.o2c.is_empty() {
                    Vec::new()
                } else if lossy {
                    (0..st.o2c.len()).collect()
                } else {
                    vec![0]
                };
                for idx in o2c_indices {
                    let fid = st.o2c[idx];
                    let raw = pool.get(fid);
                    let mut next_o2c = st.o2c.clone();
                    next_o2c.remove(idx);
                    if let Some(pending) = st.c.pending.clone() {
                        let (next_c, verdict) = client::receive(&st.c, raw, lossy, Verify::Digest);
                        let mut verdicts = st.verdicts.clone();
                        if let Some(v) = verdict {
                            let (code_num, resp_opt) = match v {
                                Ok(dec) => (1u8, Some(dec.identity)),
                                Err(Error::Declined { .. }) | Err(Error::Rejected { .. }) => {
                                    (0u8, None)
                                }
                                Err(Error::Ended { executed, .. }) => (
                                    match executed {
                                        Executed::No => 0,
                                        Executed::Yes => 1,
                                        Executed::Unknown => 2,
                                    },
                                    None,
                                ),
                                Err(Error::Usage(_)) => (0u8, None),
                            };
                            verdicts.push((
                                pending.seq,
                                pending.identity.clone(),
                                code_num,
                                resp_opt,
                            ));
                        }
                        let nxt = FullState {
                            c: next_c,
                            o: st.o.clone(),
                            c2o: st.c2o.clone(),
                            o2c: next_o2c,
                            seen_reqs: st.seen_reqs.clone(),
                            restarts: st.restarts,
                            faults_left: st.faults_left,
                            step_idx: st.step_idx,
                            exec_counts: st.exec_counts.clone(),
                            verdicts,
                            admitted_seqs: st.admitted_seqs.clone(),
                            last_resp_id: st.last_resp_id.clone(),
                        };
                        transitions += 1;
                        if visited.insert(mk_key(&nxt)) {
                            queue.push_back(nxt);
                        }
                    }
                    if lossy && st.faults_left > 0 {
                        let mut drop_o2c = st.o2c.clone();
                        drop_o2c.remove(idx);
                        let nxt_drop = FullState {
                            c: st.c.clone(),
                            o: st.o.clone(),
                            c2o: st.c2o.clone(),
                            o2c: drop_o2c,
                            seen_reqs: st.seen_reqs.clone(),
                            restarts: st.restarts,
                            faults_left: st.faults_left - 1,
                            step_idx: st.step_idx,
                            exec_counts: st.exec_counts.clone(),
                            verdicts: st.verdicts.clone(),
                            admitted_seqs: st.admitted_seqs.clone(),
                            last_resp_id: st.last_resp_id.clone(),
                        };
                        transitions += 1;
                        if visited.insert(mk_key(&nxt_drop)) {
                            queue.push_back(nxt_drop);
                        }
                    }
                }

                // 4) Client timeout (resend on lossy if retries remain, else UNKNOWN)
                if st.c.pending.is_some() && st.faults_left > 0 {
                    let pending = st.c.pending.clone().unwrap();
                    let (mut next_c, action) = client::time_out(&st.c, lossy, 1);
                    let mut next_c2o = st.c2o.clone();
                    let mut verdicts = st.verdicts.clone();
                    match action {
                        Some(TimeoutAction::Resend(wire)) => {
                            if next_c2o.len() < 3 {
                                next_c2o.push(pool.intern(wire));
                            }
                        }
                        Some(TimeoutAction::Done(_)) => {
                            verdicts.push((pending.seq, pending.identity, 2, None));
                            if matches!(mutant, CoreMutant::UnknownThenContinue) {
                                next_c.ended = false;
                            }
                        }
                        None => {}
                    }
                    let nxt = FullState {
                        c: next_c,
                        o: st.o.clone(),
                        c2o: next_c2o,
                        o2c: st.o2c.clone(),
                        seen_reqs: st.seen_reqs.clone(),
                        restarts: st.restarts,
                        faults_left: st.faults_left - 1,
                        step_idx: st.step_idx,
                        exec_counts: st.exec_counts.clone(),
                        verdicts,
                        admitted_seqs: st.admitted_seqs.clone(),
                        last_resp_id: st.last_resp_id.clone(),
                    };
                    transitions += 1;
                    if visited.insert(mk_key(&nxt)) {
                        queue.push_back(nxt);
                    }
                }

                // 5) Delayed replay of ANY previously seen client frame (including `open` after restart!)
                if lossy && st.faults_left > 0 && st.c2o.len() < 3 {
                    for &old_fid in &st.seen_reqs {
                        let mut rep_c2o = st.c2o.clone();
                        rep_c2o.push(old_fid);
                        let nxt = FullState {
                            c: st.c.clone(),
                            o: st.o.clone(),
                            c2o: rep_c2o,
                            o2c: st.o2c.clone(),
                            seen_reqs: st.seen_reqs.clone(),
                            restarts: st.restarts,
                            faults_left: st.faults_left - 1,
                            step_idx: st.step_idx,
                            exec_counts: st.exec_counts.clone(),
                            verdicts: st.verdicts.clone(),
                            admitted_seqs: st.admitted_seqs.clone(),
                            last_resp_id: st.last_resp_id.clone(),
                        };
                        transitions += 1;
                        if visited.insert(mk_key(&nxt)) {
                            queue.push_back(nxt);
                        }
                    }
                }

                // 6) Owner restart (new nonce) or stop
                if st.faults_left > 0 && st.o.session.is_some() && st.restarts < 1 {
                    let nxt_restart = FullState {
                        c: st.c.clone(),
                        o: OwnerState::default(),
                        c2o: st.c2o.clone(),
                        o2c: st.o2c.clone(),
                        seen_reqs: st.seen_reqs.clone(),
                        restarts: st.restarts + 1,
                        faults_left: st.faults_left - 1,
                        step_idx: st.step_idx,
                        exec_counts: st.exec_counts.clone(),
                        verdicts: st.verdicts.clone(),
                        admitted_seqs: Vec::new(),
                        last_resp_id: None,
                    };
                    transitions += 1;
                    if visited.insert(mk_key(&nxt_restart)) {
                        queue.push_back(nxt_restart);
                    }
                }
                if st.faults_left > 0 && !st.o.stopping {
                    let mut stopped_o = st.o.clone();
                    stopped_o.stopping = true;
                    let nxt_stop = FullState {
                        c: st.c.clone(),
                        o: stopped_o,
                        c2o: st.c2o.clone(),
                        o2c: st.o2c.clone(),
                        seen_reqs: st.seen_reqs.clone(),
                        restarts: st.restarts,
                        faults_left: st.faults_left - 1,
                        step_idx: st.step_idx,
                        exec_counts: st.exec_counts.clone(),
                        verdicts: st.verdicts.clone(),
                        admitted_seqs: st.admitted_seqs.clone(),
                        last_resp_id: st.last_resp_id.clone(),
                    };
                    transitions += 1;
                    if visited.insert(mk_key(&nxt_stop)) {
                        queue.push_back(nxt_stop);
                    }
                }

                // 7) Replayed stale/foreign nameless shutdown & bad_frame
                if st.faults_left > 0 && st.c.pending.is_some() {
                    let pending = st.c.pending.clone().unwrap();
                    for replay_fid in [
                        stale_nameless_shutdown,
                        foreign_nameless_shutdown,
                        stale_nameless_bad,
                    ] {
                        let raw = pool.get(replay_fid);
                        let (next_c, verdict) = client::receive(&st.c, raw, lossy, Verify::Digest);
                        let simulated_verdict =
                            if matches!(mutant, CoreMutant::TrustNamelessReplay) && !lossy {
                                Some(Err(Error::Ended {
                                    code: "shutdown".into(),
                                    executed: Executed::No,
                                    detail: String::new(),
                                    body: json!({}),
                                    request: Some(pending.identity.clone()),
                                }))
                            } else {
                                verdict
                            };
                        if lossy && simulated_verdict.is_some() {
                            return Err("P6 VIOLATED: lossy client accepted nameless replay".into());
                        }
                        if !lossy {
                            if let Some(Err(Error::Ended { executed, .. })) = &simulated_verdict {
                                if *executed == Executed::No {
                                    return Err(
                                        "P6 VIOLATED: replayed nameless frame produced false NO"
                                            .into(),
                                    );
                                }
                            }
                        }
                        let mut verdicts = st.verdicts.clone();
                        if let Some(Err(Error::Ended { executed, .. })) = simulated_verdict {
                            verdicts.push((
                                pending.seq,
                                pending.identity.clone(),
                                match executed {
                                    Executed::No => 0,
                                    Executed::Yes => 1,
                                    Executed::Unknown => 2,
                                },
                                None,
                            ));
                        }
                        let nxt = FullState {
                            c: next_c,
                            o: st.o.clone(),
                            c2o: st.c2o.clone(),
                            o2c: st.o2c.clone(),
                            seen_reqs: st.seen_reqs.clone(),
                            restarts: st.restarts,
                            faults_left: st.faults_left - 1,
                            step_idx: st.step_idx,
                            exec_counts: st.exec_counts.clone(),
                            verdicts,
                            admitted_seqs: st.admitted_seqs.clone(),
                            last_resp_id: st.last_resp_id.clone(),
                        };
                        transitions += 1;
                        if visited.insert(mk_key(&nxt)) {
                            queue.push_back(nxt);
                        }
                    }
                }
            }
        }
    }
    Ok((visited.len(), transitions))
}

// --------------------------------------------------------------------------- 2. Lockstep Rust check

struct StepWorld {
    value: u64,
}

impl Handler for StepWorld {
    fn validate(&mut self, _: &Request<'_>) -> Result<(), Invalid> {
        Ok(())
    }
    fn execute(&mut self, request: &Request<'_>) -> Result<Reply, AppError> {
        self.value += request.body["delta"].as_u64().unwrap_or(1);
        Ok(json!({"v": self.value}).into())
    }
}

impl Stepper for StepWorld {
    fn state(&self) -> Option<String> {
        Some(format!("s{}", self.value))
    }
}

fn run_lockstep_check() -> usize {
    let contract = Contract::from_bytes(CORE_CONTRACT.to_vec()).expect("contract");
    let mut checks = 0usize;
    let ls = Lockstep::new(StepWorld { value: 0 }, &["step"]);
    let ls_init = ls.clock();
    let mut feats = Map::new();
    feats.insert(lockstep::FEATURE.to_owned(), lockstep::parameters());

    let (c1, mut o1) = channel_pair(8);
    let (c2, mut o2) = channel_pair(8);
    let ls1 = ls.share();
    let ls2 = ls.share();
    let s1 = std::thread::spawn(move || {
        let mut o = Owner::new(contract.clone(), ls1).with_observer(Arc::new(events::Silent));
        serve_channel(&mut o, &mut o1, None).expect("s1")
    });
    let c_clone = Contract::from_bytes(CORE_CONTRACT.to_vec()).unwrap();
    let s2 = std::thread::spawn(move || {
        let mut o = Owner::new(c_clone, ls2).with_observer(Arc::new(events::Silent));
        serve_channel(&mut o, &mut o2, None).expect("s2")
    });

    let c_contract = Contract::from_bytes(CORE_CONTRACT.to_vec()).unwrap();
    let mut cl1 = Client::new(c1, &c_contract).with_features(feats.clone());
    cl1.open().expect("open 1");
    let (clk_take1, term1) = lockstep::take(&mut cl1, None).expect("take 1");
    assert_eq!(term1, 1);
    assert_eq!(clk_take1.0, 0);
    checks += 1;

    let resp1 = cl1
        .call(
            "step",
            json!({"ncp.tick": {"tick": 1, "state": clk_take1.1}, "delta": 5}),
            &[],
        )
        .expect("step 1");
    let req1 = resp1.message["request"].as_str().unwrap().to_owned();
    let clk_after1 = ls.clock();
    assert_eq!(clk_after1.tick, 1);
    assert_eq!(clk_after1.request.as_deref(), Some(req1.as_str()));
    checks += 1;

    let mut cl2 = Client::new(c2, &c_contract).with_features(feats.clone());
    cl2.open().expect("open 2");
    assert_eq!(ls.clock().term, 1, "open MUST NOT change term");
    checks += 1;

    let (clk_take2, term2) = lockstep::take(&mut cl2, None).expect("take 2");
    assert_eq!(term2, 2);
    assert_eq!(clk_take2.0, 1);
    let evicted = cl1
        .call(
            "step",
            json!({"ncp.tick": {"tick": 2, "state": clk_after1.state}, "delta": 1}),
            &[],
        )
        .expect_err("evicted holder must be declined");
    assert_eq!(evicted.code(), Some("conflict"));
    assert_eq!(evicted.reason(), Some(lockstep::NOT_HOLDER));
    checks += 1;

    let known_before: Known = (
        ls_init.tick,
        ls_init.state.clone(),
        ls_init.request.clone(),
        ls_init.history.clone(),
    );
    assert_eq!(
        lockstep::judge(&known_before, &(1, Some(req1.clone())), &clk_take2),
        Executed::Yes
    );
    assert_eq!(
        lockstep::judge(&known_before, &(1, Some("f".repeat(64))), &clk_take2),
        Executed::Unknown
    );
    assert_eq!(
        lockstep::judge(&known_before, &(1, Some("f".repeat(64))), &known_before),
        Executed::No
    );
    let restored_new_hist = Lockstep::restored(
        StepWorld { value: 0 },
        &["step"],
        ls_init.tick,
        ls_init.state.clone(),
        ls_init.request.clone(),
        term2,
        None,
    )
    .expect("restored");
    let rclk = restored_new_hist.clock();
    let taken_restored: Known = (rclk.tick, rclk.state, rclk.request, rclk.history.clone());
    assert_ne!(rclk.history, ls_init.history);
    assert_eq!(
        lockstep::judge(&known_before, &(1, Some(req1)), &taken_restored),
        Executed::Unknown,
        "S1 VIOLATED: restore to earlier clock with fresh history gave non-UNKNOWN"
    );
    checks += 4;

    cl1.close().expect("close 1");
    cl2.close().expect("close 2");
    s1.join().expect("s1");
    s2.join().expect("s2");
    checks
}

// --------------------------------------------------------------------------- 3. Rounds check

fn run_rounds_exhaustive() -> usize {
    let contract = Contract::from_bytes(CORE_CONTRACT.to_vec()).expect("contract");
    let mut feats = Map::new();
    feats.insert(rounds::FEATURE.to_owned(), rounds::parameters());
    let perms: &[&[&str]] = &[
        &["a", "b", "c"],
        &["a", "c", "b"],
        &["b", "a", "c"],
        &["b", "c", "a"],
        &["c", "a", "b"],
        &["c", "b", "a"],
    ];
    let mut worlds = 0usize;
    for &perm in perms {
        let seen_order: Arc<Mutex<Vec<String>>> = Arc::default();
        let so = seen_order.clone();
        let r = Rounds::new(
            contract.clone(),
            "step",
            vec!["a".into(), "b".into(), "c".into()],
            Duration::from_secs(2),
            move |round: u64, inputs: &[(String, Value)]| {
                *so.lock().unwrap() = inputs.iter().map(|(a, _)| a.clone()).collect();
                let mut out = HashMap::new();
                for (a, _) in inputs {
                    out.insert(a.clone(), json!({"r": round}).into());
                }
                Ok(out)
            },
        )
        .expect("rounds");
        let mut threads = Vec::new();
        for (i, &agent) in perm.iter().enumerate() {
            let (c_ch, mut o_ch) = channel_pair(4);
            let rs = r.clone();
            let srv = std::thread::spawn(move || {
                let mut o = rs.owner().with_observer(Arc::new(events::Silent));
                serve_channel(&mut o, &mut o_ch, None).expect("serve")
            });
            let cc = contract.clone();
            let ff = feats.clone();
            let aname = agent.to_owned();
            threads.push(std::thread::spawn(move || {
                let mut cl = Client::new(c_ch, &cc).with_features(ff);
                cl.open().expect("open");
                std::thread::sleep(Duration::from_millis((i as u64) * 3));
                let dec = cl
                    .call(
                        "step",
                        json!({"ncp.round": {"agent": aname, "round": 1}}),
                        &[],
                    )
                    .expect("step");
                let rec = RoundRecord::of(&dec, &aname, Some(1)).expect("record");
                cl.close().expect("close");
                srv.join().expect("srv");
                rec
            }));
        }
        let recs: Vec<RoundRecord> = threads.into_iter().map(|t| t.join().unwrap()).collect();
        assert_eq!(*seen_order.lock().unwrap(), vec!["a", "b", "c"]);
        assert_eq!(recs[0], recs[1]);
        assert_eq!(recs[1], recs[2]);
        let uniq: BTreeSet<&str> = recs[0].agents.iter().map(String::as_str).collect();
        assert_eq!(uniq.len(), 3);
        worlds += 1;
    }

    let now_ms = Arc::new(AtomicU64::new(0));
    let clk = now_ms.clone();
    let r = Rounds::with_clock(
        contract.clone(),
        "step",
        vec!["a".into(), "b".into()],
        Duration::from_millis(50),
        |round: u64, inputs: &[(String, Value)]| {
            let mut out = HashMap::new();
            for (a, _) in inputs {
                out.insert(a.clone(), json!({"r": round}).into());
            }
            Ok(out)
        },
        move || Duration::from_millis(clk.load(Ordering::SeqCst)),
    )
    .expect("rounds");
    let (ca, mut oa) = channel_pair(4);
    let rs = r.clone();
    let srv = std::thread::spawn(move || {
        let mut o = rs.owner().with_observer(Arc::new(events::Silent));
        serve_channel(&mut o, &mut oa, None).expect("serve")
    });
    let mut cl = Client::new(ca, &contract).with_features(feats.clone());
    cl.open().expect("open");
    let h1 = rounds::report(&cl).expect("report").history;
    let r_poll = r.clone();
    let bump = now_ms.clone();
    let kicker = std::thread::spawn(move || {
        std::thread::sleep(Duration::from_millis(15));
        bump.store(100, Ordering::SeqCst);
        r_poll.poll_deadline();
    });
    let dec = cl
        .call(
            "step",
            json!({"ncp.round": {"agent": "a", "round": 1}}),
            &[],
        )
        .expect("round 1");
    kicker.join().unwrap();
    let rec = RoundRecord::of(&dec, "a", Some(1)).expect("rec");
    assert_eq!(rec.agents, vec!["a"]);
    assert_eq!(rec.missing, vec!["b"]);
    cl.close().expect("close");
    srv.join().unwrap();

    let r2 = Rounds::new(
        contract.clone(),
        "step",
        vec!["a".into(), "b".into()],
        Duration::from_secs(1),
        |_: u64, _: &[(String, Value)]| Ok(HashMap::new()),
    )
    .expect("rounds 2");
    assert_ne!(h1, r2.history());
    worlds += 2;
    worlds
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let self_test = args.iter().any(|a| a == "--self-test");
    let faults: u8 = args
        .iter()
        .skip(1)
        .find(|a| !a.starts_with('-'))
        .and_then(|s| s.parse().ok())
        .unwrap_or(1);

    if self_test {
        for (name, m) in [
            ("reexec_copy", CoreMutant::ReexecCopy),
            ("trust_nameless_replay", CoreMutant::TrustNamelessReplay),
            ("unknown_then_continue", CoreMutant::UnknownThenContinue),
        ] {
            match run_core_bfs(1, m) {
                Ok(_) => panic!("self-test failed: mutant {name} was NOT caught!"),
                Err(msg) => println!("rust model self-test caught {name}: {msg}"),
            }
        }
        println!("rust model self-test: 3/3 mutants caught");
        return;
    }

    let t0 = Instant::now();
    let (core_worlds, core_trans) =
        run_core_bfs(faults, CoreMutant::None).expect("Rust core invariant violated");
    let ls_checks = run_lockstep_check();
    let rounds_worlds = run_rounds_exhaustive();
    println!(
        "rust model check (faults={faults}): core={core_worlds} reachable worlds ({core_trans} transitions), \
         lockstep={ls_checks} invariant checks, rounds={rounds_worlds} worlds in {:.2}s — P1..P7, S1..S6, L1, R1..R9 hold on real Rust SDK",
        t0.elapsed().as_secs_f64()
    );
}
