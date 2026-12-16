# NCP — Neuro-Cybernetic Protocol

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/logo-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="assets/logo-light.svg">
    <img src="assets/logo-light.svg" width="180" alt="NCP: opposed contract rails with separate request and outcome paths.">
  </picture>
</p>

<p align="center"><a href="assets/archive/logos/README.md">Logo design archive</a></p>

NCP couples independent programs, such as a simulated brain and a simulated body, so they work together in steps.
One program, the client, asks another program, the owner, to run one step.
NCP enforces four properties:

- No step runs twice.
- The client learns whether each step ran, did not run, or possibly ran after a failure.
- Both sides detect damaged messages.
- A session record shows which frames traveled and in which order.

Each application defines its own steps and data in a contract.

## Why NCP 2 exists

A closed-loop experiment couples programs that different people write: a simulated brain such as NEST, a simulated body or world, monitors, and recorders.
Each program runs in its own process, and they work in steps.
Four failures can make the result of such an experiment wrong without a visible error:

1. **A step runs twice.** A client sends a request again after a timeout, and the owner executes both copies. The simulation then advances two steps instead of one.
2. **The client does not know whether a step ran.** The connection breaks after the owner executed the step but before the response arrived. A client that guesses "not executed" sends the step again.
3. **Data changes on the way.** A damaged message, or a message that another connection replays, gives the receiver false data.
4. **Nobody can check the run afterwards.** Without a complete record in order, a result cannot be traced to the messages that made it.

General tools such as gRPC, ZeroMQ, HTTP, and Zenoh carry messages quickly and between many systems. They leave these four failures to each application.
NCP 2 handles them once, in the protocol:

| Failure | What NCP 2 does | Evidence |
| --- | --- | --- |
| A step runs twice | Each request carries its sequence number and the identity of the last response. The owner keeps its last response and sends it again for a copy of the request. | Lean claim `AtMostOnce`, 9,690 refreshed fault trials |
| The client does not know | After a failure, the client says "executed", "not executed", or "possibly executed". It never says "not executed" for a step that could have run. | Lean claims `ClientTruthful`, `ClientTruthfulAcrossRestarts`, `NamelessReplaySafe`, and `RetryIdentical`; exhaustive checks of Python (5.15M core, 13.6M 2-fault lockstep, 1,862 rounds) and compiled Rust (36,352 worlds); 9,690 fault trials (protocols 10, 11, and 12) + 6.6M soak calls |
| Data changes on the way | Each message carries a SHA-256 digest, or an HMAC-SHA-256 with a shared key. A response that names no request counts only when it names the client's session and last response. | Differential fuzzing of both decoders (200k frames/gate), fault trials with damaged and replayed frames |
| Nobody can check the run | The responses of a session form a hash chain. A verifier checks a transcript of the session afterwards. | Lean claims `Commitment`, `TranscriptSound`, `TranscriptComplete`, `TranscriptCommitment`, and offline Rust/Python verifiers |

<a href="docs/diagrams/ncp2-why-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/ncp2-why-dark.svg">
  <img alt="A table of NCP 2, gRPC, ZeroMQ, Zenoh, and HTTP/1.1. NCP 2 has four guarantees built in: a request sent again runs once, the client gets a true answer after a failure, each message has a SHA-256 digest, and a verifier can check the session record. The others have none of them built in. The last column gives the time of a small call: 9.7 microseconds in Rust and 34.5 in Python for NCP 2, faster than gRPC, ZeroMQ, Zenoh, and HTTP/1.1." src="docs/diagrams/ncp2-why-light.svg" width="860">
</picture>
</a>

