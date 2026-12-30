# NCP 2 compared with other tools

**Choose the failure behavior before comparing speed.** A controller requests one step. NEST advances, but the controller loses the reply.
A new call can move the simulation a second time. Decide who owns the clock, what a retry means and which observations are still safe to use.

The [current specification](../../spec/NCP-2.md) is at revision 8. The timings below concern earlier programs, not this release candidate.

## Positioning and target niche

Use NCP when separate programs need to agree on the order and identity of state changes.
Examples include stepping a neural simulation, passing one observation to two worlds or combining several inputs before a single body step.
A local pipe needs no broker. If a function call and a counter suffice, use those instead.

Under [section 7.7](../../spec/NCP-2.md#77-properties), a wire request numbered above zero starts at most once.
A client can report a start, a refusal or uncertainty. These are statements about **that request**, not every call for the same action.
A shared key or an endpoint-only link, integrity, distinct frame identities and fresh opening nonces are part of the assumptions.

## Deliberate design trade-offs

| Choice | Benefit | Cost or limit |
| --- | --- | --- |
| One pending request per session | At most the last request can be uncertain. | Use separate sessions for independent work. The SDKs do not multiplex calls on one session. |
| Keep the latest admitted reply | An exact retry can recover it on a retrying link. | Storage depends on frame size. A later admission releases that reply. Restart discards the opening. |
| Check exact bytes | A reply names its request. Each later admission acknowledges the preceding reply. | A digest costs time. Unchecked local reception relies on an unchanged byte stream. |
| Record locally when requested | An offline verifier can check identities and order. | A send record shows an attempt. It cannot prove delivery, execution or durability. |
| [Rounds](../../spec/NCP-2-ROUNDS.md) | Each participating member can check the ordered request identities. | For `n` applied requests and `n` full replies, the identities alone consume `32 × n²` bytes. |

A lost step is not a transaction rollback. [Lockstep](../../spec/NCP-2-LOCKSTEP.md) can resolve some uncertain starts.
Use the clock from a successful recovery `take`, never just the answer to `open`.

## Computational neuroscience, HBP / EBRAINS, and Blue Brain frameworks

These systems work at different levels. We measured NEST, MUSIC and specific transport programs, not every platform that uses them.
An echo test does not measure or bound the time of a complete engine loop. Numbers in brackets refer to the [sources](#sources).

| Task | Established tools | Where the boundary lies |
| --- | --- | --- |
| Exchange timed events in an MPI job | MUSIC [13] | Check event identity, channel mapping and availability. See the [observed mismatches](#check-the-data-before-comparing-two-couplings). |
| Build a complete neurorobotics experiment | NRP-core [17, 23] | A platform can run engines and translate signals. NCP defines the exchanges between programs, not those translations. |
| Couple a mean-field model to a spiking network | TVB–NEST [24] | The transformation and numerical scheme matter. A ZeroMQ round trip measures neither. |
| Visualize or steer a running simulation | ZeroEQ, Monsteer [25] and NEST Desktop [30] | A display may skip an update. A controller needs an explicit rule for a missing input. |
| Store circuits and reports | Brion [26] and SONATA [27] | A file format and a live step contract are complementary. Neither substitutes for the other. |
| Run a large neural simulation | CoreNEURON [28] and Arbor [29] | Keep the solver's collective operations inside the simulator. A single external owner can represent the job. |
| Define a model across simulators | PyNN [31] | The model API can live inside an owner. It does not define how an external controller handles a lost reply. |

## General IPC, messaging, and co-simulation guarantees

Other protocols can carry the same data. An application can implement the same step rules over a different transport.
For a fair comparison, give every program the same work, including what happens after the reply disappears.

| Interface | What to specify for a state-changing step |
| --- | --- |
| gRPC [1–4, 18] | Define retry policy, request identity and saved results. A deadline can expire even if a server completed the call. |
| ZeroMQ [5, 6] | Define the envelope, peer identity, duplicate handling, ordering and the meaning of a missing reply. |
| Zenoh [7, 8] | Give a query one authorized owner. Separate queries from publications. NCP can [use Zenoh](../../bindings/zenoh/README.md) as its carrier. |
| HTTP [9, 10] | Advancing a clock is not idempotent by default. Specify how the server uses, retains and expires a request key. |
| ROS 2 [11, 12] | Distinguish a command from telemetry. Define the model clock and what to do after a service failure. |
| iceoryx2 [20] | Shared memory moves data locally. Specify ownership and lifetimes. The optional [NCP binding](../../bindings/iceoryx2/README.md) adds the exchange. |
| Temporal and Restate [21, 22] | Check which history survives a crash and how retries affect external work. A replayable history alone cannot undo a physical action. |
| FMI, DCP, HELICS and HLA [14–16, 19] | Define simulation time, synchronization and any state restoration. An NCP tick does not implement those standards. |

## Where other tools are stronger

- For generated interfaces across many languages, consider gRPC or ROS 2. NCP provides Python and Rust SDKs and a [runtime contract schema](../../spec/NCP-2.md#11-contracts).
- For bidirectional streaming RPC, consider gRPC. NCP [checked calls](checked-calls.md) bound a queue and allow cancellation **before sending**.
  Its opening lease checks callback admission. It does not bound execution or replace a cancellation protocol.
- For durable workflows, consider an execution journal and a recovery engine. The NCP core has no durable session state.
- For trusted high-volume local data, compare direct shared memory with the full exchange. Do not mistake a transfer time for a step time.

## Benchmark summary across comparisons

[Comparison protocol 6](../../benchmarks/comparison/results-6/summary.md) measured round trips on an Apple M4 Max at `c07127c`.
Here are medians of three block medians, in microseconds. Both columns use loopback TCP. The comparison programs add SHA-256 checks.

<!-- timings-tcp:begin -->
| Language and program | No spikes | 87,381 spikes (about 1 MiB) |
| --- | ---: | ---: |
| Rust NCP 2 | 25.2 | 963.8 |
| Rust gRPC | 47.7 | 1,137.5 |
| Rust Zenoh | 58.0 | 1,109.5 |
| Python NCP 2 | 47.8 | 898.6 |
| Python gRPC | 127.9 | 972.2 |
| Python ZeroMQ | 67.5 | 929.2 |
| Python HTTP/1.1 | 79.2 | 826.5 |
| Python Zenoh | 63.6 | 811.0 |
<!-- timings-tcp:end -->

**The ranking changed with payload.** Python NCP had the lowest median in this TCP set without spikes. HTTP and Zenoh took less time at 1 MiB.
Removing the extra digest changed the 1 MiB ZeroMQ median from 929.2 to 181.9 µs. The programs then checked different things.

The registered R2 and R3 comparisons used **0, 127 and 1,788 spikes**, not 1 MiB.
With matched links and digest checks, all nine Rust comparisons against gRPC or Zenoh and six Python comparisons against gRPC passed.
The broader H5 comparison failed, so its replication criterion R1 failed too.
At 1,788 spikes, HTTP over TCP beat Python NCP over a pipe in [two of three blocks](../NCP-2-EVIDENCE.md#e06-incorrect-published-percentiles).

### How much does the application layer cost?

The [192-run layered comparison](../../benchmarks/equivalent-baseline/README.md) added checks, a saved reply and explicit verdicts to a smaller protocol.
At 127 spikes on the **same pipe**, NCP took 14.58 versus 9.62 µs in Rust and 61.83 versus 19.62 µs in Python.
At 1 MiB the Python medians were 849.42 versus 870.25 µs. These programs did not exercise every NCP failure or application rule.

The [120-run Zenoh test](../../benchmarks/zenoh-benchmark/README.md) measured the cost of running NCP over Zenoh.
In Rust with no spikes, NCP took 65.1 µs, 12.5 µs above the Zenoh program with an added digest.
A [separate polling test](../../benchmarks/comparison/README.md#results-of-protocol-4) measured raw iceoryx2 0.10.0, not the NCP adapter for 0.11.0.

### Does a faster call mean a faster simulation?

No. In the [NEST study](../NCP-2-EVIDENCE.md#e07-two-nest-timing-questions) at `93fa84a`, the Rust host added 264.010 µs per step by paired wall time in one setting.
The 150 µs target failed. Subtracting owner work gave a smaller result for a different question.

In [multi-agent protocol 2](../../benchmarks/multi-agent/results-2/summary.md), 256 independent owners took 1.03 ms with one Rust driver and 644.5 µs with eight workers.
Those are groups of calls, not eight threads inside a simulator.
A separate test with 64 agents sharing one world took 749.5 µs per Rust round and 2,697.1 µs per Python round.
The final state digests agreed. The one-agent R4 cost limit failed.

## When to use another tool

Use a direct call for one trusted in-process function. Keep electrical coupling and other tightly coupled numerical work in a solver that supports it.
Use a domain platform when you need an experiment editor or a biological transformation.
Certified control and emergency stops require independent safeguards. No simulation in this repository qualifies them.

## Check the data before comparing two couplings

The [RC8 NEST example](../NCP-2-NEST.md#preserve-a-spike-between-grid-points) keeps the cell, integer step, offset word and reply number.
In the [gap-junction study](../../benchmarks/nest-campaign/gap-owner/README.md), the connected and disconnected pairs had the same spike counts.
Their times and voltages differed. That comparison concerns a simulated connection, not a transport failure.

Eight seeds at each of [72 settings](../../benchmarks/nest-campaign/step-replay/README.md) gave 691,200 replies per NCP host.
Both hosts matched the direct recorder sample by sample and reply by reply.
In the [separate NEST to MUSIC experiment](../../benchmarks/nest-campaign/music-threads/README.md), all 16 one-thread runs matched and all 48 multithreaded runs differed.
The receiver repeated the last train of each group of adjacent channels on that installation. This is not a general limitation of MUSIC.

Before comparing [alternative routes](../NCP-2-NEST.md#can-another-protocol-carry-the-same-observation), match the application, thread count, payload, integrity, persistence and recovery rules.
Check every reply against a direct reference. The [matched study plans](../../benchmarks/matched/README.md) are plans, not performance results.

## Sources

1. gRPC documentation, "Core concepts" and "Retry": https://grpc.io/docs/what-is-grpc/core-concepts/ and https://grpc.io/docs/guides/retry/
2. gRPC proposal A6, "Client retries": https://github.com/grpc/proposal/blob/master/A6-client-retries.md
3. gRPC status codes: https://grpc.github.io/grpc/core/md_doc_statuscodes.html
4. gRPC authentication: https://grpc.io/docs/guides/auth/
5. ZeroMQ guide, chapter 4, "Reliable request-reply patterns": https://zguide.zeromq.org/docs/chapter4/
6. CurveZMQ, ZeroMQ RFC 26: https://rfc.zeromq.org/spec/26/
7. Zenoh documentation: https://zenoh.io/docs/
8. Zenoh access control and TLS: https://zenoh.io/docs/manual/access-control/ and https://zenoh.io/docs/manual/tls/
9. RFC 9110, HTTP Semantics, section 9.2.2, "Idempotent methods": https://www.rfc-editor.org/rfc/rfc9110#section-9.2.2
10. IETF draft, "The Idempotency-Key HTTP Header Field": https://datatracker.ietf.org/doc/draft-ietf-httpapi-idempotency-key-header/
11. ROS 2 documentation, "About services": https://docs.ros.org/en/rolling/Concepts/Basic/About-Services.html
12. ROS 2 documentation, "About security": https://docs.ros.org/en/rolling/Concepts/Intermediate/About-Security.html
13. M. Djurfeldt et al., "Run-time interoperability between neuronal network simulators based on the MUSIC framework", *Neuroinformatics* 8 (2010) 43–60, https://doi.org/10.1007/s12021-010-9064-z
14. Functional Mock-up Interface 3.0: https://fmi-standard.org/
15. Distributed Co-Simulation Protocol (DCP), Modelica Association: https://dcp-standard.org/
16. HELICS documentation: https://docs.helics.org/
17. E. Falotico et al., "Connecting Artificial Brains to Robots in a Comprehensive Simulation Framework: The Neurorobotics Platform", *Frontiers in Neurorobotics* 11 (2017) 2, https://doi.org/10.3389/fnbot.2017.00002
18. gRPC deadlines: https://grpc.io/docs/guides/deadlines/
19. IEEE 1516-2010, High Level Architecture
20. Eclipse iceoryx2 documentation: https://ekxide.github.io/iceoryx2-book/
21. Temporal documentation, "Durable Execution": https://docs.temporal.io/evaluate/understanding-temporal
22. Restate documentation, "Durable Execution": https://docs.restate.dev/foundations/overview
23. EBRAINS Neurorobotics Platform (`nrp-core`) documentation: https://neurorobotics.net/
24. L. Kusch, S. Diaz-Pier, W. Klijn, K. Sontheimer, C. Bernard, A. Morrison, and V. Jirsa, "Multiscale co-simulation design pattern for neuroscience applications", *Frontiers in Neuroinformatics* 18 (2024) 1156683, https://doi.org/10.3389/fninf.2024.1156683
25. Blue Brain Project `ZeroEQ` and `Monsteer` repositories: https://github.com/BlueBrain/Monsteer
26. Blue Brain Project `Brion` C++/Python neuroscience I/O library: https://github.com/BlueBrain/Brion
27. K. Dai et al., "The SONATA data format for efficient description of large-scale network models", *PLOS Computational Biology* 16 (2020) e1007696, https://doi.org/10.1371/journal.pcbi.1007696
28. P. Kumbhar et al., "CoreNEURON: An Optimized Compute Engine for the NEURON Simulator", *Frontiers in Neuroinformatics* 13 (2019) 63, https://doi.org/10.3389/fninf.2019.00063
29. N. Abi Akar et al., "Arbor — A Morphologically-Detailed Neural Network Simulation Library for Contemporary High-Performance Computing Architectures", *27th Euromicro PDP* (2019) 274–282, https://doi.org/10.1109/EMPDP.2019.8671560
30. S. Spreizer et al., "NEST Desktop, an Educational Application for Neuroscience", *eNeuro* 8 (2021) ENEURO.0274-21.2021, https://doi.org/10.1523/ENEURO.0274-21.2021
31. A. P. Davison et al., "PyNN: a common interface for neuronal network simulators", *Frontiers in Neuroinformatics* 2 (2009) 11, https://doi.org/10.3389/neuro.11.011.2008
