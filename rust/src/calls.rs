//! Optional checked calls over one ordinary exchange, not section 8 publications.
//!
//! [`CheckedOwner`] grants a short, nonrenewable opening lease. The final owner clock
//! read admits one application callback. It cannot bound scheduling or completion time.
//! See `docs/design/checked-calls.md` for the experiment and its limits.

use crate::frame::{self, EncodeError};
use crate::{
    AppError, Array, Channel, Client, Contract, Decline, DeclineCode, Decoded, Error, Executed,
    Handler, Invalid, OpenInfo, Refused, Reply, Request, MAX_BOUND, PROTOCOL,
};
use serde_json::{json, Map, Value};
use std::collections::VecDeque;
use std::fmt;
use std::panic::{catch_unwind, AssertUnwindSafe};
use std::sync::{Arc, Mutex, MutexGuard};
use std::time::{Duration, Instant};

/// Application feature name, not a reserved NCP feature.
pub const FEATURE: &str = "sepahead.calls";
/// Maximum lifetime of one opening grant, in milliseconds.
pub const MAX_LEASE_MS: u64 = 60_000;
/// Maximum number of queued and active calls combined.
pub const MAX_CALLS: usize = 65_536;

fn typed(contract: &Contract) -> bool {
    !contract.operations().is_empty()
        && contract.operations().iter().all(|op| {
            ["request", "result"].iter().all(|part| {
                contract.schema(op, part).is_some_and(|schema| {
                    schema.get("type").is_some() || schema.get(frame::ARRAY_KEY).is_some()
                })
            })
        })
}

fn lease(features: &Map<String, Value>, offer: bool) -> Option<u64> {
    let params = features.get(FEATURE)?.as_object()?;
    let rev = params.get("rev")?;
    let valid_rev = if offer {
        rev.as_array()?.len() == 1 && rev[0].as_u64() == Some(1)
    } else {
        rev.as_u64() == Some(1)
    };
    let ms = params.get("lease_ms")?.as_u64()?;
    (features.len() == 1 && params.len() == 2 && valid_rev && (1..=MAX_LEASE_MS).contains(&ms))
        .then_some(ms)
}

#[derive(Debug)]
struct Grant {
    session: String,
    nonce: String,
    lease_ms: u64,
    issued: Instant,
}

/// One handler per owner. Supply a synchronous function, not another profile.
/// The core checks the request schema before calling `validate`.
pub struct CheckedOwner<F> {
    execute: F,
    cap: u64,
    grant: Option<Grant>,
    #[cfg(test)]
    clock: Option<Box<dyn Fn() -> Instant + Send + Sync>>,
}

impl<F> fmt::Debug for CheckedOwner<F> {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("CheckedOwner")
            .field("grant", &self.grant)
            .finish_non_exhaustive()
    }
}

impl<F: FnMut(&Request<'_>) -> Result<Reply, AppError>> CheckedOwner<F> {
    /// Limit a client's requested opening lease to `max_lease_ms` (1 to 60000).
    pub fn new(execute: F, max_lease_ms: u64) -> Result<Self, Error> {
        if !(1..=MAX_LEASE_MS).contains(&max_lease_ms) {
            return Err(Error::Usage("expected a lease cap of 1 to 60000 ms".into()));
        }
        Ok(Self {
            execute,
            cap: max_lease_ms,
            grant: None,
            #[cfg(test)]
            clock: None,
        })
    }

    fn now(&self) -> Instant {
        #[cfg(test)]
        if let Some(clock) = &self.clock {
            return clock();
        }
        Instant::now()
    }

    fn live(&self, request: &Request<'_>) -> bool {
        self.grant.as_ref().is_some_and(|grant| {
            grant.session == request.session
                && grant.nonce == request.nonce
                && lease(request.features, false) == Some(grant.lease_ms)
                && self
                    .now()
                    .checked_duration_since(grant.issued)
                    .is_some_and(|elapsed| elapsed < Duration::from_millis(grant.lease_ms))
        })
    }
}

