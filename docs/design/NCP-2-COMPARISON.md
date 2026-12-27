# NCP 2 compared with other tools

The timing data below refer to revision 7 at `c07127c` on 15 December 2026, unless another build is named. The [current specification](../../spec/NCP-2.md) is at revision 8. The [new measurement plans](../../benchmarks/matched/README.md) keep workload, carrier and validation separate.
This document compares NCP 2 with general inter-process communication (IPC) tools, computational-neuroscience coupling frameworks (including INCF MUSIC, Human Brain Project / EBRAINS platforms, and Blue Brain Project tools), and industrial co-simulation standards.
Every statement about another tool cites a primary peer-reviewed paper or official documentation at the end.
Tools evolve, so verify each primary source before relying on a detail.

## Positioning and target niche

NCP 2 targets one focused niche: microsecond-scale, zero-daemon, accountable state transitions between independently owned programs, such as neural simulators, body simulators, world models, monitors, and tool executors.

The core exchange combines six properties in one small library (`0` third-party runtime dependencies in Python and `5` direct dependencies in Rust: `serde`, `serde_json`, `sha2`, `socket2`, and `getrandom`):

1. Opening-scoped at-most-once admission for positive-sequence requests (`seq > 0`), where "executed" means execution began.
2. Crash-honest client verdicts (`executed`, `not executed`, or `possibly executed`), with at most one `possibly executed` verdict at the end of a session.
3. SHA-256 integrity (or optional HMAC-SHA-256 authentication) on every frame without mandatory TLS setup.
4. An offline-verifiable hash-chained transcript of every session.
5. Typed binary numeric arrays attached directly to structured JSON requests and responses.
6. Composable transports across pipes, Unix domain sockets, TCP, in-memory channels, transcript taps, and Zenoh.

NCP 2 does not try to replace general cloud RPC, distributed durable workflow engines, single-host zero-copy shared-memory rings, biophysical multiscale transformers, or hard real-time safety buses.

## Deliberate design trade-offs

Four properties of NCP 2 are intentional engineering trade-offs rather than accidental gaps:

- **Single-slot idempotency (`kept = high`) and one request in flight.** The owner stores only the last admitted exchange. This keeps per-session memory `O(1)` and linearizes the hash chain (`ack` binds each request to the exact digest of the prior response). One pending request limits ambiguity to the last request in one session. A stale retransmission (`seq < high`) gets `seq_stale` and yields `possibly executed`, stated explicitly as `StaleMayHaveExecuted`.
- **Opening-scoped, execution-start semantics.** No wire protocol without an application write-ahead commit log can turn a mid-handler crash into an atomic rollback. NCP 2 reports that boundary honestly as `possibly executed` instead of guessing. Delayed copies of `open` (`seq = 0`) can reopen a session after an owner restart, so rule 7.1.8 requires `open` to avoid irreversible external side effects.
- **Rounds profile scaling envelope.** In [`spec/NCP-2-ROUNDS.md`](../../spec/NCP-2-ROUNDS.md), each round record returns the 32-byte digest of every active member's request to every member, producing `32 * n^2` bytes of digest traffic per round for `n` agents. That envelope fits 2 to 256 coupled agents or simulators. Larger swarms require a future Merkle-root profile revision.
- **What the tests cover.** The [bounded searches](../../model/README.md) check Python core (5,150,954 states), Lockstep (565,424 with one fault or 13,621,815 with two) and Rounds (1,862). The compiled Rust search covers 35,947 core states with up to three faults. Separate Rust checks cover eight Lockstep assertions and eight Rounds examples. Simulations, local links and loopback TCP do not establish correct operation across machines. The [migration plan](NCP-2-MIGRATION.md) separates earlier consumer pins from the current revision.

## Computational neuroscience, HBP / EBRAINS, and Blue Brain frameworks

