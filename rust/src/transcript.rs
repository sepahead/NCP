//! Transcripts: records of the frames that one program sent and received (section 10).
//!
//! A verified transcript is internally consistent: it shows which frames the recorder sent and
//! received, and in which order, as far as the file can be trusted. Without a key, anyone can
//! write a transcript that verifies. With a key (section 13.2), only a holder of the key can.

use crate::frame::{self, digest_of, same_digest, FrameError, Key, Verify, MAX_BOUND};
use crate::messages::{
    check_request, check_response, check_stream_message, foreign, is_identity, is_nonce,
    is_session, kind, PROTOCOL,
};
use crate::owner::IMPLEMENTATION;
use serde_json::{json, Value};
use std::collections::{HashMap, HashSet};
use std::fs::File;
use std::io::{self, BufReader, BufWriter, Read, Write};
use std::path::Path;
use std::sync::Mutex;
use std::time::{Instant, SystemTime, UNIX_EPOCH};

/// The first 8 bytes of a transcript file of version 2.
pub const FILE_MAGIC: [u8; 8] = *b"NCPT\x00\x00\x00\x02";
/// The first 8 bytes of a transcript file of version 1.
pub const FILE_MAGIC_V1: [u8; 8] = *b"NCPT\x00\x00\x00\x01";
/// Record kind of a sent frame.
pub const SENT: u8 = 1;
/// Record kind of a received frame.
pub const RECEIVED: u8 = 2;
/// Record kind of the end record.
pub const END: u8 = 3;
/// The largest transcript header.
pub const MAX_HEADER: usize = 4096;

fn rfc3339_now() -> String {
    let now = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default();
    let (seconds, nanos) = (now.as_secs() as i64, now.subsec_nanos());
    let days = seconds.div_euclid(86_400);
    let rest = seconds.rem_euclid(86_400);
    // Civil date from days since 1970-01-01 (Howard Hinnant's algorithm).
    let z = days + 719_468;
    let era = z.div_euclid(146_097);
    let doe = z.rem_euclid(146_097);
    let yoe = (doe - doe / 1460 + doe / 36_524 - doe / 146_096) / 365;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let day = doy - (153 * mp + 2) / 5 + 1;
    let month = if mp < 10 { mp + 3 } else { mp - 9 };
    let year = yoe + era * 400 + i64::from(month <= 2);
    format!(
        "{year:04}-{month:02}-{day:02}T{:02}:{:02}:{:02}.{nanos:09}Z",
        rest / 3600,
        rest % 3600 / 60,
        rest % 60
    )
}

struct TapState {
    file: BufWriter<File>,
    chain: [u8; 32],
    count: u64,
    last_time: u64,
    closed: bool,
}

/// Append every frame that a channel sends or receives to a transcript file (section 10).
///
/// A tap from [`Tap::create`] gives each record to the operating system at once, so the
/// transcript keeps every record up to a crash of this program. A tap from
/// [`Tap::create_buffered`] collects records in a buffer of 1 MiB: one system call fewer for each
/// frame, but a crash loses the records in the buffer. [`Tap::close`] writes the end record; a
/// tap that is dropped closes itself.
pub struct Tap {
    state: Mutex<TapState>,
    origin: Instant,
    buffered: bool,
    key: Option<Key>,
}

impl std::fmt::Debug for Tap {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("Tap")
            .field("buffered", &self.buffered)
            .finish_non_exhaustive()
    }
}

/// Options of a new transcript.
#[derive(Debug, Default, Clone)]
pub struct TapOptions {
    /// The name of the recorder, at most 256 characters.
    pub recorder: String,
    /// Collect records in a buffer of 1 MiB.
    pub buffered: bool,
    /// The key of an authenticated session: the chain then uses HMAC-SHA-256 (section 13.2).
    pub key: Option<Key>,
    /// The start time to write, instead of now (for reproducible files).
    pub started: Option<String>,
}

impl Tap {
    /// Create a new transcript file that receives each record at once. Fails if the file exists.
    pub fn create(path: impl AsRef<Path>) -> io::Result<Tap> {
        Tap::with_options(path, TapOptions::default())
    }

    /// Create a new transcript file whose records collect in a buffer of 1 MiB.
    pub fn create_buffered(path: impl AsRef<Path>) -> io::Result<Tap> {
        Tap::with_options(
            path,
            TapOptions {
                buffered: true,
                ..TapOptions::default()
            },
        )
    }

