# Comparison benchmark

How long one call takes with NCP 2, with NCP 1.0.1, and with other ways for two programs on one computer to exchange a request and a response: gRPC, ZeroMQ, Zenoh, HTTP/1.1, and a raw pipe without a protocol.

The [protocol](PROTOCOL.md) was fixed before the timed runs (SHA-256 `e711a417…`, in [`PROTOCOL.sha256`](PROTOCOL.sha256)).
It fixes the workload, the 24 arms, the design, the validity checks, the hypotheses with their decision rules, and the analysis.
The validity checks passed: the Rust and Python tests, the shared conformance vectors, the model conformance of both owners, differential fuzzing of 200,000 frames, and a short run of every configuration.
The 276 timed runs ran on 23 October 2026 from 18:28 to 18:37 UTC, three blocks in a shuffled order, on an Apple MacBook Pro (Mac16,5, M4 Max) with macOS 26.5.1, Rust 1.99.1, and Python 3.15.0, on battery power in High Power Mode.
No run failed. Other programs were running: the one-minute load average before a run was 2.8 to 5.3.

Each call sends a small request and receives N spikes back in the response (12 bytes per spike: ~16 B, 1.5 KiB, 21 KiB, and 1 MiB).
Each value is the median of the three block medians, and ranges show the smallest and largest block median.
All values are in [`results/summary.md`](results/summary.md).

<a href="results/figures/calls_light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="results/figures/calls_dark.svg">
  <img src="results/figures/calls_light.svg" alt="Call time of every arm for Rust and Python at 0, 127, 1,788, and 87,381 spikes per call (~16 B to 1 MiB), on log scales. Up to 1,788 spikes per call, NCP 2 is the fastest protocol in Rust, and fastest or equal in Python. At 1 MiB, protocols without an integrity check are faster.">
</picture>
</a>

## Hypotheses

All five hypotheses hold in every block.

| # | Hypothesis | Result |
| --- | --- | --- |
| H1 | NCP 2 is faster than NCP 1.0.1. | 4.2 to 165 times faster, in all 12 comparisons of language pair and N. |
| H2 | NCP 2 meets its design targets. | Rust client and owner: 9.1 µs (target 15 µs). Python client and owner: 38.6 µs at N = 0 and 56.9 µs at N = 127 (target 150 µs). |
| H3 | NCP 2 adds little to the floor. | 4.6 µs more than the raw pipe at N = 0 (limit 10 µs). |
| H4 | In Rust, NCP 2 is faster than gRPC and Zenoh. | 10 of 10 comparisons. At N = 127: 14.0 µs over a pipe and 30.8 µs over TCP, against 46.6 µs for gRPC (tonic) and 58.2 µs for Zenoh. |
| H5 | In Python, NCP 2 is faster than gRPC and HTTP. | 9 of 9 comparisons. At N = 127: 56.9 µs, against 115.1 and 126.5 µs for gRPC (grpcio, Unix socket and TCP) and 76.3 µs for HTTP/1.1. |

<a href="results/figures/versions_light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="results/figures/versions_dark.svg">
  <img src="results/figures/versions_light.svg" alt="NCP 1.0.1 and NCP 2 call times for each language pair and N, joined by lines: NCP 2 is 4.2 to 165 times faster.">
</picture>
</a>

The two versions differ in three ways that affect this time: NCP 2 needs one round trip for each call instead of two, sends spikes as typed arrays instead of JSON lists, and hashes the exact frame bytes instead of a canonical form. The benchmark measures their sum, not each one alone. The ratio grows with N, as expected when NCP 1.0.1 encodes every spike as JSON numbers.

## Exploratory results

These questions had no hypothesis.

