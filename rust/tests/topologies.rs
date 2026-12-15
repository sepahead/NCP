//! Rust rounds profile conformance tests and flexible multi-network / multi-agent / multi-part
//! embodied simulation topology tests.

use ncp::rounds::{self, RoundRecord, Rounds};
use ncp::{
    call_all, channel_pair, events, serve_channel, serve_tcp, AppError, Array, Channel, Client,
    Contract, Executed, Handler, Invalid, Limits, Owner, Reply, Request, Tap, TappedChannel,
};
use serde_json::{json, Map, Value};
use std::collections::HashMap;
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Arc, Barrier, Mutex};
use std::time::Duration;

const WORLD_CONTRACT: &[u8] = br#"{"ncp_contract":1,"application":"world","version":"1","operations":{"step":{}},"streams":{}}"#;
const PART_CONTRACT: &[u8] = br#"{"ncp_contract":1,"application":"part","version":"1","operations":{"sense":{},"act":{}},"streams":{}}"#;

fn world_contract() -> Contract {
    Contract::from_bytes(WORLD_CONTRACT.to_vec()).expect("world contract")
}

fn part_contract() -> Contract {
    Contract::from_bytes(PART_CONTRACT.to_vec()).expect("part contract")
}

fn quiet() -> Arc<dyn events::Observer> {
    Arc::new(events::Silent)
}

fn rounds_features() -> Map<String, Value> {
    let mut f = Map::new();
    f.insert(rounds::FEATURE.to_owned(), rounds::parameters());
    f
}

// --------------------------------------------------------------------------- Rust Rounds conformance

#[test]
fn rust_rounds_order_record_arrays_and_rule_5_1_declines() {
    let applied_orders: Arc<Mutex<Vec<Vec<String>>>> = Arc::default();
    let seen = applied_orders.clone();
    let rounds = Rounds::new(
        world_contract(),
        "step",
        vec!["a".into(), "b".into(), "c".into()],
        Duration::from_secs(2),
        move |round: u64, inputs: &[(String, Value)]| {
            seen.lock()
                .unwrap()
                .push(inputs.iter().map(|(a, _)| a.clone()).collect());
            let mut out = HashMap::new();
            for (idx, (agent, body)) in inputs.iter().enumerate() {
                let spikes = Array::from_u32(&[round as u32, idx as u32]);
                let reply = Reply {
                    body: json!({
                        "round": round,
                        "echo": body["cmd"],
                        "spikes": spikes.reference(0),
                    }),
                    arrays: vec![spikes],
                };
                out.insert(agent.clone(), reply);
            }
            Ok(out)
        },
    )
    .expect("rounds");

    // 1) Session without ncp.rounds feature gets body_invalid + ncp.rounds.feature
    let (c_nf, mut o_nf) = channel_pair(8);
    let r_nf = rounds.clone();
    let t_nf = std::thread::spawn(move || {
        let mut owner = r_nf.owner().with_observer(quiet());
        serve_channel(&mut owner, &mut o_nf, None).expect("serve")
    });
    let mut cl_nf = Client::new(c_nf, &world_contract());
    cl_nf.open().expect("open");
    assert!(rounds::report(&cl_nf).is_err());
    let err = cl_nf
        .call(
            "step",
            json!({"ncp.round": {"agent": "a", "round": 1}}),
            &[],
        )
        .expect_err("must decline without feature");
    assert_eq!(err.code(), Some("body_invalid"));
    assert_eq!(err.reason(), Some(rounds::NO_FEATURE));
    cl_nf.close().expect("close");
    t_nf.join().expect("join");

    // 2) Unknown member, bad round number, and out-of-order arrivals (c, b, a -> applied as a, b, c)
    let barrier = Arc::new(Barrier::new(3));
    let mut handles = Vec::new();
    for (order_idx, name) in ["c", "b", "a"].into_iter().enumerate() {
        let (c_ch, mut o_ch) = channel_pair(8);
        let r_srv = rounds.clone();
        let srv = std::thread::spawn(move || {
            let mut owner = r_srv.owner().with_observer(quiet());
            serve_channel(&mut owner, &mut o_ch, None).expect("serve")
        });
        let b = barrier.clone();
        let agent = name.to_owned();
        let h = std::thread::spawn(move || {
            let mut cl = Client::new(c_ch, &world_contract()).with_features(rounds_features());
            cl.open().expect("open");
            let rep = rounds::report(&cl).expect("report");
            assert_eq!(rep.rev, rounds::REVISION);
            assert_eq!(rep.closed, 0);
            if agent == "c" {
                let err = cl
                    .call(
                        "step",
                        json!({"ncp.round": {"agent": "ghost", "round": 1}}),
                        &[],
                    )
                    .expect_err("unknown member");
                assert_eq!(err.code(), Some("body_invalid"));
                assert_eq!(err.reason(), Some(rounds::UNKNOWN_MEMBER));
                let err2 = cl
                    .call(
                        "step",
                        json!({"ncp.round": {"agent": "c", "round": 5}}),
                        &[],
                    )
                    .expect_err("wrong round");
                assert_eq!(err2.code(), Some("conflict"));
                assert_eq!(err2.reason(), Some(rounds::NOT_OPEN));
            }
            b.wait();
            // Stagger so c arrives first, then b, then a (reverse of declared order a, b, c)
            std::thread::sleep(Duration::from_millis((order_idx as u64) * 15));
            let decoded = cl
                .call(
                    "step",
                    json!({"ncp.round": {"agent": agent, "round": 1}, "cmd": order_idx}),
                    &[],
                )
                .expect("round 1");
            // Application binary array at index 0 is intact alongside ncp.round_record array at index 1!
            let spikes = decoded.array_u32(0).expect("spikes array");
            assert_eq!(spikes[0], 1);
            let rec = RoundRecord::of(&decoded, &agent, Some(1)).expect("record");
            cl.close().expect("close");
            srv.join().expect("srv");
            rec
        });
        handles.push(h);
    }
    let recs: Vec<RoundRecord> = handles
        .into_iter()
        .map(|h| h.join().expect("agent"))
        .collect();
    assert_eq!(recs[0], recs[1]);
    assert_eq!(recs[1], recs[2]);
    assert_eq!(recs[0].agents, vec!["a", "b", "c"]);
    assert!(recs[0].missing.is_empty());
    assert_eq!(applied_orders.lock().unwrap()[0], vec!["a", "b", "c"]);
    assert_eq!(rounds.closed(), 1);
}

