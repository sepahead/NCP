//! The rounds profile, revision 3 (spec/NCP-2-ROUNDS.md): one owner applies the requests of many
//! agents in rounds, in a fixed member order, and returns the exact round record to each agent.

pub mod receipts;

use crate::client::{Channel, Client, Error};
use crate::contract::Contract;
use crate::frame::{self, Array, Decoded, Dtype, Key, DEFAULT_BOUND};
use crate::messages::{is_nonce, Executed};
use crate::owner::{
    conflict, declined, AppError, Decline, DeclineCode, Handler, Invalid, OpenInfo, Owner, Reply,
    Request,
};
use serde_json::{json, Map, Value};
use std::collections::{HashMap, HashSet};
use std::panic::{catch_unwind, AssertUnwindSafe};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Arc, Condvar, Mutex, MutexGuard, PoisonError};
use std::time::{Duration, Instant};

fn lock<T>(mutex: &Mutex<T>) -> MutexGuard<'_, T> {
    mutex.lock().unwrap_or_else(PoisonError::into_inner)
}

fn parse_round_member(body: &Value) -> Option<(&str, u64)> {
    let member = body.as_object()?.get(ROUND)?.as_object()?;
    if member.len() != 2 {
        return None;
    }
    let agent = member.get("agent")?.as_str()?;
    let number = member.get("round")?.as_u64().filter(|&n| n >= 1)?;
    Some((agent, number))
}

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