Many computational-neuroscience projects already couple neural simulators to other simulators, robots, or visualizers.
The table below compares NCP 2 with the major neuroscience coupling tools, data standards, and simulation ecosystems.
**Measurement boundary:** this repository directly benchmarked **NCP 2**, **NCP 1.0.1**, and **MUSIC** (inside NEST 3.10), plus the underlying transports (**gRPC**, **ZeroMQ**, **HTTP/1.1**, **Zenoh**, **iceoryx2**, and **Open MPI**). Other neuroscience platforms (NRP-core, EBRAINS TVB-Multiscale, Blue Brain ZeroEQ/Monsteer, NEST Server, CoreNEURON, Arbor, SONATA, and PyNN) are described from primary sources. We did not time a full installed loop on those platforms. Transport echoes cannot establish an engine's latency or a lower bound on its cost. See the [conditions for matched comparisons](../../benchmarks/matched/REPLICATION.md).

| System (origin) | Primary role | Underlying transport / format | At-most-once step admission | Crash-honest verdicts | Per-frame digest & offline transcript | Relationship to NCP 2 |
| --- | --- | --- | --- | --- | --- | --- |
| **NCP 2** | Step-by-step closed-loop coupling of independent processes | Pipe, Unix socket, TCP, in-memory, optional Zenoh. Binary typed arrays + JSON | Built in (`seq > 0` per opening) | Built in (`YES` / `NO` / `UNKNOWN`) | Built in (SHA-256 / HMAC + offline verifier) | Core protocol evaluated here |
| **MUSIC** (INCF) [13] | Spike and continuous-signal exchange between neural simulators | MPI inside one static MPI job | Not built in (shared MPI job fails together) | Not built in | Not built in | Directly measured in NEST 3.10: fast on 1 thread, but dropped exact spikes on `T > 1` NEST threads (`1/T` channels exact). NCP 2 stayed bit-exact across 1 to 8 threads |
| **NRP-core** (HBP / EBRAINS Neurorobotics Platform, TUM / FZI) [17, 23] | Full neurorobotics experiment orchestrator (Gazebo, MuJoCo, NEST, TVB, transceiver functions) | Client-server engines over **gRPC / Protobuf** or **HTTP / JSON** (`nrp_python_json_engine`) | Application / engine level (inherits gRPC / HTTP semantics) | Not built in | Not built in | Higher-level platform. Echo calls neither measure nor bound its engine loop. A comparison needs matched engine work, schedules and DataPacks |
| **EBRAINS Multiscale Co-Simulation / TVB–NEST** (HBP / EBRAINS, FZJ / INS) [24] | Multiscale whole-brain (TVB) to spiking-network (NEST / Arbor) co-simulation with biophysical transformers | Parallel **MPI** and **ZeroMQ** bridges with spike/rate proxy translators | Not built in (transport only) | Not built in | Not built in | Stronger in multiscale biophysical translation and HPC orchestration. Our ZeroMQ DIY baseline (`68–114 µs`) vs NCP 2 pipe (`34–80 µs`) bounds the protocol cost |
| **Blue Brain ZeroEQ / Monsteer / Brion** (EPFL / HBP) [25, 26] | Interactive supercomputing event streaming, live spike visualization (`Brayns`, `ViSimpl`), and steering | **ZeroMQ** pub/sub + ZeroConf discovery + ZeroBuf serialization + HTTP/REST bridge | Not built in (best-effort streaming & steering) | Not built in | Not built in | Targets live interactive visualization and steering rather than deterministic closed-loop step accountability |
| **Blue Brain SONATA** (Allen Institute & Blue Brain) [27] | Large-scale circuit, connectivity, spike-report, and compartment-report file standard | Static **HDF5 + JSON** files on disk | Not applicable (file format) | Not applicable | Not applicable | **Complementary.** Load SONATA circuits into a simulator and couple live closed-loop steps over NCP 2 |
| **CoreNEURON / Neurodamus** (Blue Brain) & **Arbor** (EBRAINS / FZJ / CSCS) [28, 29] | High-performance morphologically detailed neural simulation on HPC clusters | Tightly coupled **MPI** collective spike exchange inside one HPC job | Not applicable (internal HPC simulator) | Not applicable | Not applicable | **Complementary.** Keep MPI inside the brain simulation, and expose rank 0 as an NCP 2 owner (`+4 to 11 µs` measured in Part M) for external bodies, monitors, or recorders |
| **NEST Server / NEST Desktop & Insite** (EBRAINS / NEST Initiative) [30] | Remote browser-based network design, execution, and live monitoring for NEST | Stateless **HTTP/REST + JSON** API | Not built in | Not built in | Not built in | Targets interactive notebooks and browser GUIs. Stateless HTTP/JSON lacks binary zero-copy spike attachments, lockstep fencing, and transcripts |
| **PyNN** (CNRS / HBP) [31] | Simulator-independent Python API for defining neural networks across NEST, NEURON, Brian, and hardware | In-process Python model-building library | Not applicable (modeling API) | Not applicable | Not applicable | **Complementary.** A PyNN model can execute inside an NCP 2 owner process |

