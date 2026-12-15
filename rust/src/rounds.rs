//! The rounds profile, revision 3 (spec/NCP-2-ROUNDS.md): one owner applies the requests of many
//! agents in rounds, in a fixed member order, and returns the exact round record to each agent.

use crate::client::{Channel, Client, Error};
use crate::contract::Contract;
use crate::frame::{self, Array, Decoded, Dtype, Key, DEFAULT_BOUND};
use crate::messages::is_nonce;
use crate::owner::{
    conflict, declined, AppError, Decline, DeclineCode, Handler, Invalid, OpenInfo, Owner, Reply,
    Request,
};
use serde_json::{json, Map, Value};
use std::collections::{HashMap, HashSet};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Arc, Condvar, Mutex, PoisonError};
use std::time::{Duration, Instant};

/// The feature name.
pub const FEATURE: &str = "ncp.rounds";
/// The request body member naming the agent and round.
pub const ROUND: &str = "ncp.round";
/// The response body member carrying the round record.
pub const RECORD: &str = "ncp.round_record";
/// The maximum character length of a member name.
pub const MAX_NAME: usize = 128;
/// The revision of the profile that this module speaks (specification, section 17, rule 1).
pub const REVISION: u64 = 3;

/// `body_invalid`: the session did not enable the rounds profile.
pub const NO_FEATURE: &str = "ncp.rounds.feature";
/// `body_invalid`: the agent is not a declared member.
pub const UNKNOWN_MEMBER: &str = "ncp.rounds.member";
/// `conflict` (`{"failed": K}`): an earlier round failed and rounds have stopped.
pub const STOPPED: &str = "ncp.rounds.stopped";
/// `conflict`: the session or member is bound to another.
pub const BOUND: &str = "ncp.rounds.bound";
/// `conflict` (`{"missed": K}`): the member missed round `K` and is permanently excluded.
pub const EXCLUDED: &str = "ncp.rounds.excluded";
/// `conflict` (`{"next": K + 1}`): the requested round is not the open round.
pub const NOT_OPEN: &str = "ncp.rounds.round";
/// `conflict`: the member already has a request in the open round.
pub const DUPLICATE: &str = "ncp.rounds.duplicate";

/// All decline reasons of the rounds profile.
pub const REASONS: [&str; 7] = [
    NO_FEATURE,
    UNKNOWN_MEMBER,
    STOPPED,
    BOUND,
    EXCLUDED,
    NOT_OPEN,
    DUPLICATE,
];

/// The parameters with which a client asks for the profile in its `open` request: insert them
/// under [`FEATURE`] into the features of [`Client::with_features`].
pub fn parameters() -> Value {
    json!({"rev": [REVISION]})
}

fn speaks(parameters: Option<&Value>) -> bool {
    parameters
        .and_then(|p| p.get("rev"))
        .and_then(Value::as_array)
        .is_some_and(|revisions| revisions.iter().any(|r| r.as_u64() == Some(REVISION)))
}

fn refused(reason: &str, detail: String, facts: Option<Value>) -> Invalid {
    let mut members = Map::new();
    if let Some(facts) = facts {
        members.insert(FEATURE.to_owned(), facts);
    }
    conflict(reason, detail).members(members)
}

fn body_invalid_reason(reason: &str, detail: &str) -> Invalid {
    Invalid::Declined(Decline {
        code: DeclineCode::BodyInvalid,
        reason: Some(reason.to_owned()),
        detail: detail.to_owned(),
        members: Map::new(),
    })
}

fn hex_to_32(hex: &str) -> Option<[u8; 32]> {
    let bytes = hex.as_bytes();
    if bytes.len() != 64 {
        return None;
    }
    let val = |b: u8| -> Option<u8> {
        match b {
            b'0'..=b'9' => Some(b - b'0'),
            b'a'..=b'f' => Some(b - b'a' + 10),
            _ => None,
        }
    };
    let mut out = [0u8; 32];
    for i in 0..32 {
        out[i] = (val(bytes[2 * i])? << 4) | val(bytes[2 * i + 1])?;
    }
    Some(out)
}