/// Read the rounds report. An absent grant means that no round call is permitted.
/// On a malformed grant, `local.protocol` describes the acknowledged `open`, not a
/// round. The caller must end that session; this function only inspects the client.
pub fn report<C: Channel>(client: &Client<C>) -> Result<Report, Error> {
    let grant = client
        .owner()
        .and_then(|body| body["features"].get(FEATURE))
        .ok_or_else(|| {
            Error::Usage(format!("{FEATURE} was not negotiated; do not send a round"))
        })?;
    let bad = || Error::Ended {
        code: "local.protocol".into(),
        executed: Executed::Yes,
        detail: format!(
            "open succeeded with an invalid {FEATURE} report (expected revision {REVISION})"
        ),
        body: grant.clone(),
        request: None,
    };
    let granted = grant.as_object().ok_or_else(bad)?;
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
    /// `decoded`'s request identity for `agent`. If the record is invalid, stop using
    /// the session. `local.protocol` does not undo the `ok` or permit a new attempt.
    pub fn of(
        decoded: &Decoded,
        agent: &str,
        expected_round: Option<u64>,
    ) -> Result<RoundRecord, Error> {
        if decoded.message.get("outcome").and_then(Value::as_str) != Some("ok") {
            return Err(Error::Usage(
                "RoundRecord::of needs an acknowledged ok response".into(),
            ));
        }
        Self::check(
            decoded,
            &decoded.message["body"],
            decoded.message["request"].as_str().unwrap_or_default(),
            agent,
            expected_round,
        )
    }

    fn check(
        decoded: &Decoded,
        body: &Value,
        req_id: &str,
        agent: &str,
        expected_round: Option<u64>,
    ) -> Result<RoundRecord, Error> {
        let bad = |msg: &str| Error::Ended {
            code: "local.protocol".into(),
            executed: Executed::Yes,
            detail: msg.to_owned(),
            body: decoded.message["body"].clone(),
            request: decoded.message["request"].as_str().map(str::to_owned),
        };
        let record = body
            .as_object()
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
        let array = decoded
            .arrays
            .get(att_idx)
            .ok_or_else(|| bad("bad round record"))?;
        if array.dtype != Dtype::U8 || array.shape != [agents.len() as u64, 32] {
            return Err(bad("bad round record"));
        }
        let bytes = decoded
            .array_bytes(att_idx)
            .ok_or_else(|| bad("bad round record"))?;
        if bytes.len() != agents.len() * 32 {
            return Err(bad("bad round record"));
        }
        let requests: Vec<String> = bytes
            .as_chunks::<32>()
            .0
            .iter()
            .map(|chunk| frame::hex(chunk))
            .collect();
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

/// A callback for typed commands. Each [`Decoded`] retains its own attachment indices,
/// body, request identity and shared frame bytes, even after the deadline passes.
pub type FrameCallback<'a> = dyn Fn(u64, &[(String, Decoded)]) -> Result<HashMap<String, Reply>, AppError>
    + Send
    + Sync
    + 'a;

/// Application callback that computes one round's results from the ordered member inputs.
/// A JSON callback cannot consume attachment references. Use [`with_frames`] for arrays.
pub trait RoundStep: Send + Sync {
    /// Apply the requests of `round` in declared member order and return one [`Reply`] per agent.
    fn step(
        &self,
        round: u64,
        inputs: &[(String, Value)],
    ) -> Result<HashMap<String, Reply>, AppError>;

    /// Select the full-frame callback instead of the JSON callback for **all** commands.
    fn frame_step(&self) -> Option<&FrameCallback<'_>> {
        None
    }
}

/// Adapt a frame-aware callback for [`Rounds::new`] or [`Rounds::with_clock`].
/// Read each `input.message["body"]` and use `input.array_bytes(index)` or the typed
/// accessors of [`Decoded`]. Each index refers only to that member's request.
pub fn with_frames<F>(step: F) -> impl RoundStep
where
    F: Fn(u64, &[(String, Decoded)]) -> Result<HashMap<String, Reply>, AppError> + Send + Sync,
{
    struct Frames<F>(F);
    impl<F> RoundStep for Frames<F>
    where
        F: Fn(u64, &[(String, Decoded)]) -> Result<HashMap<String, Reply>, AppError> + Send + Sync,
    {
        fn step(&self, _: u64, _: &[(String, Value)]) -> Result<HashMap<String, Reply>, AppError> {
            Err("this callback requires complete request frames".into())
        }

        fn frame_step(&self) -> Option<&FrameCallback<'_>> {
            Some(&self.0)
        }
    }
    Frames(step)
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

enum Input {
    Json(Value),
    Frame(Decoded),
}

struct Slot {
    request_id: String,
    input: Mutex<Option<Input>>,
    outcome: Mutex<SlotOutcome>,
    cond: Condvar,
}

impl Slot {
    fn new(request_id: String) -> Arc<Slot> {
        Arc::new(Slot {
            request_id,
            input: Mutex::new(None),
            outcome: Mutex::new(SlotOutcome {
                done: false,
                result: None,
                error: None,
            }),
            cond: Condvar::new(),
        })
    }

    fn finish_ok(&self, reply: Reply) {
        let mut guard = lock(&self.outcome);
        guard.done = true;
        guard.result = Some(reply);
        self.cond.notify_all();
    }

    fn finish_err(&self, err: String) {
        let mut guard = lock(&self.outcome);
        guard.done = true;
        guard.error = Some(err);
        self.cond.notify_all();
    }
}

type Completed = (Vec<(Arc<Slot>, Reply)>, receipts::Rows);

struct RoundsState {
    journal: receipts::Journal,
    closed: u64,
    excluded: HashMap<String, u64>,
    error: Option<String>,
    sessions: HashMap<String, u64>,
    slots: HashMap<String, Arc<Slot>>,
    pending: usize,
    applying: bool,
    opened: Option<Duration>,
}

struct RoundsInner<S> {
    policy: Option<receipts::Policy>,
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
        let guard = lock(&self.inner.state);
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
                policy: None,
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
                    journal: receipts::Journal::default(),
                    closed: 0,
                    excluded: HashMap::new(),
                    error: None,
                    sessions: HashMap::new(),
                    slots: HashMap::new(),
                    pending: 0,
                    applying: false,
                    opened: None,
                }),
                cond: Condvar::new(),
            }),
        })
    }

    /// Configure the bound for all owners.
    ///
    /// # Panics
    /// If another handle already shares this coordinator. Configure before cloning or serving.
    pub fn with_max_bound(mut self, max_bound: usize) -> Rounds<S> {
        Arc::get_mut(&mut self.inner)
            .expect("set the bound before sharing Rounds")
            .max_bound = max_bound;
        self
    }

    /// Configure authentication for all owners.
    ///
    /// # Panics
    /// If another handle already shares this coordinator. Never silently serve without the key.
    pub fn with_key(mut self, key: Key) -> Rounds<S> {
        Arc::get_mut(&mut self.inner)
            .expect("set the key before sharing Rounds")
            .key = Some(key);
        self
    }

    /// Enable bounded receipts on a dedicated contract before cloning or serving.
    /// All sessions must then use [`Self::owner_for`] with a trusted member mapping.
    pub fn with_receipts(mut self, policy: receipts::Policy) -> Result<Self, String> {
        let inner =
            Arc::get_mut(&mut self.inner).ok_or("configure receipts before sharing Rounds")?;
        if inner.next_handler_id.load(Ordering::Relaxed) != 1 || inner.policy.is_some() {
            return Err("configure receipts once before creating any session".into());
        }
        policy.check(&inner.contract, &inner.op, inner.members.len())?;
        inner.policy = Some(policy);
        Ok(self)
    }

    /// Create a fresh [`Owner`] for an ordinary, unpinned session.
    ///
    /// # Panics
    /// When receipts are enabled, use [`Self::owner_for`] instead.
    pub fn owner(&self) -> Owner<AgentHandler<S>> {
        assert!(
            self.inner.policy.is_none(),
            "receipt sessions require owner_for(member)"
        );
        self.make_owner(None)
    }

    /// Create a receipt session for a member identified by the server's trusted
    /// channel mapping. Never take this name from the client's request.
    pub fn owner_for(&self, member: &str) -> Result<Owner<AgentHandler<S>>, String> {
        if self.inner.policy.is_none() || !self.inner.member_set.contains(member) {
            return Err("owner_for needs a receipt policy and an assigned roster member".into());
        }
        Ok(self.make_owner(Some(member.into())))
    }

    fn make_owner(&self, pin: Option<String>) -> Owner<AgentHandler<S>> {
        let id = self.inner.next_handler_id.fetch_add(1, Ordering::Relaxed);
        let handler = AgentHandler {
            rounds: self.clone(),
            pin,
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
        lock(&self.inner.state).closed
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
        lock(&self.inner.state).excluded.clone()
    }

    /// Whether a round step has failed (stopping all later rounds).
    pub fn failed(&self) -> bool {
        lock(&self.inner.state).error.is_some()
    }

    fn report_open(&self, info: &OpenInfo<'_>) -> Option<Value> {
        if !speaks(info.features.get(FEATURE)) {
            return None;
        }
        let closed = lock(&self.inner.state).closed;
        Some(json!({
            "rev": REVISION,
            "closed": closed,
            "history": self.inner.history,
        }))
    }

    fn close_round_locked<'a>(
        &'a self,
        mut guard: MutexGuard<'a, RoundsState>,
        number: u64,
    ) -> MutexGuard<'a, RoundsState> {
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
        // Seal the inputs before calling application code. Reports and disconnects can
        // proceed during the callback, but no subsequent round may start until it returns.
        guard.applying = true;
        guard.closed = number;
        guard.slots.clear();
        guard.opened = None;
        drop(guard);
        let step_outcome: Result<Completed, String> = catch_unwind(AssertUnwindSafe(|| {
            let mut results = if let Some(step) = self.inner.step.frame_step() {
                let inputs = applied
                    .iter()
                    .map(|(agent, slot)| {
                        let Some(Input::Frame(input)) = lock(&slot.input).take() else {
                            return Err("missing round frame".to_owned());
                        };
                        Ok((agent.clone(), input))
                    })
                    .collect::<Result<Vec<_>, String>>()?;
                step(number, &inputs)
            } else {
                let inputs = applied
                    .iter()
                    .map(|(agent, slot)| {
                        let Some(Input::Json(body)) = lock(&slot.input).take() else {
                            return Err("missing JSON round input".to_owned());
                        };
                        Ok((agent.clone(), body))
                    })
                    .collect::<Result<Vec<_>, String>>()?;
                self.inner.step.step(number, &inputs)
            }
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
            let agents_val = Value::Array(
                applied
                    .iter()
                    .map(|(a, _)| Value::String(a.clone()))
                    .collect(),
            );
            let missing_val = Value::Array(missing.into_iter().map(Value::String).collect());
            let req_array = Array::new(Dtype::U8, vec![applied.len() as u64, 32], req_bytes)
                .map_err(|e| e.to_string())?;
            let mut rows = receipts::Rows::new();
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
                let mut record = Map::with_capacity(4);
                record.insert("round".into(), Value::from(number));
                record.insert("agents".into(), agents_val.clone());
                record.insert("requests".into(), req_array.reference(att_idx));
                record.insert("missing".into(), missing_val.clone());
                obj.insert(RECORD.to_owned(), Value::Object(record));
                reply.arrays.push(req_array.clone());
                if let Some(policy) = self.inner.policy {
                    if let Some(problem) = self
                        .inner
                        .contract
                        .check_result(&self.inner.op, &reply.body)
                    {
                        return Err(format!("result for {agent}: {problem}"));
                    }
                    rows.insert(
                        agent.clone(),
                        (slot.request_id.clone(), policy.snapshot(&reply)?),
                    );
                }
                out.push((slot.clone(), reply));
            }
            Ok((out, rows))
        }))
        .unwrap_or_else(|_| Err("the round callback panicked".to_owned()));
        let mut guard = lock(&self.inner.state);
        guard.applying = false;
        match step_outcome {
            Ok((pairs, rows)) => {
                if let Some(policy) = self.inner.policy {
                    guard.journal.publish(number, rows, policy);
                }
                for (slot, reply) in pairs {
                    slot.finish_ok(reply);
                }
            }
            Err(err) => {
                guard.journal.pending.clear();
                guard.error = Some(err.clone());
                for (_, slot) in applied {
                    slot.finish_err(err.clone());
                }
            }
        }
        self.inner.cond.notify_all();
        guard
    }

    fn close_if_ready_locked<'a>(
        &'a self,
        guard: MutexGuard<'a, RoundsState>,
        number: u64,
    ) -> MutexGuard<'a, RoundsState> {
        if guard.pending == 0
            && guard.closed + 1 == number
            && !guard.slots.is_empty()
            && (guard.slots.len() + guard.excluded.len() == self.inner.members.len()
                || guard.opened.is_some_and(|open| {
                    (self.inner.clock)().saturating_sub(open) >= self.inner.deadline
                }))
        {
            self.close_round_locked(guard, number)
        } else {
            guard
        }
    }

    fn accept(
        &self,
        handler_id: u64,
        bound_agent: &mut Option<String>,
        request: &Request<'_>,
    ) -> Result<(), Invalid> {
        if request.op != self.inner.op {
            if request
                .op
                .strip_prefix(FEATURE)
                .is_some_and(|rest| rest.starts_with('.'))
            {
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
        let Some((agent, number)) = parse_round_member(request.body) else {
            return Err(declined(
                "member: the body needs \"ncp.round\": {\"agent\": NAME, \"round\": K}, K an integer from 1",
            ));
        };
        if !self.inner.member_set.contains(agent) {
            return Err(body_invalid_reason(UNKNOWN_MEMBER, "member: unknown agent"));
        }
        let mut guard = lock(&self.inner.state);
        while guard.applying
            || guard.opened.is_some_and(|open| {
                (self.inner.clock)().saturating_sub(open) >= self.inner.deadline
            })
        {
            if !guard.applying && guard.pending == 0 {
                let num = guard.closed + 1;
                guard = self.close_round_locked(guard, num);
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
        // Refuse before binding, reserving or starting the deadline. A descriptor without
        // its associated bytes is not an application command, even for an empty array.
        if !request.decoded.arrays.is_empty() && self.inner.step.frame_step().is_none() {
            return Err(declined("attached commands require rounds::with_frames"));
        }
        if guard.slots.is_empty() {
            guard.opened = Some((self.inner.clock)());
        }
        guard.sessions.insert(agent.to_owned(), handler_id);
        *bound_agent = Some(agent.to_owned());
        guard
            .slots
            .insert(agent.to_owned(), Slot::new(request.identity.to_owned()));
        if self.inner.policy.is_some() {
            guard
                .journal
                .pending
                .insert(agent.to_owned(), (number, request.identity.to_owned()));
        }
        guard.pending += 1;
        Ok(())
    }

    fn wait(&self, agent: &str, request: &Request<'_>) -> Result<Reply, AppError> {
        // A waiting member may outlive this stack frame. Clone only metadata for the
        // typed path (Decoded shares the original frame), only the JSON body otherwise.
        let input = if self.inner.step.frame_step().is_some() {
            Input::Frame(request.decoded.clone())
        } else if request.decoded.arrays.is_empty() {
            Input::Json(request.body.clone())
        } else {
            return Err("the JSON callback cannot consume attachments".into());
        };
        let (number, slot, opened) = {
            let mut guard = lock(&self.inner.state);
            let number = guard.closed + 1;
            let slot = guard
                .slots
                .get(agent)
                .ok_or("the round was interrupted before all inputs were added")?
                .clone();
            if request.identity != slot.request_id {
                return Err("request does not match the reserved slot".into());
            }
            *lock(&slot.input) = Some(input);
            guard.pending -= 1;
            let guard = self.close_if_ready_locked(guard, number);
            if guard.pending == 0 {
                self.inner.cond.notify_all();
            }
            (number, slot, guard.opened.unwrap_or_default())
        };
        let mut outcome = lock(&slot.outcome);
        while !outcome.done {
            let elapsed = (self.inner.clock)().saturating_sub(opened);
            let remaining = self.inner.deadline.saturating_sub(elapsed);
            if !remaining.is_zero() {
                // The absolute deadline may not fit the platform's timeout type. Wake
                // periodically for very long waits and re-read the same monotonic clock.
                let interval = remaining.min(Duration::from_secs(86400));
                let (next, _) = slot
                    .cond
                    .wait_timeout(outcome, interval)
                    .unwrap_or_else(PoisonError::into_inner);
                outcome = next;
                continue;
            }
            drop(outcome);
            drop(self.close_if_ready_locked(lock(&self.inner.state), number));
            outcome = lock(&slot.outcome);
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
            let mut guard = lock(&self.inner.state);
            if guard.sessions.get(agent) == Some(&handler_id) {
                guard.sessions.remove(agent);
                if guard.slots.contains_key(agent) {
                    // A server unwound between reserve and completion. Never run a
                    // partial batch or leave a waiter asleep behind an orphaned slot.
                    let error = "a round participant was interrupted".to_owned();
                    guard.closed += 1;
                    guard.error = Some(error.clone());
                    guard.opened = None;
                    guard.pending = 0;
                    guard.journal.pending.clear();
                    for (_, slot) in guard.slots.drain() {
                        slot.finish_err(error.clone());
                    }
                    self.inner.cond.notify_all();
                }
            }
        }
    }

    /// Force-evaluate deadline closure when using a manual clock in tests/model checking.
    #[doc(hidden)]
    pub fn poll_deadline(&self) {
        let guard = lock(&self.inner.state);
        let number = guard.closed + 1;
        drop(self.close_if_ready_locked(guard, number));
    }
}

/// Per-session [`Handler`] returned by [`Rounds::owner`].
pub struct AgentHandler<S> {
    rounds: Rounds<S>,
    pin: Option<String>,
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
        if let Some(policy) = self.rounds.inner.policy {
            let pin = self
                .pin
                .as_deref()
                .filter(|_| granted.contains_key(FEATURE))
                .ok_or_else(|| {
                    crate::Refused::new("receipt sessions require a channel member and Rounds 3")
                })?;
            granted.insert(
                receipts::FEATURE.into(),
                policy.grant(info, pin, &self.rounds.inner.op)?,
            );
        }
        Ok(granted)
    }

    fn validate(&mut self, request: &Request<'_>) -> Result<(), Invalid> {
        if let Some(pin) = self.pin.as_deref() {
            if !request.features.contains_key(FEATURE)
                || !request.features.contains_key(receipts::FEATURE)
            {
                return Err(declined("receipt features were not negotiated"));
            }
            if request.op == receipts::OP {
                return receipts::validate(request.body, pin);
            }
            if request.op == self.rounds.inner.op
                && parse_round_member(request.body).is_some_and(|(agent, _)| agent != pin)
            {
                return Err(declined("this channel serves another member"));
            }
        }
        self.rounds.accept(self.id, &mut self.agent, request)
    }

    fn execute(&mut self, request: &Request<'_>) -> Result<Reply, AppError> {
        if let Some(pin) = self.pin.as_deref().filter(|_| request.op == receipts::OP) {
            let evidence = lock(&self.rounds.inner.state).journal.read(
                &self.rounds.inner.history,
                pin,
                request.body,
            );
            return receipts::answer(evidence);
        }
        let agent = self
            .agent
            .as_deref()
            .expect("validate binds agent before execute");
        self.rounds.wait(agent, request)
    }

    fn close(&mut self, _reason: &str) {
        self.rounds.release(self.id, self.agent.as_deref());
    }
}