    /// Create a new transcript file with options.
    pub fn with_options(path: impl AsRef<Path>, options: TapOptions) -> io::Result<Tap> {
        let recorder: String = options.recorder.chars().take(256).collect();
        let header = json!({
            "recorder": recorder,
            "implementation": IMPLEMENTATION,
            "started": options.started.unwrap_or_else(rfc3339_now),
            "chain": if options.key.is_some() { "hmac-sha256" } else { "sha256" },
        });
        let header = serde_json::to_vec(&header).map_err(io::Error::other)?;
        if header.len() > MAX_HEADER {
            return Err(io::Error::other("the transcript header exceeds 4096 bytes"));
        }
        let file = File::options().write(true).create_new(true).open(path)?;
        let mut writer = BufWriter::with_capacity(1 << 20, file);
        let mut start = FILE_MAGIC.to_vec();
        start.extend_from_slice(&(header.len() as u32).to_be_bytes());
        start.extend_from_slice(&header);
        writer.write_all(&start)?;
        if !options.buffered {
            writer.flush()?;
        }
        Ok(Tap {
            state: Mutex::new(TapState {
                file: writer,
                chain: digest_of(options.key.as_ref(), &[&start]),
                count: 0,
                last_time: 0,
                closed: false,
            }),
            origin: Instant::now(),
            buffered: options.buffered,
            key: options.key,
        })
    }

    /// Record one frame. A failure to write is an error, so that a session never runs on
    /// without its record.
    pub fn record(&self, kind: u8, frame: &[u8]) -> io::Result<()> {
        if kind != SENT && kind != RECEIVED {
            return Err(io::Error::other("kind must be SENT or RECEIVED"));
        }
        let mut state = self
            .state
            .lock()
            .map_err(|_| io::Error::other("tap lock"))?;
        if state.closed {
            return Err(io::Error::other("the transcript is closed"));
        }
        let nanos = (self.origin.elapsed().as_nanos() as u64).max(state.last_time);
        state.last_time = nanos;
        let mut head = [0u8; 13];
        head[0] = kind;
        head[1..9].copy_from_slice(&nanos.to_be_bytes());
        head[9..13].copy_from_slice(&(frame.len() as u32).to_be_bytes());
        let tail = &frame[frame.len().saturating_sub(frame::DIGEST_BYTES)..];
        state.chain = digest_of(self.key.as_ref(), &[&state.chain, &head, tail]);
        let chain = state.chain;
        state.file.write_all(&head)?;
        state.file.write_all(frame)?;
        state.file.write_all(&chain)?;
        state.count += 1;
        if !self.buffered {
            state.file.flush()?;
        }
        Ok(())
    }

    /// Write the records that are still in the buffer.
    pub fn flush(&self) -> io::Result<()> {
        self.state
            .lock()
            .map_err(|_| io::Error::other("tap lock"))?
            .file
            .flush()
    }

    /// Write the end record and flush.
    pub fn close(&self) -> io::Result<()> {
        let mut state = self
            .state
            .lock()
            .map_err(|_| io::Error::other("tap lock"))?;
        if state.closed {
            return Ok(());
        }
        state.closed = true;
        let nanos = (self.origin.elapsed().as_nanos() as u64).max(state.last_time);
        state.last_time = nanos;
        let mut head = [0u8; 13];
        head[0] = END;
        head[1..9].copy_from_slice(&nanos.to_be_bytes());
        let count = state.count.to_be_bytes();
        state.chain = digest_of(self.key.as_ref(), &[&state.chain, &head, &count]);
        let chain = state.chain;
        state.file.write_all(&head)?;
        state.file.write_all(&chain)?;
        state.file.flush()
    }
}

impl Drop for Tap {
    fn drop(&mut self) {
        let _ = self.close();
    }
}

/// One transcript record.
#[derive(Debug, Clone)]
pub struct Record {
    /// SENT or RECEIVED.
    pub kind: u8,
    /// Nanoseconds since the recorder started.
    pub time_ns: u64,
    /// The frame bytes.
    pub frame: Vec<u8>,
    /// The chain value (version 2).
    pub chain: Option<[u8; 32]>,
}

/// A transcript file as read: its version, header, records, and how it ends.
#[derive(Debug, Clone, Default)]
pub struct Transcript {
    /// 1 or 2.
    pub version: u8,
    /// The header (version 2).
    pub header: Option<Value>,
    /// The records.
    pub records: Vec<Record>,
    /// Whether it ends with an end record.
    pub closed: bool,
    /// The offset of a record that ends before its length.
    pub truncated_at: Option<u64>,
    /// Whether every chain value matched; None for version 1 or a keyed chain without the key.
    pub chain_ok: Option<bool>,
    /// Problems of the file.
    pub problems: Vec<String>,
}

fn read_exact_or_short<R: Read>(reader: &mut R, buffer: &mut [u8]) -> io::Result<usize> {
    let mut filled = 0;
    while filled < buffer.len() {
        match reader.read(&mut buffer[filled..])? {
            0 => break,
            n => filled += n,
        }
    }
    Ok(filled)
}

/// Read a transcript record by record, calling `visit` for each record.
pub fn iterate(
    path: impl AsRef<Path>,
    key: Option<&Key>,
    mut visit: impl FnMut(Record),
) -> Result<Transcript, FrameError> {
    iterate_with_mode(path.as_ref(), key, |record, _, _| visit(record))
}