- **Python against ZeroMQ and Zenoh.** NCP 2 is faster at 0 spikes/call (38.6 µs against 56.2 µs for ZeroMQ over `ipc` and 62.8 µs for Zenoh) and about equal at 127 spikes/call (56.9 µs, range 48.0 to 64.6, against 56.2 µs for ZeroMQ and 64.2 µs for Zenoh) and 1,788 spikes/call (67.8 µs against 65.3 µs for Zenoh and 74.9 µs for ZeroMQ). NCP 2 also checks every frame and guarantees at-most-once execution, while the others do neither.
- **Tails.** At 127 spikes/call (1.5 KiB), NCP 2 has the lowest 99th percentile in each language: 20.4 µs in Rust over a pipe (gRPC 59.0 µs, Zenoh 89.5 µs) and 67.6 µs in Python (ZeroMQ 73.2 µs, HTTP/1.1 95.9 µs, Zenoh 108.0 µs, gRPC 174.2 µs).
- **Connections.** For small frames, a Unix domain socket costs about the same as a pipe, while TCP adds about 15 µs in Rust at 0 spikes/call. At 1 MiB, the Unix domain socket is faster than the pipe (797 against 903 µs in Rust) because a macOS pipe moves at most 64 KiB per transfer.
- **1 MiB (87,381 spikes/call).** NCP 2 is slower than arms without an integrity check: in Rust, 903 µs over a pipe against 234 µs for gRPC and 287 µs for Zenoh, and in Python, 850 µs against 144 µs for HTTP/1.1 and 148 µs for Zenoh. Without the receiver's digest check (allowed by section 3, rule 5 on direct pipes and Unix sockets), NCP 2 takes 528 µs in Rust and 552 µs in Python.

<a href="results/figures/decomposition_light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="results/figures/decomposition_dark.svg">
  <img src="results/figures/decomposition_light.svg" alt="Stacked bars for Rust and Python at each N: the raw pipe floor, the rest of NCP 2, and the digest comparison.">
</picture>
</a>

The digest comparison is the difference between the NCP 2 arm and the arm without it.
At 1 MiB it agrees with the measured speed of SHA-256 on this computer: 374 µs against 354 µs for one digest of 1 MiB with `sha2` 0.11.1 in Rust, and 298 µs against 302 µs with OpenSSL 4.0.3 in Python.
At N = 0 in Python, the difference of 6.9 µs is larger than the block ranges, but two SHA-256 digests of frames of this size take about 0.5 µs (230 ns each, measured). The rest of that difference has another cause, which this benchmark does not identify.
The rest of NCP 2 includes the sender's digest, the JSON encoding and decoding, the checks of the owner and client rules, and the copies of the arrays.

<a href="results/figures/tails_light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="results/figures/tails_dark.svg">
  <img src="results/figures/tails_light.svg" alt="Median, 95th, and 99th percentile call times at N = 127 for every arm, on log scales.">
</picture>
</a>

## What the results do not show

Section 10 of the [protocol](PROTOCOL.md) lists the limits: one computer, lockstep calls by one client, call latency without real owner work, other systems on default settings, and different guarantees. NCP 2 sets 1 MiB socket buffers, while other arms keep library defaults (which affects results most at 1 MiB).

## Protocol 2

[Protocol 2](PROTOCOL-2.md) was fixed on 2 November 2026 (SHA-256 in [`PROTOCOL-2.sha256`](PROTOCOL-2.sha256)).
It repeats this benchmark on the power adapter at full speed, with the controlled conditions of NEST protocol 5 ([`../conditions.py`](../conditions.py)).
It adds gRPC over a Unix domain socket in Rust, and versions of the other arms that make the integrity check of NCP 2: each sender appends the SHA-256 digest of its message, and each receiver checks it (`BENCH_SHA256=1`).
Its hypotheses are that the results above hold again (R1) and that, with the same check and the same kind of connection, NCP 2 is faster than gRPC and Zenoh in Rust (R2) and than gRPC in Python (R3), at N of 0, 127, and 1788.

### Results of protocol 2

The 420 timed runs ran on 2 November 2026 from 23:05 to 23:18 UTC, from the clean commit `c701f56`, on the power adapter.
Before every run, a core ran at 4.03 to 4.51 GHz, and the one-minute load average was 2.25 to 4.01. No run was disturbed, and no run failed.
Other programs were running. The validity checks of section 6 of protocol 1 passed.
All values are in [`results-2/summary.md`](results-2/summary.md).

