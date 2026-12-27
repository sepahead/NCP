//! Checked exchanges, including both directions over real pipes.

use ncp::calls::{
    CallStream, CheckedOwner, Failure, Limits, OpenError, Options, SubmitError, FEATURE,
};
use ncp::{
    AppError, Array, Channel, ChannelError, Client, Contract, Error, Executed, Handler, Invalid,
    OpenInfo, Owner, Refused, Reply, Request,
};
use serde_json::{json, Map, Value};
use std::cell::Cell;
use std::path::PathBuf;
use std::process::Command;
use std::sync::mpsc;
use std::time::Duration;

const SPIKES: [u32; 3] = [17, 0, u32::MAX];
const LIMITS: Limits = Limits {
    lease_ms: 60_000,
    max_calls: 2,
    max_bytes: 4096,
};

fn contract() -> Contract {
    Contract::from_bytes(include_bytes!("../../python/tests/calls-contract.json").to_vec()).unwrap()
}

fn echo(request: &Request<'_>) -> Result<Reply, AppError> {
    Ok(Reply {
        body: request.body.clone(),
        arrays: request.owned_arrays(),
    })
}

struct Direct<H: Handler> {
    owner: Owner<H>,
    sent: Vec<Vec<u8>>,
    replies: Vec<Vec<u8>>,
    lose: usize,
    closed: bool,
}

fn direct<H: Handler>(handler: H) -> Direct<H> {
    Direct {
        owner: Owner::new(contract(), handler),
        sent: Vec::new(),
        replies: Vec::new(),
        lose: 0,
        closed: false,
    }
}

impl<H: Handler> Channel for Direct<H> {
    fn lossy(&self) -> bool {
        self.lose > 0
    }
    fn send(&mut self, raw: &[u8]) -> std::io::Result<()> {
        self.sent.push(raw.to_vec());
        self.replies.push(
            self.owner
                .handle(raw.to_vec())
                .map_err(std::io::Error::other)?
                .to_vec(),
        );
        Ok(())
    }
    fn receive(&mut self, _: usize) -> Result<Vec<u8>, ChannelError> {
        if self.sent.len() > 1 && self.sent.len() - 1 <= self.lose {
            return Err(ChannelError::Timeout);
        }
        Ok(self.replies.last().unwrap().clone())
    }
    fn close(&mut self) {
        self.closed = true;
    }
}

struct Peer {
    grant: Value,
    starts: usize,
}

impl Handler for Peer {
    fn open(&mut self, _: &OpenInfo<'_>) -> Result<Map<String, Value>, Refused> {
        Ok(self.grant.as_object().unwrap().clone())
    }
    fn validate(&mut self, _: &Request<'_>) -> Result<(), Invalid> {
        Ok(())
    }
    fn execute(&mut self, _: &Request<'_>) -> Result<Reply, AppError> {
        self.starts += 1;
        Ok(json!(false).into())
    }
}

#[test]
fn invalid_local_limits_and_untyped_contract_fail_before_open() {
    let mut channel = direct(CheckedOwner::new(echo, 500).unwrap());
    for limits in [
        Limits {
            lease_ms: 0,
            ..LIMITS
        },
        Limits {
            lease_ms: 60001,
            ..LIMITS
        },
        Limits {
            max_calls: 0,
            ..LIMITS
        },
        Limits {
            max_calls: 65537,
            ..LIMITS
        },
        Limits {
            max_bytes: 0,
            ..LIMITS
        },
        Limits {
            max_bytes: 1 + ncp::MAX_BOUND,
            ..LIMITS
        },
    ] {
        assert!(matches!(
            CallStream::open(&mut channel, &contract(), limits),
            Err(OpenError::Exchange(Error::Usage(_)))
        ));
    }
    let mut untyped = contract().document().clone();
    untyped["operations"]["tick"]["ncp.schema"]["result"] = json!({});
    let untyped = Contract::from_bytes(serde_json::to_vec(&untyped).unwrap()).unwrap();
    assert!(matches!(
        CallStream::open(&mut channel, &untyped, LIMITS),
        Err(OpenError::Exchange(Error::Usage(_)))
    ));
    assert!(channel.sent.is_empty());
}