fn iterate_with_mode(
    path: &Path,
    key: Option<&Key>,
    mut visit: impl FnMut(Record, Verify<'_>, u8),
) -> Result<Transcript, FrameError> {
    let file = File::open(path).map_err(|e| FrameError(e.to_string()))?;
    let mut reader = BufReader::with_capacity(1 << 20, file);
    let io_error = |e: io::Error| FrameError(e.to_string());
    let mut magic = [0u8; 8];
    if read_exact_or_short(&mut reader, &mut magic).map_err(io_error)? != 8 {
        return Err(FrameError("transcript magic".into()));
    }
    let mut out = Transcript::default();
    let mut offset = 8u64;
    let (version, start) = if magic == FILE_MAGIC_V1 {
        (1u8, Vec::new())
    } else if magic == FILE_MAGIC {
        let mut length = [0u8; 4];
        if read_exact_or_short(&mut reader, &mut length).map_err(io_error)? != 4 {
            return Err(FrameError("transcript header length".into()));
        }
        let size = u32::from_be_bytes(length) as usize;
        if size > MAX_HEADER {
            return Err(FrameError("transcript header length".into()));
        }
        let mut text = vec![0u8; size];
        if read_exact_or_short(&mut reader, &mut text).map_err(io_error)? != size {
            return Err(FrameError("transcript header".into()));
        }
        let header = frame::loads(&text)?;
        let chain = header.get("chain").and_then(Value::as_str);
        if !header.is_object() || !matches!(chain, Some("sha256" | "hmac-sha256")) {
            return Err(FrameError("transcript header members".into()));
        }
        out.header = Some(header);
        offset += 4 + size as u64;
        let mut start = magic.to_vec();
        start.extend_from_slice(&length);
        start.extend_from_slice(&text);
        (2u8, start)
    } else {
        return Err(FrameError("transcript magic".into()));
    };
    out.version = version;
    let keyed = out.header.as_ref().and_then(|h| h["chain"].as_str()) == Some("hmac-sha256");
    if key.is_some() && !keyed {
        out.problems
            .push("a key was given, but the transcript is not authenticated".into());
    }
    let check = version == 2 && (!keyed || key.is_some());
    let chain_key = if keyed { key } else { None };
    let frame_verify = match (keyed, key) {
        (true, Some(k)) => Verify::Key(k),
        (true, None) => Verify::Trust,
        (false, _) => Verify::Digest,
    };
    if version == 2 {
        if check {
            out.chain_ok = Some(true);
        } else {
            out.problems.push(
                "the chain and the frames are authenticated: verify them with the key".into(),
            );
        }
    }
    let mut chain = if version == 2 {
        digest_of(chain_key, &[&start])
    } else {
        [0; 32]
    };
    let mut count = 0u64;
    let mut last_time: Option<u64> = None;
    loop {
        let mut head = [0u8; 13];
        let got = read_exact_or_short(&mut reader, &mut head).map_err(io_error)?;
        if got == 0 {
            break;
        }
        if got != 13 {
            out.truncated_at = Some(offset);
            break;
        }
        let kind = head[0];
        let time_ns = u64::from_be_bytes(head[1..9].try_into().unwrap_or_default());
        let length = u32::from_be_bytes(head[9..13].try_into().unwrap_or_default()) as usize;
        if kind == END && version == 2 {
            let mut value = [0u8; 32];
            if length != 0 || read_exact_or_short(&mut reader, &mut value).map_err(io_error)? != 32
            {
                out.truncated_at = Some(offset);
                break;
            }
            if last_time.is_some_and(|t| time_ns < t) {
                out.problems.push(format!(
                    "record {count}: the end record's time is earlier than the record before it"
                ));
            }
            if check {
                chain = digest_of(chain_key, &[&chain, &head, &count.to_be_bytes()]);
                if !same_digest(&chain, &value) {
                    out.chain_ok = Some(false);
                    out.problems.push(format!(
                        "record {count}: the end record's chain value differs"
                    ));
                }
            }
            out.closed = true;
            let mut extra = [0u8; 1];
            if read_exact_or_short(&mut reader, &mut extra).map_err(io_error)? != 0 {
                out.problems.push("data after the end record".into());
            }
            break;
        }
        if kind != SENT && kind != RECEIVED {
            out.problems.push(format!(
                "record {count} at offset {offset}: unknown kind {kind}"
            ));
            out.truncated_at = Some(offset);
            break;
        }
        // Read incrementally so a truncated file with a huge length field cannot force a large allocation.
        let mut frame_bytes = Vec::with_capacity(length.min(64 * 1024));
        reader
            .by_ref()
            .take(length as u64)
            .read_to_end(&mut frame_bytes)
            .map_err(io_error)?;
        if frame_bytes.len() != length {
            out.truncated_at = Some(offset);
            break;
        }
        let mut value = None;
        if version == 2 {
            let mut recorded = [0u8; 32];
            if read_exact_or_short(&mut reader, &mut recorded).map_err(io_error)? != 32 {
                out.truncated_at = Some(offset);
                break;
            }
            if check {
                let tail = &frame_bytes[frame_bytes.len().saturating_sub(frame::DIGEST_BYTES)..];
                chain = digest_of(chain_key, &[&chain, &head, tail]);
                if !same_digest(&chain, &recorded) {
                    out.chain_ok = Some(false);
                    out.problems.push(format!(
                        "record {count}: the chain value differs; the file changed at or before it"
                    ));
                    chain = recorded; // report each break once, and go on from the recorded value
                }
            }
            value = Some(recorded);
        }
        last_time = Some(time_ns);
        offset += 13 + length as u64 + if version == 2 { 32 } else { 0 };
        count += 1;
        visit(
            Record {
                kind,
                time_ns,
                frame: frame_bytes,
                chain: value,
            },
            frame_verify,
            version,
        );
    }
    Ok(out)
}

/// Read all records of a transcript into memory. For large files, use [`iterate`].
pub fn read(path: impl AsRef<Path>) -> Result<Transcript, FrameError> {
    let mut records = Vec::new();
    let mut out = iterate(path, None, |record| records.push(record))?;
    out.records = records;
    Ok(out)
}

/// The verification result of one session.
#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct SessionReport {
    /// The session identifier.
    pub session: String,
    /// "client" or "owner", from the direction of the first exchange record.
    pub role: String,
    /// Distinct admissions, excluding late client observations.
    pub requests: usize,
    /// Declined requests.
    pub declined: usize,
    /// Rejected frames.
    pub rejected: usize,
    /// Copies of a request, and copies of a response.
    pub repeats: usize,
    /// All recorded requests answered and all selected openings closed without session problems.
    pub complete: bool,
    /// The code of an ending response, if any. None across multiple owner openings.
    pub ended: Option<String>,
    /// Problems found.
    pub problems: Vec<String>,
}