| # | Hypothesis | Result |
| --- | --- | --- |
| R1 | The results of protocol 1 hold again. | H1 to H5 all hold. NCP 2 is 4.0 to 167 times faster than NCP 1.0.1; 9.0 µs in Rust and 38.8 µs in Python at N = 0; 4.5 µs more than the raw pipe at N = 0. |
| R2 | In Rust, with the same integrity check and the same kind of connection, NCP 2 is faster than gRPC and Zenoh. | 9 of 9 comparisons. At N = 1788: 33.0 µs over a Unix socket against 77.1 µs for gRPC; 51.1 µs over TCP against 75.3 µs for gRPC and 84.8 µs for Zenoh. |
| R3 | In Python, with the same integrity check and the same kind of connection, NCP 2 is faster than gRPC. | 6 of 6 comparisons. At N = 1788: 70.2 µs over a Unix socket against 185.3 µs; 85.4 µs over TCP against 149.2 µs. |

<a href="results-2/figures/integrity_light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="results-2/figures/integrity_dark.svg">
  <img src="results-2/figures/integrity_light.svg" alt="Call time of NCP 2 over a pipe, a Unix socket, and TCP against gRPC, ZeroMQ, HTTP/1.1, Zenoh, and a raw pipe that each add a SHA-256 digest to every message, for Rust and Python at 0, 127, 1,788, and 87,381 spikes per call (~16 B to 1 MiB), on log scales. In every panel, the fastest NCP 2 arm is faster than every other system.">
</picture>
</a>

Exploratory results:

- **The same integrity check at every payload size.** In each language and at every N, the fastest NCP 2 arm beat every other system running the same check, with non-overlapping block ranges. At 1 MiB: 871.5 µs over a Unix socket in Rust (against 1,104.1 µs for Zenoh and 1,136.8 µs for gRPC over TCP), and 759.2 µs over a Unix socket in Python (against 801.2 µs for Zenoh, 829.9 µs for HTTP/1.1, and 954.1 µs for gRPC over TCP). Without the check, those systems stay faster at 1 MiB.
- **The cost of the check alone.** The raw pipe with SHA-256 at both ends took 722.5 µs more than the raw pipe at 1 MiB in Rust, and 616.2 µs more in Python. Beyond the raw pipe with SHA-256, NCP 2 over a pipe added 4.1 to 9.5 µs in Rust and 27.4 to 36.6 µs in Python up to 1,788 spikes per call, and 44.8 and 107.1 µs at 1 MiB.
- **gRPC over a Unix socket in Rust.** Without the check, it took 35.9 µs at 0 spikes/call (against 47.9 µs over TCP), but 1,199.9 µs at 1 MiB (against 258.7 µs over TCP) due to macOS's default 8 KiB Unix socket buffers, which NCP 2 raises to 1 MiB (specification 9.1, rule 8).
- **Against protocol 1 (on battery).** Of the 92 shared configurations, 68 agree within 5 % and 82 within 10 %, with a median ratio of 1.013. The largest shifts are Zenoh TCP in Rust at 1 MiB (370.5 against 286.5 µs) and Python NCP 2 pipe at 127 spikes/call (49.2 against 56.9 µs, whose blocks spanned 48.0 to 64.6 µs in protocol 1).

The SHA-256 arms add NCP 2's integrity check outside each baseline system, but not NCP 2's other guarantees (section 8 of [protocol 2](PROTOCOL-2.md)).

## Protocol 3

[Protocol 3](PROTOCOL-3.md) was fixed on 18 November 2026 (SHA-256 in [`PROTOCOL-3.sha256`](PROTOCOL-3.sha256)) and pushed in commit `36ddbd2` before its runs.
It repeats all 140 configurations of protocol 2 with revision 7 of the NCP 2 SDKs, keeping every other system at its protocol-2 build. As `../conditions.py` permits for protocols fixed after 3 November, it ran on battery in High Power mode under protocol-2 clock limits.

### Results of protocol 3

The 420 timed runs ran on 18 November 2026 from 19:04 to 19:51 UTC, from clean commit `36ddbd2`, on battery.
Before every run, a core ran at 4.00 to 4.49 GHz, and the one-minute load average was 3.09 to 7.83. The runner waited 37 minutes in total for those conditions while other programs ran. No run was disturbed or failed, and all validity checks passed.
All values are in [`results-3/summary.md`](results-3/summary.md).