impl<F: FnMut(&Request<'_>) -> Result<Reply, AppError>> Handler for CheckedOwner<F> {
    fn open(&mut self, info: &OpenInfo<'_>) -> Result<Map<String, Value>, Refused> {
        let ms = lease(info.features, true)
            .filter(|_| self.grant.is_none() && typed(info.contract))
            .ok_or_else(|| {
                Refused::new("expected a dedicated opening, typed contract and revision 1 offer")
            })?
            .min(self.cap);
        self.grant = Some(Grant {
            session: info.session.to_owned(),
            nonce: info.nonce.to_owned(),
            lease_ms: ms,
            issued: self.now(),
        });
        Ok(Map::from_iter([(
            FEATURE.to_owned(),
            json!({"rev":1,"lease_ms":ms}),
        )]))
    }

    fn close(&mut self, _: &str) {
        self.grant = None;
    }

    fn validate(&mut self, request: &Request<'_>) -> Result<(), Invalid> {
        if !self.live(request) {
            return Err(Invalid::Declined(Decline {
                code: DeclineCode::Conflict,
                detail: "no live opening lease".to_owned(),
                ..Decline::default()
            }));
        }
        Ok(())
    }

    fn execute(&mut self, request: &Request<'_>) -> Result<Reply, AppError> {
        // Never run a callback again after it unwinds. The error ends the
        // opening, just like a failed result check after a possible effect.
        let reply = catch_unwind(AssertUnwindSafe(|| {
            if !self.live(request) {
                return Err("opening lease expired after validation".into());
            }
            (self.execute)(request)
        }))
        .map_err(|_| "application callback panicked")??;
        if let Some(mismatch) = request.contract.check_result(request.op, &reply.body) {
            return Err(mismatch.into());
        }
        Ok(reply)
    }
}

/// Mandatory local bounds and the requested owner lifetime.
#[derive(Debug, Clone, Copy)]
pub struct Limits {
    /// Maximum owner opening lease, in milliseconds (1 to 60000).
    pub lease_ms: u64,
    /// Queued plus active tickets (1 to 65536).
    pub max_calls: usize,
    /// Charged request bytes, including attachments (1 to 67108864).
    pub max_bytes: usize,
}

/// Exchange options. This mode owns the feature list and always checks digests.
#[derive(Debug, Default)]
pub struct Options {
    /// Request a different session frame bound.
    pub bound: Option<usize>,
    /// Set the number of retries for a lossy channel.
    pub retries: Option<u32>,
    /// Authenticate wire frames with this key.
    pub key: Option<crate::Key>,
    /// Application run name.
    pub run: Option<String>,
}

/// Local token. Its ordinal is not an exchange sequence number.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Ticket {
    nonce: Arc<str>,
    ordinal: u64,
}

impl Ticket {
    /// Order of successful submissions, starting at one.
    pub fn ordinal(&self) -> u64 {
        self.ordinal
    }
}

/// No ticket was issued and no frame was sent.
#[derive(Debug, PartialEq, Eq)]
pub enum SubmitError {
    /// Invalid request or operation.
    Invalid(String),
    /// Backpressure from the call or byte limit.
    Full,
    /// The queue no longer accepts submissions.
    Sealed,
}

impl fmt::Display for SubmitError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Invalid(detail) => write!(f, "invalid request: {detail}"),
            Self::Full => f.write_str("call or byte limit"),
            Self::Sealed => f.write_str("the queue is sealed"),
        }
    }
}

impl std::error::Error for SubmitError {}

#[derive(Default)]
struct State {
    waiting: VecDeque<(Ticket, Box<[u8]>)>,
    unsent: Vec<Ticket>,
    active: bool,
    sealed: bool,
    bytes: usize,
    last: u64,
}

impl State {
    fn count(&self) -> usize {
        self.waiting.len() + usize::from(self.active)
    }

    fn terminate(&mut self) {
        self.sealed = true;
        self.active = false;
        self.bytes = 0;
        self.unsent
            .extend(self.waiting.drain(..).map(|(ticket, _)| ticket));
    }
}

/// Producer handle. Share the `Arc` across threads, not the channel.
pub struct CallQueue {
    contract: Contract,
    bound: usize,
    nonce: Arc<str>,
    limits: Limits,
    state: Mutex<State>,
}

impl fmt::Debug for CallQueue {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("CallQueue")
            .field("limits", &self.limits)
            .finish_non_exhaustive()
    }
}

