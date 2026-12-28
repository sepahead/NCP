# Recover a simulated command from a damaged export

A dashboard says the requested acceleration was **+5.0 m/s²**. The exported spike counts say **−1.4 m/s²**. The analyst knows that one group of columns can be stale, but not which one. Which command did the simulator request?

For the [specified CREBAIN route](https://github.com/sepahead/crebain/blob/89ef72fe93ef155a39794dee6f580e0a23848308/integrations/ncp2-routes/examples/many-to-many.json), **one extra field with 52 values is necessary and sufficient**. It fits in six bits. Keeping the low six bits of the command does not work. Keeping all seven bits also works and is simpler if space permits. These are field widths in a packed export. They make no difference to the size of an NCP frame or to one-byte storage.

<a href="../../docs/diagrams/ncp2-export-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../../docs/diagrams/ncp2-export-dark.svg">
  <img src="../../docs/diagrams/ncp2-export-light.svg" alt="The two requests encode as 36 and 100. Their lower six bits both give 36. Reserving label 51 for the upper limit distinguishes them. A west-world reading is needed too." width="100%">
</picture>
</a>

**Scope.** This is an offline check of selected columns **after** verifying the original recordings. In this example `wrist` is a name for the east drone's x axis, not a joint. NEST generates spikes. CREBAIN simulates the body. The target is the **requested** acceleration, not the applied value, motion or completion. The reader does not send commands, authorize retries, correct a live session or replace the original recordings. It is not a security or safety mechanism.

## Try the two possible answers

The row has five integers: inhibition `u`, the east and west readings of the same drive neuron, the requested command `q`, and a journal label. Use [the precise export rules](PROTOCOL.md) before constructing a row. Here are two examples using the proposed label:

```sh
python3 -IBS wrist.py 14 0 0 100 36   # −1.4 m/s²; the request column is stale
python3 -IBS wrist.py 14 0 0 100 51   # +5.0 m/s²; both drive columns are stale
```

A missing, invalid, inconsistent or ambiguous row is not a recovered command. A plausible row does not prove the fault assumptions. If the plan, identities or observation window are in doubt, use the original records instead.

## Why the extra field works

In one complete window let `x,y` count spikes from drive neurons 0 and 1 and let `z` count brake spikes. The [reducer](https://github.com/sepahead/crebain/blob/89ef72fe93ef155a39794dee6f580e0a23848308/integrations/ncp2-routes/exchange.py) clips after **each** contribution. In tenths of a metre per second squared, the inhibition is `u = min(50, x + 10z)` and the last drive count is `v = min(10, y)`. Shift the zero by 50. Then `q = min(100, 50 − u + 10v)` and the request is `(q − 50) / 10`.

We checked all 51 × 11 integer pairs `(u,v)`. This is a conservative count model. It does not say NEST can produce every pair. We allow any values in **one** of four export groups to be stale. The location is hidden. The west input `w` equals `v` before an error. The journal can encode only `q`.

| Group that may be stale | What may change | What must still agree if the request column is the other possible error |
| --- | --- | --- |
| East reducer | `u,v` | West reading `w` and journal label |
| Drive channel in both worlds | `v,w` | Inhibition `u` and journal label |
| Request at the body | `q` | The input counts |
| Journal | Label | The input counts |

The first two groups overlap. They are not independent single-column errors. Two possible explanations of a report must agree where **both** retain the data. If the command itself survives both, they agree on the answer. Otherwise, either both inputs remain, or one of the first two comparisons in the table must determine `q`.

**Construction.** Give `q = 100` its own label, 51. For every other command, use the remainder after division by 51. For fixed `u`, different uncapped commands differ by a multiple of 10. For fixed `v`, they differ by at most 50. Two different uncapped commands with the same label would have to differ by exactly 51. Neither comparison permits that. The capped value cannot collide with any uncapped value.

**Lower bound.** Set `v = 0`. The commands 0 through 50 must have different labels because the surviving drive reading is the same. Each one also occurs at an inhibition `u` for which `v = 10` gives 100. Therefore 100 needs another label. This proves minimality **when the extra field is computed from the command alone**. The [Lean proof](Wrist.lean) checks the ordered clipping formula, both directions of the recovery criterion, the size and correctness of the code, the lower bound, and a failure of low-bit truncation.

**When it fails.** Without the west reading, or if both reducers can go stale together, two explanations may agree only on the journal label. All 101 commands must then have distinct labels. Adding the west field solely for this check costs more bits than the saving. Use a full copy in that case. The six-bit result assumes the existing fan-out.

## What pid-rs contributed

[Makkeh, Gutknecht and Wibral](https://doi.org/10.1103/PhysRevE.103.032149) define shared exclusions. The [pid-rs recovery result](https://github.com/sepahead/pid-rs/blob/ffb2168bca9fc6683349d9621639403dee51800f/reading/decisions.md#when-can-the-target-survive-a-false-reading) distinguishes two questions: does each surviving group identify the target, and can an observer recover the target **without knowing which group survived**? The second question requires pairwise intersections, including each group with itself. That change of question gave the two lookup tests and the label construction above. The equal-size case is related to the classical [distance criterion](https://doi.org/10.1002/j.1538-7305.1950.tb00463.x). We claim no priority for error correction, shared exclusions, or matching by agreement.

We compiled [pid-core](https://github.com/sepahead/pid-rs/tree/ffb2168bca9fc6683349d9621639403dee51800f/crates/pid-core) and evaluated its stable categorical API in [Rust](measure.rs). On the uniform 561-row table the target entropy was **3.858422 nats**. If the error location is given, every encoding, even no extra information, passes. The shared information of `q` and `(u,v)` about `q` equals that entropy. This clean check cannot choose the field.

Next, use the two critical intersections `(u,label)` and `(w,label)` as the sources and `q` as the target. A zero gap means they pass. All other intersections determine `q` directly. This reduction preserves the **zero-gap decision**, not the value for a larger family. The [reader](study.py) independently counted matching rows and checked the Rust values to `1e-10` nats. The exact decision uses integer comparisons, not a numerical tolerance.

| Extra field | Bits | Gap (nats) | Clean rows with a conflict | Ambiguous assignments in the common 439,263 changes and no-ops |
| --- | ---: | ---: | ---: | ---: |
| None | 0 | 3.102878 | 561 | 50,835 |
| Sign | 2 | 2.805035 | 555 | 37,645 |
| Remainder modulo 51 | 6 | 0.012469 | 20 | 50 |
| Low six bits | 6 | 0.008969 | 14 | 34 |
| Reserve the upper limit | 6 | 0 | 0 | 0 |
| Full copy | 7 | 0 | 0 | 0 |

The common count covers the first three groups, including unchanged assignments. The fourth group has different alphabet sizes and gave no ambiguity for any design. Across all six designs we checked **2,788,170 assignments**, including 468,435 for the proposed code. These are enumerated possibilities, not separate failures or estimated rates. The one-field test accepts low bits incorrectly for the grouped model. Requiring correction of any two columns rejects even the full-copy design. A direct comparison of clean row pairs gave exactly the same decisions as the intersection test without calculating PID.

## Did the real runs expose the difference?

**Not on their own.** On each NEST installation ten 64-step runs covered 24 of the 561 input pairs and 19 of the 101 commands. On that limited support both low-bit truncation and the proposed code passed. The counterexample comes from the declared count domain, not an observed corruption. Relying on the run sample alone would have missed it.

We used the [RC8 SDK](https://github.com/sepahead/NCP/tree/52716db0f7448b1caf7ddc1bb9ddd788d34f69a0) and [CREBAIN 89ef72f](https://github.com/sepahead/crebain/tree/89ef72fe93ef155a39794dee6f580e0a23848308/integrations/ncp2-routes). Each run used two NEST kernel processes and two simulated worlds. The Python and Rust peers recorded six sessions per run. All 120 recordings replayed. The independent scalar check read the original sender events and compared the ordered proposals with the requests and echoes. We checked all **1,280 east wrist requests**. The 3.10.0 and 3.11.0 projections matched for all ten paired input schedules. Each build had 51 requests at the upper limit and 64 at the lower limit. One run ends at 1,280 ms with observations complete through 1,279 ms. We did not fill the last millisecond with zeros. We also sent the 561 count pairs and 294 boundary cases through the actual reducer over a local NCP channel. Those 855 checks were not additional simulated ticks.

## Cost of checking one design

Mean ± sample standard deviation of five process blocks for the proposed code, in microseconds per **whole table**, not per NCP call. Each process ran one warm-up and 32 measured evaluations. Rust `Instant`, Rust 1.101.0, optimized release with thin LTO, Apple M4 Max, macOS 26.5.1. The categorical computation includes construction of its input columns and returns more information than a Boolean test.

| Method | µs per 561-row table |
| --- | ---: |
| Two route-specific integer lookups | 0.608 ± 0.029 |
| All surviving-group intersections | 59.841 ± 1.636 |
| All clean row pairs | 104.751 ± 1.764 |
| Rust categorical information calculation | 7,300.765 ± 87.090 |

The information calculation is useful for diagnosis and comparison. It is not the fastest way to make the exact decision. No package or import was added to the SDKs. The timing study does not test transport latency, competing protocols or an actuator deadline.

## Reproduce the result

Read the [fixed plan](PROTOCOL.md). The [manifest](records/inputs.sha256) binds the measured programs and [raw archive](records/exports.zip), [simulation rows](records/simulation.json), [observed support](records/observed.json), [decisions](records/decision.json), [timings](records/cost.json) and [proof reports](records/lean.txt). Run from this directory with Python 3.11 or later. The first commands do not need a live simulator or the PID package.

```sh
set -eu
out=$(mktemp -d)
python3 -IBS verify.py --unpack "$out/raw"
python3 -OIBS verify.py
(cd ../../formal && lean --version)  # Let elan install the pinned compiler first.
python3 -IBS check_proof.py          # Require a clean version report and fresh replay.
```

For a new computation set `PID_RS`, `CREBAIN` and `SDK` to **clean absolute checkout paths** at the three commits in the plan. Set `NEST310` and `NEST311` to absolute interpreter paths with the corresponding native builds. Use a new directory for each launch. Keep the records above unchanged.

```sh
export CARGO_BUILD_JOBS=2 CARGO_TARGET_DIR="$out/pid-target" RUSTUP_TOOLCHAIN=1.101.0
python3 -IBS study.py build "$PID_RS" "$out/reader"
python3 -IBS study.py study "$out/reader" > "$out/result.json"
python3 -OIBS study.py study "$out/reader" > "$out/recheck.json"
cmp "$out/result.json" "$out/recheck.json"
# Measure separately, without competing builds or experiments.
python3 -IBS study.py time "$out/reader" > "$out/cost.json"
export CREBAIN_NCP_PYTHON="$SDK/python" RUSTUP_TOOLCHAIN=1.91.1 CARGO_TARGET_DIR="$out/app-target"
python3 -IBS capture.py read "$CREBAIN" "$out/raw" > "$out/replayed.json"
cmp records/simulation.json "$out/replayed.json"
python3 -IBS capture.py run "$CREBAIN" "$out/fresh" "$NEST310" "$NEST311" > "$out/live.json"
python3 -OIBS capture.py read "$CREBAIN" "$out/fresh" > "$out/checked.json"
cmp "$out/live.json" "$out/checked.json"
python3 -IBS capture.py report "$out/live.json"
```

A new launch uses fresh session identifiers. Compare the projections, not raw session bytes across launches. The first local reader build failed because the system linker used an older LLVM than Rust. The corrected build uses the same thin-LTO setting as the pinned `pid-core` release profile. No scientific output from that failed build was used.
