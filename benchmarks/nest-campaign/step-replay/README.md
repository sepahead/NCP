# Can an agent use the right measurement at the right step?

A controller makes one decision after each reply. A spike sent one step late can
change that decision even if the final recording is intact. We tested the **contents
of each reply** against a direct read of the NEST devices at the same point in a
stepped run. All 576 trials matched for the Rust and Python clients. A separate
comparison with a single uninterrupted simulation matched after pooling the replies.

These are results of [content protocol 6](../PROTOCOL-CONTENT-6.md) with the revision 7
code at `4dc4746c440ec8e4ca75b5f068ce00d634f69ae7`. The [earlier test](../PROTOCOL-CONTENT-5.md)
compared pooled records. It did not check which reply carried an event. Neither study
measures a delivery deadline. The [timing study](../PROTOCOL-6.md) has its own results.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../../../docs/figures/ncp2/ncp2-reply-boundaries-dark.svg">
  <img src="../../../docs/figures/ncp2/ncp2-reply-boundaries-light.svg" alt="The average spike count changes over twenty replies. Moving a spike from reply 12 to 13 changes a seven-spike decision even though the total stays 38. Voltage samples first appear in reply 2." width="1050">
</picture>

## What we measured

In each trial the simulator ran for 2,000 ms on a grid of 0.1 ms. The two clients used
the same Python owner in separate new processes. A single client exchanged requests
with one owner over pipes. Each host received the following records across the study.

| Quantity | Count per host | Unit of comparison |
| --- | ---: | --- |
| Step replies | 691,200 | 288 trials with 2,000 replies and 288 with 400 |
| Replies with no spikes | 6,766 | A present reply with three empty spike columns |
| Spikes | 88,228,392 | Cell, grid index and 64 bits of the offset in ms |
| Spike offsets with bits different from positive zero | 13,523,581 | A subset of the spikes, including any negative zero |
| Voltage samples | 230,284,800 | Cell, grid index and 64 bits of voltage in mV |

The largest reply had 8,263 spikes. It is an observed maximum. It cannot size a
buffer for a different simulation. The hosts share a reference and the same owner
implementation. Do not count them as two independent samples.

We measured all cells for spikes. The meter sampled **only the first 20 cells**.
Each produced one visible reading at each time index 1 through 19,990. That is
399,800 readings per run. In this setup the final 1 ms was unavailable at shutdown.
No values were invented for that interval. We did not record every state variable,
synaptic weight or external drive.

### Compare settings at fixed input size and time step

With 1,000 cells, four NEST threads and a 1 ms exchange interval, each row below
contains eight runs. We report the number of spikes per two-second simulation. The
sample standard deviation (SD) uses divisor seven. The last column is the mean number
of replies that had no spikes. These data describe the workload the clients received.

| Model | Mean | SD | Median | Range | Mean quiet replies |
| --- | ---: | ---: | ---: | ---: | ---: |
| Brunel with fixed weights | 116,883.750 | 42.291 | 116,899 | 116,817–116,945 | 15.625 |
| Brunel with plastic excitatory weights | 130,421.125 | 120.291 | 130,395 | 130,272–130,602 | 15.750 |
| Precise spike time | 211,519.625 | 53.069 | 211,523.5 | 211,450–211,618 | 7.625 |

See [all 72 settings](results/settings.csv) and [all 576 observations](results/observations.jsonl).
For eight values, sum the values and divide by eight to get the mean. Sum the squared
distances from that mean, divide by seven and take the square root to get the SD.
Sort and average positions four and five for the median. Use the smallest and largest
observations for the range. Means and SDs are rounded to three decimal places only
for display. No sample variance formula turns the steps within a trajectory into
independent simulations. The differences between these rows do not estimate a causal
effect of a protocol on a neural network.

### Why use four runs per trial?

1. A direct, uninterrupted NEST run checks what happens without repeated returns to Python.
2. A second direct run calls the simulator once per interval and clears both devices.
   It reads the fields directly. The resulting device reads define the reference for
   each reply. Comparing their union with the first run tests whether stepping changed
   recorded content.
