# Candidate repeats: local faults and NEST reply contents

Plan Q1, 27 December 2026. Status: **NOT RUN** on a release candidate.
Register this plan in the candidate before the full run. Do not change a rule after a trial starts.
Keep an amendment and all earlier results if a rule or source must change.
This is a new experiment, not a replacement for the December records.

## Question and order

Does one specified build preserve the recorded execution invariants and deliver each device reading in the correct reply?
Run on one Mac on AC power, with no simultaneous latency, load, training or other campaign.
Use a clean checkout of one Git commit. Record its full ID before the first launch.
Run the four routes below in order. Use a fresh absolute path outside the checkout for each route and attempt.
Do not resume by overwriting data, fill holes from another launch, select a faster run or exclude a failure.
Keep the source, build logs, plans, observations, standard streams, analyses and failed or interrupted directories.
A nonzero exit, a missing record, a source change or an invalid check blocks a positive conclusion.
Do not use the result of one route to replace another.

1. Unix sockets and TCP loopback: [fault protocol 10](../fault-campaign/PROTOCOL-10.md), 4,560 trials.
2. Zenoh peers over TCP loopback: [fault protocol 11](../fault-campaign/PROTOCOL-11.md), 960 trials.
3. Private pipes: [fault protocol 12](../fault-campaign/PROTOCOL-12.md), 4,170 faults and nine bounded soaks.
4. NEST: [content protocol 6](../nest-campaign/PROTOCOL-CONTENT-6.md), 576 matched trials.

Use the old trial identities, draw order and seeds for the exact repeats. Never reuse the observations.
Keep previously seen schedules separate from held-out cases. The shared computer is not an independent installation.
The tests do not qualify multi-host operation, other platforms, unbounded load or a physical control deadline.
Do not infer probabilities, performance or formal proof from these records.

## Fault route

Use Python 3.14.0 in an isolated environment with eclipse-zenoh 1.10.2, Rust 1.99.1, and locked offline release builds.
The old schedules used Python 3.15.0. Do not pool their outcomes with the new ones.
Use `pmset`, `pgrep`, `ps` and `lsof` on macOS. Leave loopback available. Do not attach real devices.
Use at most two build jobs, one for Zenoh. Set `FAULT_PYTHON` to the interpreter and `OUT` to a fresh parent directory.
From the checkout root, set `REV` to the independently recorded 40-character candidate ID.
Use the corrected `fault-campaign/harness/rust-client/Cargo.lock` in the candidate. A stale graph must fail `--locked`.
Set `NEST_PYTHON` as specified below. Check the offline controls before launch.
These tests read old records but cannot qualify a new build.

```sh
q=benchmarks/qualification
"$NEST_PYTHON" -IB "$q/test_routes.py" || exit 1
"$NEST_PYTHON" -OIB "$q/test_routes.py" || exit 1
"$FAULT_PYTHON" -IB "$q/zenoh_trial.py" --check || exit 1
"$FAULT_PYTHON" -OIB "$q/zenoh_trial.py" --check || exit 1
for family in socket zenoh pipe; do
  "$FAULT_PYTHON" -IB "$q/fault.py" smoke "$family" "$OUT/smoke-$family" "$REV" || exit 1
done
```

Use the original smoke schedules and 20,000 calls per pipe soak.
They test launch, exit, schema and outcome handling, not the memory thresholds or full hypotheses.
A dirty development tree can run smoke only. Repeat smoke on the pinned clean candidate before qualification.
After the smoke checks and explicit launch approval, run:

```sh
for family in socket zenoh pipe; do
  "$FAULT_PYTHON" -IB "$q/fault.py" full "$family" "$OUT/$family" "$REV" || exit 1
  "$FAULT_PYTHON" -IB "$q/fault.py" check "$family" "$OUT/$family" "$REV" || exit 1
  "$FAULT_PYTHON" -OIB "$q/fault.py" check "$family" "$OUT/$family" "$REV" || exit 1
done
```

Use `run4.py --protocol 10` and `run2.py --protocol 12` without changing their schedules.
For Zenoh, reconstruct the `run7.py --protocol 11` order. Require equality with the original 960 scheduled identities.
Use the original `zenoh_fault7.py` trial through [a local adapter](zenoh_trial.py) in a fresh process.
The original client sets the connect endpoint but leaves the default wildcard listener.
Q1 uses `tcp/127.0.0.1:0` for the client listener and disables gossip. The original owners already listen on loopback.
Record this change as a transport setting, not a repeat of the original interface configuration.
Use `analyze4.py`, `analyze7.py` and `analyze2.py` on copies, with [record checks](../evidence_rows.py).
Require all E1–E8, E1–E4 plus Z1–Z2, and E1–E9 respectively. Protocol 10 mentions E9 in prose.
Its [underlying protocol 6](../fault-campaign/PROTOCOL-6.md) and analyzer only define E1–E8. E9 applies to pipe soaks.
Check actual disturbance, accepted values, starts in order without repetition, truthful verdicts and documented failures.
Use the original bounds for client loss, stalls, oversized messages, application exceptions, and Zenoh recovery.
Zenoh uses a Python client and both owner languages. Loss is at the channel, not a claim about transport internals.
Keep the 120 s trial and 1,800 s soak limits.