The checks add small latency.
On one laptop, a small call (0 spikes per call, ~16 B) took 9.7 µs between two Rust programs and 34.5 µs between two Python programs. A raw pipe without a protocol took 4.6 µs in Rust and 9.0 µs in Python ([comparison protocol 6](benchmarks/comparison/README.md#results-of-protocol-6)). In Python, NCP 2 over a pipe is faster than ZeroMQ (56.4 µs), Zenoh (62.9 µs), HTTP/1.1 (76.8 µs), and gRPC (113.9 µs).
In the [equivalent-semantics layered baseline](benchmarks/equivalent-baseline/README.md), Rust NCP 2 sits within 1.02x to 1.21x of a custom 289–370 SLOC pipe implementation at 0 spikes per call and 1 MiB. Python NCP 2 over a pipe takes 0.50x to 0.88x the latency of custom 160–215 SLOC Python over ZeroMQ IPC at every payload size.
When a program needs only the fastest transfer on one computer and makes its own checks, shared memory with iceoryx2 is about ten times faster ([comparison protocol 4](benchmarks/comparison/README.md#results-of-protocol-4)).
Use NCP 2 when experiment results must be correct and traceable. The [comparison document](docs/design/NCP-2-COMPARISON.md) states when another tool fits better.

## NCP 2

**NCP 2.0 is a release candidate: revision 7 of the specification, and packages of version 2.0.0rc7 (Python) and 2.0.0-rc.7 (Rust). The tag and the publication follow.** NCP 2 replaces the three protocol families of NCP 1, below, with one protocol. The projects that use NCP 1 move to NCP 2 before NCP 1 leaves the main branch.
[NCP 2 in plain words](docs/NCP-2-GUIDE.md) explains it with figures for readers without a background in protocols.
[Status of NCP 2](docs/NCP-2-STATUS.md) states what is ready, what blocks the tag, and how the December 2026 optimization recovered the revision-3 speed cost.
The [specification](spec/NCP-2.md) gives the exact normative rules. The [design record](docs/design/NCP-2-DESIGN.md) explains each decision and the measured alternatives.

<a href="docs/figures/ncp2/ncp2-architecture-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/figures/ncp2/ncp2-architecture-dark.svg">
  <img alt="Domain-agnostic modular stack (pure state machines, self-verifying wire frame and hash chain, composable Channel interface with optional Zenoh binding, and opt-in Lockstep and Rounds profiles in Rust and Python) paired with the 5-tier verification ladder from 48 Lean 4 claims and 51 killed mutants down to 9,690 fault trials, 6.6M soak calls, 774 NEST timing runs, and 216 bit-exact NEST trials." src="docs/figures/ncp2/ncp2-architecture-light.svg" width="860">
</picture>
</a>

| Measured on one laptop | NCP 2 | NCP 1.0.1 | Record |
| --- | --- | --- | --- |
| One call with a small result, Rust to Rust | 9.7 µs (15 December 2026), 9.0 µs before revision 3 | 37.2 µs | [Comparison benchmark, protocol 6](benchmarks/comparison/README.md#results-of-protocol-6) |
| One call with a small result, Python to Python | 34.5 µs (15 December 2026), 38.8 µs before revision 3 | 473.6 µs | [Comparison benchmark, protocol 6](benchmarks/comparison/README.md#results-of-protocol-6) |
| One call over the Zenoh binding, Rust to Rust | 65.1 µs (`N = 0`, +12.5 µs / 1.24x over raw Zenoh + SHA-256), 1,127.7 µs (`1 MiB`, 1.03x) | not measured | [Zenoh binding benchmark](benchmarks/zenoh-benchmark/README.md) |
| Time added to each 1 ms step of a NEST network, Rust client (16 December 2026) | 23.3 to 34.0 µs (Python: 46.9 to 66.5 µs) | 216.2 to 245.0 µs (Python: 487.1 to 521.3 µs) | [NEST campaign, protocol 6](benchmarks/nest-campaign/README.md#in-short-protocol-6-and-content-protocol-5-december-2026-sdks) |
| Spikes, precise spike times, and membrane potentials compared with NEST, eight networks of seven neuron models (15 December 2026) | All exact, bit for bit, in 216 trials: 66,165,804 spikes (5,071,542 off-grid) and 172,713,600 float64 samples across Python and Rust hosts | not run | [NEST campaign](benchmarks/nest-campaign/README.md#results-of-content-protocol-5) |
| Fault trials with real programs over pipes, Unix sockets, and TCP plus 9 bounded soaks (15–16 December 2026) | 8,730 trials (protocols 10 and 12) + 6.6M soak calls: no wrong result, no step run twice, no false verdict, +0.00% Rust/Py-Py RSS growth (E1–E9 hold) | 3,816 trials over pipes: no wrong result | [Fault campaign](benchmarks/fault-campaign/README.md#protocol-12-pipes-and-bounded-soaks-on-the-december-2026-sdks) |
| Fault trials over the Zenoh binding: lost, repeated, delayed, and replayed messages, two simultaneous faults, killed and restarted owners (15 December 2026) | 960 trials (protocol 11): no wrong result, no step run twice, no false verdict, 840/840 network-only sessions completed (E1–E4, Z1–Z2 hold) | not run | [Fault campaign](benchmarks/fault-campaign/README.md#results-of-protocols-10-and-11) |
| One round over 256 programs from one host (`call_all`, 16 December 2026) | 1.03 ms (`644.5 µs` 8-thread `split`, Rust), 2.98 ms (Python) | not measured | [Multi-agent benchmark, protocol 2](benchmarks/multi-agent/README.md#results-of-protocol-2-december-2026-sdks) |
| 64 agents sharing one world in rounds (16 December 2026) | **749.5 µs** (Rust `Rounds`, 3.60x faster), 2.70 ms (Python `Rounds`), identical final state across Rust and Python | no rounds profile | [Multi-agent benchmark, protocol 2](benchmarks/multi-agent/README.md#results-of-protocol-2-december-2026-sdks) |

Before revision 3, NCP 2 was faster than gRPC and Zenoh in Rust and faster than gRPC and HTTP in Python up to 1,788 spikes per call. When every system ran the same SHA-256 check, NCP 2 was the fastest at every payload size in both languages ([comparison protocol 2](benchmarks/comparison/README.md#results-of-protocol-2)).
Revision 3 rebuilt both SDKs around pure state machines for formal verification. That change made small Python calls 1.5x slower ([bisection by revision](benchmarks/comparison/speed-by-revision/README.md)).
The November 2026 speed changes (`9df6b71`) recovered part of that cost. The December 2026 optimization (`3d9e213`) cut Python calls per exchange from 292 to 162 while keeping pure immutable state machines and all revision-7 rules intact.
In the [third bisection run](benchmarks/comparison/speed-by-revision/README.md#third-run), Python dropped to 35.6 µs (0.913x of pre-revision-1 protocol 2) and Rust dropped to 9.5 µs.
In [comparison protocol 6](benchmarks/comparison/README.md#results-of-protocol-6), a small call took 9.7 µs in Rust and 34.5 µs in Python. With matching SHA-256 checks, NCP 2 is again the fastest measured protocol at every payload size in both Rust and Python (pipe for 0 to 1,788 spikes per call, up to 21 KiB, and Unix socket at 1 MiB / 87,381 spikes per call).
Shared memory with iceoryx2, with both ends polling, took 0.8 to 1.3 µs up to 1,788 spikes per call ([comparison protocol 4](benchmarks/comparison/README.md#results-of-protocol-4)). NCP 2 has no shared-memory binding.

- **SDKs and bindings.** The [Python SDK](python/README.md) uses only the standard library. The [Rust SDK](rust/README.md) uses five direct crates (`serde`, `serde_json`, `sha2`, `socket2`, `getrandom`). Both SDKs provide composable channels (`Pipe`, `UnixSocket`, `Tcp`, `MemoryChannel`, `TappedChannel`, and runtime `Box<dyn Channel>`), `serve_channel`, heterogeneous `call_all`, and both opt-in profiles (`Lockstep` and `Rounds`). The optional [Zenoh binding](bindings/zenoh/README.md) carries the same frames between computers with mutual TLS and access control.
- **Proofs and model checks.** Lean 4 proves 48 claims for the owner, client, nameless notices, retries, offline transcript scan, unbounded Lockstep, and unbounded N-member Rounds. The proofs use only `{propext, Classical.choice, Quot.sound}`, pass `leanchecker --fresh Audit`, and kill 51/51 model mutants ([`formal/`](formal/README.md), [branch audit](formal/AUDIT.md)). The Lockstep proofs state rule 5.7 explicitly as `SafeRestarts` and include constructive counterexamples (`LockstepTermReuse` and `unsafe_reuse_false_notRun`). Exhaustive checks drive the real Python SDK (5.15M core states, 565k lockstep worlds, 1,862 rounds worlds) and compiled Rust SDK (36,352 worlds at `faults <= 3`). Oracle tests check 20,000 random Lean-to-SDK owner traces and 24 client and transcript cases ([`model/`](model/README.md)).
- **Benchmark currency.** All single-host benchmark and fault campaigns now ran on the December 2026 hardened and optimized rev-7 SDKs with `worktree_clean = true`: comparison protocol 6, equivalent-semantics baseline, Zenoh binding benchmark, speed bisection run 3, fault protocols 10 (Unix/TCP) and 11 (Zenoh), and NEST exact-content protocol 5 on commit `c07127c`, plus the 2-fault Lockstep model check (13.6M worlds on `9ae9aa6`), fault protocol 12 (4,170 pipe trials + 6.6M soak calls), multi-agent protocol 2 (390 runs including Rust `Rounds`), and NEST step-timing protocol 6 (774 runs against NEST 3.10.0 and MUSIC) on commit `93fa84a`.
- [What NCP 2 changes from NCP 1](docs/design/NCP-1-SHORTCOMINGS.md) maps each known shortcoming of NCP 1 to its fix, its check, and the open work.
- [NCP 2 compared with other tools](docs/design/NCP-2-COMPARISON.md) compares NCP 2 with general IPC (gRPC, ZeroMQ, Zenoh, HTTP/1.1, iceoryx2, ROS 2), computational-neuroscience frameworks (MUSIC, HBP/EBRAINS NRP-core and TVB–NEST co-simulation, Blue Brain ZeroEQ/SONATA/CoreNEURON, Arbor, NEST Server, PyNN), and co-simulation standards (FMI 3.0, DCP, HELICS, HLA), with a primary source for each statement.
- Consumers move from NCP 1 to NCP 2 one at a time in the order of the [migration plan](docs/design/NCP-2-MIGRATION.md). NCP 1 stays available until the last consumer moves.

## NCP 2 benchmarks: speed, lag, and correctness

Each measurement below follows a fixed protocol with a recorded SHA-256 digest. Each protocol ran in three shuffled blocks on one laptop (Apple MacBook Pro, M4 Max, macOS 26.5.1).
A median is the median of the three block medians. A 99th percentile is the median of the three block 99th percentiles. Each benchmark README lists every value, block range, run condition, and limit.

### Time of one call

One call sends a small request and receives N spikes back in the response, 12 bytes per spike (4-byte `uint32` neuron ID plus 8-byte `float64` timestamp), between two processes on the laptop. The four tested payload sizes per single call are ~16 B (`N = 0`), 1.5 KiB (`N = 127`), 21 KiB (`N = 1,788`), and 1 MiB (`N = 87,381`). The table gives [comparison protocol 6](benchmarks/comparison/README.md#results-of-protocol-6), with commit `c07127c` (15 December 2026), on the power adapter, with 0 disturbed runs.
Each cell gives the median and, after the slash, the 99th percentile, in µs.

| Rust client and server | 0 spikes/call (~16 B) | 127 spikes/call (1.5 KiB) | 1,788 spikes/call (21 KiB) | 87,381 spikes/call (1 MiB) |
| --- | ---: | ---: | ---: | ---: |
| NCP 2, pipe | 9.7 / 13.8 | 14.9 / 21.8 | 33.0 / 43.3 | 912.5 / 979.1 |
| NCP 2, Unix socket | 10.2 / 14.6 | 15.5 / 22.8 | 33.6 / 43.8 | 823.1 / 899.4 |
| NCP 2, TCP | 25.2 / 32.1 | 30.8 / 38.7 | 51.5 / 62.6 | 963.8 / 1,039 |
| gRPC (tonic), Unix socket | 35.1 / 46.2 | 34.5 / 45.7 | 57.2 / 69.0 | 1,199.5 / 1,304 |
| gRPC (tonic), TCP | 47.6 / 58.3 | 47.0 / 59.5 | 54.2 / 67.8 | 235.0 / 432.8 |
| Zenoh, TCP | 57.4 / 81.9 | 58.5 / 83.8 | 63.0 / 88.2 | 365.3 / 1,701 |
| NCP 1.0.1, pipe | 37.2 / 46.3 | 71.4 / 84.3 | 434.9 / 461.4 | not measured |
| Raw pipe, no protocol | 4.6 / 9.2 | 7.6 / 10.2 | 8.4 / 11.1 | 150.8 / 165.1 |

| Python client and server | 0 spikes/call (~16 B) | 127 spikes/call (1.5 KiB) | 1,788 spikes/call (21 KiB) | 87,381 spikes/call (1 MiB) |
| --- | ---: | ---: | ---: | ---: |
| NCP 2, pipe | 34.5 / 45.8 | 58.5 / 72.4 | 76.3 / 93.7 | 865.6 / 950.2 |
| NCP 2, Unix socket | 34.9 / 46.5 | 61.0 / 77.3 | 75.4 / 92.5 | 763.2 / 862.4 |
| NCP 2, TCP | 47.8 / 60.5 | 67.2 / 82.8 | 84.4 / 103.5 | 898.6 / 988.2 |
| ZeroMQ, ipc | 56.4 / 73.8 | 57.1 / 73.1 | 79.7 / 99.6 | 1,057.1 / 1,123 |
| Zenoh, TCP | 62.9 / 86.2 | 64.2 / 86.7 | 66.4 / 91.5 | 153.5 / 206.8 |
| HTTP/1.1, TCP | 76.8 / 92.8 | 78.1 / 96.4 | 77.6 / 99.2 | 150.0 / 238.4 |
| gRPC (grpcio), Unix socket | 113.9 / 138.6 | 116.2 / 140.4 | 167.0 / 214.2 | 3,640.9 / 4,033 |
| gRPC (grpcio), TCP | 124.9 / 203.7 | 125.8 / 190.7 | 130.3 / 208.1 | 242.7 / 401.9 |
| NCP 1.0.1, pipe | 473.6 / 685.1 | 1,265.0 / 1,492 | 11,615.3 / 12,350 | not measured |
| Raw pipe, no protocol | 9.0 / 13.4 | 9.0 / 13.4 | 10.8 / 15.8 | 187.0 / 219.0 |

In Rust, NCP 2 is the fastest protocol up to 1,788 spikes per call (21 KiB response payload) at both the median and the 99th percentile. At 33.0 µs median per call over a pipe, 1,788 spikes per call equals roughly 30,300 calls/s, or ~54 million spikes/s (~650 MB/s single-stream request-response throughput with SHA-256 at both ends).
In Python, NCP 2 over a pipe is faster than ZeroMQ, Zenoh, HTTP/1.1, and gRPC at 0 spikes per call (~16 B: 34.5 against 56.4 µs for ZeroMQ). At 1,788 spikes per call (21 KiB), NCP 2 beats ZeroMQ, HTTP/1.1, and gRPC at the median (76.3 against 77.6 µs for HTTP/1.1), though block ranges overlap so strict block-level H5 does not hold.
At 1 MiB per call (87,381 spikes per call), systems without an integrity check are faster by about the time of SHA-256 (731.6 µs in Rust and 625.6 µs in Python on raw pipes).
With matching SHA-256 integrity across every system, NCP 2 is the fastest measured protocol at every payload size in both Rust and Python (pipe for 0 to 1,788 spikes per call, Unix socket at 1 MiB).

<a href="docs/figures/ncp2/ncp2-latency-comparison-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/figures/ncp2/ncp2-latency-comparison-dark.svg">
  <img src="docs/figures/ncp2/ncp2-latency-comparison-light.svg" alt="Three-panel benchmark comparison on commit c07127c: Panel A shows Protocol 6 latency with matching SHA-256 integrity where NCP 2 leads Rust and Python across payload sizes; Panel B shows the Equivalent-Semantics Layered Baseline (L0-L3 DIY vs NCP 2 and NCP 2 + Tap); Panel C shows Zenoh binding and cross-language Rust-Python latency." width="860">
</picture>
</a>

<a href="docs/figures/ncp2/ncp2-speed-evolution-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/figures/ncp2/ncp2-speed-evolution-dark.svg">
  <img src="docs/figures/ncp2/ncp2-speed-evolution-light.svg" alt="Two-panel speed evolution and cost breakdown: Panel A traces 10 commits from protocol 2 through revision 3 pure state machines to the December 2026 optimization (Python dropping from 64.1 to 35.6 microseconds and 292 to 162 calls/exchange, Rust at 9.5 microseconds); Panel B decomposes Protocol 6 pipe latency into OS pipe floor, SHA-256 digest, and NCP 2 protocol overhead." width="860">
</picture>
</a>

### Lag added to a running simulation

Coupled to the NEST simulator, a host asks NEST to advance its network by one step and waits for the result ([NEST campaign, protocol 6](benchmarks/nest-campaign/README.md#in-short-protocol-6-and-content-protocol-5-december-2026-sdks), December 2026 SDKs, commit `93fa84a`, 774 of 774 runs, 0 disturbed).
The table shows the coupling time added to each exchange, measured inside the processes, in µs. Values span six configurations of the Brunel network (1,000 and 10,000 neurons on 1, 4, and 8 threads, one exchange per 1 ms of simulated time).

| Coupling | Median (µs) | 99th percentile (µs) |
| --- | ---: | ---: |
| NCP 2, Rust host | 23.3 to 34.0 | 31.8 to 74.3 |
| NCP 2, Python host | 46.9 to 66.5 | 66.7 to 97.5 |
| NCP 1.0.1, Rust host | 216.2 to 245.0 | 271.2 to 327.6 |
| NCP 1.0.1, Python host | 487.1 to 521.3 | 565.7 to 621.7 |
| Raw round trip to another process, no protocol | 7.5 to 11.2 | 11.4 to 21.4 |

When each step returns its spikes (part D4), NCP 2 adds **39.1 to 130.7 µs** with a Rust host and **70.8 to 170.7 µs** with a Python host. NCP 1.0.1 adds 433.0 to 1,357.3 µs (Rust) and 853.6 to 2,487.3 µs (Python) and cannot carry 10,000-neuron 5 ms steps because some steps exceed its 64 KiB frame limit.
These times omit one effect: a coupled NEST run can do its own simulation work more slowly than NEST alone. With 10,000 neurons, that variation exceeded the time of an exchange.
MUSIC exchanges spikes between simulators inside one MPI job. From wall-time differences in protocol 6, MUSIC added `-0.029` to `0.090 ms` per 1 ms step (up to `3.514 ms` at 10,000 neurons, 4 threads, 20 ms), against `0.025` to `0.050 ms` for NCP 2 with a Rust host at 1 ms. MUSIC added less in three 4/8-thread configurations and more in the other three. In this NEST build, MUSIC delivered exact spikes only with one NEST thread. With T threads, only one channel in T carried its exact spike train ([content protocol](benchmarks/nest-campaign/README.md#results-of-the-content-protocol)).

<a href="docs/figures/ncp2/ncp2-nest-coupling-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/figures/ncp2/ncp2-nest-coupling-dark.svg">
  <img src="docs/figures/ncp2/ncp2-nest-coupling-light.svg" alt="NEST biological coupling results: Panel A shows 216/216 bit-exact trials across 8 NEST networks and 7 neuron models (66.17M spikes, 5.07M off-grid offsets, 172.71M membrane-potential samples) in Content Protocol 5; Panel B shows Protocol 6 (December 2026 SDKs, 774/774 runs) step coupling overhead ranges." width="860">
</picture>
</a>

### Correctness

- **Exact data.** Both NCP 2 hosts received every spike, off-grid spike-time offset, and membrane-potential sample bit for bit in all 216 trials of [content protocol 5](benchmarks/nest-campaign/README.md#results-of-content-protocol-5) (commit `c07127c`). Those trials compared 66,165,804 spikes (5,071,542 off-grid) and 172,713,600 float64 samples across eight NEST networks and seven neuron models on 1 to 8 threads. Through the rank-0 process of an MPI program, every checked spike arrived bit-exact across 45 runs of [multi-agent protocol 2](benchmarks/multi-agent/README.md#results-of-protocol-2-december-2026-sdks).
- **Faults and soaks.** On the December 2026 SDKs (`c07127c` and `93fa84a`), **9,690 fault trials** ran across Unix sockets and TCP ([protocol 10](benchmarks/fault-campaign/README.md#results-of-protocols-10-and-11), 4,560 trials), Zenoh ([protocol 11](benchmarks/fault-campaign/README.md#results-of-protocols-10-and-11), 960 trials), and private pipes ([protocol 12](benchmarks/fault-campaign/README.md#protocol-12-pipes-and-bounded-soaks-on-the-december-2026-sdks), 4,170 trials plus 9 bounded soaks totaling 6.6 million calls with +0.00% Rust–Rust and Python–Python memory growth). Faults included bit flips, truncation, dropped frames, delays, duplicates, replays, two simultaneous faults, process kills, restarts, stalls, and oversize frames. No client accepted a wrong result, no owner ran a step twice or out of order, and no client received a false verdict. All 23 hypotheses (E1–E9 and Z1–Z2) hold, and 840/840 Zenoh network-only trials completed.
- **One order for many agents.** With the `Rounds` profile (both Rust `ncp::Rounds` and Python `ncp.Rounds`), up to 256 agents sharing one world received the exact same result after each round, and Rust and Python `Rounds` produced the exact same 64-hex SHA-256 `final_state` across every `N` and every block ([multi-agent protocol 2](benchmarks/multi-agent/README.md#results-of-protocol-2-december-2026-sdks)).
- **Proofs and checks.** Lean 4 proves 48 claims for the owner, client, nameless notices, retries, offline transcript scan, unbounded Lockstep, and unbounded N-member Rounds. The proofs use only `{propext, Classical.choice, Quot.sound}`, pass `leanchecker --fresh Audit`, and kill 51/51 injected defects ([`formal/`](formal/README.md), [branch audit](formal/AUDIT.md)). Exhaustive model checks drive the real Python SDK (5.15M core states, 565k gate / 13.6M 2-fault lockstep worlds on `9ae9aa6`, 1,862 rounds worlds) and compiled Rust SDK (36,352 worlds at `faults <= 3`), killing 45/45 SDK mutants. Both owners match the compiled Lean oracle across 20,000 random traces (10/10 self-test defects caught). Both clients and verifiers match on 24 notice, retry, and transcript checks. Differential fuzzing checks 200,000 random and damaged frames in every gate run.

<a href="docs/figures/ncp2/ncp2-reliability-faults-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/figures/ncp2/ncp2-reliability-faults-dark.svg">
  <img src="docs/figures/ncp2/ncp2-reliability-faults-light.svg" alt="Fault-injection reliability and adversarial mutant kills: Panel A shows 9,690 real-process fault trials (Protocols 10, 11, and 12) plus 6.6M soak calls with zero wrong results or false verdicts; Panel B shows 106/106 killed mutants across 6 independent verification suites." width="860">
</picture>
</a>

### Scale (multi-agent protocol 2, December 2026 SDKs)

- One host called 256 owners in one round in **1.03 ms** (`call_all`) or **644.5 µs** (8-thread `split`, 2.52 µs/owner) with the Rust SDK, and **2.98 ms** (`call_all`) with the Python SDK.
- 64 agents in `Rounds` took **749.5 µs** per round on the Rust `Rounds` owner (**3.60x faster** than Python `Rounds` at **2.70 ms**, and **2.20x faster** than unordered Python `arrival`). At 256 agents, Rust `Rounds` took **4.03 ms** (**4.00x faster** than Python `Rounds` at 16.10 ms).
- An owner in rank 0 of an MPI program added at most **3.4 µs** per call across 1 to 8 ranks up to 1,788 spikes per call (21 KiB) and 1.0% to 9.9% at 1 MiB (87,381 spikes per call).

### Spiking controllers in NEST fly simulated drones

CREBAIN's [closed-loop host](https://github.com/sepahead/crebain/blob/main/docs/NATIVE_NCP_SIMULATION.md) runs controllers and simulated drone worlds, each with its own NCP 2 session.
Each controller simulates spiking neurons in NEST. Unconnected integrate-and-fire populations carry a Python-computed proportional-derivative signal as firing rates, and their spike counts set drone accelerations.
On 12 November 2026, one controller flew one drone, and three controllers flew five drones in two worlds. Every drone ended within 2.6 cm of its target after 600 steps of 20 ms. An offline transcript check confirmed all 2,400 controller responses, and a second one-drone run gave identical results. This run tests the coupling, not neural control ([evidence](https://github.com/sepahead/crebain/blob/main/integrations/ncp2-nest-controller/README.md)).

<a href="docs/diagrams/ncp2-loop-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/ncp2-loop-dark.svg">
  <img src="docs/diagrams/ncp2-loop-light.svg" alt="Three cards joined by arrows: spiking controllers in NEST, the loop host crebain-ncp-loop, and CREBAIN worlds with one to three drones each. Below them, three results: the drones reached their targets, all 2,400 controller responses were checked, and a second run gave the same results. A note lists the limits.">
</picture>
</a>

### What these results do not show

These measurements come from one laptop over local links and loopback TCP. They measure protocol overhead, not real simulation work, except in the NEST campaign. Other systems ran with default settings. NCP 2 sets 1 MiB socket buffers, which matters most at 1 MiB. Multi-host networks between separate computers, an external second implementation, and an independent security audit remain **NOT RUN**.

## NCP 1: the released local SDK

NCP connects independently owned simulations and tools through exact, bounded data contracts.
The [modular local SDK](local/modular/README.md) lets a host select installed applications without requiring a fixed project bundle.
NCP owns message identity, retained outcomes, acknowledgements, and byte-buffer lifetime.
Each application owns its operations, observations, units, clocks, and accepted values.

<a href="docs/diagrams/system-map-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/system-map-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/diagrams/system-map-light.svg">
  <img alt="A host selects independent applications and connects each one through the NCP contract. NCP owns message identity, retained outcomes, acknowledgements, and bounded byte buffers. Each application owns its own state. The local SDK 1.0.0 is released; applications and wire 1.0 remain UNRELEASED. It is not release or certification evidence." src="docs/diagrams/system-map-light.svg" width="860">
</picture>
</a>

Full-size vector figure: [light](docs/diagrams/system-map-light.svg?raw=true) · [dark](docs/diagrams/system-map-dark.svg?raw=true).

The [NCP System Design report](output/pdf/ncp-system-design.pdf) is the standalone technical reference.
It explains the design, the equations, and the evidence boundary of each scope.
A Lean 4 file checks its discrete arithmetic.

**Release status: local SDK 1.0.1 is released, and product v1 and wire 1.0 are unreleased.**
The standalone `ncp-local` Rust and Python packages are released as version `1.0.1` under the tag `sdk-v1.0.1`, after `1.0.0` under `sdk-v1.0.0`.
The [SDK release record](local/modular/SDK_RELEASE.md) states the released scope, the council decision, and the verification steps.
The applications have source controls and selected native evidence.
Complete qualification of their declared installed combinations and final product v1 remain open.
Read the [architecture, interface mathematics, evidence, and remaining work](local/modular/STATUS.md) for the current modular scope.
The [v1 preparation notes and checklist](local/modular/PREPARATION.md) collect the supported evidence and outstanding prerequisites.
No package-registry upload has taken place.

In the intended paper-driven workflow, Engram extracts candidate evidence from a PDF for review.
After evidence review, Engram constructs a supported network and experiment, configures CREBAIN, and coordinates execution and reporting.
Prisoma experiment services and Galadriel monitoring for possible sensor tampering remain optional.
The other applications can run without Galadriel. An anomaly does not prove an attack.

Current native tests use explicit plans and scenes. They do not establish arbitrary-paper reproduction.
The [target ownership flow](local/modular/STATUS.md#target-a-paper-driven-experiment) distinguishes that goal from current measured behavior.

## Select the applications you need

| Component | Implemented use | Current evidence boundary |
| --- | --- | --- |
| [NCP modular SDK](local/modular/owner.md) | Independent Rust and Python owners and clients for installed application contracts and bounded buffers. | SDK controls do not qualify an application's native behavior or resources. |
| [Engram NEST application (private source)](https://github.com/sepahead/Paper2Brain/tree/main/packages/ncp-nest) | Run a persistent neural network or select the guarded body/neural host CLI. | Native host comparisons retain exact count/rate and payload results. Private repository access is required. |
| [CREBAIN sensor application](https://github.com/sepahead/crebain/tree/main/integrations/ncp-force-ground-sensors) | Run an explicitly installed body through `body_session`, or use caller-owned streams through `SensorSession`. | Installed CLI and body/neural cases cover selected workloads. Each advertised configuration needs its own qualification. |
| [CREBAIN checkpoint family](https://github.com/sepahead/crebain/blob/main/integrations/ncp-force-ground-sensors/FAMILY.md) | Retain a live native checkpoint and serve separately bound restored continuations. | The selected E1 study checks original pressure bytes and final CPU equality. It does not restore arbitrary runtime state. |
| [CREBAIN city sources](https://github.com/sepahead/crebain/tree/main/integrations/ncp-force-city-sources) | Control 1–256 entities in one world with separately selected world-fixed sensor sources. | Native cases retain delivery and fault bounds, with a separate integration-law hull certificate. Complete resource and general tracking qualification remain open. |
| [Prisoma transcript](https://github.com/sepahead/prisoma/tree/main/integrations/ncp-transcript) | Capture original NCP exchanges from selected peers and verify terminal completeness. | Capture does not launch a simulator or validate an experiment's scientific result. |
| [Prisoma Agent Bridge](https://github.com/sepahead/prisoma/tree/main/integrations/agent-bridge) | Record sensor execution, forecast commitments, and restored labels through the selected application contract. | The native E1 study completed 112 episodes. Its forecast result was null or inconclusive under the frozen useful-margin requirement. |

Engram, CREBAIN, and capture are independently selectable.
A selected composition must satisfy every participating application's contract and resource limits.
The SDK supplies no automatic application discovery, downloaded decoder, or mandatory central runtime.

CREBAIN's scalar sensor application admits one simulated drone and no city solids.
It supports zero through four RGB cameras, thermal cameras, or microphones, with at least one sensor overall.
Camera-free selections require no Node or graphics process.
The [installed body guide](https://github.com/sepahead/crebain/tree/main/integrations/ncp-force-ground-sensors/python) explains the runtime prerequisites and lifecycle contract.

The separate city contract adds whole-roster control and source recipients without widening the scalar or checkpoint-family contracts.
The [current evidence](local/modular/STATUS.md#implemented-and-observed) links each campaign to its owning source, workload, result, and limitations.

## Remaining product v1 work

The remaining work includes:

- Complete installed qualification, lifecycle controls, and reproducible distribution for each advertised optional combination.
- Measure the declared workload and resource envelope, including supported sensor sizes and entity counts.
- Qualify declared many-drone workloads within their exact contact, resource, and lifecycle requirements.
- Extend experiment evidence beyond E1's null or inconclusive forecast result before claiming general model quality or policy benefit.
- Qualify additional advertised application roles, including selected monitoring, through their own typed contracts.

These requirements need implementation or operating evidence according to the owning application contract.
Selected demonstrations do not establish real-time operation, controller stability, sensor accuracy, or model quality.

## Earlier four-owner reference control

The earlier `ncp.local-lockstep.v1` reference remains a separate regression control.
Its [release registry](local/release.v1.json) records its fixed roles, packages, and outstanding publication gates.
Its intended tag remains `local-v1.0.0`.
That registry does not qualify the modular applications above or define the complete final product scope.

The broader `1.0.0-rc.1` candidate retains its [separate scope](docs/1.0-scope.md) and release blockers.
The latest published legacy release remains `v0.8.0`, with an incompatible wire.

![Engram owns NEST and sequences private NCP exchanges with the CREBAIN body, Prisoma capture, and record-only Galadriel monitor.](docs/local-v1/architecture.svg)

[Open the scalable architecture SVG](docs/local-v1/architecture.svg).
The figure shows this reference experiment's ownership and communication.
It is not a release receipt.

| Owner | Responsibility | Authority boundary |
| --- | --- | --- |
| Engram | Maintain one NEST network and sequence the experiment. | Own neural execution and scientific interpretation. |
| CREBAIN | Advance simulated bodies and produce actual fusion diagnostics. | Apply the final simulated acceleration. |
| Prisoma | Reserve journal capacity and capture exact causal step pairs. | Verify storage completeness; grant no command authority. |
| Galadriel | Run its actual statistical detector on the supplied diagnostics. | Record results and abstentions; grant no command authority. |
| NCP | Define shared shapes, limits, identities, and outcomes. | Provide a contract and SDKs; own no central runtime process. |

In this reference, the run owner uses separate private process pipes for each peer.
Peer engines and stores cannot become alternative runtime integration paths.
Each request binds the exact profile, role, run, generation, sequence, operation, and body.
The receiver retains its complete outcome until the caller acknowledges that outcome's digest.

Capture reservation precedes dependent neural and body mutation.
A lost response does not establish whether execution occurred.
The owner preserves known results, records unresolved dispatches, and retires uncertain generations.
Same-generation crash resume is excluded.

## Supported reference envelope

| Property | Reference contract |
| --- | --- |
| Host qualification target | Darwin, trusted installed applications, private pipes, and the selected process sandbox. |
| Entities | One through three, with a frozen ordered roster. |
| Run length | At most 1,024 coupled steps. |
| Shared step duration | 1 through 1,000 milliseconds; applications can impose stricter limits. |
| Coordinates | East, north, up; position in meters, velocity in meters per second. |
| Action | Simulated acceleration in meters per second squared. |
| Wire | A four-byte big-endian length followed by at most 65,536 JSON bytes. |
| Identity | Closed typed data and domain-separated digests with exact binary64 round trips. |
| Capture | Bounded lossless capture with complete terminal verification. |
| Monitoring | Record-only output with explicit insufficient-evidence results. |
| Recovery | Exact live result lookup and acknowledgement; no re-execution of a released operation. |

Engram's reference application ran on NEST Simulator 3.9.0.
Engram now targets NEST Simulator 3.10.0, and its active environment has not yet moved.
It supports five fixed neuron profiles and one tested persistent update/readout mechanism.
The [local guide](docs/local-v1/README.md) states the stricter application bounds.

This CREBAIN adapter supplies one Visual modality per entity.
Galadriel's selected detector requires at least two modalities.
A ready Visual channel therefore remains insufficient for a cross-modal verdict.
Three innovation dimensions do not become three modalities.

Haldir-gated execution is unsupported by this profile.
Haldir's existing velocity-command semantics do not define this acceleration interface.
A gated request must fail before preparation.
Remote endpoints, physical actuation, and real-time guarantees are also excluded.

## Learn the reference contract

The [mathematical guide](docs/local-v1/math-guide.md) defines the symbols, units, assumptions, and operating bounds.
It explains delayed spike readout, innovation statistics, exact outcomes, and capture completeness through worked examples.

- [Eight-page vector PDF](docs/local-v1/ncp-local-v1-guide.pdf)
- [Scalable step-order SVG](docs/local-v1/step-order.svg)
- [Exact profile and semantic contract](docs/local-v1/profile-contract.md)
- [Ten-approach reference-profile decision and five review lenses](docs/local-v1/decision.md)
- [Original 70 acceptance requirements and current evidence status](docs/local-v1/acceptance-70.md)

The JSON descriptor is canonical for this reference profile's local wire.
The [release registry](local/release.v1.json) registers that descriptor and its separate publication requirements.
Application profiles own their additional configuration and execution rules.
An inconsistency between these sources and an implementation blocks release.

The older `contract/*.v1.json`, protobuf, schema, and conformance hierarchy continues to govern the broader candidate only.
The [historical overview](https://github.com/sepahead/NCP/blob/11a1931871fbd27235bf53dbb5e55227b78d857e/README.md) preserves that earlier release scope.
The generated [light diagram](docs/diagrams/overview-light.svg?raw=true) and [dark diagram](docs/diagrams/overview-dark.svg?raw=true) show the broader candidate's proposed admission gates.
They do not describe an implemented local-v1 runtime or close any gate.

## Implementations and verification

The packages, figure, and evidence classes of this section belong to NCP 1.

<a href="docs/diagrams/evidence-ladder-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/evidence-ladder-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/diagrams/evidence-ladder-light.svg">
  <img alt="Five evidence classes run from source controls to release. Each class permits only its own claim. The NCP 1.0 candidate has local and selected native evidence. Its independent and external gates are NOT RUN, and it is UNRELEASED. It is not release or certification evidence." src="docs/diagrams/evidence-ladder-light.svg" width="860">
</picture>
</a>

Full-size vector figure: [light](docs/diagrams/evidence-ladder-light.svg?raw=true) · [dark](docs/diagrams/evidence-ladder-dark.svg?raw=true).

| Package | Selected purpose | Independence |
| --- | --- | --- |
| [Local Rust SDK](local/rust/README.md) | Local framing, installed application contracts, bounded buffers, and outcome ownership. | Rust reference implementation. |
| [Local Python SDK](local/python/README.md) | Equivalent local contracts, buffers, and bounded client/owner behavior. | Independent pure-Python implementation; no Rust FFI. |
| [Broader candidate packages](docs/1.0-scope.md) | Historical migration and broader protocol development. | Separate candidate identities and unpassed release gates. |

The standalone Rust package has no dependency on the broader `ncp-core` candidate.
Its generated projection preserves the exact canonical module bytes.
Only test and example package imports change.
The projection gate checks every selected source and descriptor.

Run the maintained SDK gate with Python 3.11 or later:

```sh
python3 -I scripts/check_local_sdk.py --python python3
```

This gate includes source projections, independent language controls, and fresh installed-wheel checks.
It grants no application or release qualification.

From the repository root, run the focused source and Rust gates:

```sh
python3 scripts/project_local_rust.py --check
cargo test --manifest-path local/rust/Cargo.toml --locked
cargo clippy --manifest-path local/rust/Cargo.toml --all-targets --locked -- -D warnings
```

The [release registry](local/release.v1.json) lists this reference profile's bootstrap and operational requirements.
Final product v1 also requires the open modular and multimodal capabilities stated above.
A source test does not qualify an installed application.
The operational gate must start from immutable, pushed source and exact installed artifacts.
Terminal release evidence follows that gate.

The broader candidate's complete local regression command remains `scripts/check.sh`.
Its separate external gates remain required for a broader release.
Local profile qualification cannot close those gates.

## Scientific and operating limits

Protocol success does not validate a paper reproduction, calibrated posterior, controller stability, or physical safety.
Simulation records retain `calibrated_posterior=false`.
Missing data, malformed output, and unusable traces cannot become successful measurements.

Digests identify supplied bytes and labels.
They are not scientific signatures or loaded-model attestations.
The Darwin boundary assumes trusted installed applications.
It does not isolate arbitrary malicious code or all Mach and process metadata.

The neural controller is a bounded research example.
Its fixed encoding and readout do not claim training, optimality, or state-of-the-art control performance.
Measured timing and resource results must state their exact host, workload, and artifact scope.

## Project documents

- [Modular architecture, mathematics, evidence, and remaining work](local/modular/STATUS.md)
- [Earlier local reference scope, owners, and gates](docs/local-v1/README.md)
- [Broad candidate specification](NEURO_CYBERNETIC_PROTOCOL.md)
- [Broad candidate security contract](SECURITY.md)
- [Broad candidate release ledger](RELEASE_READINESS.md)
- [Frozen wire-0.8 baseline](docs/0.8-current-baseline.md)
- [NCP System Design report](output/pdf/ncp-system-design.pdf)
- [System-design PDF build and comparison](docs/publication/README.md)
- [Closed-loop identity, timing, and stability](docs/implementation/CLOSED_LOOP_MATH.md)
- [Advisory reviews of NCP 2, with their probes and prototypes](reviews/ncp2-advisory/README.md)
- [Documentation style](DOCUMENTATION_STYLE.md)
- [Contribution workflow](CONTRIBUTING.md)
- [Versioning policy](VERSIONING.md)

## Further work

This list holds all work that remains before and after the NCP 2 tag. The [status of NCP 2](docs/NCP-2-STATUS.md) explains each item, and the [release record](docs/release/NCP-2.0.0.md#gates-for-the-tag) gives the state of each gate.

**Decisions of the owner**

1. Decide which parts the `v2.0.0` tag freezes. The advisory design review recommends to freeze the exercised core and to keep streams, the Zenoh binding, contract schemas, the key and TLS guidance, and both profiles provisional.
2. Tag and publish the packages after the gates below ([owner steps](docs/release/NCP-2.0.0.md#owner-steps)).

**Before the tag**

3. Speed of the Python SDK. A small call takes 53.6 µs, against 37.1 µs before revision 3 ([speed bisection](benchmarks/comparison/speed-by-revision/README.md#second-run)). The remaining cost is in the frozen dataclasses of each call and in the strict frame codec. A further change must keep the model check, the vectors, and the conformance check passing.
4. Run the NEST and multi-agent timings with the final revision of the SDKs. They ran only with the SDKs before revision 3.
5. Measure the Zenoh binding in a benchmark.
6. Model-check the rounds profile.
7. Run both gates in hosted CI at the commit that the tag names.
8. If the SDKs change again, run the fault campaigns, the NEST content runs, the comparison benchmark, and the speed bisection again.

**Independent evidence (NOT RUN)**

9. An implementation of the frozen parts by another author: a decoder, an owner, and a client.
10. An external review of the specification and of the security model.
11. Signatures, an SBOM, and provenance of the published files.
12. Qualification on Linux, between computers, and under sustained load. The campaigns and benchmarks ran on one macOS computer, mostly over loopback.

**Consumers and profiles**

13. CREBAIN, Prisoma, and Galadriel move their pins from revision 4 to the tagged revision.
14. A stream profile for sensors and advisories, first for Galadriel and the world of CREBAIN.
15. An authority profile for commands, with a lease and a term, first for CREBAIN and Haldir.
16. Haldir and Engram move from NCP 1 to NCP 2. NCP 1 stays on the main branch until the last project has moved.
17. The other open items of the [migration plan](docs/design/NCP-2-MIGRATION.md#open-work-after-revision-7): rounds revision 4, a composition document, a check of a profile's verification rules on a transcript, and the reader choices of the Zenoh binding.

**NCP 1 reference profile**

18. The work in [Remaining product v1 work](#remaining-product-v1-work).

Author and maintainer: **[Sepehr Mahmoudian](https://github.com/sepahead)**.

NCP uses either the [MIT](LICENSE-MIT) or [Apache-2.0](LICENSE-APACHE) license.
Use an immutable release's citation metadata when citing that release.
Repository HEAD and the local candidate are not published release evidence.