| # | Hypothesis | Result |
| --- | --- | --- |
| R1 | The results of protocol 1 hold again. | **Not supported.** H1 to H4 hold: NCP 2 is 3.7 to 127 times faster than NCP 1.0.1. H5 fails in 2 of its 9 comparisons: in Python, HTTP/1.1 over TCP was faster than NCP 2 over a pipe in one block at 127 and 1,788 spikes/call (77.0 µs against 101.2 µs). |
| R2 | In Rust, with the same integrity check and the same kind of connection, NCP 2 is faster than gRPC and Zenoh. | 9 of 9 comparisons. At 1,788 spikes/call: 37.2 µs over a Unix socket against 74.6 µs for gRPC, and 51.5 µs over TCP against 74.9 µs for gRPC and 82.1 µs for Zenoh. |
| R3 | In Python, with the same integrity check and the same kind of connection, NCP 2 is faster than gRPC. | 6 of 6 comparisons. At 1,788 spikes/call: 99.8 µs over a Unix socket against 190.0 µs, and 105.0 µs over TCP against 156.5 µs. |

<a href="results-3/figures/integrity_light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="results-3/figures/integrity_dark.svg">
  <img src="results-3/figures/integrity_light.svg" alt="Call time with revision 7 of NCP 2 over a pipe, a Unix socket, and TCP against gRPC, ZeroMQ, HTTP/1.1, Zenoh, and a raw pipe that each add a SHA-256 digest to every message, for Rust and Python at 0, 127, 1,788, and 87,381 spikes per call (~16 B to 1 MiB), on log scales. In Rust, NCP 2 is the fastest at every size. In Python, ZeroMQ over ipc is faster at 0 and 127 spikes per call, and Zenoh at 1,788.">
</picture>
</a>

Exploratory results:

- **Revision 7 is slower than the SDKs before revision 3.** [`results-3/revisions.md`](results-3/revisions.md) compares each NCP 2 configuration with protocol 2. Up to 1,788 spikes/call, the median ratio is 1.21 in Rust (0.95 to 1.51) and 1.50 in Python (1.23 to 1.78): 11.0 µs against 9.0 µs at 0 spikes/call in Rust, and 65.6 µs against 38.8 µs in Python. At 1 MiB, where SHA-256 dominates, ratios are 0.99 to 1.07. Other systems stayed within 0.97 to 1.03, so the slowdown came from the SDKs. The [speed bisection](speed-by-revision/README.md) isolates nearly all of it to revision 3.
- **Where the time goes in Python.** Profiling 6,100 pipe calls at protocol 2 and revision 7 shows about 36 percent more function calls per side. Revision 3 rewrote both SDKs as pure state machines for model checking, adding `dataclasses.replace` copies, full message validation (`check_request`, `check_response`), extra layers, and observer events. (Protocol 6 later recovered this entire Python overhead.)
- **The same integrity check at every payload size.** In Rust, NCP 2 stayed fastest with SHA-256 at every N, including 1 MiB (895.1 µs against 1,154.2 µs for Zenoh). In Python, ZeroMQ IPC beat revision 7 at 0 and 127 spikes/call (58.5 and 60.0 µs against 65.6 and 75.0 µs), and Zenoh TCP led at 1,788 spikes/call (86.7 µs against 99.8 µs), while NCP 2 led at 1 MiB (813.8 µs against 862.8 µs for Zenoh).

## Protocol 4

[Protocol 4](PROTOCOL-4.md) was fixed on 18 November 2026 (SHA-256 in [`PROTOCOL-4.sha256`](PROTOCOL-4.sha256)) and pushed in commit `c5036d5` before its runs.
It times Rust NCP 2 revision 7 against polling zero-copy shared memory with iceoryx2 0.10.0 ([`harness/rust-shm`](harness/rust-shm)), without and with SHA-256 at both ends, alongside NCP 2 pipe, Unix socket, TCP, and raw pipe arms. [`analyze_shm.py`](analyze_shm.py) evaluates its hypotheses.

### Results of protocol 4

The 84 timed runs ran on 18 November 2026 from 20:36 to 20:38 UTC, from clean commit `c5036d5`, on battery, after waiting 20 minutes for controlled conditions. One-minute load averages were 4.2 to 6.9 before each run. No run was disturbed or failed, and all validity checks passed. All values are in [`results-4/summary.md`](results-4/summary.md).

