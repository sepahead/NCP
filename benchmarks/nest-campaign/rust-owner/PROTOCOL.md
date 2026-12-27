# Does a Rust owner deliver the right NEST read on every tick?

Local development check. This is not a timing experiment. Keep the plan and all attempts.
Use the candidate SDKs at `51de40f4ba00d39da3d9f55898903bb7bde256dd` for the first check.
Record the source hashes, compiled module hash and versions for each run. A repeat on changed
sources is a new check. Do not replace any earlier result.

## NCP

Use NEST 3.10.0, Python 3.11, NumPy 1.26.4, one rank and a 0.1 ms grid.
Use five blocks, with seeds 20261271 through 20261275 in order. In each block use one,
then two NEST threads per kernel. Set OpenMP before startup. Run two networks per
setting: the `precise` and `brunel_stdp` builders in [networks7.py](../harness/networks7.py).
Use 128 neurons per network. Set the connection delay and the reply interval to 1 ms.
Record spikes and membrane voltage from every neuron. Advance 100 ticks.
Use a separate process for every network in each arm. Never share the process-global kernel.

1. Run PyNEST without NCP in one call. Run PyNEST without NCP in steps with device clears.
2. Use the same Python client with first the Python NCP owner and then the Rust NCP owner.
   Start both networks before each pair of reads. Collect both replies before the next tick.
   Both owners use PyNEST in the owner process. Neither calls a separate simulation server.
3. Reject steps before prepare, another prepare, wrong network and opening, stale or skipped
   ticks, non-integer ticks, an early finish and steps after exhaustion or finish. Check that
   declines do not advance biological time. Bind the execution log to the client request IDs,
   the session, the opening nonce, the process and one main thread. Check start and return
   separately. On loss, do not try the step in another opening.
4. Compare complete records between the direct arms. Compare each NCP reply with the
   corresponding stepped read, including empty replies. Match exact multisets of cell,
   grid step and binary64 offset (ms) or voltage (mV). Preserve signed zero and multiplicity.
   Reject nonfinite readings, bad column types, lengths, missing or extra data, wrong counts,
   wrong boundaries, incomplete histories or nonzero child exits. Require a quiet spike read,
   at least one spike, the complete available meter grid and nonzero offsets for `precise`.
   Test the checks with moved events, duplicated records, swapped cells, nonfinite numbers,
   lost quiet reads, truncated records, wrong types and changed history.

The unit is a fresh matched run per network, thread count and seed. Count each direct reference
once. The owners, networks in a block, ticks, channels and samples are not extra replicates.
Do not compare random draws across thread counts. Report exact agreement counts, totals and
per-setting mean and sample standard deviation of the reference counts across five seeds.
Use the last two seeds as held-out checks. Do not tune on the five seeds.

## Additional NEST build

Repeat the same NCP schedule on NEST 3.11.0, Python 3.11.13 and NumPy 2.4.6.
Use a separately built PyO3 0.30.1 module for each interpreter. Keep each installation's
results separate, including its pilot and any failures. Do not compare event values across
versions. Do not count the same seeds as ten independent draws. The MUSIC arm stays on 3.10.0.

## Separate MUSIC link

The [older study](../music-threads/README.md) already showed repeated trains. Test its
prediction at 128 cells and 100 ms with five new seeds 20261281 through 20261285. For each
seed run one, then two NEST threads. Use the Brunel builder, one connection per channel,
the same grid, a 1 ms MUSIC tick, two local MPI ranks and the existing receiving callback.
Compare the receiver with the **same run's** recorder. For each case, also send that recorder
through a Python MUSIC output port to the same peer in a separate two-rank job. This control
bypasses the NEST output proxy. It need not use the same callback order or internal buffers.
Neither job carries NCP frames.

Use integer channel IDs starting at zero and the 0.1 ms grid. Reject nonfinite times and
errors above 0.00005 ms from a grid point. Count missing and extra events with multiplicity,
whole trains equal at the assigned channel, distinct trains and agreement with the prior
prediction `T * (i // T + 1) - 1` for channel `i` and thread count `T`. Require nonempty
records. An exact link has zero missing and extra events, not merely equal totals or a good
permutation. Report each setting separately across five runs as above. The replay is paired,
not another independent trial. Do not infer the responsible component from these two paths.

## Stop rules

Run small end-to-end setup cases first with seed 101. Keep them outside the five blocks.
Use 120 seconds per process or job, no retry or replacement. On a launch or data error keep
the failed case and diagnostics. Continue the schedule where possible. A partial schedule
cannot pass. A MUSIC mismatch returns a failure after recording all comparisons. It cannot
invalidate or support a comparison on another link. No latency, throughput, hardware,
biological, cross-installation or release conclusion follows from these checks.
