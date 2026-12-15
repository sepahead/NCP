# NCP 2 compared with other tools

Status: 15 December 2026, for revision 7 of the [NCP 2 specification](../../spec/NCP-2.md) (commit `c07127c`).
This document compares NCP 2 with the tools that a closed-loop experiment can use instead. The guarantees table covers tools that exchange requests between processes. Co-simulation standards such as DCP, HELICS, and HLA appear where they are stronger. The document states what NCP 2 adds, what it intentionally does not do, and when to choose another tool. Each statement about another tool names its primary source at the end. Tools change, so check a source before you rely on a statement.

## Positioning and target niche

NCP 2 targets a specific niche: microsecond-scale, zero-daemon, accountable state transitions between independently owned programs, such as neural simulators, body simulators, world models, monitors, and tool executors.

The core exchange pairs six properties in one small library (`0` third-party runtime dependencies in Python, `5` direct dependencies in Rust):

1. opening-scoped at-most-once admission for positive-sequence requests (`seq > 0`), where "executed" means execution began;
2. crash-honest client verdicts (`executed`, `not executed`, or `possibly executed`), with at most one `possibly executed` verdict per session at the end;
3. SHA-256 integrity (or optional HMAC-SHA-256 authentication) on every frame without mandatory TLS configuration;
4. an offline-verifiable hash-chained transcript of every session;
5. typed binary numeric arrays attached directly to structured JSON requests and responses;
6. pluggable transports across pipes, Unix domain sockets, TCP, and Zenoh.

NCP 2 does not try to replace general cloud RPC, distributed durable workflow engines, single-host zero-copy shared-memory rings, or hard real-time safety buses.

## Deliberate design trade-offs

Two constraints of the core exchange are load-bearing design choices rather than accidental omissions:

- **Single-slot idempotency (`kept = high`) and one request in flight.** The owner stores only the last admitted exchange, which keeps per-session memory `O(1)` and linearizes the hash chain (`ack` binds every request to the exact digest of the previous response). Keeping one request in flight makes both the Lean 4 proofs and the exhaustive state-space model checks tractable. The trade-off is that a stale retransmission (`seq < high`) returns `seq_stale` and yields `possibly executed`, which the specification states explicitly (`StaleMayHaveExecuted`).
- **Opening-scoped, execution-start semantics.** No wire protocol without application-level durable commit logs can turn a crash inside a handler into an atomic rollback. NCP 2 reports that boundary honestly as `possibly executed` instead of guessing. Delayed copies of `open` (`seq = 0`) can reopen a session after an owner restart, so rule 7.1.8 requires `open` to avoid irreversible external side effects.
- **Rounds profile scaling envelope.** In [`spec/NCP-2-ROUNDS.md`](../../spec/NCP-2-ROUNDS.md), each round record carries the 32-byte digest of every active member's request to every member, giving `32 * n^2` bytes of digest traffic per round for `n` agents. That design fits 2 to 256 coupled agents or simulators. Larger swarms require a future Merkle-root profile revision.
- **Uneven surface maturity.** The core byte-stream exchange has Lean 4 proofs, exhaustive model checks, 5,520 fault-injection trials, 216 bit-exact NEST trials, and active use in CREBAIN, Prisoma, and Galadriel. Streams, the Zenoh binding, contract schemas, HMAC keys, feature operations, lockstep, and rounds have no external production consumers yet. All benchmarks and fault campaigns ran on one Apple M4 Max host over loopback by one author, which is strong local engineering evidence rather than independent multi-organization certification.

## Guarantees