## General IPC, messaging, and co-simulation guarantees

The table below compares NCP 2 with general transport protocols, durable workflow engines, and industrial co-simulation standards.

| Tool | A request sent again runs once | Answer after a failure | Damage detected without TLS | Checkable session record |
| --- | --- | --- | --- | --- |
| **NCP 2** | Built in for `seq > 0` within an opening: the owner keeps the last response and resends it for copies (rule 7.3.5). `open` (`seq = 0`) can reopen after a restart (rule 7.1.8) | Built in: executed (execution began), not executed, or possibly executed, with at most one "possibly" at session end (section 7.7) | Built in: SHA-256 of each frame (section 3) | Built in: hash chain over each session and offline transcript verifier (section 10) |
| **gRPC** | Application: retry policy resends calls, and servers do not deduplicate automatically [1, 2] | Application: after `DEADLINE_EXCEEDED`, the call may have completed [3] | Not built in (TLS when configured [4]) | Not built in |
| **ZeroMQ (REQ/REP)** | Application: transport only. Reliable patterns resend, and user code must implement idempotency, verdicts, and transcripts [5] | Application [5] | Not built in (CurveZMQ when configured [6]) | Not built in |
| **Zenoh (query/queryable)** | Application (complementary: NCP 2 runs over Zenoh in `bindings/zenoh/`) [7] | Application | Not built in (TLS when configured [8]) | Not built in |
| **HTTP/1.1** | Application: only idempotent methods retry automatically [9]. `Idempotency-Key` remains a draft [10] | Application | Not built in (TLS) | Not built in |
| **ROS 2 services** | Application [11] | Application | Not built in (DDS security when configured [12]) | Not built in |
| **iceoryx2 (shared memory)** | Application: zero-copy single-host transport only [20] | Application | Not built in | Not built in |
| **Temporal / Restate** | Built in via persistent broker/WAL workflow replay (millisecond to second scale, server infrastructure) [21, 22] | Built in via durable workflow history [21, 22] | Transport TLS [21, 22] | Built in via durable event log [21, 22] |
| **FMI 3.0 co-simulation** | Not applicable: the importer calls the FMU in-process. An FMU can save and restore state for rollback [14] | Return status of each call [14] | Not applicable | Not built in |
| **DCP / HELICS / HLA** | Co-simulation time-stepping standards over TCP/UDP or federation brokers [15, 16, 19] | Federation / state-machine status | Transport TLS when configured | Not built in as hash-chained frame transcripts |

## Where other tools are stronger