/// The report of the `open` response for the rounds profile (profile, rule 3.2).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Report {
    /// The profile revision enabled by the owner.
    pub rev: u64,
    /// The last round that had closed when the owner answered `open`.
    pub closed: u64,
    /// The history identity of this owner instance (changes across restarts).
    pub history: String,
}

/// Read and validate the rounds profile report from an opened [`Client`].
pub fn report<C: Channel>(client: &Client<C>) -> Result<Report, Error> {
    let bad = || {
        Error::Usage(format!(
            "the owner did not enable {FEATURE} (revision {REVISION} of the profile)"
        ))
    };
    let enabled = client.enabled();
    let granted = enabled
        .get(FEATURE)
        .and_then(Value::as_object)
        .ok_or_else(bad)?;
    let rev = granted.get("rev").and_then(Value::as_u64).ok_or_else(bad)?;
    if rev != REVISION {
        return Err(bad());
    }
    let closed = granted
        .get("closed")
        .and_then(Value::as_u64)
        .ok_or_else(bad)?;
    let history = granted
        .get("history")
        .filter(|h| is_nonce(h))
        .and_then(Value::as_str)
        .ok_or_else(bad)?
        .to_owned();
    Ok(Report {
        rev,
        closed,
        history,
    })
}

/// The record of one round, as an agent received it (spec/NCP-2-ROUNDS.md).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct RoundRecord {
    /// The round number (starting at 1).
    pub round: u64,
    /// The names of the agents whose requests the round applied, in member order.
    pub agents: Vec<String>,
    /// The 64-hex SHA-256 request identities, in the exact order of `agents`.
    pub requests: Vec<String>,
    /// The names of the members excluded when this round closed, in member order.
    pub missing: Vec<String>,
}

impl RoundRecord {
    /// Read and validate the round record from an `ok` response, verifying that it lists
    /// `decoded`'s request identity for `agent`.
    pub fn of(
        decoded: &Decoded,
        agent: &str,
        expected_round: Option<u64>,
    ) -> Result<RoundRecord, Error> {
        let bad = |msg: &str| Error::Usage(msg.to_owned());
        let record = decoded
            .message
            .get("body")
            .and_then(Value::as_object)
            .and_then(|b| b.get(RECORD))
            .and_then(Value::as_object)
            .ok_or_else(|| bad("the response has no round record"))?;
        if record.len() != 4
            || !record.contains_key("round")
            || !record.contains_key("agents")
            || !record.contains_key("requests")
            || !record.contains_key("missing")
        {
            return Err(bad("the response has no round record"));
        }
        let round = record["round"]
            .as_u64()
            .filter(|&r| r >= 1)
            .ok_or_else(|| bad("bad round record"))?;
        if let Some(exp) = expected_round {
            if round != exp {
                return Err(bad("bad round record"));
            }
        }
        let parse_names = |val: &Value| -> Result<Vec<String>, Error> {
            let arr = val.as_array().ok_or_else(|| bad("bad round record"))?;
            let mut out = Vec::with_capacity(arr.len());
            let mut seen = HashSet::with_capacity(arr.len());
            for item in arr {
                let s = item
                    .as_str()
                    .filter(|s| {
                        let len = s.chars().count();
                        (1..=MAX_NAME).contains(&len)
                    })
                    .ok_or_else(|| bad("bad round record"))?;
                if !seen.insert(s) {
                    return Err(bad("bad round record"));
                }
                out.push(s.to_owned());
            }
            Ok(out)
        };
        let agents = parse_names(&record["agents"])?;
        let missing = parse_names(&record["missing"])?;
        let agent_set: HashSet<&str> = agents.iter().map(String::as_str).collect();
        if missing.iter().any(|m| agent_set.contains(m.as_str())) {
            return Err(bad("bad round record"));
        }
        let req_ref = record["requests"]
            .as_object()
            .and_then(|o| o.get("ncp.array"))
            .and_then(Value::as_object)
            .ok_or_else(|| bad("bad round record"))?;
        if req_ref.get("dtype").and_then(Value::as_str) != Some("u8") {
            return Err(bad("bad round record"));
        }
        let shape = req_ref
            .get("shape")
            .and_then(Value::as_array)
            .ok_or_else(|| bad("bad round record"))?;
        if shape.len() != 2
            || shape[0].as_u64() != Some(agents.len() as u64)
            || shape[1].as_u64() != Some(32)
        {
            return Err(bad("bad round record"));
        }
        let att_idx = req_ref
            .get("att")
            .and_then(Value::as_u64)
            .ok_or_else(|| bad("bad round record"))? as usize;
        let bytes = decoded
            .array_bytes(att_idx)
            .ok_or_else(|| bad("bad round record"))?;
        if bytes.len() != agents.len() * 32 {
            return Err(bad("bad round record"));
        }
        let requests: Vec<String> = (0..agents.len())
            .map(|i| frame::hex(&bytes[i * 32..(i + 1) * 32]))
            .collect();
        let req_id = decoded
            .message
            .get("request")
            .and_then(Value::as_str)
            .ok_or_else(|| bad("bad round record"))?;
        let pos = agents
            .iter()
            .position(|a| a == agent)
            .ok_or_else(|| bad("the round record does not list this request as the agent's"))?;
        if requests[pos] != req_id {
            return Err(bad(
                "the round record does not list this request as the agent's",
            ));
        }
        Ok(RoundRecord {
            round,
            agents,
            requests,
            missing,
        })
    }
}

