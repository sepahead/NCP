//! Optional application contract for bounded Rounds receipt reconciliation.
//!
//! The owner pins each channel to a trusted member before opening it. A committed
//! receipt establishes publication of a complete successful batch in this process,
//! not durable effects, client delivery or permission to release outputs.

use super::{RoundRecord, MAX_NAME};
use crate::client::Pending;
use crate::frame::{self, EncodeError, MAX_BOUND, MAX_INTEGER};
use crate::messages::{is_identity, is_identity_str, is_name, is_nonce, is_nonce_str};
use crate::{
    declined, AppError, Array, Channel, Client, Contract, Decoded, Error, Executed, Invalid,
    OpenInfo, Refused, Reply,
};
use serde_json::{json, Map, Value};
use std::collections::{HashMap, VecDeque};
use std::sync::Arc;

/// The application feature. This is not another revision of `ncp.rounds`.
pub const FEATURE: &str = "round.receipts";
/// The read-only operation in the application contract.
pub const OP: &str = "reconcile";
const VERSION: u64 = 1;
const MAX_ROWS: usize = 65536;
const MAX_WINDOW: usize = 1024;

fn member_ok(member: &str) -> bool {
    (1..=MAX_NAME).contains(&member.chars().count())
}
fn limits(window: usize, size: usize, members: usize) -> bool {
    (1..=MAX_WINDOW).contains(&window)
        && size <= MAX_BOUND
        && (window + 1).checked_mul(members).is_some_and(|rows| {
            rows <= MAX_ROWS && rows.checked_mul(size).is_some_and(|n| n <= MAX_BOUND)
        })
}

/// Retain at most `window` successful batches and `result_bytes` per member result.
/// The aggregate limit includes one staging batch. Zero bytes means evidence only.
#[derive(Debug, Clone, Copy)]
pub struct Policy {
    window: usize,
    result_bytes: usize,
}

impl Policy {
    /// Check local limits. [`super::Rounds::with_receipts`] also checks the roster size.
    pub fn new(window: usize, result_bytes: usize) -> Result<Self, String> {
        if !limits(window, result_bytes, 1) {
            return Err("invalid receipt retention limits".into());
        }
        Ok(Self {
            window,
            result_bytes,
        })
    }

    pub(super) fn check(
        self,
        contract: &Contract,
        step: &str,
        members: usize,
    ) -> Result<(), String> {
        if step == OP
            || contract.document()["operations"][OP]["round_receipts"]
                != json!({"version":VERSION,"step":step})
        {
            return Err(
                "the contract must dedicate reconcile to round_receipts for this step".into(),
            );
        }
        if !limits(self.window, self.result_bytes, members) {
            return Err("the roster and staging batch exceed the receipt limits".into());
        }
        Ok(())
    }

    pub(super) fn grant(
        self,
        info: &OpenInfo<'_>,
        pin: &str,
        step: &str,
    ) -> Result<Value, Refused> {
        if info.features.get(FEATURE) != Some(&json!({"version":VERSION,"member":pin})) {
            return Err(Refused::new(
                "this channel requires the matching round receipt feature",
            ));
        }
        Ok(
            json!({"version":VERSION,"member":pin,"step":step,"window":self.window,"result_bytes":self.result_bytes}),
        )
    }

    pub(super) fn snapshot(self, reply: &Reply) -> Result<Option<Arc<Vec<u8>>>, String> {
        match frame::encode_with(
            &json!({"body":reply.body}),
            &reply.arrays,
            None,
            Some(self.result_bytes),
        ) {
            Ok(bytes) => Ok(Some(Arc::new(bytes))),
            Err(EncodeError::TooLarge(_)) => Ok(None),
            Err(error) => Err(error.to_string()),
        }
    }
}

/// Save this evidence key before waiting for the original response.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Ticket {
    /// Identity of the original application contract.
    pub contract: String,
    /// Original Rounds history, not the history of a later lookup.
    pub history: String,
    /// Member pinned by the original channel.
    pub member: String,
    /// Number of the proposed round.
    pub round: u64,
    /// Identity of the actual original request frame.
    pub request: String,
}