| Tool | A request sent again runs once | Answer after a failure | Damage detected without TLS | Checkable session record |
| --- | --- | --- | --- | --- |
| NCP 2 | Built in for `seq > 0` within an opening: the owner keeps the last response and answers each copy with it (rule 7.3.5); `open` (`seq = 0`) can re-open after a restart (rule 7.1.8) | Built in: executed (execution began), did not execute, or possibly executed, with at most one "possibly" per session at the end (section 7.7) | Built in: SHA-256 of each frame (section 3) | Built in: a hash chain over each session, and transcripts with an offline verifier (section 10) |
| gRPC | Application: the retry policy resends calls, and the server does not detect copies [1, 2] | Application: after `DEADLINE_EXCEEDED`, the operation may have completed [3] | Not built in: TLS when configured [4] | Not built in |
| ZeroMQ (request and reply) | Application: transport only; reliable patterns resend and DIY code must implement idempotency, verdicts, and transcripts [5] | Application [5] | Not built in: CurveZMQ when configured [6] | Not built in |
| Zenoh (query and queryable) | Application (complementary: NCP 2 runs over Zenoh in `bindings/zenoh/`) [7] | Application | Not built in: TLS when configured [8] | Not built in |
| HTTP/1.1 | Application: only idempotent methods may be retried automatically [9]; an `Idempotency-Key` header is a draft [10] | Application | Not built in: TLS | Not built in |
| ROS 2 services | Application [11] | Application | Not built in: DDS security when configured [12] | Not built in |
| iceoryx2 (shared memory) | Application: zero-copy single-host transport only [20] | Application | Not built in | Not built in |
| Temporal / Restate | Built in via persistent broker/WAL workflow replay (millisecond to second scale, heavy infrastructure) [21, 22] | Built in via durable workflow history [21, 22] | Transport TLS [21, 22] | Built in via durable event log [21, 22] |
| MUSIC | Not applicable: data flows inside one MPI job [13] | Not applicable | Not built in | Not built in |
| FMI 3.0 co-simulation | Not applicable: the importer calls the FMU in its own process; an FMU can save and restore its state for a rollback [14] | Through the return status of each call [14] | Not applicable | Not built in |
| NRP-core | Not built in: engines communicate through gRPC or JSON over HTTP [17] | Not built in | Not built in | Not built in |

## Where the others are stronger

| Capability | NCP 2 | Tools that build it in |
| --- | --- | --- |
| Peer authentication without a shared key | No: a shared key for HMAC frames (section 13.2), or TLS and Zenoh access control from the binding | gRPC with TLS or ALTS [4], ZeroMQ with CurveZMQ [6], Zenoh with mutual TLS and access control [8], ROS 2 with DDS security [12] |
| Typed interfaces and code generation | No: contracts with JSON schemas (section 11), checked at run time | gRPC with Protocol Buffers [1], ROS 2 interfaces [11], FMI model descriptions [14] |
| Streaming calls, deadlines, and cancellation in the protocol | No: one request at a time; time limits are local to the client | gRPC [1, 18] |
| Coordination of simulated time | No: the application owns its clock; the lockstep profile numbers steps (`spec/NCP-2-LOCKSTEP.md`) | FMI 3.0 importers [14], DCP [15], HELICS [16], HLA [19] |
| Discovery and routing | Only with the optional Zenoh binding | Zenoh [7], ROS 2 [11], HELICS brokers [16] |
| Languages | Python and Rust | gRPC, ZeroMQ, and Zenoh in many languages [1, 5, 7] |
| Maturity | A release candidate; one author wrote both SDKs | All the others have years of production use |

## Speed