/// Application callback that computes one round's results from the ordered member inputs.
pub trait RoundStep: Send + Sync {
    /// Apply the requests of `round` in declared member order and return one [`Reply`] per agent.
    fn step(
        &self,
        round: u64,
        inputs: &[(String, Value)],
    ) -> Result<HashMap<String, Reply>, AppError>;
}

impl<F> RoundStep for F
where
    F: Fn(u64, &[(String, Value)]) -> Result<HashMap<String, Reply>, AppError> + Send + Sync,
{
    fn step(
        &self,
        round: u64,
        inputs: &[(String, Value)],
    ) -> Result<HashMap<String, Reply>, AppError> {
        self(round, inputs)
    }
}

struct SlotOutcome {
    done: bool,
    result: Option<Reply>,
    error: Option<String>,
}

struct Slot {
    request_id: String,
    body: Mutex<Option<Value>>,
    outcome: Mutex<SlotOutcome>,
    cond: Condvar,
}

impl Slot {
    fn new(request_id: String) -> Arc<Slot> {
        Arc::new(Slot {
            request_id,
            body: Mutex::new(None),
            outcome: Mutex::new(SlotOutcome {
                done: false,
                result: None,
                error: None,
            }),
            cond: Condvar::new(),
        })
    }

    fn finish_ok(&self, reply: Reply) {
        let mut guard = self.outcome.lock().unwrap_or_else(PoisonError::into_inner);
        guard.done = true;
        guard.result = Some(reply);
        self.cond.notify_all();
    }

    fn finish_err(&self, err: String) {
        let mut guard = self.outcome.lock().unwrap_or_else(PoisonError::into_inner);
        guard.done = true;
        guard.error = Some(err);
        self.cond.notify_all();
    }
}

struct RoundsState {
    closed: u64,
    excluded: HashMap<String, u64>,
    error: Option<String>,
    sessions: HashMap<String, u64>,
    slots: HashMap<String, Arc<Slot>>,
    pending: usize,
    opened: Option<Duration>,
}

struct RoundsInner<S> {
    contract: Contract,
    op: String,
    members: Vec<String>,
    member_set: HashSet<String>,
    step: S,
    deadline: Duration,
    history: String,
    max_bound: usize,
    check_digests: bool,
    key: Option<Key>,
    clock: Box<dyn Fn() -> Duration + Send + Sync>,
    next_handler_id: AtomicU64,
    state: Mutex<RoundsState>,
    cond: Condvar,
}

/// Serve many agents in deterministic rounds (spec/NCP-2-ROUNDS.md, revision 3).
///
/// Cloneable handle sharing the round barrier across per-session owner threads.
pub struct Rounds<S> {
    inner: Arc<RoundsInner<S>>,
}

impl<S> Clone for Rounds<S> {
    fn clone(&self) -> Self {
        Rounds {
            inner: self.inner.clone(),
        }
    }
}

