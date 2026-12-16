# Status of NCP 2

This document gives the state of NCP 2 on 15 December 2026 in plain words. It answers two
questions: whether NCP 2 is final and ready for production, and how the December 2026 changes
recovered the revision-3 speed regression while expanding verification.

The [release record](release/NCP-2.0.0.md#gates-for-the-tag) lists each gate for the tag with
its evidence. If this document and the release record differ, the release record is correct.

## Summary

NCP 2 is a release candidate. It is not tagged, not published, and not certified for production use.

- The specification is at revision 7 (rounds revision 3 and lockstep revision 5). Package versions stay at `2.0.0rc7` (Python) and `2.0.0-rc.7` (Rust). Final `2.0.0` launch packages have not been built.
- There is no tag, no published package, and no signature.
- The December 2026 hardening and optimization (`3d9e213` and `c07127c`) recovered the full revision-3 Python slowdown without changing wire rules or mutable state. In the [third speed bisection](../benchmarks/comparison/speed-by-revision/README.md#third-run), Python dropped to **35.6 µs** (162 calls per exchange, **0.913x** of pre-rev-1 protocol 2) and Rust dropped to **9.5 µs**. In [comparison protocol 6](../benchmarks/comparison/README.md#results-of-protocol-6), a small call (0 spikes per call) took **9.7 µs** in Rust and **34.5 µs** in Python.
- Both SDKs ship composable channel abstractions (`MemoryChannel`, `TappedChannel`, `Box<dyn Channel>`, `serve_channel`) and full `Rounds` profile parity (`rust/src/rounds.rs` and `python/ncp/rounds.py`).
- Formal verification grew from 22 to **48 de-obfuscated, kernel-checked Lean 4 claims**. They cover core exchange, nameless notices, retries, offline transcript verification, unbounded Lockstep (with explicit `SafeRestarts` and counterexamples `LockstepTermReuse` and `unsafe_reuse_false_notRun`), and unbounded N-member Rounds. All **51/51** mutants fail their target proofs, and the proofs use only `{propext, Classical.choice, Quot.sound}`.
- All single-host empirical and fault campaigns ran cleanly (`worktree_clean = true` on `c07127c` and `93fa84a`): comparison protocol 6 (420 runs), equivalent-semantics baseline (192 runs), Zenoh binding benchmark (120 runs), speed bisection run 3 (400 runs), fault protocols 10, 11, and 12 (9,690 trials across pipes, Unix sockets, TCP, and Zenoh plus 9 bounded soaks totaling 6.6M calls), NEST exact-content protocol 5 (216 trials), multi-agent protocol 2 (390 runs including Rust `Rounds`), and NEST step-timing protocol 6 (774 runs against NEST 3.10.0 and MUSIC), plus the 2-fault Lockstep model check (13.6M worlds on `9ae9aa6`). All measurements still come from one computer and one author.

## What the evidence shows

| Evidence | Result on December 2026 SDKs (`c07127c`, `9ae9aa6`, `93fa84a`) | Where |
| --- | --- | --- |
| Proofs | 48 de-obfuscated claims in Lean 4 (`{propext, Classical.choice, Quot.sound}` only, `leanchecker --fresh Audit` clean), covering core owner/client, nameless notices, retries, offline transcript scan, unbounded Lockstep, and unbounded N-member Rounds; 51/51 mutants killed; explicit `SafeRestarts` precondition and counterexamples (`LockstepTermReuse`, `unsafe_reuse_false_notRun`). | [`formal/`](../formal/README.md), [branch audit](../formal/AUDIT.md) |
| Exhaustive model checks | Python core (5,150,954 states, 13/13 mutants), Python lockstep (565,424 worlds in gate, 13,621,815 worlds / 36,363,645 transitions with 2 faults on `9ae9aa6`, 17/17 mutants), Python rounds (1,862 worlds, 12/12 mutants), compiled Rust core+profiles (`rust_model_check.rs`: 36,352 worlds at `faults <= 3`, 3/3 mutants). | [`model/`](../model/README.md) |
| Cross-SDK oracle & fuzzing | 20,000 random Lean-to-SDK owner traces (159,841 requests, 10/10 defects caught), 24 client/transcript oracle checks across Python & Rust (`test_oracle.py`), and 200,000+ differential fuzz frames per gate. | [`formal/ORACLE.md`](../formal/ORACLE.md) |
| Fault & soak campaigns | **9,690 fault trials** across Unix sockets and TCP (protocol 10: 4,560), Zenoh (protocol 11: 960), and pipes (protocol 12: 4,170) plus **9 bounded soaks (6.6M calls, +0.00% Rust/Py-Py RSS growth)**: 0 wrong results, 0 steps run twice, 0 false verdicts (E1–E9 and Z1–Z2 hold; 840/840 Zenoh network-only recoveries). | [Fault campaign](../benchmarks/fault-campaign/README.md#protocol-12-pipes-and-bounded-soaks-on-the-december-2026-sdks) |
| Exact content & step timing with NEST + MUSIC | Exact content protocol 5 (216 trials across 8 networks of 7 NEST models: 66,165,804 spikes, 5,071,542 off-grid, 172,713,600 float64 Vm samples bit-exact) + step-timing protocol 6 (`93fa84a`: 774/774 runs, 0 disturbed, 23.3–34.0 µs Rust / 46.9–66.5 µs Python per 1 ms step, 39.1–130.7 µs full spikes, G1/G2/G4–G7 hold). | [NEST campaign](../benchmarks/nest-campaign/README.md#in-short-protocol-6-and-content-protocol-5-december-2026-sdks) |
| Multi-agent, Rust `Rounds`, & MPI | Multi-agent protocol 2 (`93fa84a`: 390/390 runs, 0 disturbed, 0 failed): Rust `Rounds` 749.5 µs at 64 agents / 4.03 ms at 256 agents (2.09–4.00x faster than Python `Rounds`, bit-exact SHA-256 `final_state` parity, R6 holds), Rust `split` 644.5 µs at 256 owners, MPI <= 3.4 µs up to 21 KiB. | [Multi-agent](../benchmarks/multi-agent/README.md#results-of-protocol-2-december-2026-sdks) |
| Speed & baselines | Comparison protocol 6 (9.7 µs Rust, 34.5 µs Python), equivalent-semantics layered baseline (192 runs), Zenoh binding benchmark (120 runs: 65.1 µs Rust Zenoh, +12.5 µs over raw+SHA-256), and 10-commit speed bisection run 3. | [Comparison](../benchmarks/comparison/README.md#results-of-protocol-6), [Equivalent baseline](../benchmarks/equivalent-baseline/README.md), [Zenoh benchmark](../benchmarks/zenoh-benchmark/README.md) |
| Tests & advisories | `check_ncp2.sh`, `check_ncp2_zenoh.sh`, and `check_ncp2_advisories.sh` run on Linux and macOS in hosted CI on each push. | [`check_ncp2.sh`](../scripts/check_ncp2.sh) |

Limits of this evidence:

- The fault campaigns, the NEST campaign, and the benchmarks ran on one Apple M4 Max computer
  with macOS, over local links and loopback TCP. Only the test gates ran on Linux.
- One author wrote the specification and both SDKs. Model reviews are advisory and are not
  certification evidence.
- Local evidence is not independent evidence.

## What blocks the tag

1. **The scope of the freeze.** The owner decides which parts the tag freezes. This decision
   is OPEN. The advisory design review of revision 6 recommends freezing the exercised core
   and keeping streams, the Zenoh binding, schemas, the key and TLS guidance, and both profiles
   provisional.
2. **Co-author review & final launch packaging.** Package versions stay at `2.0.0rc7` / `2.0.0-rc.7`
   until the owner finalizes co-authors and decides to freeze and cut `2.0.0` archives.
3. **Evidence that remains NOT RUN for the current candidate:**
   - multi-host Linux network qualification across separate machines,
   - an implementation by another author,
   - an external review and independent security audit,
   - signatures, an SBOM, and provenance.
4. **Consumers.** No external consumer yet exercises streams, the Zenoh binding, contract schemas, authenticated
   frames, feature operations, decline reasons, or both profiles in production.

The design changed quickly. Revisions 1 to 7 came between 11 and 17 November 2026. Revisions 4
to 7 came from advisory reviews:

- Revision 4 changed the exchange: a response that names no request is now bound to the
  session and to the last acknowledged response.
- Revisions 5 and 6 changed the lockstep profile and added feature operations.
- Revision 7 added decline reasons and the code `conflict`.

If the SDKs change again before the tag, the fault campaigns, the NEST content runs, the
comparison benchmark, and the speed bisection must run again ([migration plan](design/NCP-2-MIGRATION.md#open-work-after-revision-7), item 2).

## What production use needs after the tag

A tag makes NCP 2 a stable version for research use. Production use needs more:

- an implementation by another author and an external review of the specification and of the
  security model,
- signed packages with an SBOM and provenance,
- qualification on Linux, between computers, and under sustained load,
- consumers that use NCP 2 for their main paths.

Three projects use NCP 2 for some of their parts, all at revision 4 (pin `2e24ef5`): CREBAIN
(the native simulation and the NEST controller), Prisoma (the loop capture), and Galadriel (the
local adapter). Haldir, Engram, and the other parts of these projects use NCP 1. They wait for a
stream profile and an authority profile, which do not exist yet ([migration plan](design/NCP-2-MIGRATION.md#open-work-after-revision-7), items 4 and 5).

NCP 2 makes no claim of real-time behavior or of physical safety. An NCP stop is not a
certified emergency stop ([known limitations](../KNOWN_LIMITATIONS.md)).

## Path to the tag

1. Decide the freeze scope (owner action).
2. Finalize co-authors and confirm whether any SDK or formal proof changes remain before freezing.
3. If the SDKs change again, re-run the fault campaigns, NEST exact-content check, comparison benchmark, and speed bisection.
4. Confirm both NCP 2 gates pass in hosted CI on the commit that the tag names.
5. Bump versions to `2.0.0`, rebuild deterministic archives, tag, and publish ([owner steps](release/NCP-2.0.0.md#owner-steps)).

## Why revision 7 is slower

### The measurement

Comparison protocol 3 found one small call of revision 7 1.2 times slower in Rust and 1.5
times slower in Python than with the SDKs of comparison protocol 2 (11.0 against 9.0 µs, and
65.6 against 38.8 µs). Every other system kept its time within 3 percent. The computer did not
change.

The [speed bisection](../benchmarks/comparison/speed-by-revision/README.md) timed the SDKs of
each revision between the two, in 20 alternating rounds on 19 November 2026 (median of the run
medians, in µs, and Python function calls for each exchange):

| Commit | SDKs | Rust median (µs) | Step | Python median (µs) | Step | Python calls for each exchange |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| `c701f56` | Protocol 2 | 9.4 | | 41.2 | | 190 |
| `5300f70` | Revision 1 | 9.4 | +0.0 | 41.6 | +0.4 | 193 |
| `8940721` | Revision 2 | 9.5 | +0.1 | 42.4 | +0.8 | 193 |
| `9f58e7a` | **Revision 3** | **10.4** | **+0.9** | **62.1** | **+19.6** | **285** |
| `2e24ef5` | Revision 4 | 10.3 | −0.1 | 66.5 | +4.4 | 290 |
| `7edc3f9` | Revision 5 | 10.2 | −0.0 | 63.7 | −2.7 | 288 |
| `28fb8cc` | Revision 6 | 10.3 | +0.1 | 62.9 | −0.8 | 292 |
| `727289e` | Revision 7 | 10.4 | +0.1 | 65.9 | +3.0 | 292 |

Revision 3 is the one large step. In Rust, it adds 0.9 µs of the 1.0 µs. In Python, it adds
19.6 µs of 24.7 µs. The steps of revisions 1, 2, and 4 to 7 are within the spread of the runs.
Revision 7 itself added almost nothing: 0.1 µs in Rust, and in Python a step inside the spread.
The release candidate is slower because it contains revision 3.

### Why revision 3 changed the SDKs

Revision 3 was a correctness change. A review of revision 2 from first principles found that a
client could be told something false. An exhaustive check of the SDKs found one more case.
For example, a delayed copy of `open` could open a lost session again. The next call then got a
rejection, and the client said "not executed", although an earlier copy of the request could
have run.

The [design record](design/NCP-2-DESIGN.md#12-revision-3) gives the reason for the new structure:
each SDK mixed the rules with input and output, so that a check could not run the real rules.
Revision 3 rebuilt both SDKs around pure state machines:

- the owner: `step`,
- the client: `request`, `receive`, `time_out`, and `closed`.

A pure state machine takes a state and an input, and returns a new state and an output. It does
no input or output itself. The blocking drivers, the servers, the Zenoh bindings, the model
check, and the vectors all drive the same functions. This design gives the evidence above:

- The model check runs the real Python client and owner through 5,150,954 states.
- The conformance check compares the Python and Rust owners with the compiled Lean model on
  20,000 random traces by default.

### Where the time goes

Revision 3 also added work that every call does. In Python:

- **State copies.** The state of the client and of the owner is an immutable dataclass. Each
  transition makes a new state with `dataclasses.replace`. A call makes two copies in the
  client and one in the owner.
- **Message checks.** The client checks the form of each response (`check_response`), and the
  owner checks the form of each request (`check_request`).
- **Schema check.** The owner checks each request body against the schema of its operation in
  the contract.
- **Keys.** The frame codec selects SHA-256 or HMAC-SHA-256 for each frame, for the optional
  authenticated frames.
- **Events.** The client and the owner each report one event for each call to an observer.

The Rust SDK does the same work: it clones the state in each transition, keeps a copy of each
request frame for a resend, builds an `Event` with owned strings for an observer that by
default prints only errors, and checks each message and each request body.

The Python function calls show the same. Revision 3 adds 92 calls to each exchange: 43 for
state copies, 25 in the frame codec, 20 for message checks, 5 for the schema check, and 2 for
events. Revisions 4 to 7 add 7 more. The [bisection](../benchmarks/comparison/speed-by-revision/README.md#results)
gives the table.

### Was it an experiment

No. Revision 3 was a planned change for correctness and for verification, and it was kept on
purpose. Its cost was not measured, because no benchmark ran with an SDK change:

- The commit of revision 3 says: "The benchmarks and the fault campaign ran with revision 2 of
  the SDKs and have not run again."
- The first measurement of the cost was comparison protocol 3 on 18 November 2026, after
  revision 7.

The gap is in the process, not in the design. A change of the SDKs had no speed check.

### The second parse of the Python decoder

The first run of the bisection also found a cost that is older than revision 1. Since 23 October 2026, the Python
frame decoder parses a frame a second time when its text contains `-0` that a regular
expression matches. The check is for the integer `-0`, which the specification forbids. The
expression also matches characters in a string. The session identifier is a random UUID, and
when a group of it starts with `0` and a letter other than `e`, every frame of that session pays
the second parse. This occurs in about 4 percent of sessions.

Four runs of the bisection had such a session. Their medians were 2.4 to 3.6 µs above the
median of their commit. This cost is small, but it made some Python runs slower at random.
Since commit `9df6b71`, the expression matches only where a JSON number can start, and a UUID no
longer causes a second parse.

### What the speed changes recovered

On 19 November 2026, commit `9df6b71` changed both SDKs. The frame format, the rules, and every
verdict stay the same:

- In Python, the client and the owner build the next state with its constructor, not with
  `dataclasses.replace`.
- Both SDKs build an event only for an observer that uses it.
- The Rust client copies the body of a response only when it needs it, and the Rust client and
  owner do not copy the old outstanding request or kept response.
- The Python decoder parses a frame twice only when `-0` can be a JSON number.

A second run of the [speed bisection](../benchmarks/comparison/speed-by-revision/README.md#second-run)
timed all nine commits in alternating rounds:

| SDKs | Rust median (µs) | Python median (µs) | Python calls for each exchange |
| --- | ---: | ---: | ---: |
| Revision 2 | 9.0 | 37.1 | 193 |
| Revision 7 | 9.8 | 60.0 | 292 |
| Revision 7 with the speed changes | 9.8 | 53.6 | 245 |

In Python, the changes remove 6.4 µs of the 22.9 µs that revision 3 added, and 47 of the 99
function calls. In Rust, they have no effect that the runs can measure.
[Comparison protocol 5](../benchmarks/comparison/README.md#results-of-protocol-5) gave 9.9 µs in
Rust and 52.4 µs in Python. In Python, NCP 2 over a pipe was then as fast as ZeroMQ over ipc
(52.9 µs) and faster than Zenoh, HTTP/1.1, and gRPC.

The changed SDKs passed both gates, the model check with two faults, and the conformance check.
They ran the evidence again with every result held:

- 4,560 fault trials over Unix domain sockets and TCP, and 960 over Zenoh (protocols 8 and 9),
- 216 trials of exact content with NEST (content protocol 4),
- 420 runs of the comparison benchmark (protocol 5).

### December 2026 optimization: full recovery

On 14–15 December 2026 (`3d9e213`), hot-path optimization across `python/ncp/{frame,messages,contract,owner,client}.py` removed redundant per-call validation indirection and object allocations. Pure immutable state machines, all protocol rules, and all 48 formal claims remained unchanged.

In the [third speed bisection](../benchmarks/comparison/speed-by-revision/README.md#third-run) (20 rounds across all 10 commits, 0 disturbed runs):

| SDKs | Rust median (µs) | Python median (µs) | Python calls per exchange |
| --- | ---: | ---: | ---: |
| Protocol 2 (`c701f56`, pre-rev-1) | 9.0 | 39.0 | 190 |
| Revision 7 (`727289e`) | 9.7 | 64.1 | 292 |
| Nov 2026 speed changes (`9df6b71`) | 9.7 | 54.9 | 248 |
| **Dec 2026 opt+hardening (`3d9e213`)** | **9.5** | **35.6** | **162** |

Python is now **0.913x** of pre-revision-1 protocol 2 (35.6 against 39.0 µs, and 162 against 190 calls per exchange). [Comparison protocol 6](../benchmarks/comparison/README.md#results-of-protocol-6) measured **9.7 µs** in Rust and **34.5 µs** in Python over pipes. All refreshed reliability and NEST exact-content campaigns passed on commit `c07127c` with zero violations.

The process gap is closed in part: the speed bisection can run for each change of the SDKs
(`run_bisection.py`), and a change of the SDKs needs the fault campaigns, the NEST content check,
and the comparison benchmark again.
