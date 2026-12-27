//! Full exchanges, resource limits, terminal cleanup and uncertain outcomes.

use ncp::transcript::{verify, TapOptions};
use ncp::{
    AppError, Array, Channel, Client, Contract, Executed, Handler, Invalid, Key, Owner, Reply,
    Request, Tap, TappedChannel, HANDSHAKE_BOUND as CAP,
};
use ncp_iceoryx2::{connect, Server};
use serde_json::json;
use std::io::ErrorKind;
use std::sync::{mpsc, Arc, Mutex};
use std::thread;
use std::time::Duration;

const LIMIT: Duration = Duration::from_secs(3);

fn contract() -> Contract {
    Contract::from_bytes(br#"{"ncp_contract":1,"application":"link","version":"1","operations":{"step":{}},"streams":{}}"#.to_vec()).unwrap()
}

#[derive(Default)]
struct Counter {
    events: Arc<Mutex<Vec<String>>>,
    gate: Option<(mpsc::Sender<()>, mpsc::Receiver<()>)>,
}

impl Handler for Counter {
    fn validate(&mut self, req: &Request<'_>) -> Result<(), Invalid> {
        if req.body == "decline" {
            return Err(ncp::declined("invalid step"));
        }
        Ok(())
    }

    fn execute(&mut self, req: &Request<'_>) -> Result<Reply, AppError> {
        self.events.lock().unwrap().push("start".into());
        if let Some((entered, resume)) = self.gate.take() {
            entered.send(())?;
            resume.recv_timeout(LIMIT)?;
        }
        if req.body == "panic" {
            panic!("unexpected application failure");
        }
        if req.body == "fail" {
            return Err("failed after start".into());
        }
        Ok(Reply {
            body: req.body.clone(),
            arrays: req.owned_arrays(),
        })
    }

    fn close(&mut self, reason: &str) {
        self.events.lock().unwrap().push(reason.into());
    }
}

#[test]
fn keyed_exchange_preserves_arrays_and_complete_transcript() {
    let name = ncp::random_session();
    let key = Key::new(vec![13; 32]).unwrap();
    let handler = Counter::default();
    let events = handler.events.clone();
    let owner = Owner::new(contract(), handler).with_key(key.clone());
    let server = Server::bind(&name, CAP, LIMIT).unwrap();
    let control = server.stop_handle();
    assert_eq!(control.sessions(), 0);
    let worker = thread::spawn(move || server.serve_one(owner));
    let path = std::env::temp_dir().join(format!("{name}.ncpt"));
    let tap = Arc::new(
        Tap::with_options(
            &path,
            TapOptions {
                key: Some(key.clone()),
                ..TapOptions::default()
            },
        )
        .unwrap(),
    );
    let channel = connect(&name, CAP, LIMIT).unwrap();
    assert!(!channel.local() && !channel.lossy());
    let mut client =
        Client::new(TappedChannel::new(channel, tap.clone()), &contract()).with_key(key.clone());
    client.open().unwrap();
    assert_eq!(client.bound(), CAP);
    assert_eq!(control.sessions(), 1);
    let declined = client.call("step", json!("decline"), &[]).unwrap_err();
    assert!(matches!(declined, ncp::Error::Declined { .. }));
    let big = Array::from_u8(&vec![42; CAP]);
    assert!(matches!(
        client.call("step", big.reference(0), &[big]),
        Err(ncp::Error::Usage(_))
    ));
    let array = Array::from_u32(&[1, 2, 3, u32::MAX]);
    let result = client
        .call("step", array.reference(0), std::slice::from_ref(&array))
        .unwrap();
    assert_eq!(result.array_bytes(0), Some(array.data.as_slice()));
    client.close().unwrap();
    assert_eq!(worker.join().unwrap().unwrap(), "closed");
    assert_eq!(*events.lock().unwrap(), ["start", "closed"]);
    assert_eq!(control.sessions(), 0);
    tap.close().unwrap();
    let report = verify(&path, Some(&key)).unwrap();
    std::fs::remove_file(path).unwrap();
    assert!(
        report.ok() && report.closed && report.sessions[0].complete,
        "{report:?}"
    );
    assert_eq!(report.sessions[0].declined, 1);
    // Resource lifetime, not permission to reuse a logical opening.
    assert!(Server::bind(&name, CAP, LIMIT).is_ok());
}

#[test]
fn single_peer_and_single_slot_never_overwrite_the_pending_request() {
    let name = ncp::random_session();
    let server = Server::bind(&name, CAP, LIMIT).unwrap();
    assert!(Server::bind(&name, CAP, LIMIT).is_err());
    assert!(connect(&name, CAP * 2, LIMIT).is_err());
    let mut channel = connect(&name, CAP, LIMIT).unwrap();
    assert!(connect(&name, CAP, LIMIT).is_err());
    assert_eq!(
        channel.send(&vec![0; CAP + 1]).unwrap_err().kind(),
        ErrorKind::InvalidInput
    );
    let worker =
        thread::spawn(move || server.serve_one(Owner::new(contract(), Counter::default())));
    let mut client = Client::new(channel, &contract());
    client.open().unwrap();
    let first = client.start("step", json!(7), &[]).unwrap();
    assert_eq!(
        client.channel_mut().send(&first.frame).unwrap_err().kind(),
        ErrorKind::WouldBlock
    );
    assert_eq!(client.finish(first).unwrap().message["body"], 7);
    client.close().unwrap();
    assert_eq!(worker.join().unwrap().unwrap(), "closed");
}

#[test]
fn a_blocked_owner_does_not_delay_a_second_session_or_allow_a_retry() {
    let (enter, started) = mpsc::channel();
    let (resume, wait) = mpsc::channel();
    let slow = Counter {
        gate: Some((enter, wait)),
        ..Counter::default()
    };
    let events = slow.events.clone();
    let name = ncp::random_session();
    let server = Server::bind(&name, CAP, LIMIT).unwrap();
    let worker = thread::spawn(move || server.serve_one(Owner::new(contract(), slow)));
    let mut first = Client::new(
        connect(&name, CAP, Duration::from_millis(300)).unwrap(),
        &contract(),
    )
    .with_retries(10);
    first.open().unwrap();
    let nonce = first.nonce().unwrap().to_owned();
    let pending = first.start("step", json!(1), &[]).unwrap();
    started.recv_timeout(LIMIT).unwrap();
    let other = ncp::random_session();
    let server = Server::bind(&other, CAP, LIMIT).unwrap();
    let independent =
        thread::spawn(move || server.serve_one(Owner::new(contract(), Counter::default())));
    let mut second = Client::new(connect(&other, CAP, LIMIT).unwrap(), &contract());
    second.open().unwrap();
    assert_eq!(
        second.call("step", json!(2), &[]).unwrap().message["body"],
        2
    );
    second.close().unwrap();
    assert_eq!(independent.join().unwrap().unwrap(), "closed");
    let error = first.finish(pending).unwrap_err();
    assert_eq!(error.code(), Some("local.timeout"));
    assert_eq!(error.executed(), Executed::Unknown);
    assert!(first.ended());
    assert!(matches!(
        first.call("step", json!(1), &[]),
        Err(ncp::Error::Usage(_))
    ));
    assert!(first.channel_mut().send(&[1]).is_err());
    resume.send(()).unwrap();
    assert!(worker.join().unwrap().is_err());
    assert_eq!(*events.lock().unwrap(), ["start", "lost"]);

    // An explicit new connection and opening, never a replay of the uncertain step.
    let fresh = ncp::random_session();
    let server = Server::bind(&fresh, CAP, LIMIT).unwrap();
    let worker =
        thread::spawn(move || server.serve_one(Owner::new(contract(), Counter::default())));
    let mut recovery = Client::new(connect(&fresh, CAP, LIMIT).unwrap(), &contract());
    recovery.open().unwrap();
    assert_ne!(recovery.nonce(), Some(nonce.as_str()));
    recovery.ping().unwrap();
    recovery.close().unwrap();
    assert_eq!(worker.join().unwrap().unwrap(), "closed");
    assert_eq!(*events.lock().unwrap(), ["start", "lost"]);
}

#[test]
fn terminal_failure_finishes_before_client_disconnect() {
    let handler = Counter::default();
    let events = handler.events.clone();
    let name = ncp::random_session();
    let server = Server::bind(&name, CAP, LIMIT).unwrap();
    let worker = thread::spawn(move || server.serve_one(Owner::new(contract(), handler)));
    let mut client = Client::new(connect(&name, CAP, LIMIT).unwrap(), &contract());
    client.open().unwrap();
    let failure = client.call("step", json!("fail"), &[]).unwrap_err();
    assert_eq!(failure.code(), Some("owner_failure"));
    assert_eq!(failure.executed(), Executed::Unknown);
    assert_eq!(*events.lock().unwrap(), ["start", "ended"]);
    assert_eq!(worker.join().unwrap().unwrap(), "ended");
}

#[test]
fn unwind_after_start_releases_owner_and_never_replays() {
    let handler = Counter::default();
    let events = handler.events.clone();
    let name = ncp::random_session();
    let server = Server::bind(&name, CAP, LIMIT).unwrap();
    let worker = thread::spawn(move || server.serve_one(Owner::new(contract(), handler)));
    let mut client = Client::new(connect(&name, CAP, LIMIT).unwrap(), &contract());
    client.open().unwrap();
    let failure = client.call("step", json!("panic"), &[]).unwrap_err();
    assert_eq!(failure.executed(), Executed::Unknown);
    assert!(client.ended());
    // An SDK that catches a handler panic keeps owner_failure. An escaping
    // unwind must still run binding cleanup. Neither permits a second start.
    match worker.join() {
        Ok(result) => {
            assert_eq!(result.unwrap(), "ended");
            assert_eq!(failure.code(), Some("owner_failure"));
            assert_eq!(*events.lock().unwrap(), ["start", "ended"]);
        }
        Err(_) => {
            assert_eq!(failure.code(), Some("local.closed"));
            assert_eq!(*events.lock().unwrap(), ["start", "lost"]);
        }
    }
}

#[test]
fn invalid_headers_and_corrupt_frames_end_without_dispatch() {
    let mut corrupt = ncp::encode(&json!({"ncp":2}), &[]).unwrap();
    corrupt[14] ^= 1;
    let mut padded = ncp::encode(&json!({"ncp":2}), &[]).unwrap();
    padded.push(0);
    for frame in [vec![0; 5], corrupt, padded] {
        let name = ncp::random_session();
        let server = Server::bind(&name, CAP, LIMIT).unwrap();
        let handler = Counter::default();
        let events = handler.events.clone();
        let worker = thread::spawn(move || server.serve_one(Owner::new(contract(), handler)));
        let mut channel = connect(&name, CAP, LIMIT).unwrap();
        channel.send(&frame).unwrap();
        let reply = ncp::decode(channel.receive(CAP).unwrap(), CAP).unwrap();
        assert_eq!(reply.message["code"], "bad_frame");
        assert_eq!(worker.join().unwrap().unwrap(), "bad_frame");
        assert!(events.lock().unwrap().is_empty());
    }
}

#[test]
fn bad_settings_and_idle_expiry_fail_closed() {
    for name in ["", "../remote", "A", "a/b", &"z".repeat(49)] {
        assert!(Server::bind(name, CAP, LIMIT).is_err());
    }
    let name = ncp::random_session();
    assert!(connect(&name, CAP, LIMIT).is_err());
    for cap in [0, CAP - 1, ncp::MAX_BOUND + 1] {
        assert!(Server::bind(&name, cap, LIMIT).is_err());
    }
    assert!(Server::bind(&name, CAP, Duration::ZERO).is_err());
    let server = Server::bind(&name, CAP, LIMIT).unwrap();
    let unchecked = Owner::new(contract(), Counter::default()).without_digest_check();
    assert_eq!(
        server.serve_one(unchecked).unwrap_err().kind(),
        ErrorKind::InvalidInput
    );
    let server = Server::bind(&name, CAP, Duration::from_millis(100)).unwrap();
    let err = server
        .serve_one(Owner::new(contract(), Counter::default()))
        .unwrap_err();
    assert_eq!(err.kind(), ErrorKind::TimedOut);
}

#[cfg(feature = "benchmark")]
#[test]
fn benchmark_control_cannot_open_ncp_service_or_the_reverse() {
    use ncp_iceoryx2::benchmark;
    let name = ncp::random_session();
    let raw = benchmark::bind(&name, CAP, LIMIT).unwrap();
    assert!(connect(&name, CAP, LIMIT).is_err());
    let worker = thread::spawn(move || raw.serve(|b| Ok((b.to_vec(), b == [2]))));
    let mut control = benchmark::connect(&name, CAP, LIMIT).unwrap();
    for n in 1..=2 {
        assert_eq!(control.call(&[n]).unwrap(), [n]);
    }
    worker.join().unwrap().unwrap();
    drop(control);
    let _server = Server::bind(&name, CAP, LIMIT).unwrap();
    assert!(benchmark::connect(&name, CAP, LIMIT).is_err());
}

#[test]
fn escaping_observer_unwind_after_dispatch_releases_the_owner() {
    struct BrokenObserver;
    impl ncp::Observer for BrokenObserver {
        fn event(&self, event: &ncp::Event) {
            assert_ne!(
                event.op.as_deref(),
                Some("step"),
                "cannot report this event"
            );
        }
    }
    let handler = Counter::default();
    let events = handler.events.clone();
    let owner = Owner::new(contract(), handler).with_observer(Arc::new(BrokenObserver));
    let name = ncp::random_session();
    let server = Server::bind(&name, CAP, LIMIT).unwrap();
    let control = server.stop_handle();
    let worker = thread::spawn(move || server.serve_one(owner));
    let mut client = Client::new(connect(&name, CAP, LIMIT).unwrap(), &contract());
    client.open().unwrap();
    let failure = client.call("step", json!(1), &[]).unwrap_err();
    assert_eq!(failure.executed(), Executed::Unknown);
    assert!(worker.join().is_err());
    assert_eq!(control.sessions(), 0);
    assert_eq!(*events.lock().unwrap(), ["start", "lost"]);
}

#[test]
fn stop_refuses_an_open_already_queued_but_not_dispatched() {
    let name = ncp::random_session();
    let server = Server::bind(&name, CAP, LIMIT).unwrap();
    let control = server.stop_handle();
    let mut channel = connect(&name, CAP, LIMIT).unwrap();
    let open = ncp::encode(
        &json!({"ncp":2,"session":ncp::random_session(),"seq":0,"ack":null,"op":"open",
      "body":{"application":"link","contract":contract().identity(),"bound":CAP}}),
        &[],
    )
    .unwrap();
    channel.send(&open).unwrap();
    control.stop();
    let worker =
        thread::spawn(move || server.serve_one(Owner::new(contract(), Counter::default())));
    let reply = ncp::decode(channel.receive(CAP).unwrap(), CAP).unwrap();
    assert_eq!(reply.message["outcome"], "rejected");
    assert_eq!(reply.message["code"], "refused");
    assert_eq!(worker.join().unwrap().unwrap(), "shutdown");
    assert_eq!(control.sessions(), 0);
}

#[test]
fn stop_drains_admitted_work_and_never_starts_a_second_operation() {
    let (enter, started) = mpsc::channel();
    let (resume, wait) = mpsc::channel();
    let handler = Counter {
        gate: Some((enter, wait)),
        ..Counter::default()
    };
    let events = handler.events.clone();
    let name = ncp::random_session();
    let server = Server::bind(&name, CAP, LIMIT).unwrap();
    let control = server.stop_handle();
    let worker = thread::spawn(move || server.serve_one(Owner::new(contract(), handler)));
    let mut client = Client::new(connect(&name, CAP, LIMIT).unwrap(), &contract());
    client.open().unwrap();
    let step = client.start("step", json!(5), &[]).unwrap();
    started.recv_timeout(LIMIT).unwrap();
    control.stop();
    assert_eq!(control.sessions(), 1);
    resume.send(()).unwrap();
    assert_eq!(client.finish(step).unwrap().message["body"], 5);
    assert_eq!(worker.join().unwrap().unwrap(), "shutdown");
    assert_eq!(control.sessions(), 0);
    let lost = client.call("step", json!(6), &[]).unwrap_err();
    assert_eq!(lost.executed(), Executed::Unknown);
    assert_eq!(*events.lock().unwrap(), ["start", "shutdown"]);
}