/// The verification result of one stream.
#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct StreamReport {
    /// Accepted messages.
    pub accepted: usize,
    /// Messages lost before an accepted one.
    pub lost: u64,
    /// Whether the stream ended.
    pub ended: bool,
    /// Problems found.
    pub problems: Vec<String>,
}

/// The verification of one transcript (section 10.3).
#[derive(Debug, Clone, Default)]
pub struct Report {
    /// 1 or 2.
    pub version: u8,
    /// The header (version 2).
    pub header: Option<Value>,
    /// The number of records.
    pub records: usize,
    /// Whether the file ends with an end record.
    pub closed: bool,
    /// The offset of a record that ends before its length.
    pub truncated_at: Option<u64>,
    /// Whether every chain value matched; None for version 1 or a keyed chain without the key.
    pub chain_ok: Option<bool>,
    /// The sessions, in the order of their first record.
    pub sessions: Vec<SessionReport>,
    /// The streams.
    pub streams: HashMap<String, StreamReport>,
    /// Problems of the file.
    pub problems: Vec<String>,
}

impl Report {
    /// No problem in the file, in any session, or in any stream, and the chain checked.
    pub fn ok(&self) -> bool {
        self.problems.is_empty()
            && self.truncated_at.is_none()
            && self.chain_ok != Some(false)
            && self.sessions.iter().all(|s| s.problems.is_empty())
            && self.streams.values().all(|s| s.problems.is_empty())
    }
}

/// Whether a response answers an admitted request, so that its owner keeps it: every outcome
/// except `rejected`, and `ended` with `session_expired` (rule 7.3.3) or `shutdown` (rule 7.3.10).
fn admits(message: &Value) -> bool {
    match message["outcome"].as_str() {
        Some("rejected") => false,
        Some("ended") => !matches!(
            message["code"].as_str(),
            Some("session_expired" | "shutdown")
        ),
        _ => true,
    }
}

/// The state visible in a recording. It does not establish that a connection is live.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum OpeningStatus {
    /// No end observed.
    Open,
    /// An `ok` response to `close`.
    Closed,
    /// An end other than `ok` to `close`.
    Ended,
    /// A late opening observed but not selected by this client.
    Unselected,
}

/// Evidence for one distinct successful open, in the recorder's role.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct OpeningReport {
    /// Session identifier, not necessarily unique among the openings.
    pub session: String,
    /// Identity of the successful open response.
    pub root: String,
    /// Identity of the last admitted response on this recorded chain.
    pub kept: String,
    /// Sequence number of that response.
    pub high: u64,
    /// What the recorder observed, not a connection identifier or execution verdict.
    pub status: OpeningStatus,
    /// Code that ended this opening, including a positive-sequence rejection at the client.
    pub end_code: Option<String>,
    /// None for a historical version 1 recording without a nonce. Such a recording
    /// does not establish that openings across restarts were distinct.
    pub nonce: Option<String>,
}