| Capability | NCP 2 | Tools that build it in |
| --- | --- | --- |
| Peer authentication without a shared key | No: uses a shared key for HMAC frames (section 13.2), or TLS and Zenoh access control in bindings | gRPC with TLS or ALTS [4], ZeroMQ with CurveZMQ [6], Zenoh with mutual TLS and access control [8], ROS 2 with DDS security [12] |
| Typed interfaces and code generation | No: contracts use runtime-checked JSON Schema (section 11) | gRPC with Protocol Buffers [1], ROS 2 interfaces [11], FMI model descriptions [14], Blue Brain ZeroBuf [25] |
| Streaming RPC, deadlines, and cancellation | No: one request in flight at a time, with client-local timeouts | gRPC [1, 18] |
| Multiscale biophysical translation & experiment GUI | No: domain-agnostic wire protocol | NRP-core [17, 23], EBRAINS TVB–NEST Co-Simulation [24], NEST Desktop [30] |
| Large-scale static circuit & report file standard | No: live exchange and session transcripts | SONATA [27], Brion [26] |
| Simulated-time coordination across federates | No: applications own their clocks (lockstep numbers steps in `spec/NCP-2-LOCKSTEP.md`) | FMI 3.0 [14], DCP [15], HELICS [16], HLA [19] |
| Discovery and routing | Only with the optional Zenoh binding | Zenoh [7], ROS 2 [11], ZeroEQ / ZeroConf [25], HELICS brokers [16] |
| Language coverage | Python and Rust | gRPC, ZeroMQ, Zenoh, and ROS 2 span many languages [1, 5, 7, 11] |
| Production maturity | Release candidate (`2.0.0rc8` / `2.0.0-rc.8`). Both reference SDKs belong to this project | Established tools have years of multi-organization production use |

## Benchmark summary across comparisons

All timed comparisons ran on one Apple M4 Max laptop (macOS 26.5.1) over local links and loopback TCP. They do not measure multi-host WAN latency.

