# Multi-agent benchmark

How NCP 2 behaves when one program works with many others:

- **Part F, one host and many owners.** A controller sends one request to each of up to 256 owner programs per step and waits for all responses.
- **Part R, many agents and one owner in rounds.** Up to 256 agents share one simulated world, which applies one request of each agent per round, in a fixed order ([rounds profile](../../spec/NCP-2-ROUNDS.md)).
- **Part M, an MPI program as the owner.** An owner made of 1 to 8 MPI processes serves one session from its first process, rank 0.

The [protocol 1](PROTOCOL.md) baseline (pre-rev-3, 3 November 2026) and [protocol 2](PROTOCOL-2.md) (December 2026 hardened and optimized rev-7 SDKs plus Rust `Rounds`, 16 December 2026) were each fixed before their runs. They state the questions, programs, configurations, hypotheses with decision rules, and limits.

## In short (protocol 2, December 2026 SDKs)

- **One program can call 256 owners in one step in under a millisecond.** With `call_all`, a Rust host finished a round over 64 owners in **260.3 µs** and 256 owners in **1.03 ms** (**644.5 µs** with 8 threads each running `call_all`, or 2.52 µs per owner). A Python host finished 64 owners in **733.9 µs** and 256 owners in **2.98 ms** (`call_all`), 1.9 to 3.9 times faster than one thread per session or sequential calls. When every owner waited 1 ms, a 256-owner round took **2.27 ms** in Rust and **3.37 ms** in Python instead of 389–407 ms sequentially.
- **Many agents share one world deterministically, and Rust `Rounds` is 2.1–4.0x faster than Python `Rounds`.** With the `Rounds` profile, every agent received the exact same state after every round, and Rust `Rounds` (`ncp::Rounds`) and Python `Rounds` (`ncp.Rounds`) produced the exact same 64-hex SHA-256 `final_state` across all `N = 1..256` and all three blocks. Rust `Rounds` completed a 64-agent round in **749.5 µs** (vs **2,697.1 µs** in Python `Rounds`, **3.60x faster**) and a 256-agent round in **4.03 ms** (vs **16.10 ms** in Python, **4.00x faster**), beating unordered Python `arrival` at every `N`.
- **A parallel simulator couples cleanly through rank 0.** With 1 to 8 Open MPI ranks, a call added at most 3.4 µs up to 1,788 spikes per call (21 KiB) and 1.0% to 9.9% at 1 MiB (87,381 spikes per call), with 100% bit-exact spike verification.

<a href="results-2/figures/fanout_light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="results-2/figures/fanout_dark.svg">
  <img src="results-2/figures/fanout_light.svg" alt="Protocol 2 fan-out round latency across 1 to 256 owners for Rust and Python hosts, owners answering at once or waiting 1 ms, on December 2026 rev-7 SDKs.">
</picture>
</a>

<a href="results-2/figures/rounds_light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="results-2/figures/rounds_dark.svg">
  <img src="results-2/figures/rounds_light.svg" alt="Protocol 2 round latency for 1 to 256 agents sharing one owner: Rust Rounds (749.5 us at N=64, 4.03 ms at N=256) is 2.1 to 4.0 times faster than Python Rounds and faster than unordered Python arrival at every N, with identical final state to Python Rounds.">
</picture>
</a>

<a href="results-2/figures/mpi_light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="results-2/figures/mpi_dark.svg">
  <img src="results-2/figures/mpi_light.svg" alt="Protocol 2 rank-0 MPI owner call latency for 0, 1,788, and 87,381 spikes per call (~16 B, 21 KiB, and 1 MiB) across 0, 1, 2, 4, and 8 MPI ranks.">
</picture>
</a>

## Results of protocol 2 (December 2026 SDKs)

Protocol 2 ([`PROTOCOL-2.md`](PROTOCOL-2.md), SHA-256 `e707c4e0be8a…`) ran on 16 December 2026 on clean commit `93fa84a` (`worktree_clean = true`), on the power adapter with `RLIMIT_NOFILE = 65536`.
All **390 of 390** scheduled runs finished with **0 disturbed attempts, 0 failed rows, and 0 missing configurations** ([`results-2/summary.md`](results-2/summary.md), [`results-2/analysis.json`](results-2/analysis.json)).
**13 of 14 hypotheses hold** (`F1–F5`, `R1–R3`, `R5`, `R6`, `M1–M3`). `R4` missed by `0.01` at `N = 1` only (Python `rounds / arrival = 2.01` against `<= 2.0`, because December optimizations cut single-agent Python `arrival` to `20.9 µs`, while `N = 4, 16, 64, 256` all passed at `1.66, 1.62, 1.63, 2.53`).

### Part R (protocol 2): N agents and one shared owner