impl CallQueue {
    fn lock(&self) -> MutexGuard<'_, State> {
        // No application or channel callback runs while we hold the lock.
        self.state
            .lock()
            .expect("internal checked-call queue invariant")
    }

    /// Outstanding tickets and charged bytes, including the active call.
    pub fn usage(&self) -> (usize, usize) {
        let state = self.lock();
        (state.count(), state.bytes)
    }

    /// Waiting tickets canceled by close or a terminal result.
    pub fn unsent(&self) -> Vec<Ticket> {
        self.lock().unsent.clone()
    }

    /// Stop submissions. The driver can finish every accepted call.
    pub fn seal(&self) {
        self.lock().sealed = true;
    }

    /// True only if this call removed a waiting ticket before dispatch.
    pub fn cancel(&self, ticket: &Ticket) -> bool {
        let mut state = self.lock();
        let Some(index) = state.waiting.iter().position(|(t, _)| t == ticket) else {
            return false;
        };
        if let Some((_, raw)) = state.waiting.remove(index) {
            state.bytes -= raw.len();
            return true;
        }
        false
    }

    /// Snapshot a request with its attachments, without waiting for any reply.
    pub fn submit(&self, op: &str, body: Value, arrays: &[Array]) -> Result<Ticket, SubmitError> {
        if !self.contract.has_operation(op) {
            return Err(SubmitError::Invalid(
                "not an operation of this contract".into(),
            ));
        }
        let mut state = self.lock();
        if state.sealed || state.last == u64::MAX {
            return Err(SubmitError::Sealed);
        }
        if state.count() >= self.limits.max_calls {
            return Err(SubmitError::Full);
        }
        let remaining = self.limits.max_bytes - state.bytes;
        // Charge the longest sequence and a full acknowledgment. This
        // placeholder is deliberately not a valid wire request.
        let mut envelope = json!({"ncp":PROTOCOL, "session":"-".repeat(36), "seq":frame::MAX_INTEGER,
                                  "op":op, "ack":"-".repeat(64)});
        envelope["body"] = body;
        let raw = frame::encode_with(&envelope, arrays, None, Some(self.bound.min(remaining)))
            .map_err(|e| match e {
                EncodeError::TooLarge(t) if !t.json && t.size > remaining => SubmitError::Full,
                other => SubmitError::Invalid(other.to_string()),
            })?;
        if let Some(mismatch) = self.contract.check_request(op, &envelope["body"]) {
            return Err(SubmitError::Invalid(mismatch));
        }
        state.last += 1;
        let ticket = Ticket {
            nonce: self.nonce.clone(),
            ordinal: state.last,
        };
        state.bytes += raw.len();
        state
            .waiting
            .push_back((ticket.clone(), raw.into_boxed_slice()));
        Ok(ticket)
    }
}

/// Why a dispatched call has no usable result.
#[derive(Debug)]
pub enum Failure {
    /// The core's execution verdict still applies.
    Exchange(Error),
    /// The client accepted an OK, but its result did not match the contract.
    ResultMismatch(String, Box<Decoded>),
}

impl fmt::Display for Failure {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Exchange(error) => error.fmt(f),
            Self::ResultMismatch(detail, _) => write!(f, "invalid result after OK: {detail}"),
        }
    }
}

impl std::error::Error for Failure {}

/// Per-ticket outcome. Only a checked OK supplies a usable result.
#[derive(Debug)]
pub struct Completion {
    /// The dispatched ticket.
    pub ticket: Ticket,
    /// The result or exact reason it cannot be used.
    pub result: Result<Decoded, Failure>,
}

impl Completion {
    /// A bad result after OK still means executed.
    pub fn executed(&self) -> Executed {
        match &self.result {
            Err(Failure::Exchange(error)) => error.executed(),
            _ => Executed::Yes,
        }
    }
}

/// No application request was sent. An `open` can still have reached the owner.
#[derive(Debug)]
pub enum OpenError {
    /// A local configuration error or the core's verdict for `open`.
    Exchange(Error),
    /// The peer accepted `open` without a usable grant.
    Unsupported,
}

impl fmt::Display for OpenError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Exchange(error) => error.fmt(f),
            Self::Unsupported => f.write_str("open accepted without a usable checked calls grant"),
        }
    }
}

impl std::error::Error for OpenError {}

/// Single driver over a dedicated session. One request at a time on the wire.
#[derive(Debug)]
pub struct CallStream<C: Channel> {
    client: Client<C>,
    queue: Arc<CallQueue>,
    lease_ms: u64,
    closed: bool,
}