#[test]
fn rust_rounds_exclusion_session_rebind_and_failure_finality() {
    let now_ms = Arc::new(AtomicU64::new(0));
    let clk = now_ms.clone();
    let fail_round = Arc::new(AtomicU64::new(0));
    let fr = fail_round.clone();
    let rounds = Rounds::with_clock(
        world_contract(),
        "step",
        vec!["a".into(), "b".into()],
        Duration::from_millis(100),
        move |round: u64, inputs: &[(String, Value)]| {
            if fr.load(Ordering::SeqCst) == round {
                return Err("boom".into());
            }
            let mut out = HashMap::new();
            for (agent, _) in inputs {
                out.insert(agent.clone(), json!({"ok": round}).into());
            }
            Ok(out)
        },
        move || Duration::from_millis(clk.load(Ordering::SeqCst)),
    )
    .expect("rounds");

    // Round 1: only "a" sends; advance clock past deadline -> "b" is excluded permanently.
    let (ca, mut oa) = channel_pair(8);
    let r1 = rounds.clone();
    let sa = std::thread::spawn(move || {
        let mut owner = r1.owner().with_observer(quiet());
        serve_channel(&mut owner, &mut oa, None).expect("serve a")
    });
    let mut cla = Client::new(ca, &world_contract()).with_features(rounds_features());
    cla.open().expect("open a");
    let clk_bump = now_ms.clone();
    let r_poll = rounds.clone();
    let kicker = std::thread::spawn(move || {
        std::thread::sleep(Duration::from_millis(25));
        clk_bump.store(150, Ordering::SeqCst);
        r_poll.poll_deadline();
    });
    let d1 = cla
        .call(
            "step",
            json!({"ncp.round": {"agent": "a", "round": 1}}),
            &[],
        )
        .expect("round 1");
    kicker.join().expect("kicker");
    let rec1 = RoundRecord::of(&d1, "a", Some(1)).expect("rec1");
    assert_eq!(rec1.agents, vec!["a"]);
    assert_eq!(rec1.missing, vec!["b"]);
    assert_eq!(rounds.excluded().get("b"), Some(&1));
    // Close "a"'s session -> releases binding so a new session can bind "a" for round 2!
    cla.close().expect("close a");
    sa.join().expect("sa");

    // "b" tries to enter round 2 -> permanently excluded with missed: 1
    let (cb, mut ob) = channel_pair(8);
    let r2 = rounds.clone();
    let sb = std::thread::spawn(move || {
        let mut owner = r2.owner().with_observer(quiet());
        serve_channel(&mut owner, &mut ob, None).expect("serve b")
    });
    let mut clb = Client::new(cb, &world_contract()).with_features(rounds_features());
    clb.open().expect("open b");
    let err_ex = clb
        .call(
            "step",
            json!({"ncp.round": {"agent": "b", "round": 2}}),
            &[],
        )
        .expect_err("b excluded");
    assert_eq!(err_ex.code(), Some("conflict"));
    assert_eq!(err_ex.reason(), Some(rounds::EXCLUDED));
    clb.close().expect("close b");
    sb.join().expect("sb");

    // Round 2: new session for "a" succeeds immediately without waiting for excluded "b",
    // then round 3 fails -> ends with owner_failure and round 4 is permanently STOPPED.
    fail_round.store(3, Ordering::SeqCst);
    let (ca2, mut oa2) = channel_pair(8);
    let r3 = rounds.clone();
    let sa2 = std::thread::spawn(move || {
        let mut owner = r3.owner().with_observer(quiet());
        serve_channel(&mut owner, &mut oa2, None).expect("serve a2")
    });
    let mut cla2 = Client::new(ca2, &world_contract()).with_features(rounds_features());
    cla2.open().expect("open a2");
    let d2 = cla2
        .call(
            "step",
            json!({"ncp.round": {"agent": "a", "round": 2}}),
            &[],
        )
        .expect("round 2 immediate");
    assert_eq!(
        RoundRecord::of(&d2, "a", Some(2)).expect("rec2").agents,
        vec!["a"]
    );
    let err3 = cla2
        .call(
            "step",
            json!({"ncp.round": {"agent": "a", "round": 3}}),
            &[],
        )
        .expect_err("round 3 fails");
    assert_eq!(err3.code(), Some("owner_failure"));
    assert_eq!(err3.executed(), Executed::Unknown);
    drop(cla2);
    sa2.join().expect("sa2");
    assert!(rounds.failed());

    // Round 4 declined with STOPPED
    let (ca3, mut oa3) = channel_pair(8);
    let r4 = rounds.clone();
    let sa3 = std::thread::spawn(move || {
        let mut owner = r4.owner().with_observer(quiet());
        serve_channel(&mut owner, &mut oa3, None).expect("serve a3")
    });
    let mut cla3 = Client::new(ca3, &world_contract()).with_features(rounds_features());
    cla3.open().expect("open a3");
    let err4 = cla3
        .call(
            "step",
            json!({"ncp.round": {"agent": "a", "round": 4}}),
            &[],
        )
        .expect_err("stopped");
    assert_eq!(err4.code(), Some("conflict"));
    assert_eq!(err4.reason(), Some(rounds::STOPPED));
    cla3.close().expect("close a3");
    sa3.join().expect("sa3");
}

