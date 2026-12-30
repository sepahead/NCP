# Can we trust the reply to a simulation step?

The original review covered revision 7 on 19 December 2026. The new NEST and application studies below used revision 8. Start with a client that asked for tick 41.
If its clock stays at 40 after a timeout, it has learned only that it lacks a reply.
An earlier request may already have changed the network. A second advance can change
membrane potentials, plastic weights and the random draws that determine future spikes.
This can happen between two processes on one machine. No radio interference is necessary.

The [guide](NCP-2-GUIDE.md) explains the client rules. This record identifies the
decisions behind them, the exact tests and the failures of earlier checks. The
[status page](NCP-2-STATUS.md) separates local results from release conditions.

## What spike totals do not show

The [RC8 readback](../benchmarks/nest-campaign/gap-owner/README.md) used the [same SDK](https://github.com/sepahead/NCP/commit/52716db0f7448b1caf7ddc1bb9ddd788d34f69a0) in both studies. We checked each NEST installation separately. Each condition used one or two native threads, not a pool of simultaneous callers to one kernel.

| Test on each installation | Direct stepped reference | What matched for each owner |
| --- | --- | --- |
| Precise cells and a plastic network | 20 conditions, 2,000 reads | All reads. All 12,754 positive offsets stayed in the correct reply. |
| Reciprocal electrical edge inside one kernel | 10 conditions, 1,000 reads | All reads, including 950 with no spike. All 19,800 available voltage samples matched. |

A precise spike needs its offset from the grid and its first available reply. A gap junction needs a solver that couples voltages. In a follow-up comparison, connecting the cells changed their voltages without changing either cell's spike count. See the [recorded example](NCP-2-NEST.md#keep-a-gap-junction-inside-the-solver). No speed comparison or assertion about a split solver follows from the match.

## Can the host see less than its recorder?

**Yes.** In the [Engram and CREBAIN application check](../benchmarks/application-loop/RESULTS.md) we hid one reply after the recorder wrote it. Both worlds replied successfully. The host had to stop because it did not receive the second reply. It refused to repeat the step or advance to the next one. The stored frame could not establish that the client received it.

Using the signed application sources and their own dependency selections, we checked four layouts on each of NEST 3.10.0 and 3.11.0. All eight scheduled runs matched their own serial references. Four extra runs exercised the hidden reply. The [reader](../benchmarks/application-loop/verify.py) checks all 914 exchanges in 94 recordings without a simulator. The recording counts are not independent trials.

## What if the export disagrees with the original?

The [route evidence study](../benchmarks/route-evidence/README.md) starts **after** verification. Two NEST kernels supplied two simulated CREBAIN worlds through the revision 8 SDKs. The recorded inputs covered 24 of 561 possible count pairs on each build. On those 24 pairs two different six-bit encodings both looked adequate. The [complete count model](../benchmarks/route-evidence/Wrist.lean) shows why that conclusion would be wrong.

For one named acceleration axis, truncation left 34 ambiguous assignments among the 439,263 common export tests. Reserving a label for the positive limit left none. This needs a reading that also went to the other world. If that reading is discarded, the smaller field is not sufficient. The [pid-rs criterion](https://github.com/sepahead/pid-rs/blob/ffb2168bca9fc6683349d9621639403dee51800f/reading/decisions.md#when-can-the-target-survive-a-false-reading) led to a two-lookup test. The compiled Rust information calculation and an independent integer comparison agreed. The calculation is not part of the live call. It cannot resolve a missing execution verdict.

## The result can fail after the step starts

The following correction to the implementation concerns revision 7 at
[`51de40f`](https://github.com/sepahead/NCP/commit/51de40f4ba00d39da3d9f55898903bb7bde256dd).
A Python handler returned `Array("u8", [4], memoryview(b"abcdefgh")[::2])`.
The four bytes were valid. A noncontiguous view failed during encoding **after** the handler had advanced its world.
The Zenoh worker could then keep the state from before the step. With one retry of the same bytes:

| Callback result | Recorded starts | Client observation on this build |
| --- | ---: | --- |
| Packed bytes | 1 | `ok`, tick 1 |
| Error inside the handler | 1 | `owner_failure`, unknown |
| Strided bytes at every attempt | 2 | `local.timeout`, unknown |
| Strided bytes first, packed bytes second | 2 | `ok`, tick 2 for a single step |
| Strided bytes with Lockstep or Rounds | 1 | A false decline after the profile advanced |

A complete client recording could not reveal the extra start. Compare the actual callback entries as well as the received frames.
The original Lean transition returned a reply for every application result. The Python exception escaped that transition before the new state became visible.
The counterexample exposed a missing implementation case. It did not disprove the conditional result about a total transition.

Revision 8 packs noncontiguous input, serializes the transition through commit and retains a terminal reply if it can.
If it cannot, it retires that opening. Neither a retry nor an observer error may revive the earlier state.
See the [owner tests](../python/tests/test_ncp.py), [Zenoh regression cases](../bindings/zenoh/python/tests/test_zenoh.py), [Rust tests](../rust/tests/sessions.rs) and [staged model](../formal/COVERAGE.md).
Rust unwinding controls do not cover a process abort. Independent owners of the same mutable kernel still need one admission order.

The [paired owner records](../benchmarks/nest-campaign/rust-owner/README.md) use the earlier SDK, not a reprieve for this failure.
They cover different inputs. Each of the two tested NEST versions matched the same direct event and voltage reference for both owners.
The separate MUSIC comparison identified a mismatch in a source map before simulation. It does not identify a unique cause.

## Scope and inputs

The baseline is `4dc4746c440ec8e4ca75b5f068ce00d634f69ae7`. We fetched main,
inspected the index and worktrees, exported that commit and evaluated the original
programs before changing the checks. The uncompressed Git archive had SHA-256
`f756b15f42d049654196a0ccff0ddff97429a3a1060e9b3856d2c9ca09e936df` on this installation.
Prefer the Git object and the per-file lists for cross-machine comparisons.
The [timing](../benchmarks/timing.sha256) and [fault and content](../benchmarks/measurements.sha256)
lists identify earlier data. The [new NEST study](../benchmarks/nest-campaign/step-replay/README.md)
and [MUSIC study](../benchmarks/nest-campaign/music-threads/README.md) identify their own inputs.

Review method and limits follow.

1. Read the protocol, application premise and executable check separately. Record what
   each program can observe and what would make a verdict false.
2. Run the unchanged check on the baseline. Change one assumption, input or implementation
   at a time in a separate copy. Keep the specific wrong output. A failed launch, timeout,
   warning or missing case does not count as detecting the intended defect.
3. Rebuild the claims and measurements. Compare the updated programs with the retained
   records, recalculate the tables, inspect the diagrams and check both positive and
   negative cases. A shared input or shared library can give the same error twice.
   This was a development review. It gives no independent audit or human approval.

## What must be true before using the guarantees?

A **start** is entry into execution of an admitted operation. A start can precede a
failure. The physical result, its durability and a later action in another system
require their own evidence. A wire request includes its opening and acknowledgement.
A new request for the same intended action is another request.

The [exchange rules](../spec/NCP-2.md#77-properties) assume detection of changed
frames, no unauthorised source of valid frames, different digests for distinct
frames in the runs and a fresh nonce for every opening. A nonce is a value used once.
Never restore a live opening. The application must enforce a single authority over
each mutable state, serialize updates and keep validation free of side effects.
Two owners of independent networks may run concurrently. Two owners of one network
without a shared order of admission do not satisfy this premise.

| Available record | Decision | Why this limit matters |
| --- | --- | --- |
| Exact last request in the same live opening | On a binding with retries, the owner can return the saved reply | A new action number or a different opening does not identify the old request |
| Request bytes with no answer | Treat the start as possible after the last permitted wait | The request can be lost before the owner sees it or the reply can be lost after a start |
| Confirmed start with no usable output | Recover the output or stop the affected consumers | A second application of a plastic update changes the state again |
| Ordered, complete local recording | Verify consistency of recorded frames and links | It cannot establish that the receiver acted or that a third system obeyed |
| Reliable in-process call with direct access to one clock | A direct call, a counter and a saved result may suffice | An extra protocol adds work when there is no separate ownership or failure boundary |
| Frame integrity without authority over the application | Verify the bytes under the stated assumptions | It cannot authenticate a biological model, a correct mapping of cells or a physical command |

A wired link, a pipe, a wireless link and a simulator all allow a failure after
a state change and before a reply. The frequency and delay distribution differ.
The fault experiments below inject faults by design. They cannot estimate those
frequencies. Never convert a timeout into permission to repeat a physical action.

### Why keep the Rust code safe?

The [Rust manifest](../rust/Cargo.toml) forbids unsafe code in this crate.
Safe references and exclusive access to mutable state help when several threads
exchange buffers. Sharing a buffer without the required synchronization can
cause a data race. A safe interface must still represent the right session,
step and unit. A correctly synchronized program can advance the network twice
if it issues a second request. Libraries, foreign code and the simulator have
their own trust boundaries. See [the Rust Book](https://doc.rust-lang.org/book/ch20-01-unsafe-rust.html).
The cost of a language feature cannot be inferred by timing two different
programs. Retain the restriction. First measure a specific cost on the same
workload and check safe alternatives, such as reusing a bounded buffer.

## Findings and corrections

### E01. A proof-only count changed restart behaviour

A clock can be saved before a request starts. A proof can remember the complete
history of starts to state a requirement. A running system cannot read a lost
history. At the baseline the Lean restart transition checked membership of the
**whole supplied snapshot**. That comparison included the proof count. Save tick 0.
Ask to restore that saved state with a fresh history. Changing only the supplied
count from 0 to 1 could suppress the restore. The two choices gave different
observable histories. This defect concerns the mathematical model. There is no
corresponding count input in the implementations.

The revised [transition](../formal/NCP2/Lockstep.lean) selects a real saved entry by
position. Entry zero is the newest. A missing position leaves the state unchanged.
This choice preserves access to every saved entry, even when two snapshots have the
same visible fields. Deleting the count everywhere would also delete the condition
needed to state safe reuse. Instead the proof checks the condition separately.
[Six results](../formal/Projection.lean) compare observable traces before and after
erasing the owner log, old client verdicts and proof counts.

The key counterexample uses two histories. Save tick 0, then either start request 7
or do nothing. Restore the same saved state, history and term, reopen and take control.
The visible states agree. In the first history a negative verdict would be false.
No function of these visible fields alone can distinguish them. Reusing the history
after the start violates [Lockstep rule 5.7](../spec/NCP-2-LOCKSTEP.md#5-owner-rules).
Use a fresh history unless a separate record rules out **every** later start, including
failed steps. A new term alone is insufficient. A fresh history can leave the answer
uncertain. This is the intended cost of avoiding a false negative.

The opening explanation of [Lockstep](../spec/NCP-2-LOCKSTEP.md#1-purpose)
previously promised an answer on reconnect. We corrected that explanation to
match rule 6.5. This changes neither the rule nor a wire field.

### E02. Proof replay and incomplete checks

The old script let a caller omit Lean. A quick check and a full check did not give
the same evidence. The new [gate](../scripts/check_ncp2.sh) requires Lean in both
modes. Only the full route can report a full pass. Setting `NCP2_SKIP_LEAN=1` or
passing an unrecognised argument returns 2. A warning is an error in the checked builds.

The older mutation tool inserted temporary proof placeholders into broken variants
to explore other proofs. These were never evidence for the original theorems.
We removed that route. The new tool removes the failed declarations from each
disposable variant, rebuilds and checks the surviving declarations through a
separate importer. An unrelated error or a missing target fails the analysis.
One development attempt stopped on warnings in two changed variants. We kept warnings
fatal and inspected surviving statements through an importer. The resulting
[48 by 51 table](../formal/README.md#proofs-affected-by-each-mutant) agrees with
the earlier table. Each of the 51 selected defects disrupts its target. The set
of possible defects is larger.

The [fresh replay](../formal/check_formal.py) binds the source inventory, 48 named
claim types and reports, six additional reports and three concrete adverse controls.
The controls first compile in the original model. Reading the old owner log, old
client verdicts or the count in the restart transition must then fail in the expected
place with the expected diagnostic. Axiom reports use only `propext`, `Quot.sound` and
`Classical.choice` where needed. We used Lean 4.35.0, commit
`eb6cafb7290e8bd5f2937522d8d804f58f02bafc`. On the arm64 build the SHA-256 of
`lean` was `d1d9c26a539f54fe839d2aa7760bf1ac1dd76a30b26e2c9684bebf2900038fcf`
and that of `leanchecker` was `d70e645ea2b0e597d0ff4cf67aa0c268483fac0b5b2b991ca2d4cd7fb78ab73c`.

The stock checker [imports modules and replays declarations](https://github.com/leanprover/lean4/blob/v4.35.0/src/LeanChecker.lean).
Its [replay implementation](https://github.com/leanprover/lean4/blob/v4.35.0/src/Lean/Replay.lean)
admits axioms as axioms and omits partial and unsafe code from proof checking.
We trust the reader of compiled modules, the compiler installation and the kernel.
No claim connects every instruction in the generated oracle, Rust or Python
executables to a Lean term. See the [claim-by-claim scope](../formal/AUDIT.md).

### E03. A false timeout verdict passed the Rust model check

We changed the terminal timeout in a temporary Rust client from `Executed::Unknown`
to `Executed::No`. The original search still passed at one fault (827 worlds) and
at three faults (36,352). It supplied the expected unknown verdict itself. The
[current control](../model/test_rust_timeout.py) first checks the actual client,
then changes that one expression, rebuilds it and requires the precise P7 failure.
The new search uses the pending identity, real return value, terminal action
and state of that trace. It no longer borrows response metadata from other worlds.
The repeated-execution control calls the handler twice instead of changing a tally.

An older artificial capacity limit also let the client report a send without queuing
its retry. Restoring just that limit reproduced the old 36,352 states and 137,406
transitions. The corrected search gives 35,947 and 136,434. The reduction reflects
different behaviour, not a smaller fault bound. Rust Lockstep and Rounds have eight
checks each. Six thread launch orders in Rounds do not force six arrival orders.
These are examples, separate from the bounded core search.

### E04. Empty and invalid executions

The old fault and content analysis programs could accept an empty observation file
paired with an empty schedule. Protocols 10 and 11 reported 8 of 8 and 6 of 6 criteria
true. Protocol 12 reported 8 of 9 and NEST content protocol 5 reported 5 of 6.
The old NEST checker could also report all six true after one missing Python spike,
a string `"false"` as an equality flag or `false` in place of integer zero.
These results occurred in ordinary and optimized Python. They are defects in
the tests. They do not show that the retained experiments were empty.

The [readers](../benchmarks/evidence_rows.py) now check exact JSON types, repeated
keys, scheduled identities, seeds, quantities and the applicable result invariants.
The [reproduction tests](../benchmarks/check_measurements.py) regenerate the four
retained reports byte for byte and reject 10, 13, 12 and 15 changes respectively
for NEST 5 and fault studies 10, 11 and 12 in each Python mode. The original
measurements have not been relabelled as fresh runs.

The old conformance checker could silently replace an empty input with its own examples,
or give nine successful groups with every vector list empty. A decoder could return a
nonempty string for a true flag or omit a negative answer. The current [tests](../python/tests/test_conformance.py)
require explicit types, result fields, contract identity and complete groups. Removing
an assertion by running Python with `-O` cannot waive those conditions. One previous
assertion about contract identity disappeared with `-O`, but later comparisons still
failed in that specific example. We do not count it as a complete false pass.

The standard input and output program cannot issue the stop action. It runs nine
of ten owner scenarios, says so and returns status 3. The native Rust test
runs all ten, including the stop. This prevents a skipped case from looking like
a successful external check. The [model controls](../model/test_checks.py) also
reject a missing comparison program, a zero-size test and state exhaustion.
The old one-world limit could look like detection of all 17 Lockstep defects.
Each control now requires the intended failure.

### E05. Denominators in fault tests

[The counting program](../benchmarks/coverage_ncp2.py) separates a trial,
a positive-numbered step report, an owner log entry and completion. Steps 1 to 6
exclude opening and closing. A report that execution is possible can be correct
with or without a matching start. Missing log entries are observations about
the retained files. They are insufficient to establish nonexecution on an
arbitrary crashed system.

| Study | Fault trials | Client killed | No step report or start | Closed | Stopped after a report | Step reports | Uncertain | Of these, start logged |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10, socket | 4,560 | 240 | 331 | 571 | 3,418 | 16,421 | 2,218 | 1,923 |
| 11, Zenoh | 960 | 0 | 10 | 847 | 103 | 5,480 | 92 | 0 |
| 12, pipe | 4,170 | 120 | 500 | 199 | 3,351 | 13,914 | 1,986 | 1,688 |
| Total | 9,690 | 360 | 841 | 1,617 | 6,872 | 35,815 | 4,296 | 3,611 |

Of 9,330 step schedules, 8,489 supplied at least one step report. No recorded
case contradicted the checked start rules. There were nine additional long runs
with 6,600,000 calls altogether. These are counts of designed tests. No random
sample of faults in service or estimate of reliability follows.

Study 10 follows study 8 back to the eight criteria in [study 4](../benchmarks/fault-campaign/PROTOCOL-4.md).
The earlier reference to E9 in the inherited description has no ninth computed
criterion there. Apply the ninth criterion to study 12 only. Keep the historical
plans unchanged and inspect [the original results](../benchmarks/fault-campaign/README.md).

#### Same reports, different starts

The following **retrospective** selection uses [the same original inputs](../benchmarks/measurements.sha256), not a new experiment.
In studies 10 and 12, take the last reported step from 1 through 6 in each eligible trial.
Keep it only if its outcome is `unknown` with `local.closed` or `local.timeout`. Do not include study 11.
This selects **1,575** reports from the 4,296 uncertain steps above. The owner log contains that step number for 982 of them. It does not contain it for 593.

| Client report | Study | No matching start | Matching start |
| --- | --- | ---: | ---: |
| Closed | 10, sockets | 286 | 472 |
| Closed | 12, pipes | 285 | 350 |
| Timeout | 10, sockets | 9 | 126 |
| Timeout | 12, pipes | 13 | 34 |

For example, study 10, block 0, indices 1 and 919 both report `ok`, `ok`, `ended:local.closed:unknown`.
In the first trial, the link broke after 205 of 240 request bytes. The owner recorded steps 1 and 2.
In the second, the link broke after 122 of 256 **reply** bytes. The owner recorded steps 1, 2 and 3.
The same client report is compatible with both observations. The list records starts, not completion.

Suppose a reviewer pays four units to flag a row without a logged start and one unit to miss a logged start.
Flag a group only if its observed start fraction is greater than 4/5. A tie means no flag.
Compare grouping by code with grouping by code and study together:

| Fit and score | Code: false flags, misses, cost | Code and study: false flags, misses, cost |
| --- | ---: | ---: |
| All blocks, same rows used twice | 22, 822, **910** | 9, 856, **892** |
| Fit blocks 0 and 1, score block 2 | 3, 270, **282** | 1, 281, **285** |

Adding the study number reduces cost on the pooled rows but increases it on the later block.
The studies changed fault mix and SDK version as well as transport. This calculation predicts neither link reliability nor permission to send a command again.
Run `python3 -IBS benchmarks/coverage_ncp2.py` for the cuts, the block counts and both losses. The gate compares the report with optimized Python.

### E06. Incorrect published percentiles

At the precision of the original [guide](https://github.com/sepahead/NCP/blob/4dc4746c440ec8e4ca75b5f068ce00d634f69ae7/README.md),
70 of 70 medians agreed with the stored block records, but 67 of 70 reported
99th percentiles differed. The records cannot establish how the original table
was assembled. We replaced it with a [generated table](../benchmarks/readme_times.py).
For example, the 1,788-spike Python pipe case reads 76.3 and 107.3 microseconds
instead of 76.3 and 93.7. Reinstating the old value must fail the current check.

The earlier design table still gave 13.8 µs for Rust and 45.8 µs for Python in the checked pipe case without spikes.
The three recorded 99th percentiles were 16.250, 17.917 and 15.042 µs for Rust.
They were 53.583, 64.084 and 72.959 µs for Python.
Their medians were **16.250** and **64.084 µs**, displayed as 16.2 and 64.1 at one decimal place with ties to even.
The [table checker](../benchmarks/readme_times.py) now rebuilds the [design rows](design/NCP-2-DESIGN.md#8-performance-targets-and-comparisons) and the [same-link comparison](design/NCP-2-COMPARISON.md#benchmark-summary-across-comparisons).
Its controls restore each incorrect percentile and substitute a different link or digest setting. Missing and repeated tables must also fail.

The [timing checks](../benchmarks/check_timings.py) reconstruct each scheduled order,
verify the pins, read recorded run statistics and recompute the displayed summaries.
They reject 21 adverse inputs per mode. The retained files contain summaries of
calls, not every original latency. For the call comparison, sort the measured times
within each run. The harness selects the index nearest to `(n − 1) × q` from zero
for probability `q` and count `n`. For the measured sizes the two rounding conventions
select the same median index. Each group has 5,000 measured calls after 500 warmup
calls, or 300 after 30 for a 1 MiB reply. There are 36 legacy records without the
warmup field. For each column take the median of the three run statistics. The result
is neither a percentile of pooled calls nor a confidence bound. The reciprocal of
a median latency cannot establish sustained throughput.

The comparison used `c07127c9e5ca0b1f4c1d83125601e4d5f1496c8e` for 420 runs.
At 1,788 spikes the three Python pipe medians in microseconds were 76.292, 78.167
and 72.084. The HTTP comparison gave 74.458, 77.583 and 78.291. HTTP took less time
in two paired blocks. The required win in every block fails. H5 and its dependent
R1 remain unsupported. H5 covers two gRPC links and HTTP. The ZeroMQ rows are
exploratory. A small message ranking does not extend to all sizes or checks.

The other runs were 774 NEST and 390 multi-agent runs at
`93fa84a1b567617fb18f7ab12901030eadf3da4e`, 120 Zenoh and 192 layered comparison runs
at `c07127c`, and 400 revision comparisons scheduled by `c07127c`. The last group
has 20 runs per language and revision. The earlier speed graph omitted seven
Python runs with a second parse. Including all 20 at `c701f56` changes the median
from 39.000 to 39.2085 microseconds. The 35.6 microsecond result at `3d9e213` is
unchanged at the displayed precision. The reported ratio 0.913 used the selected
39.000 denominator. With all runs the [ratio of medians](../benchmarks/comparison/speed-by-revision/README.md#third-run)
is 0.909. Neither comparison establishes latency on another host.

### E07. Two NEST timing questions

In each block of the full spike comparison, let `A` be elapsed seconds for the
coupled run and `B` elapsed seconds for direct NEST in steps with spike collection.
Let `d` be the interval in ms, either 1 or 5. There are `2000 / d` steps.
The extra wall time per step in microseconds is `1,000,000 × (A − B) / (2000 / d)`.
Use the same settings and seed `20261024 + block` on both sides. Take the median
of three paired differences. In the Rust four-thread test with 10,000 cells and
5 ms steps the result was 264.010 microseconds. The 150 microsecond limit in G3
**failed**.

G7 measures each call duration less the time spent on owner work in that exchange.
Take the median within each run and then the median of those three medians. The
largest value was 130.730 microseconds. G7 passed its own limit. These measurements
differ in what they subtract, scheduling and the order of aggregation. G7 cannot
reverse the failure of G3. Neither criterion guarantees meeting every deadline.

### E08. Which event was available?

Earlier NEST content protocol 5 had 216 references. **Each** host matched
33,082,902 spikes, with 5,071,542 offsets differing in bits from positive zero,
and 86,356,800 voltage readings. The old summary counted the hosts twice but
the unusual offsets once. The study could miss an event moved between replies.

[Content protocol 6](../benchmarks/nest-campaign/step-replay/README.md) compares
all 691,200 replies per host with stepped device reads in 576 matched trials.
Both clients matched all observed values at the correct read. In a separate
[MUSIC experiment](../benchmarks/nest-campaign/music-threads/README.md) the two
connection forms agreed with each other but missed entire cell trains in 48 of
64 runs. The tests use different interfaces. They cannot isolate the cause or
establish a general ranking. Always compare equivalent outputs before speed.

### E09. One pipe case and twelve ratios

The earlier summary gave the Python pipe case a ratio of 1.50. That number summarized twelve configurations, not the pipe case.
For a checked pipe with **zero spikes**, Python took 1.69 times as long and Rust took 1.22 times as long.
These are exploratory comparisons of two earlier builds, not RC8 timings.

[Protocol 2](../benchmarks/comparison/PROTOCOL-2.md) used `c701f56` on AC power on 2 November 2026.
[Protocol 3](../benchmarks/comparison/PROTOCOL-3.md) used `36ddbd2` on battery on 18 November.
Each study had three blocks of 140 configurations. The table uses the median of three block medians for each configuration.
Divide the later time by the earlier time before rounding. A ratio above one means the later run took longer.

The first three numeric columns describe only the checked pipe without spikes.
The last two use four links or modes at 0, 127 and 1,788 spikes, with the same language on both ends.
The modes are checked pipes, unchecked pipes, Unix sockets and TCP.

<!-- timings-ratios:begin -->
| Client and owner | Protocol 2 (µs) | Protocol 3 (µs) | Pipe ratio | Median of 12 ratios | Range of 12 ratios |
| --- | ---: | ---: | ---: | ---: | ---: |
| Rust | 9.000 | 10.958 | 1.22 | 1.15 | 0.95 to 1.30 |
| Python | 38.833 | 65.583 | 1.69 | 1.50 | 1.23 to 1.78 |

- Rust pipe block medians (µs): 8.959, 9.000, 9.125 vs. 10.916, 10.958, 10.958.
- Python pipe block medians (µs): 32.750, 40.833, 38.833 vs. 66.458, 65.583, 37.833.
- Outside NCP 2, 49 of 100 configurations changed by more than 3% in either direction.
<!-- timings-ratios:end -->

The Python block ranges overlap. The days, power sources and client programs differ.
The original statement that every other system stayed within 3% does not hold for individual configurations.
This comparison cannot isolate the cost of an SDK change. The [alternating diagnostic](../benchmarks/comparison/speed-by-revision/README.md) is a separate experiment.

Run `python3 -IBS benchmarks/revision_ratios.py` to check all 840 scheduled runs and this table.
The [checker](../benchmarks/revision_ratios.py) rejects altered inputs and a table that exchanges the two Python ratios.
It uses retained run summaries, not a new sample of individual calls.

## Reproduce the review

Use the repository root, an empty build directory and a separate output directory.
Use Python 3.11 or later, the pinned Lean installation and a Rust toolchain compatible
with the locked dependencies. The review used Python 3.13.7, Rust 1.99.1 and the
Lean build above for the core. The NEST experiments used Python 3.11.15.

```sh
work=$(mktemp -d)
export PYTHON=python3
export CARGO_TARGET_DIR="$work/target"
git show 4dc4746c440ec8e4ca75b5f068ce00d634f69ae7:README.md > "$work/earlier.md"
"$PYTHON" -IBS benchmarks/review_early_table.py "$work/earlier.md"
"$PYTHON" -IBS benchmarks/coverage_ncp2.py
"$PYTHON" -IBS benchmarks/readme_times.py --emit
"$PYTHON" -IBS benchmarks/readme_times.py --emit-design
"$PYTHON" -IBS benchmarks/nest-campaign/step-replay/analyze.py
"$PYTHON" -OIBS benchmarks/nest-campaign/step-replay/analyze.py
scripts/check_ncp2.sh
scripts/check_ncp2_zenoh.sh
"$PYTHON" -I model/lockstep.py --faults 2 --max-worlds 8000000
"$PYTHON" -OIBS formal/check_formal.py
(cd formal && "$PYTHON" -OIB mutants.py --check README.md)
```

The core gate passed locally. It ran 139 Python tests in the main group, 40
composition cases, the native scenario check, the three bounded Python searches,
the compiled Rust examples and the Lean checks. Three implementations agreed on
the selected outcomes in 20,000 traces with 159,841 requests. In 200,000 decoder
cases, Python accepted 73,067 frames and the comparison found no differences.
Agreement can coexist with a shared error. The optional Zenoh gate passed 17 Rust
and 36 Python tests with eclipse-zenoh 1.10.2. The two-fault Lockstep check is
separate from the one-fault integration test.

At `9ae9aa65fff2181d35c87f65bb3b765ea9eb2e71` the four Lockstep searches yielded
16,734,985, 8,594,229, 9,085,182 and 1,948,249 transitions. They sum to
36,362,645, correcting the reported 36,363,645. The stronger repeat on the new
checks reached the same aggregate and 13,621,815 states. See the [scope of each
search](../model/README.md). These are finite enumerations. No amount of repeating
one fixed enumeration increases its statistical sample size.

One local integration attempt exited 127 after the running shell file changed.
We discarded that execution as incomplete and reran the full script without
editing it. The default script requires Lean. The quicker development mode offers
less coverage. No result here qualifies a release, a physical installation,
operation over an untested network or a new program version.
