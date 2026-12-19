# Can an intact event appear in the wrong reply?

Fixed design for a development experiment, 19 December 2026. Previous whole-run results,
including failures of other links, were available. Keep all trials and failures. The
question concerns delivery through the NCP 2 revision 7 host and owner programs.
The [prior test](PROTOCOL-CONTENT-5.md) joins all replies before comparing events.
If a record arrives one step late, an agent can respond to the wrong measurement even
when that comparison passes. Compare the device read on each step. An event time and
the step that first exposes it to the application need not coincide.

## Inputs and selection

Use the [eight networks](harness/networks7.py) and [original builders](harness/networks.py)
at `4dc4746c440ec8e4ca75b5f068ce00d634f69ae7`. Keep the NCP SDKs, contract and
[harness owner](harness/ncp2_owner7.py) from that source. Record the added programs
and prove byte identity against a separate export before launching the full study.
No changed package is a substitute. Use NEST 3.10.0, Python 3.11 and NumPy 1.26.4.

- Use 1,000 cells each for alpha, brunel, aeif, hh, izhikevich, gif, precise and
  brunel_stdp. Add brunel at 10,000 cells. This includes fixed connections and
  spike timing dependent plasticity. Record spikes from all cells and membrane
  potential from the first 20. Use a 0.1 ms grid. Simulate 2,000 ms per run.
- Cross each setting with 1, 2, 4 and 8 NEST threads and with exchange intervals
  1 and 5 ms. Use eight blocks of all 72 settings, 576 matched trials.
  In block `b` from 0 to 7, use the integer NEST seed `20261220 + b`.
  Set the number of OpenMP threads before imports. Rebuild on every run.
- Order settings in each block by the hexadecimal SHA-256 digest of ASCII text
  `block/network/cells/threads/interval`, using decimal integers and no final newline.
  This order spreads configurations over time. It is deterministic, with no
  random sampling claim. Set no simulator seed from the system clock. Do not select
  seeds after observing results or use the number of spikes as a sample size.
- In order, run direct NEST in one call, direct NEST in steps with device clears,
  the Python host with a Python NEST owner, then the Rust host with a Python NEST
  owner. Use a fresh process for each arm. The two hosts use pipes. A trial ends at
  the first failed arm or value check. Keep its failure and continue the schedule.
  The time limit is 900 seconds for each arm. An interrupted launch, missing file or
  incomplete block has no positive result. A resumed run starts at the next
  unrecorded setting. Keep separately any interrupted case. Record development
  trials separately from all 576 scheduled cases.

## What counts as an error

Compare against the recorder and meter, not a reconstruction from the expected rate.
Use the same construction, seed, number of threads and step size for a comparison.
Do not require the same random process for different thread counts. Compare these
conditions separately for each network and setting.

1. Direct stepped output must agree with direct one-call output as a whole-run
   multiset (one occurrence for every repeated record). If that fails, the two
   simulator routes differ. No host earns equivalence to both.
2. Each host must return the same multiset **in each reply** as the direct stepped
   run for spikes (cell, grid step, floating offset in ms) and voltage (cell,
   grid step, floating reading in mV). Compare full binary64 representations
   including signed zero. Compare arrays of values directly. Digests bind the
   results for later review. Never replace the event comparison by digest equality.
3. Require the exact number and types of fields, finite readings, valid cell
   and grid domains, all response boundaries and the full recording. Check
   NEST spike counts against its local counter, the totals at finish, child
   exits, missing data and extra bytes. Keep failures even when a count matches.
   Test the reader with a moved event, a missing or repeated event, a changed
   step or sender, one bit in each floating column, signed zero, nonfinite data,
   a different sample length, empty or truncated data, extra bytes and reorderings.

Report per-setting means, sample standard deviations (divisor seven), medians,
minima and maxima over the eight runs. Record exact totals separately. Preserve
the full schedule, per-arm summaries, source hashes and all failing records.
An exact match concerns these recorded values and the recorder schedule.
It cannot validate individual unobserved cell states, a biological theory,
future stochastic draws, a hard deadline or another installation. No throughput
claim or statistical significance test follows from this experiment.