| Agents (N) | Python `Rounds` (µs) | Rust `Rounds` (µs) | Python `arrival` (µs) | Python `Rounds` / `arrival` | Python / Rust `Rounds` |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 42.0 | **20.1** | 20.9 | 2.01 | **2.09x** |
| 4 | 155.9 | **55.5** | 94.0 | 1.66 | **2.81x** |
| 16 | 625.8 | **203.2** | 385.7 | 1.62 | **3.08x** |
| 64 | 2,697.1 | **749.5** | 1,651.2 | 1.63 | **3.60x** |
| 256 | 16,099.0 | **4,028.4** | 6,362.6 | 2.53 | **4.00x** |

### Part F (protocol 2): one host and N owners answering at once (W = 0 µs)

| Host | Mode | N = 1 | 4 | 16 | 64 | 256 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Rust | `call_all` | 11.0 | 26.8 | 71.6 | 260.3 | 1,030.5 |
| Rust | 8 threads, each with `call_all` | 18.7 | 36.8 | 93.1 | 190.3 | 644.5 |
| Rust | plain pipes, no protocol | 4.0 | 9.9 | 34.9 | 107.8 | 421.0 |
| Python | `call_all` | 17.6 | 50.0 | 188.8 | 733.9 | 2,976.6 |
| Python | plain pipes, no protocol | 5.0 | 8.5 | 38.9 | 119.5 | 440.6 |

## Results of protocol 1 (pre-rev-3 baseline)

The runs followed the [protocol](PROTOCOL.md) (SHA-256 `f80247fb…`) on 3 November 2026, from 09:27 to 09:55 UTC, on the power adapter, at NCP commit `648f7a9` with a clean worktree. Each point is the median of three block medians, and [`results/summary.md`](results/summary.md) lists every configuration with its block range. All 13 hypotheses hold.

| # | Hypothesis | Holds | Measured |
| --- | --- | --- | --- |
| F1 | One host serves 64 owners that answer at once within one millisecond. | yes | Rust 237.6 µs, Python 716.9 µs |
| F2 | With `call_all`, owners that wait do their waiting at the same time. | yes | 64 owners that wait 1 ms: Rust 1.89 ms against 101.5 ms one call after another, Python 2.07 ms against 108.6 ms |
| F3 | Sending every request before reading the first response is faster than one thread for each session and than one call after another. | yes | 16 of 16 comparisons; at 256 owners, Rust 920.6 µs against 1712.9 and 3460.2, Python 2783.0 µs against 8041.3 and 5807.2 |
| F4 | What NCP 2 adds to each session falls as sessions are added. | yes | over plain pipes, per session: Rust 6.79 µs with one owner and 2.16 µs with 256; Python 15.50 and 9.15 µs |
| F5 | Threads that each use `call_all` on a share of the sessions help only where threads run in parallel. | yes | 256 owners: Rust 646.4 µs against 920.6 for `call_all`; Python 4190.9 µs against 2783.0 |
| R1 | In rounds, all agents agree on every round. | yes | every run passed: same state for every agent after every round, every record checked, no member excluded |
| R2 | In rounds, the world's state does not depend on the order in which requests arrive. | yes | one final state for each N across the three runs; 218 to 220 of 220 rounds arrived out of member order |
| R3 | Applied in the order of arrival, the same requests leave different states. | yes | different final states for every N of 4 or more |
| R4 | Rounds cost at most twice as much as applying requests on arrival up to 64 agents, and at most three times with 256. | yes | 1.37, 1.43, 1.45, 1.46, and 2.26 times for 1, 4, 16, 64, and 256 agents |
| R5 | A Python owner in rounds serves 64 agents at 200 rounds per second. | yes | 2605.9 µs per round, 384 rounds per second |
| M1 | The client receives exactly the spikes of all ranks. | yes | every run of part M finished without an error, so every spike matched |
| M2 | The rank-0 pattern adds little to a call of up to 1,788 spikes per call (21 KiB). | yes | 4.5 to 6.2 µs with 0 spikes/call and 4.2 to 11.0 µs with 1,788 spikes/call, for 1 to 8 ranks |
| M3 | The rank-0 pattern adds at most a fifth to a call of 1 MiB. | yes | 3.2 to 8.7 % |

### Part F: one host and N owners that answer at once

Median time of one round, in µs:

| Host | Mode | N = 1 | 4 | 16 | 64 | 256 |
| --- | --- | --- | --- | --- | --- | --- |
| Rust | `call_all` | 10.9 | 24.8 | 70.3 | 237.6 | 920.6 |
| Rust | 8 threads, each with `call_all` | 18.5 | 34.9 | 88.5 | 179.0 | 646.4 |
| Rust | one thread for each session | 18.0 | 33.2 | 154.1 | 486.5 | 1712.9 |
| Rust | one call after another | 10.6 | 45.8 | 191.4 | 809.0 | 3460.2 |
| Rust | plain pipes, no protocol | 4.1 | 10.5 | 28.7 | 102.8 | 367.2 |
| Python | `call_all` | 20.5 | 56.9 | 186.7 | 716.9 | 2783.0 |
| Python | 8 threads, each with `call_all` | 30.2 | 133.4 | 393.3 | 1154.0 | 4190.9 |
| Python | one thread for each session | 29.0 | 134.1 | 467.9 | 1776.4 | 8041.3 |
| Python | one call after another | 20.0 | 89.6 | 334.5 | 1406.0 | 5807.2 |
| Python | plain pipes, no protocol | 5.0 | 12.3 | 43.4 | 110.9 | 440.5 |

In Rust, eight threads each running `call_all` on a subset of sessions beat single-threaded `call_all` from 64 owners upward. With fewer owners, thread wakeup cost exceeded the gain. In Python, threads serialize on the GIL, so single-threaded `call_all` stayed fastest at every size. `call_all` stays single-threaded in both SDKs, and a Rust host with many sessions can split them across threads itself.

### Part R: N agents and one owner

| Agents | Rounds (µs per round) | Order of arrival (µs per round) | Ratio |
| --- | --- | --- | --- |
| 1 | 32.5 | 23.7 | 1.37 |
| 4 | 139.7 | 97.9 | 1.43 |
| 16 | 620.0 | 427.2 | 1.45 |
| 64 | 2605.9 | 1789.2 | 1.46 |
| 256 | 16,575.8 | 7326.4 | 2.26 |

With 256 agents, the owner spends most of a round encoding responses one at a time, and every response carries the whole record of the round, 32 bytes and a name for each agent (protocol, section 12).

### Part M: the rank-0 owner of an MPI program

| Ranks | 0 spikes/call (~16 B, µs) | 1,788 spikes/call (21 KiB, µs) | 87,381 spikes/call (1 MiB, µs) |
| --- | --- | --- | --- |
| no MPI | 29.9 | 50.3 | 953.7 |
| 1 | 34.3 | 57.7 | 1033.2 |
| 2 | 36.1 | 61.3 | 1036.5 |
| 4 | 35.1 | 54.5 | 1031.5 |
| 8 | 34.5 | 59.8 | 984.3 |

### Deviations and notes

- The schedule was written at 09:17 UTC on battery, as `validity.json` records. The runner waited for the power adapter and started the first timed run at 09:27.
- Twelve attempts were disturbed when the two system clocks drifted by 0.8 to 6.6 s (counted as sleep), and the runner repeated them. Two sequential block-0 runs over 256 owners waiting 1 ms (one per host) stayed disturbed after three attempts and are excluded (protocol, section 6). Those two configurations rest on blocks 1 and 2, and no hypothesis uses them.
- The 1 ms owner wait took about 1.5 ms (1,514.8 µs for one plain pipe), compared with 1.3 ms in pilot runs.
- No run failed.

## What the results do not show

Section 11 of the protocol lists the limits: one computer and one operating system, echo/sleep owners, only the Python implementation of the rounds profile (Rust `Rounds` parity was added later on commit `3d9e213`), all MPI ranks on one computer, and no competing system.

## Files and how to repeat it

- [`results/`](results/): `schedule.json` (order, commit, protocol digest), `validity.json` (checks and environment), `runs.jsonl` (every attempt), `analysis.json` and `summary.md` (from `analyze.py`), and `figures/` (from `figures.py`).
- [`run.py`](run.py), [`analyze.py`](analyze.py), [`figures.py`](figures.py), and [`harness/`](harness/).

```sh
python3 benchmarks/multi-agent/run.py RESULTS_DIR --python python3.15 --mpi-env CONDA_ENV
python3 benchmarks/multi-agent/analyze.py RESULTS_DIR
python3 benchmarks/multi-agent/figures.py RESULTS_DIR   # needs matplotlib
```

The runner needs cargo, a Python 3.11 or later for parts F and R, and a conda environment with Open MPI, mpi4py, and numpy for part M (`CONDA_ENV/bin/python` and `CONDA_ENV/bin/mpirun`).
It builds the harness and the clock probe of the NEST campaign, runs the validity checks of the protocol, writes the schedule, and then runs three blocks of 125 configurations, waiting before each run for the conditions of [`../conditions.py`](../conditions.py) (macOS).
It appends each run to `RESULTS_DIR/runs.jsonl`. If interrupted, the same command resumes from where it stopped.
Put `RESULTS_DIR` outside the repository: the runner builds its programs in `RESULTS_DIR/.work`.