#[test]
fn checked_owner_refuses_legacy_malformed_and_mixed_offers() {
    for offer in [
        json!({}),
        json!({(FEATURE):{"rev":[true],"lease_ms":1}}),
        json!({(FEATURE):{"rev":[1.0],"lease_ms":1}}),
        json!({(FEATURE):{"rev":[1,1],"lease_ms":1}}),
        json!({(FEATURE):{"rev":[2],"lease_ms":1}}),
        json!({(FEATURE):{"rev":[1],"lease_ms":true}}),
        json!({(FEATURE):{"rev":[1],"lease_ms":60001}}),
        json!({(FEATURE):{"rev":[1],"lease_ms":ncp::frame::MAX_INTEGER}}),
        json!({(FEATURE):{"rev":[1],"lease_ms":1},"ncp.lockstep":{"rev":[1]}}),
    ] {
        let mut channel = direct(CheckedOwner::new(echo, 500).unwrap());
        let mut client = Client::new(&mut channel, &contract())
            .with_features(offer.as_object().unwrap().clone());
        assert!(matches!(client.open(), Err(Error::Rejected { code, .. }) if code == "refused"));
        assert!(channel.owner.session().is_none());
    }
}

#[test]
fn mixed_feature_limit_and_overflow_never_install_a_grant() {
    for (count, expected) in [(31, "refused"), (32, "body_invalid")] {
        let mut offer = Map::from_iter([(FEATURE.to_owned(), json!({"rev":[1],"lease_ms":1}))]);
        for i in 0..count {
            offer.insert(format!("other{i}"), json!({}));
        }
        let mut channel = direct(CheckedOwner::new(echo, 500).unwrap());
        let mut client = Client::new(&mut channel, &contract()).with_features(offer);
        assert!(matches!(client.open(), Err(Error::Rejected { code, .. }) if code == expected));
        assert!(channel.owner.session().is_none());
    }
}

#[test]
fn checked_client_never_falls_back_after_a_missing_or_invalid_grant() {
    for grant in [
        json!({}),
        json!({(FEATURE):{}}),
        json!({(FEATURE):{"rev":true,"lease_ms":1}}),
        json!({(FEATURE):{"rev":1.0,"lease_ms":1}}),
        json!({(FEATURE):{"rev":2,"lease_ms":1}}),
        json!({(FEATURE):{"rev":1,"lease_ms":false}}),
        json!({(FEATURE):{"rev":1,"lease_ms":0}}),
        json!({(FEATURE):{"rev":1,"lease_ms":501}}),
        json!({(FEATURE):{"rev":1,"lease_ms":1,"extra":0}}),
    ] {
        let mut channel = direct(Peer { grant, starts: 0 });
        let limits = Limits {
            lease_ms: 500,
            ..LIMITS
        };
        assert!(matches!(
            CallStream::open(&mut channel, &contract(), limits),
            Err(OpenError::Unsupported)
        ));
        assert_eq!(channel.sent.len(), 1);
        assert_eq!(channel.owner.handler().starts, 0);
        assert!(channel.closed);
    }
}

#[test]
fn wrong_result_after_ok_still_means_executed_and_cancels_the_suffix() {
    let mut channel = direct(Peer {
        grant: json!({(FEATURE):{"rev":1,"lease_ms":500}}),
        starts: 0,
    });
    let mut stream = CallStream::open(&mut channel, &contract(), LIMITS).unwrap();
    let first = stream.queue().submit("tick", json!(0), &[]).unwrap();
    let second = stream.queue().submit("tick", json!(1), &[]).unwrap();
    let got = stream.advance().unwrap();
    assert_eq!(got.ticket, first);
    assert_eq!(got.executed(), Executed::Yes);
    assert!(
        matches!(got.result, Err(Failure::ResultMismatch(_, raw)) if raw.message["body"] == false)
    );
    assert_eq!(stream.queue().unsent(), [second]);
    assert!(stream.advance().is_none());
    drop(stream);
    assert_eq!(channel.owner.handler().starts, 1);
}

#[test]
fn fifo_and_cancel_keep_the_original_bytes_and_do_not_allocate_a_wire_sequence_early() {
    let channel = direct(CheckedOwner::new(echo, 30_000).unwrap());
    let mut stream = CallStream::open(channel, &contract(), LIMITS).unwrap();
    assert_eq!(stream.lease_ms(), 30_000);
    let q = stream.queue().clone();
    for (op, body) in [
        ("tick", json!(true)),
        ("tick", json!(-1)),
        ("tick", json!(1.0)),
        ("ncp.ping", json!({})),
    ] {
        assert!(matches!(
            q.submit(op, body, &[]),
            Err(SubmitError::Invalid(_))
        ));
    }
    let wrong = Array::from_u8(&[1]);
    assert!(matches!(
        q.submit("echo", wrong.reference(0), &[wrong]),
        Err(SubmitError::Invalid(_))
    ));
    assert_eq!(q.usage(), (0, 0));
    let mut array = Array::from_u32(&SPIKES);
    let first = q
        .submit("echo", array.reference(0), std::slice::from_ref(&array))
        .unwrap();
    array.data.fill(0);
    let second = q.submit("tick", json!(2), &[]).unwrap();
    assert_eq!(q.submit("tick", json!(3), &[]), Err(SubmitError::Full));
    assert!(q.cancel(&second));
    assert!(!q.cancel(&second));
    let third = q.submit("tick", json!(3), &[]).unwrap();
    q.seal();
    assert_eq!(q.submit("tick", json!(4), &[]), Err(SubmitError::Sealed));
    let got = stream.advance().unwrap();
    assert_eq!(got.ticket, first);
    assert_eq!(got.result.unwrap().array_u32(0).unwrap(), SPIKES);
    assert!(!q.cancel(&first));
    let got = stream.advance().unwrap();
    assert_eq!(got.ticket, third);
    assert_eq!(got.result.unwrap().message["seq"], 2);
    assert_eq!(q.usage(), (0, 0));
    assert!(stream.advance().is_none());
    stream.close().unwrap();
}

