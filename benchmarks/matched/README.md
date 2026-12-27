# Matched calls on one computer

Run three different experiments. Do not combine their timings or treat them as a release gate.

| Study | Question | Fresh trials | Measured calls or ticks |
| --- | --- | ---: | ---: |
| [World](PROTOCOL.md) | What does an exchange cost for one batched, stateful transition? | 600 | 720,000 |
| [Graph](EXTENSIONS.md#topology) | Can multiple kernels and worlds keep the correct order with one or four workers? | 108 | 108,000 |
| [Spikes](EXTENSIONS.md#python-spike-comparison) | Does the H5 ordering hold with every spike checked? | 162 | 810,000 |

The world uses equal application work across layers. It tests one mutable owner, not 64 independent owners. Only the SDK rows compare the full exchange between carriers. The graph uses the SDK scheduler, not a network. The spike comparison retains the old workload and distinguishes plain controls from those with integrity checks.

## Pilot and measure

Use macOS or Linux, Python 3.11 or later and Rust 1.89 or later. Use a short path for local IPC. Run these commands from the repository root. Keep all output outside the checkout.

```sh
set -eu
export CARGO_BUILD_JOBS=2
work=$(mktemp -d /tmp/ncp.XXXXXXXX)
python3 -m venv "$work/env"
py="$work/env/bin/python"
"$py" -m pip install -r benchmarks/comparison/requirements-run.txt
lab=benchmarks/matched
"$py" -IB "$lab/test_matched.py"
"$py" -OIB "$lab/test_matched.py"
cargo clippy --release --locked --all-targets --all-features --manifest-path "$lab/rust/Cargo.toml" -- -D warnings
for s in world graph spikes; do
  "$py" -IB "$lab/run.py" smoke "$work/$s-pilot" --study "$s"
  "$py" -OIB "$lab/run.py" smoke "$work/$s-pilot" --study "$s" --check
done
```

`setup` runs a smaller world pilot without the checked and shared-memory arms. It still needs the integrated build. It cannot replace `smoke`. The primary workers are [Python](worker.py) and [Rust](rust/src/main.rs). The [Python extension](spikes.py) imports the historical responders, not the old size-only validator. The world uses the [same contract](world.json) with and without the optional queue. The ordinary owner already checks request schemas.

Use a clean committed revision. Complete the applicable project gates first. Stop other benchmarks, builds and large jobs. Keep the machine awake. Use the interpreter and output root from the pilot. Run the studies in order, not in parallel.

```sh
for s in world graph spikes; do
  "$py" -IB "$lab/run.py" measure "$work/$s" --pilot "$work/$s-pilot" --study "$s"
  "$py" -OIB "$lab/run.py" measure "$work/$s" --study "$s" --check
done
```

The [runner](run.py) builds a release executable with a lockfile. A measurement requires a matching successful pilot. The [reader](experiment.py) rebuilds the order, digests, run statistics, paired comparisons and H5 decisions. A valid run can **fail H5**. A nonzero exit signals a failed or incomplete campaign, or invalid evidence. Do not resume it. Keep that directory and record the reason before a new attempt.

Retain `schedule.json`, `runs.jsonl`, `end.json` and `summary.json` together for each pilot and measurement. Keep `worker.log` for local diagnostics. Inspect it for private paths before sharing it. A missing process result can follow an application start. The runner does not infer its execution verdict.

The schedule identifies the checkout, selected inputs, compiled binary, Python packages and toolchain. Use that source revision for readback. A digest identifies bytes, not the person who produced them. Keep the platform and load records with the results. A laptop can throttle even at low load.

## Draw the measured results

Use a separate environment for plotting. The pinned rendering stack also reproduces the earlier figures. Plot only after the checks above. Each panel uses all six runs per setting. The ranges show variation, not deadline bounds.

```sh
python3 -m venv "$work/plots"
plot="$work/plots/bin/python"
"$plot" -m pip install -r benchmarks/comparison/requirements.txt
for s in world graph spikes; do
  "$plot" -IB "$lab/plot.py" "$s" "$work/$s" "$work/$s-figures"
done
"$plot" -IB scripts/gen_ncp2_figures.py --check
python3 -IB scripts/gen_diagrams.py --check
```

[Plot source](plot.py) · [Revision and historical replication instructions](REPLICATION.md)