The [comparison benchmark](../../benchmarks/comparison/README.md) measured one call between two processes on one laptop across protocol revisions.
Before revision 3 (protocol 2, 2 November 2026), a small call took 9.0 µs in Rust over a pipe and 38.8 µs in Python.
Revision 3 rebuilt both SDKs around pure state machines for verification, moving revision 7 (protocol 3) to 11.0 µs in Rust and 65.6 µs in Python.
The November 2026 speed changes (protocol 5) brought that to 9.9 µs in Rust and 52.4 µs in Python.
With the December 2026 optimization and hardening (protocol 6, commit `c07127c`, 15 December 2026), a small call takes **9.7 µs in Rust** (10.2 µs Unix socket, 25.2 µs TCP) and **34.5 µs in Python** (34.9 µs Unix socket, 47.8 µs TCP) — faster in Python than ZeroMQ ipc (56.4 µs), Zenoh TCP (62.9 µs), HTTP/1.1 TCP (76.8 µs), and gRPC Unix/TCP (113.9 / 124.9 µs).
When every tool performs the same SHA-256 integrity check, NCP 2 is the fastest measured protocol at every size (`N = 0, 127, 1,788, 1 MiB`) in both Rust and Python (pipe for 0 to 1,788 spikes, Unix socket at 1 MiB).
In the [equivalent-semantics layered baseline](../../benchmarks/equivalent-baseline/README.md), Rust NCP 2 sits within **1.20x** (at `N = 0`) to **1.02x** (at `1 MiB`) of a custom 289–370 SLOC DIY pipe protocol with matching semantics, and Python NCP 2 over a pipe is **0.50x to 0.88x** the latency of a 160–215 SLOC DIY protocol over ZeroMQ IPC across all sizes.
Over the optional [Zenoh binding](../../benchmarks/zenoh-benchmark/README.md) (loopback TCP peer mode), Rust NCP 2 takes **65.1 µs** at `N = 0` (**+12.5 µs / 1.24x** over raw Zenoh + SHA-256) and **1,127.7 µs** at 1 MiB (**1.03x**), while cross-language Rust/Python sessions run in **84.0–105.4 µs** (`N = 0`).
Request and response over zero-copy shared memory with iceoryx2 0.10.0, with both ends polling, took 0.8 to 1.3 µs up to 1,788 spikes, against 10.9 to 34.2 µs for NCP 2 over a pipe, and 1.0 to 16.0 µs with the same check (protocol 4). iceoryx2 gives none of the guarantees of NCP 2, and NCP 2 has no binding over shared memory.
These values come from one computer, and they do not show behavior across a network.

## When to use another tool

- Calls inside one process: call the function directly.
- Exchange between the ranks of one MPI job: use MPI, or use MUSIC for neural simulators.
- High-concurrency multiplexed cloud RPC or wide language coverage: use gRPC or HTTP.
- Durable cross-service workflows that must survive crashes with automatic replay and persistent state: use Temporal, Restate, or an application write-ahead log.
- Sub-microsecond single-host zero-copy shared-memory rings without protocol verdicts: use iceoryx2.
- Fan-out of high-rate data to many subscribers without per-frame integrity checks: use a publish-subscribe system such as Zenoh or DDS.
- Objects larger than 64 MiB: transfer them out of band and carry their SHA-256 digest in an NCP message.
- Hard real-time guarantees, physical safety certification, or certified emergency stop (ESTOP): use certified safety hardware and real-time buses. NCP 2 provides no real-time or physical safety certification.
- Simulated-time coordination across many federates: use FMI 3.0, DCP, HLA, or HELICS.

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
13. Djurfeldt and others, "Run-time interoperability between neuronal network simulators based on the MUSIC framework", Neuroinformatics 8 (2010) 43–60, doi:10.1007/s12021-010-9064-z
14. Functional Mock-up Interface 3.0: https://fmi-standard.org/
15. Distributed Co-Simulation Protocol (DCP), Modelica Association: https://dcp-standard.org/
16. HELICS documentation: https://docs.helics.org/
17. Neurorobotics Platform: https://neurorobotics.net/
18. gRPC deadlines: https://grpc.io/docs/guides/deadlines/
19. IEEE 1516-2010, High Level Architecture
20. Eclipse iceoryx2 documentation: https://ekxide.github.io/iceoryx2-book/
21. Temporal documentation, "Durable Execution": https://docs.temporal.io/evaluate/understanding-temporal
22. Restate documentation, "Durable Execution": https://docs.restate.dev/foundations/overview
