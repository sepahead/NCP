//! Dedicated application contract; the baseline Rounds feature alone never authorizes recovery.

use ncp::rounds::{
    self,
    receipts::{self, Policy, Receipt, Ticket},
};
use ncp::{
    AppError, Array, Channel, ChannelError, Client, Contract, Dtype, Error, Executed, Handler,
    Invalid, OpenInfo, Owner, Refused, Reply, Request, RoundRecord, Rounds,
};
use serde_json::{json, Map, Value};
use std::{
    collections::HashMap,
    sync::{
        atomic::{AtomicUsize, Ordering},
        Arc,
    },
    thread,
    time::Duration,
};

const WAIT: Duration = Duration::from_secs(5);
fn contract() -> Contract {
    Contract::from_bytes(include_bytes!("../examples/round_receipts.json").to_vec()).unwrap()
}
fn cases() -> Value {
    serde_json::from_str(include_str!("data/round_receipts.json")).unwrap()
}

struct Local<H: Handler> {
    owner: Owner<H>,
    reply: Option<Vec<u8>>,
}
impl<H: Handler> Channel for Local<H> {
    fn lossy(&self) -> bool {
        false
    }
    fn send(&mut self, request: &[u8]) -> std::io::Result<()> {
        let answer = self.owner.handle(request.to_vec()).unwrap();
        if self.owner.ended() {
            self.owner.finish("ended");
        }
        assert_eq!(self.owner.handle(request.to_vec()).unwrap(), answer);
        self.reply = Some(answer.to_vec());
        Ok(())
    }
    fn receive(&mut self, _: usize) -> Result<Vec<u8>, ChannelError> {
        self.reply.take().ok_or(ChannelError::Timeout)
    }
    fn close(&mut self) {
        self.owner.finish("lost");
    }
}
fn local<H: Handler>(owner: Owner<H>, features: Map<String, Value>) -> Client<Local<H>> {
    Client::new(Local { owner, reply: None }, &contract()).with_features(features)
}
fn start<C: Channel>(
    c: &mut Client<C>,
    member: &str,
    k: u64,
    value: u32,
) -> Result<(ncp::client::Pending, Ticket), Error> {
    let cmd = Array::from_u32(&[value]);
    receipts::start(
        c,
        member,
        "step",
        k,
        json!({"cmd":cmd.reference(0)}),
        &[cmd],
    )
}
fn unused(_: u64, _: &[(String, Value)]) -> Result<HashMap<String, Reply>, AppError> {
    panic!("unexpected application entry")
}

