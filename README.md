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
Suppose the owner advanced a neural network and the connection broke before the reply.
Sending the same action as a new request can advance the network twice.
NCP 2 limits a **wire request** to at most one start and reports uncertainty when evidence is missing.
This applies to a positive sequence number under [the exchange assumptions](spec/NCP-2.md#77-properties).
The application must still identify the logical action and record durable effects.
A new request can repeat that action. A start alone cannot prove completion.

Each application defines its steps and data in a contract.
**Release candidate:** [specification revision 8](spec/NCP-2.md), wire `2`, Python `2.0.0rc8`, Rust `2.0.0-rc.8`.
No final tag or registry release. [What is still open?](docs/release/NCP-2.0.0.md#gates-for-the-tag)

## Choose a simulation arrangement

[See how the modules fit together](docs/NCP-2-MODULES.md). Start with one client and one owner. Add a scheduler when more than one simulator must contribute to a tick. A separate analysis program can [check a damaged dashboard export](benchmarks/route-evidence/README.md) without adding a dependency to the exchange.

| You need | Start with | Rule that prevents an extra step |
| --- | --- | --- |
| One network and one robot | [One owner and one client](python/README.md#an-owner-and-a-client) | Advance the network once. Wait for the body to accept the proposal for its current state. |
| One network and several worlds | [Fan-out](python/examples/topology.md) | Read the network once per tick. Route the same response identity to each destination. |
| Several populations or neurons feeding one part | [Ordered fan-in](rust/examples/topology.rs) | Define the contributions, their units and a reduction order. Apply one combined proposal, not one step per connection. |
| Several independent networks and worlds | [Two-phase scheduler](python/examples/topology.md#scheduling-and-partial-results) | Run independent owners in parallel. Check every required network output before starting any world. Stop after a partial wave. |
| Several clients advancing a shared world | [Rounds](spec/NCP-2-ROUNDS.md) | Bind one member to one opening. Apply a sealed batch in member order, not arrival order. |
| A member lost a round reply | [Read-only receipt lookup](docs/NCP-2-ROUND-RECEIPTS.md) | If the owner retained the result, recover it by the original request identity. A missing receipt never means the step did not run. |
| One writer and a replacement after failure | [Lockstep](spec/NCP-2-LOCKSTEP.md) | A new `open` only reads. A successful `take` fences earlier steps. A clock sample alone is not a checkpoint. |

Give each mutable simulation kernel **one writer**. The scheduler cannot detect two wrappers around the same external kernel.
A timeout can leave some owners ahead. Never use a new connection to repeat an uncertain action automatically.
Use the [Python and Rust examples](python/examples/topology.md) to compare serial and scheduled results.
The [Engram to CREBAIN check](benchmarks/application-loop/RESULTS.md) includes all four layouts and a lost reply on both NEST versions. You can replay the 94 recordings with just Python and this checkout.
The [NEST study](benchmarks/nest-campaign/rust-owner/README.md) also runs the NCP **owner** in Rust through PyO3 and PyNEST.
Read the [evidence review](docs/NCP-2-EVIDENCE.md) before relying on the counts and timings.

## Why NCP 2 exists

A closed-loop experiment couples programs that different people write: a simulated brain such as NEST, a simulated body or world, monitors, and recorders.
Each program runs in its own process, and they work in steps.
Four failures can make the result of such an experiment wrong without a visible error:

1. **A step runs twice.** A client sends a request again after a timeout, and the owner executes both copies. The simulation then advances two steps instead of one.
2. **The client does not know whether a step ran.** The connection breaks after the owner executed the step but before the response arrived. A client that guesses "not executed" sends the step again.
3. **Data changes on the way.** A damaged message, or a message that another connection replays, gives the receiver false data.
4. **Nobody can check the run afterwards.** Without a complete record in order, a result cannot be traced to the messages that made it.

A project can implement these rules with gRPC, ZeroMQ, HTTP or Zenoh. The standard call alone cannot determine whether a remote simulation advanced after a lost reply.
NCP 2 defines a common answer for programs that follow the same rules.

| Failure | What NCP 2 does | Evidence |
| --- | --- | --- |
| A step runs twice | After opening, each request links to the previous response by identity. The owner can replay its last response for the matching duplicate in a live session. | Lean claim `AtMostOnce` and [reservation checks](formal/COVERAGE.md). A regression in an earlier Python owner is documented [here](docs/NCP-2-EVIDENCE.md#the-result-can-fail-after-the-step-starts). |
| The client does not know | A client with a verdict reports whether the request started or could have started. The model rules exclude a false report of no start under the stated assumptions. A dead client may give no report. | Lean claims `ClientTruthful`, `ClientTruthfulAcrossRestarts`, `NamelessReplaySafe`, and `RetryIdentical`; exhaustive checks of Python (5.15M core, 13.6M 2-fault lockstep, 1,862 rounds) and compiled Rust (35,947 core states); 9,690 fault trials (protocols 10, 11, and 12) + 6.6M soak calls |
| Data changes on the way | Each message carries a SHA-256 digest, or an HMAC-SHA-256 with a shared key. Only a valid, version-2 byte-stream notice bound to the current session and receipt can rule out a start. | Differential fuzzing of both decoders (200k frames/gate), fault trials with damaged and replayed frames |
| Nobody can check the run | The responses of a session form a hash chain. A verifier checks a transcript of the session afterwards. | Lean claims `Commitment`, `TranscriptSound`, `TranscriptComplete`, `TranscriptCommitment`, and offline Rust/Python verifiers |

<a href="docs/diagrams/ncp2-why-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/ncp2-why-dark.svg">
  <img alt="The tested NCP 2 calls bind each request to the last reply and can report an uncertain start. Other rows describe the specific benchmark programs. The links differ." src="docs/diagrams/ncp2-why-light.svg" width="860">
</picture>
</a>

<a href="https://raw.githubusercontent.com/sepahead/NCP/main/assets/figures/ncp2-why.png"><img src="assets/zoom.svg" alt="Zoom in" width="100" height="28"></a>

The cost depends on the work in a call. For example, at `c07127c` a small request with no returned spikes took 9.7 µs between two Rust programs and 34.5 µs between two Python programs over pipes. Raw pipes without the exchange rules took 4.6 and 9.0 µs respectively. These are not revision 8 timings. [Compare the distributions and limits](#time-of-one-call).
The [layered baseline](benchmarks/equivalent-baseline/README.md) controls more of the application work. The [matched studies](benchmarks/matched/README.md) specify checks for every reply and a fresh process for each trial.
Choose NCP 2 if you need a per-request execution report across processes and can enforce the restart rules. For one reliable program a direct function call usually suffices. See the [comparison](docs/design/NCP-2-COMPARISON.md).

## NCP 2

NCP 2 replaces the earlier NCP 1 protocol families, whose final state stays in Git history and under the `v0.8.0`, `sdk-v1.0.0`, and `sdk-v1.0.1` tags.
[NCP 2 in plain words](docs/NCP-2-GUIDE.md) explains it with figures for readers without a background in protocols.
[Status of NCP 2](docs/NCP-2-STATUS.md) states what is ready, what blocks the tag, and how the December 2026 optimization recovered the revision-3 speed cost.
The [specification](spec/NCP-2.md) gives the exact normative rules. The [design record](docs/design/NCP-2-DESIGN.md) explains each decision and the measured alternatives.

<a href="docs/figures/ncp2/ncp2-architecture-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/figures/ncp2/ncp2-architecture-dark.svg">
  <img alt="The left column follows a step through coordination, transport, frame and owner rules. The right explains model proofs, bounded searches, executable comparisons, fault trials and NEST recordings." src="docs/figures/ncp2/ncp2-architecture-light.svg" width="860">
</picture>
</a>

<a href="https://raw.githubusercontent.com/sepahead/NCP/main/assets/figures/ncp2-architecture.png"><img src="assets/zoom.svg" alt="Zoom in" width="100" height="28"></a>

| Earlier experiments on one laptop | NCP 2 (builds listed below) | NCP 1.0.1 | Record |
| --- | --- | --- | --- |
| One call with a small result, Rust to Rust | 9.7 µs (15 December 2026), 9.0 µs before revision 3 | 37.2 µs | [Comparison benchmark, protocol 6](benchmarks/comparison/README.md#results-of-protocol-6) |
| One call with a small result, Python to Python | 34.5 µs (15 December 2026), 38.8 µs before revision 3 | 473.6 µs | [Comparison benchmark, protocol 6](benchmarks/comparison/README.md#results-of-protocol-6) |
| One call over the Zenoh binding, Rust to Rust | 65.1 µs (`N = 0`, +12.5 µs / 1.24x over raw Zenoh + SHA-256), 1,127.7 µs (`1 MiB`, 1.03x) | not measured | [Zenoh binding benchmark](benchmarks/zenoh-benchmark/README.md) |
| Time added to each 1 ms step of a NEST network, Rust client (16 December 2026) | 23.3 to 34.0 µs (Python: 46.9 to 66.5 µs) | 216.2 to 245.0 µs (Python: 487.1 to 521.3 µs) | [NEST campaign, protocol 6](benchmarks/nest-campaign/README.md#in-short-protocol-6-and-content-protocol-5-december-2026-sdks) |
| NEST content with seven neuron models | Each client matched 691,200 individual replies over 576 trials, including quiet intervals | no measurement | [Content protocol 6](benchmarks/nest-campaign/step-replay/README.md) |
| Pipes, Unix sockets and TCP | 8,730 fault trials and 6.6 million calls in nine separate long runs | earlier studies use different faults | [Scope of the checks](docs/NCP-2-EVIDENCE.md) |
| Fault trials over the Zenoh binding: lost, repeated, delayed, and replayed messages, two simultaneous faults, killed and restarted owners (15 December 2026) | 960 trials (protocol 11): no wrong result, no step run twice, no false verdict, 840/840 network-only sessions completed (E1–E4, Z1–Z2 hold) | not run | [Fault campaign](benchmarks/fault-campaign/README.md#results-of-protocols-10-and-11) |
| One round over 256 programs from one host (`call_all`, 16 December 2026) | 1.03 ms (`644.5 µs` 8-thread `split`, Rust), 2.98 ms (Python) | not measured | [Multi-agent benchmark, protocol 2](benchmarks/multi-agent/README.md#results-of-protocol-2-december-2026-sdks) |
| 64 agents sharing one world in rounds (16 December 2026) | **749.5 µs** (Rust `Rounds`, 3.60x faster), 2.70 ms (Python `Rounds`), identical final state across Rust and Python | no rounds profile | [Multi-agent benchmark, protocol 2](benchmarks/multi-agent/README.md#results-of-protocol-2-december-2026-sdks) |

Earlier results apply to the programs measured then. The [current tables](#time-of-one-call) include both the median and the 99th percentile.
Revision 3 rebuilt both SDKs around pure state machines for formal verification. That change made small Python calls 1.5x slower ([bisection by revision](benchmarks/comparison/speed-by-revision/README.md)).
The November 2026 speed changes (`9df6b71`) recovered part of that cost. The December 2026 optimization (`3d9e213`) cut Python calls per exchange from 292 to 162 while keeping pure immutable state machines and all revision-7 rules intact.
In the [third bisection run](benchmarks/comparison/speed-by-revision/README.md#third-run), the final medians were 35.6 µs in Python and 9.5 µs in Rust. Python's earlier 39.0 µs reference excludes two second parses. Including them gives 39.2 µs. See [the calculation](docs/NCP-2-EVIDENCE.md#e06-incorrect-published-percentiles).
The [comparison experiment](benchmarks/comparison/README.md#results-of-protocol-6) timed different programs. A difference of medians does not isolate a protocol cost.
Raw polling over iceoryx2 0.10.0 took 0.8 to 1.3 µs up to 1,788 spikes per call in [comparison protocol 4](benchmarks/comparison/README.md#results-of-protocol-4). This program did **not** run NCP over shared memory.

### Choose a link and a call mode

A pipe or private Unix socket is a simple local starting point. The optional [iceoryx2 adapter](bindings/iceoryx2/README.md) uses a dedicated local pair. The owner is Rust and the client can be Python or Rust. Use [Zenoh](bindings/zenoh/README.md) for routed queries or publication streams.
The selector can choose the first eligible route **before** `open`. The caller supplies trusted offers, locality, credentials, capacity and readiness. The selector does not discover or switch an active session.

[Checked calls](docs/design/checked-calls.md) add request and reply schemas, bounded producer queues and an owner-issued limit on admitting a callback. Only waiting tickets can be cancelled. The lease does not guarantee when the callback will finish.
[Publication streams](spec/NCP-2.md#8-streams) are different: they can report gaps, but do not acknowledge a step.

- **SDKs and bindings.** The [Python SDK](python/README.md) uses only the standard library. The [Rust SDK](rust/README.md) uses five direct crates (`serde`, `serde_json`, `sha2`, `socket2`, `getrandom`). Both SDKs provide composable channels (`Pipe`, `UnixSocket`, `Tcp`, `MemoryChannel`, `TappedChannel`, and runtime `Box<dyn Channel>`), `serve_channel`, heterogeneous `call_all`, and both opt-in profiles (`Lockstep` and `Rounds`). The optional [Zenoh binding](bindings/zenoh/README.md) carries the same frames between computers with mutual TLS and access control.
- **Model proofs.** The [Lean development](formal/README.md) includes 48 protocol claims, six results about observable state and a [separate operational model](formal/COVERAGE.md). It separates evidence used to check a decision from information used to make it. A new counterexample shows why a restored clock alone cannot justify reusing an old history. The [evidence review](docs/NCP-2-EVIDENCE.md) gives the assumptions, checks and limits.
- **Which build ran?** The December tests used several revision 7 builds. Comparison 6, the layered baseline, Zenoh timing, faults 10 and 11 and NEST content 5 used `c07127c`. That revision scheduled ten builds for the speed test. The two-fault Lockstep check used `9ae9aa6`. Faults 12, multi-agent 2 and NEST timing 6 used `93fa84a`. [NEST content 6](benchmarks/nest-campaign/step-replay/README.md) used `4dc4746` with a separate test harness. [The review](docs/NCP-2-EVIDENCE.md) identifies new runs and recalculations.
- [What NCP 2 changes from NCP 1](docs/design/NCP-1-SHORTCOMINGS.md) maps each known shortcoming of NCP 1 to its fix, its check, and the open work.
- [NCP 2 compared with other tools](docs/design/NCP-2-COMPARISON.md) compares NCP 2 with general IPC (gRPC, ZeroMQ, Zenoh, HTTP/1.1, iceoryx2, ROS 2), computational-neuroscience frameworks (MUSIC, HBP/EBRAINS NRP-core and TVB–NEST co-simulation, Blue Brain ZeroEQ/SONATA/CoreNEURON, Arbor, NEST Server, PyNN), and co-simulation standards (FMI 3.0, DCP, HELICS, HLA), with a primary source for each statement.
- Consumers move from NCP 1 to NCP 2 in the order of the [migration plan](docs/design/NCP-2-MIGRATION.md). Historical NCP 1 code stays available in Git history and under the `v0.8.0`, `sdk-v1.0.0`, and `sdk-v1.0.1` tags.

## NCP 2 benchmarks: speed, lag, and correctness

The historical comparison and timing tables below use predeclared schedules in three shuffled blocks on one laptop (Apple MacBook Pro, M4 Max, macOS 26.5.1).
A median is the median of the three block medians. A 99th percentile is the median of the three block 99th percentiles. Each benchmark README lists every value, block range, run condition, and limit.

### Time of one call

One call sends a small request and receives N spikes back in the response, 12 bytes per spike (4-byte `uint32` neuron ID plus 8-byte `float64` timestamp), between two processes on the laptop. The four tested payload sizes per single call are ~16 B (`N = 0`), 1.5 KiB (`N = 127`), 21 KiB (`N = 1,788`), and 1 MiB (`N = 87,381`). The table gives [comparison protocol 6](benchmarks/comparison/README.md#results-of-protocol-6), with commit `c07127c` (15 December 2026), on the power adapter, with 0 disturbed runs.
Each cell gives the median followed by the 99th percentile, in microseconds (µs).
The tables come from [the recorded blocks](benchmarks/readme_times.py).
NCP 2 checks the frame digest. The other programs use no added application digest unless marked + SHA (SHA-256).
They can still perform transport checks. Each column gives the number of spikes returned in one call.

<!-- timings-calls:begin -->
| Rust client and server | 0 spikes | 127 spikes | 1,788 spikes | 87,381 spikes |
| --- | ---: | ---: | ---: | ---: |
| NCP 2, pipe | 9.7 / 16.2 | 14.9 / 23.7 | 33.0 / 46.5 | 912.5 / 1,077.4 |
| NCP 2, Unix socket | 10.2 / 17.8 | 15.5 / 22.4 | 33.6 / 47.5 | 823.1 / 1,064.7 |
| NCP 2, TCP | 25.2 / 34.6 | 30.8 / 38.4 | 51.5 / 62.9 | 963.8 / 1,194.5 |
| gRPC (tonic), Unix socket | 35.1 / 48.4 | 34.5 / 48.7 | 57.2 / 76.7 | 1,199.5 / 1,347.0 |
| gRPC (tonic), TCP | 47.6 / 62.6 | 47.0 / 75.4 | 54.2 / 67.8 | 235.0 / 426.5 |
| gRPC (tonic), TCP + SHA | 47.7 / 63.9 | 49.2 / 61.3 | 74.4 / 101.5 | 1,137.5 / 1,323.9 |
| Zenoh, TCP | 57.4 / 91.3 | 58.5 / 98.2 | 63.0 / 110.3 | 365.3 / 2,559.5 |
| Raw pipe | 4.6 / 9.5 | 7.6 / 11.0 | 8.4 / 12.9 | 150.8 / 168.6 |
| Raw pipe + SHA | 5.1 / 11.1 | 8.8 / 13.8 | 23.4 / 32.5 | 882.5 / 1,031.1 |

| Python client and server | 0 spikes | 127 spikes | 1,788 spikes | 87,381 spikes |
| --- | ---: | ---: | ---: | ---: |
| NCP 2, pipe | 34.5 / 64.1 | 58.5 / 82.1 | 76.3 / 107.3 | 865.6 / 1,054.5 |
| NCP 2, Unix socket | 34.9 / 62.1 | 61.0 / 84.3 | 75.4 / 93.0 | 763.2 / 938.0 |
| NCP 2, TCP | 47.8 / 75.2 | 67.2 / 102.9 | 84.4 / 130.0 | 898.6 / 1,038.5 |
| ZeroMQ, ipc | 56.4 / 72.6 | 57.1 / 80.5 | 79.7 / 99.9 | 1,057.1 / 1,118.4 |
| ZeroMQ, TCP | 63.0 / 96.0 | 65.8 / 107.7 | 87.9 / 108.7 | 181.9 / 322.2 |
| ZeroMQ, TCP + SHA | 67.5 / 102.5 | 67.8 / 90.9 | 107.9 / 134.2 | 929.2 / 1,116.7 |
| Zenoh, TCP | 62.9 / 108.8 | 64.2 / 116.4 | 66.4 / 115.8 | 153.5 / 255.5 |
| HTTP/1.1, TCP | 76.8 / 111.6 | 78.1 / 110.6 | 77.6 / 106.1 | 150.0 / 252.4 |
| gRPC (grpcio), Unix socket | 113.9 / 204.0 | 116.2 / 189.8 | 167.0 / 232.7 | 3,640.9 / 4,763.9 |
| gRPC (grpcio), TCP | 124.9 / 203.7 | 125.8 / 190.7 | 130.3 / 213.7 | 242.7 / 380.0 |
| gRPC (grpcio), TCP + SHA | 127.9 / 197.6 | 132.9 / 228.0 | 150.1 / 235.8 | 972.2 / 1,153.5 |
| Raw pipe | 9.0 / 14.7 | 9.0 / 13.6 | 10.8 / 19.2 | 187.0 / 218.2 |
| Raw pipe + SHA | 11.3 / 16.9 | 10.4 / 22.8 | 25.5 / 39.5 | 812.6 / 954.6 |
<!-- timings-calls:end -->

The raw pipe is cheaper in many cases. Its two programs make fewer checks.
The measured median for Rust NCP 2 at 1,788 spikes is 33.0 µs over a pipe.
The reciprocal of a median duration does not measure sustained throughput.

For Python, compare NCP 2 with ZeroMQ over the same kind of link, loopback TCP.
With no spikes, NCP 2 takes 47.8 µs and ZeroMQ takes 63.0 µs.
With 87,381 spikes, ZeroMQ takes 181.9 µs and NCP 2 takes 898.6 µs.
Adding the benchmark digest to ZeroMQ gives 929.2 µs in that condition.
This controls one check. The two programs still provide different services.
At 1,788 spikes, NCP 2 has a lower median on TCP but a higher 99th percentile than plain ZeroMQ.
A lower median alone cannot settle a deadline question.

The [comparison plan](benchmarks/comparison/PROTOCOL-2.md) tests three smaller payloads.
Rust beat the selected gRPC and Zenoh programs in all nine comparisons with added digests (R2).
Python beat gRPC in six (R3). The broader replication failed (R1).
At 1,788 spikes, Python NCP 2 over a pipe took longer than HTTP in two blocks (H5).
See the [calculation and evidence limits](docs/NCP-2-EVIDENCE.md).

<a href="docs/figures/ncp2/ncp2-latency-comparison-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/figures/ncp2/ncp2-latency-comparison-dark.svg">
  <img src="docs/figures/ncp2/ncp2-latency-comparison-light.svg" alt="Round trips in three studies show the effect of payload size, protocol, transport and implementation. Raw pipes can cost less. The plots compare medians on one machine." width="860">
</picture>
</a>

<a href="https://raw.githubusercontent.com/sepahead/NCP/main/assets/figures/ncp2-latency-comparison.png"><img src="assets/zoom.svg" alt="Zoom in" width="100" height="28"></a>

<a href="docs/figures/ncp2/ncp2-speed-evolution-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/figures/ncp2/ncp2-speed-evolution-dark.svg">
  <img src="docs/figures/ncp2/ncp2-speed-evolution-light.svg" alt="Ten builds timed over a pipe. Seven of the 200 Python runs had a second parse and the reported timing curve excludes those seven. Stacked values are differences between medians." width="860">
</picture>
</a>

<a href="https://raw.githubusercontent.com/sepahead/NCP/main/assets/figures/ncp2-speed-evolution.png"><img src="assets/zoom.svg" alt="Zoom in" width="100" height="28"></a>

### Lag added to a running simulation

Coupled to the NEST simulator, a host asks NEST to advance its network by one step and waits for the result ([NEST campaign, protocol 6](benchmarks/nest-campaign/README.md#in-short-protocol-6-and-content-protocol-5-december-2026-sdks), December 2026 SDKs, commit `93fa84a`, 774 of 774 runs, 0 disturbed).
The table shows the coupling time added to each exchange, measured inside the processes, in µs. Values span six configurations of the Brunel network (1,000 and 10,000 neurons on 1, 4, and 8 threads, one exchange per 1 ms of simulated time).

<!-- timings-steps:begin -->
| Coupling | Median (µs) | 99th percentile (µs) |
| --- | ---: | ---: |
| NCP 2, Rust host | 23.3 to 34.0 | 31.8 to 74.3 |
| NCP 2, Python host | 46.9 to 66.5 | 66.7 to 97.5 |
| Raw pipe | 7.5 to 11.2 | 11.4 to 21.4 |
<!-- timings-steps:end -->

When each step returns its spikes (part D4), NCP 2 adds **39.1 to 130.7 µs** with a Rust host and **70.8 to 170.7 µs** with a Python host. NCP 1.0.1 adds 433.0 to 1,357.3 µs (Rust) and 853.6 to 2,487.3 µs (Python) and cannot carry 10,000-neuron 5 ms steps because some steps exceed its 64 KiB frame limit.
A separate test subtracts the time for a direct, stepped simulation from the total elapsed time. The median difference per exchange was 264.0 µs with 10,000 neurons and 5 ms steps. It exceeded the planned limit of 150 µs (G3). The median time outside owner work was 130.7 µs (G7). Different work and scheduling times affect these measurements.
MUSIC exchanges events between programs in one Message Passing Interface (MPI) job. In the 99 MUSIC runs here, the delivered and recorded spike counts matched in 30 of 30 one-thread runs, 0 of 42 four-thread runs and 0 of 27 eight-thread runs. Counts alone cannot establish equal spike trains. See the [separate comparison of events](benchmarks/nest-campaign/music-threads/README.md). These observations concern the tested configuration.

<a href="docs/figures/ncp2/ncp2-nest-coupling-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/figures/ncp2/ncp2-nest-coupling-dark.svg">
  <img src="docs/figures/ncp2/ncp2-nest-coupling-light.svg" alt="In 216 trials each host reproduced the complete recorder contents. Across six Brunel settings the median time per 1 ms step outside owner work ranged from 23.3 to 34.0 microseconds for Rust and 46.9 to 66.5 for Python." width="860">
</picture>
</a>

<a href="https://raw.githubusercontent.com/sepahead/NCP/main/assets/figures/ncp2-nest-coupling.png"><img src="assets/zoom.svg" alt="Zoom in" width="100" height="28"></a>

In a [second study](benchmarks/nest-campaign/music-threads/README.md) we compared each
MUSIC channel against its own recorder in 64 runs. The following figure shows why
matching the total is insufficient. We used eight seeds and two connection forms.
The pattern concerns this installation. It does not identify the faulty component.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/figures/ncp2/ncp2-music-trains-dark.svg">
  <img src="docs/figures/ncp2/ncp2-music-trains-light.svg" alt="At four NEST threads the first four channels all carried the fourth cell's train. With one, two, four and eight threads, 1,000, 500, 250 and 125 channels respectively received the correct spike train in every run." width="960">
</picture>

<a href="https://raw.githubusercontent.com/sepahead/NCP/main/assets/figures/ncp2-music-trains.png"><img src="assets/zoom.svg" alt="Zoom in" width="100" height="28"></a>

### Correctness

- **Recount the uncertainty.** Among 1,575 selected final timeouts or closed connections, 982 have a logged start. The other 593 do not. Identical client reports can hide opposite start records. [Which trials count?](docs/NCP-2-EVIDENCE.md#same-reports-different-starts)
- **Two NEST installations.** On each of 3.10.0 and 3.11.0, Python and Rust owners at `51de40f` separately matched all 2,000 reference replies. In a separate MUSIC test, equal totals of 764 spikes hid 378 missing and 378 extra channel-time events. That link did not use NCP. [Inputs and limits](benchmarks/nest-campaign/rust-owner/README.md)

- **Per-reply test.** [Content protocol 6](benchmarks/nest-campaign/step-replay/README.md)
  adds 576 trials with eight seeds per setting, 1,000 or 10,000 neurons, and one, two, four
  or eight threads. Each client matched the direct device reads for all 88,228,392 spikes
  and 230,284,800 samples of the first 20 cells. The checks include quiet intervals
  and the exact floating-point values. The test measures when a reply contains an event.
  It cannot promise a time of delivery.

- **NEST records.** In [216 trials](benchmarks/nest-campaign/README.md#results-of-content-protocol-5) at `c07127c` each host matched all 33,082,902 reference spikes and 86,356,800 voltage samples, including multiplicities. There were 5,071,542 reference offsets with bits different from positive zero. The test compares whole runs. It cannot detect moving an intact record to a different reply.
- **Faults.** The [three studies](docs/NCP-2-EVIDENCE.md) on `c07127c` and `93fa84a` contain 9,690 trials and nine separate long runs. In 360 trials the client died and the test checked the owner. Of 9,330 step schedules, 841 have no recorded step report or start. No recorded step contradicted the checked start rule. The owner logged a start for 3,611 of 4,296 steps reported as possibly executed. The fault mix was chosen for testing.
- **One order for many agents.** With the `Rounds` profile (both Rust `ncp::Rounds` and Python `ncp.Rounds`), up to 256 agents sharing one world received the exact same result after each round, and Rust and Python `Rounds` produced the exact same 64-hex SHA-256 `final_state` across every `N` and every block ([multi-agent protocol 2](benchmarks/multi-agent/README.md#results-of-protocol-2-december-2026-sdks)).
- **Executable checks.** The [model guide](model/README.md) describes the bounded searches. Rust and Python owners match the compiled model on 20,000 traces. Client and transcript checks cover 24 cases. Both decoders agree on 200,000 test frames in the full check. This leaves untested executions.

<a href="docs/figures/ncp2/ncp2-reliability-faults-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/figures/ncp2/ncp2-reliability-faults-dark.svg">
  <img src="docs/figures/ncp2/ncp2-reliability-faults-light.svg" alt="Of 9,330 step schedules, 841 have no step report. The owner logged starts for 3,611 of 4,296 uncertain steps. A start need not imply completion." width="860">
</picture>
</a>

<a href="https://raw.githubusercontent.com/sepahead/NCP/main/assets/figures/ncp2-reliability-faults.png"><img src="assets/zoom.svg" alt="Zoom in" width="100" height="28"></a>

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

<a href="https://raw.githubusercontent.com/sepahead/NCP/main/assets/figures/ncp2-loop.png"><img src="assets/zoom.svg" alt="Zoom in" width="100" height="28"></a>

### What these results do not show

These measurements come from one laptop over local links and loopback TCP. They measure protocol overhead, not real simulation work, except in the NEST campaign. Other systems ran with default settings. NCP 2 sets 1 MiB socket buffers, which matters most at 1 MiB. Multi-host networks between separate computers, an external second implementation, and an independent security audit remain **NOT RUN**.

## Verification

Run the local NCP 2 gates from the repository root (Python 3.11 or later, Rust 1.88 or later, and Lean 4 via `elan`):

```sh
scripts/check_ncp2.sh --quick   # focused check while editing
scripts/check_ncp2.sh           # complete gate (20k oracle traces, 2-fault model check, 200k fuzz cases, Lean proofs)
scripts/check_ncp2_zenoh.sh     # optional Zenoh binding (Rust, Python, cross-language, mTLS/ACL)
scripts/check_ncp2_advisories.sh # RustSec advisories, licenses, banned features (needs cargo-deny 0.20.2)
python3 -IB scripts/check_ncp2_go.py  # 64-bit Go 1.26+ with race detection
PYTHON=/path/to/venv/bin/python bindings/iceoryx2/check.sh  # optional, separate toolchain
```

See [contributing](CONTRIBUTING.md#build-and-test) for additional tools and [the optional adapter](bindings/iceoryx2/README.md#check-and-compare) for the exact wheel version.
The [Go exchange witness](conformance/go/README.md) uses the specification and corpus as its project inputs. It covers a fixed contract, not all of NCP 2.
Local checks do not replace independent implementation, external review, multi-host Linux qualification, or signed release provenance.

## Scientific and operating limits

Protocol success does not validate a paper reproduction, calibrated posterior, controller stability, or physical safety.
Missing data, malformed output, and unusable traces cannot become successful measurements.

Digests identify supplied bytes and labels.
They are not scientific signatures or loaded-model attestations.
Measured timing and resource results must state their exact host, workload, and artifact scope.
See [`KNOWN_LIMITATIONS.md`](KNOWN_LIMITATIONS.md) for the complete list of limits and unexecuted gates.

## Project documents

- [Specification](spec/NCP-2.md) ([lockstep profile](spec/NCP-2-LOCKSTEP.md), [rounds profile](spec/NCP-2-ROUNDS.md), [rules data](spec/ncp2-rules.json))
- [NCP 2 in plain words](docs/NCP-2-GUIDE.md)
- [Status of NCP 2](docs/NCP-2-STATUS.md)
- [Evidence review](docs/NCP-2-EVIDENCE.md)
- [Release record](docs/release/NCP-2.0.0.md)
- [Design record](docs/design/NCP-2-DESIGN.md)
- [Migration plan](docs/design/NCP-2-MIGRATION.md)
- [Comparison with other tools](docs/design/NCP-2-COMPARISON.md)
- [What NCP 2 changes from NCP 1](docs/design/NCP-1-SHORTCOMINGS.md)
- [Formal proofs in Lean 4](formal/README.md) ([oracle](formal/ORACLE.md))
- [Bounded model checks](model/README.md)
- [Conformance corpus](conformance/README.md)
- [Advisory reviews of NCP 2](reviews/ncp2-advisory/README.md)
- [Security](SECURITY.md) · [Known limitations](KNOWN_LIMITATIONS.md) · [Governance](GOVERNANCE.md)
- [Documentation style](DOCUMENTATION_STYLE.md) · [Contribution workflow](CONTRIBUTING.md) · [Versioning policy](VERSIONING.md)

## Further work

The release target is the complete feature set. There is no smaller, core-only freeze.
The [release record](docs/release/NCP-2.0.0.md#gates-for-the-tag) separates historical checks, current candidate checks and outstanding external evidence.

1. Recheck the [SDK and consumer versions](docs/design/NCP-2-MIGRATION.md#current-consumer-inventory) and the workloads on their exact source commits. A published feature is not a deployed consumer.
2. Repeat the [fault and NEST schedules](benchmarks/qualification/README.md), the [matched comparisons](benchmarks/matched/README.md) and speed bisection after SDK changes.
3. Qualify all paths, including the bindings, profiles and optional modes. Report failed comparisons and unknown outcomes alongside successful runs.
4. Obtain a separately authored implementation, external review, sustained tests between Linux computers, and release-file inventories, signatures and provenance.
5. Complete the final build and hosted checks. The maintainer controls the public tag and package publication.

Author and maintainer: **[Sepehr Mahmoudian](https://github.com/sepahead)**.

NCP uses either the [MIT](LICENSE-MIT) or [Apache-2.0](LICENSE-APACHE) license.
Use an immutable release's citation metadata when citing that release.
Repository HEAD is a release candidate and is not published release evidence.