impl OpeningReport {
    fn end(&mut self, code: &str) {
        if self.status == OpeningStatus::Open {
            self.status = OpeningStatus::Ended;
            self.end_code = Some(code.to_owned());
        }
    }
}

#[derive(Default)]
struct Request {
    seq: u64,
    open: bool,
    close: bool,
    ack: Option<String>,
    foreign: bool,
    owed: usize,
    eligible: usize,
    answered: bool, // positive-sequence admitted answer, never a rejection
    shutdown: bool,
}

impl Request {
    fn consume(&mut self, needs_predecessor: bool) -> bool {
        // Copies can arrive on different connections. A non-admission can account for
        // an early copy; preserve later eligible copies for a possible admission.
        self.owed -= 1;
        let available = self.eligible > 0;
        if needs_predecessor && available {
            self.eligible -= 1;
        } else {
            self.eligible = self.eligible.min(self.owed);
        }
        available
    }
}

#[derive(Default)]
struct Openings {
    reports: Vec<OpeningReport>,
    // Each selected opening has exactly one current response. A new admission
    // consumes its predecessor. Replays do not put a spent predecessor back.
    tips: HashMap<String, usize>,
    stopping: HashSet<String>,
}

impl Openings {
    fn follows(&self, request: &Request, shutdown: bool) -> bool {
        if request.foreign {
            return false;
        }
        if request.seq == 0 {
            return request.open && request.ack.is_none() && !shutdown;
        }
        let Some(&pos) = request.ack.as_ref().and_then(|ack| self.tips.get(ack)) else {
            return false;
        };
        let tip = &self.reports[pos];
        (tip.status == OpeningStatus::Open || (shutdown && self.stopping.contains(&tip.kept)))
            && request.seq == tip.high + 1
            && !request.open
    }

    fn complete(&self) -> bool {
        let mut closed = false;
        for tip in &self.reports {
            match tip.status {
                OpeningStatus::Unselected => continue,
                OpeningStatus::Closed => closed = true,
                _ => return false,
            }
        }
        closed
    }
}

#[derive(Default)]
struct SessionState {
    requests: HashMap<String, Request>,
    openings: Openings,
    client_pending: Option<String>,
    client_done: bool,
}

fn check_response_direction(entry: &mut SessionReport, index: usize, record_kind: u8) {
    let expected = if entry.role == "client" {
        RECEIVED
    } else {
        SENT
    };
    if record_kind != expected {
        entry.problems.push(format!(
            "record {index}: a response in the direction of the other role"
        ));
    }
}

#[derive(Default)]
struct Verifier {
    report: Report,
    index: HashMap<String, usize>,
    states: Vec<SessionState>,
    responses: HashSet<String>,
    nonces: HashSet<String>,
    streams: HashMap<String, (u64, String, bool)>,
    previous_time: Option<u64>,
}

impl Verifier {
    fn session_index(&mut self, session: &str, role: &str) -> usize {
        if let Some(&pos) = self.index.get(session) {
            return pos;
        }
        let pos = self.report.sessions.len();
        self.report.sessions.push(SessionReport {
            session: session.to_owned(),
            role: role.to_owned(),
            ..SessionReport::default()
        });
        self.states.push(SessionState::default());
        self.index.insert(session.to_owned(), pos);
        pos
    }

    fn record(&mut self, index: usize, record: Record, verify: Verify<'_>) {
        self.report.records += 1;
        if self.previous_time.is_some_and(|t| record.time_ns < t) {
            self.report.problems.push(format!(
                "record {index}: its time is earlier than the record before it"
            ));
        }
        self.previous_time = Some(record.time_ns);
        let decoded = match frame::decode_verified(record.frame, MAX_BOUND, verify) {
            Ok(decoded) => decoded,
            Err(error) => {
                self.report
                    .problems
                    .push(format!("record {index}: bad frame: {}", error.0));
                return;
            }
        };
        let message = &decoded.message;
        if foreign(message) {
            self.request(index, record.kind, &decoded);
            return;
        }
        let what = kind(message);
        let checked = match what {
            "request" => check_request(message),
            "response" if message["ncp"] != PROTOCOL => {
                Err(FrameError("response protocol version".into()))
            }
            "response" => check_response(message),
            "stream" => check_stream_message(message),
            _ => Ok(()),
        };
        if let Err(error) = checked {
            self.report
                .problems
                .push(format!("record {index}: {}", error.0));
            return;
        }
        match what {
            "request" => self.request(index, record.kind, &decoded),
            "response" => self.response(index, record.kind, &decoded),
            "stream" => self.stream(&decoded),
            _ => self
                .report
                .problems
                .push(format!("record {index}: not an NCP message")),
        }
    }