impl<C: Channel> CallStream<C> {
    /// Open an exchange with the default binding options.
    pub fn open(channel: C, contract: &Contract, limits: Limits) -> Result<Self, OpenError> {
        Self::open_with(channel, contract, limits, Options::default())
    }

    /// Open a dedicated exchange with a key, run, bound or retry limit.
    pub fn open_with(
        channel: C,
        contract: &Contract,
        limits: Limits,
        options: Options,
    ) -> Result<Self, OpenError> {
        let bound = options.bound.unwrap_or(frame::DEFAULT_BOUND);
        if !(frame::HANDSHAKE_BOUND..=MAX_BOUND).contains(&bound)
            || !typed(contract)
            || !(1..=MAX_CALLS).contains(&limits.max_calls)
            || !(1..=MAX_BOUND).contains(&limits.max_bytes)
            || !(1..=MAX_LEASE_MS).contains(&limits.lease_ms)
        {
            return Err(OpenError::Exchange(Error::Usage(
                "expected a typed contract and valid call limits".into(),
            )));
        }
        let mut client = Client::new(channel, contract).with_bound(bound);
        if let Some(key) = options.key {
            client = client.with_key(key);
        }
        if let Some(run) = options.run {
            client = client.with_run(&run);
        }
        if let Some(retries) = options.retries {
            client = client.with_retries(retries);
        }
        client = client.with_features(Map::from_iter([(
            FEATURE.to_owned(),
            json!({"rev":[1], "lease_ms":limits.lease_ms}),
        )]));
        if let Err(error) = client.open() {
            abort(&mut client);
            return Err(OpenError::Exchange(error));
        }
        let Some((lease_ms, nonce)) = lease(&client.enabled(), false)
            .filter(|ms| *ms <= limits.lease_ms)
            .zip(client.nonce())
        else {
            abort(&mut client);
            return Err(OpenError::Unsupported);
        };
        let queue = CallQueue {
            contract: contract.clone(),
            bound: client.bound(),
            nonce: Arc::from(nonce),
            limits,
            state: Mutex::default(),
        };
        Ok(Self {
            client,
            queue: Arc::new(queue),
            lease_ms,
            closed: false,
        })
    }

    /// Producer handle for this opening.
    pub fn queue(&self) -> &Arc<CallQueue> {
        &self.queue
    }

    /// The granted interval, not its remaining lifetime.
    pub fn lease_ms(&self) -> u64 {
        self.lease_ms
    }

    fn call(&mut self, raw: Vec<u8>) -> Result<Decoded, Failure> {
        let mut snapshot = frame::decode(raw, self.client.bound())
            .map_err(|e| Failure::Exchange(Error::Usage(e.to_string())))?;
        let body = snapshot.message["body"].take();
        let op = snapshot.message["op"].as_str().unwrap_or_default();
        let result = self
            .client
            .call(op, body, &snapshot.owned_arrays())
            .map_err(Failure::Exchange)?;
        if let Some(mismatch) = self
            .queue
            .contract
            .check_result(op, &result.message["body"])
        {
            return Err(Failure::ResultMismatch(mismatch, Box::new(result)));
        }
        Ok(result)
    }

    /// Run one exchange. None means no queued work at this instant.
    pub fn advance(&mut self) -> Option<Completion> {
        let (ticket, raw) = {
            let mut state = self.queue.lock();
            let item = state.waiting.pop_front()?;
            state.active = true;
            item
        };
        let size = raw.len();
        let result = self.call(raw.into_vec());
        match &result {
            Ok(_) | Err(Failure::Exchange(Error::Declined { .. })) => {
                let mut state = self.queue.lock();
                state.active = false;
                state.bytes -= size;
            }
            Err(_) => {
                self.queue.lock().terminate();
                self.closed = true;
                abort(&mut self.client);
            }
        }
        Some(Completion { ticket, result })
    }

    /// Cancel waiting tickets and close. Use seal and advance to drain first.
    pub fn close(&mut self) -> Result<(), Error> {
        if self.closed {
            return Ok(());
        }
        self.closed = true;
        self.queue.lock().terminate();
        self.client.close()
    }
}

fn abort<C: Channel>(client: &mut Client<C>) {
    if !client.channel_mut().lossy() {
        client.channel_mut().close();
    }
}

