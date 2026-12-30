# What do the Python and Rust owners return from NEST?

**Both returned the direct NEST reads on each tested configuration.** We checked the available readings, not just end-of-run spike counts. Neither check measured speed. Read the [guide](../../../docs/NCP-2-NEST.md) for the spike format, the four routing layouts and the electrical coupling boundary.

On 28 December 2026 we used [SDK `52716db`](https://github.com/sepahead/NCP/commit/52716db0f7448b1caf7ddc1bb9ddd788d34f69a0), wire 2, Python `2.0.0rc8` and Rust `2.0.0-rc.8`. The computer was an Apple M4 Max running macOS 26.5.1. We built a separate debug module with Rust 1.99.1 and PyO3 0.30.1 for each interpreter. The Rust `ncp::Owner` calls PyNEST on the process main thread. Both arms use the same Python client. One kernel uses one process and one MPI rank or a non-MPI build.

| NEST | Python | NumPy | NEST execution | Rust module SHA-256 |
| --- | --- | --- | --- | --- |
| 3.10.0 | 3.11.15 | 1.26.4 | OpenMP, Open MPI 5.0.10, MUSIC 1.2.1 available | `1880062c142b56f068ae298e3d0033b0dd78f61d8fdb9d74889e61e19149c89a` |
| 3.11.0 | 3.11.13 | 2.4.6 | OpenMP wheel without MPI or MUSIC | `dd63da1692e51eca4be7971b5d4fe9114ac6b54f212e05818936a1ece001cc60` |

We used a 0.1 ms grid and a 1 ms read interval. We verified the native thread and virtual process counts, not only an environment variable. Each condition has its own direct reference. Changing the thread count can change the assignment of random draws. Reusing seeds does not give ten independent seeds. Matching either local reference does not require identical event times across installations.

## Precise events and plastic synapses

This is an RC8 repeat of the NCP part of the [paired owner plan](../rust-owner/PROTOCOL.md). The [earlier records](../rust-owner/README.md) remain separate. We did **not** rerun the MUSIC link. The two networks each had 128 cells. Each arm had a separate process per network. The client sent both requests before waiting for either reply. We used seeds 20261271 through 20261275. The last two were reserved checks.

| Build | Conditions | Reads matched per owner | Reference spikes | Positive offsets below 0.1 ms | Spike-quiet reads | Voltage samples |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 3.10.0 | 20 | 2,000 / 2,000 | 20,394 | 12,754 | 434 | 2,534,400 |
| 3.11.0 | 20 | 2,000 / 2,000 | 20,394 | 12,754 | 434 | 2,534,400 |

The following reference counts apply separately to each build. Each mean and sample standard deviation (SD) uses **five seeds**. Each seed contributed 100 reads and 126,720 voltage samples per model and thread count. The available voltage grid was identical in size in every case. The owner arms do not double these counts.

| Model | NEST threads | Spikes | Mean ± SD per seed | Reads without spikes | Mean ± SD per seed |
| --- | ---: | ---: | ---: | ---: | ---: |
| `iaf_psc_exp_ps` | 1 | 6,367 | 1,273.4 ± 7.266 | 48 | 9.6 ± 0.894 |
| `iaf_psc_exp_ps` | 2 | 6,387 | 1,277.4 ± 4.930 | 47 | 9.4 ± 0.894 |
| `brunel_stdp` | 1 | 3,820 | 764.0 ± 2.345 | 170 | 34.0 ± 1.871 |
| `brunel_stdp` | 2 | 3,820 | 764.0 ± 1.414 | 169 | 33.8 ± 1.789 |

The [raw reader](../rust-owner/checks.py) compares whole with stepped simulations without read numbers. It compares each owner to stepped NEST with read numbers. For each device it matches cell, step and the binary64 word of each offset or voltage, including signed zero. It preserves multiplicity but does not require a particular within-read order. A spike-quiet read can contain voltage samples. The checks include one actual lost reply, foreign-thread refusal and execution history controls on excluded pilot inputs.

## G1: two electrically coupled cells in one kernel

The [plan](PROTOCOL.md) fixes the currents, seeds, waveform relaxation settings, outcomes and stop rules. The measured [driver](study.py) reused the two RC8 owner modules above. Each condition used five new processes: disconnected direct, connected direct whole, connected direct stepped, connected Python owner and connected Rust owner. Direct stepped is the reference. Both cells used virtual process 0 with one thread. They occupied separate virtual processes with two threads. G1 recorded the sorted pair, not the assignment by cell.

| Build | Five-arm conditions | Reads matched per owner | Reference spikes | Spike-quiet reads | Voltage samples |
| --- | ---: | ---: | ---: | ---: | ---: |
| 3.10.0 | 10 | 1,000 / 1,000 | 50 | 950 | 19,800 |
| 3.11.0 | 10 | 1,000 / 1,000 | 50 | 950 | 19,800 |

Cell 1 received a constant input. Cell 2 received no external input. The effect is the largest absolute difference in cell 2 voltage with and without the connection. It is **not** the error between NCP and NEST. The peak ranged from 1.605896 to 1.623675 mV. These are five chosen conditions, not five stochastic estimates of a population mean. Each row below describes each build and thread setting separately. The displayed values coincided.

| Input (pA) | Seed | Reference spikes | Peak change (mV) | Time of peak (ms) | Role |
| ---: | ---: | ---: | ---: | ---: | --- |
| 170 | 20261291 | 4 | 1.623675 | 80.7 | Initial |
| 185 | 20261292 | 5 | 1.616271 | 71.1 | Initial |
| 200 | 20261293 | 5 | 1.615966 | 90.1 | Initial |
| 215 | 20261294 | 5 | 1.606583 | 81.6 | Held out |
| 230 | 20261295 | 6 | 1.605896 | 96.5 | Held out |

Both directions of the electrical edge were present at weight 0.5. We found no reported convergence failure. Each cell supplied one voltage at steps 1 through 990. The last available sample was at 99 ms. We did not fill the last millisecond of a 100 ms run. The reader checks both starts and returns for 100 accepted steps per owner. It links each event to a request, session, nonce, process, thread and model clock. A declined request does not count as an advance.

**Follow-up observation.** In every condition the disconnected pair had the same per-cell spike totals as the connected pair. Cell 2 emitted no spikes. No cell 1 spike fell at the same grid step in both arms. At 230 pA the last spike moved from 92.3 to 95.8 ms. We did not register this timing comparison as a separate endpoint. See the [recorded traces](../../../docs/NCP-2-NEST.md#keep-a-gap-junction-inside-the-solver).

**Pilots and limitations.** The first G1 pilot stopped before simulation. An import selected another benchmark's driver. We fixed the import order and checked both module paths. The second pilot closed a pipe twice on Python exit after 3.10.0 steps. We assigned one owner to the descriptor. Neither failed attempt contributed a measured row. The third pilot used 205 pA, seed 101 and two threads on each installation. We kept its code unchanged for all measured conditions. No measured input was replaced. These records check observations, not the numerical accuracy of NEST, separate voltage solvers, biological validity, hardware control or release readiness.

## Verify the retained records

Run from the repository root with Python 3.11 or later. No NEST installation or third-party Python package is necessary.

```sh
study=benchmarks/nest-campaign/gap-owner
for mode in -IBS -OIBS; do
    python3 "$mode" "$study/replay.py"
    python3 "$mode" "$study/controls.py"
done
```

- [Record list](records/SHA256SUMS): the [reader](replay.py) pins the digest of this list. The [controls](controls.py) change an event, a read, a setup or a history **after** reading the original records. A checksum alone cannot pass these controls.
- [Paired manifest](records/owners.json) and [compact rows](records/owners.jsonl.xz): all four arms retain every spike row, voltage counts, normalized voltage digests and original capture identities. The full private raw checks compared all voltage words before compaction. The compact rows cannot reconstruct a voltage trace or independently prove a process start. Use `replay.py --check-sources` on the evidence checkout to verify all 45 measured source hashes. Later code can legitimately differ.
- [G1 archive](records/gaps.zip): all measured direct reads, complete NCP client recordings, execution histories, setups, solver logs, process receipts, plans and results. Only the explicit roster is accepted. The independent reader decodes the six columns without NumPy. The SDK checks the recordings. These are local observations, not authenticated reports from another machine.

## Run again

1. Keep this evidence checkout. Use a second, clean checkout of `52716db0f7448b1caf7ddc1bb9ddd788d34f69a0` for the paired run.
2. Run the [paired owner commands](../rust-owner/README.md#run-the-paired-checks) with Rust 1.99.1 and both environments above. Use fresh, separate output and build directories. Retain each `paired` directory and its `libnest_owner` module. Do not rerun MUSIC for this comparison.
3. Return to this evidence checkout. It must contain the measured owner and harness sources. The G1 launcher checks them against the SDK revision in Git. For each build, set `PYTHON`, `NEST_VERSION`, `lib` and a new absolute `out` directory. Use the corresponding Rust extension from step 2.

```sh
set -eu
study=benchmarks/nest-campaign/gap-owner
mkdir "$out"
run_gap() {
    "$PYTHON" "$1" "$study/study.py" "$2" "$out/$3" --lib "$lib" --nest-version "$NEST_VERSION"
}
run_gap -IB pilot pilot
run_gap -IB check-pilot pilot
run_gap -OIB check-pilot pilot
```

4. Complete both pilots before measurement. For each build restore the same variables and function. Run 3.10.0 first.

```sh
run_gap -IB run measured
run_gap -IB check measured
run_gap -OIB check measured
```

5. Keep failed attempts and all original inputs. Never replace the records in this checkout. [The exporter](retain.py) accepts a new destination, then the paired 3.10.0 and 3.11.0 directories, then both measured G1 directories. Use the 3.11.0 environment with NumPy. It reads both sets without running the simulators. The exporter requires matching source files and the same SDK ID. A rebuilt binary, new opening or new process can give a different archive hash.