| # | Hypothesis | Result |
| --- | --- | --- |
| Q1 | Without an added check, iceoryx2 is faster than NCP 2 over every link. | 9 of 9 comparisons. Up to 1,788 spikes/call, iceoryx2 took 0.79 to 1.25 µs, while NCP 2 took 10.9 to 34.2 µs (pipe), 11.1 to 35.0 µs (Unix socket), and 26.8 to 51.3 µs (TCP). |
| Q2 | With the same integrity check at both ends, iceoryx2 is still faster than NCP 2 over a pipe. | 3 of 3 comparisons: 0.96, 2.21, and 16.0 µs at 0, 127, and 1,788 spikes/call. |

<a href="results-4/figures/shm_light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="results-4/figures/shm_dark.svg">
  <img src="results-4/figures/shm_light.svg" alt="Two panels, without and with a SHA-256 check at both ends: median call time for iceoryx2 over shared memory, NCP 2 over a pipe, a Unix socket, and TCP, and a raw pipe, at 0 to 87,381 spikes per call (~16 B to 1 MiB) on a log scale. iceoryx2 is about ten times faster than NCP 2 up to 1,788 spikes per call. At 1 MiB with SHA-256, all arms take 750 to 970 µs.">
</picture>
</a>

Exploratory results:

- **At 1 MiB (87,381 spikes/call).** Without SHA-256, iceoryx2 took 26.3 µs, against 152 µs for the raw pipe and 808 to 966 µs for NCP 2 (where SHA-256 dominates). With SHA-256, iceoryx2 took 748 µs, raw pipe 880 µs, and NCP 2 Unix socket 808 µs.
- **NCP 2 beyond transport and SHA-256.** Over a pipe, NCP 2 added 5.8 to 10.5 µs above raw pipe + SHA-256 up to 1,788 spikes/call. A shared-memory NCP 2 binding would save transport time, not protocol rule time.

The arms give iceoryx2 none of the guarantees of NCP 2, and polling keeps one core busy at each end (section 5 of [protocol 4](PROTOCOL-4.md)).

## Protocol 5

[`PROTOCOL-5.md`](PROTOCOL-5.md) repeats protocol 3 with the speed changes of both SDKs (commit `9df6b71`), which change no rule and no verdict. It adds two hypotheses about speed, S1 and S2. It was fixed and pushed in commit `7a9d7a9` before its runs (SHA-256 in [`PROTOCOL-5.sha256`](PROTOCOL-5.sha256)).

### Results of protocol 5

The 420 runs ran on 19 November 2026 from 01:11 to 01:26 UTC, from the clean commit `47a61a4`, on the power adapter, with one-minute load averages of 3.3 to 5.5. None was disturbed or failed. [`results-5/summary.md`](results-5/summary.md) gives every value.

| # | Hypothesis | Result |
| --- | --- | --- |
| R1 | The results of protocol 1 hold again. | Not supported: H1 to H4 hold. H5 holds in 8 of 9 comparisons: in Python, HTTP/1.1 over TCP (74.2 µs) was faster than NCP 2 over a pipe (84.1 µs) at N = 1788. |
| R2 | In Rust, with the same check and link, NCP 2 is faster than gRPC and Zenoh. | Supported: 9 of 9 |
| R3 | In Python, with the same check and link, NCP 2 is faster than gRPC. | Supported: 6 of 6 |
| S1 | The speed changes make a Python call faster. | Supported: median ratio to protocol 3 of 0.86 (0.80 to 0.99), limit 0.95 |
| S2 | The speed changes do not make a Rust call slower. | Supported: median ratio to protocol 3 of 0.91 (0.88 to 1.04), limit 1.00 |

<a href="results-5/figures/integrity_light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="results-5/figures/integrity_dark.svg">
  <img src="results-5/figures/integrity_light.svg" alt="Call time of NCP 2 with the November speed changes over a pipe, a Unix socket, and TCP against gRPC, ZeroMQ, HTTP/1.1, Zenoh, and a raw pipe that each add a SHA-256 check to every message, for Rust and Python across 0, 127, 1,788, and 87,381 spikes per call (~16 B to 1 MiB), on log scales. In Rust, NCP 2 is the fastest in every panel. In Python, NCP 2 is fastest at 0 and 1,788 spikes per call and 1 MiB, while ZeroMQ ipc is faster at 127 spikes per call." width="860">