impl<C: Channel> Drop for CallStream<C> {
    fn drop(&mut self) {
        // No blocking I/O in Drop. Producers must not feed an abandoned queue.
        self.queue.lock().terminate();
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{decode, encode, identity, random_session, Owner, DEFAULT_BOUND};
    use std::sync::atomic::{AtomicUsize, Ordering};

    fn contract() -> Contract {
        Contract::from_bytes(
            br#"{
            "ncp_contract":1, "application":"test", "version":"1", "streams":{},
            "operations":{"tick":{"ncp.schema":{
                "request":{"type":"integer"}, "result":{"type":"integer"}
            }}}
        }"#
            .to_vec(),
        )
        .unwrap()
    }

    #[test]
    fn waiting_for_the_previous_call_counts_against_the_lease() {
        let clock = Arc::new(AtomicUsize::new(100));
        let read = clock.clone();
        let expire = clock.clone();
        let origin = Instant::now();
        let mut handler = CheckedOwner::new(
            move |request| {
                expire.store(1_000_100, Ordering::Relaxed);
                Ok(request.body.clone().into())
            },
            1,
        )
        .unwrap();
        handler.clock = Some(Box::new(move || {
            origin + Duration::from_nanos(read.load(Ordering::Relaxed) as u64)
        }));
        let mut owner = Owner::new(contract(), handler);
        let (client, mut peer) = crate::channel_pair(1);
        let worker = std::thread::spawn(move || crate::serve_channel(&mut owner, &mut peer, None));
        let limits = Limits {
            lease_ms: 1000,
            max_calls: 2,
            max_bytes: 4096,
        };
        let mut stream = CallStream::open(client, &contract(), limits).unwrap();
        stream.queue().submit("tick", json!(0), &[]).unwrap();
        stream.queue().submit("tick", json!(1), &[]).unwrap();
        clock.store(1_000_099, Ordering::Relaxed);
        assert_eq!(stream.advance().unwrap().executed(), Executed::Yes);
        let got = stream.advance().unwrap();
        assert_eq!(got.executed(), Executed::No);
        assert!(
            matches!(got.result, Err(Failure::Exchange(Error::Declined { code, .. })) if code == "conflict")
        );
        stream.close().unwrap();
        assert_eq!(worker.join().unwrap().unwrap(), "closed");
    }

    #[test]
    fn final_admission_checks_owner_time_again_and_the_core_repeats_the_verdict() {
        let contract = contract();
        for (times, outcome, code, expected) in [
            (vec![100, 1_000_099, 1_000_099], "ok", Value::Null, 1),
            (
                vec![100, 1_000_099, 1_000_100],
                "ended",
                json!("owner_failure"),
                0,
            ),
            (vec![100, 1_000_100], "declined", json!("conflict"), 0),
            (vec![100, 99], "declined", json!("conflict"), 0),
        ] {
            let starts = AtomicUsize::new(0);
            let mut handler = CheckedOwner::new(
                |request| {
                    starts.fetch_add(1, Ordering::Relaxed);
                    Ok(request.body.clone().into())
                },
                1,
            )
            .unwrap();
            let origin = Instant::now();
            let index = Arc::new(AtomicUsize::new(0));
            let cursor = index.clone();
            let samples = times.len();
            handler.clock = Some(Box::new(move || {
                origin + Duration::from_nanos(times[cursor.fetch_add(1, Ordering::Relaxed)])
            }));
            let mut owner = Owner::new(contract.clone(), handler);
            let session = random_session();
            let open = encode(
                &json!({"ncp":2,"session":session,"seq":0,"op":"open","ack":null,
                "body":{"application":"test","contract":contract.identity(),"bound":DEFAULT_BOUND,
                "features":{(FEATURE):{"rev":[1],"lease_ms":1000}}}}),
                &[],
            )
            .unwrap();
            let root = owner.handle(open.clone()).unwrap();
            assert_eq!(owner.handle(open).unwrap(), root);
            let request = encode(&json!({
                "ncp":2, "session":session, "seq":1, "op":"tick", "ack":identity(&root), "body":0
            }), &[]).unwrap();
            let raw = owner.handle(request.clone()).unwrap();
            assert_eq!(owner.handle(request).unwrap(), raw);
            let response = decode(raw.to_vec(), DEFAULT_BOUND).unwrap().message;
            assert_eq!(response["outcome"], outcome);
            assert_eq!(response["code"], code);
            assert_eq!(starts.load(Ordering::Relaxed), expected);
            assert_eq!(index.load(Ordering::Relaxed), samples);
        }
    }
}