3. [The Python client](observe.py) checks the schema of each array, reads its bytes and
   preserves each reply. [The Rust client](../harness/ncp2-rust7/examples/by_reply.rs)
   repeats this process with a separately built decoder. We compare each to the
   stepped reference. A disagreement is a failed comparison even if totals agree.
4. [The Python reader](compare.py) verifies the shapes and the domain of every observation.
   It sorts the full records by reply, cell, grid index and unsigned floating-point bits.
   This ignores the order of simultaneous deliveries but retains multiplicity.
   It checks equality of the sorted bytes. The digests of the length-prefixed columns
   identify these records afterwards.
5. The separate [Rust recount](recount.rs) reads the same four binary files per trial.
   It sorts records within a reply, checks every event, joins those direct reads and
   checks the uninterrupted run. It also checks the voltage grid for each of the 20 cells.
   Its [CSV output](results/recount.csv) agrees on all 576 trials. It shares the captures,
   the binary layout and the same observation schedule. A shared error in the network
   builder or the simulated device could affect both readers.

The binary file has one record per reply, or one for the uninterrupted arm. A record
has six columns. Each starts with the element count as a four-byte unsigned integer.
Then come the values, in little-endian order. For spikes and then for voltage the
columns are the four-byte unsigned cell identifier starting at 1, the eight-byte
signed time index and an eight-byte binary64 offset or voltage. Each column has its
own count, even when it is zero. The first 20 replies of the fixed Brunel setting
above are retained for all eight seeds in [the worked example](results/example.jsonl).

For example, case 52 uses seed 20261220. Replies 12 and 13 contain 7 and 31 spikes.
Cell 32 fires at grid index 114, or 11.4 ms, with a zero offset. It appears in reply
12. Move just that record to reply 13. The totals become 6 and 32. The combined
38 events remain identical. A controller that acts on a count of at least seven
now changes its decision at reply 12. This is a constructed error, not an observed
network fault. In the eight unaltered runs reply 12 has 7, 3, 5, 6, 3, 5, 4 and 3
spikes. Their mean is 4.5. The voltage example is different. Index 1 is 0.1 ms,
but the first 200 readings are available in reply 2. Binning by time alone would
assign them to the wrong observation.

## Decisions, failures and limits

- **Why these networks?** We kept every configuration of content study 5 so a change
  in scope could not explain a better comparison. Seven neuron models distinguish
  grid and precise times, stochastic firing and different current or conductance
  dynamics. A separate excitatory spike timing dependent plasticity condition tests
  changing weights. The 10,000-cell condition tests a larger payload. A change of
  interval also changes the recurrent delay in these builders. It cannot isolate
  the transport cost. See [the builders](../harness/networks7.py).
- **Why eight seeds?** Three blocks could hide an unusual seed. Eight increases the
  range of tested trajectories within the available run budget. There was no power
  calculation, stopping test or estimate of future failure probability. We used all
  settings in every block. The plan orders them by a deterministic digest of the
  setting and block number. This spreads the order without assuming independent draws.
  We control the seed, threads and build within a trial. Different thread counts can
  change random streams. Do not demand identical neural histories across them.
- **Which clock?** A cell can fire before its recorder exposes the event. Assigning
  spikes by timestamp would test a different condition. A delayed or missing reply
  also differs from an empty device. The trial requires all scheduled replies.
- **Pilot failure.** At seed 20261219, 1,000 Brunel cells, two threads, 1 ms steps,
  the initial direct reader rejected the first quiet interval. Empty integer device
  fields had type float64. We observed the same empty type on the meter. We allow
  conversion of an empty vector and check every nonempty integer column before
  conversion. Both clients and the corrected direct runs then agreed on 116,919 spikes
  and 399,800 samples. Three more development trials used this seed with the precise,
  plastic and large networks. These four pilot comparisons have no place in the 576.
- **Thread control.** The installed NEST reports that it ignores `OMP_NUM_THREADS`.
  The builder also sets `local_num_threads` explicitly after each kernel reset.
  The direct reader checks that value and the seed. The Python owner uses the same
  builder. No assumption about simultaneous CPU residency enters the comparison.