- **Small-call latency (0 spikes per call, ~16 B, [protocol 6](../../benchmarks/comparison/README.md#results-of-protocol-6), commit `c07127c`):** Rust NCP 2 takes **9.7 µs** (pipe), **10.2 µs** (Unix socket), and **25.2 µs** (TCP), against **35.1 µs** for gRPC Unix, **47.6 µs** for gRPC TCP, and **57.4 µs** for Zenoh TCP. Python NCP 2 takes **34.5 µs** (pipe), **34.9 µs** (Unix socket), and **47.8 µs** (TCP), against **56.4 µs** for ZeroMQ IPC, **62.9 µs** for Zenoh TCP, **76.8 µs** for HTTP/1.1 TCP, and **113.9 µs** for gRPC Unix.
- **Which comparison stood up?** With the added SHA-256 check over the same type of link, NCP 2 had a lower median in each block for nine Rust comparisons with gRPC or Zenoh (R2) and six Python comparisons with gRPC (R3). These tests cover 0, 127 and 1,788 spikes. The broader comparison (H5) failed, so R1 failed too. With 87,381 spikes Python NCP 2 took 898.6 µs over TCP. ZeroMQ took 181.9 µs without the added digest and 929.2 µs with it. [Arithmetic and corrected percentiles](../NCP-2-EVIDENCE.md)
- **Equivalent-semantics DIY baseline ([results](../../benchmarks/equivalent-baseline/README.md), 192 runs):** Rust NCP 2 sits within **1.20x** (at 0 spikes per call) to **1.02x** (at 1 MiB) of a hand-written 289–370 SLOC DIY pipe protocol with matching guarantees. Python NCP 2 over a pipe takes **0.50x to 0.88x** the latency of a 160–215 SLOC DIY protocol over ZeroMQ IPC at every payload size.
- **Optional Zenoh binding ([results](../../benchmarks/zenoh-benchmark/README.md), 120 runs, loopback TCP peer mode):** Rust NCP 2 over Zenoh takes **65.1 µs** at 0 spikes per call (**+12.5 µs / 1.24x** over raw Zenoh + SHA-256) and **1,127.7 µs** at 1 MiB (**1.03x**). Cross-language Rust/Python calls run in **84.0 to 105.4 µs** at 0 spikes per call.
- **Shared memory without guarantees ([protocol 4](../../benchmarks/comparison/README.md#results-of-protocol-4)):** Polling zero-copy shared memory with iceoryx2 0.10.0 took **0.8 to 1.3 µs** up to 1,788 spikes per call (21 KiB), and **1.0 to 16.0 µs** with SHA-256, against **10.9 to 34.2 µs** for NCP 2 over a pipe. These were raw transfers without the exchange. The [optional NCP adapter](../../bindings/iceoryx2/README.md) uses iceoryx2 0.11.0. Its results cannot be inferred from this study.
- **NEST and MUSIC.** At `c07127c` each of two hosts matched 33,082,902 reference spikes and 86,356,800 voltage samples in 216 trials. In 5,071,542 reference spikes the offset bits differed from positive zero. The test compared whole runs with multiplicities. It did not check which reply carried each event. In a [separate study](../../benchmarks/nest-campaign/README.md) at `93fa84a`, median time outside owner work for a 1 ms step ranged from 23.3 to 34.0 µs (Rust) and 46.9 to 66.5 µs (Python). The 150 µs wall time test at 10,000 neurons and 5 ms failed. The MUSIC event comparison concerns a particular NEST build. A faster exchange that delivers a different spike train cannot replace the reference.
- **Multi-agent, Rust `Rounds`, & MPI coupling ([multi-agent protocol 2](../../benchmarks/multi-agent/README.md#results-of-protocol-2-december-2026-sdks), `93fa84a`):** `call_all` served 256 owners in **1.03 ms** (Rust, or **644.5 µs** with 8-thread `split`) and **2.98 ms** (Python). Rust `Rounds` (`ncp::Rounds`) completed 64 agents in **749.5 µs** (**3.60x faster** than Python `Rounds` at 2.70 ms) and 256 agents in **4.03 ms** (**4.00x faster** than Python at 16.10 ms), with bit-exact 64-hex SHA-256 `final_state` parity across Rust and Python. Rank-0 MPI coupling added **<= 3.4 µs** per call across 1 to 8 ranks up to 1,788 spikes per call (21 KiB), with every checked spike exact.

## When to use another tool

- **Calls inside one process:** call the function directly.
- **Tightly coupled spike exchange inside one HPC MPI job:** use MPI (CoreNEURON, Arbor, NEST internal MPI), or use MUSIC on verified single-thread setups. Expose rank 0 over NCP 2 when coupling that MPI job to an external body, monitor, or recorder.
- **Full neurorobotics GUI, Gazebo environment integration, and transceiver authoring:** use NRP-core (or couple custom engines underneath it with NCP 2).
- **Whole-brain mean-field to spiking multiscale biophysical translation (TVB + NEST):** use the EBRAINS Multiscale Co-Simulation Framework.
- **Live interactive 3D supercomputer visualization and steering:** use Blue Brain ZeroEQ / Monsteer / Brayns or NEST Desktop / Insite.
- **Offline storage of large-scale brain circuits and spike/compartment reports:** use SONATA (HDF5 + JSON).
- **High-concurrency multiplexed cloud RPC or broad language support:** use gRPC or HTTP.
- **Durable cross-service workflows with automatic crash replay and persistent state:** use Temporal, Restate, or an application write-ahead log.
- **Sub-microsecond single-host zero-copy rings without protocol verdicts:** use iceoryx2.
- **High-rate broadcast to many subscribers without per-frame integrity checks:** use Zenoh or DDS pub/sub.
- **Objects larger than 64 MiB:** transfer them out of band and send their SHA-256 digest in an NCP message.
- **Hard real-time bounds, physical safety certification, or certified ESTOP:** use certified safety hardware and real-time buses. NCP 2 makes no real-time or physical-safety claim.
- **Standardized multi-federate simulated-time coordination:** use FMI 3.0, DCP, HLA, or HELICS.

## Check the data before comparing two couplings

Eight seeds at each of [72 settings](../../benchmarks/nest-campaign/step-replay/README.md)
produced 691,200 replies per NCP host. Both hosts matched the direct recorder sample by
sample and reply by reply. In a separate [NEST to MUSIC experiment](../../benchmarks/nest-campaign/music-threads/README.md)
16 of 16 one-thread runs matched and 48 of 48 multithreaded runs differed. The receiver
repeated the final train of each group of adjacent channels. This observation is specific
to that installation and those configurations. A timing comparison of unequal outputs
cannot show which link performs the same job faster.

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