// --------------------------------------------------------------------------- Flexible multi-topology simulations

struct BodyPart {
    name: String,
    fail_on_tick: Option<u64>,
    state: f64,
}

impl Handler for BodyPart {
    fn validate(&mut self, request: &Request<'_>) -> Result<(), Invalid> {
        if request.op == "act" && request.body["torque"].as_f64().is_none() {
            return Err(ncp::declined("torque must be a number"));
        }
        Ok(())
    }

    fn execute(&mut self, request: &Request<'_>) -> Result<Reply, AppError> {
        if let Some(tick) = self.fail_on_tick {
            if request.body["tick"].as_u64() == Some(tick) {
                return Err(format!("part {} faulted at tick {tick}", self.name).into());
            }
        }
        match request.op {
            "sense" => {
                let tick = request.body["tick"].as_u64().unwrap_or(0);
                let readings = Array::from_f64(&[self.state, tick as f64]);
                Ok(Reply {
                    body: json!({"part": self.name, "readings": readings.reference(0)}),
                    arrays: vec![readings],
                })
            }
            "act" => {
                let torque = request.body["torque"].as_f64().unwrap_or(0.0);
                self.state += torque;
                Ok(json!({"part": self.name, "state": self.state}).into())
            }
            _ => unreachable!(),
        }
    }
}