- **What could overturn this result?** A different reply boundary, one changed bit
  or a single unexpected repetition suffices. Controls move an event to a later
  reply, first checking that the pooled comparison still passes and then requiring
  the per-reply check to fail. The two modalities are challenged separately. The
  positive control permutes events within a reply. All 21 changes and ten separate
  changes to the report reader are exercised in ordinary and optimized Python.
- The [design](../PROTOCOL-CONTENT-6.md) predates the scheduled runs. The team could
  inspect the code, development data and earlier whole-run results. This is a
  development comparison. There is no blinded confirmation or verification of
  physiological fidelity. A campaign with changed packages needs its own record.

## Repeat the experiment

We ran on an Apple M4 Max, macOS 26.5.1 arm64, NEST 3.10.0, Python 3.11.15,
NumPy 1.26.4 and Rust 1.99.1. We used the compiler's optimized profile and locked
dependencies. [The plan](results/plan.json) includes the host binary digest. A new
install path or compiler may change the binary. The exact executable we ran is a
local build. There were no timed performance claims. The command durations in the
records include imports, process creation and writing local observations.

First check the retained observations from the repository root. This needs only
Python 3.11 or later with its standard library.

```sh
study=benchmarks/nest-campaign/step-replay
python3 -IBS "$study/analyze.py"
python3 -OIBS "$study/analyze.py"
```

To run the simulations, start at the repository root with a Python interpreter
`NEST_PYTHON` that has the specified dependencies. Keep about 30 GB free. Materialize
the original code and copy only the five new source inputs listed below, including
the protocol. Also copy the list itself. Verify all
38 files in the exported source before running. The stable SDK version number alone
does not identify the source bytes.

```sh
set -eu
project=$PWD
work=$(mktemp -d)
mkdir "$work/source"
rev=4dc4746c440ec8e4ca75b5f068ce00d634f69ae7
git archive "$rev" > "$work/source.tar"
tar -xf "$work/source.tar" -C "$work/source"
base=benchmarks/nest-campaign
study=$base/step-replay
host=$base/harness/ncp2-rust7
mkdir -p "$work/source/$study" "$work/source/$host/examples"
cp "$base/PROTOCOL-CONTENT-6.md" "$work/source/$base/"
cp "$study/run.py" "$study/compare.py" "$study/observe.py" "$study/inputs.sha256" "$work/source/$study/"
cp "$host/examples/by_reply.rs" "$work/source/$host/examples/"
cd "$work/source"
shasum -a 256 -c "$study/inputs.sha256"
export CARGO_TARGET_DIR="$work/build"
cargo build --manifest-path "$host/Cargo.toml" --locked --release --example by_reply
cargo clippy --manifest-path "$host/Cargo.toml" --locked --release --example by_reply -- -D warnings
"$NEST_PYTHON" -s "$study/compare.py"
"$NEST_PYTHON" -Os "$study/compare.py"
"$NEST_PYTHON" -s "$study/run.py" "$work/full" "$work/build/release/examples/by_reply"
cd "$project"
rustc --edition 2021 -D warnings -O "$study/recount.rs" -o "$work/recount"
"$work/recount" "$work/full" > "$work/recount.csv"
cmp "$work/recount.csv" "$study/results/recount.csv"
```

Use `run.py` with `--development` and a separate output directory to repeat the
three later pilot trials. The installed [input list](inputs.sha256) identifies the
sources, including the two SDKs, the simulation builder and the owner. During the
reported study the exported tree included the old command-line and conformance
readers. Neither of those readers calculated the results.

On the original capture directory, `readback.py CAPTURE EMPTY_OUTPUT_DIR` checks
the original plan, status and elapsed time records and recomputes the direct
comparisons. It emits [digests of the 2,304 binary files](results/captures.sha256)
and the worked sample. Fresh runs have their own start times and durations. For
those runs compare the scientific columns of the recount and the per-reply digests
in each `observation.json`. A different concurrent event order can change a raw
digest. The full 24 GB of local files are outside this repository. A digest alone
cannot reconstruct a file.