    fn request(&mut self, index: usize, record_kind: u8, decoded: &frame::Decoded) {
        let message = &decoded.message;
        let session = message["session"].as_str().unwrap_or_default();
        let seq = message["seq"].as_u64().unwrap_or_default();
        let role = if record_kind == SENT {
            "client"
        } else {
            "owner"
        };
        let pos = self.session_index(session, role);
        let entry = &mut self.report.sessions[pos];
        if entry.role != role {
            entry.problems.push(format!(
                "record {index}: a request in the direction of the other role"
            ));
            return;
        }
        let state = &mut self.states[pos];
        let request = match state.requests.entry(decoded.identity.clone()) {
            std::collections::hash_map::Entry::Occupied(slot) => {
                entry.repeats += 1;
                slot.into_mut()
            }
            std::collections::hash_map::Entry::Vacant(slot) => {
                // Section 6.1 puts no constraints on op or ack in a foreign request.
                let foreign = message["ncp"] != PROTOCOL;
                slot.insert(Request {
                    seq,
                    foreign,
                    open: !foreign && message["op"] == "open",
                    close: !foreign && message["op"] == "close",
                    ack: if foreign {
                        None
                    } else {
                        message["ack"].as_str().map(str::to_owned)
                    },
                    ..Request::default()
                })
            }
        };
        if role == "client" {
            if state.client_pending.as_ref() == Some(&decoded.identity) {
                return; // one answer suffices for all retries while this request waits
            }
            if state.client_pending.is_some() {
                entry
                    .problems
                    .push(format!("seq {seq}: two different requests outstanding"));
                return;
            }
            if state.client_done
                || (seq == 0 && !state.openings.tips.is_empty())
                || !state.openings.follows(request, false)
            {
                entry
                    .problems
                    .push(format!("seq {seq}: the client sent a request out of order"));
            }
            state.client_pending = Some(decoded.identity.clone());
        }
        request.owed += 1;
        if request.answered || state.openings.follows(request, seq > 0) {
            request.eligible += 1;
        }
    }

    fn nameless_response(&mut self, index: usize, record_kind: u8, message: &Value) {
        let code = message["code"].as_str().unwrap_or_default();
        let body = &message["body"];
        if !matches!(code, "bad_frame" | "shutdown") {
            self.report
                .problems
                .push(format!("record {index}: invalid nameless response"));
            return;
        }
        if body.as_object().is_some_and(|b| b.is_empty()) {
            // No session or connection identifier: never use this to clear a request.
            if self.states.iter().any(|s| {
                s.openings
                    .reports
                    .iter()
                    .any(|tip| tip.status == OpeningStatus::Open)
            }) {
                self.report.problems.push(format!(
                    "record {index}: an unbound {code} response while a session is open"
                ));
            } else if let [entry] = self.report.sessions.as_mut_slice() {
                check_response_direction(entry, index, record_kind);
            }
            return;
        }
        let session = body["session"].as_str().unwrap_or_default();
        if !is_session(session) || !is_identity(&body["kept"]) {
            self.report.problems.push(format!(
                "record {index}: a {code} response has an invalid session binding"
            ));
            return;
        }
        let Some(&pos) = self.index.get(session) else {
            self.report.problems.push(format!(
                "record {index}: a {code} response names an unknown session"
            ));
            return;
        };
        let entry = &mut self.report.sessions[pos];
        check_response_direction(entry, index, record_kind);
        let state = &mut self.states[pos];
        let kept = body["kept"].as_str().unwrap_or_default();
        let Some(&tip_pos) = state.openings.tips.get(kept) else {
            entry.problems.push(format!(
                "record {index}: a {code} response does not name a current kept response"
            ));
            return;
        };
        if entry.role == "client" {
            if let Some(pending) = state
                .client_pending
                .as_ref()
                .and_then(|id| state.requests.get_mut(id))
            {
                if pending.ack.as_deref() != Some(kept) {
                    entry.problems.push(format!(
                        "record {index}: a {code} response does not bind to the request"
                    ));
                    return;
                }
                pending.consume(false);
                state.client_pending = None;
            }
            state.client_done = true;
        }
        // A byte-stream owner must have answered every valid request it read (9.1.9).
        // A nameless response is not evidence for another pending arrival.
        let tip = &mut state.openings.reports[tip_pos];
        tip.end(code);
        state.openings.tips.remove(kept); // the byte-stream connection closes
        entry.ended = Some(code.to_owned());
    }