After each full fault roster, run five fresh blocks of the following held-out settings. Do not use these to tune the candidate.

- Each socket binding and each language pair: one duplicated client-to-owner frame (40 trials).
- Each Zenoh owner: one two-fault case and one restart case (20 trials).
- Each pipe owner with the Python client: one duplicated client-to-owner frame (10 trials).
- Each pipe soak pair: one new process pair per block (15 sessions). Use 200,000 calls for Python–Python.
  Use 1,000,000 calls for Python–Rust and Rust–Rust. Each soak is one replicate, not one replicate per call.

Sort each block by SHA-256 of `Q1/family/block/scenario/owner/binding/client` in ASCII. Use zero-based blocks and `-` for absent fields.
The trial seed is the first four digest bytes as an unsigned big-endian integer. Soaks ignore the seed.
The same simulated disturbance can recur. Fresh processes and distinct PRNG seeds do not guarantee statistical independence.
Require E1–E4 for each held-out fault. Require completion and both changes for each two-fault trial.
A restart can end in uncertainty. It cannot justify a false verdict.
For every full soak, require correct calls and at least ten complete samples at the original 0.5 s sampling interval.
After the first tenth, require less than 10 percent peak resident growth and constant descriptor counts on both sides.
Exclude only the final descriptor sample, never the final memory sample, as in [protocol 3](../fault-campaign/PROTOCOL-3.md).

## Per-reply content route

Use Python 3.11.15, NumPy 1.26.4, NEST 3.10.0 with OpenMP, and the same Rust toolchain.
Set `NEST_PYTHON` to this interpreter. Reserve 48 GiB of free disk for the full run. Retain all binary captures locally.
Use a machine with at least 16 physical cores and 64 GiB RAM for the parallel schedule.

```sh
"$NEST_PYTHON" -IB "$q/content.py" smoke "$OUT/smoke-content" "$REV"
# Only after approval and successful smoke:
"$NEST_PYTHON" -IB "$q/content.py" full "$OUT/content" "$REV"
"$NEST_PYTHON" -IB "$q/content.py" check "$OUT/content" "$REV"
"$NEST_PYTHON" -OIB "$q/content.py" check "$OUT/content" "$REV"
```

Smoke uses one 1,000-cell alpha case, one thread, 5 ms, seed 20261219. It cannot count toward the full run.
Use the exact [trial function](../nest-campaign/step-replay/run.py), not the pooled `content_run.py`.
The original main program and retained analysis pin old SDK or result hashes. They cannot validate a new candidate.
Keep them intact. Pin the new source manifest, binary and cases instead. Check the old comparison code against its original input list.
Build the unchanged `ncp2-rust7` example `by_reply` with the [candidate manifest](nest-host/Cargo.toml).
Preserve the old `Cargo.toml` and `Cargo.lock`. The candidate manifest also selects three original binaries:
`clock-probe`, `ncp2-nest-host6` and `ncp2-nest-host7`. Use `--bins --examples` to build all four targets.
Use `ncp2_owner7.py` for both hosts. Neither host is a Rust simulator owner.
Compare both hosts with the same stepped reference. Count it once per matched trial.

Use all eight network models and nine sizes/model combinations from protocol 6, including the 10,000-cell Brunel case.
Cross 1, 2, 4 and 8 threads with 1 and 5 ms steps. Use seeds 20261220–20261227, one seed per block.
Retain all 72 settings per block with their original hash-ordered IDs. Do not change the 2,000 ms duration or 0.1 ms grid.
For each ID run whole, stepped, Python and Rust in order, each in its own process group with a 900 s arm limit.
Use `local_num_threads` in the kernel, not only the OpenMP environment. Check the kernel setup before launch.

Only trial scheduling changes. Within each block, dispatch the first waiting ID that fits the remaining thread budget.
Allow at most four trials and 12 configured NEST threads at once. Reserve 8 GiB per active trial for planning.
These are admission limits, not OS memory isolation. Keep at least 12 GiB disk free before dispatching another case.
Do not overlap blocks. Preserve IDs regardless of start or finish order. Never use concurrent durations as latency observations.

Require the 21 adverse controls, clean exits, matching totals and all four recordings.
Recheck full records with [the Python comparator](../nest-campaign/step-replay/compare.py) and [Rust recount](../nest-campaign/step-replay/recount.rs).
Compare whole versus stepped as multisets. Compare each host against each stepped read, including empty replies and multiplicity.
Check cell, grid index and every binary64 offset or voltage bit. Require 691,200 replies per host.
The voltage meter covers only the first 20 cells. The final millisecond is not observable in this configuration.
Report mean, sample standard deviation, median, minimum and maximum over eight runs per setting. Do not count spikes as replicates.
No result establishes agreement of unobserved states, other seeds or other NEST builds.