impl<S> std::fmt::Debug for Rounds<S> {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        let guard = self
            .inner
            .state
            .lock()
            .unwrap_or_else(PoisonError::into_inner);
        f.debug_struct("Rounds")
            .field("op", &self.inner.op)
            .field("members", &self.inner.members)
            .field("closed", &guard.closed)
            .field("history", &self.inner.history)
            .field("excluded", &guard.excluded)
            .field("failed", &guard.error.is_some())
            .finish()
    }
}

impl<S: RoundStep> Rounds<S> {
    /// Create a new `Rounds` coordinator with monotonic wall-clock timing.
    pub fn new(
        contract: Contract,
        op: impl Into<String>,
        members: Vec<String>,
        deadline: Duration,
        step: S,
    ) -> Result<Rounds<S>, String> {
        let origin = Instant::now();
        Self::with_clock(contract, op, members, deadline, step, move || {
            origin.elapsed()
        })
    }

    /// Create a new `Rounds` coordinator with a custom monotonic clock (for deterministic tests
    /// and exhaustive model checking).
    pub fn with_clock<C>(
        contract: Contract,
        op: impl Into<String>,
        members: Vec<String>,
        deadline: Duration,
        step: S,
        clock: C,
    ) -> Result<Rounds<S>, String>
    where
        C: Fn() -> Duration + Send + Sync + 'static,
    {
        if members.is_empty() {
            return Err("members must be non-empty".into());
        }
        let mut member_set = HashSet::with_capacity(members.len());
        for name in &members {
            let len = name.chars().count();
            if !(1..=MAX_NAME).contains(&len) || !member_set.insert(name.clone()) {
                return Err(format!(
                    "members: one or more distinct names of 1 to {MAX_NAME} characters"
                ));
            }
        }
        if deadline.is_zero() {
            return Err("deadline must be positive".into());
        }
        let op = op.into();
        if !contract.has_operation(&op) {
            return Err(format!("the contract has no operation {op:?}"));
        }
        Ok(Rounds {
            inner: Arc::new(RoundsInner {
                contract,
                op,
                members,
                member_set,
                step,
                deadline,
                history: crate::random_nonce(),
                max_bound: DEFAULT_BOUND,
                check_digests: true,
                key: None,
                clock: Box::new(clock),
                next_handler_id: AtomicU64::new(1),
                state: Mutex::new(RoundsState {
                    closed: 0,
                    excluded: HashMap::new(),
                    error: None,
                    sessions: HashMap::new(),
                    slots: HashMap::new(),
                    pending: 0,
                    opened: None,
                }),
                cond: Condvar::new(),
            }),
        })
    }

    /// Return a new handle whose owners use `max_bound` (must be called before cloning/serving).
    pub fn with_max_bound(mut self, max_bound: usize) -> Rounds<S> {
        if let Some(inner) = Arc::get_mut(&mut self.inner) {
            inner.max_bound = max_bound;
        }
        self
    }

    /// Return a new handle whose owners authenticate frames with `key` (before cloning/serving).
    pub fn with_key(mut self, key: Key) -> Rounds<S> {
        if let Some(inner) = Arc::get_mut(&mut self.inner) {
            inner.key = Some(key);
        }
        self
    }

    /// Create a fresh [`Owner`] for one agent's session.
    pub fn owner(&self) -> Owner<AgentHandler<S>> {
        let id = self.inner.next_handler_id.fetch_add(1, Ordering::Relaxed);
        let handler = AgentHandler {
            rounds: self.clone(),
            id,
            agent: None,
        };
        let mut owner =
            Owner::new(self.inner.contract.clone(), handler).with_max_bound(self.inner.max_bound);
        if !self.inner.check_digests {
            owner = owner.without_digest_check();
        }
        if let Some(key) = &self.inner.key {
            owner = owner.with_key(key.clone());
        }
        owner
    }

    /// The last round number that closed (`0` before round 1 closes).
    pub fn closed(&self) -> u64 {
        self.inner
            .state
            .lock()
            .unwrap_or_else(PoisonError::into_inner)
            .closed
    }

    /// The history identity of this coordinator instance.
    pub fn history(&self) -> &str {
        &self.inner.history
    }

    /// The declared member names in member order.
    pub fn members(&self) -> &[String] {
        &self.inner.members
    }

