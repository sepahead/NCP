//! Concurrency and failure cuts not exercised by successful round transcripts alone.

use ncp::{
    lockstep, rounds, AppError, Array, Channel, ChannelError, Client, Contract, Error, Executed,
    Handler, Invalid, Lockstep, LockstepClient, Owner, Reply, Request, RoundRecord, Rounds,
    Stepper,
};
use serde_json::{json, Map, Value};
use std::collections::HashMap;
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{mpsc, Arc};
use std::thread;
use std::time::Duration;

const LIMIT: Duration = Duration::from_secs(5);

fn contract() -> Contract {
    Contract::from_bytes(br#"{"ncp_contract":1,"application":"world","version":"1","operations":{"step":{"ncp.schema":{"request":{"type":"object","properties":{"cmd":{"ncp.array":{"dtype":"u32","shape":[1]}}}}}}},"streams":{}}"#.to_vec()).unwrap()
}

fn features() -> Map<String, Value> {
    Map::from_iter([(rounds::FEATURE.to_owned(), rounds::parameters())])
}

fn command(agent: &str, k: u64) -> Value {
    json!({"ncp.round":{"agent":agent,"round":k}})
}

// Every request arrives twice. Losing the first reply must not cause a second callback.
struct Local<H: Handler> {
    owner: Owner<H>,
    answer: Option<Vec<u8>>,
    lose: bool,
}

impl<H: Handler> Channel for Local<H> {
    fn lossy(&self) -> bool {
        false
    }
    fn send(&mut self, bytes: &[u8]) -> std::io::Result<()> {
        let first = self.owner.handle(bytes.to_vec()).unwrap();
        let duplicate = self.owner.handle(bytes.to_vec()).unwrap();
        assert_eq!(first, duplicate);
        self.answer = (!self.lose).then(|| duplicate.to_vec());
        Ok(())
    }
    fn receive(&mut self, _: usize) -> Result<Vec<u8>, ChannelError> {
        self.answer.take().ok_or(ChannelError::Timeout)
    }
}

fn local<H: Handler>(owner: Owner<H>) -> Client<Local<H>> {
    Client::new(
        Local {
            owner,
            answer: None,
            lose: false,
        },
        &contract(),
    )
}

#[test]
fn json_only_refuses_attachments_before_binding_or_reserving() {
    let starts = Arc::new(AtomicU64::new(0));
    let observed = starts.clone();
    let r = Rounds::new(
        contract(),
        "step",
        vec!["a".into()],
        LIMIT,
        move |_, _: &[(String, Value)]| {
            observed.fetch_add(1, Ordering::SeqCst);
            Ok(HashMap::from([("a".to_owned(), Reply::from(json!({})))]))
        },
    )
    .unwrap();
    let mut a = local(r.owner()).with_features(features());
    a.open().unwrap();
    let mut body = command("a", 1);
    let cmd = Array::from_u32(&[7]);
    body["cmd"] = cmd.reference(0);
    let error = a.call("step", body, &[cmd]).unwrap_err();
    assert!(matches!(error, Error::Declined {ref code, ref detail, ..}
        if code == "body_invalid" && detail.contains("with_frames")));
    assert_eq!((r.closed(), starts.load(Ordering::SeqCst)), (0, 0));
    // The first opening is still live. Neither a binding nor a pending slot may remain.
    let mut other = local(r.owner()).with_features(features());
    other.open().unwrap();
    let mut ok = other.call("step", command("a", 1), &[]).unwrap();
    assert_eq!(starts.load(Ordering::SeqCst), 1);
    let id = ok.message["request"].clone();
    ok.message["body"][rounds::RECORD]["agents"] = json!(["b"]);
    let error = RoundRecord::of(&ok, "a", Some(1)).unwrap_err();
    assert_eq!(
        (error.code(), error.executed()),
        (Some("local.protocol"), Executed::Yes)
    );
    assert!(matches!(error, Error::Ended {request: Some(request), ..} if request == id));
}

#[cfg(unix)]
#[test]
fn typed_round_rebinds_before_terminal_delivery_and_preserves_replay() {
    // Both commands have attachment 0 and the same shape. Send a first, apply b first.
    let (tx, rx) = mpsc::channel();
    let world = Rounds::new(
        contract(),
        "step",
        vec!["b".into(), "a".into()],
        LIMIT,
        rounds::with_frames(move |k, entries| {
            let mut seen = Vec::new();
            let mut replies = HashMap::new();
            for (member, frame) in entries {
                assert_eq!(frame.message["body"]["cmd"]["ncp.array"]["att"], 0);
                let value = frame.array_u32(0).unwrap()[0];
                seen.push((member.clone(), value, frame.identity.clone()));
                let echo = Array::from_u32(&[value]);
                let pad = if k == 1 {
                    "x".repeat(70000)
                } else {
                    String::new()
                };
                replies.insert(
                    member.clone(),
                    Reply {
                        body: json!({"echo":echo.reference(0), "pad":pad}),
                        arrays: vec![echo],
                    },
                );
            }
            tx.send(seen).unwrap();
            Ok(replies)
        }),
    )
    .unwrap();
    let open = |bound| {
        let (a, b) = std::os::unix::net::UnixStream::pair().unwrap();
        let mut owner = world.owner();
        let server = thread::spawn(move || {
            ncp::serve(&mut owner, &mut ncp::unix_channel(b).unwrap()).unwrap()
        });
        let mut stream = ncp::unix_channel(a).unwrap();
        stream.set_timeout(Some(LIMIT));
        let mut c = Client::new(stream, &contract())
            .with_bound(bound)
            .with_features(features());
        c.open().unwrap();
        (c, server)
    };
    let start = |client: &mut Client<ncp::binding::UnixChannel>, member, k, value| {
        let cmd = Array::from_u32(&[value]);
        let mut body = command(member, k);
        body["cmd"] = cmd.reference(0);
        client.start("step", body, &[cmd]).unwrap()
    };
    let (mut small, s1) = open(65536);
    let (mut large, s2) = open(131072);
    let first = start(&mut small, "a", 1, 7);
    let second = start(&mut large, "b", 1, 11);
    let seen = rx.recv_timeout(LIMIT).unwrap();
    assert_eq!(
        seen,
        [
            ("b".into(), 11, second.identity.clone()),
            ("a".into(), 7, first.identity.clone())
        ]
    );
    let err = small.finish(first.clone()).unwrap_err();
    assert_eq!(
        (err.code(), err.executed()),
        (Some("result_too_large"), Executed::Yes)
    );
    let ok = large.finish(second).unwrap();
    assert_eq!(ok.array_u32(0).unwrap(), [11]);
    let record = RoundRecord::of(&ok, "b", Some(1)).unwrap();
    assert_eq!(record.requests, [seen[0].2.clone(), seen[1].2.clone()]);
    let (mut replacement, s3) = open(65536);
    let next_a = start(&mut replacement, "a", 2, 11);
    let next_b = start(&mut large, "b", 2, 7);
    let ok_a = replacement.finish(next_a).unwrap();
    let ok_b = large.finish(next_b).unwrap();
    assert_eq!(
        RoundRecord::of(&ok_a, "a", Some(2)).unwrap(),
        RoundRecord::of(&ok_b, "b", Some(2)).unwrap()
    );
    assert_eq!(ok_a.array_u32(0).unwrap(), [11]);
    // The first socket still serves the terminal reply. A retry or physical close
    // must not release the replacement, even when it claims the same member.
    let mut cached = None;
    for _ in 0..2 {
        small.channel_mut().send(&first.frame).unwrap();
        let bytes = small.channel_mut().receive(65536).unwrap();
        assert_eq!(
            ncp::decode(bytes.clone(), 65536).unwrap().message["code"],
            "result_too_large"
        );
        assert_eq!(cached.get_or_insert_with(|| bytes.clone()), &bytes);
    }
    small.close().unwrap();
    assert_eq!(s1.join().unwrap(), "ended");
    let mut thief = local(world.owner()).with_features(features());
    thief.open().unwrap();
    assert_eq!(
        thief
            .call("step", command("a", 3), &[])
            .unwrap_err()
            .reason(),
        Some(rounds::BOUND)
    );
    assert_eq!(world.closed(), 2);
    large.close().unwrap();
    replacement.close().unwrap();
    assert_eq!(
        (s2.join().unwrap(), s3.join().unwrap()),
        ("closed", "closed")
    );
}

#[test]
fn panic_wakes_all_participants_and_stops_the_history() {
    let (entered, starts) = mpsc::channel();
    let (go, paused) = mpsc::channel();
    let paused = std::sync::Mutex::new(paused);
    let world = Rounds::new(
        contract(),
        "step",
        vec!["a".into(), "b".into()],
        LIMIT,
        move |_: u64, inputs: &[(String, Value)]| {
            entered.send(inputs.len()).unwrap();
            paused.lock().unwrap().recv_timeout(LIMIT).unwrap();
            panic!("interrupted after starting the batch")
        },
    )
    .unwrap();
    let (done, results) = mpsc::channel();
    let mut threads = Vec::new();
    for agent in ["a", "b"] {
        let mut c = local(world.owner()).with_features(features());
        c.open().unwrap();
        let done = done.clone();
        threads.push(thread::spawn(move || {
            done.send(c.call("step", command(agent, 1), &[]).unwrap_err())
                .unwrap()
        }));
    }
    assert_eq!(starts.recv_timeout(LIMIT).unwrap(), 2);
    // The sealed batch runs without the admission mutex. Monitoring cannot change it.
    assert_eq!(world.closed(), 1);
    go.send(()).unwrap();
    for _ in 0..2 {
        let e = results.recv_timeout(LIMIT).unwrap();
        assert_eq!(
            (e.code(), e.executed()),
            (Some("owner_failure"), Executed::Unknown)
        );
    }
    for t in threads {
        t.join().unwrap();
    }
    let mut c = local(world.owner()).with_features(features());
    c.open().unwrap();
    assert_eq!(
        c.call("step", command("a", 2), &[]).unwrap_err().reason(),
        Some(rounds::STOPPED)
    );
    assert!(world.failed() && starts.try_recv().is_err());
}

struct World {
    x: u64,
    pause: Option<(mpsc::Sender<()>, mpsc::Receiver<()>)>,
    fail: &'static str,
}

impl Handler for World {
    fn validate(&mut self, _: &Request<'_>) -> Result<(), Invalid> {
        assert_ne!(self.fail, "validate", "interrupted validation");
        Ok(())
    }
    fn execute(&mut self, _: &Request<'_>) -> Result<Reply, AppError> {
        if let Some((entered, go)) = self.pause.take() {
            entered.send(()).unwrap();
            go.recv_timeout(LIMIT).unwrap();
        }
        self.x += 1;
        assert_ne!(self.fail, "execute", "interrupted step");
        Ok(json!({"x": self.x}).into())
    }
}
impl Stepper for World {
    fn state(&self) -> Option<String> {
        assert!(
            self.x == 0 || self.fail != "state",
            "interrupted state digest"
        );
        Some(self.x.to_string())
    }
}
fn session(world: &Lockstep<World>) -> Client<Local<Lockstep<World>>> {
    local(Owner::new(contract(), world.share())).with_features(Map::from_iter([(
        lockstep::FEATURE.into(),
        lockstep::parameters(),
    )]))
}

#[test]
fn validation_failure_leaves_no_start_and_does_not_strand_the_clock() {
    let world = Lockstep::new(
        World {
            x: 0,
            pause: None,
            fail: "validate",
        },
        &["step"],
    );
    let mut client = LockstepClient::new(session(&world)).unwrap();
    let err = client.step("step", json!({}), &[]).unwrap_err();
    assert_eq!(
        (err.code(), err.executed()),
        (Some("owner_failure"), Executed::Unknown)
    );
    assert_eq!(world.try_checkpoint(|s| s.x).unwrap().1, 0);
    assert_eq!(client.recover(session(&world)).unwrap(), Executed::No);
}

#[test]
fn execution_or_digest_panic_preserves_the_start_and_wakes_recovery() {
    for fail in ["execute", "state"] {
        let world = Lockstep::new(
            World {
                x: 0,
                pause: None,
                fail,
            },
            &["step"],
        );
        let mut client = LockstepClient::new(session(&world)).unwrap();
        let err = client.step("step", json!({}), &[]).unwrap_err();
        assert_eq!(
            (err.code(), err.executed()),
            (Some("owner_failure"), Executed::Unknown)
        );
        let clock = world.clock();
        assert_eq!((clock.tick, clock.state), (1, None));
        assert_eq!(clock.request, client.uncertain.as_ref().unwrap().1);
        assert_eq!(client.recover(session(&world)).unwrap(), Executed::Yes);
    }
}

#[test]
fn checkpoint_refuses_in_flight_state_and_distinguishes_restore_cuts() {
    for completed in [false, true] {
        let (entered, running) = mpsc::channel();
        let (go, paused) = mpsc::channel();
        let world = Lockstep::new(
            World {
                x: 0,
                pause: Some((entered, paused)),
                fail: "",
            },
            &["step"],
        );
        let mut client = LockstepClient::new(session(&world)).unwrap();
        let before = world.try_checkpoint(|s| s.x).unwrap();
        client.client().channel_mut().lose = true;
        let step = thread::spawn(move || {
            assert_eq!(
                client.step("step", json!({}), &[]).unwrap_err().executed(),
                Executed::Unknown
            );
            client
        });
        running.recv_timeout(LIMIT).unwrap();
        assert!(world.try_checkpoint(|_| panic!("busy snapshot")).is_none());
        go.send(()).unwrap();
        let mut client = step.join().unwrap();
        let (cut, x) = if completed {
            world.try_checkpoint(|s| s.x).unwrap()
        } else {
            before
        };
        assert_eq!(cut.tick, x);
        let restored = Lockstep::restored(
            World {
                x,
                pause: None,
                fail: "",
            },
            &["step"],
            cut.tick,
            cut.state,
            cut.request,
            0,
            completed.then_some(cut.history),
        )
        .unwrap();
        assert_eq!((restored.clock().term, restored.clock().holder), (0, None));
        let verdict = client.recover(session(&restored)).unwrap();
        assert_eq!(
            verdict,
            if completed {
                Executed::Yes
            } else {
                Executed::Unknown
            }
        );
    }
}

#[test]
fn deadline_waits_for_reserved_bytes_or_stops_on_interruption() {
    for abort in [false, true] {
        let elapsed = Arc::new(AtomicU64::new(0));
        let clock = elapsed.clone();
        let (sample, samples) = mpsc::channel();
        let (apply, applied) = mpsc::channel();
        let r = Rounds::with_clock(
            contract(),
            "step",
            vec!["a".into(), "b".into(), "c".into()],
            LIMIT,
            rounds::with_frames(move |_, inputs| {
                apply
                    .send((inputs.len(), inputs[0].1.array_u32(0)))
                    .unwrap();
                Ok(inputs
                    .iter()
                    .map(|(a, _)| (a.clone(), json!({}).into()))
                    .collect())
            }),
            move || {
                sample.send(thread::current().id()).unwrap();
                Duration::from_secs(clock.load(Ordering::SeqCst))
            },
        )
        .unwrap();
        // Pause a between reserve and add. Its handler sees the same decoded request in both phases.
        let words = Array::from_u32(&[7]);
        let mut body = command("a", 1);
        body["cmd"] = words.reference(0);
        let wire = ncp::encode(&json!({"body": body}), &[words]).unwrap();
        let frame = ncp::decode(wire, 65536).unwrap();
        let mut a = r.owner();
        let req = Request {
            op: "step",
            body: &frame.message["body"],
            seq: 1,
            session: "a",
            identity: &frame.identity,
            contract: &contract(),
            run: None,
            features: &features(),
            nonce: "one",
            decoded: &frame,
        };
        a.handler().validate(&req).unwrap();
        let mut b = local(r.owner()).with_features(features());
        b.open().unwrap();
        let (send, done) = mpsc::channel();
        let worker =
            thread::spawn(move || send.send(b.call("step", command("b", 1), &[])).unwrap());
        // The first two samples from b are its admission check and the wait after adding.
        let mut reads = 0;
        while reads < 2 {
            if samples.recv_timeout(LIMIT).unwrap() == worker.thread().id() {
                reads += 1;
            }
        }
        elapsed.store(LIMIT.as_secs(), Ordering::SeqCst);
        r.poll_deadline();
        assert_eq!(r.closed(), 0);
        assert!(applied.try_recv().is_err());
        if abort {
            a.handler().close("lost");
            let err = done.recv_timeout(LIMIT).unwrap().unwrap_err();
            assert_eq!(
                (err.code(), err.executed()),
                (Some("owner_failure"), Executed::Unknown)
            );
            assert!(r.failed() && applied.try_recv().is_err());
        } else {
            a.handler().execute(&req).unwrap();
            let ok = done.recv_timeout(LIMIT).unwrap().unwrap();
            let record = RoundRecord::of(&ok, "b", Some(1)).unwrap();
            assert_eq!(record.requests[0], frame.identity);
            assert_eq!(record.missing, ["c"]);
            assert_eq!(applied.recv_timeout(LIMIT).unwrap(), (2, Some(vec![7])));
        }
        worker.join().unwrap();
    }
}

#[test]
fn release_precedes_terminal_write_even_on_disconnect() {
    use std::io::{self, Cursor, Write};
    use std::sync::{atomic::AtomicBool, Mutex};
    #[derive(Clone, Default)]
    struct Probe(Arc<Mutex<Vec<String>>>);
    impl Handler for Probe {
        fn validate(&mut self, _: &Request<'_>) -> Result<(), Invalid> {
            Ok(())
        }
        fn execute(&mut self, _: &Request<'_>) -> Result<Reply, AppError> {
            Err("step failed".into())
        }
        fn close(&mut self, why: &str) {
            self.0.lock().unwrap().push(why.into());
        }
    }
    impl Write for Probe {
        fn write(&mut self, _: &[u8]) -> io::Result<usize> {
            self.0.lock().unwrap().push("write".into());
            Err(io::ErrorKind::BrokenPipe.into())
        }
        fn flush(&mut self) -> io::Result<()> {
            Ok(())
        }
    }
    for (cut, reason) in [
        ("close", "closed"),
        ("step", "ended"),
        ("stop", "shutdown"),
        ("named", "shutdown"),
        ("bad", "bad_frame"),
    ] {
        let probe = Probe::default();
        let mut owner = Owner::new(contract(), probe.clone());
        let session = ncp::random_session();
        let open = json!({"ncp":2,"session":session,"seq":0,"ack":null,"op":"open",
            "body":{"contract":contract().identity(),"application":"world","bound":65536}});
        let opened = owner.handle(ncp::encode(&open, &[]).unwrap()).unwrap();
        let op = if cut == "close" { "close" } else { "step" };
        let message = json!({"ncp":2,"session":session,"seq":1,"ack":ncp::identity(&opened),"op":op,"body":{}});
        let bytes = if cut == "bad" {
            vec![0; 12]
        } else {
            ncp::encode(&message, &[]).unwrap()
        };
        if cut == "named" {
            owner.stop();
        }
        let options = ncp::ServeOptions {
            stop: Some(Arc::new(AtomicBool::new(cut == "stop"))),
            ..Default::default()
        };
        let mut channel = ncp::StreamChannel::new(Cursor::new(bytes), probe.clone());
        assert_eq!(
            ncp::serve_with(&mut owner, &mut channel, &options).unwrap(),
            reason
        );
        assert_eq!(*probe.0.lock().unwrap(), [reason, "write"]);
    }
}

#[test]
fn malformed_round_grant_describes_open_not_an_unsent_round() {
    struct Malformed;
    impl Handler for Malformed {
        fn open(&mut self, _: &ncp::OpenInfo<'_>) -> Result<Map<String, Value>, ncp::Refused> {
            Ok(Map::from_iter([(
                rounds::FEATURE.into(),
                json!({"rev":3,"closed":0}),
            )]))
        }
        fn validate(&mut self, _: &Request<'_>) -> Result<(), Invalid> {
            unreachable!()
        }
        fn execute(&mut self, _: &Request<'_>) -> Result<Reply, AppError> {
            unreachable!()
        }
    }
    let mut peer = local(Owner::new(contract(), Malformed)).with_features(features());
    assert!(matches!(rounds::report(&peer), Err(Error::Usage(_))));
    peer.open().unwrap();
    let err = rounds::report(&peer).unwrap_err();
    assert_eq!(
        (err.code(), err.executed()),
        (Some("local.protocol"), Executed::Yes)
    );
    assert!(matches!(err,Error::Ended {detail,request:None,..} if detail.contains("open")));
    assert_eq!(peer.state().seq, 0);
    peer.close().unwrap();
}

#[test]
fn named_shutdown_releases_live_binding_but_keeps_replay() {
    let world = Rounds::new(
        contract(),
        "step",
        vec!["a".into()],
        LIMIT,
        |k: u64, _: &[(String, Value)]| {
            Ok(HashMap::from([(
                "a".to_owned(),
                Reply::from(json!({"k":k})),
            )]))
        },
    )
    .unwrap();
    let mut owner = world.owner();
    let session = ncp::random_session();
    let open = json!({"ncp":2,"session":session,"seq":0,"ack":null,"op":"open",
        "body":{"contract":contract().identity(),"application":"world","bound":65536,"features":features()}});
    let opened = owner.handle(ncp::encode(&open, &[]).unwrap()).unwrap();
    let request = |k, ack| {
        ncp::encode(
            &json!({"ncp":2,"session":session,"seq":k,"ack":ack,"op":"step","body":command("a",k)}),
            &[],
        )
        .unwrap()
    };
    let first = request(1, ncp::identity(&opened));
    let kept = owner.handle(first.clone()).unwrap();
    let second = request(2, ncp::identity(&kept));
    owner.stop();
    let (client, server) = ncp::channel_pair(4);
    let mut wire = client.with_timeout(Some(LIMIT));
    let worker = thread::spawn(move || {
        ncp::serve_channel(&mut owner, &mut server.with_lossy(true), None).unwrap()
    });
    wire.send(&second).unwrap();
    let stop = wire.receive(65536).unwrap();
    assert_eq!(
        ncp::decode(stop.clone(), 65536).unwrap().message["code"],
        "shutdown"
    );
    let mut next = local(world.owner()).with_features(features());
    next.open().unwrap();
    next.call("step", command("a", 2), &[]).unwrap();
    wire.send(&first).unwrap();
    assert_eq!(wire.receive(65536).unwrap(), *kept);
    wire.send(&second).unwrap();
    assert_eq!(wire.receive(65536).unwrap(), stop);
    wire.close();
    assert_eq!(worker.join().unwrap(), "shutdown");
    assert_eq!(world.closed(), 2);
}

#[test]
fn closing_transport_after_a_replayed_close_cannot_unbind_the_replacement() {
    let world = Rounds::new(
        contract(),
        "step",
        vec!["a".into()],
        LIMIT,
        |k: u64, _: &[(String, Value)]| {
            Ok(HashMap::from([(
                "a".to_owned(),
                Reply::from(json!({"k":k})),
            )]))
        },
    )
    .unwrap();
    let mut owner = world.owner();
    let (wire, mut server) = ncp::channel_pair(4);
    let worker = thread::spawn(move || ncp::serve_channel(&mut owner, &mut server, None).unwrap());
    let mut old =
        Client::new(wire.with_timeout(Some(LIMIT)), &contract()).with_features(features());
    old.open().unwrap();
    let first = old.call("step", command("a", 1), &[]).unwrap();
    let close = ncp::encode(&json!({"ncp":2,"session":old.session(),"seq":2,"ack":first.identity,"op":"close","body":{}}),&[]).unwrap();
    let stream = old.channel_mut();
    stream.send(&close).unwrap();
    let answer = stream.receive(65536).unwrap();
    assert_eq!(
        ncp::decode(answer.clone(), 65536).unwrap().message["outcome"],
        "ok"
    );
    let mut replacement = local(world.owner()).with_features(features());
    replacement.open().unwrap();
    replacement.call("step", command("a", 2), &[]).unwrap();
    stream.send(&close).unwrap();
    assert_eq!(stream.receive(65536).unwrap(), answer);
    stream.close();
    assert_eq!(worker.join().unwrap(), "closed");
    let mut other = local(world.owner()).with_features(features());
    other.open().unwrap();
    assert_eq!(
        other
            .call("step", command("a", 3), &[])
            .unwrap_err()
            .reason(),
        Some(rounds::BOUND)
    );
    assert_eq!(world.closed(), 2);
}