/// Many networks (3) <-> Many embodied agents (2) × Many modular body parts (sensor + actuator),
/// mixing MemoryChannel, TappedChannel, and TCP channels via Box<dyn Channel + Send> + Rust Rounds.
#[test]
fn flexible_many_networks_to_many_multi_part_embodied_agents_mesh() {
    let dir = std::env::temp_dir().join(format!("ncp-mesh-rs-{}", ncp::random_nonce()));
    std::fs::create_dir_all(&dir).expect("mkdir");

    // 1) Embodied Agent 1 has 2 modular parts over in-process MemoryChannel (vision + arm)
    //    Embodied Agent 2 has 2 modular parts: tactile over MemoryChannel + locomotion over TCP!
    let mut part_threads = Vec::new();
    let (v_c, mut v_o) = channel_pair(8);
    part_threads.push(std::thread::spawn(move || {
        let mut o = Owner::new(
            part_contract(),
            BodyPart {
                name: "agent1.vision".into(),
                fail_on_tick: None,
                state: 1.0,
            },
        )
        .with_observer(quiet());
        serve_channel(&mut o, &mut v_o, None).expect("vision")
    }));
    let (a_c, mut a_o) = channel_pair(8);
    part_threads.push(std::thread::spawn(move || {
        let mut o = Owner::new(
            part_contract(),
            BodyPart {
                name: "agent1.arm".into(),
                fail_on_tick: None,
                state: 0.0,
            },
        )
        .with_observer(quiet());
        serve_channel(&mut o, &mut a_o, None).expect("arm")
    }));
    let (tac_c, mut tac_o) = channel_pair(8);
    part_threads.push(std::thread::spawn(move || {
        let mut o = Owner::new(
            part_contract(),
            BodyPart {
                name: "agent2.tactile".into(),
                fail_on_tick: None,
                state: 2.0,
            },
        )
        .with_observer(quiet());
        serve_channel(&mut o, &mut tac_o, None).expect("tactile")
    }));
    let mut loco_tcp = serve_tcp(
        "127.0.0.1:0",
        false,
        || {
            Owner::new(
                part_contract(),
                BodyPart {
                    name: "agent2.locomotion".into(),
                    fail_on_tick: None,
                    state: 10.0,
                },
            )
            .with_observer(quiet())
        },
        Limits::default(),
    )
    .expect("loco tcp");
    let loco_c = ncp::connect_tcp(loco_tcp.address(), false).expect("connect loco");

    // Wrap one link in TappedChannel to prove offline transcript verification across heterogeneous mesh
    let arm_tap_path = dir.join("agent1_arm.ncp");
    let arm_tap = Arc::new(Tap::create(&arm_tap_path).expect("arm tap"));

    // Heterogeneous Box<dyn Channel + Send> clients for all 4 body parts across 2 agents!
    let mut part_clients: Vec<Client<Box<dyn Channel + Send>>> = vec![
        Client::new(Box::new(v_c), &part_contract()),
        Client::new(
            Box::new(TappedChannel::new(a_c, arm_tap.clone())),
            &part_contract(),
        ),
        Client::new(Box::new(tac_c), &part_contract()),
        Client::new(Box::new(loco_c), &part_contract()),
    ];
    for cl in &mut part_clients {
        cl.open().expect("open part");
    }

    // 2) Shared World coordinator receiving deterministic commands from 3 independent Neural Networks
    //    (net_cortex, net_cerebellum, net_reflex) via Rust Rounds, fanning out to the 2 multi-part agents!
    let parts_shared = Arc::new(Mutex::new(part_clients));
    let world_parts = parts_shared.clone();
    let world = Rounds::new(
        world_contract(),
        "step",
        vec![
            "net_cortex".into(),
            "net_cerebellum".into(),
            "net_reflex".into(),
        ],
        Duration::from_secs(2),
        move |round: u64, inputs: &[(String, Value)]| {
            // Deterministic fusion of all participating networks in declared member order:
            let total_torque: f64 = inputs
                .iter()
                .map(|(_, body)| body["torque"].as_f64().unwrap_or(0.0))
                .sum();
            let mut parts = world_parts.lock().unwrap();
            // Fan-out concurrently across both agents' heterogeneous parts (MemoryChannel + Tapped + TCP)!
            let sense_res = call_all(
                &mut parts[..],
                "sense",
                vec![
                    json!({"tick": round}),
                    json!({"tick": round}),
                    json!({"tick": round}),
                    json!({"tick": round}),
                ],
            );
            let sensory_sum: f64 = sense_res
                .iter()
                .map(|r| r.as_ref().expect("sense").array_f64(0).expect("f64")[0])
                .sum();
            let act_res = call_all(
                &mut parts[..],
                "act",
                vec![
                    json!({"tick": round, "torque": total_torque * 0.1}),
                    json!({"tick": round, "torque": total_torque}),
                    json!({"tick": round, "torque": total_torque * 0.2}),
                    json!({"tick": round, "torque": total_torque * 0.5}),
                ],
            );
            let arm_state = act_res[1].as_ref().expect("arm act").message["body"]["state"]
                .as_f64()
                .unwrap();
            let loco_state = act_res[3].as_ref().expect("loco act").message["body"]["state"]
                .as_f64()
                .unwrap();
            let mut out = HashMap::new();
            for (net, _) in inputs {
                let feedback = Array::from_f64(&[sensory_sum, arm_state, loco_state]);
                out.insert(
                    net.clone(),
                    Reply {
                        body: json!({
                            "round": round,
                            "arm_state": arm_state,
                            "loco_state": loco_state,
                            "feedback": feedback.reference(0),
                        }),
                        arrays: vec![feedback],
                    },
                );
            }
            Ok(out)
        },
    )
    .expect("world rounds");

    // 3) Run 3 independent neural network threads through 4 closed-loop ticks!
    //    Record net_cortex's transcript too so both network->world and world->part transcripts verify.
    let net_tap_path = dir.join("net_cortex.ncp");
    let net_tap = Arc::new(Tap::create(&net_tap_path).expect("net tap"));
    let mut net_handles = Vec::new();
    for (idx, (name, torque)) in [
        ("net_reflex", 0.5_f64),
        ("net_cortex", 2.0_f64),
        ("net_cerebellum", 1.5_f64),
    ]
    .into_iter()
    .enumerate()
    {
        let (c_ch, mut o_ch) = channel_pair(8);
        let w_srv = world.clone();
        let srv = std::thread::spawn(move || {
            let mut owner = w_srv.owner().with_observer(quiet());
            serve_channel(&mut owner, &mut o_ch, None).expect("world session")
        });
        let tap_opt = (name == "net_cortex").then(|| net_tap.clone());
        let net_name = name.to_owned();
        net_handles.push(std::thread::spawn(move || {
            let ch: Box<dyn Channel + Send> = match tap_opt {
                Some(t) => Box::new(TappedChannel::new(c_ch, t)),
                None => Box::new(c_ch),
            };
            let mut cl = Client::new(ch, &world_contract()).with_features(rounds_features());
            cl.open().expect("open net");
            let mut records = Vec::new();
            for round in 1..=4_u64 {
                std::thread::sleep(Duration::from_millis((idx as u64) * 3));
                let resp = cl
                    .call(
                        "step",
                        json!({"ncp.round": {"agent": net_name, "round": round}, "torque": torque}),
                        &[],
                    )
                    .expect("net step");
                let rec = RoundRecord::of(&resp, &net_name, Some(round)).expect("round record");
                assert_eq!(
                    rec.agents,
                    vec!["net_cortex", "net_cerebellum", "net_reflex"]
                );
                let fb = resp.array_f64(0).expect("feedback array");
                assert_eq!(fb.len(), 3);
                // Total torque per round = 2.0 + 1.5 + 0.5 = 4.0 -> arm = 4.0 * round, loco = 10 + 2.0 * round
                assert!((fb[1] - 4.0 * round as f64).abs() < 1e-9);
                assert!((fb[2] - (10.0 + 2.0 * round as f64)).abs() < 1e-9);
                records.push(rec);
            }
            cl.close().expect("close net");
            srv.join().expect("world session join");
            records
        }));
    }
    let all_recs: Vec<Vec<RoundRecord>> = net_handles
        .into_iter()
        .map(|h| h.join().expect("net join"))
        .collect();
    assert_eq!(all_recs[0], all_recs[1]);
    assert_eq!(all_recs[1], all_recs[2]);
    assert_eq!(world.closed(), 4);

    // Cleanly close all body part clients & servers
    {
        let mut parts = parts_shared.lock().unwrap();
        for cl in parts.iter_mut() {
            cl.close().expect("close part");
        }
    }
    for t in part_threads {
        assert_eq!(t.join().expect("part join"), "closed");
    }
    loco_tcp.stop(Duration::from_secs(1));

    // Verify BOTH offline hash-chained transcripts (network->world and world->body part)!
    arm_tap.close().expect("close arm tap");
    net_tap.close().expect("close net tap");
    for path in [&arm_tap_path, &net_tap_path] {
        let rep = ncp::transcript::verify(path, None).expect("verify transcript");
        assert!(rep.ok(), "transcript {:?} failed: {:?}", path, rep.problems);
        assert_eq!(rep.sessions.len(), 1);
        assert!(rep.sessions[0].complete);
    }
    let _ = std::fs::remove_dir_all(&dir);
}