    /// Map of excluded member names to the round number each missed.
    pub fn excluded(&self) -> HashMap<String, u64> {
        self.inner
            .state
            .lock()
            .unwrap_or_else(PoisonError::into_inner)
            .excluded
            .clone()
    }

    /// Whether a round step has failed (stopping all later rounds).
    pub fn failed(&self) -> bool {
        self.inner
            .state
            .lock()
            .unwrap_or_else(PoisonError::into_inner)
            .error
            .is_some()
    }

    fn report_open(&self, info: &OpenInfo<'_>) -> Option<Value> {
        if !speaks(info.features.get(FEATURE)) {
            return None;
        }
        let closed = self
            .inner
            .state
            .lock()
            .unwrap_or_else(PoisonError::into_inner)
            .closed;
        Some(json!({
            "rev": REVISION,
            "closed": closed,
            "history": self.inner.history,
        }))
    }

    fn close_round_locked(&self, guard: &mut RoundsState, number: u64) {
        let mut applied: Vec<(String, Arc<Slot>)> = Vec::with_capacity(guard.slots.len());
        let mut missing: Vec<String> = Vec::new();
        for member in &self.inner.members {
            if let Some(slot) = guard.slots.get(member) {
                applied.push((member.clone(), slot.clone()));
            } else if !guard.excluded.contains_key(member) {
                missing.push(member.clone());
            }
        }
        for member in &missing {
            guard.excluded.insert(member.clone(), number);
        }
        let inputs: Vec<(String, Value)> = applied
            .iter()
            .map(|(agent, slot)| {
                let body = slot
                    .body
                    .lock()
                    .unwrap_or_else(PoisonError::into_inner)
                    .clone()
                    .unwrap_or(Value::Null);
                (agent.clone(), body)
            })
            .collect();
        let step_outcome: Result<Vec<(Arc<Slot>, Reply)>, String> = (|| {
            let mut results = self
                .inner
                .step
                .step(number, &inputs)
                .map_err(|e| e.to_string())?;
            if results.len() != applied.len()
                || !applied.iter().all(|(a, _)| results.contains_key(a))
            {
                return Err("step must return one result for each agent of the round".into());
            }
            let mut req_bytes = Vec::with_capacity(applied.len() * 32);
            for (_, slot) in &applied {
                let digest = hex_to_32(&slot.request_id)
                    .ok_or_else(|| "invalid request identity".to_owned())?;
                req_bytes.extend_from_slice(&digest);
            }
            let agents_json: Vec<Value> = applied.iter().map(|(a, _)| json!(a)).collect();
            let missing_json: Vec<Value> = missing.iter().map(|m| json!(m)).collect();
            let req_array = Array::new(Dtype::U8, vec![applied.len() as u64, 32], req_bytes)
                .map_err(|e| e.to_string())?;
            let mut out = Vec::with_capacity(applied.len());
            for (agent, slot) in &applied {
                let mut reply = results.remove(agent).expect("agent present");
                let Some(obj) = reply.body.as_object_mut() else {
                    return Err(format!("the result for {agent} must be an object"));
                };
                if obj.contains_key(RECORD) {
                    return Err(format!("the result for {agent} must not contain {RECORD}"));
                }
                let att_idx = reply.arrays.len();
                let record = json!({
                    "round": number,
                    "agents": agents_json,
                    "requests": req_array.reference(att_idx),
                    "missing": missing_json,
                });
                obj.insert(RECORD.to_owned(), record);
                reply.arrays.push(req_array.clone());
                out.push((slot.clone(), reply));
            }
            Ok(out)
        })();
        guard.closed = number;
        guard.slots.clear();
        guard.opened = None;
        match step_outcome {
            Ok(pairs) => {
                for (slot, reply) in pairs {
                    slot.finish_ok(reply);
                }
            }
            Err(err) => {
                guard.error = Some(err.clone());
                for (_, slot) in applied {
                    slot.finish_err(err.clone());
                }
            }
        }
        self.inner.cond.notify_all();
    }

    fn close_if_ready_locked(&self, guard: &mut RoundsState, number: u64) {
        if guard.pending == 0
            && guard.closed + 1 == number
            && !guard.slots.is_empty()
            && (guard.slots.len() + guard.excluded.len() == self.inner.members.len()
                || guard
                    .opened
                    .is_some_and(|open| (self.inner.clock)() >= open + self.inner.deadline))
        {
            self.close_round_locked(guard, number);
        }
    }