    fn response(&mut self, index: usize, record_kind: u8, decoded: &frame::Decoded) {
        let message = &decoded.message;
        let Some(session) = message["session"].as_str() else {
            self.nameless_response(index, record_kind, message);
            return;
        };
        let role = if record_kind == RECEIVED {
            "client"
        } else {
            "owner"
        };
        let pos = self.session_index(session, role);
        let entry = &mut self.report.sessions[pos];
        check_response_direction(entry, index, record_kind);
        let state = &mut self.states[pos];
        let seq = message["seq"].as_u64().unwrap_or_default();
        let req_id = message["request"].as_str().unwrap_or_default();
        let owner = entry.role == "owner";
        let Some(request) = state
            .requests
            .get_mut(req_id)
            .filter(|r| !owner || r.owed > 0)
        else {
            entry
                .problems
                .push(format!("seq {seq}: response without request"));
            return;
        };
        if request.seq != seq {
            entry
                .problems
                .push(format!("seq {seq}: response names another request"));
            return;
        }
        let outcome = message["outcome"].as_str().unwrap_or_default();
        let code = message["code"].as_str().unwrap_or_default();
        if request.foreign != (outcome == "rejected" && code == "wrong_protocol") {
            entry.problems.push(format!(
                "seq {seq}: wrong protocol rejection does not match the request"
            ));
            return;
        }
        if (outcome == "ended" && (code == "bad_frame" || seq == 0))
            || (request.close && outcome == "declined")
        {
            entry
                .problems
                .push(format!("seq {seq}: outcome does not match the request"));
            return;
        }
        let identity = &decoded.identity;
        let duplicate = !self.responses.insert(identity.clone());
        entry.repeats += usize::from(duplicate);
        let waiting = request.owed > 0;
        let admitted = admits(message);
        let shutdown = outcome == "ended" && code == "shutdown";
        let eligible = waiting && request.consume(admitted || shutdown);
        if !owner && waiting {
            state.client_pending = None;
        }
        let openings = &mut state.openings;
        if !admitted {
            if outcome == "rejected" {
                entry.rejected += 1;
            }
            if shutdown {
                if request.answered || (owner && (!eligible || !openings.follows(request, true))) {
                    entry.problems.push(format!(
                        "seq {seq}: shutdown does not match an admissible request"
                    ));
                    return;
                }
                request.shutdown = true;
                if owner {
                    if let Some(&tip_pos) =
                        request.ack.as_ref().and_then(|ack| openings.tips.get(ack))
                    {
                        let tip = &mut openings.reports[tip_pos];
                        tip.end(code);
                        openings.stopping.insert(tip.kept.clone());
                        entry.ended = Some(code.to_owned());
                    }
                }
            }
            if !owner && waiting && (outcome == "ended" || seq > 0) {
                state.client_done = true;
                for &pos in openings.tips.values() {
                    openings.reports[pos].end(code);
                }
                if outcome == "ended" {
                    entry.ended = Some(code.to_owned());
                }
            }
            return; // neither rejection nor expiry identifies an owner opening to retire
        }
        if duplicate {
            if owner && (!eligible || !openings.tips.contains_key(identity)) {
                entry
                    .problems
                    .push(format!("seq {seq}: replay of a response that is not kept"));
            } else if !owner && waiting && seq == 0 {
                // A refused open can be sent again. A previously ignored reply
                // can then be the first matching answer to the new attempt.
                if let Some(pos) = openings.reports.iter().position(|tip| {
                    tip.root == *identity && tip.status == OpeningStatus::Unselected
                }) {
                    openings.reports[pos].status = OpeningStatus::Open;
                    openings.tips.insert(identity.clone(), pos);
                    entry.requests += 1;
                }
            }
            return;
        }
        if seq == 0 {
            let body = &message["body"];
            if outcome != "ok" || !openings.follows(request, false) || !body.is_object() {
                entry.problems.push("seq 0: invalid opening".into());
                return;
            }
            // Some version 1 files predate nonces. A missing member is not null.
            // Exact copies already returned above. Never mix roots with this exception.
            let nonce = match body.get("nonce") {
                None if self.report.version == 1 && openings.reports.is_empty() => None,
                Some(value)
                    if is_nonce(value)
                        && openings.reports.first().is_none_or(|o| o.nonce.is_some())
                        && self
                            .nonces
                            .insert(value.as_str().unwrap_or_default().to_owned()) =>
                {
                    value.as_str().map(str::to_owned)
                }
                _ => {
                    entry
                        .problems
                        .push("seq 0: invalid opening or reused nonce".into());
                    return;
                }
            };
            let tip_pos = openings.reports.len();
            openings.reports.push(OpeningReport {
                session: session.to_owned(),
                root: identity.clone(),
                kept: identity.clone(),
                high: 0,
                end_code: None,
                nonce,
                status: if waiting {
                    OpeningStatus::Open
                } else {
                    OpeningStatus::Unselected
                },
            });
            if waiting {
                openings.tips.insert(identity.clone(), tip_pos);
                entry.requests += 1;
            }
            return; // a late reply never changes the client's chosen opening
        }
        if request.answered || request.shutdown {
            entry.problems.push(format!(
                "seq {seq}: two different responses to one admitted request"
            ));
            return;
        }
        request.answered = true;
        if !waiting {
            return; // delayed client observation, not the answer it accepted
        }
        entry.requests += 1;
        entry.declined += usize::from(outcome == "declined");
        if !eligible || !openings.follows(request, false) {
            entry
                .problems
                .push(format!("seq {seq}: admission out of order"));
            return;
        }
        let Some(tip_pos) = request
            .ack
            .as_ref()
            .and_then(|ack| openings.tips.remove(ack))
        else {
            entry
                .problems
                .push(format!("seq {seq}: missing predecessor"));
            return;
        };
        let tip = &mut openings.reports[tip_pos];
        tip.kept.clone_from(identity);
        tip.high = seq;
        openings.tips.insert(identity.clone(), tip_pos);
        if outcome == "ended" {
            tip.end(code);
            entry.ended = Some(code.to_owned());
        } else if request.close && outcome == "ok" {
            tip.status = OpeningStatus::Closed;
        }
        if !owner && tip.status != OpeningStatus::Open {
            state.client_done = true;
        }
    }