#[test]
fn retention_is_hard_bounded_and_requires_the_dedicated_contract() {
    for case in cases()["limits"].as_array().unwrap() {
        let names = (0..case["members"].as_u64().unwrap())
            .map(|m| m.to_string())
            .collect();
        let configured = Policy::new(
            case["window"].as_u64().unwrap() as usize,
            case["bytes"].as_u64().unwrap() as usize,
        )
        .and_then(|policy| {
            Rounds::new(contract(), "step", names, WAIT, unused)?.with_receipts(policy)
        });
        assert_eq!(
            configured.is_ok(),
            case["valid"].as_bool().unwrap(),
            "{case}"
        );
    }
    assert!(Policy::new(usize::MAX, usize::MAX).is_err());
    let wrong=Contract::from_bytes(br#"{"ncp_contract":1,"application":"world","version":"1","operations":{"step":{},"reconcile":{}},"streams":{}}"#.to_vec()).unwrap();
    assert!(Rounds::new(wrong, "step", vec!["a".into()], WAIT, unused)
        .unwrap()
        .with_receipts(Policy::new(1, 0).unwrap())
        .is_err());
    let old = Rounds::new(contract(), "step", vec!["a".into()], WAIT, unused).unwrap();
    let active = old.owner();
    assert!(old.with_receipts(Policy::new(1, 0).unwrap()).is_err());
    drop(active);
}

#[test]
fn no_fallback_or_cross_member_request_before_application() {
    let w = Rounds::new(
        contract(),
        "step",
        vec!["a".into(), "b".into()],
        WAIT,
        rounds::with_frames(|_, _| panic!("application must not start")),
    )
    .unwrap()
    .with_receipts(Policy::new(1, 4096).unwrap())
    .unwrap();
    assert!(w.owner_for("missing").is_err());
    let mut wrong = receipts::features("a");
    wrong[receipts::FEATURE]["version"] = json!(true);
    for features in [
        Map::new(),
        receipts::features("b"),
        wrong,
        Map::from_iter([(rounds::FEATURE.into(), rounds::parameters())]),
    ] {
        let err = local(w.owner_for("a").unwrap(), features)
            .open()
            .unwrap_err();
        assert_eq!(err.code(), Some("refused"));
    }
    let wrong_contract=Contract::from_bytes(br#"{"ncp_contract":1,"application":"receipt-world","version":"0","operations":{"step":{}},"streams":{}}"#.to_vec()).unwrap();
    let mut mismatch = Client::new(
        Local {
            owner: w.owner_for("a").unwrap(),
            reply: None,
        },
        &wrong_contract,
    )
    .with_features(receipts::features("a"));
    assert_eq!(
        mismatch.open().unwrap_err().code(),
        Some("contract_mismatch")
    );
    let old = Rounds::new(contract(), "step", vec!["a".into()], WAIT, unused).unwrap();
    let mut legacy = local(old.owner(), receipts::features("a"));
    legacy.open().unwrap();
    assert!(matches!(
        start(&mut legacy, "a", 1, 7),
        Err(Error::Usage(_))
    ));
    assert_eq!(legacy.state().seq, 0);
    let mut c = local(w.owner_for("a").unwrap(), receipts::features("a"));
    c.open().unwrap();
    let array = Array::from_u32(&[7]);
    let body = json!({"ncp.round":{"round":1,"agent":"b"},"cmd":array.reference(0)});
    assert_eq!(
        c.call("step", body, &[array]).unwrap_err().code(),
        Some("body_invalid")
    );
    let query = json!({"history":w.history(),"round":1,"member":"a","request":"1".repeat(64),"include_result":false});
    for patch in cases()["bad_queries"].as_array().unwrap() {
        let mut invalid = query.clone();
        invalid
            .as_object_mut()
            .unwrap()
            .extend(patch.as_object().unwrap().clone());
        assert_eq!(
            c.call(receipts::OP, invalid, &[]).unwrap_err().code(),
            Some("body_invalid"),
            "{patch}"
        );
    }
    assert_eq!(w.closed(), 0);
    assert!(!w.failed());
}

#[derive(Default)]
struct Reports {
    grant: Map<String, Value>,
    evidence: Map<String, Value>,
    wrong_row: bool,
}
impl Handler for Reports {
    fn open(&mut self, _: &OpenInfo<'_>) -> Result<Map<String, Value>, Refused> {
        let mut grant =
            json!({"member":"a","version":1,"window":1,"step":"step","result_bytes":4096});
        grant.as_object_mut().unwrap().extend(self.grant.clone());
        Ok(Map::from_iter([
            (
                rounds::FEATURE.into(),
                json!({"rev":3,"history":"0".repeat(32),"closed":1}),
            ),
            (receipts::FEATURE.into(), grant),
        ]))
    }
    fn validate(&mut self, _: &Request<'_>) -> Result<(), Invalid> {
        Ok(())
    }
    fn execute(&mut self, request: &Request<'_>) -> Result<Reply, AppError> {
        let mut body = json!({"status":"committed","member":"a","round":1,"history":"0".repeat(32),"request":"b".repeat(64),"retained":false});
        body.as_object_mut().unwrap().extend(self.evidence.clone());
        if self.wrong_row {
            let raw = &request.decoded.frame;
            let rows = Array::new(Dtype::U8, vec![1, 32], raw[raw.len() - 32..].to_vec()).unwrap();
            body["retained"] = json!(true);
            body["result"] = json!({"ncp.round_record":{"round":1,"agents":["a"],"missing":[],"requests":rows.reference(0)}});
            return Ok(Reply {
                body,
                arrays: vec![rows],
            });
        }
        Ok(body.into())
    }
}
fn reported(app: Reports) -> Client<Local<Reports>> {
    let mut c = local(Owner::new(contract(), app), receipts::features("a"));
    c.open().unwrap();
    c
}
#[test]
fn an_ok_lookup_does_not_validate_the_prior_command_by_itself() {
    let mut ticket = Ticket {
        contract: contract().identity().into(),
        history: "0".repeat(32),
        member: "a".into(),
        round: 1,
        request: "b".repeat(64),
    };
    for fields in cases()["bad_grants"].as_array().unwrap() {
        let mut c = reported(Reports {
            grant: fields.as_object().unwrap().clone(),
            ..Default::default()
        });
        assert!(
            matches!(start(&mut c, "a", 1, 7), Err(Error::Usage(_))),
            "{fields}"
        );
        assert_eq!(c.state().seq, 0);
    }
    for fields in cases()["bad_evidence"].as_array().unwrap() {
        let mut c = reported(Reports {
            evidence: fields.as_object().unwrap().clone(),
            ..Default::default()
        });
        let err = receipts::lookup(&mut c, &ticket, false).unwrap_err();
        assert!(c.ended());
        assert_eq!(
            (err.code(), err.executed()),
            (Some("local.protocol"), Executed::Yes)
        );
        assert!(matches!(err,Error::Ended{request:Some(id),..} if id!=ticket.request));
    }
    let mut c = reported(Reports {
        wrong_row: true,
        ..Default::default()
    });
    assert_eq!(
        receipts::lookup(&mut c, &ticket, true).unwrap_err().code(),
        Some("local.protocol")
    );
    ticket.history = "2".repeat(32);
    let mut peer = reported(Reports::default());
    assert_eq!(
        receipts::lookup(&mut peer, &ticket, false)
            .unwrap_err()
            .code(),
        Some("local.protocol")
    );
}

#[test]
fn distinct_receipts_survive_member_disconnect_without_crossing_pins() {
    let starts = Arc::new(AtomicUsize::new(0));
    let calls = starts.clone();
    let w = Rounds::new(
        contract(),
        "step",
        vec!["b".into(), "a".into()],
        WAIT,
        rounds::with_frames(move |_, inputs| {
            calls.fetch_add(1, Ordering::Relaxed);
            let mut results = HashMap::new();
            for (member, input) in inputs {
                let value = Array::from_u32(&input.array_u32(0).unwrap());
                let extra = if member == "b" {
                    "x".repeat(4096)
                } else {
                    String::new()
                };
                results.insert(
                    member.clone(),
                    Reply {
                        body: json!({"value":value.reference(0),"extra":extra}),
                        arrays: vec![value],
                    },
                );
            }
            Ok(results)
        }),
    )
    .unwrap()
    .with_receipts(Policy::new(2, 1024).unwrap())
    .unwrap();
    let open = |member| {
        let mut owner = w.owner_for(member).unwrap();
        let (wire, mut server) = ncp::channel_pair(4);
        let worker =
            thread::spawn(move || ncp::serve_channel(&mut owner, &mut server, None).unwrap());
        let mut c = Client::new(wire.with_timeout(Some(WAIT)), &contract())
            .with_features(receipts::features(member));
        c.open().unwrap();
        (c, worker)
    };
    let (mut a, wa) = open("a");
    let (mut b, wb) = open("b");
    let (p, t) = start(&mut a, "a", 1, 7).unwrap();
    let (q, u) = start(&mut b, "b", 1, 11).unwrap();
    let a_record = RoundRecord::of(&a.finish(p).unwrap(), "a", Some(1)).unwrap();
    let b_record = RoundRecord::of(&b.finish(q).unwrap(), "b", Some(1)).unwrap();
    assert_eq!(a_record, b_record);
    a.close().unwrap();
    assert_eq!(wa.join().unwrap(), "closed");
    let mut query = local(w.owner_for("a").unwrap(), receipts::features("a"));
    query.open().unwrap();
    let wrong = Ticket {
        request: u.request.clone(),
        ..t.clone()
    };
    assert!(matches!(
        receipts::lookup(&mut query, &wrong, true).unwrap(),
        Receipt::Unknown
    ));
    assert!(matches!(
        receipts::lookup(&mut b, &u, true).unwrap(),
        Receipt::Committed {
            retained: false,
            result: None
        }
    ));
    for _ in 0..2 {
        let Receipt::Committed {
            retained: true,
            result: Some(mut result),
        } = receipts::lookup(&mut query, &t, true).unwrap()
        else {
            panic!("missing output")
        };
        assert_eq!(result.arrays[0].data, 7u32.to_le_bytes());
        result.arrays[0].data.clear();
    }
    b.close().unwrap();
    assert_eq!(wb.join().unwrap(), "closed");
    assert_eq!(starts.load(Ordering::Relaxed), 1);
}

#[test]
fn no_publication_for_invalid_batch_or_unwind() {
    for panic in [false, true] {
        let w = Rounds::new(
            contract(),
            "step",
            vec!["a".into()],
            WAIT,
            rounds::with_frames(move |_, _| {
                assert!(!panic, "interrupted");
                Ok(HashMap::from([(
                    "a".to_owned(),
                    Reply::from(json!({"value":11})),
                )]))
            }),
        )
        .unwrap()
        .with_receipts(Policy::new(1, 0).unwrap())
        .unwrap();
        let mut c = local(w.owner_for("a").unwrap(), receipts::features("a"));
        c.open().unwrap();
        let (pending, ticket) = start(&mut c, "a", 1, 7).unwrap();
        assert_eq!(c.finish(pending).unwrap_err().executed(), Executed::Unknown);
        let mut fresh = local(w.owner_for("a").unwrap(), receipts::features("a"));
        fresh.open().unwrap();
        assert!(matches!(
            receipts::lookup(&mut fresh, &ticket, true).unwrap(),
            Receipt::Unknown
        ));
        assert!(w.failed());
    }
}

#[test]
fn zero_retention_stores_positive_evidence_without_output() {
    let w = Rounds::new(
        contract(),
        "step",
        vec!["a".into()],
        WAIT,
        rounds::with_frames(|_, inputs| {
            let arrays = inputs[0].1.owned_arrays();
            Ok(HashMap::from([(
                "a".into(),
                Reply {
                    body: json!({"value":arrays[0].reference(0)}),
                    arrays,
                },
            )]))
        }),
    )
    .unwrap()
    .with_receipts(Policy::new(1, 0).unwrap())
    .unwrap();
    let mut c = local(w.owner_for("a").unwrap(), receipts::features("a"));
    c.open().unwrap();
    let (pending, ticket) = start(&mut c, "a", 1, 7).unwrap();
    RoundRecord::of(&c.finish(pending).unwrap(), "a", Some(1)).unwrap();
    assert!(matches!(
        receipts::lookup(&mut c, &ticket, true).unwrap(),
        Receipt::Committed {
            retained: false,
            result: None
        }
    ));
    assert_eq!(w.closed(), 1);
}