#[test]
fn byte_limit_includes_attachments_and_close_keeps_unsent_tickets() {
    let array = Array::from_u32(&SPIKES);
    let open = |size| {
        CallStream::open(
            direct(CheckedOwner::new(echo, 60_000).unwrap()),
            &contract(),
            Limits {
                max_bytes: size,
                ..LIMITS
            },
        )
        .unwrap()
    };
    let stream = open(LIMITS.max_bytes);
    let submit = |queue: &ncp::calls::CallQueue| {
        queue.submit("echo", array.reference(0), std::slice::from_ref(&array))
    };
    let ticket = submit(stream.queue()).unwrap();
    let (_, size) = stream.queue().usage();
    let q = stream.queue().clone();
    drop(stream);
    assert_eq!(q.unsent(), [ticket]);
    assert_eq!(submit(&q), Err(SubmitError::Sealed));
    assert_eq!(submit(open(size - 1).queue()), Err(SubmitError::Full));
    let mut stream = open(size);
    let ticket = submit(stream.queue()).unwrap();
    assert_eq!(stream.queue().usage(), (1, size));
    assert_eq!(
        stream.queue().submit("tick", json!(0), &[]),
        Err(SubmitError::Full)
    );
    stream.close().unwrap();
    assert_eq!(stream.queue().unsent(), [ticket]);
    assert_eq!(stream.queue().usage(), (0, 0));
}

#[test]
fn another_thread_cannot_cancel_or_reuse_credit_for_the_active_request() {
    let (started, ready) = mpsc::channel();
    let (resume, wait) = mpsc::channel();
    let owner = CheckedOwner::new(
        move |request| {
            started.send(())?;
            wait.recv_timeout(Duration::from_secs(5))?;
            echo(request)
        },
        60_000,
    )
    .unwrap();
    let mut stream = CallStream::open(direct(owner), &contract(), LIMITS).unwrap();
    let q = stream.queue().clone();
    let first = q.submit("tick", json!(1), &[]).unwrap();
    let second = q.submit("tick", json!(2), &[]).unwrap();
    let usage = q.usage();
    let driver = std::thread::spawn(move || stream.advance().unwrap());
    ready.recv_timeout(Duration::from_secs(5)).unwrap();
    assert_eq!(q.usage(), usage);
    assert!(!q.cancel(&first));
    assert_eq!(q.submit("tick", json!(3), &[]), Err(SubmitError::Full));
    assert!(q.cancel(&second));
    assert_eq!(q.usage().0, 1);
    resume.send(()).unwrap();
    let got = driver.join().unwrap();
    assert_eq!(got.ticket, first);
    assert_eq!(got.result.unwrap().message["body"], 1);
    assert_eq!(q.usage(), (0, 0));
}

#[test]
fn lost_reply_and_wrong_owner_result_never_imply_no_start() {
    for invalid in [false, true] {
        let starts = Cell::new(0);
        let handler = CheckedOwner::new(
            |request| {
                starts.set(starts.get() + 1);
                if invalid {
                    Ok(json!(true).into())
                } else {
                    echo(request)
                }
            },
            60_000,
        )
        .unwrap();
        let mut channel = direct(handler);
        channel.lose = if invalid { 1 } else { 2 };
        let mut stream = CallStream::open_with(
            &mut channel,
            &contract(),
            LIMITS,
            Options {
                retries: Some(1),
                ..Options::default()
            },
        )
        .unwrap();
        let first = stream.queue().submit("tick", json!(1), &[]).unwrap();
        let later = stream.queue().submit("tick", json!(2), &[]).unwrap();
        let got = stream.advance().unwrap();
        assert_eq!(got.ticket, first);
        assert_eq!(got.executed(), Executed::Unknown);
        let expected = if invalid {
            "owner_failure"
        } else {
            "local.timeout"
        };
        assert!(
            matches!(got.result, Err(Failure::Exchange(Error::Ended { code, .. })) if code == expected)
        );
        assert_eq!(stream.queue().unsent(), [later]);
        assert!(!stream.queue().cancel(&first));
        assert!(stream.advance().is_none());
        drop(stream);
        assert_eq!(channel.sent[1], channel.sent[2]);
        assert_eq!(channel.replies[1], channel.replies[2]);
        assert_eq!(starts.get(), 1);
    }
}

