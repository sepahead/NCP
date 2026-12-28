# NCP 2 design record

See the [corrections and current checks](../NCP-2-EVIDENCE.md) before using a number from the earlier design studies.

Status: decided on 23 October 2026 by the owner (option B of the council review). Revision 3 of the specification, of 13 November 2026, adds the decisions of section 12, revision 4 of the same day those of section 13, revision 5, of 14 November 2026, those of section 14, and revision 6, of 15 November 2026, those of section 15.
The normative rules are in the [specification](../../spec/NCP-2.md). This record explains why.
The [revision 8 decisions](#18-revision-8) supersede earlier plans where the scope changed.
The advisory reviews that led to the decisions of sections 13 to 15 are kept in [`reviews/ncp2-advisory/`](../../reviews/ncp2-advisory/README.md), with their probes and prototypes.

## 1. The problem

Research on closed loops couples programs that different people write and run: a neural simulator (NEST, through Engram), a body or world simulator (CREBAIN), monitors (Galadriel), recorders (Prisoma), and, on real machines, an authorization gate (Haldir).
Each program keeps its own process, language, dependencies, and failures.
The coupling must:

1. Run each step at most once, even when a response is lost and the client sends the request again, and exactly once when a retry reaches the same owner.
2. Detect damaged, foreign, repeated, and missing messages, and never accept a late message as new.
3. Give a known outcome for every fault and never accept a wrong result.
4. Move bulk data, such as spikes and images, within bounded memory.
5. Give identical results from Rust and Python and from any transport binding.
6. Leave a hash-chained record that proves which frames crossed the coupling and in which order.
7. Add as little latency per step as possible.
8. Stay small enough for a research group to read and audit.

## 2. What existed before

NCP 1 had three overlapping families:

| Family | Status | Size |
| --- | --- | --- |
| Lockstep local profile `ncp.local-lockstep.v1` | Released as SDK 1.0.0 and 1.0.1 | Rust 2.4k, Python 1.7k lines; 41 kB descriptor |
| Modular local profile `ncp.modular.request.v1` | In the SDK, development status | Rust 3.6k, Python 2.1k lines |
| Wire 1.0 candidate (`ncp-core`, `ncp-zenoh`, TypeScript, C++) | Unreleased | Rust 37.7k, C++ 19.5k, TypeScript 5.8k lines |

The lockstep and modular families each implemented admission, kept results, and acknowledgements.
The v1 descriptor mixed the protocol with one reference experiment's data types.
Each lockstep call needed two round trips, and results above 64 KiB ended the run.
The remote family carried most of the code and all of the October RustSec advisories.

## 3. Measured starting point

All values are medians from preregistered campaigns on one Apple M4 Max computer in normal use.

| Measure | NCP 1.0.1 | Source |
| --- | --- | --- |
| Rust client and Rust echo owner, one call | 35.6 µs (two round trips) | `benchmarks/pipelined-ack` |
| Python client and Python echo owner, one call | 466 µs | `benchmarks/pipelined-ack` |
| NEST coupling, cost per exchange, Rust host | 0.23–0.29 ms | `benchmarks/nest-campaign`, protocol 2 |
| NEST coupling, cost per exchange, Python host | 0.48–0.63 ms | same |
| MUSIC, cost per tick | indistinguishable from NEST alone | same |
| MUSIC content with more than one NEST thread | wrong for most channels | `benchmarks/nest-campaign/music-threads` |
| Faults | 3816 trials, no wrong result accepted | `benchmarks/fault-campaign` |

## 4. Assumptions questioned and decisions

Each row names an assumption of NCP 1, the question, and the decision.

| # | Assumption | Question | Decision |
| --- | --- | --- | --- |
| 1 | Programs must run in separate processes. | Is in-process coupling enough? | Keep processes. They give separate languages, dependencies, lifecycles, and failures. Minimize the cost instead. |
| 2 | A call needs a separate acknowledgement round trip. | Can the acknowledgement travel with the next request? | Yes. The next request carries the identity of the last response. One round trip per call, and the session becomes a hash chain. The model check covers it (section 7). |
| 3 | Digests need a canonical encoding or a typed projection. | What must the digest identify? | The exact bytes that crossed the coupling. Hash the frame bytes. No canonical encoding, no value walk, and both languages hash in native code. |
| 4 | JSON numbers and base64 carry bulk data. | What is cheapest for arrays? | Binary attachments, aligned to 8 bytes, referenced from JSON as typed arrays. Receivers read them in place. |
| 5 | One fixed 64 KiB frame bound fits all. | Who knows the right bound? | The session. The client requests a bound at `open`; the owner can lower it; 64 MiB is the largest. |
| 6 | A separate buffer system is needed for bulk data. | Do larger frames and attachments cover the uses? | Yes for spikes, readouts, and camera images up to tens of megabytes. Remove the buffer system. Larger objects travel out of band with a digest in the message. |
| 7 | The protocol defines roles and data types. | Who owns them? | The applications. The core knows only `open`, `close`, and the application's operation names. Contracts are documents identified by their digest. |
| 8 | Remote use needs its own protocol family. | What does remote use need from the protocol? | The same frames over another binding. One core, two bindings. |
| 9 | Zenoh is required. | Which uses need a routing fabric? | Live fleets of robots or drones: discovery, many subscribers, lossy links, embedded devices. Keep Zenoh as an optional binding, built with TLS only, without QUIC. Everything else uses pipes, Unix sockets, or TCP. |
| 10 | Every use is a lockstep call. | Do live sensors need exactly-once? | No. Old sensor values are useless. Streams: sequenced, hash-chained, no retries, loss detected. |
| 11 | Recording is a separate application role. | Can recording be part of every session? | Yes. Any binding can write a transcript; a verifier checks the chain offline. Prisoma builds on this. |
| 12 | The SDKs need many dependencies. | What is the minimum? | Python: standard library only. Rust: `serde`, `serde_json`, `sha2`, `socket2` for socket buffer sizes (decision 16), and `getrandom` for nonces (decision 44). Zenoh only in the optional binding. |
| 13 | Two version lines (SDK and wire) are clear. | Do users understand them? | No. One version: NCP 2 for protocol and SDKs. |
| 14 | The receiver must compute every digest again. | What does the second hash protect? | Only against damage between the endpoints. Identities, the acknowledgement chain, and transcripts need one hash for each frame, and the sender computes it. On a pipe pair or a Unix domain socket with no program in between, a receiver may skip the comparison (specification, section 3, rule 5). The default stays on. Measured with Rust at both ends: 34.9 to 24.6 µs at 1,788 spikes per call (21 KiB), 974 to 568 µs at 1 MiB. |
| 15 | A receiver must know every code. | What happens when a later version adds a code or an `open` response member? | A strict 2.0 client would read the response as a bad frame. Receivers use the outcome of an unknown code, and clients ignore unknown `open` response members (specification 7.5 and 7.1). NCP 2 can grow without a new protocol version. |
| 16 | The kernel's default socket buffers suit NCP. | Do they suit large frames? | No. macOS gives a Unix domain socket 8 KiB buffers. A 1 MiB echo between two Python threads took 1391 µs with them and 121 µs with 1 MiB buffers; over TCP loopback, 335 and 168 µs. Both SDKs set 1 MiB send and receive buffers on Unix domain sockets and TCP connections (specification 9.1, rule 8). The kernel uses the memory only while data waits. In Rust this needs `socket2`, because the standard library cannot set buffer sizes and the crate forbids `unsafe` code. |

## 5. Rejected alternatives

| Alternative | Why it was rejected |
| --- | --- |
| Pipeline acknowledgement and next request as two frames | Works and is proved safe, but piggybacking the acknowledgement in the request does the same with fewer frames and no window between them. |
| CBOR or another binary encoding for the whole message | Needs a library in Python. JSON headers stay small because bulk data is in attachments. |
| Canonical JSON (RFC 8785) | Number formatting differs between languages. Hashing the exact bytes makes canonical form unnecessary. |
| Chunked transfer of large results | Adds a second protocol. Per-session bounds and attachments cover the measured uses. |
| Shared memory for local frames | Fastest for very large data, but adds platform code and lifetime rules. Measure first; add only for a demonstrated need. |
| A Rust accelerator for the Python SDK (a PyO3 module) | Measured warm: decoding a step request takes 4.4 µs, and encoding a 21.8 kB spike response 16.1 µs, of which 9.4 µs is the SHA-256 digest that a Rust codec also computes. A Rust codec could save about 10 to 12 µs of a NEST exchange that costs 30 to 150 µs: the codec time that is not hashing, and about 2 µs of hashing, because Rust's `sha2` is faster than the NEST environment's OpenSSL. Inside the NEST process the owner's code runs 1.6 times (counts) to 3.2 times (spikes) slower than without NEST; how much of that a Rust codec would remove is not measured ([profile](../../benchmarks/nest-campaign/profiling/README.md)). It would add a compiled extension to every Python installation. Reconsider when a profile on a target platform shows the Python codec as most of the coupling cost. |
| gRPC as the transport | At-most-once by default, HTTP/2 stack, no hash chain. NRP-core uses it; we compare against it instead. |
| ROS 2 as the live binding | Large runtime for every user. A later bridge can map NCP streams and commands to ROS 2 for robots that use it. Zenoh on the same network does not make NCP messages ROS 2 messages. |
| Removing Zenoh entirely | Leaves live fleets without discovery and fan-out. Kept as an option instead. |
| No digest | Removes the identities, the acknowledgement chain, and transcripts: the reasons for NCP. |
| A faster hash that is not SHA-256 (BLAKE3, xxHash) | Not in the Python standard library. SHA-256 has hardware support on ARMv8 and x86: 2968 MB/s with `sha2` 0.11 and 3464 MB/s with OpenSSL on the computer of section 3. |
| Hashing each frame while it arrives, to overlap the hash with the transfer | Measured: no gain on pipes (974 to 940 µs at 1 MiB, Rust at both ends). The receiver's copy and hash run in series either way. Only streaming at both ends would overlap the two hashes; that couples the owner to the binding and gains nothing below 64 KiB. |
| Consensus inside NCP | Existing implementations do it better (etcd, openraft), and it makes progress only under timing assumptions. NCP can carry their messages. |

## 6. Red-team review

| Attack or fault | Result |
| --- | --- |
| Replay of a frame from another session | `wrong_session` |
| Replay of an earlier request in the same session | `seq_stale`, or the kept response if it is the last one |
| A different request with the same sequence number | `seq_conflict` |
| Acknowledgement of a response that the client did not get | `ack_mismatch`; nothing executes |
| Damaged frame | Digest mismatch: bad frame. A receiver that turned off the comparison on a local binding (specification, section 3, rule 5) does not detect it while the session runs; the transcript verifier does. |
| False content from a peer | An authenticated channel can identify a party. A faulty or dishonest authorized party can still report false data. Check semantics in the application. |
| Copy of a request of an earlier opening, after the owner restarted or forgot the session | `session_expired` while the owner holds no session. Once a delayed copy of `open` opened the session again, `ack_mismatch` or `seq_gap`: each opening has its own nonce, so the chains of two openings share no request. The client ends the session with the request possibly executed (rule 7.6.4). |
| Owner that stops | `shutdown`: the request never runs; a copy of the kept request still gets the kept response |
| Memory exhaustion by length fields | Lengths are checked against the bound before allocation |
| Slow sender | A time limit for each frame (`Limits.frame_timeout` in both SDKs, 30 s by default in the servers), and an optional limit for idle sessions |
| Lost framing on a byte stream | Magic check; the connection closes |
| Parser differences | Duplicate names, large integers, unpaired surrogates, and deep nesting are rejected in both languages |
| Owner that sends a stale response | The client checks `request` and `seq` |
| Two owners on one Zenoh key | Prevented by rule 9.2.5 and Zenoh access control; NCP does not detect it |
| A crash during a step | `owner_failure` or a closed connection: the client treats the step as possibly executed and ends the session |
| Result larger than the bound | `result_too_large` says that the step executed; the client can raise the bound for the next run |
| Lost stream messages | Reported as a gap with the count |
| Changed stream message, or one inserted with the expected `seq` | Broken chain: not accepted. A message inserted with a larger `seq` is accepted and reported as a gap; integrity against insertion rests on the binding's authentication (section 13) |

## 7. Test strategy

Every level runs in the gate, except the campaigns, which run before a release and after each change that can affect their results.

| Level | What it checks | How |
| --- | --- | --- |
| Unit | Each function of each SDK | Standard test runners |
| Conformance | Every requirement of the specification | Shared vectors in `conformance/`: frames, messages, authenticated frames, owner rules, client rules, streams, transcripts, contracts, and schemas. Both SDKs must give identical results. [`conformance/requirements.json`](../../conformance/requirements.json) maps each requirement line of the specification and of its profiles to the vectors, tests, model checks, and Lean claims that test it, and a check keeps the map complete. |
| Cross-language | Rust and Python together | Rust client with Python owner and the reverse, with attachments, over pipes, Unix domain sockets, and TCP |
| Model | Check specific faults in the software | The [bounded searches](../../model/README.md) check Python core (5,150,954 states), Lockstep (565,424 with one fault or 13,621,815 with two) and Rounds (1,862). The compiled Rust search covers 35,947 core states with up to three faults. Separate Rust checks cover eight Lockstep assertions and eight Rounds examples. |
| Proof | Relate protocol decisions to their stated assumptions | The [48 protocol claims and six further results](../../formal/README.md) concern models. They use only `propext`, `Classical.choice` and `Quot.sound` among axioms. The fresh checker replays `AllProofs`. Each of 51 selected model changes affects its target proof. Rule 5.7 still requires evidence before retaining a history after restart. |
| Fuzz | Decoders and message checks under arbitrary input | Differential: `conformance/fuzz.py` sends random, edited, and damaged frames with valid digests, structured array references, and messages with changed members, to both implementations, with bounds around each frame's length. Acceptance, messages, identities, array bytes, and the request, response, and stream forms must be equal, and no implementation may crash. |
| Modular composition | The ecosystem as a set of optional modules | [`python/tests/test_composition.py`](../../python/tests/test_composition.py), in the gate: a host with stand-in neural, body, monitor, and recorder modules, each its own process, in every subset of the optional monitor and recorder, without a fault and with a kill, a stall, or a raising handler in each module present (40 runs of 40 steps). A fault in the neural module or the body ends the run at its step, executed `unknown`; a fault in an optional module never stops the loop; every transcript verifies with the NCP verifier, except the unanswered request of a killed or stalled module; two runs with the same seed give the same message bodies, and optional modules change none of the loop's bodies. Prisoma verifies transcripts once it uses NCP 2 |
| Faults | Behavior under real faults | Bit flips, truncation, repeated frames, killed processes, stalls, oversized frames, raising handlers, and Zenoh loss/delay/replay/two-faults. On December 2026 SDKs (`c07127c` and `93fa84a`): [protocol 10](../../benchmarks/fault-campaign/README.md#results-of-protocols-10-and-11) (4,560 Unix/TCP trials, E1–E8), [protocol 11](../../benchmarks/fault-campaign/README.md#results-of-protocols-10-and-11) (960 Zenoh trials, E1–E4, Z1–Z2), and [protocol 12](../../benchmarks/fault-campaign/README.md#protocol-12-pipes-and-bounded-soaks-on-the-december-2026-sdks) (4,170 pipe trials + 9 bounded soaks totaling 6.6M calls, E1–E9). Zero wrong results, zero steps run twice, and zero false verdicts |
| Soak | Resources over long runs | Memory and open descriptors over 10^6 calls. Protocol 3: nine soaks of 200,000 to 1,000,000 calls, memory growth at most 0.69 %, constant descriptors |
| Performance | The targets in section 8 | Preregistered protocols, three shuffled blocks |
| Consumers | Each project's own gates | CI of CREBAIN, Galadriel, Prisoma, Haldir |

## 8. Performance targets and comparisons

Targets for NCP 2 on the same computer as section 3, tested by preregistered protocols:

| Measure | NCP 1.0.1 | NCP 2 target | NCP 2 measured |
| --- | --- | --- | --- |
| Rust client and Rust echo owner, one call (0 spikes/call) | 35.6 µs | ≤ 15 µs | 9.7 µs in [protocol 6](../../benchmarks/comparison/README.md#results-of-protocol-6) (`c07127c`, p99 13.8 µs); earlier 9.1 µs (protocol 1), 9.0 µs (protocol 2), 11.0 µs (protocol 3) |
| Python client and Python echo owner, one call (0 spikes/call) | 466 µs | ≤ 150 µs | 34.5 µs in [protocol 6](../../benchmarks/comparison/README.md#results-of-protocol-6) (`c07127c`, p99 45.8 µs); earlier 38.6 µs (protocol 1), 38.8 µs (protocol 2), 65.6 µs (protocol 3) |
| NEST coupling, cost per exchange, Rust host | 0.23–0.29 ms | ≤ 0.10 ms | 0.030 ms, the median of six configurations at Δ = 1 ms ([NEST protocol 6](../../benchmarks/nest-campaign/README.md#in-short-protocol-6-and-content-protocol-5-december-2026-sdks), `93fa84a`, 774/774 runs, G2). Measured inside the processes, an exchange adds 23.3 to 34.0 µs (Rust) and 46.9 to 66.5 µs (Python), against 216.2 to 245.0 µs and 487.1 to 521.3 µs for NCP 1.0.1 (G6) |
| Spike payloads (D4 of the NEST campaign) | 0.4–1.4 ms, and failure above 64 KiB | ≤ 0.15 ms, no failure | No failure: NCP 2 carried every step, also with 10,000 neurons at 5 ms, and both hosts received exact bit-for-bit spikes and membrane potentials across all 216 trials of [content protocol 5](../../benchmarks/nest-campaign/README.md#results-of-content-protocol-5) (`c07127c`: 66.17M spikes, 5.07M off-grid, 172.71M float64 Vm samples). Measured inside the processes (December 2026 protocol 6, G7), an exchange adds 39.1 to 130.7 µs (Rust) and 70.8 to 170.7 µs (Python). Without NEST (protocol 6), 1,788 spikes per call (21 KiB) take 33.0 µs (Rust) and 76.3 µs (Python) |

In comparison protocol 1, all five preregistered hypotheses held: NCP 2 was 4.2 to 165 times faster than NCP 1.0.1, added 4.6 µs to a raw pipe, and was faster than gRPC and Zenoh in Rust and than gRPC and HTTP/1.1 in Python up to 1,788 spikes per call (21 KiB). At 1 MiB per call (87,381 spikes per call), systems without an integrity check are faster by about the time of one SHA-256 digest.

Comparison protocol 2 repeated the benchmark on the power adapter under controlled conditions: H1 to H5 held again, and when gRPC, ZeroMQ, HTTP/1.1, and Zenoh made the same SHA-256 check of each message as NCP 2, the fastest NCP 2 arm was faster than all of them in both languages at every payload size, 1 MiB included ([results](../../benchmarks/comparison/README.md#results-of-protocol-2)).

Comparison protocol 3 ran the same configurations with revision 7 ([results](../../benchmarks/comparison/README.md#results-of-protocol-3)), where revision 3's pure immutable state machines made Python 1.5x slower on small calls. Protocol 5 (`9df6b71`) recovered part of that cost (9.9 µs Rust, 52.4 µs Python), and the December 2026 hot-path optimization (`3d9e213` / `c07127c`) reduced Python function calls per exchange from 292 to 162 ([speed bisection run 3](../../benchmarks/comparison/speed-by-revision/README.md#third-run): 35.6 µs, 0.913 times the selected median or 0.909 times the full median of protocol 2). In [comparison protocol 6](../../benchmarks/comparison/README.md#results-of-protocol-6), small calls took **9.7 µs** (Rust) and **34.5 µs** (Python), and the ranking depends on the message size, transport and integrity checks. H5 and R1 failed in this comparison. Comparison protocol 4 measured request and response over shared memory with iceoryx2, both ends polling: about ten times faster than NCP 2 over a pipe up to 1,788 spikes per call, also with the same check ([results](../../benchmarks/comparison/README.md#results-of-protocol-4)).

[Multi-agent protocol 2](../../benchmarks/multi-agent/README.md#results-of-protocol-2-december-2026-sdks) (`93fa84a`, 390/390 runs, 0 disturbed) passed 13 of 14 hypotheses (`F1–F5`, `R1–R3`, `R5`, `R6`, and `M1–M3`, with `R4` missing by 0.01 at `N = 1` only). With `call_all`, one host finished a round over 256 owners in 1.03 ms (Rust, or 644.5 µs with 8-thread `split`) and 2.98 ms (Python). In rounds, 1 to 256 agents always agreed on world state regardless of arrival order, and Rust `Rounds` (`ncp::Rounds`) matched Python `Rounds` `final_state` bit for bit while running 2.09x to 4.00x faster (749.5 µs at 64 agents and 4.03 ms at 256 agents). An MPI owner with 1 to 8 ranks added at most 3.4 µs per call up to 1,788 spikes per call (21 KiB), with every checked spike exact.

In NEST protocol 5, NCP 2 met its in-process targets (G6, G7) and its median per-exchange target (G2). The two wall-time hypotheses failed in one configuration each (G1, G3). In those cases, NEST's own work varied between runs by more than one exchange, so whether coupling slows NEST's own work remains open.

Comparisons, with the same workloads, appear as figures in this repository:

- Exchange latency and throughput from 0 bytes to 1 MiB per call: NCP 2 (Rust, Python), NCP 1.0.1, gRPC (Rust and Python, the transport recommended by NRP-core), HTTP with JSON (NRP-core JSON engines), ZeroMQ request-reply, and Zenoh query-reply. A raw pipe echo gives the lower bound.
- NEST coupling: NCP 2, NCP 1.0.1, MUSIC, and a raw round trip after each interval across networks, sizes, thread counts, and intervals. Every pipe or socket coupling pays the raw round-trip floor, gRPC included. Because the comparison benchmark measures gRPC on the same payloads, a gRPC NEST owner would add comparable transport cost.
- Correct-content throughput: wall time of runs whose delivered spikes are exact. MUSIC is exact only with one NEST thread in this build. NCP 1.0.1 and NCP 2 are exact with any thread count (content protocols 1 to 5).
- Multi-agent scaling: 1 to 256 sessions with Rust and Python hosts ([multi-agent benchmark](../../benchmarks/multi-agent/README.md), parts F and R).
- MPI: rank-0 owner pattern with 1 to 8 MPI ranks on one computer (multi-agent benchmark, part M).
- Feature comparison of NCP 2, MUSIC, NRP-core, FMI 3 co-simulation, gRPC, ROS 2, and Zenoh: [NCP 2 compared with other tools](NCP-2-COMPARISON.md).

Every figure states the computer, software versions, load, and scope limits.

## 9. Migration

Each step leaves every project working.

1. NCP: reference SDKs (`python/`, `rust/`), conformance vectors, model checkers, transcript verifiers, and benchmarks alongside NCP 1 code.
2. Local users: CREBAIN native body, Galadriel adapter, Prisoma capture.
3. Former modular users: CREBAIN integrations, Prisoma Agent Bridge.
4. Optional Zenoh binding, then former wire-1.0 users: Galadriel's NCP crate, Prisoma's observer, CREBAIN's application, and Haldir (new lineage epoch for its NCP pin).
5. Engram's NEST application, in agreement with its owner.
6. Removal of NCP 1 families from NCP's main branch. Their final state stays reachable through the tag `ncp-1-archive`.
7. Release of NCP 2.0 after its gates and owner approval.

## 10. Risks

| Risk | Control |
| --- | --- |
| The migration touches every project | One project at a time, each with its own gates, and the old SDK stays available until the last user moves |
| Performance targets are not met | Targets are tested, not assumed; a miss is reported with its cause |
| Engram's owner is another agent | NCP 1.0.1 stays usable; the migration is offered, not forced |
| Haldir's lineage | Its NCP move needs an owner-signed epoch like epochs 20 and 21 |
| Hidden users of the TypeScript and C++ code | Checked before removal; a small NCP 2 implementation replaces them where needed |
| Misuse of the optional digest comparison | Off only by an explicit option; the documentation states the conditions; the transcript verifier always compares |

## 11. Coordination across sessions

NCP 2 makes each request of a session run at most once, with a known or possibly-executed outcome, and each session verifiable. Applications build coordination between sessions on these properties.
This section states the limits, what NCP gives, the patterns that work with NCP 2 as specified, and the profiles that are planned or deferred.

### 11.1 Limits that no protocol removes

- **Consensus.** No deterministic algorithm reaches agreement on an asynchronous network if one process can crash (Fischer, Lynch, and Paterson, 1985). Raft and Paxos are always safe and make progress only while the network behaves.
- **Atomic commit.** Two-phase commit is safe, but it blocks if the coordinator fails after the participants voted yes. Commit that does not block needs consensus (Gray and Lamport, 2006) or a bound on message delay.
- **Lossy links.** No finite exchange of messages gives two parties common knowledge of a decision (the two generals problem).
- **Physical actions.** A robot cannot undo a movement. For robots, an atomic action means a check of feasibility and a coordinated start, not a rollback.

### 11.2 What NCP gives

- **Retry-safe messages.** Each call executes at most once, and its outcome says whether it executed: yes, no, or unknown. After a failure, at most one call in each session is unknown.
- **Verifiable references.** Identities are SHA-256 digests of exact bytes. A message can name other messages by identity, and no message can name a message that was made after it.
- **Evidence.** Each session is one hash chain. The identity of the last response commits to every admitted exchange of the session (specification, section 7.7, property 8).
- **A vote step.** An owner checks a request (`validate`) before it executes it (`execute`). A declined request changes no state, its answer is kept, and it never executes.

### 11.3 Patterns with NCP 2 as specified

| Pattern | How |
| --- | --- |
| One host, many owners (1 → N) | One session for each owner. The SDKs send one request to each session and wait for all responses (`call_all`): every request goes out before the first response is read, so the owners work at the same time without a thread for each session. Sessions are independent: a failure ends only its own session. |
| Many clients, one owner (N → 1) | One owner process serves one session for each connection. The application decides how requests from different sessions combine. |
| Many to many (N → N) | Sessions for commands, streams for sensors and telemetry. Across computers, the Zenoh binding routes and discovers. |
| Order across sessions | An owner that serves many sessions executes their requests in an order that its application controls. For a replayable order, the application makes the order deterministic (rounds, section 11.4) instead of recording an arrival order. |
| Atomic action across owners | Two-phase commit in the application: `prepare` (validate and hold) to every owner, then `commit` or `abort`. NCP makes each message run at most once and each vote verifiable by its identity. The limits of section 11.1 apply. |
| Replicated owners | An external consensus service, such as etcd or openraft, chooses the active owner. NCP does not include consensus. |
| Clusters | Specification section 16. |

### 11.4 Planned and deferred profiles

| Profile | What it adds | Status and condition |
| --- | --- | --- |
| Rounds | An owner applies round k only when every agent sent it or a deadline passed, in a fixed order, and returns to each agent the identities of the requests that it applied. Multi-agent steps become deterministic and verifiable. | Specified in [`spec/NCP-2-ROUNDS.md`](../../spec/NCP-2-ROUNDS.md) and implemented in the Python SDK (`ncp.Rounds`, `ncp.RoundRecord`). In the multi-agent benchmark, a round took 2.6 ms with 64 agents and 16.6 ms with 256, 1.4 to 2.3 times the cost of applying requests on arrival, and the final state was the same in every run. A member without a request at the deadline is excluded from later rounds, so an agent that stops delays the others once. The record carries the request identities as one `u8` array, 32 bytes for each agent, because every agent receives the whole record and a JSON list of hexadecimal identities would need 67 bytes for each agent and the work of encoding them. Rust follows with its first consumer. |
| Zenoh binding | Routing, discovery, and lossy links for fleets (specification 9.2). | Implemented as optional packages for Python and Rust in [`bindings/zenoh`](../../bindings/zenoh/README.md), with TCP and TLS links only, mutual TLS, access control on both sides, one thread for each session, session expiry (rule 9.2.7), and the stop of rule 9.2.9; 120 [local measurements](../../benchmarks/zenoh-benchmark/README.md) at `c07127c`. |
| Lockstep | Each step names the tick that it advances to and the state that it answers; after a lost session, the `open` response of a new session tells the client whether its last step ran. | Specified in [`spec/NCP-2-LOCKSTEP.md`](../../spec/NCP-2-LOCKSTEP.md) and implemented in both SDKs (`Lockstep`, `LockstepClient`). It turns "possibly executed" into "ran" or "did not run" for an owner that keeps its state, without durable session state. |
| Two-phase actions | Operations `ncp.prepare`, `ncp.commit`, `ncp.abort`, and `ncp.status`, with a deadline and an optional start time. | Deferred until a consumer needs it. Needs a model check with crashes and losses first. |
| Causal references | A body member `ncp.refs` lists the identities that a message depends on; a verifier builds the happens-before graph across transcripts. | Deferred until a tool such as Prisoma needs the graph. Applications can put identities in their bodies today. |
| Session resume | A client continues a session after an owner restart; "unknown" becomes "executed" or "not executed". | Deferred. It needs durable session state before each response (one fsync per call) and an application that restores its own state, which NEST cannot do. For owners that keep their state, the lockstep profile gives the verdict without it. |

Specification section 15 reserves the `ncp.` names for these profiles.

## 12. Revision 3

A review in November 2026 questioned the rules of revisions 1 and 2 from first principles, and an exhaustive check of the SDKs found one more gap. Revision 3 of the specification makes these decisions. Each one changes behavior that a client or an owner can observe, so the consumers of NCP 2 move together with it ([migration plan](NCP-2-MIGRATION.md)).

| # | Finding | Decision | Check |
| --- | --- | --- | --- |
| 17 | A request that the application found invalid got `rejected`, and the owner kept nothing. A delayed copy of it could execute later, if the application then found it valid, although the client had been told that nothing ran. | A new outcome, `declined`: the owner admits the request, keeps the response, and never executes it (rule 7.3.12). `rejected` now means "not admitted", and a client that follows the rules sees it only for `open`. | Lean `DeclinedIsFinal`; model check, property 5; scenario vectors |
| 18 | An owner that restarted, or forgot a session, could open it again from a delayed copy of the `open` request and send byte-identical responses. A copy of a later step of the old opening could then execute again. | Each opening draws a nonce of at least 128 random bits and sends it in its `open` response (section 7.1), so the chains of two openings share no request after `open`. | Lean `OpeningsDisjoint`, with the nonces of assumption A4 as its hypothesis; model check with restarts, property 1; the mutants `constant_nonce` of the Lean model, the oracle traces, and the model check |
| 19 | After such a reopening, a call of the old opening gets `ack_mismatch` or `seq_gap`, although an earlier copy of it may have executed before the loss. Revision 2 told the client that nothing ran. The exhaustive model check of the SDKs found this case in its first run. | Rule 7.6.4: a rejection of a request other than `open` ends the session, and the request is possibly executed. | Lean `RejectedOnlyForOpen`; model check, properties 6 and 7, and the mutant `client_trusts_rejected_call`; client vectors |
| 20 | Without a session, a request with `seq` greater than 0 got `not_open` on byte streams but `session_expired` on Zenoh. | `session_expired`, possibly executed, on every binding (rule 7.3.3). | Scenario vectors; oracle traces |
| 21 | An owner could not stop without leaving its clients unsure. | `shutdown`: a stopping owner answers `ended` with `shutdown` and never admits the request; a copy of the kept request still gets the kept response. Byte streams send a shutdown response that names no request (rules 9.1.9 and 9.2.9). | Lean `NothingAfterStop` and `ShutdownIsFinal`; Zenoh tests of both bindings |
| 22 | Frames were checked but not authenticated. | Optional HMAC-SHA-256 with a key of at least 32 bytes in place of the digest (section 13.2). | Authenticated-frame vectors; session tests |
| 23 | A transcript could lose a rejected frame, a time, or a direction without a trace, because the session chain commits only to admitted exchanges. | Transcript version 2: a header, a chain value for each record, and an end record; with a key, a keyed chain (section 10). | Transcript vectors |
| 24 | A contract named its operations but did not describe their bodies. | Schemas in a closed subset of JSON Schema (section 11.1); the owner declines a body that does not match before it calls the application. | Contract and schema vectors |
| 25 | Profiles had no way to agree on optional behavior. | `features` in `open`; the owner returns the features that it enabled. The lockstep profile uses it. | Session tests |
| 26 | Each SDK mixed the rules with input and output. | Pure state machines: the owner's `step` and the client's `request`, `receive`, `time_out`, and `closed`. The blocking drivers, the Zenoh servers, the model check, and the vectors drive the same functions. | Model check; vectors |
| 27 | The Zenoh servers handled the queries of all sessions on one thread, so the rounds profile could not use them. | One thread for each session (rule 9.2.8), and a stop as rule 9.2.9 says. | Zenoh tests of both bindings |

The decisions keep the frame format of revisions 1 and 2. They change the messages: the `open` response carries a nonce, and responses can have the outcome `declined`.

## 13. Revision 4

An advisory review of revision 3 by a language model (read-only and not certification evidence) found thirteen issues, two of them critical. Revision 4 records these decisions. The frame format stays unchanged. Decisions marked "wire" change what a revision-3 peer sees ([migration plan](NCP-2-MIGRATION.md), section 7).

| # | Finding | Decision | Check |
| --- | --- | --- | --- |
| 28 | The responses that name no request, `bad_frame` and `shutdown`, were constant. Under a shared key, a party on the path could replay one from another connection, and the client concluded "not executed" for a request that had executed. Clients on Zenoh accepted such responses, and a nameless `result_too_large` meant "executed". | Wire: the body of a response that names no request names the owner's session and the identity of its kept response (section 6.2). A client concludes "not executed" only when both match its session and its `ack`, and "possibly executed" otherwise; on Zenoh it ignores such responses (rule 7.6.2). | Client vectors; `model/simulate.py` with replayed responses and the mutant `client_trusts_unbound_nameless` |
| 29 | Lockstep profile: a delayed step of an old session could execute after a recovery had read the tick before it, so "did not run" became false. A step whose application failed did not advance the tick, although the application could have changed its state. | Wire, profile revision 2: an `open` with the feature takes over the ticks, and the owner declines the steps of earlier sessions; the tick names the request that produced it, and "ran" needs that request; a step counts as executed once the application runs. | SDK tests: a delayed copy after the recovery, a failing step, a takeover that waits for a step |
| 30 | Rule 9.2.9 read as "`shutdown` for every other request". | Rules 7.3.1 to 7.3.9 still apply; `shutdown` only where the owner would admit. | Zenoh stop tests |
| 31 | The Zenoh servers decoded `open` without the key, read the JSON region before the digest, answered without the key, and checked frames of unknown sessions against the largest bound. | Rule 9.2.10: a server checks each frame, with its key, before it reads the message; frames of sessions that it does not hold have the handshake bound; its own responses carry the key. Both servers take a key. | Keyed Zenoh tests in both languages |
| 32 | Section 10.3 left verification open: two different `ok` responses to one request verified as a repeat; a verifier given a key accepted a transcript without one; an owner's transcript with a correct rejection failed; `d` was undefined for a record that is not a frame. | Section 10.3 states each check; both verifiers follow it. | Six transcript vectors |
| 33 | One column of table 7.5 mixed what the owner knows with the client's verdict. | Two columns, and two fields in `spec/ncp2-rules.json`; the rules check compares both. | `scripts/check_ncp2_rules.py` |
| 34 | `wrong_protocol` was nearly unreachable: a request of a later version with other members was a bad frame. | Wire: a request whose `ncp` is another integer, with a valid `session` and `seq`, gets `wrong_protocol` whatever its other members (section 6.1). | Message and scenario vectors |
| 35 | Array shapes had no limit on their dimensions, and the SDKs computed the number of elements differently when it overflowed. | Wire: at most 32 dimensions; 0 elements when a dimension is 0; otherwise the exact product (section 5). | Frame vectors |
| 36 | The stream rules did not state their order, conflicted after the end, required state for every stream, and were silent about replay. | Section 8 in the order of the SDKs, bounded state allowed, replay under a key stated. | Stream vectors, unchanged |
| 37 | Some claims went beyond their evidence. | Rule 7.6.4 and property 6 also name another writer; the proof row of section 7 and `ShutdownIsFinal` state their scope; neither proofs nor model checks model client crashes; section 14 lists no profile vectors; the rounds profile's "anyone can check" holds only without keys. | Text |
| 38 | A client of revision 3 could not tell an owner of revision 2. | Rule 7.1.5: a client MUST check the `open` response, nonce included. | Client vector without a nonce |
| 39 | Assumption A4 and the `open` rules left gaps. | Nonces from a cryptographically secure generator, no restore of an opening, an `open` that is safe to repeat (rule 7.1.8), a new session identifier for a corrected `open`, and a session that belongs to its connection (rule 9.1.1). | Text |
| 40 | Smaller gaps. | No expiry with a request in progress (rule 9.2.7); comparison of authentication codes in constant time (section 13.2); a Python TLS client needs the server's name (section 13.3); the limits of section 12 complete and checked against the data; the JSON limit first in rule 7.3.12. | `scripts/check_ncp2_rules.py`; session tests |

The review confirmed these areas: owner rule order across spec, Python SDK, and Lean, at-most-once admission for `seq > 0` under A3 and A4, truthful verdicts with honest endpoints on both bindings, unknown codes, Lean claim scopes, `spec/ncp2-rules.json` parity with table 7.5, model checking, Zenoh expiry, byte-stream bounds, keyed named responses, and the rounds profile.

## 14. Revision 5

An advisory review of revision 4 by a language model (read-only and not certification evidence) found zero defects in the core exchange (sections 3 to 7). It found one lockstep defect that could make a verdict false and one conflict between contract schemas and profiles. Revision 5 records these decisions. The frame format and exchange stay unchanged. [Migration plan](NCP-2-MIGRATION.md), section 8, lists what changes for a revision-4 program.

| # | Finding | Decision | Check |
| --- | --- | --- | --- |
| 41 | Lockstep profile: both SDKs named the holder by the session identifier. A copy of an earlier `open`, replayed on another connection, or a recovery that used the same session identifier on another connection, gave an earlier opening the ticks again; its delayed step then ran after the recovery had said that it did not run and never would. | Profile revision 3: the holder is an opening, not a session identifier (rule 3.3). The owner gives the application the nonce of the opening at `open` and with each request. A copy of `open` still takes the ticks; the profile states that this costs liveness, not truth. | SDK tests in both languages: a replayed `open` and a recovery with the same session identifier, each with a delayed step; both fail on the code of revision 4 |
| 42 | A contract schema with `additionalProperties: false` declined every lockstep step, because the profile's member `ncp.tick` was not in `properties`. A client that checks results against a closed `result` schema refused the results. | Wire: `additionalProperties` does not apply to members whose names start with `ncp.`; NCP or the profile that defines a member checks it (section 11.1). `properties` and `required` still apply to such members. | Five schema vectors; SDK tests with a closed request schema under the lockstep profile |
| 43 | `conformance/vectors.json` said revision 3 for the vectors of revision 4, and nothing compared the revisions. | `spec/ncp2-rules.json` names the revision; the rules check compares it with the status line of the specification and with the vectors. | `scripts/check_ncp2_rules.py` |
| 44 | When the Rust SDK could not read `/dev/urandom`, and on every system without it, such as Windows, it derived nonces and session identifiers from the process's hash keys, a counter, and the time, without an error. Rule 7.1.5 requires a cryptographically secure generator. | The Rust SDK takes them from the generator of the operating system through `getrandom` 0.3.4 on every platform. If that generator fails, it panics: it opens no session rather than use a weaker source. | No fallback code remains; session tests |

The review also proposed larger work outside revision 5: lockstep takeover by an in-session request so replayed `open` frames take nothing, machine-readable decline reasons, a sensor/advisory stream profile, a command authority profile, and Zenoh fault campaigns. Section 8 of the [migration plan](NCP-2-MIGRATION.md) orders those items.

## 15. Revision 6

A second advisory consult (read-only and not certification evidence) checked the revision-5 fix with probes and a prototype model check. It found that recovery in lockstep revision 3 could still emit a false "did not run" verdict. On Zenoh, reusing a session identifier reached the old opening and read its kept `open` response. A pre-opened client read an old report, and a restart to the same tick with another state gave "did not run". A replayed or rejected `open` also took the ticks from the live client. All of these came from taking over during `open`, which rule 7.1.8 allows to repeat. Revision 6 moves takeover into an explicit request. [Migration plan](NCP-2-MIGRATION.md), section 9, lists what changes for revision-5 programs.

A third advisory review (also read-only) checked the revision-6 draft with SDK probes and a two-fault model check (9,262,193 worlds with all properties holding, advisory and not gate evidence). It found zero defects in the exchange rules. It found the edge defects closed by rows 52 to 58 and prose that went beyond its checks. The guide now states the restart boundary explicitly, and the model README states what the search excludes.

| # | Finding | Decision | Check |
| --- | --- | --- | --- |
| 45 | The lockstep takeover happened at `open`, which is not at most once. | Wire, profile revision 4: `open` only reports the clock; the feature operation `ncp.lockstep.take`, admitted in one opening at most once, takes the ticks and returns the final clock. Rule 7.1.8: a profile MUST NOT let the acceptance of `open` change state that outlives the session. | `model/lockstep.py`, property S5 and the mutant `takeover_in_open`; SDK tests of a copy of `open`, of a copy of a take, and of a monitor that reads the clock |
| 46 | A profile needs requests that the application's contract does not list. | Wire: a feature operation `F.N` of an enabled feature `F` that starts with `ncp.` goes to the profile, and the contract and its schemas do not apply to it; in every other session it is `declined` with `unknown_op`, as before (section 15, rule 3, and rule 7.3.12). A profile can add members whose names start with `ncp.` to the body of a `declined` response. | Owner vectors; SDK tests |
| 47 | A late take of an abandoned session could take the ticks from a newer holder. | Profile: a term counts the takes. A take names the term that it knows and is declined, with the owner's term in the body, if the term moved. A step that the holder check declines also names the term. | `model/lockstep.py`, property L1 and the mutants `take_without_term` and `take_keeps_term`; SDK tests |
| 48 | "Did not run" compared only the tick, and the verdict came from a report that could be older than the clock. | Profile: the verdict comes from the response of the take; "did not run" needs the whole clock that the client knew: the tick, the state digest, and the request that produced the tick. Recovery uses a new session identifier (rule 7.1.1). | Properties S1 and S6 and the mutants `verdict_from_open_report`, `verdict_ignores_request`, and `verdict_ignores_state`; SDK tests of a restart to another state and of a pre-opened client |
| 49 | The profile had no model check. | `model/lockstep.py` drives the owner and client of the Python SDK through every reachable state of one stepping client, with copies, loss, expiry, restarts, and a second client, in two shapes and with reused session identifiers. The gate runs it with one fault and its self-test of thirteen known defects. | `scripts/check_ncp2.sh` |
| 50 | The Rust SDK could not restore a saved clock. | `Lockstep::restored`, as the Python SDK's `Lockstep(tick=..., state=..., request=...)`; both also restore the term (profile, rule 5.7), and neither lets a take raise the largest term. | Session tests in both SDKs |
| 51 | No text said whom a key identifies. NCP 1 bound each payload to the transport's principal; NCP 2 reports no peer to the application. | Section 13.2: a key names a group of programs, so use one key for each pair of programs whose frames must be told apart; an application that needs its peer's identity takes it from the binding or from a signed token in its contract. | Text |
| 52 | The Rust lockstep client returned `Error::Usage`, whose `executed()` is No, after a step or a take that ran with a malformed `ok`, and after a recovery without a verdict. | Both SDKs: a malformed `ok` to a step or a take ends the session with `local.protocol` and the request executed; a recovery without a verdict returns Unknown and goes on from the clock of the take; after three takes whose term moved, the last `declined` is returned. | `the_client_checks_the_term_of_the_take`, `the_client_checks_the_tick_and_the_request_of_a_step`, `a_client_stops_after_three_takes_whose_term_moved`, and the recovery tests, in both SDKs |
| 53 | A take named the term of the `open` response, not the term that the owner told last (profile, rule 4.1). | Both SDKs: `LockstepClient` keeps the term from takes and declined steps, and `take()` takes the ticks again in the same session with it (rules 4.1 and 6.4). | `a_take_names_the_last_term_that_the_owner_told` in both SDKs |
| 54 | At the largest term, a declined take carried a body that rule 6.2 reads as "another take ran". Ticks above 2^53 − 1 were accepted, and at the largest tick no step could be sent. | Profile rules 5.2 and 5.4: an owner at the largest term declines a take without `ncp.lockstep`, and an owner at the largest tick declines every step. Both SDKs bound the restored tick and refuse to step past the largest tick. | `no_take_raises_the_largest_term` and `no_step_follows_the_largest_tick` in both SDKs |
| 55 | The state digest started as `null`, so a restart without a clock to another world at tick 0 gave "did not run". | Profile rule 5.7: an owner that restores no clock starts with the application's digest of its initial state, and both SDKs read it from the application. Rule 5.6: other operations do not change the state that the digest describes. | `model/lockstep.py`, restarts to an earlier saved clock; SDK tests that read the clock at tick 0 |
| 56 | Owner responses with data of the handler had no bound: the `ncp.` members of a `declined` body, and the feature parameters of an `open` response. Too large members made the owner blame the client's frame, or keep a response that no client could read. | Rule 7.3.12: the owner leaves out members that do not fit the session bound or cannot be encoded. Rule 7.1.5: the `open` response MUST fit 65,536 bytes; otherwise the owner refuses the session and tells the application. | `profile_members_that_cannot_be_encoded_leave_the_detail` and `features_that_cannot_be_sent_refuse_the_open` in both SDKs |
| 57 | The lockstep check had gaps: it checked progress only where no fault could follow, so progress never fired; it did not explore restarts to an earlier saved clock; and no mutant made S3 or S4 fire. | `model/lockstep.py` checks progress where only faults remain, explores restarts to every earlier saved clock with the meaning of "did not run" that profile section 7 gives, and tags each response with the opening that sent it. Three new mutants, twelve in all, make each property fire. | `model/lockstep.py --self-test` |
| 58 | The requirements map covered only the specification, and some client MUSTs of the lockstep profile had no test. | `conformance/requirements.json` maps every normative line of both profiles, and its check requires each one. | `scripts/check_ncp2_requirements.py` |
| 59 | A verification of rows 52 to 58 found that a take or a step whose `ok` response lacked a member of the clock raised `KeyError` in Python after the request ran, and was accepted in Rust; that `LockstepClient.take()` kept a stale term after three declined takes; and that the lockstep check excused a recovery without a verdict after any step of another client or any restart, so a client that gave no verdict where one was possible passed it. | Both SDKs: a missing member ends the session with `local.protocol` and the request executed; `take()` keeps the term that a decline names; a recovery whose take is declined ends that session. The check's excuse for S4 is exact: the take found neither the state that the client knew nor that state after its step. | `a_response_without_a_member_of_the_clock_ends_the_session`, `a_take_that_fails_keeps_the_term_that_the_owner_told`, and the recovery test, in both SDKs; the mutant `verdict_needs_own_request` |
| 60 | The Python owner sent array attachments in feature parameters and in the `ncp.` members of a `declined` body, which the Rust owner cannot; an `open` that granted an array escaped as an error. `Lockstep::new` in Rust accepted a state digest of the wrong length as `null`. | Both owners keep only plain JSON there, and an `open` whose parameters are not plain JSON is refused. `Lockstep::new` refuses a digest of the wrong length, as the Python constructor does. | `profile_members_that_cannot_be_encoded_leave_the_detail`, `features_that_cannot_be_sent_refuse_the_open`, `an_application_digest_of_the_wrong_length_is_refused` |

The consult also drew three figures that revision 6 adds to the guide: the verdict map, the owner's checks in order, and lockstep recovery.

## 16. Revision 7

An advisory design review of revision 6 (16 November 2026, read-only and not certification evidence, [`reviews/ncp2-advisory/`](../../reviews/ncp2-advisory/README.md)) found zero defects in the exchange. It found one lockstep defect that could emit a false verdict after restoring an earlier clock, plus text needed before a freeze. Revision 7 closes those items. Freeze scope stays an owner decision ([release record](../release/NCP-2.0.0.md)). [Migration plan](NCP-2-MIGRATION.md), section 10, lists what changes for revision-6 programs.

| # | Finding | Decision | Check |
| --- | --- | --- | --- |
| 61 | After a restore to an earlier saved clock, a recovery said "did not run" for a step that ran, with an effect outside the state, so that the client could run it twice. The profile allowed it: the verdict described the owner's current state. | Lockstep revision 5: the clock has a history identity, which the owner draws when it starts and keeps across a restart only with a saved clock after which no step started. "Did not run" needs the whole clock, the history included; any other restore gives no verdict. "Ran" is unchanged. | `model/lockstep.py`: S1 is strict across restores, restarts keep or draw the history, and the mutants `judge_ignores_history` and `restore_keeps_history`; SDK tests of a restore to an earlier clock and of a restart that keeps or draws the history |
| 62 | `declined` had two codes. Lockstep used `body_invalid` for four refusals by state, and told the next tick only in `detail`, which a client must not read; rounds used `body_invalid` for eight causes. | Wire: the code `conflict` (the body is valid, the owner's current state does not permit the request) next to `body_invalid` (no state accepts the body), and the member `ncp.reason` with a reason that programs act on, in the format of an operation name. Reasons that start with `ncp.` belong to the specification and its profiles and are registered in `spec/ncp2-rules.json`; an operation of a contract can list its application's reasons in `ncp.reasons`, and the owner then gives no other. A reason never changes a verdict. A refused `open` can name a reason too. | Owner and client vectors; the Lean model with `Code.conflict`, whose proofs hold unchanged; the oracle traces; `model/simulate.py` with an application whose verdict depends on its state, and the mutant `owner_conflict_not_kept`, which property 5 catches; SDK tests of listed and unlisted reasons |
| 63 | A client could tell the revision of a profile only by its members. | Section 17, rule 1: a client lists the revisions of a profile that it speaks in `rev`, and the owner names the one that it enables. Lockstep is revision 5, rounds revision 3. | SDK tests of the parameters and of a report of another revision |
| 64 | Every opening could take the ticks, so a monitor with a defect could take them from the stepping client. | Lockstep rule 3.5: readers. `Lockstep.reader()` serves the clock to openings that may only read it, by their service; their report says `"take": false`, and their takes and steps are declined with `ncp.lockstep.reader`. The review also named a reader by the peer of the binding; the SDKs give the application no peer yet, so that stays open. | SDK tests in both languages |
| 65 | The rounds profile had no feature, no revision, no reasons, and no restart rule. | Rounds revision 3: the feature `ncp.rounds` with its revision, a report of the last closed round and a history identity, an order of checks with codes, reasons, and facts, and a restart rule. The review's table gave an unknown member `conflict`; it gets `body_invalid`, because no state of the running owner accepts it, and a binding to another member or session gets its own reason, `ncp.rounds.bound`. The review's outline of a redesign, which it named revision 3 (a join with the verdict on a lost request, a chained round identity, and a miss rule), becomes revision 4. | `python/tests/test_rounds.py` |
| 66 | The text was silent on what a forward-compatible receiver does with members that it does not know, on which key an address uses, and on how an incompatible Zenoh binding stays apart. After a tag, adding these would change what a conforming program may do. | Rules: a client ignores unknown members of a body whose outcome is not `ok` (6.2); a verifier ignores unknown members of the transcript header (10.1); one key for each address (13.2, rule 5); an incompatible later revision of the Zenoh binding takes another key prefix (9.2, rule 11); a profile names its state across sessions, its reasons, and what a verifier can check (17). | Client and transcript vectors with unknown members; the key prefix tests of both Zenoh bindings |
| 67 | Revisions 2 to 6 all carried the version `2.0.0`, so an `open` response or a transcript could not say which rules made it. | The packages carry the release candidate of the revision, `2.0.0rc7` in Python and `2.0.0-rc.7` in Rust, and so do the implementation strings. The tagged commit says `2.0.0`. | `test_implementation_names_the_package_version`; the version check of `scripts/build_ncp2_release.py` |

Supported platforms of the candidate: Linux and macOS, on which both gates run. Windows is not tested.

## 17. December 2026 hardening and optimization review

An adversarial advisory review on 14 December 2026 (read-only and not certification evidence, [`reviews/2026-12-14-astra-protocol-review.md`](reviews/2026-12-14-astra-protocol-review.md)) evaluated the core exchange, profiles, bindings, SDKs, formal proofs, and competitive position. It found no protocol-fatal flaw in the core exchange. It reproduced concrete SDK and verifier bugs, flagged overstated prose claims, and listed missing evidence gates.

An independent review rejected proposals that would weaken load-bearing core invariants. Single-slot `O(1)` idempotency and strict one-in-flight stop-and-wait stay deliberate invariants for linear hash-chain commitment and formal tractability. The transcript verifier fix was also tightened to require an observed arrival for each distinct `open` nonce.

| # | Finding | Decision | Check |
| --- | --- | --- | --- |
| 68 | Cross-SDK `open` parity bugs: Python accepted `"run": null` where Rust returned `body_invalid`, and Rust returned `body_invalid` instead of `bound_unacceptable` for negative integer `bound`. | Both SDKs reject explicit `"run": null` and `"features": null` with `body_invalid` and reject out-of-range integers (including negatives) for `bound` with `bound_unacceptable`. | Shared owner vectors; expanded randomized `model/conformance.py` generator |
| 69 | Clients did not verify `application`, `contract`, non-empty `implementation`, or that enabled `features` were requested in an `open` response (rule 7.1.5). | Both Python and Rust clients validate every required `open` response field and check that every returned feature was requested with an object value, with zero hot-path call overhead. | Shared client negative vectors; SDK session tests |
| 70 | Both offline transcript verifiers rejected legitimate re-openings with distinct nonces (rule 7.1.8), missed post-terminal client requests, and allowed a second pending request to mask an earlier unanswered request (section 10.3). | Both verifiers track `open` arrival counts alongside nonces (`open_arrivals[req_id]` prevents an owner from emitting two nonces for one `open` arrival), flag requests sent after session termination, track all pending requests per session, and require zero problems for `complete`. | Five new transcript vectors in `conformance/generate.py`; Python and Rust verifier tests |
| 71 | Zenoh servers did not call `owner.finish` immediately on `close` (leaving live handler state such as `Rounds` slots occupied until expiry), and hardcoded a 10 s Zenoh query timeout that aborted valid longer channel timeouts. | Both Zenoh bindings invoke `owner.finish` immediately when `owner.ended` becomes true (before replying, while preserving the cached `close` reply for retransmissions) and scale the Zenoh query timeout to `max(10 s, channel timeout)`. | `RoundsAndTimeoutRoutingTests` (Python) and `close_invokes_handler_close_immediately_while_retaining_close_reply` (Rust) |
| 72 | The rounds profile lacked an exhaustive model check, and `RoundRecord.of` did not enforce unique non-empty names or disjoint active/missing sets. | Added exhaustive model checker `model/rounds.py` (invariants `R1` to `R9`, 1,862 reachable worlds and 3,603 transitions up to two faults, 12 of 12 injected mutants caught) wired into `scripts/check_ncp2.sh`, and tightened `RoundRecord.of`. | `model/rounds.py` and `model/rounds.py --self-test` in `scripts/check_ncp2.sh` |
| 73 | Revision 3's Python small-call latency regression remained only partly recovered (`54.9 µs` vs pre-rev-1 `39.0 µs` in bisection). | Added zero-semantics-change fast paths in Python (`frame.py`, `messages.py`, `contract.py`, `owner.py`, `client.py`): pre-built plain JSON codecs, single-pass `_encode_with_digest`, fast `bytes` decoding, precomputed schema tables, and context-aware `known_*` checks. Python calls per exchange dropped from 292 (rev 7) / 248 (Nov opt) to **162** (`35.6 µs` in bisection run 3, `34.5 µs` in comparison protocol 6) while keeping pure immutable state machines. | 200,000 differential fuzz frames (`0` diffs vs Rust), `model/simulate.py`, `model/lockstep.py`, speed bisection run 3, comparison protocol 6 |
| 74 | Prose in sections 1 and 7.7.1 could be read as durable exactly-once execution rather than opening-scoped admission for `seq > 0` where "executed" means execution began; `spec/NCP-2-ROUNDS.md` did not explicitly call out `32 * n^2` digest scaling or mixed-bound agreement limits. | Narrowed specification prose and competitive positioning (`NCP-2-COMPARISON.md`) to exact proven boundaries and documented deliberate trade-offs, core-vs-provisional maturity, and non-goals. | Specification, `conformance/requirements.json`, and `docs/design/NCP-2-COMPARISON.md` |


## 18. Revision 8

An acknowledgement links two messages. It does not serialize two threads and cannot record what a simulator did after a crash.
On 27 December we separated the following decisions. The [failure example](../NCP-2-EVIDENCE.md#the-result-can-fail-after-the-step-starts) explains why testing only successful frames missed an execution error.

### Start, retain or retire

There are three different events: reservation of a request, entry to execution and publication of an immutable response.
A concurrent duplicate must not enter during that interval. A handler can fail, return an invalid object or return a result that does not fit.
A failure after entry cannot become a decline. A usable terminal reply prevents a second start when a client repeats its request.
If the worker cannot keep even a terminal reply, abandon that opening. Never let another request see the old admission state.

One lock for the whole server would also serialize unrelated kernels. Instead, serialize each opening and let the application order writes to shared state.
For a shared simulation clock use one coordinator, not one world per connection. A separate monitor read may see the last published clock during a step. It cannot certify that the step has not started. A checkpoint must copy state and the matching clock between transitions. Reusing history also needs evidence about **all** intervening starts, including failed steps.

### Which bytes and which opening?

An array descriptor in one request is not its data. Another member can also use attachment zero for different bytes.
In a typed round, keep each request and its own attachments in member order. Refuse an incompatible body before reserving membership.
Release an ending member before the terminal response is visible. Keep the response, not the live binding, for a duplicate. A late cleanup belongs to that old opening only.

A recorder can observe two successful opens with one session identifier. Keep a current response for each chain. A repeated request arrival in an owner record needs an answer, while one matching response can satisfy all outstanding copies at the client. The recording does not reveal an underlying connection or who started an operation. The [Go witness](../../conformance/go/README.md) tests this distinction with interleavings, without using either SDK.

### Keep the optional mechanisms separate

The [module map](../NCP-2-MODULES.md) traces a whole tick, not only one request. The exchange cannot know which sources share a simulator or when the last recorder has delivered its complete interval. The application must declare those boundaries. The [package check](../../scripts/check_ncp2_modules.py) rejects an upward dependency from the owner to the scheduler. It also exercises a plain local call without optional bindings or an analysis package.

The [two-world export example](../../benchmarks/route-evidence/README.md) illustrates why analysis is a separate step. A second world already has a useful copy of one input. That changes the smallest extra field needed to interpret a partial export. The assumption would be wrong for a single-world simulation without that copy. Do not encode it in the general request format.

| Design choice | Reason | Counterexample to a stronger claim |
| --- | --- | --- |
| [Opening lease and checked calls](checked-calls.md) | Agree before application traffic. Compare time only on the owner. Bound waiting and active tickets together. | A driver can be descheduled after checking the clock. No finish-time guarantee follows. |
| [Ordered simulation routes](../../python/examples/topology.md) | One admission for a kernel with many outputs. Consume in plan order, not completion order. | Two aliases of a mutable kernel can hide a second writer. A failed world cannot roll another world back. |
| [Select one route before opening](../../bindings/iceoryx2/README.md) | Prefer an eligible local link or routed service without changing the negotiated integrity mode. | Switching after a timeout can resubmit a logical action. Fail over only after separate reconciliation. |
| [Extra operational claims](../../formal/COVERAGE.md) | Relate the staged owner and checkpoints to the earlier abstract transitions. | A total response function cannot demonstrate exception safety of a particular implementation. |

These additions leave the frame magic, protocol integer, code vocabulary and profile revisions alone. Earlier SDKs need not implement optional application agreements. Test mixed pairs and refuse unsupported work, rather than silently selecting another mode.
