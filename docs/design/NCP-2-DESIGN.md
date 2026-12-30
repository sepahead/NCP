# NCP 2 design record

See the [corrections and current checks](../NCP-2-EVIDENCE.md) before using a number from the earlier design studies.

The owner selected option B on 23 October 2026. Sections 12 to 18 record later corrections.
Earlier alternatives and measurements describe the builds named there, not a qualification of the latest SDKs.

The normative rules are in the [specification](../../spec/NCP-2.md). This record explains why.
The [revision 8 decisions](#18-revision-8) supersede earlier plans where the scope changed.
The advisory reviews that led to the decisions of sections 13 to 15 are kept in [`reviews/ncp2-advisory/`](../../reviews/ncp2-advisory/README.md), with their probes and prototypes.

## 1. The problem

A neural simulator advances one interval. A separate body simulator uses its result to advance a world.
If a process stops between those actions, repeating the neural step may change the experiment.
A transport acknowledgment cannot decide whether to repeat the step.

The [exchange assumptions](../../spec/NCP-2.md#77-properties) define the scope of the design:

1. Limit each positive-sequence wire request to one start. A new request can repeat an action.
2. Match a response to the right opening and request. Never turn missing evidence into a refusal.
3. Allow only one outstanding request per session. On a retrying link, keep the exact bytes for another attempt.
4. Bound a frame before allocating its payload. Give applications typed arrays for bulk data.
5. Use the same admission and verdict rules in Python and Rust. Delivery and timeout behavior depend on the binding.
6. Allow a recorder to check the order of local observations. A send attempt is not proof of delivery.
7. Measure both the cost of a call and the effect on the coupled simulation.

The core exchanges messages. Applications own units, timing windows, state transitions and authority over devices.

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

These choices concern the original design. The last column notes changes relevant to current users.

| # | Assumption | Question | Decision |
| --- | --- | --- | --- |
| 1 | Programs must run in separate processes. | Is in-process coupling enough? | Keep processes. They give separate languages, dependencies, lifecycles, and failures. Minimize the cost instead. |
| 2 | A call needs a separate acknowledgement round trip. | Can the acknowledgement travel with the next request? | Yes. The next request carries the identity of the last response. One round trip per call, and the session becomes a hash chain. The model check covers it (section 7). |
| 3 | Digests need a canonical encoding or a typed projection. | What must the digest identify? | The exact bytes that crossed the coupling. Hash the frame bytes. No canonical encoding, no value walk, and both languages hash in native code. |
| 4 | JSON numbers and base64 carry bulk data. | What is cheapest for arrays? | Binary attachments, aligned to 8 bytes, referenced from JSON as typed arrays. Receivers read them in place. |
| 5 | One fixed 64 KiB frame bound fits all. | Who knows the right bound? | The session. The client requests a bound at `open`; the owner can lower it; 64 MiB is the largest. |
| 6 | A separate buffer system is needed for bulk data. | Do larger frames and attachments cover the uses? | Yes for spikes, readouts, and camera images up to tens of megabytes. Remove the buffer system. Larger objects travel out of band with a digest in the message. |
| 7 | The protocol defines roles and data types. | Who owns them? | Applications define operations and units. The core handles `open`, `close` and `ncp.ping`. Negotiated features can define additional operations. |
| 8 | Remote use needs another protocol. | Can the exchange stay the same? | Yes. The specification defines byte streams and Zenoh. The optional [local adapter](../../bindings/iceoryx2/README.md) is a separate SDK component. |
| 9 | Zenoh is required. | When does routing help? | Keep Zenoh optional for discovery, queries and publication. Use a private pipe or socket when one local pair suffices. |
| 10 | Every use is a lockstep call. | What do readers of telemetry need? | Streams number and link publications. Subscribers can detect gaps, not a lost final message without a later observation. Applications define freshness. |
| 11 | A separate program must record sessions. | Can either endpoint record? | A local tap can write a transcript. An offline verifier checks recorded chains, not physical delivery. |
| 12 | The SDKs need many dependencies. | What is the minimum? | Python: standard library only. Rust: `serde`, `serde_json`, `sha2`, `socket2` for socket buffer sizes (decision 16), and `getrandom` for nonces (decision 44). Zenoh only in the optional binding. |
| 13 | A version number establishes compatibility. | Which identities must agree? | Wire `2` is distinct from a specification revision, SDK package, binding, contract and recording format. Check the actual [application pins](NCP-2-MIGRATION.md#current-consumer-inventory). |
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
| Shared memory for local frames | Initially deferred. The [optional iceoryx2 adapter](../../bindings/iceoryx2/README.md) now carries NCP frames between trusted local peers. Raw shared-memory timing is not its exchange cost. |
| A Rust accelerator for the Python SDK (a PyO3 module) | Measured warm: decoding a step request takes 4.4 µs, and encoding a 21.8 kB spike response 16.1 µs, of which 9.4 µs is the SHA-256 digest that a Rust codec also computes. A Rust codec could save about 10 to 12 µs of a NEST exchange that costs 30 to 150 µs: the codec time that is not hashing, and about 2 µs of hashing, because Rust's `sha2` is faster than the NEST environment's OpenSSL. Inside the NEST process the owner's code runs 1.6 times (counts) to 3.2 times (spikes) slower than without NEST; how much of that a Rust codec would remove is not measured ([profile](../../benchmarks/nest-campaign/profiling/README.md)). It would add a compiled extension to every Python installation. Reconsider when a profile on a target platform shows the Python codec as most of the coupling cost. |
| gRPC as the transport | Useful for typed RPC across languages. The comparison clients did not implement the NCP response chain. Applications can add equivalent rules. |
| ROS 2 as the live binding | Large runtime for every user. A later bridge can map NCP streams and commands to ROS 2 for robots that use it. Zenoh on the same network does not make NCP messages ROS 2 messages. |
| Removing Zenoh entirely | Leaves live fleets without discovery and fan-out. Kept as an option instead. |
| No digest | Removes the identities, the acknowledgement chain, and transcripts: the reasons for NCP. |
| A faster hash that is not SHA-256 (BLAKE3, xxHash) | Not in the Python standard library. SHA-256 has hardware support on ARMv8 and x86: 2968 MB/s with `sha2` 0.11 and 3464 MB/s with OpenSSL on the computer of section 3. |
| Hashing each frame while it arrives, to overlap the hash with the transfer | Measured: no gain on pipes (974 to 940 µs at 1 MiB, Rust at both ends). The receiver's copy and hash run in series either way. Only streaming at both ends would overlap the two hashes; that couples the owner to the binding and gains nothing below 64 KiB. |
| Consensus inside NCP | Existing implementations do it better (etcd, openraft), and it makes progress only under timing assumptions. NCP can carry their messages. |

## 6. Red-team review

| Attack or fault | Result |
| --- | --- |
| Valid request naming another session on a connection that holds one | `wrong_session` after the version check |
| Replay of an earlier request in the same session | `seq_stale`, or the kept response if it is the last one |
| Different request at the current retained sequence number | `seq_conflict`. A lower sequence gets `seq_stale`. |
| Acknowledgment that differs from the retained response identity | `ack_mismatch` for the next otherwise admissible request. A matching field is not independent proof of delivery. |
| Damaged frame | Digest mismatch: bad frame. A receiver that turned off the comparison on a local binding (specification, section 3, rule 5) does not detect it while the session runs; the transcript verifier does. |
| False content from a peer | An authenticated channel can identify a party. A faulty or dishonest authorized party can still report false data. Check semantics in the application. |
| Copy of a request of an earlier opening, after the owner restarted or forgot the session | `session_expired` while the owner holds no session. Once a delayed copy of `open` opened the session again, `ack_mismatch` or `seq_gap`: each opening has its own nonce, so the chains of two openings share no request. The client ends the session with the request possibly executed (rule 7.6.4). |
| Owner that stops | `shutdown`: the request never runs; a copy of the kept request still gets the kept response |
| Memory exhaustion by length fields | Lengths are checked against the bound before allocation |
| Slow sender | A time limit for each frame (`Limits.frame_timeout` in both SDKs, 30 s by default in the servers), and an optional limit for idle sessions |
| Lost framing on a byte stream | Magic check; the connection closes |
| Parser differences | Duplicate names, large integers, unpaired surrogates, and deep nesting are rejected in both languages |
| Owner that sends a stale response | The client checks `request` and `seq` |
| Two responders on one Zenoh service key | The deployment must enforce a single owner. NCP cannot enforce that condition across independent responders. |
| A crash during a step | `owner_failure` or a closed connection: the client treats the step as possibly executed and ends the session |
| Result larger than the frame or JSON bound | `result_too_large` establishes a start. Increasing the frame bound cannot raise the JSON limit or recover that result. |
| Lost stream messages | The next higher sequence can reveal a gap if the subscriber still has state. Loss at the end may remain invisible. |
| Wrong preceding identity on the next stream sequence | `broken_chain`. A jump can instead start a new segment with a gap. Authenticate the publisher and check freshness separately. |

## 7. Test strategy

The [core gate](../../scripts/check_ncp2.sh) runs implementation checks and replays stored evidence. It does not launch the full campaigns or every consumer.

| Level | What it checks | How |
| --- | --- | --- |
| Unit | Local SDK behavior | Rust and Python test suites, including optimized Python |
| Conformance | Rules, examples and uncovered premises | The [requirements map](../../conformance/requirements.json) links rules to vectors, tests and model results. An entry with a reason but no executable check is not a passed test. |
| Cross-language | Rust and Python together | Rust client with Python owner and the reverse, with attachments, over pipes, Unix domain sockets, and TCP |
| Model | Check specific faults in the software | The [bounded searches](../../model/README.md) check Python core (5,150,954 states), Lockstep (565,424 with one fault or 13,621,815 with two) and Rounds (1,862). The compiled Rust search covers 35,947 core states with up to three faults. Separate Rust checks cover eight Lockstep assertions and eight Rounds examples. |
| Proof | Selected model claims | Lean checks [48 protocol claims and six projections](../../formal/README.md), plus [20 operational claims](../../formal/COVERAGE.md). The application must establish the restart assumptions. |
| Fuzz | Decoders and message checks under arbitrary input | Differential: `conformance/fuzz.py` sends random, edited, and damaged frames with valid digests, structured array references, and messages with changed members, to both implementations, with bounds around each frame's length. Acceptance, messages, identities, array bytes, and the request, response, and stream forms must be equal, and no implementation may crash. |
| Modular composition | Optional monitor and recorder failures | The [composition test](../../python/tests/test_composition.py) runs 40 configurations with stand-ins. It distinguishes an unavailable optional module from a failed step. This is not a test of the full applications. |
| Faults | Behavior under real faults | Bit flips, truncation, repeated frames, killed processes, stalls, oversized frames, raising handlers, and Zenoh loss/delay/replay/two-faults. On December 2026 SDKs (`c07127c` and `93fa84a`): [protocol 10](../../benchmarks/fault-campaign/README.md#results-of-protocols-10-and-11) (4,560 Unix/TCP trials, E1–E8), [protocol 11](../../benchmarks/fault-campaign/README.md#results-of-protocols-10-and-11) (960 Zenoh trials, E1–E4, Z1–Z2), and [protocol 12](../../benchmarks/fault-campaign/README.md#protocol-12-pipes-and-bounded-soaks-on-the-december-2026-sdks) (4,170 pipe trials + 9 bounded soaks totaling 6.6M calls, E1–E9). Zero wrong results, zero steps run twice, and zero false verdicts |
| Soak | Resources over long runs | Memory and open descriptors over 10^6 calls. Protocol 3: nine soaks of 200,000 to 1,000,000 calls, memory growth at most 0.69 %, constant descriptors |
| Performance | Call latency and simulation overhead | See the schedules below. The speed diagnostic was exploratory. |
| Consumers | Selected application components | Check the [pinned source, actual runtime and each project gate](NCP-2-MIGRATION.md#current-consumer-inventory) separately. |

## 8. Performance targets and comparisons

The following benchmarks ran on one Apple M4 Max. They tested earlier builds, **not revision 8**.
The call targets and NEST targets use different measurements. See the [corrected percentiles](../NCP-2-EVIDENCE.md#e06-incorrect-published-percentiles) and [timing definitions](../NCP-2-EVIDENCE.md#e07-two-nest-timing-questions).

[Comparison protocol 6](../../benchmarks/comparison/README.md#results-of-protocol-6) at `c07127c` measured a round trip with the same language at each end.

<!-- timings-echo:begin -->
| Checked pipe, no spikes | Median target | Median | Median of block 99th percentiles |
| --- | ---: | ---: | ---: |
| Rust | ≤15 µs | 9.7 µs | 16.250 µs |
| Python | ≤150 µs | 34.5 µs | 64.084 µs |
<!-- timings-echo:end -->

The [NEST timing study](../../benchmarks/nest-campaign/results-6/summary.md) at `93fa84a` used a different reference for each comparison.

| Question | Target | Observed statistic |
| --- | ---: | --- |
| Rust, 1 ms NEST steps, no spike payload, six settings (`93fa84a`, G2) | ≤100 µs | Median of the six wall-time differences per exchange: 30 µs at the reported precision. |
| Rust with spikes, 10,000 cells, four threads, 5 ms steps (`93fa84a`, G3) | ≤150 µs | **Failed**. The median paired wall-time difference per exchange was 264.010 µs. |
| Rust with spikes, time outside owner work (`93fa84a`, G7) | ≤150 µs | The largest median was 130.730 µs. It does not replace G3. |

The call targets concern medians. They are not deadlines.
The [link and digest checks](NCP-2-COMPARISON.md#benchmark-summary-across-comparisons) changed the ranking.
R2 and R3 held for the matched links and checks. H5 and R1 failed. At 1,788 spikes, HTTP beat the Python pipe program in two blocks.
A raw pipe is a reference implementation, not a theoretical lower bound. We did not time a gRPC NEST owner in this comparison.

### What the earlier builds tell us

- [Comparison protocols 2 and 3](../NCP-2-EVIDENCE.md#e09-one-pipe-case-and-twelve-ratios) used different dates and power sources. The checked pipe ratios without spikes were 1.22 for Rust and 1.69 for Python.
  The Python median of twelve ratios was 1.50. It is not the cost of the revision 3 state machine.
- The [alternating diagnostic](../../benchmarks/comparison/speed-by-revision/README.md#third-run) located an increase between revisions 2 and 3.
  The third run counted 292 Python function calls per exchange for revision 7 and 162 at `3d9e213`.
  The latter median was 35.6 µs, or 0.909 times the early baseline with all runs included.
- [Shared memory protocol 4](../../benchmarks/comparison/README.md#results-of-protocol-4) timed raw polling with iceoryx2 0.10.0, not the current NCP adapter.
- [Multi-agent protocol 2](../../benchmarks/multi-agent/README.md#results-of-protocol-2-december-2026-sdks) used 1 to 256 sessions and 1 to 8 MPI ranks on one computer.
  Thirteen of fourteen criteria held. R4 missed at one agent. The [block ranges](../../benchmarks/multi-agent/results-2/summary.md) distinguish independent owners from a shared world.

### Check content before comparing execution time

In [content protocol 5](../../benchmarks/nest-campaign/README.md#results-of-content-protocol-5) at `c07127c`, each host matched the same 216 whole-run references.
The references contained 33,082,902 spikes and 86,356,800 voltage samples. In 5,071,542 spikes the offset bits differed from positive zero.
The earlier totals of 66.17 million spikes and 172.71 million samples counted the shared references twice.

A whole-run match cannot show when a controller could use an event.
[Content protocol 6](../../benchmarks/nest-campaign/step-replay/README.md) compared 691,200 reads per client in 576 trials.
The [separate MUSIC study](../../benchmarks/nest-campaign/music-threads/README.md) found a mismatch in 48 of 64 runs on one installation.
Do not generalize either result to untested models, mappings or thread counts.
The [RC8 checks](../NCP-2-NEST.md) cover precise spikes and electrical coupling at one and two native threads. They did not measure speed.

## 9. Migration

The original plan proposed removing legacy source after all migrations. NCP 1 left `main` on 26 December 2026, before that condition held.
Existing Git objects and tags `v0.8.0`, `sdk-v1.0.0` and `sdk-v1.0.1` preserve earlier source.
The [consumer inventory](NCP-2-MIGRATION.md#current-consumer-inventory) records the actual component revisions.

1. Keep historical, operational and simulation paths distinct. Check each dependency at build, launch and `open`.
2. Test new components against their own contracts. Never substitute a simulation for a command gate.
3. Repeat affected studies after an SDK change. Leave tagging and publication to the owner after all [release gates](../release/NCP-2.0.0.md#gates-for-the-tag) pass.

## 10. Risks

| Risk | Control |
| --- | --- |
| The migration touches several projects | Test each component at its exact pin. Keep older dependencies reproducible while they are needed. |
| A performance target is missed | Keep the failed criterion and the measurements. Report a cause only if the experiment isolates it. |
| Engram uses more than one interface | The standalone NEST service is distinct from the legacy backend and the extension host. |
| Haldir's lineage | Its NCP move needs an owner-signed epoch like epochs 20 and 21 |
| TypeScript and C++ consumers | This repository has no NCP 2 SDK for either language. Check the actual consumer and bridge before removing older dependencies. |
| Misuse of the optional digest comparison | Off only by an explicit option; the documentation states the conditions; the transcript verifier always compares |

## 11. Coordination across sessions

A session orders one exchange at a time. The core cannot order independent sessions against each other.

### 11.1 Limits that no protocol removes

- **Consensus.** In a fully asynchronous system with a possible crash, deterministic consensus cannot guarantee termination in all executions (Fischer, Lynch and Paterson, 1985).
  Practical algorithms need explicit failure and timing assumptions for progress.
- **Atomic commit.** A prepared participant can block if the coordinator fails. A different agreement protocol changes the failure model, not the need for one.
- **Lossy links.** A missing acknowledgment leaves its sender unsure what the peer received. Adding another acknowledgment moves the same problem.
- **Physical actions.** An external effect can outlive a session. A coordinated start cannot undo a movement.

### 11.2 What NCP gives

- **A bound on ambiguity.** Under [section 7.7](../../spec/NCP-2.md#77-properties), a positive-sequence wire request starts at most once. At most the last request in each session can have an uncertain verdict.
- **References.** A message can name another frame by its exact identity. A reference alone does not establish causal order between independent programs.
- **Evidence.** The final admitted response commits to prior admitted exchanges in that opening. A transcript also records local attempts outside that chain.
- **Validation.** A decline changes exchange state but does not start the application operation. Validation must not change application state.

### 11.3 Patterns with NCP 2 as specified

| Pattern | How |
| --- | --- |
| One host, many owners (1 → N) | One session for each owner. The SDKs send one request to each session and wait for all responses (`call_all`): every request goes out before the first response is read, so the owners work at the same time without a thread for each session. Sessions are independent: a failure ends only its own session. |
| Many clients, one owner (N → 1) | One owner process serves one session for each connection. The application decides how requests from different sessions combine. |
| Many to many (N → N) | Sessions for commands, streams for sensors and telemetry. Across computers, the Zenoh binding routes and discovers. |
| Order across sessions | An owner that serves many sessions executes their requests in an order that its application controls. For a replayable order, the application makes the order deterministic (rounds, section 11.4) instead of recording an arrival order. |
| Coordinated decisions across owners | Define preparation, durable decisions and recovery in the application. A vote can be lost. NCP alone neither commits nor rolls back the group. |
| Replicated owners | An external consensus service, such as etcd or openraft, chooses the active owner. NCP does not include consensus. |
| Clusters | Specification section 16. |

### 11.4 Planned and deferred profiles

| Profile | What it adds | Status and condition |
| --- | --- | --- |
| Rounds | An owner applies round k only when every agent sent it or a deadline passed, in a fixed order, and returns to each agent the identities of the requests that it applied. Multi-agent steps become deterministic and verifiable. | Specified in [`spec/NCP-2-ROUNDS.md`](../../spec/NCP-2-ROUNDS.md) and implemented in the Python SDK (`ncp.Rounds`, `ncp.RoundRecord`). In the multi-agent benchmark, a round took 2.6 ms with 64 agents and 16.6 ms with 256, 1.4 to 2.3 times the cost of applying requests on arrival, and the final state was the same in every run. A member without a request at the deadline is excluded from later rounds, so an agent that stops delays the others once. The record carries the request identities as one `u8` array, 32 bytes for each agent, because every agent receives the whole record and a JSON list of hexadecimal identities would need 67 bytes for each agent and the work of encoding them. Rust follows with its first consumer. |
| Zenoh binding | Routing, discovery, and lossy links for fleets (specification 9.2). | Implemented as optional packages for Python and Rust in [`bindings/zenoh`](../../bindings/zenoh/README.md), with TCP and TLS links only, mutual TLS, access control on both sides, one thread for each session, session expiry (rule 9.2.7), and the stop of rule 9.2.9; 120 [local measurements](../../benchmarks/zenoh-benchmark/README.md) at `c07127c`. |
| Lockstep | One opening holds the right to step. After loss, `open` reads the clock but does not decide recovery. | Both SDKs implement [revision 5](../../spec/NCP-2-LOCKSTEP.md). Only a successful recovery `take` supplies a verdict. A negative also needs an exact clock and safe history. |
| Two-phase actions | Operations `ncp.prepare`, `ncp.commit`, `ncp.abort`, and `ncp.status`, with a deadline and an optional start time. | Deferred until a consumer needs it. Needs a model check with crashes and losses first. |
| Causal references | A body member `ncp.refs` lists the identities that a message depends on; a verifier builds the happens-before graph across transcripts. | Deferred until a tool such as Prisoma needs the graph. Applications can put identities in their bodies today. |
| Session resume | Continuing the same opening after restart | Not supported. The owner must discard live openings. A separate recovery protocol can use durable application evidence. |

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