    fn accept(
        &self,
        handler_id: u64,
        bound_agent: &mut Option<String>,
        request: &Request<'_>,
    ) -> Result<(), Invalid> {
        if request.op != self.inner.op {
            if request.op.starts_with(&format!("{FEATURE}.")) {
                return Err(Invalid::Declined(Decline {
                    code: DeclineCode::UnknownOp,
                    reason: None,
                    detail: format!(
                        "operation: the rounds profile defines no operation {}",
                        request.op
                    ),
                    members: Map::new(),
                }));
            }
            return Err(declined(format!(
                "operation: rounds handles only {}",
                self.inner.op
            )));
        }
        if !request.features.contains_key(FEATURE) {
            return Err(body_invalid_reason(
                NO_FEATURE,
                &format!("feature: the session did not enable {FEATURE}"),
            ));
        }
        let round_obj = request
            .body
            .as_object()
            .and_then(|b| b.get(ROUND))
            .and_then(Value::as_object);
        let Some(member) = round_obj else {
            return Err(declined(
                "member: the body needs \"ncp.round\": {\"agent\": NAME, \"round\": K}, K an integer from 1",
            ));
        };
        if member.len() != 2 || !member.contains_key("agent") || !member.contains_key("round") {
            return Err(declined(
                "member: the body needs \"ncp.round\": {\"agent\": NAME, \"round\": K}, K an integer from 1",
            ));
        }
        let Some(agent) = member["agent"].as_str() else {
            return Err(declined(
                "member: the body needs \"ncp.round\": {\"agent\": NAME, \"round\": K}, K an integer from 1",
            ));
        };
        let Some(number) = member["round"].as_u64().filter(|&n| n >= 1) else {
            return Err(declined(
                "member: the body needs \"ncp.round\": {\"agent\": NAME, \"round\": K}, K an integer from 1",
            ));
        };
        if !self.inner.member_set.contains(agent) {
            return Err(body_invalid_reason(UNKNOWN_MEMBER, "member: unknown agent"));
        }
        let mut guard = self
            .inner
            .state
            .lock()
            .unwrap_or_else(PoisonError::into_inner);
        while !guard.slots.is_empty()
            && guard
                .opened
                .is_some_and(|open| (self.inner.clock)() >= open + self.inner.deadline)
        {
            if guard.pending == 0 {
                let num = guard.closed + 1;
                self.close_round_locked(&mut guard, num);
            } else {
                guard = self
                    .inner
                    .cond
                    .wait(guard)
                    .unwrap_or_else(PoisonError::into_inner);
            }
        }
        if guard.error.is_some() {
            return Err(refused(
                STOPPED,
                format!(
                    "stopped: a step failed in round {}; the rounds have stopped",
                    guard.closed
                ),
                Some(json!({"failed": guard.closed})),
            ));
        }
        if let Some(current) = bound_agent.as_deref() {
            if current != agent {
                return Err(refused(
                    BOUND,
                    "bound: this session belongs to another agent".into(),
                    None,
                ));
            }
        }
        if let Some(&missed) = guard.excluded.get(agent) {
            return Err(refused(
                EXCLUDED,
                format!("excluded: the agent missed round {missed}"),
                Some(json!({"missed": missed})),
            ));
        }
        if let Some(&owner_id) = guard.sessions.get(agent) {
            if owner_id != handler_id {
                return Err(refused(
                    BOUND,
                    "bound: the agent has another session".into(),
                    None,
                ));
            }
        }
        let next = guard.closed + 1;
        if number != next {
            return Err(refused(
                NOT_OPEN,
                format!("round: round {number} is not open; the next round is {next}"),
                Some(json!({"next": next})),
            ));
        }
        if guard.slots.contains_key(agent) {
            return Err(refused(
                DUPLICATE,
                "duplicate: the agent already has a request in this round".into(),
                None,
            ));
        }
        guard.sessions.insert(agent.to_owned(), handler_id);
        *bound_agent = Some(agent.to_owned());
        if guard.slots.is_empty() {
            guard.opened = Some((self.inner.clock)());
        }
        guard
            .slots
            .insert(agent.to_owned(), Slot::new(request.identity.to_owned()));
        guard.pending += 1;
        Ok(())
    }

