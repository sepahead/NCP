# Status of NCP 2

Updated 28 December 2026. **NCP 2 is not a final release.** Revision 8 changes the reference SDKs and clarifies part of the specification. Earlier measurements remain evidence about earlier programs.

The [release record](release/NCP-2.0.0.md#gates-for-the-tag) lists each gate for the tag with
its evidence. If this document and the release record differ, the release record is correct.

## Summary

The wire and `ncp` value are still `2`. The [specification](../spec/NCP-2.md) is at revision 8. Lockstep is at revision 5 and Rounds at revision 3. Candidate packages use `2.0.0rc8` in Python and `2.0.0-rc.8` in Rust. A program must agree on the application, exact contract and requested features. A version string alone does not do that.

- [Owner failure after a start](NCP-2-EVIDENCE.md#the-result-can-fail-after-the-step-starts): a retry could execute a step twice or return a false decline. Each owner now serializes the transition and keeps a reply or retires the opening.
- [Operational models](../formal/COVERAGE.md) distinguish reservation, callback entry, commit, loss, overlapping openings and checkpoint cuts. These are not proofs of the SDK binaries or of application storage.
- [Checked calls](design/checked-calls.md), the [multi-owner scheduler](../python/examples/topology.md) and [local shared memory](../bindings/iceoryx2/README.md) are optional. None permits a transparent retry after an uncertain action in another opening.
- [NEST and MUSIC](../benchmarks/nest-campaign/rust-owner/README.md) compare two owner languages and a separate event link. The two owners on one build share one reference. The MUSIC link does not use NCP.
- The [module map](NCP-2-MODULES.md) distinguishes the ordinary exchange, optional rules, concurrent simulation and offline evidence. The [RC8 export study](../benchmarks/route-evidence/README.md) checked 1,280 requested accelerations against real NEST and CREBAIN recordings. Its six Lean statements apply only to that integer export model.
- The [measurement review](NCP-2-EVIDENCE.md) keeps the failures of H5, R1 and G3. The earlier small-call medians are not a prediction for this build. The historical performance criterion R1 is unrelated to the later export study.

## What the evidence shows

These rows describe the earlier revision 7 experiments and the original model. See the [version map](../README.md#ncp-2) before reusing a number.

The [19 December content study](../benchmarks/nest-campaign/step-replay/README.md) adds
576 trials with eight seeds per setting. The two clients reproduced all 691,200 device reads
per host. A [separate MUSIC check](../benchmarks/nest-campaign/music-threads/README.md)
found repeated cell trains in 48 of 64 runs on one installation. Neither experiment measures
performance on another host. [Reproduction and decisions](NCP-2-EVIDENCE.md) cover the
corrected model, the incomplete original checks and the adverse comparison results.

| Evidence | Bounded result and source | Where |
| --- | --- | --- |
| Proofs | 48 protocol claims, six results on observable state, 51 changes that affect targeted proofs. The latest restart model selects an actual saved entry. | [Statements and limits](../formal/README.md) |
| State searches | The [bounded searches](../model/README.md) check Python core (5,150,954 states), Lockstep (565,424 with one fault or 13,621,815 with two) and Rounds (1,862). The compiled Rust search covers 35,947 core states with up to three faults. Separate Rust checks cover eight Lockstep assertions and eight Rounds examples. | [Checks](../model/README.md) |
| Cross-SDK oracle & fuzzing | 20,000 random Lean-to-SDK owner traces (159,841 requests, 10/10 defects caught), 24 client/transcript oracle checks across Python & Rust (`test_oracle.py`), and 200,000+ differential fuzz frames per gate. | [`formal/ORACLE.md`](../formal/ORACLE.md) |
| Faults | Protocols 10 to 12 have 9,690 trials. Of these, 360 tested the owner after a client died. Of 9,330 step schedules, 841 have no step report. The logs show 3,611 starts for 4,296 uncertain steps and no contradictory verdict in the recorded cases. Nine separate long runs have 6.6 million calls. | [Study](../benchmarks/fault-campaign/README.md) |
| NEST | At `c07127c` each of two hosts matched 33,082,902 reference spikes and 86,356,800 voltage samples in 216 trials. In 5,071,542 reference spikes the offset bits differed from positive zero. The test compared whole runs with multiplicities. It did not check which reply carried each event. In 774 separate timing runs the 150 µs wall time target failed at 10,000 neurons and 5 ms (264 µs). | [Study](../benchmarks/nest-campaign/README.md) |
| Multi-agent, Rust `Rounds`, & MPI | Multi-agent protocol 2 (`93fa84a`: 390/390 runs, 0 disturbed, 0 failed): Rust `Rounds` 749.5 µs at 64 agents / 4.03 ms at 256 agents (2.09–4.00x faster than Python `Rounds`, bit-exact SHA-256 `final_state` parity, R6 holds), Rust `split` 644.5 µs at 256 owners, MPI <= 3.4 µs up to 21 KiB. | [Multi-agent](../benchmarks/multi-agent/README.md#results-of-protocol-2-december-2026-sdks) |
| Speed & baselines | Comparison protocol 6 (9.7 µs Rust, 34.5 µs Python), equivalent-semantics layered baseline (192 runs), Zenoh binding benchmark (120 runs: 65.1 µs Rust Zenoh, +12.5 µs over raw+SHA-256), and 10-commit speed bisection run 3. | [Comparison](../benchmarks/comparison/README.md#results-of-protocol-6), [Equivalent baseline](../benchmarks/equivalent-baseline/README.md), [Zenoh benchmark](../benchmarks/zenoh-benchmark/README.md) |
| Tests | Each workflow selects changes by path. A check on one commit cannot qualify a later release. | [Core](../scripts/check_ncp2.sh), [Zenoh](../scripts/check_ncp2_zenoh.sh), [dependency policy](../scripts/check_ncp2_advisories.sh) |

Limits of this evidence:

- The fault campaigns, the NEST campaign, and the benchmarks ran on one Apple M4 Max computer
  with macOS, over local links and loopback TCP. Only the test gates ran on Linux.
- One author wrote the specification and both SDKs. Model reviews are advisory and are not
  certification evidence.
- Local evidence is not independent evidence.

## What blocks the tag

The target is qualification of every included feature together. The author list is unchanged. No credit or scope decision is pending.

1. Exercise this exact source and its rebuilt packages, not just a version string. Repeat the scientific and fault studies after an SDK change.
2. Verify [consumer pins and runtime selection](design/NCP-2-MIGRATION.md#current-consumer-inventory). A result from one add-on does not qualify a whole project.
3. Complete external implementation and review, sustained multi-host Linux checks, release inventories, provenance, signatures and exact-commit hosted checks. Missing independent evidence stays **NOT RUN**.
4. Resolve the [open dependency notices](../SECURITY.md#dependency-status). Do not mark a known transitive dependency as patched because one feature is off.

The design changed quickly. Revisions 1 to 7 came between 11 and 17 November 2026. Revisions 4
to 7 came from advisory reviews:

- Revision 4 changed the exchange: a response that names no request is now bound to the
  session and to the last acknowledged response.
- Revisions 5 and 6 changed the lockstep profile and added feature operations.
- Revision 7 added decline reasons and the code `conflict`.

If the SDKs change again before the tag, the fault campaigns, the NEST content runs, the
comparison benchmark, and the speed bisection must run again ([migration plan](design/NCP-2-MIGRATION.md#open-work-after-revision-7), item 2).

## What production use needs after the tag

A research release would not by itself establish production readiness. Several of the following items are also required **before** a tag in the current [release checklist](release/NCP-2.0.0.md#gates-for-the-tag):

- an implementation by another author and an external review of the specification and of the
  security model,
- signed packages with an SBOM and provenance,
- qualification on Linux, between computers, and under sustained load,
- consumers that use NCP 2 for their main paths.

Before the migration, CREBAIN, Engram, Galadriel and Prisoma all selected revision 7 for their NCP 2 components. The [component table](design/NCP-2-MIGRATION.md#current-consumer-inventory) records subsequent revision 8 builds separately. Check the exact component: a project can use wire 1.0, `ncp-local` and NCP 2 in different programs. A simulation adapter does not replace an operational gate.

NCP 2 makes no claim of real-time behavior or of physical safety. An NCP stop is not a
certified emergency stop ([known limitations](../KNOWN_LIMITATIONS.md)).

## Path to the tag

1. Run the local gates and the [predeclared schedules](../benchmarks/qualification/README.md). Report each missing case, failed prediction or invalid result.
2. Confirm a clean, versioned source, including the measured candidate and any later changes. Do not transfer a result to an untested SDK.
3. Complete the [remaining checks](release/NCP-2.0.0.md#gates-for-the-tag). Rebuild `2.0.0` for the source intended for the tag. Check the exact hosted workflows and provide artifacts to the owner for tagging and registry publication.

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
This observation concerns the first revision 7 build in November. The [December comparison](../benchmarks/comparison/speed-by-revision/README.md#third-run) includes later optimizations.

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

In the [third speed bisection](../benchmarks/comparison/speed-by-revision/README.md#third-run) (20 rounds across all 10 commits, 0 disturbed runs, seven Python runs removed for a second parse in this table):

| SDKs | Rust median (µs) | Python median (µs) | Python calls per exchange |
| --- | ---: | ---: | ---: |
| Protocol 2 (`c701f56`, pre-rev-1) | 9.0 | 39.0 | 190 |
| Revision 7 (`727289e`) | 9.7 | 64.1 | 292 |
| Nov 2026 speed changes (`9df6b71`) | 9.7 | 54.9 | 248 |
| **Dec 2026 opt+hardening (`3d9e213`)** | **9.5** | **35.6** | **162** |

In that run, Python was **0.913** times the selected median or **0.909** times the full median of pre-revision-1 protocol 2 (35.6 against 39.0 µs, and 162 against 190 calls per exchange). [Comparison protocol 6](../benchmarks/comparison/README.md#results-of-protocol-6) measured **9.7 µs** in Rust and **34.5 µs** in Python over pipes. Fault studies 10 and 11 and NEST content study 5 used `c07127c`. Fault study 12 used `93fa84a`. The checks found no contradictions in the available reports. The [coverage table](NCP-2-EVIDENCE.md#e05-denominators-in-fault-tests) counts missing reports.

The process gap is closed in part: the speed bisection can run for each change of the SDKs
(`run_bisection.py`), and a change of the SDKs needs the fault campaigns, the NEST content check,
and the comparison benchmark again.