/// Evidence about the prior command, distinct from the outcome of the query itself.
#[derive(Debug)]
pub enum Receipt {
    /// The request was reserved, added or in the batch being applied.
    Pending,
    /// The owner published the batch after the application returned all results.
    Committed {
        /// Whether the journal retained this result at lookup time.
        retained: bool,
        /// Present only when requested and retained. Includes the checked round record.
        result: Option<Reply>,
    },
    /// No matching evidence. This never means the command did not run.
    Unknown,
}

/// Request both capabilities. The member name is an expectation, not authorization.
pub fn features(member: &str) -> Map<String, Value> {
    Map::from_iter([
        (super::FEATURE.into(), super::parameters()),
        (FEATURE.into(), json!({"version":VERSION,"member":member})),
    ])
}

fn grant<C: Channel>(client: &Client<C>, member: &str) -> Result<(String, String, usize), Error> {
    let bad = || Error::Usage("missing or mismatched receipt grant; no operation sent".into());
    if !client.opened() || client.ended() || !member_ok(member) {
        return Err(bad());
    }
    let report = super::report(client).map_err(|_| bad())?;
    let value = &client.owner().ok_or_else(bad)?["features"][FEATURE];
    let step = value["step"].as_str().ok_or_else(bad)?;
    let integer = |field: &str| {
        value[field]
            .as_u64()
            .and_then(|n| usize::try_from(n).ok())
            .ok_or_else(bad)
    };
    if value.as_object().is_none_or(|map| map.len() != 5)
        || value["version"].as_u64() != Some(VERSION)
        || value["member"] != member
        || !is_name(step)
        || matches!(step, OP | "open" | "close")
        || step.starts_with("ncp.")
        || !limits(integer("window")?, integer("result_bytes")?, 1)
    {
        return Err(bad());
    }
    Ok((report.history, step.into(), integer("result_bytes")?))
}

/// Check both grants, then start one command. Finish with [`Client::finish`] as usual.
pub fn start<C: Channel>(
    client: &mut Client<C>,
    member: &str,
    op: &str,
    number: u64,
    mut body: Value,
    arrays: &[Array],
) -> Result<(Pending, Ticket), Error> {
    let (history, step, _) = grant(client, member)?;
    if step != op
        || !(1..=MAX_INTEGER).contains(&number)
        || !body.is_object()
        || body.get(super::ROUND).is_some()
    {
        return Err(Error::Usage(
            "expected the negotiated step, round number and body without ncp.round".into(),
        ));
    }
    body[super::ROUND] = json!({"agent":member,"round":number});
    let pending = client.start(op, body, arrays)?;
    let ticket = Ticket {
        contract: client.state().contract.clone(),
        history,
        member: member.into(),
        round: number,
        request: pending.identity.clone(),
    };
    Ok((pending, ticket))
}

/// Inspect the exact prior request. A query never binds a member, consumes a receipt
/// or retries a command. Any error describes the **lookup**, not the original step.
pub fn lookup<C: Channel>(
    client: &mut Client<C>,
    ticket: &Ticket,
    include_result: bool,
) -> Result<Receipt, Error> {
    if ticket.contract != client.state().contract
        || !is_nonce_str(&ticket.history)
        || !member_ok(&ticket.member)
        || !(1..=MAX_INTEGER).contains(&ticket.round)
        || !is_identity_str(&ticket.request)
    {
        return Err(Error::Usage("invalid receipt ticket or contract".into()));
    }
    let (history, _, budget) = grant(client, &ticket.member)?;
    let reply = client.call(
        OP,
        json!({"history":ticket.history,"member":ticket.member,"round":ticket.round,
        "request":ticket.request,"include_result":include_result}),
        &[],
    )?;
    let evidence = check_reply(&reply, ticket, &history, include_result, budget);
    if evidence.is_err() {
        let _ = client.close(); // keep the evidence error even if close also fails
    }
    evidence
}

