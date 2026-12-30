# NCP — Neuro-Cybernetic Protocol

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/logo-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="assets/logo-light.svg">
    <img src="assets/logo-light.svg" width="180" alt="NCP logo">
  </picture>
</p>

NCP lets one program ask another to advance a simulation by one step.
If the reply is lost, the simulation may already have advanced. Sending a new request can run the step twice.

**NCP 2 limits each positive-sequence wire request to one start** under the [exchange assumptions](spec/NCP-2.md#77-properties).
It distinguishes a known start, a known refusal and an unknown outcome. A start does not prove completion.
The application must identify repeated actions across fresh requests and record durable effects.

**Release candidate 8** · [specification revision 8](spec/NCP-2.md) · wire `2` · [Python `2.0.0rc8`](python/README.md) · [Rust `2.0.0-rc.8`](rust/README.md).
No final tag or registry release. [What blocks the tag?](docs/release/NCP-2.0.0.md#gates-for-the-tag)

## Try it without a simulator

From this checkout, use Python 3.11 or later. No installation is necessary.

```sh
PYTHONPATH=python python3 -B python/examples/topology.py
python3 -IBS benchmarks/application-loop/verify.py
```

The [first command](python/examples/topology.md) runs two example kernels and two worlds for ten ticks.
It checks the two expected world commands and prints four local result identities per tick.
The [second command](benchmarks/application-loop/RESULTS.md) checks 914 exchanges in 94 recorded sessions without running either simulator.
The sessions belong to 30 Engram kernels, 32 proposal reducers and 32 CREBAIN worlds, counted across runs.

In four live loss tests, **both worlds replied, but the host saw only one reply**. The recorder sat before the point of loss.
The host refused both a repeat and the next tick. The recordings alone cannot prove what the host received.

## Choose a simulation arrangement

Give each mutable kernel or world **one writer**. A kernel can contain many networks. A world can contain several robots.
Two wrappers around one simulator still share its state.

<a href="docs/diagrams/ncp2-layouts-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/ncp2-layouts-dark.svg">
  <img src="docs/diagrams/ncp2-layouts-light.svg" width="860" alt="One or two kernels feed one or two worlds. The host checks all required observations before either world advances. If a required reply is missing, stop before the next tick.">
</picture>
</a>

<a href="https://raw.githubusercontent.com/sepahead/NCP/main/assets/figures/ncp2-layouts.png"><img src="assets/zoom.svg" alt="Zoom in" width="100" height="28"></a>

| Arrangement | What to do each tick |
| --- | --- |
| One network → one robot | [Call the owner](python/README.md#an-owner-and-a-client). Check the reply before sending a proposal to the body. |
| One network → several worlds | [Read once](python/examples/topology.md). Reuse the same observation and response identity on every route. |
| Several inputs → one part | [Combine inputs in plan order](rust/examples/topology.rs), not arrival order. Apply one proposal per world. |
| Several networks → several worlds | [Run independent owners in parallel](python/examples/topology.md#scheduling-and-partial-results). Check all required inputs before any world advances. |

When several clients share a world, [Rounds](spec/NCP-2-ROUNDS.md) applies a sealed batch in member order.
A member can [look up a retained result](docs/NCP-2-ROUND-RECEIPTS.md). A missing receipt does not prove refusal.
For a replacement writer, [Lockstep](spec/NCP-2-LOCKSTEP.md) requires a successful `take` to fence older steps. A clock reading is not a checkpoint.

## Why NCP 2 exists

A transport can deliver bytes. It cannot tell a client whether a simulator acted before the connection broke.
Use NCP when that distinction matters across programs. If one program owns all the state, a direct function call may suffice.

| Evidence for the pending request | What the client can conclude |
| --- | --- |
| `ok` or `result_too_large` | Execution started. In the second case, the result did not fit. |
| `declined` | The owner did not start this request and never will. The session can continue. |
| Final timeout or lost connection without a verdict | The outcome is unknown. Stop and reconcile the state before issuing another action. |

See [all verdicts](docs/NCP-2-GUIDE.md#what-a-response-tells-the-client), including the rules for rejections and notices.
Each admitted request after `open` identifies the preceding reply in that opening. On a retrying link, repeat only the same bytes in the same live opening.
The owner can return the retained reply without another start. If it cannot keep a reply after execution starts, it must [retire the opening](docs/NCP-2-EVIDENCE.md#the-result-can-fail-after-the-step-starts).

<details>
<summary>Which checks did the comparison programs perform?</summary>

<a href="docs/diagrams/ncp2-why-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/ncp2-why-dark.svg">
  <img alt="The tested NCP 2 clients track the last reply and can report an unknown start. The other rows describe specific programs, not limits of their transports." src="docs/diagrams/ncp2-why-light.svg" width="860">
</picture>
</a>

<a href="https://raw.githubusercontent.com/sepahead/NCP/main/assets/figures/ncp2-why.png"><img src="assets/zoom.svg" alt="Zoom in" width="100" height="28"></a>

These are choices in the [tested programs](docs/design/NCP-2-COMPARISON.md). Other applications can implement similar rules over gRPC, ZeroMQ, HTTP or Zenoh.

</details>

## NCP 2

The client and owner agree on the exact [application contract](spec/NCP-2.md#11-contracts) before work starts.
The contract defines the operations. The application defines their units and effects.
The [module map](docs/NCP-2-MODULES.md) separates the exchange from scheduling, transport and offline analysis.

<a href="docs/figures/ncp2/ncp2-architecture-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/figures/ncp2/ncp2-architecture-dark.svg">
  <img alt="A request passes from the scheduler through a channel to the owner. The checks distinguish model proofs, bounded searches, executable comparisons and recorded runs." src="docs/figures/ncp2/ncp2-architecture-light.svg" width="860">
</picture>
</a>

<a href="https://raw.githubusercontent.com/sepahead/NCP/main/assets/figures/ncp2-architecture.png"><img src="assets/zoom.svg" alt="Zoom in" width="100" height="28"></a>

### Choose a link and a call mode

- Start with a pipe or a private socket. Use [iceoryx2](bindings/iceoryx2/README.md) for a trusted local pair or [Zenoh](bindings/zenoh/README.md) for routed queries.
- Choose an eligible route **before** `open`. Never switch links to repeat an uncertain action. Follow the [security and dependency guidance](SECURITY.md).
- Use [checked calls](docs/design/checked-calls.md) to bound queued work and check types. Cancel only unsent work.
  The owner checks a shared lease before admitting a callback. It does not guarantee a completion time.
- Use [publication streams](spec/NCP-2.md#8-streams) for observations. They can reveal gaps but do not acknowledge a step.

### What did RC8 verify?

| Test at [SDK `52716db`](https://github.com/sepahead/NCP/commit/52716db0f7448b1caf7ddc1bb9ddd788d34f69a0) | Observation | Limit |
| --- | --- | --- |
| [Engram → CREBAIN](benchmarks/application-loop/RESULTS.md) | All four layouts matched serial execution on NEST 3.10.0 and 3.11.0. | Two scheduler workers, one NEST thread per kernel. No speed comparison. |
| [Python and Rust owners](benchmarks/nest-campaign/gap-owner/README.md) | On each build, each owner matched 2,000 direct reads from two networks and 1,000 from electrically coupled cells. | One or two NEST threads. Rust calls PyNEST through PyO3. Both owners share each reference. |
| [Recovery of a damaged export](benchmarks/route-evidence/README.md) | Both the low six bits and a 52-label code passed on the 24 observed input pairs per build. Only the second passed on all 561 modeled pairs. | Offline recovery of a requested acceleration under one specified fault. No authority to retry. |

A count can hide a change that matters to a controller. In one [gap-junction example](docs/NCP-2-NEST.md#keep-a-gap-junction-inside-the-solver), the first cell fired six times with or without the connection.
Its last spike moved from 92.3 to 95.8 ms. The second cell never fired, but its voltage changed.
This timing comparison was a follow-up observation. NEST solved the coupling inside one kernel.

## NCP 2 benchmarks: speed, lag, and correctness

**The timing tables below describe revision 7, not RC8.** The tests used one Apple M4 Max laptop with macOS 26.5.1, local links and loopback TCP.
For each statistic, the tables report the median of three shuffled blocks. They do not measure sustained throughput or network performance between computers.

### Time of one call

In the [Python TCP test](benchmarks/comparison/README.md#results-of-protocol-6), the median with no spikes was 47.8 µs for NCP and 63.0 µs for ZeroMQ.
At 87,381 spikes, ZeroMQ took 181.9 µs and NCP took 898.6 µs. Adding SHA-256 to ZeroMQ raised its median to 929.2 µs.
The programs still did different work. At 1,788 spikes, NCP had a lower median but a higher 99th percentile than plain ZeroMQ.

The broader replication failed (R1). Python NCP over a pipe also lost to HTTP at 1,788 spikes in two blocks (H5).
See the [recalculation](docs/NCP-2-EVIDENCE.md#e06-incorrect-published-percentiles) and the [matched comparison plan](benchmarks/matched/README.md).

<details>
<summary>Round trips by language, link and payload · median / 99th percentile (µs)</summary>

[Comparison protocol 6](benchmarks/comparison/README.md#results-of-protocol-6) used `c07127c` on 15 December 2026.
Each returned spike used a 4-byte neuron ID and an 8-byte timestamp. NCP checked the frame digest.
Other programs added an application digest only where marked `+ SHA`. Transport checks can still apply.
The [table checker](benchmarks/readme_times.py) reads the recorded blocks.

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

<a href="docs/figures/ncp2/ncp2-latency-comparison-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/figures/ncp2/ncp2-latency-comparison-dark.svg">
  <img src="docs/figures/ncp2/ncp2-latency-comparison-light.svg" alt="The fastest program changed with payload size and link. Raw pipes did less work. The three studies measured round trips on one computer." width="860">
</picture>
</a>

<a href="https://raw.githubusercontent.com/sepahead/NCP/main/assets/figures/ncp2-latency-comparison.png"><img src="assets/zoom.svg" alt="Zoom in" width="100" height="28"></a>

The [ten-build comparison](benchmarks/comparison/speed-by-revision/README.md#third-run) excluded seven Python runs with a second parse from its original medians. The record also gives the calculation with all runs.

<a href="docs/figures/ncp2/ncp2-speed-evolution-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/figures/ncp2/ncp2-speed-evolution-dark.svg">
  <img src="docs/figures/ncp2/ncp2-speed-evolution-light.svg" alt="Ten builds used a pipe. The original Python curve omitted seven of 200 runs that parsed twice. The stacked values are differences of medians." width="860">
</picture>
</a>

<a href="https://raw.githubusercontent.com/sepahead/NCP/main/assets/figures/ncp2-speed-evolution.png"><img src="assets/zoom.svg" alt="Zoom in" width="100" height="28"></a>

</details>

### Lag added to a running simulation

With 10,000 neurons, four NEST threads and 5 ms steps, the Rust host **missed its 150 µs target**. The median elapsed difference from direct stepping was 264.0 µs per exchange (G3).
Timing only the work outside the owner gave 130.7 µs (G7). [The two measurements answer different questions](docs/NCP-2-EVIDENCE.md#e07-two-nest-timing-questions).

<details>
<summary>Time outside owner work at 1 ms steps, and event delivery through MUSIC</summary>

[NEST timing protocol 6](benchmarks/nest-campaign/README.md#in-short-protocol-6-and-content-protocol-5-december-2026-sdks) used `93fa84a` on 16 December 2026.
Each range spans six Brunel settings: 1,000 or 10,000 neurons and 1, 4 or 8 threads. These calls did not return spike arrays.

<!-- timings-steps:begin -->
| Coupling | Median (µs) | 99th percentile (µs) |
| --- | ---: | ---: |
| NCP 2, Rust host | 23.3 to 34.0 | 31.8 to 74.3 |
| NCP 2, Python host | 46.9 to 66.5 | 66.7 to 97.5 |
| Raw pipe | 7.5 to 11.2 | 11.4 to 21.4 |
<!-- timings-steps:end -->

<a href="docs/figures/ncp2/ncp2-nest-coupling-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/figures/ncp2/ncp2-nest-coupling-dark.svg">
  <img src="docs/figures/ncp2/ncp2-nest-coupling-light.svg" alt="Across six Brunel settings, the median time outside owner work ranged from 23.3 to 34.0 microseconds for Rust and 46.9 to 66.5 for Python." width="860">
</picture>
</a>

<a href="https://raw.githubusercontent.com/sepahead/NCP/main/assets/figures/ncp2-nest-coupling.png"><img src="assets/zoom.svg" alt="Zoom in" width="100" height="28"></a>

A [separate MUSIC study](benchmarks/nest-campaign/music-threads/README.md) found different event trains in 48 of 64 runs on one installation.
In [another test](benchmarks/nest-campaign/rust-owner/README.md#equal-totals-different-cells-on-the-music-link), both ends counted 764 spikes, yet 378 channel-time events were missing and 378 were extra.
These links did not use NCP. The results do not identify a faulty component.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/figures/ncp2/ncp2-music-trains-dark.svg">
  <img src="docs/figures/ncp2/ncp2-music-trains-light.svg" alt="At four NEST threads the first four channels all carried the fourth cell's train. With one, two, four and eight threads, 1,000, 500, 250 and 125 channels respectively received the correct spike train in every run." width="960">
</picture>

<a href="https://raw.githubusercontent.com/sepahead/NCP/main/assets/figures/ncp2-music-trains.png"><img src="assets/zoom.svg" alt="Zoom in" width="100" height="28"></a>

</details>

### Correctness

The [fault trials](docs/NCP-2-EVIDENCE.md#e05-denominators-in-fault-tests) at `c07127c` and `93fa84a` tested 9,690 cases.
In 360, the client died. Another 841 had no step report or start. The remaining cases contained 4,296 uncertain step reports.

Of [1,575 selected final reports](docs/NCP-2-EVIDENCE.md#same-reports-different-starts), **982 had a logged start and 593 did not**.
Identical client reports could hide opposite outcomes. These counts do not authorize a retry or estimate failure rates in service.

<a href="docs/figures/ncp2/ncp2-reliability-faults-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/figures/ncp2/ncp2-reliability-faults-dark.svg">
  <img src="docs/figures/ncp2/ncp2-reliability-faults-light.svg" alt="Of 9,330 step schedules, 841 have no step report. The owner logged starts for 3,611 of 4,296 uncertain steps. A start need not imply completion." width="860">
</picture>
</a>

<a href="https://raw.githubusercontent.com/sepahead/NCP/main/assets/figures/ncp2-reliability-faults.png"><img src="assets/zoom.svg" alt="Zoom in" width="100" height="28"></a>

The [per-reply study](benchmarks/nest-campaign/step-replay/README.md) at `4dc4746` compared 691,200 device reads per client in 576 trials.
Both clients matched the reference, including quiet intervals. The [earlier whole-run test](benchmarks/nest-campaign/README.md#results-of-content-protocol-5) could not detect an event in the wrong reply.

### Scale (multi-agent protocol 2, December 2026 SDKs)

In the [64-agent test](benchmarks/multi-agent/results-2/summary.md#part-r) at `93fa84a`, the median round took 749.5 µs in Rust and 2,697.1 µs in Python.
The three block medians ranged from 747.1 to 751.0 µs and from 2,681.0 to 2,699.0 µs, respectively.
Both programs produced the same final state digest. These agents shared one world. They did not advance 64 independent worlds.

### How CREBAIN used NEST spike counts

In the [CREBAIN test](https://github.com/sepahead/crebain/tree/89ef72fe93ef155a39794dee6f580e0a23848308/integrations/ncp2-nest-controller), Python computed a proportional-derivative signal. NEST populations encoded it as spike counts.
The [body](https://github.com/sepahead/crebain/blob/89ef72fe93ef155a39794dee6f580e0a23848308/docs/NATIVE_NCP_SIMULATION.md) checked each proposal against its current state and applied the accepted acceleration.
This tested a simulated control loop, not a learned flight controller or a physical device.

<details>
<summary>Earlier CREBAIN demonstration · 600 steps of 20 ms</summary>

<a href="docs/diagrams/ncp2-loop-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/ncp2-loop-dark.svg">
  <img src="docs/diagrams/ncp2-loop-light.svg" alt="NEST controllers sent proposals through the CREBAIN host. The recorded simulations checked 2,400 controller replies. The body decided which commands to accept.">
</picture>
</a>

<a href="https://raw.githubusercontent.com/sepahead/NCP/main/assets/figures/ncp2-loop.png"><img src="assets/zoom.svg" alt="Zoom in" width="100" height="28"></a>

</details>

## Verification

Run from the repository root with the [required tools](CONTRIBUTING.md#build-and-test).

```sh
scripts/check_ncp2.sh --quick     # focused checks
scripts/check_ncp2.sh             # full core gate, including Lean and the recorded studies
scripts/check_ncp2_zenoh.sh       # Zenoh bindings, mutual TLS and access controls
scripts/check_ncp2_advisories.sh  # selected Rust dependency graphs
python3 -IB scripts/check_ncp2_go.py
PYTHON=/path/to/venv/bin/python bindings/iceoryx2/check.sh
```

The [Lean proofs](formal/COVERAGE.md) apply to models. The [bounded searches](model/README.md), [shared vectors](conformance/README.md) and [oracle checks](formal/ORACLE.md) test implementations under specific conditions.
The [Go witness](conformance/go/README.md) covers one contract. It is not an implementation by an independent author.

## Scientific and operating limits

A valid transcript does not establish delivery, physical safety, controller stability or scientific validity.
A digest alone does not authenticate a peer. Keep untrusted links out of a simulation without [authentication and access control](SECURITY.md).

## Project documents

- [First steps](docs/NCP-2-GUIDE.md) · [NEST observations](docs/NCP-2-NEST.md) · [Specification](spec/NCP-2.md) · [Machine-readable rules](spec/ncp2-rules.json)
- [Status](docs/NCP-2-STATUS.md) · [Evidence review](docs/NCP-2-EVIDENCE.md) · [Known limitations](KNOWN_LIMITATIONS.md) · [Release gates](docs/release/NCP-2.0.0.md)
- [Design decisions](docs/design/NCP-2-DESIGN.md) · [NCP 1 differences](docs/design/NCP-1-SHORTCOMINGS.md) · [Consumer versions](docs/design/NCP-2-MIGRATION.md#current-consumer-inventory) · [Advisory reviews](reviews/ncp2-advisory/README.md)
- [Governance](GOVERNANCE.md) · [Contributing](CONTRIBUTING.md) · [Writing style](DOCUMENTATION_STYLE.md) · [Versioning](VERSIONING.md)

## Further work

The release requires **all features together**. The [fault and NEST repeats](benchmarks/qualification/README.md), matched timings, consumer checks and [dependency fixes](SECURITY.md#dependency-status) remain open.
Separate Linux hosts, an independently authored implementation, external review and signed release provenance are **NOT RUN**.
Only the maintainer can tag and publish the final packages.

Author and maintainer: **[Sepehr Mahmoudian](https://github.com/sepahead)**. License: [MIT](LICENSE-MIT) or [Apache-2.0](LICENSE-APACHE).