/// Fault isolation in a multi-part embodied agent: one body part fails at tick 2 -> honest
/// owner_failure / UNKNOWN on that part only; healthy parts continue and verify cleanly!
#[test]
fn multi_part_fault_isolation_preserves_healthy_parts() {
    let (ok_c, mut ok_o) = channel_pair(8);
    let (bad_c, mut bad_o) = channel_pair(8);
    let t_ok = std::thread::spawn(move || {
        let mut o = Owner::new(
            part_contract(),
            BodyPart {
                name: "arm_left".into(),
                fail_on_tick: None,
                state: 0.0,
            },
        )
        .with_observer(quiet());
        serve_channel(&mut o, &mut ok_o, None).expect("ok part")
    });
    let t_bad = std::thread::spawn(move || {
        let mut o = Owner::new(
            part_contract(),
            BodyPart {
                name: "arm_right".into(),
                fail_on_tick: Some(2),
                state: 0.0,
            },
        )
        .with_observer(quiet());
        serve_channel(&mut o, &mut bad_o, None).expect("bad part")
    });
    let mut clients: Vec<Client<Box<dyn Channel + Send>>> = vec![
        Client::new(Box::new(ok_c), &part_contract()),
        Client::new(Box::new(bad_c), &part_contract()),
    ];
    for cl in &mut clients {
        cl.open().expect("open");
    }
    // Tick 1: both succeed
    let r1 = call_all(
        &mut clients,
        "act",
        vec![
            json!({"tick": 1, "torque": 1.0}),
            json!({"tick": 1, "torque": 1.0}),
        ],
    );
    assert!(r1[0].is_ok() && r1[1].is_ok());
    // Tick 2: arm_right fails with honest owner_failure / UNKNOWN while arm_left succeeds!
    let r2 = call_all(
        &mut clients,
        "act",
        vec![
            json!({"tick": 2, "torque": 1.0}),
            json!({"tick": 2, "torque": 1.0}),
        ],
    );
    assert_eq!(
        r2[0].as_ref().expect("left ok").message["body"]["state"],
        json!(2.0)
    );
    let err = r2[1].as_ref().expect_err("right fails");
    assert_eq!(err.code(), Some("owner_failure"));
    assert_eq!(err.executed(), Executed::Unknown);
    assert!(clients[1].ended());
    // Tick 3: arm_left keeps operating cleanly!
    let r3 = clients[0]
        .call("act", json!({"tick": 3, "torque": 1.0}), &[])
        .expect("left continues");
    assert_eq!(r3.message["body"]["state"], json!(3.0));
    clients[0].close().expect("close left");
    drop(clients);
    assert_eq!(t_ok.join().expect("join ok"), "closed");
    assert_eq!(t_bad.join().expect("join bad"), "ended");
}