fn check_reply(
    reply: &Decoded,
    ticket: &Ticket,
    history: &str,
    include_result: bool,
    budget: usize,
) -> Result<Receipt, Error> {
    let body = &reply.message["body"];
    let bad = || Error::Ended {
        code: "local.protocol".into(),
        executed: Executed::Yes,
        detail: "invalid reconcile response; no verdict on the prior command".into(),
        body: body.clone(),
        request: reply.message["request"].as_str().map(str::to_owned),
    };
    let fields = body.as_object().ok_or_else(bad)?.len();
    if body["history"] != history || body["member"] != ticket.member {
        return Err(bad());
    }
    if body["status"] == "unknown" && fields == 3 {
        return Ok(Receipt::Unknown);
    }
    if history != ticket.history
        || body["round"].as_u64() != Some(ticket.round)
        || body["request"] != ticket.request
    {
        return Err(bad());
    }
    if body["status"] == "pending" && fields == 5 {
        return Ok(Receipt::Pending);
    }
    let retained = body["retained"].as_bool().ok_or_else(bad)?;
    if retained && budget == 0 {
        return Err(bad());
    }
    let present = retained && include_result;
    if body["status"] != "committed" || fields != 6 + usize::from(present) {
        return Err(bad());
    }
    let result = if present {
        RoundRecord::check(
            reply,
            &body["result"],
            &ticket.request,
            &ticket.member,
            Some(ticket.round),
        )
        .map_err(|_| bad())?;
        Some(Reply {
            body: body["result"].clone(),
            arrays: reply.owned_arrays(),
        })
    } else {
        None
    };
    Ok(Receipt::Committed { retained, result })
}

pub(super) fn validate(body: &Value, pin: &str) -> Result<(), Invalid> {
    if body.as_object().is_none_or(|obj| obj.len() != 5)
        || body["member"] != pin
        || !is_nonce(&body["history"])
        || !body["round"]
            .as_u64()
            .is_some_and(|n| (1..=MAX_INTEGER).contains(&n))
        || !is_identity(&body["request"])
        || !body["include_result"].is_boolean()
    {
        return Err(declined(
            "reconcile needs the channel member and a complete receipt key",
        ));
    }
    Ok(())
}

pub(super) type Rows = HashMap<String, (String, Option<Arc<Vec<u8>>>)>;

// Synchronized by the existing coordinator mutex. Keep individual query decoding
// and all application output encoding outside that lock.
#[derive(Default)]
pub(super) struct Journal {
    pub pending: HashMap<String, (u64, String)>,
    batches: VecDeque<(u64, Rows)>,
}

impl Journal {
    pub fn publish(&mut self, number: u64, rows: Rows, policy: Policy) {
        if self.batches.len() == policy.window {
            self.batches.pop_front();
        }
        self.batches.push_back((number, rows));
        self.pending.clear();
    }

    pub fn read(
        &self,
        history: &str,
        member: &str,
        query: &Value,
    ) -> (Value, Option<Arc<Vec<u8>>>) {
        let mut body = json!({"history":history,"member":member,"status":"unknown"});
        if query["history"] == history {
            if let Some((number, id)) = self.pending.get(member) {
                if query["round"] == *number && query["request"] == *id {
                    body["status"] = json!("pending");
                    body["round"] = json!(number);
                    body["request"] = json!(id);
                    return (body, None);
                }
            }
            for (number, rows) in self.batches.iter().rev() {
                if query["round"] != *number {
                    continue;
                }
                if let Some((id, data)) = rows.get(member) {
                    if query["request"] == *id {
                        body["status"] = json!("committed");
                        body["round"] = json!(number);
                        body["request"] = json!(id);
                        body["retained"] = json!(data.is_some());
                        return (
                            body,
                            if query["include_result"] == true {
                                data.clone()
                            } else {
                                None
                            },
                        );
                    }
                }
                break;
            }
        }
        (body, None)
    }
}

pub(super) fn answer((mut body, blob): (Value, Option<Arc<Vec<u8>>>)) -> Result<Reply, AppError> {
    if let Some(data) = blob {
        let mut decoded = frame::decode(data.as_ref().clone(), data.len())?;
        body["result"] = decoded.message["body"].take();
        return Ok(Reply {
            body,
            arrays: decoded.owned_arrays(),
        });
    }
    Ok(body.into())
}