#[test]
fn callback_unwind_is_a_kept_failure_not_permission_to_repeat() {
    let starts = Cell::new(0);
    let mut channel = direct(
        CheckedOwner::new(
            |_| {
                starts.set(starts.get() + 1);
                panic!("scripted callback failure")
            },
            60_000,
        )
        .unwrap(),
    );
    channel.lose = 1;
    let mut stream = CallStream::open(&mut channel, &contract(), LIMITS).unwrap();
    stream.queue().submit("tick", json!(0), &[]).unwrap();
    let got = stream.advance().unwrap();
    assert_eq!(got.executed(), Executed::Unknown);
    assert!(
        matches!(got.result, Err(Failure::Exchange(Error::Ended { code, .. })) if code == "owner_failure")
    );
    drop(stream);
    assert_eq!(channel.replies[1], channel.replies[2]);
    assert_eq!(starts.get(), 1);
}

#[test]
fn oversized_valid_array_result_is_still_executed() {
    let handler = CheckedOwner::new(
        |_| {
            let values = Array::from_u32(&vec![0; 16384]);
            Ok(Reply {
                body: values.reference(0),
                arrays: vec![values],
            })
        },
        60_000,
    )
    .unwrap();
    let options = Options {
        bound: Some(ncp::HANDSHAKE_BOUND),
        ..Options::default()
    };
    let mut stream = CallStream::open_with(direct(handler), &contract(), LIMITS, options).unwrap();
    let empty = Array::from_u32(&[]);
    stream
        .queue()
        .submit("echo", empty.reference(0), &[empty])
        .unwrap();
    let got = stream.advance().unwrap();
    assert_eq!(got.executed(), Executed::Yes);
    assert!(
        matches!(got.result, Err(Failure::Exchange(Error::Ended { code, .. })) if code == "result_too_large")
    );
}

#[test]
fn reopening_the_same_session_does_not_authorize_the_previous_request() {
    let mut channel = direct(CheckedOwner::new(echo, 60_000).unwrap());
    let mut stream = CallStream::open(&mut channel, &contract(), LIMITS).unwrap();
    stream.queue().submit("tick", json!(1), &[]).unwrap();
    assert_eq!(stream.advance().unwrap().executed(), Executed::Yes);
    drop(stream);
    let mut fresh = Owner::new(contract(), CheckedOwner::new(echo, 60_000).unwrap());
    let root = fresh.handle(channel.sent[0].clone()).unwrap();
    assert_ne!(&*root, &channel.replies[0]);
    let rejected = fresh.handle(channel.sent[1].clone()).unwrap();
    assert_eq!(
        ncp::decode(rejected.to_vec(), ncp::DEFAULT_BOUND)
            .unwrap()
            .message["code"],
        "ack_mismatch"
    );
    assert_eq!(fresh.state().high, 0);
}

fn python(mode: &str) -> ncp::binding::PipeChild {
    let mut command = Command::new(std::env::var_os("PYTHON").unwrap_or_else(|| "python3".into()));
    command
        .args(["-I", "-S", "-B"])
        .arg(PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../python/tests/test_calls.py"))
        .arg(mode);
    ncp::spawn(command).unwrap()
}

#[test]
fn rust_client_python_owner_preserve_spike_bytes() {
    let mut channel = python("--pipe-owner");
    let mut stream = CallStream::open(&mut channel, &contract(), LIMITS).unwrap();
    let array = Array::from_u32(&SPIKES);
    let first = stream
        .queue()
        .submit("echo", array.reference(0), &[array])
        .unwrap();
    let got = stream.advance().unwrap();
    assert_eq!(got.ticket, first);
    assert_eq!(got.result.unwrap().array_u32(0).unwrap(), SPIKES);
    stream.close().unwrap();
    drop(stream);
    assert!(channel.exit_status().unwrap().success());
}

#[test]
fn python_client_rust_owner_preserve_spike_bytes() {
    let mut channel = python("--pipe-client");
    let mut owner = Owner::new(contract(), CheckedOwner::new(echo, 60_000).unwrap());
    assert_eq!(
        ncp::serve_channel(&mut owner, &mut channel, None).unwrap(),
        "closed"
    );
    assert!(channel.exit_status().unwrap().success());
    assert_eq!(owner.state().high, 2);
}