    fn stream(&mut self, decoded: &frame::Decoded) {
        let message = &decoded.message;
        let name = message["stream"].as_str().unwrap_or_default();
        let seq = message["seq"].as_u64().unwrap_or_default();
        let end = message["body"].get("ncp.end").is_some();
        let entry = self.report.streams.entry(name.to_owned()).or_default();
        let Some((last_seq, last_identity, ended)) = self.streams.get_mut(name) else {
            self.streams
                .insert(name.to_owned(), (seq, decoded.identity.clone(), end));
            entry.accepted += 1;
            entry.ended = end;
            return;
        };
        if seq <= *last_seq {
            if seq == *last_seq && decoded.identity != *last_identity {
                entry
                    .problems
                    .push(format!("seq {seq}: two different messages"));
            }
            return;
        }
        if *ended {
            entry
                .problems
                .push(format!("seq {seq}: a message after the end of the stream"));
            return;
        }
        if seq == *last_seq + 1 && message["prev"].as_str() != Some(last_identity.as_str()) {
            entry.problems.push(format!("seq {seq}: broken chain"));
            return;
        }
        entry.lost += seq - *last_seq - 1;
        entry.accepted += 1;
        entry.ended = end;
        *last_seq = seq;
        *last_identity = decoded.identity.clone();
        *ended = end;
    }
}

/// Verify every exchange session and stream of a transcript (section 10.3). With `key`, the
/// transcript must be authenticated with it.
pub fn verify(path: impl AsRef<Path>, key: Option<&Key>) -> Result<Report, FrameError> {
    Ok(verify_records(path.as_ref(), key)?.report)
}

/// Verify and return opening evidence in session order, then open-response order.
///
/// Session completeness requires every owner opening to close but only the client's
/// selected opening. A late reply alone cannot change that selection. Check [`Report::ok`]
/// separately: this file records neither connections nor starts.
pub fn verify_with_openings(
    path: impl AsRef<Path>,
    key: Option<&Key>,
) -> Result<(Report, Vec<OpeningReport>), FrameError> {
    let verifier = verify_records(path.as_ref(), key)?;
    let openings = verifier
        .states
        .into_iter()
        .flat_map(|s| s.openings.reports)
        .collect();
    Ok((verifier.report, openings))
}

fn verify_records(path: &Path, key: Option<&Key>) -> Result<Verifier, FrameError> {
    let mut verifier = Verifier::default();
    let mut index = 0usize;
    let out = iterate_with_mode(path, key, |record, frame_verify, version| {
        verifier.report.version = version;
        verifier.record(index, record, frame_verify);
        index += 1;
    })?;
    let report = &mut verifier.report;
    report.version = out.version;
    report.header = out.header;
    report.closed = out.closed;
    report.truncated_at = out.truncated_at;
    report.chain_ok = out.chain_ok;
    report.problems.extend(out.problems);
    if out.version == 2 && !out.closed && out.truncated_at.is_none() {
        report
            .problems
            .push("no end record: the recorder did not close the transcript".into());
    }
    if let Some(offset) = out.truncated_at {
        report
            .problems
            .push(format!("the transcript is truncated at offset {offset}"));
    }
    for (entry, state) in report.sessions.iter_mut().zip(&verifier.states) {
        let mut seqs: Vec<u64> = state
            .requests
            .values()
            .flat_map(|req| std::iter::repeat_n(req.seq, req.owed))
            .collect();
        seqs.sort_unstable();
        for seq in seqs {
            entry.problems.push(format!("seq {seq}: no response"));
        }
        if entry.role == "owner" && state.openings.reports.len() > 1 {
            // Do not describe one opening's end as the end of all of them.
            entry.ended = None;
        }
        entry.complete = entry.problems.is_empty() && state.openings.complete();
    }
    Ok(verifier)
}