    fn wait(&self, agent: &str, body: Value) -> Result<Reply, AppError> {
        let (number, slot, deadline) = {
            let mut guard = self
                .inner
                .state
                .lock()
                .unwrap_or_else(PoisonError::into_inner);
            let number = guard.closed + 1;
            let slot = guard
                .slots
                .get(agent)
                .expect("validated request has reserved slot")
                .clone();
            *slot.body.lock().unwrap_or_else(PoisonError::into_inner) = Some(body);
            guard.pending -= 1;
            self.close_if_ready_locked(&mut guard, number);
            if guard.pending == 0 {
                self.inner.cond.notify_all();
            }
            let deadline = guard
                .opened
                .map(|o| o + self.inner.deadline)
                .unwrap_or_else(|| (self.inner.clock)());
            (number, slot, deadline)
        };
        let mut outcome = slot.outcome.lock().unwrap_or_else(PoisonError::into_inner);
        while !outcome.done {
            let now = (self.inner.clock)();
            if let Some(remaining) = deadline.checked_sub(now) {
                if !remaining.is_zero() {
                    let (next, _) = slot
                        .cond
                        .wait_timeout(outcome, remaining)
                        .unwrap_or_else(PoisonError::into_inner);
                    outcome = next;
                    continue;
                }
            }
            drop(outcome);
            {
                let mut guard = self
                    .inner
                    .state
                    .lock()
                    .unwrap_or_else(PoisonError::into_inner);
                self.close_if_ready_locked(&mut guard, number);
            }
            outcome = slot.outcome.lock().unwrap_or_else(PoisonError::into_inner);
            if !outcome.done {
                outcome = slot
                    .cond
                    .wait(outcome)
                    .unwrap_or_else(PoisonError::into_inner);
            }
        }
        if let Some(err) = &outcome.error {
            return Err(format!("the step of round {number} failed: {err}").into());
        }
        Ok(outcome.result.take().expect("completed slot carries reply"))
    }

    fn release(&self, handler_id: u64, agent: Option<&str>) {
        if let Some(agent) = agent {
            let mut guard = self
                .inner
                .state
                .lock()
                .unwrap_or_else(PoisonError::into_inner);
            if guard.sessions.get(agent) == Some(&handler_id) {
                guard.sessions.remove(agent);
            }
        }
    }

    /// Force-evaluate deadline closure when using a manual clock in tests/model checking.
    #[doc(hidden)]
    pub fn poll_deadline(&self) {
        let mut guard = self
            .inner
            .state
            .lock()
            .unwrap_or_else(PoisonError::into_inner);
        let number = guard.closed + 1;
        self.close_if_ready_locked(&mut guard, number);
    }
}

/// Per-session [`Handler`] returned by [`Rounds::owner`].
pub struct AgentHandler<S> {
    rounds: Rounds<S>,
    id: u64,
    agent: Option<String>,
}

impl<S> std::fmt::Debug for AgentHandler<S> {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("AgentHandler")
            .field("id", &self.id)
            .field("agent", &self.agent)
            .finish()
    }
}

impl<S: RoundStep> Handler for AgentHandler<S> {
    fn open(&mut self, info: &OpenInfo<'_>) -> Result<Map<String, Value>, crate::owner::Refused> {
        let mut granted = Map::new();
        if let Some(report) = self.rounds.report_open(info) {
            granted.insert(FEATURE.to_owned(), report);
        }
        Ok(granted)
    }

    fn validate(&mut self, request: &Request<'_>) -> Result<(), Invalid> {
        self.rounds.accept(self.id, &mut self.agent, request)
    }

    fn execute(&mut self, request: &Request<'_>) -> Result<Reply, AppError> {
        let agent = self
            .agent
            .as_deref()
            .expect("validate binds agent before execute");
        self.rounds.wait(agent, request.body.clone())
    }

    fn close(&mut self, _reason: &str) {
        self.rounds.release(self.id, self.agent.as_deref());
    }
}