</picture>
</a>

- **A small call (0 spikes/call).** A pipe call took 9.9 µs in Rust and 52.4 µs in Python (down from 11.0 µs and 65.6 µs in protocol 3, against 9.0 µs and 38.8 µs in protocol 2). In Python, NCP 2 over a pipe matched ZeroMQ IPC (52.9 µs) and beat Zenoh (62.8 µs), HTTP/1.1 (75.2 µs), and gRPC (112.1 µs over a Unix socket).
- **The same check on every system.** In Rust, NCP 2 was fastest at every payload size. In Python, NCP 2 led at 0 spikes/call (52.4 against 57.4 µs for ZeroMQ IPC), 1,788 spikes/call (84.1 against 85.2 µs for Zenoh), and 1 MiB (740.2 against 780.4 µs), while ZeroMQ IPC led at 127 spikes/call (58.4 against 66.5 µs).
- **Condition difference vs protocol 3.** Protocol 3 ran on battery and protocol 5 on AC power. Other systems sped up by a median of 3 % in Python and 1 % in Rust. The [speed bisection](speed-by-revision/README.md#second-run) isolated the SDK change alone: −6.4 µs in Python (60.0 to 53.6 µs) and no measurable shift in Rust.
- [`results-5/revisions.md`](results-5/revisions.md) gives the ratio of each NCP 2 configuration to protocol 3.

## Protocol 6

[`PROTOCOL-6.md`](PROTOCOL-6.md) repeats protocol 3 with the December 2026 SDK hardening, composable channels, and Python hot-path optimization (commits `3d9e213` and `c07127c`, SHA-256 in [`PROTOCOL-6.sha256`](PROTOCOL-6.sha256)).

### Results of protocol 6

See the [recalculation](../../docs/NCP-2-EVIDENCE.md) of all three block summaries and the corrected 99th percentiles in the [reader guide](../../README.md#time-of-one-call).

The 420 runs ran on 15 December 2026 from 04:01 to 04:15 UTC on clean commit `c07127c` (`worktree_clean = true`), on AC power, with 0 disturbed runs and 0 failed runs. [`results-6/summary.md`](results-6/summary.md) gives every value, and [`results-6/revisions.md`](results-6/revisions.md) gives ratios against protocol 5.

| # | Hypothesis | Result |
| --- | --- | --- |
| H1–H4 | NCP 2 faster than NCP 1.0.1 (12/12), under latency caps (3/3), small overhead (5.1 µs), faster in Rust than gRPC/Zenoh (10/10) | Supported |
| H5 | Python NCP 2 over a pipe has a lower median in every block than both gRPC links and HTTP over TCP at 0, 127 and 1,788 spikes. | Failed (8 of 9). At 1,788 spikes NCP 2 took 76.292, 78.167 and 72.084 µs. HTTP took 74.458, 77.583 and 78.291 µs. HTTP won twice. ZeroMQ is outside H5. |
| R1 | All of H1 to H5 hold again | Not supported (4 of 5 hold: H1, H2, H3, H4) |
| R2 | In Rust, with matching SHA-256 and link, NCP 2 is faster than gRPC and Zenoh | Supported: 9 of 9 |
| R3 | In Python, with matching SHA-256 and link, NCP 2 is faster than gRPC | Supported: 6 of 6 |

<a href="results-6/figures/integrity_light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="results-6/figures/integrity_dark.svg">
  <img src="results-6/figures/integrity_light.svg" alt="Call time of NCP 2 in protocol 6 (commit c07127c) when every system performs SHA-256 integrity checks across Rust and Python and four payload sizes (0, 127, 1,788, and 87,381 spikes per call, ~16 B to 1 MiB)." width="860">
</picture>
</a>

- **A small call (0 spikes/call, ~16 B):** **9.7 µs** in Rust over a pipe (10.2 µs Unix, 25.2 µs TCP) and **34.5 µs** in Python over a pipe (34.9 µs Unix, 47.8 µs TCP). That is 0.66x of protocol 5 in Python (`52.4` to `34.5 µs`) and 0.89x of pre-revision-1 protocol 2 (`38.8` to `34.5 µs`).
- **Matching SHA-256 integrity:** NCP 2 is the fastest measured protocol at every payload size (0, 127, 1,788, and 87,381 spikes per call, ~16 B to 1 MiB) in both Rust and Python (pipe for 0 to 1,788 spikes per call, Unix socket at 1 MiB: 763.2 against 811.0 µs for Zenoh and 826.5 µs for HTTP/1.1).
- Additional Protocol 6 vector figures: [calls](results-6/figures/calls_light.svg) ([dark](results-6/figures/calls_dark.svg)), [NCP 2 vs NCP 1.0.1](results-6/figures/versions_light.svg) ([dark](results-6/figures/versions_dark.svg)), [pipe decomposition](results-6/figures/decomposition_light.svg) ([dark](results-6/figures/decomposition_dark.svg)), and [p50/p95/p99 tails](results-6/figures/tails_light.svg) ([dark](results-6/figures/tails_dark.svg)).

## Correction to the protocol

Section 3 of the protocol says that the NCP 1.0.1 harness is the one of `benchmarks/pipelined-ack` at commit `99e9adc`.
That commit has no such directory. The harness comes from the pipelined-acknowledgement benchmark of the October 2026 campaign (recorded in Git history under `benchmarks/pipelined-ack`).
[`harness/ncp1/`](harness/ncp1) holds the exact files that the runs used. The NCP 1.0.1 SDK is the one of commit `99e9adc`, as the protocol says.
The protocol stays unchanged so its digest still identifies the text fixed before the runs.

The Rust harness labeled the stack of `zenoh-rust-tcp` as "zenoh 1.9.0" in each run record. The harness actually built with Zenoh 1.10.1, as `harness/rust/Cargo.lock` and section 4 state. Only the label was wrong. The old records keep their original text, and the harness now writes "zenoh 1.10.1".

## Reproduce

From this directory, with a checkout of the tag `sdk-v1.0.1` at `$NCP1`:

```sh
git worktree add "$NCP1" sdk-v1.0.1
python3.15 -m venv env
env/bin/pip install -r requirements.txt
env/bin/python run.py RESULTS --python env/bin/python --ncp1 "$NCP1"
env/bin/python analyze.py RESULTS
```

For protocol 2, add `--protocol 2` to `run.py`. That mode also builds the clock probe of the NEST campaign and runs only under the conditions of [`../conditions.py`](../conditions.py).

`run.py` builds the Rust programs with `cargo`, runs the validity checks, writes the schedule, and records every run in `RESULTS/runs.jsonl` as soon as it ends. It continues where it stopped if you start it again. `analyze.py` writes `analysis.json`, `summary.md`, and the figures.

The Rust harness keeps the measured Zenoh 1.10.1, whose transport requires `lz4_flex` 0.10. The advisory GHSA-vvp9-7p8x-rfvv concerns decompression in that crate, which Zenoh compiles only with its `transport_compression` feature. The harness builds Zenoh without that feature (`default-features = false`, `transport_tcp` only), so the affected function is not in the program.

## Files

| Path | Content |
| --- | --- |
| [`PROTOCOL.md`](PROTOCOL.md), [`PROTOCOL.sha256`](PROTOCOL.sha256), [`PROTOCOL-2.md`](PROTOCOL-2.md), [`PROTOCOL-2.sha256`](PROTOCOL-2.sha256) | The fixed protocols and their digests |
| [`run.py`](run.py), [`analyze.py`](analyze.py), [`requirements.txt`](requirements.txt) | The runner, the analysis, and the Python environment |
| [`harness/python/`](harness/python) | The Python clients and servers of the NCP 2, raw pipe, gRPC, ZeroMQ, HTTP/1.1, and Zenoh arms, with the optional integrity check |
| [`harness/rust/`](harness/rust) | The Rust raw pipe, gRPC (tonic, over TCP or a Unix domain socket), and Zenoh arms, with the optional integrity check |
| [`harness/ncp1/`](harness/ncp1) | The NCP 1.0.1 harness of `benchmarks/pipelined-ack`, with the spike body built once |
| [`results/`](results), [`results-2/`](results-2) | Protocols 1 and 2: `schedule.json`, `validity.json`, `runs.jsonl`, `analysis.json`, `summary.md`, and `figures/` |
