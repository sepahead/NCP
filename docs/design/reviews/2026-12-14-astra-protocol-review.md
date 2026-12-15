> Dated advisory protocol design review of NCP 2 revision 7 at commit `4adf5f173376a2198e02cb6fed6c0b45a768210b`, produced on 14 December 2026 with `gpt-6.3-astra` (`reasoning_effort = xhigh`, read-only). External-model advice is non-normative and is not certification evidence. The [specification](../../../spec/NCP-2.md), [design record](../NCP-2-DESIGN.md), and [release record](../../release/NCP-2.0.0.md) govern; fixes applied after this review supersede the reproduced pre-fix states below.

# NCP 2 revision 7 — adversarial protocol design review

**Decision: Reject the proposed full v2.0 freeze. Retain the exchange protocol. Narrow the release.**

| Review item | Assessment |
|---|---|
| Systems research contribution | **Weak reject** in its present form |
| Protocol engineering | Worth continuing |
| Adoption for controlled, local simulator coupling | Conditional yes |
| Adoption as general-purpose distributed middleware | No |
| Adoption for safety-critical control | No |
| Freeze of the entire revision 7 specification | **No** |
| Freeze of a corrected, independently implemented exchange core | Yes, subject to the P0 gates below |

**Reviewed revision:** `4adf5f173376a2198e02cb6fed6c0b45a768210b`, 14 December 2026.  
**Specification:** revision 7, lockstep revision 5, rounds revision 3.  
**Packages:** Python `2.0.0rc7`, Rust `2.0.0-rc.7`.

All repository references below refer to [this commit](https://github.com/sepahead/NCP/tree/4adf5f173376a2198e02cb6fed6c0b45a768210b).

I reviewed the requested specifications, design documents, implementation interfaces, formal statements, model-checking methodology, campaign reports, and release evidence. I also ran additional interoperation and transcript checks against the checkout.

The review was read-only. I did not modify the repository.

---

## Executive assessment

NCP 2 has one contribution worth preserving.

It defines a small, transport-independent protocol for **ordered, state-changing exchanges whose execution status remains truthful under message loss, duplication, delayed delivery, owner restart, and session loss**. It combines that protocol with typed numerical payloads and an inspectable record of the exchange.

That is a real engineering problem. Implementations routinely get it wrong.

The contribution is substantially narrower than the project's apparent ambitions. Its individual mechanisms are established distributed-systems techniques. Its potential value lies in their combination, precise specification, unusually explicit uncertainty semantics, and low integration cost for independently developed scientific programs.

The current candidate has four fundamental problems.

1. **The headline guarantees overstate what the protocol establishes.** Request identity, logical operation identity, execution, successful completion, durable effect, and independently verifiable evidence are different properties.
2. **The implementations disagree on observable protocol behavior.** I reproduced disagreements between the two reference owners that the existing conformance campaign misses.
3. **The transcript specification and verifier do not faithfully represent the protocol's own opening and termination semantics.** This directly compromises a central reason to adopt NCP.
4. **The proposed freeze includes substantial surfaces without demonstrated consumers, independent implementations, or adequate failure evidence.**

The cost of fixing these problems is still small compared with the cost of freezing them.

My recommendation is to position NCP as a **protocol for accountable state transitions between independently owned programs**. Stop trying to compete with the entire middleware and co-simulation landscape.

---

# 1. Does NCP 2 justify its existence?

## 1.1 The strongest case against it

The skeptical architect's argument is straightforward.

> I already have gRPC, Zenoh, ZeroMQ, or NATS. I can put a session identifier, a monotonically increasing sequence number, a request digest, an idempotency cache, and a JSON-lines recorder around my application. Why should I adopt another protocol, another serialization format, another conformance suite, and another dependency with two supported languages?

That objection is credible.

A competent team can implement the following in a few hundred lines.

- A request containing a session ID and sequence number.
- A digest over its serialized contents.
- A server retaining its latest request and response.
- A client repeating the original request after a timeout.
- A local append-only log.
- An explicit exception when execution is uncertain.

For a single application with one client, a local owner, no owner recovery, and a controlled runtime, that implementation may be the better choice.

It can reuse existing deployment, authentication, observability, tracing, scheduling, compatibility, and language infrastructure.

NCP's comparison document understates this alternative. It primarily compares the complete NCP protocol against relatively bare uses of competing transports.

**The relevant competitor is the smallest credible implementation of equivalent semantics on an established transport.** The repository has not benchmarked that competitor.

### The mechanisms are established prior art

NCP does not introduce at-most-once RPC, request numbering, bounded reply caching, content-addressed records, or fencing terms.

[NFSv4.1, RFC 8881 §2.10.6.1](https://www.rfc-editor.org/rfc/rfc8881.html#section-2.10.6.1) already specifies bounded reply caches, sequence IDs, slots, and replay handling. Multiple slots permit concurrent outstanding requests.

[RIFL, SOSP 2015](https://web.stanford.edu/~ouster/cgi-bin/papers/rifl.pdf) addresses the stronger and more expensive problem of preserving completion information through failures, including coordination between completion records and durable mutations.

NCP deliberately occupies a cheaper operating point. It retains one response, permits one outstanding request, and returns uncertainty when sufficient history disappears.

That is a defensible decision. It does not establish a novel distributed-systems primitive.

### Why the 200-line implementation is nevertheless harder than it sounds

Consider a handler whose acceptance depends on mutable application state.

| Time | Event |
|---|---|
| 1 | Client sends request 41. |
| 2 | Owner declines it because the world is busy. |
| 3 | The decline response is lost. |
| 4 | The world becomes available. |
| 5 | The original request arrives again. |

A simplistic idempotency cache that only records successes executes the request at time 5. It has converted a final negative decision into a successful operation.

NCP §7.3.11–13 admits and retains the decline. The duplicate receives the retained answer. The next intentional attempt has a new sequence number and acknowledges the decline.

Now add an owner restart, a delayed opening, a previously issued request, a terminal response, an oversized result, and a timeout occurring after application mutation.

The implementation needs precise answers to all of the following.

- Which negative decisions consume sequence numbers?
- Which negative decisions must survive retries?
- When may the previous response be discarded?
- What distinguishes a reopened session from its previous incarnation?
- Which response establishes that an operation definitely did not run?
- Which failures permanently end the client's ability to issue further requests?
- Which facts can a recorder reconstruct after either endpoint disappears?

NCP answers most of these questions coherently.

The best argument for NCP is that **the next fifteen application teams should not each have to rediscover those answers**.

The design history supports this argument. Revision 3 was required because earlier answers were insufficient. The later lockstep changes similarly separated opening a session from taking control.

References: `docs/design/NCP-2-DESIGN.md` §§12–16, `docs/design/NCP-2-MIGRATION.md` §§6–10, `spec/NCP-2.md` §§7.1–7.7.

---

## 1.2 The exact niche where NCP wins today

NCP is attractive when most of these conditions hold simultaneously.

| Workload property | Why it favors NCP |
|---|---|
| Each component owns mutable state | Duplicate application of a request matters. |
| The next request depends on the preceding result | Stop-and-wait imposes little additional serialization. |
| Components live in separate processes | Failure isolation and language independence matter. |
| Most communication is local or low latency | The one-round-trip dependency is affordable. |
| Results contain numerical arrays | Binary attachments avoid per-element JSON conversion. |
| A run must be examined afterwards | Request-response linkage and transcripts provide useful evidence. |
| Irrecoverable uncertainty is acceptable | The owner can avoid durable request histories. |
| The programs share an administrative trust boundary | The limited identity and authority model is tolerable. |

A neural simulator coupled to a controller, world simulator, and experimental recorder is almost exactly this workload.

The niche is real. NCP's current NEST evidence establishes that it can transport scientifically relevant numerical data exactly, and its fault campaigns establish that the implementations handle a meaningful collection of failures.

The niche is also narrow.

The strongest evidence of actual adoption remains the CREBAIN simulation and NEST controller on revision 4. The December release record reports no consumer for streams, Zenoh, schemas, authenticated frames, feature operations, decline reasons, or either profile.

See `docs/release/NCP-2.0.0.md`, **Gates for the tag**, and `docs/design/NCP-2-MIGRATION.md:136–148`.

### Is it self-inflicted?

Partly.

NCP 1 accumulated approximately 59,000 lines of code across three overlapping protocol families. Its local exchange needed two round trips and encoded numerical results inefficiently.

NCP 2 eliminates much of that cost.

Beating NCP 1.0.1 demonstrates that the redesign worked. It offers little evidence that an independent organization needs NCP.

The external adoption thesis remains unproven.

**Severity: P1.** Demonstrate that two independently developed applications with no NCP 1 migration obligation prefer NCP over a credible alternative.

---

## 1.3 Competitive comparison

The matrix distinguishes architectural capabilities from measured performance. Except where explicitly stated, it makes no latency claim for an unmeasured implementation.

**W** means NCP has an advantage for the target workload. **T** means comparable capability or a straightforward application-level implementation. **L** means the alternative has a substantial structural advantage.

| Alternative | NCP wins | Tie or comparable | NCP loses | Decision |
|---|---|---|---|---|
| [gRPC](https://grpc.io/docs/what-is-grpc/core-concepts/) | **W** Defined execution verdicts, retained declines, session chain, numerical attachments without generated RPC glue | **T** Unary operation dispatch and application-level idempotency | **L** Typed code generation, streaming, deadlines, cancellation, tooling, language support, multiplexing | Choose NCP for accountable sequential steps. Choose gRPC for general services. |
| [ZeroMQ](https://zguide.zeromq.org/docs/chapter4/) | **W** Standardized retry semantics, opening identity, transcripts, bounded framing | **T** Lightweight local process coupling | **L** Flexible socket patterns, routing, asynchronous distribution, established bindings | NCP removes protocol engineering work for a specific interaction pattern. |
| [Zenoh](https://zenoh.io/docs/manual/abstractions/) | **W** Named operation execution semantics and verifiable request relationships | **T** Query/reply and publication | **L** Discovery, distributed routing, data-centric communication, deployment flexibility | Complementary layers. NCP has little reason to compete as a general data fabric. |
| [Cap'n Proto RPC](https://capnproto.org/rpc.html) | **W** Explicit uncertainty and session evidence | **T** Cross-process binary exchange | **L** Typed interfaces, direct access, capability-oriented RPC, promise pipelining | Cap'n Proto is stronger for complex distributed object interactions. |
| [NATS / JetStream](https://docs.nats.io/learn/jetstream/publishing) | **W** Direct relationship between a state transition and its application response | **T** IDs, acknowledgements, duplicate suppression | **L** Durable messaging, retention, replay, independent consumers, brokered recovery | NCP fits synchronous state ownership. JetStream fits durable asynchronous work. |
| [ROS 2 / DDS](https://design.ros2.org/articles/actions.html) | **W** Small, specified execution-verdict machine and session evidence | **T** Services and application-defined typed messages | **L** Actions, feedback, cancellation, discovery, [QoS policies](https://github.com/ros2/ros2_documentation/blob/rolling/source/ROS-Framework/interfaces/topics/About-Quality-of-Service-Settings.rst), robotics ecosystem | NCP could complement a ROS deployment at selected simulation boundaries. |
| [FMI 3.0](https://fmi-standard.org/docs/3.0.2/) | **W** Independent process failure, transport semantics, retained exchange evidence | **T** Explicit simulation stepping | **L** Model packaging, importer semantics, clocks, early return, state save/restore, co-simulation conventions | NCP can carry calls to an FMI adapter. Replacing FMI would be a strategic error. |
| [DCP](https://dcp-standard.org/assets/DCP_Specification_v1.0.pdf) | **W** Compact request-verdict machinery and exact frame identities | **T** Distributed co-simulation interfaces | **L** Defined simulation lifecycle, operating modes, timing-oriented integration | DCP is stronger where distributed simulation coordination is the primary problem. |
| [HELICS](https://docs.helics.org/en/latest/user-guide/fundamental_topics/timing_configuration.html) | **W** Simpler pairwise integration, explicit operation evidence | **T** Coupling independent simulation processes | **L** Federation coordination, simulated-time requests and grants, heterogeneous time progression | HELICS wins when global simulated time is the hard part. |
| [HLA](https://standards.ieee.org/ieee/1516/6687/) | **W** Smaller implementation commitment and simpler ownership boundary | **T** Independent simulation participants | **L** Federation management, object models, ownership and time-management infrastructure | NCP is unsuitable as a general HLA replacement. |
| [MUSIC](https://github.com/INCF/MUSIC) | **W** Separate process lifecycles, explicit failure verdicts, numerical exchange outside an MPI integration | **T** Neuroscience data exchange | **L** MPI-native coupling and existing scalable simulator integration | NCP wins at an external controller boundary. MUSIC addresses a different parallel coupling problem. |
| [iceoryx2](https://github.com/eclipse-iceoryx/iceoryx2/blob/main/examples/rust/request_response_dynamic_data/README.md) | **W** Specified exchange behavior, transport portability and session evidence | **T** Local request-response communication | **L** Shared-memory latency, loaned buffers, bulk transfer efficiency | iceoryx2 decisively wins the local transport contest. |

Two conclusions follow.

First, the NCP comparison document is broadly correct about the value of its bundled guarantees. Its comparison against established systems becomes weak whenever equivalent application semantics are affordable.

Second, an important part of the competition operates at a different layer. FMI, HLA, HELICS, Zenoh, and iceoryx2 can all participate in architectures that also use NCP.

The project should publish integration boundaries for those systems instead of accumulating their responsibilities in the core.

---

## 1.4 What the performance results actually establish

The best relevant comparison is protocol 5, measured on 19 November at `47a61a4`, after the speed changes of `9df6b71`.

The experiment comprised 420 timed runs in three blocks on one Apple M4 Max running macOS 26.5.1. The statistic is the median of three block medians.

Source: `benchmarks/comparison/results-5/summary.md:1–96`.

### Rust round-trip latency in microseconds

| Configuration | Empty | 127 spikes | 1,788 spikes | 1 MiB |
|---|---:|---:|---:|---:|
| Raw pipe | 4.5 | 7.6 | 8.4 | 150.8 |
| Raw pipe + SHA-256 | 4.9 | 9.0 | 23.3 | 869.8 |
| **NCP 2 pipe** | **9.9** | **15.2** | **33.0** | **901.3** |
| NCP 2 Unix socket | 11.0 | 16.4 | 34.2 | 801.5 |
| NCP 2 TCP | 26.8 | 31.2 | 52.0 | 963.5 |
| gRPC TCP | 46.3 | 46.7 | 53.4 | 231.1 |
| gRPC TCP + SHA-256 | 45.4 | 47.0 | 73.2 | 1,122.5 |
| Zenoh TCP + SHA-256 | 57.4 | 59.0 | 80.2 | 1,109.7 |

The residual overhead over a raw pipe with the same digest comparison is **5.0, 6.2, 9.7, and 31.5 µs**.

That is credible evidence that the Rust implementation is inexpensive for its features.

It also establishes that compulsory full-frame hashing dominates large transfers. At 1 MiB, ordinary gRPC TCP is approximately **4.17 times faster** than NCP TCP.

The semantic difference matters. So does the actual cost that a prospective user pays.

### Python round-trip latency in microseconds

| Configuration | Empty | 127 spikes | 1,788 spikes | 1 MiB |
|---|---:|---:|---:|---:|
| Raw pipe + SHA-256 | 9.2 | 10.2 | 25.4 | 798.8 |
| **NCP 2 pipe** | **52.4** | **73.2** | **84.1** | **834.4** |
| NCP 2 Unix socket | 56.7 | 66.5 | 84.7 | 740.2 |
| ZeroMQ IPC + SHA-256 | 57.4 | 58.4 | 97.1 | 1,634.2 |
| Zenoh TCP + SHA-256 | 64.6 | 66.8 | 85.2 | 780.4 |
| HTTP/1.1 TCP, plain | 75.2 | 75.2 | 74.2 | 145.2 |

The Python result is less decisive.

- ZeroMQ wins the 127-spike comparison with equivalent digest checking.
- Zenoh and NCP are effectively tied at 1,788 spikes within the observed timing spread.
- HTTP/1.1 wins the plain 1,788-spike comparison.
- The empty Python call costs 5.7 times the raw hashed pipe.
- The preregistered H5 and consequently R1 hypotheses failed.

The claim in `docs/design/NCP-1-SHORTCOMINGS.md`, **In short**, that NCP is faster at every size with equal integrity checks is obsolete.

### Shared memory exposes the transport ceiling

Comparison protocol 4 measured iceoryx2 0.10.0.

| Rust configuration | Empty | 127 spikes | 1,788 spikes |
|---|---:|---:|---:|
| iceoryx2 with SHA-256 | 0.96 µs | 2.21 µs | 16.0 µs |
| NCP 2 pipe | 10.9 µs | Between measured endpoints | 34.2 µs |

Without digest checking, iceoryx2 took 0.79–1.25 µs across these sizes. At 1 MiB it took 26.3 µs without the check and 748 µs with it. NCP over a Unix socket took 808 µs.

The iceoryx2 configuration polls on both cores. A fair comparison must include CPU utilization.

Nevertheless, **NCP has no defensible claim to the lowest achievable local latency**.

Source: `benchmarks/comparison/README.md:141–165`.

### Research verdict on the benchmarks

The measurements establish that NCP's Rust implementation is competitive with several established general-purpose transports at the selected workload.

They do not establish that the NCP protocol is intrinsically faster, that its guarantees cost less than equivalent guarantees implemented elsewhere, or that its advantages persist under concurrency, routed networks, authentication, and long-duration workloads.

**Severity: P1.**

---

## 1.5 Can NCP win beyond neuroscience?

Yes, where the workload shares the same structure.

| Domain | Structural leverage | Structural ceiling | Adoption assessment |
|---|---|---|---|
| Deterministic robotics simulation | Tick sequencing, isolated simulators, reproducible numerical inputs, fenced stepping | Missing time model, deadline enforcement, authority, independent safety mechanisms | Promising for simulation and test infrastructure |
| Hardware-in-the-loop | Explicit command results, separately owned components, observable failure | Unbounded latency, uncertain effects, no physical completion semantics | Monitoring and experimental use only |
| Verifiable scientific workflows | Exact contract identity, typed data, linked execution records | Missing artifact retention, environment provenance, workflow graph, durable checkpoints | Strong adjacent opportunity |
| Multi-agent RL | Ordered actions, world ownership, deterministic application order | Barrier latency, quadratic records, no robust rejoining or recovery | Promising after rounds redesign |
| World-model coupling | Explicit tick and state identity, separately restartable components | Ambiguous state equivalence, missing branching semantics, no coupled-time negotiation | Strong opportunity |
| Auditable tool execution | Explicit decline and uncertainty, linked request-response evidence | No durable logical-operation identity, principal binding, policy evidence, or transactional effect records | Useful substrate for controlled tools |

The strongest adjacent opportunity is **reproducible, stateful scientific computation across independently maintained runtimes**.

The weakest strategic direction is general robotics middleware or generic remote execution. Those require capabilities that the existing ecosystems already deliver and that would dramatically expand NCP's scope.

---

# 2. Protocol and architectural flaws

## 2.1 Core framing and data model

### 2.1.1 NCP does not use canonical JSON

**Severity: P2 — retain the design, correct the terminology.**

The premise that NCP 2 uses canonical JSON is incorrect.

Section 4 explicitly permits different member orders. Compact formatting is a `SHOULD`. Section 3 hashes the exact frame bytes.

These bodies can express the same application value while having different identities.

```json
{"a":1,"b":2}
```

```json
{"b":2,"a":1}
```

That distinction is useful. A verifier can examine the actual transmitted representation without reconstructing a canonical serialization.

Its consequences must be explicit.

- Retransmission requires the original frame bytes.
- Re-encoding a request creates a potentially different request.
- Semantically equivalent numerical payloads can have different identities.
- Request identity cannot serve as a general semantic cache key.
- Independent executions cannot compare their transcript roots to establish computational equivalence.

The SDKs understand this distinction. Application developers are likely to overlook it.

References: `spec/NCP-2.md:35–79`, `python/ncp/frame.py:149–225`, `rust/src/frame.rs:341–439`.

### 2.1.2 The framing is simple and appropriately bounded

**Severity: P2.**

The frame consists of:

```text
12-byte header | J bytes JSON | A bytes attachments | 32-byte digest
```

Its length is `44 + J + A`, with an alignment requirement on `12 + J`.

| Limit | Value |
|---|---:|
| Handshake frame | 65,536 bytes |
| Default session frame | 1,048,576 bytes |
| Maximum session frame | 67,108,864 bytes |
| Maximum JSON region | 1,048,576 bytes |
| Maximum JSON nesting | 64 |
| Maximum attachments | 1,024 |
| Maximum array rank | 32 |
| Maximum features | 32 |
| Maximum exact integer magnitude | 9,007,199,254,740,991 |

Source: `spec/ncp2-rules.json`, `limits`, and `spec/NCP-2.md` §§3–5, 12.

The header is sufficiently small. The common frame envelope simplifies existing implementations.

The attachment representation is a sensible compromise for dense numerical arrays. Little-endian, row-major data eliminates a large class of application-level conversion costs.

It does not provide end-to-end zero-copy communication. The application, encoder, transport, receiver, digest computation, and retained response may all touch the data. A borrowed array view inside the decoder only removes some copies.

For image-heavy embodied simulation, the relevant benchmark is allocated bytes and memory traffic per delivered observation, alongside latency.

### 2.1.3 The integer restriction will leak into application design

**Severity: P2.**

The bound is actually `2^53 − 1`. Integer tokens and floating-point tokens remain distinct even when their mathematical values are equal.

This is appropriate for interoperability with binary64-based JSON environments.

It is inconvenient for:

- Unix timestamps in nanoseconds.
- Hardware timestamps.
- Large scientific identifiers.
- Native 64-bit counters.
- Exact simulation-time arithmetic.
- Random-number state.

A relative nanosecond counter exhausts the permitted positive integer range after approximately **104.25 days**. Contemporary Unix epoch nanoseconds already exceed it.

Publish standard conventions for relative time, epoch-plus-offset pairs, and full-width integer arrays. Preserve the existing core restriction.

### 2.1.4 The 64 MiB limit creates an architectural discontinuity

**Severity: P1 for bulk workloads, P2 for the exchange core.**

Section 18 recommends transferring larger objects out of band and putting their digest in the exchange.

That establishes content identity. It leaves the following questions unanswered.

- When does the referenced object become available?
- How long must it remain available?
- Who owns its storage?
- Does the operation count as complete before the consumer can fetch it?
- What happens when the object disappears between successful execution and retrieval?
- What evidence remains after garbage collection?

An out-of-band object can disappear while every NCP transcript remains valid.

Do not increase the maximum reflexively. Define a separate content-reference profile when an actual application needs one. It should specify size, representation, availability, retention, ownership, and retrieval failure.

### 2.1.5 SHA-256 is part of the protocol's cost model

**Severity: P2.**

Every frame carries a digest. Section 3.5 permits skipping receiver-side comparison on a suitable unkeyed pipe or Unix socket. Authenticated frames and transcript verification retain the comparison.

This exception does not remove the need to produce frame identities.

At 1 MiB, comparison protocol 5 measured:

| Rust pipe | Latency |
|---|---:|
| Raw | 150.8 µs |
| NCP without receiver digest comparison | 538.8 µs |
| NCP with receiver digest comparison | 901.3 µs |

A large fraction of total communication time is the price of reading all the bytes to establish identity and integrity.

I would keep SHA-256 in the core. Introducing several digest algorithms, per-message negotiation, and alternative identity semantics would enlarge the conformance surface for modest strategic gain.

For bulk exchange, investigate immutable shared buffers and content references separately.

---

## 2.2 Session semantics and delivery guarantees

### 2.2.1 The actual guarantee needs a narrower statement

**Severity: P0.**

The first paragraph to correct is `spec/NCP-2.md:13`.

It says the owner admits each request at most once, retains the answer, and gives every copy the same answer.

That summary omits two critical qualifications.

1. Section 7.1.8 explicitly permits `open` to execute more than once.
2. Sections 7.3.5–6 return `seq_stale` once a later request has been admitted.

Section 7.7.1 similarly begins with an unrestricted statement about every request before qualifying the cross-opening property.

The more accurate guarantee is:

> Within an opening, the owner admits requests in increasing sequence order. Under assumptions A1–A4, a request with positive sequence number cannot be admitted in another opening. A duplicate of the latest admitted request receives its retained answer while that answer remains available. Loss of the opening can leave the client uncertain about execution.

The distinction between wire identity and logical operation identity is essential.

Consider an application operation `advance_world(42)`.

1. The owner executes it.
2. The response is lost.
3. Both processes lose their session state.
4. The client starts a fresh opening.
5. The application submits `advance_world(42)` again.

The new request carries a different opening chain and therefore a different identity.

The core permits the application to execute the logical operation twice.

This is consistent with the formal model. It is inconsistent with an unqualified application-level claim of exactly-once execution.

Remove the exactly-once claim in `benchmarks/comparison/README.md:47`. Correct the repeated-request descriptions in `docs/design/NCP-2-COMPARISON.md`.

---

### 2.2.2 The verdict model is the strongest part of NCP

**Severity: preserve as a core invariant.**

The protocol distinguishes admission from execution and execution from knowledge of execution.

| Response or event | Admitted | Client's knowledge | Continue? |
|---|---|---|---|
| `ok` | Yes | YES | Yes, except `close` |
| `declined` | Yes | NO | Yes |
| Rejected `open` | No | This opening attempt was rejected | Corrected opening possible |
| Rejection of another operation | No for this arrival | UNKNOWN | No |
| `ended/result_too_large` | Yes | YES | No |
| `ended/owner_failure` | Yes | UNKNOWN | No |
| `ended/session_expired` | Unknown in prior opening | UNKNOWN | No |
| Matching `ended/shutdown` | No | NO | No |
| Chain-bound unnamed `bad_frame` or `shutdown` | No for the pending request | NO | No |
| Timeout or lost connection | Unknown | UNKNOWN | No |

References: `spec/NCP-2.md` §§7.3–7.7, `spec/ncp2-rules.json`, `python/ncp/client.py:230–326`, `rust/src/client.rs:344–479`.

In particular, treating rejection of an established request as UNKNOWN is correct. The currently reachable owner may have lost the opening in which the operation executed.

Similarly, `result_too_large` is a useful distinction. The operation ran, but the result cannot be delivered.

The SDK documentation needs to make that last case difficult to misuse. An application can know an operation ran and still be unable to continue the experiment because it lacks the returned state.

### 2.2.3 `open` is a repeatable acquisition of session state

**Severity: P0.**

Section 7.1.5 requires at least 128 bits of cryptographically secure randomness for the opening nonce. Section 7.1.8 requires `open` to be safe to repeat.

The profile rule forbids persistent state changes on `open`. The application rule only says `SHOULD NOT`.

That distinction is too permissive for a protocol whose adoption case rests on execution guarantees.

I would require that `open` have no externally meaningful, irreversible application effect. It may allocate session-local resources subject to cleanup.

Put every durable operation behind a positive sequence number.

Assumption A4 must also be operationally explicit. Restarting from a snapshot must establish a fresh opening. The application can restore its state through a profile-defined recovery mechanism.

The probability of random nonce collision is negligible at ordinary scales. The important engineering obligation is preserving the assumption through restoration, cloning, and process lifecycle management.

### 2.2.4 The two reference owners disagree

**Severity: P0 — reproduced.**

I submitted equivalent frames to the Python owner and the existing Rust `model_owner` executable using the model contract.

| `open` input | Python RC7 | Rust RC7 |
|---|---|---|
| Valid opening, omitted `run` | `ok` | `ok` |
| `"run":""` | `ok` | `ok` |
| `"run":null` | **`ok`** | **`rejected/body_invalid`** |
| `"bound":1` | `rejected/bound_unacceptable` | Same |
| `"bound":-1` | **`rejected/bound_unacceptable`** | **`rejected/body_invalid`** |
| `"bound":1.0` | `rejected/body_invalid` | Same |

The corresponding source is unambiguous.

- Python `python/ncp/owner.py:412–435` uses `body.get("run")`, treating an absent member and explicit JSON null identically.
- Rust `rust/src/owner.rs:736–775` distinguishes absence from a present non-string.
- Rust converts `bound` using `as_u64()` during the type check. Python first recognizes an integer and subsequently performs the range check.

Under §7.1.2 and §7.1.4, explicit null is an invalid type. A negative integer should receive a consistently specified range or type verdict. The ordered validation rules strongly favor range rejection after integer-type validation.

These are small implementation defects with large implications for conformance.

The specifications and SDKs declare agreement through `scripts/check_ncp2_rules.py`. That script verifies the registered vocabulary and associated data. It cannot establish that both implementations select the same code for every input.

The existing random trace generator similarly uses a limited set of opening cases.

**Required before freeze:** define the entire opening validation precedence, correct both owners, and generate shared vectors for absent, null, wrong-type, negative, boundary, and multiple-error combinations.

Source: `model/conformance.py:119–132`, `rust/examples/model_owner.rs`.

### 2.2.5 Negotiation verification is insufficient

**Severity: P0 for contract agreement, P1 for general feature negotiation.**

Section 7.1.5 requires the successful response to contain the selected application and contract. The client's explicit validation obligations focus on the bound, nonce, and feature-object shape.

I tested Python's client state machine using otherwise well-formed opening responses.

| Changed response field | Client result |
|---|---|
| Different contract digest | Opening accepted |
| Different application | Opening accepted |
| Unrequested feature | Opening accepted |

The Python code is at `python/ncp/client.py:261–281`. The Rust implementation follows the same general validation boundary in `rust/src/client.rs:396–442`.

This test does not show that an honest reference owner produces those responses. It establishes that the generic client accepts a contradictory negotiation result.

That is a poor contract-establishment interface.

Require the client to validate:

- The selected application and contract identity.
- Required implementation metadata.
- Every enabled feature against those offered.
- Selected profile revisions against the client's offered revisions.
- Required fields of the enabled profiles before their use.

Preserve the ability to ignore genuinely unknown additive fields.

A contract identity is useful only when the endpoints actually establish agreement on it.

---

### 2.2.6 One kept response is an excellent simplification with a hard ceiling

**Severity: P2 for the core, P1 for deployment guidance.**

One outstanding request creates a particularly useful invariant.

The owner may discard response \(n\) when request \(n+1\) acknowledges its identity. An honest client cannot need the preceding response for ordinary retry handling after that point.

This removes the need for:

- A general-purpose request cache.
- A replay window.
- Multiple outstanding result states.
- Complex acknowledgement ranges.
- A negotiated cache eviction policy.

The cost is strict serialization.

For one session:

\[
\text{maximum step rate}
\leq
\frac{1}
{\text{RTT}+\text{owner work}+\text{encoding}+\text{verification}+\text{other I/O}}
\]

Even with free application work:

| RTT | Ideal upper bound |
|---:|---:|
| 10 µs | 100,000 calls/s |
| 100 µs | 10,000 calls/s |
| 1 ms | 1,000 calls/s |
| 10 ms | 100 calls/s |
| 50 ms | 20 calls/s |

For a causal simulator loop, the preceding output is often required to construct the next input. Pipelining provides little advantage in that case.

For independent queries, tool calls, or multiple observations, the restriction is severe.

The existing `call_all` helpers send requests across separate sessions before receiving their results. They provide concurrency across owners, with a synchronization barrier at the caller.

They provide no atomic multi-owner operation or consistent distributed snapshot.

References: `spec/NCP-2.md` §§7.2, 7.6.1, 16, `python/ncp/client.py:537–565`, `rust/src/client.rs:874–900`.

**Recommendation:** preserve one outstanding request in v2.0. If demand materializes, investigate independent slots as a separately negotiated extension. Do not silently relax the invariant that makes the current proof tractable.

---

### 2.2.7 Long-running operations expose the missing lifecycle model

**Severity: P1.**

While a request is outstanding, its client cannot use the same session to issue:

- A progress query.
- A cancellation request.
- An application heartbeat.
- A checkpoint request.
- A graceful stop operation.

`ncp.ping` cannot solve that problem because it occupies the same serialized exchange.

A client timeout establishes uncertainty. It does not stop the owner. Closing the transport does not establish cancellation.

Applications with expensive world-model inference, simulation, training, or tool execution will immediately encounter this boundary.

The appropriate extension is an asynchronous-job profile with durable job identity, observable lifecycle, and explicit cancellation outcomes. Define what cancellation means at each stage of the application.

Keep this work out of the v2.0 exchange machine.

---

## 2.3 Transcripts and evidence

This is the most serious discrepancy between the project's positioning and its current implementation.

### 2.3.1 Multiple legitimate openings conflict with transcript verification

**Severity: P0 — reproduced.**

Section 7.1.8 permits the same `open` frame to establish another opening after expiry, restart, or arrival on another byte-stream connection.

Each accepted opening must have a fresh nonce.

These records are therefore legitimate at one owner process recording two connections:

```text
receive  O
send     ok(O, nonce₁)

receive  O
send     ok(O, nonce₂)
```

The two successful responses necessarily have different identities.

Section 10.3, however, requires two answers to one request to be identical, with limited exceptions unrelated to multiple accepted openings.

I generated the two responses using fresh Python owner instances, recorded the frames with the real transcript recorder, and passed the result through the real verifier.

The result was:

```text
chain_ok = True
ok       = False
seq 0: two different responses to one admitted request
```

As a control, repeating the original kept opening response passed verification.

The underlying problem is architectural. The protocol distinguishes sessions from openings, but the transcript format lacks an explicit opening or connection boundary.

The Python verifier maintains important state by session ID and retained answers by request identity.

References:

- `spec/NCP-2.md:199,400–417`
- `python/ncp/transcript.py:342–348,426–435,526–535`
- `rust/src/transcript.rs:521–531,611–671,798–879`

The Rust implementation has a similar state organization. I did not independently execute this transcript test against its verifier.

An immediate fix is to restrict each transcript to one opening per session ID and require a new recording segment when the same opening request establishes fresh state. A more complete solution defines connection or opening records explicitly.

Choose before freezing the transcript format.

### 2.3.2 A verified and complete transcript can contain an invalid lifecycle

**Severity: P0 — reproduced.**

A second Python test recorded:

```text
open      → ok
close     → ok
ncp.ping  → rejected/session_ended
```

The final request used the next sequence number and acknowledged the successful `close`. The reference owner correctly rejected it.

The client transcript verifier reported:

```text
ok       = True
complete = True
```

The client had violated §7.4 by continuing after successful closure.

I also constructed an owner transcript containing an unanswered sequence-gap request followed by a normal closing exchange. The verifier classified that session as complete. Its single pending entry had been replaced before the missing response was accounted for.

References: `python/ncp/transcript.py:436–454,545–564`, `spec/NCP-2.md:404–417`.

These are distinct findings.

- The first exposes missing lifecycle verification.
- The second contradicts the specified completeness condition that every request have a response.

They do not imply a defect in SHA-256 or the transcript record chain.

They establish that the verifier's interpretation of protocol history is weaker than its reported result suggests.

### 2.3.3 Evidence needs explicit levels

**Severity: P0 for claims, P1 for implementation.**

NCP has at least five distinct evidence properties.

| Property | What it establishes |
|---|---|
| Frame integrity | The recorded frame satisfies its digest rule. |
| Record-chain integrity | The transcript records form a consistent chain. |
| Protocol validity | The observed exchange obeys the applicable state machines. |
| Completeness | The required opening, requests, responses, and closure are present. |
| Provenance | An identified recorder or other trusted party attested to the evidence. |

A successful application effect requires additional evidence.

Section 10.2 deliberately records outbound frames **before** sending them. A recorded outbound frame may never reach the peer.

A closed transcript demonstrates recorder closure. It does not independently establish a completed exchange.

The Python recorder supports buffering. Flushing a language-level file object also carries weaker persistence guarantees than durable storage.

References: `python/ncp/transcript.py:60–67,112–146,312–348`, `rust/src/transcript.rs:139–216`.

The verifier should expose separate results for record integrity, exchange validity, required coverage, profile validity, and trusted provenance.

A generic green `ok` is inadequate for a protocol marketed around evidence.

### 2.3.4 The commitment only covers admitted history

**Severity: P2.**

The final response identity commits to the admitted request-response chain under the collision assumptions of §7.7.8.

It does not independently commit to:

- Every rejected frame.
- Every transport event.
- Application-internal state changes.
- The absence of omitted external effects.
- A global ordering across multiple sessions.
- The environment that produced a scientific result.

The transcript record chain supplies additional information, provided its terminal value has a trusted reference.

An external run manifest should bind together transcript roots, contracts, implementation versions, application state references, and numerical environment metadata.

That belongs in scientific provenance tooling.

---

## 2.4 Security and trust architecture

### 2.4.1 Authentication establishes membership in a trust group

**Severity: P0 for deployment claims, P1 for the deployment contract.**

Section 13.2 uses HMAC-SHA-256 with a shared key of at least 32 bytes. The authentication code replaces the frame digest and becomes the identity used by acknowledgements and transcript chains.

The resulting trust boundary is explicit.

| Property | Plain digest | Shared-key HMAC | Mutually authenticated TLS |
|---|---|---|---|
| Accidental corruption detection | Yes | Yes | Yes, for the connection |
| Confidentiality | No | No | Yes, on protected links |
| Authentication to a key-holding group | No | Yes | Certificate-based endpoint authentication |
| Independent public verification | No attribution | No | No durable application-record attribution |
| Application authorization | No | No | Requires additional policy |
| Durable evidence of external effect | No | No | No |

Sources: `spec/NCP-2.md:485–518`, [RFC 2104](https://www.rfc-editor.org/info/rfc2104/), [RFC 8446](https://www.rfc-editor.org/info/rfc8446/).

The specification acknowledges the limits of symmetry. Every holder of a shared key has the same cryptographic capacity to produce authenticated records.

That matters for scientific review, multi-party experiments, and auditing. A third party given the verification key also becomes a party capable of producing records under that key.

The system needs a clear distinction between:

- Operational integrity among mutually trusted parties.
- Authenticated transport principals.
- Application-level authorization.
- Independently attributable evidence.

NCP presently supplies only part of that stack.

### 2.4.2 Key lifecycle is a deployment convention

**Severity: P1.**

Section 13.2.5 chooses one key for each address. Rotation occurs through a new address and migration of the clients.

The frame carries no key identifier. Its authentication input does not independently establish service identity, deployment identity, or run identity.

Consequently, isolation between services and runs depends on the deployment's key scope and endpoint configuration. Sections 8 and 13 already recognize the freshness limitations.

The deployment specification should define:

- Distinct service and run trust domains.
- Pairwise keys where attribution between programs matters.
- Explicit rotation and retirement procedures.
- A binding-provided principal available to application handlers.
- Independent signing of final evidence when third-party verification is required.

Do not introduce a general certificate infrastructure and signature-negotiation protocol into the v2.0 core.

### 2.4.3 Authority is absent

**Severity: P0 for authority-bearing adoption, P3 for the core roadmap.**

A successful opening does not establish that the peer may mutate a particular world.

A valid lockstep takeover does not establish an administrative right to control that world.

A valid HMAC does not establish that an operation lies within an authorized lease.

The present protocol lacks a standard representation of:

- Authorized principal.
- Resource scope.
- Authority term.
- Lease expiry.
- Revocation.
- Delegation.
- Resource-side policy decision.
- Application-specific completion evidence.

Section 13.1 explicitly leaves command authority to the application. This is a legitimate core boundary.

It becomes an adoption blocker for consumers whose correctness depends on that authority.

The migration document already identifies CREBAIN and Haldir as requiring such a profile. Haldir also requires the owner-controlled epoch-22 transition.

Until those requirements are implemented and independently qualified, NCP must not be presented as providing physical safety or command authorization.

---

## 2.5 Bindings and scalability

### 2.5.1 The byte-stream binding is the appropriate v2.0 baseline

**Severity: P2.**

Section 9.1 fits the core semantics unusually well.

- One ordered connection.
- One session.
- Explicit framing.
- Straightforward failure termination.
- No session migration.
- No application-level retransmission over the reliable connection.
- `TCP_NODELAY`.
- Loopback defaults.

Unix sockets and pipe pairs are the natural primary deployment modes.

There are implementation differences worth exposing.

Python supplies TLS configuration in `python/ncp/binding.py:312–338`. Rust's standard byte-stream helpers expose raw streams and sockets in `rust/src/binding.rs:548–599,640–656`, leaving secure wrapping to integration code.

Transport-level timeouts also vary. A process blocked writing a frame or waiting on a pipe does not automatically acquire a useful application-level deadline.

The specification needs a more precise account of timeout scope and the responsibilities of the embedding application.

### 2.5.2 Zenoh imposes a second lifecycle

**Severity: P1.**

The Zenoh binding is architecturally plausible. It maps exchange requests to queries and owner responses to queryable replies. NCP then supplies the missing correlation and duplicate handling.

This creates multiple independently expiring states.

| Mechanism | Reference value |
|---|---:|
| Client receive timeout | 1 second |
| Retransmissions | 3 |
| Zenoh query lifetime | 10 seconds |
| Idle session expiry | 600 seconds |
| Maximum live sessions | 4,096 |
| Pending query queue per worker | 64 |
| Reply queue | 64 |

Sources: `bindings/zenoh/README.md:12–20`, `bindings/zenoh/python/ncp_zenoh/__init__.py:62–72,113–142,234–257`, `bindings/zenoh/rust/src/lib.rs:52–59,139–191`.

A particularly important discrepancy appears in the guidance for long steps.

The README suggests a 30-second client timeout. The underlying query lifetime remains 10 seconds in both implementations.

A 12-second step can therefore outlive its original query even though the application believes it is waiting for 30 seconds. A later retry may recover the retained result. The application may also wait unnecessarily or reach UNKNOWN.

This is a consequence of the configured lifetimes, rather than a measured 12-second campaign result.

Define an absolute operation deadline and derive query lifetime, retry intervals, total retry horizon, and minimum expiry from it.

### 2.5.3 Session expiry changes observable behavior with frame size

**Severity: P2, document explicitly.**

Section 9.2.10 applies the 65,536-byte handshake bound when the owner no longer holds the session.

After expiry:

- A sufficiently small request can receive `session_expired`.
- A larger formerly valid session request can be dropped.

Both should lead the client to UNKNOWN. They differ in response time and observability.

The current fault campaign covers restarts but does not experimentally qualify the full session-expiry scenario. Expiry is covered by binding tests.

Reference: `docs/release/NCP-2.0.0.md`, Zenoh fault-campaign gate.

### 2.5.4 Per-frame bounds are insufficient as capacity limits

**Severity: P1.**

The reference Zenoh server uses session workers and bounded queue counts. These are improvements over unbounded admission.

They remain insufficient as a deployment capacity model.

For retained responses alone:

\[
4096 \times 64\ \mathrm{MiB}=256\ \mathrm{GiB}
\]

At the default 1 MiB bound, the corresponding capacity is 4 GiB.

Neither includes active requests, queued messages, application state, thread resources, transport buffers, or transcript buffering.

Similarly, 64 maximum-size payloads represent 4 GiB of data for one queue if retained in full.

These figures are theoretical capacity envelopes. They are not observed RSS measurements.

Section 3's early length check works naturally on an ordered stream. A message-oriented binding can receive a materialized transport payload before the NCP decoder can enforce the session-specific bound.

The server needs an aggregate byte budget, admission accounting, observable queue pressure, and documented overload behavior.

References: `bindings/zenoh/python/ncp_zenoh/__init__.py:153–205,318–378`, `bindings/zenoh/rust/src/lib.rs:232–239,305–397`.

### 2.5.5 No native shared-memory binding

**Severity: P3.**

The benchmark establishes a reason to consider one. It does not establish a reason to delay the core.

A worthwhile shared-memory design needs to preserve immutable frame identity while defining:

- Buffer ownership.
- Publication and release.
- Lifetime across retained responses.
- Reader access.
- Process failure cleanup.
- The relationship between array references and transcript contents.

A nominal zero-copy interface that subsequently copies every object for hashing, caching, or recording may save little.

Measure first.

---

## 2.6 Streams

**Overall severity: P1. Keep provisional.**

Section 8 is a useful observation algorithm. It is incomplete as a scientific or sensor-stream protocol.

### What the stream algorithm establishes

Given a previously accepted message with sequence number 10:

| Incoming message | Behavior |
|---|---|
| 11 with matching `prev` | Accepted |
| 11 with different `prev` | `broken_chain` |
| 13 | Accepted, two missing messages reported |
| 10 with a different identity | `conflict` |
| 9 | Dropped as `repeat` |

Once a forward gap is accepted, the subscriber has no direct evidence connecting the new message to the last observed message.

The mechanism verifies adjacent continuity where available. It cannot reconstruct missing history.

Rule 8.3 allows bounded subscriber state. The Python SDK defaults to 1,024 streams and forgets least-recently-used entries. A later message of a forgotten stream may be accepted as a fresh join.

The end marker itself can be lost. Silence remains ambiguous without application-level timing requirements.

References: `spec/NCP-2.md:312–329`, `python/ncp/stream.py:99–156`, `rust/src/stream.rs:142–287`.

### What the stream format fails to establish

| Missing or optional property | Consequence |
|---|---|
| Explicit stream type | The contract can contain several stream definitions without identifying the applicable one in each frame. |
| Mandatory body validation | Knowing the contract digest does not establish body compatibility. |
| Capture timestamp | Arrival order cannot establish measurement time. |
| Clock domain | Measurements from different sources cannot be temporally aligned without additional rules. |
| Units and coordinate frames | Semantically incompatible observations can be structurally valid. |
| Publisher announcement | A consumer cannot generically establish which publisher instances belong to a run. |
| Liveness and freshness | A silent publisher and a disconnected publisher can appear identical. |
| Flow control | Slow-consumer behavior depends on the binding and application. |
| Recovery | Lost messages remain lost. |

One qualification matters. Section 11.3 does support stream body schemas, and both SDKs expose contract-level checking helpers. The missing piece is a uniform mapping from a received stream to its schema, followed by systematic consumer enforcement.

Reference: `spec/NCP-2.md` §§8.4–5, 11.3–4, `python/ncp/contract.py:233–302`, `rust/src/contract.rs:565–580`.

### Recommended scope

Leave the generic publisher and subscriber provisional.

Develop a sensor-stream profile only when an actual consumer requires it. That profile should define stream type, publisher identity within a run, sample time, clock domain, units, freshness, loss policy, and whether a late observation is still useful.

The core should never imply that successful hash-chain verification establishes scientific validity.

---

## 2.7 Contracts, schema checking, and compatibility

### 2.7.1 Exact-byte contract identity is operationally expensive

**Severity: P1.**

Section 11 defines the contract identity as SHA-256 over the exact published bytes.

A formatting change, description correction, reordered member, or version-string change produces a new identity.

This has an important advantage. Agreement is deterministic and requires no cross-language semantic canonicalizer.

It also turns editorial changes into deployment events.

The migration plan already recommends keeping prose separate and deploying dual-contract owners before upgrading clients. See `docs/design/NCP-2-MIGRATION.md:181–183`.

Make that the supported publishing workflow.

I would distinguish three concepts in tooling:

1. Exact artifact identity.
2. Human-readable application version.
3. Declared compatibility with another contract.

Preserve exact identity on the wire. Introduce compatibility reports and tests outside the wire protocol.

Do not invent a broad semantic equivalence algorithm.

### 2.7.2 The schema mechanism is an incomplete IDL

**Severity: P1.**

Section 11.1 defines a restricted schema language with a closed vocabulary.

An owner must check a declared request schema before executing application code. A client may check a declared result schema.

That asymmetry creates a practical problem. The owner and client can agree on the contract while the consumer still accepts an application result that violates it.

There is no established code-generation path providing statically typed operations across the supported languages.

The trade-off is especially visible in Rust. Applications pay for runtime JSON inspection and handwritten conversion where an established IDL could produce checked types.

Feature operations introduce another boundary. Section 7.3.12 explicitly exempts enabled profile operations from application contract schemas. Their correctness depends on the profile implementation.

Before freezing the schema system, demonstrate an independent consumer using it and require result-validation diagnostics that preserve the distinction between an invalid result and an operation that failed to execute.

Generated typed adapters belong in tooling. Keep them optional.

---

## 2.8 Lockstep revision 5

**Overall assessment: retain, qualify further, keep provisional.**

Lockstep is the most credible extension in the repository.

It addresses a problem the exchange core deliberately leaves unresolved. A client may need to determine whether its last state transition started before it lost the session.

### What the design gets right

The owner maintains:

\[
C=(T,S,R,E,H)
\]

where:

- \(T\) is the tick.
- \(S\) is the application state digest.
- \(R\) is the request that produced the tick.
- \(E\) is the takeover term.
- \(H\) is the history identity.

An `open` reports the clock. It does not acquire control.

A successful `ncp.lockstep.take` checks the current term, increments it, and establishes the holder by opening identity.

A subsequent step must come from that holder, request the next tick, and answer the expected state digest.

The `take` and step checks serialize through the end of execution.

References: `spec/NCP-2-LOCKSTEP.md` §§3–5, especially rules 5.1–5.7.

This is materially better than coupling authority acquisition to a repeatable `open`.

### Recovery is conditional and useful

After uncertainty, §6.5 requires a fresh session and a successful take.

| Clock returned by the new take | Verdict |
|---|---|
| Requested tick and exact uncertain request identity | The step ran |
| Previous tick, state, preceding request and original history | The step did not run |
| Anything else | UNKNOWN |

The recovery take prevents the old opening from subsequently stepping under its previous ownership.

In the uncontended case, recovery takes two round trips. The term is essential for stable takeover. The recovery predicate intentionally relies on the clock and history facts.

### Remaining limitations

#### 1. Execution means the step started

**P0 for claims.**

Rule 5.5 counts a step as executed once execution begins, even if the application subsequently fails.

A recovered YES can coexist with:

- An unsuccessful computation.
- Partial state mutation.
- An unavailable result.
- An unfinished external effect.

This distinction must appear in every public description of recovery.

#### 2. The state digest is application-defined

**P1.**

Rule 4.2 permits a string of 1–128 characters or null.

A state digest can consequently represent a cryptographically strong commitment, a short label, or no state information at all.

The profile can establish which declared state identifier the client answered. It cannot generically establish the equivalence or completeness of the underlying state.

An application claiming reproducibility must define precisely which state is covered, including random state, pending events, numerical configuration, and any relevant external state.

#### 3. Recovery depends on application persistence

**P1.**

Rule 5.7 correctly requires restoration of tick, state and request from one saved clock corresponding to restored application state.

Preserving the same history identity requires knowledge that no later step started.

That knowledge demands a suitable persistence mechanism. The core offers none.

The profile should provide a reference implementation demonstrating consistent restoration across application checkpoints and operation-start records.

#### 4. One holder does not imply one authorized controller

**P1.**

Several eligible clients can repeatedly take ownership from each other.

Rule 6.2 recommends stopping after three unsuccessful attempts. That limits repeated contention at the client. It provides no general fairness, priority or authority policy.

The holder machine enforces sequencing within one authoritative owner. It does not resolve competing authoritative owner processes.

#### 5. Successful recovery does not restore a lost result

**P1.**

A client can establish that a step ran while still lacking the observation required to compute its next action.

A practical simulator requires at least one of:

- Retrieving a retained step result.
- Reading the current observation independently.
- Reconstructing the observation from checkpointed state.
- Explicitly abandoning the run.

This is an application integration requirement that should be exercised before the profile freezes.

Implementation references: `python/ncp/lockstep.py:96–119,189–296,408–450`, `rust/src/lockstep.rs:302–360,430–482`.

---

## 2.9 Rounds revision 3

**Overall assessment: reject for stable release.**

Rounds is the least mature normative component.

It solves deterministic ordering of a selected set of actions. It leaves most of the distributed membership and recovery problem open.

### 2.9.1 Determinism is conditional on the selected input set

**Severity: P1.**

Rule 5.5 applies accepted requests in member order.

That removes arrival-order nondeterminism from the application of a fixed set of inputs. It does not eliminate timing-dependent selection of that set.

A late request may participate in one run and be excluded in another.

Wall-clock scheduling, garbage collection, resource pressure, transport delays and process startup can therefore alter the experimental population.

The profile acknowledges this in §7. Its scientific consequences deserve considerably more emphasis.

For multi-agent RL, permanent exclusion can change the transition distribution, reward structure, and effective learning task.

### 2.9.2 Permanent exclusion is too strong as a universal policy

**Severity: P1.**

Rule 5.4 excludes a member from every later round after one missed deadline.

Rule 5.8 stops future round operations after an application failure.

Rule 5.9 starts a fresh history after owner restart.

These are coherent fail-stop choices for a tightly controlled experiment. They are unsuitable defaults for a general multi-agent runtime.

A subsequent revision should distinguish:

- A strict experiment that aborts on a missing member.
- A run that continues with an explicit missing-action policy.
- A bounded suspension and rejoin policy.
- A deliberately changing membership set.

Each policy changes the scientific experiment. Its selection must be recorded.

### 2.9.3 The record has quadratic communication cost

**Severity: P1.**

Rule 5.5 places a 32-byte request identity for every participating member in every successful member response.

With \(n\) participants:

\[
\text{identity bytes per round}=32n^2
\]

| Agents | Per-agent identity array | Aggregate identity bytes |
|---:|---:|---:|
| 64 | 2 KiB | 128 KiB |
| 256 | 8 KiB | 2 MiB |
| 1,024 | 32 KiB | 32 MiB |
| 2,048 | 64 KiB | 128 MiB |
| 10,000 | 312.5 KiB | 3.2 GB |

These figures exclude names, missing-member lists, application results, JSON metadata, framing, and retransmission.

At 2,048 participants, the identity array alone exhausts the minimum negotiated session bound.

At 1,024 participants and 100 rounds per second, the identity arrays alone cost approximately 3.36 GB/s.

The profile should define one canonical round record and an identity for it. A member can receive its own inclusion evidence and retrieve the full record when necessary.

A Merkle representation is one possible optimization. It is premature until the intended verification and record-retention model is defined.

### 2.9.4 Successful application does not guarantee delivery of the round record

**Severity: P0 if rounds freezes. Reproduced.**

I ran the Python rounds implementation with two sessions.

- Member A negotiated 65,536 bytes.
- Member B negotiated 1,048,576 bytes.
- The world applied a round returning identical 66,000-character results to both members.

The observed outcomes were:

| Client | Result |
|---|---|
| A | `ended/result_too_large`, executed YES |
| B | `ok`, record names both A and B |
| World | Round 1 closed successfully |

The core's size rule is working as specified.

The profile's agreement claim is too broad. Rules 5.5–6 and §7 state that every member receives the same record. That cannot hold unconditionally in the presence of the core's response bound and transport loss.

The profile needs a precise agreement property among delivered records, a result-size policy, and recovery of applied membership evidence after a missing response.

References: `spec/NCP-2-ROUNDS.md:55–86`, `spec/NCP-2.md:237–240`, `python/ncp/rounds.py:241–269`, `python/ncp/owner.py:378–389`.

### 2.9.5 Closing a session can leave the round member bound

**Severity: P0 if rounds or their Zenoh integration freezes. Reproduced in an in-memory binding harness.**

I exercised the real Python client, rounds handler, Zenoh server query processing, and session worker using an in-memory query transport.

The sequence was:

```text
Session A opens
Member a participates in round 1 successfully
Session A closes successfully
Session B opens
Member a requests round 2
```

The final request received:

```text
declined/conflict
ncp.reason = ncp.rounds.bound
```

The old worker's owner reported that it was closed and ended. The rounds handler still associated the member with that session.

Rule 5.7 requires the member binding to disappear when its session ends.

The server retains worker state to support repeated terminal requests. Application cleanup occurs later when the worker is forgotten or the server stops.

The correct design separates the retained terminal response from the live application's membership and resource ownership.

References:

- `spec/NCP-2-ROUNDS.md:66`
- `python/ncp/rounds.py:182–195,227–231,283–290`
- `python/ncp/owner.py:618–632`
- `bindings/zenoh/python/ncp_zenoh/__init__.py:176–205,284–299,380–418`

This was an SDK lifecycle test. It did not involve a live Zenoh router, TLS connection or real network.

### 2.9.6 The client performs minimal record validation

**Severity: P1.**

Section 6 requires the member to find itself in the record and verify its request identity.

That protects one narrow but important fact.

The general interface does not establish all of the following:

- The expected round number.
- The authoritative roster.
- Unique members.
- Correct ordering under that roster.
- Consistency of applied and missing sets.
- The previous round's identity.
- Agreement with the records received by other members.

The Python implementation is in `python/ncp/rounds.py:319–342`.

The profile's planned revision 4 already recognizes the need for join recovery, chained identities, and a revised miss rule. Implement and model-check that revision before production adoption.

---

## 2.10 Profile composition

**Severity: P1.**

The extension architecture provides reserved names, feature negotiation, revision selection, machine-readable reasons, and profile-owned operations.

These are useful building blocks.

It lacks a defined state machine for composing multiple profiles around one application.

Consider an application that needs rounds, lockstep, checkpointing and authority simultaneously.

Which component:

- Validates first?
- Acquires ownership?
- Reserves a member?
- Decides whether the operation can mutate state?
- Releases a reservation after a later validation failure?
- Updates the application clock after an exception?
- Performs cleanup when a session ends?

The Python handler contract explicitly says `validate(request)` must not change any state.

The rounds implementation performs membership and round reservation work during validation. Its design depends on coordination between validation and execution. Lockstep requires serialization across the same boundary.

That can work with carefully constructed individual wrappers. It creates a fragile general composition interface.

References: `python/ncp/owner.py:139–151`, `python/ncp/rounds.py:142–195`, `python/ncp/lockstep.py:189–296`, `docs/design/NCP-2-MIGRATION.md:292–299`.

### Recommended architecture

Define a single owner-controlled execution lifecycle:

```text
Decode and establish session
             ↓
Check operation and application schema
             ↓
Check all applicable profile preconditions
             ↓
Reserve required ownership or membership
             ↓
Execute the application
             ↓
Finalize application and profile state
             ↓
Construct and retain the response
             ↓
Release transient resources
```

The protocol must specify abort and failure behavior between these stages.

A reusable holder primitive could support exclusive control. I would avoid forcing rounds membership, authority leases and lockstep ownership into one identical machine. Their cardinality, failure, and renewal requirements differ.

Share proven primitives where the invariants actually coincide.

---

# 3. Formal verification and evidence boundary

## 3.1 What the 22 Lean claims establish

The formal work is valuable because its unbounded symbolic reasoning covers more than ordinary example-based testing.

The claims are explicitly stated in `formal/Statements.lean:22–224`.

| Group | Claims | Count |
|---|---|---:|
| Admission and order | `AtMostOnce`, `InOrder`, `Acknowledged`, `NothingAfterEnd`, `NothingAfterStop` | 5 |
| Rejection and response behavior | `RejectedChangesNothing`, `RejectionMeansNotAdmitted`, `StaleMayHaveExecuted`, `RetransmissionIdentical`, `OkIsOwnExecution` | 5 |
| Identity and history | `Commitment`, `OpeningsDisjoint`, `HistoryFromInputs` | 3 |
| Final negative decisions | `DeclinedIsFinal`, `ShutdownIsFinal`, `ShutdownIsFinalAcrossRestarts`, `DeclinedIsFinalAcrossRestarts` | 4 |
| Progress | `FaultFreeProgress` | 1 |
| Client verdicts | `UnknownIsLast`, `RejectedOnlyForOpen`, `ClientTruthful`, `ClientTruthfulAcrossRestarts` | 4 |
| **Total** | | **22** |

The proofs use the usual permitted Lean axioms, `propext`, `Classical.choice`, and `Quot.sound`. The gate separately replays compiled proofs with `leanchecker --fresh`.

The replay uses the same kernel. It supplies additional checking against elaboration and build issues, with no independent proof kernel.

The cross-restart claims are particularly relevant. They reason about separate runs with disjoint opening nonces and collision assumptions over the involved frames.

### The assumptions carry real engineering obligations

| Assumption | Formal dependence | Deployment obligation |
|---|---|---|
| A1 | Changed frames are detected | Correct frame verification or a sufficiently strong transport guarantee |
| A2 | Accepted responses originate from an admitted endpoint | Enforced endpoint trust |
| A3 | No relevant identity collision | Suitable digest and correct implementation |
| A4 | No opening nonce reuse | Fresh opening lifecycle and correct restoration behavior |

The Lean model does not prove that the deployed system satisfies these assumptions.

---

## 3.2 The word “executed” is weaker in the model than most readers will infer

**Severity: P0 for public claims.**

`formal/NCP2/Model.lean:131–132` defines:

```lean
def Executed (x : Exchange) : Prop :=
  x.response.outcome ≠ .declined
```

The history consists of admitted exchanges.

Execution in this abstraction is inferred from response classification. An application behavior supplies the result, failure, or oversized-result classification.

The model has no independent representation of:

- The application's physical or scientific state transition.
- A completed database transaction.
- An operation partially applied before an exception.
- An observable external effect.
- A durable effect surviving a power loss.

The models can establish consistency of the protocol's abstract execution history.

The application must establish that its implementation refines that abstraction.

This distinction is especially important for `owner_failure` and lockstep steps that count as executed from the moment they start.

---

## 3.3 The progress theorem deserves strengthening

**Severity: P1.**

`FaultFreeProgress` in `formal/Statements.lean:146–168` assumes an accepted opening, known operations, valid bodies, and successful application result behaviors.

Its conclusion projects the owner history onto pairs of operation name and body.

That establishes a particular history shape. It does not directly state successful result delivery to the real client or the contents of those results.

The mutation suite reports that declining every call breaks the progress proof. That is useful evidence about the current proof and model.

The repository itself correctly notes that a broken proof under mutation does not establish that the theorem is false for that mutant.

Strengthen the theorem to state, explicitly:

- The expected successful outcome for each application call.
- Correspondence between returned values and the specified application result.
- Successful client completion under a defined fair, fault-free delivery schedule.

A proof of the complete abstract request-response composition would be more compelling than another collection of local owner invariants.

---

## 3.4 What the exhaustive models actually cover

| Evidence | Extent | Principal exclusions |
|---|---:|---|
| Core Python state-machine exploration | 5,150,954 states, up to 2 faults | Four calls, five scripts, one session per owner, no clocks |
| Lockstep gate | 565,424 worlds, 1 fault | Bounded client and owner behavior |
| Lockstep advisory run | 13,621,815 worlds, 2 faults | Same fundamental abstraction |
| Lean mutation test | 12 injected defects | Selected model changes |
| Core model mutation test | 13 known defects | Selected SDK behavior |
| Lockstep mutation test | 17 known defects | Selected profile defects |
| Random owner oracle | 20,000 traces | Generated input vocabulary and owner behavior |
| Differential frame testing | 200,000 cases in the full gate | Sampled implementation agreement |

Sources: `model/README.md` §§`simulate.py`, `lockstep.py`, `conformance.py`, `formal/README.md`, `scripts/check_ncp2.sh`.

The core model checks the real Python client and owner transitions, which is an important strength. The lockstep model exercises real components and the verdict logic.

However, the lockstep model excludes important cases including application failure during a step, oversized results, a stopping owner, readers and fully concurrent multiple stepping clients.

The full formal boundary excludes:

- Frame parsing and JSON interpretation.
- Binary-array layout validation.
- Real cryptographic implementations.
- TLS or transport identity establishment.
- OS and runtime I/O behavior.
- Rust implementation refinement.
- Transcript verification.
- Stream semantics.
- Rounds.
- Real-time scheduling.
- Full concurrent owner and application behavior.
- Client crash recovery.
- Persistent application effects.
- Physical or network hardware behavior.

**The supported conclusion is that NCP has a formally analyzed exchange state machine under explicit assumptions.**

The claim that the protocol implementation is formally verified would be materially misleading.

---

## 3.5 The oracle has a demonstrated coverage gap

**Severity: P0 for conformance readiness.**

I reran the two-owner random comparison using the available Rust release example.

```text
conformance: 20000 traces, 160584 requests;
the Python owner and model_owner answer like the Python owner;
no request executed twice;
21 outcomes and codes reached
```

The independently selected opening cases described in §2.2.4 still produced different results.

That is a direct demonstration of the difference between covering every response code and covering the conditions under which an implementation selects it.

The rules check also passed:

```text
rules: revision 7; 22 codes, 4 local codes,
14 limits, and 13 reasons of profiles agree
```

The requirements check reported:

```text
96 requirements of spec/NCP-2.md and 44 of its 2 profiles,
463 references to checks, 5 untested with a reason
```

The cached Lean executable in this checkout predates the current oracle command format and rejected `reset`. The sandbox rejected my requested temporary rebuild. I therefore did not independently rerun the three-way Lean comparison or the proof build.

The December release record documents a successful full local gate. My two-owner rerun is separate evidence.

### What is needed

1. Grammar-directed generation of valid and invalid messages.
2. Systematic boundary and cross-field validation cases.
3. Stateful testing across owner and client implementations.
4. An independently authored decoder, client, owner, and transcript verifier.
5. A conformance definition that covers binding and profile behavior before those components freeze.

Section 14 currently recognizes that bindings and profiles have no vectors.

A passing implementation of the current conformance corpus can still disagree with another passing implementation about the protocol.

---

## 3.6 The single-author problem

**Severity: P0 for a public interoperability freeze.**

Two programming languages do not establish two independent interpretations.

The specification, SDKs, vector generator, Lean abstraction, model generator, benchmark methodology, and expected results share substantial authorship and design lineage.

That creates common-mode errors.

The strongest practical test of the specification is an engineer who receives only:

- The normative specification.
- The machine-readable rules.
- Published contract examples.
- Public conformance vectors.

That engineer implements the wire, owner, client and verifier without inspecting either SDK's source.

Every clarification they need is evidence of underspecification. Every disagreement deserves classification before the freeze.

The release record explicitly marks another-author implementation and external review **NOT RUN**.

---

# 4. Empirical evidence and adoption risks

## 4.1 The fault campaign establishes safety more strongly than availability

The November speed-change campaigns at `47a61a4` covered:

| Campaign | Trials | Reported wrong results |
|---|---:|---:|
| Protocol 8, Unix sockets and TCP | 4,560 | 0 |
| Protocol 9, Zenoh | 960 | 0 |
| **Total** | **5,520** | **0** |

That is meaningful evidence.

The details matter more than the headline.

In protocol 8, random owner termination produced:

| Owner | Completed | Ended early |
|---|---:|---:|
| Python | 41/240 | 199/240 |
| Rust | 209/240 | 31/240 |

In protocol 9:

- All 840 network-only fault trials completed.
- All 60 permanent owner termination trials ended early.
- Six of 60 restarted-owner sessions completed.
- Forty-four steps returned `session_expired` and possibly executed.

Source: `benchmarks/fault-campaign/README.md:342–399`.

These results are consistent with a protocol that protects truthfulness during failures.

They provide considerably less evidence of useful recovery.

Randomly timed termination also interacts with implementation speed. A faster implementation has a different probability of reaching a particular application phase before termination. The Rust and Python completion percentages cannot be interpreted as comparable measures of fault resilience without phase-controlled experiments.

The Zenoh campaign used a Python client, both owner languages, one host and the loopback interface. It did not exercise a routed deployment or the full session-expiry scenario.

**Severity: P1.**

---

## 4.2 The NEST campaign is the most persuasive application evidence

Content protocol 4 at `47a61a4` covered:

- 216 trials.
- Eight networks.
- Seven NEST neuron models.
- 66,165,804 spikes.
- 172,713,600 membrane-potential samples.
- Bit-for-bit agreement of the compared numerical values across both host implementations.

Source: `benchmarks/nest-campaign/README.md:111–152`.

This demonstrates that the tested coupling preserves the reference numerical content.

It does not establish identical ordering wherever the comparison uses multisets. It also does not establish stochastic reproducibility, distributed simulation-time correctness, or scientific validity beyond the evaluated workloads.

### Timing evidence has an important revision mismatch

The timing campaign ran at `ac8fbf9` before revision 3.

For the relevant 1 ms interval configuration, reported exchange overhead was:

| Host | NCP 1.0.1 | NCP 2 |
|---|---:|---:|
| Rust | 228–248 µs | 23–32 µs |
| Python | 492–524 µs | 50–61 µs |

The 774-run campaign also contained failed hypotheses.

- G1 passed 11 of 12 comparisons.
- G3 failed. At 10,000 neurons and a 5 ms interval, the three wall-time costs were 0.152, 0.200 and 0.549 ms, above the 0.15 ms target.
- Internal protocol overhead for that configuration was 116–120 µs.

The distinction between protocol overhead and the simulator's changed execution time is scientifically important.

Source: `benchmarks/nest-campaign/README.md:197–220`.

The MUSIC comparison observed that only \(n/T\) channels had exact spike trains with \(T\) NEST threads in the tested integration. That is evidence about the particular NEST 3.10.0, MUSIC 1.2.1 and Open MPI 5.0.10 build. It should not be generalized into a universal MUSIC correctness claim.

### Multi-agent evidence is also historical

At `648f7a9`, before revision 3:

- A Rust controller using `call_all` across 256 owners completed in 0.92 ms.
- The Python controller took 2.8 ms.
- Python rounds with 64 agents took 2.6 ms.
- The measured rounds overhead at 256 members was 2.26 times arrival-order processing.

Source: `benchmarks/multi-agent/README.md:13–14,40–53`.

These results motivate further work. They do not qualify revision 7 or the current rounds lifecycle.

---

## 4.3 Python has a persistent performance regression

**Severity: P1.**

The alternating speed bisection is more informative than the original comparison because it isolates revisions under closer experimental conditions.

| SDK state | Rust small call | Python small call |
|---|---:|---:|
| Revision 2 | 9.0 µs | 37.1 µs |
| Revision 7 before speed changes | 9.8 µs | 60.0 µs |
| Revision 7 after speed changes | 9.8 µs | 53.6 µs |

Source: `docs/NCP-2-STATUS.md:105–231`, `benchmarks/comparison/speed-by-revision/README.md`.

Python retains approximately **44.5% overhead relative to revision 2**.

Revision 3 accounts for most of the regression. The additional validation and explicit state transitions have genuine correctness value. Removing them indiscriminately would undermine the project.

The next optimization targets should be allocation count, repeated state copying, parsing, observer construction, and object representation.

Every optimization must preserve the tested transition functions and pass the differential checks. In particular, avoid introducing a separate fast path with subtly different validation semantics.

---

## 4.4 The December release evidence supersedes the November status document

**Severity: P0 for an evidence-based freeze.**

`docs/NCP-2-STATUS.md` is dated 19 November and explicitly defers to the release record.

`docs/release/NCP-2.0.0.md` records another rebuild on 14 December following SDK hardening, expanded Lean claims, and Rust dependency updates.

The current evidence should therefore be summarized as follows.

| Gate | Actual recorded status |
|---|---|
| Local NCP 2 gate | PASS |
| Local Zenoh gate | PASS |
| Local dependency policy | PASS |
| Reproducible candidate artifacts | PASS, five artifacts built twice |
| Comparison benchmark after December SDK changes | **NOT RUN** |
| Socket fault campaign after December SDK changes | **NOT RUN** |
| Zenoh fault campaign after December SDK changes | **NOT RUN** |
| NEST content campaign after December SDK changes | **NOT RUN** |
| NEST timing with revision 7 | **NOT RUN** |
| Multi-agent timing with revision 7 | **NOT RUN** |
| NCP-over-Zenoh performance benchmark | **NOT RUN** |
| Rounds model check | **NOT RUN** |
| Independent implementation | **NOT RUN** |
| External review | **NOT RUN** |
| Published-file signatures, SBOM, provenance | **NOT RUN** |
| Tag-specific hosted CI evidence | Pending |
| Freeze scope | **OPEN** |

There is no basis for treating historical benchmark passes as qualification of all December implementation changes.

The release record is commendably explicit about these omissions. The headline documentation needs the same precision.

---

## 4.5 Ecosystem and migration debt

**Severity: P1.**

The current implementation strategy supports Python and Rust on Linux and macOS.

That is adequate for the initial experiment.

It is a serious limitation for:

- C++ simulator integration.
- Existing NEST extensions.
- Robotics and embedded applications.
- Browser-based monitors written in TypeScript.
- Go-based orchestration services.
- Existing enterprise RPC infrastructure.
- Windows-based laboratory software.

The lack of Windows evidence is explicitly acknowledged in the release document.

The Rust dependency graph also illustrates the importance of keeping the optional binding separate. The December release record lists 29 resolved packages for the core dependency set and 312 for the Zenoh binding.

The standard-library-only Python core is a concrete deployment advantage.

### NCP 1 has not disappeared

The migration record documents:

| Consumer | Last documented NCP 2 adoption | Remaining issue |
|---|---|---|
| CREBAIN | Simulation and NEST controller | Main application and other integration surfaces remain on older families |
| Prisoma | Loop capture | Observer and bridge migration |
| Galadriel | Local adapter | Remote integration and CLI |
| Haldir | None in the recorded table | Authority and owner-controlled lineage transition |
| Engram | None in the recorded table | Existing NCP 1 integration |

Source: `docs/design/NCP-2-MIGRATION.md:136–148`.

These are documented historical migration states. I did not independently inspect the current external consumer repositories.

There is also a release-policy ambiguity between migration §5, which describes retirement of NCP 1 in the release sequence, and the December release document, which explicitly leaves consumer migration outside this release.

Resolve that ambiguity.

My recommendation is to permit publication of a qualified NCP 2 exchange library independently of complete ecosystem migration. Keep the NCP 1 retirement gate separate.

Do not require every future application feature before establishing a stable exchange core.

---

# 5. Severity-ranked action plan

## P0 — Resolve or explicitly exclude before freezing

| ID | Finding | Required action | Acceptance criterion |
|---|---|---|---|
| P0-01 | Overbroad execution claims | Specify opening-scoped, positive-sequence at-most-once semantics and distinguish logical effects | Every current normative and promotional claim matches the actual theorem |
| P0-02 | Repeatable `open` permits insufficiently constrained application behavior | Require repeat-safe session establishment without irreversible application effects | Opening lifecycle tests and normative wording agree |
| P0-03 | Python/Rust opening disagreement | Resolve null, signed integer and validation-precedence behavior | Shared vectors pass both owners |
| P0-04 | Incomplete negotiated-contract validation | Require agreement on application, contract, and enabled features | Negative client vectors reject contradictory negotiation |
| P0-05 | Transcript opening ambiguity | Specify opening segmentation or explicit opening identities in the record | Multiple legitimate openings verify correctly |
| P0-06 | Transcript validity and completeness errors | Check terminal lifecycle and account for every relevant request | Reproduced incomplete and invalid histories cannot report complete validity |
| P0-07 | Conformance monoculture | Obtain an independently authored client, owner, decoder and verifier | Cross-implementation matrix passes without reference-source dependence |
| P0-08 | Candidate evidence predates SDK changes | Repeat the applicable campaigns, speed bisection and complete gates | Evidence names immutable tested commits and artifacts |
| P0-09 | Full specification freeze conflicts with provisional scope | Define stable and provisional sections explicitly | Release record, specification status and SDK documentation agree |
| P0-10 | Rounds lifecycle and agreement failures | Fix and qualify them, or exclude rounds from stable conformance | Passing lifecycle, heterogeneous-bound, lost-result and recovery tests |
| P0-11 | Authority and physical-effect claims exceed the core | State the trust and application-effect boundary in release documentation | No implied authority, physical safety or external completion guarantee |

P0-10 can be resolved for the exchange release by keeping rounds provisional. P0-11 does not require adding authority machinery to the core.

The P0 list is primarily about making existing promises precise and executable.

---

## P1 — High-return architectural work

| ID | Finding | Recommended action |
|---|---|---|
| P1-01 | No semantically equivalent competitive baseline | Build a minimal stateful gRPC or ZeroMQ implementation with equivalent retry and evidence behavior |
| P1-02 | Incomplete transcript evidence model | Separate integrity, validity, completeness, profile verification and provenance |
| P1-03 | Zenoh timeout mismatch | Use one defined operation deadline and derived transport lifetimes |
| P1-04 | Resource bounds count messages and sessions | Introduce aggregate memory and admission budgets |
| P1-05 | No uniform profile composition | Specify preparation, reservation, execution, finalization and abort semantics |
| P1-06 | Lockstep recovery lacks persistence demonstration | Exercise atomic checkpoint restoration and uncertain-step recovery in a real consumer |
| P1-07 | Rounds membership and recovery | Implement revision 4, including lost-response recovery and explicit miss policy |
| P1-08 | Quadratic rounds records | Separate common record retention from per-member evidence |
| P1-09 | Streams lack meaningful consumer semantics | Develop a consumer-driven sensor profile and enforce type selection |
| P1-10 | Contract upgrades are operationally brittle | Provide deterministic publishing and compatibility-reporting tools |
| P1-11 | Schema results remain optional | Supply checked result adapters and independent consumer validation |
| P1-12 | Formal application and progress boundary | Strengthen progress and document implementation refinement obligations |
| P1-13 | Python latency regression | Reduce allocation and serialization overhead without divergent behavior |
| P1-14 | Missing application diversity | Demonstrate two independently developed non-migration consumers |
| P1-15 | Incomplete timing and scalability evidence | Run revision-matched NEST, multi-agent, routed Zenoh and resource campaigns |
| P1-16 | Stale design and benchmark claims | Reconcile all current summaries against the latest release evidence |
| P1-17 | Trust configuration depends on convention | Document principal propagation, trust domains and key lifecycle |
| P1-18 | Missing long-operation lifecycle | Define an application-level asynchronous job model with observable completion |

---

## P2 — Accept and document

These are reasonable trade-offs for the proposed stable core.

| Finding | Decision |
|---|---|
| One outstanding request | Retain |
| One retained response | Retain |
| Exact-byte frame identity | Retain |
| No canonical JSON | Retain |
| SHA-256 cost | Retain |
| Restricted JSON integer range | Retain with standard numerical conventions |
| 64 MiB maximum frame | Retain |
| No transparent owner recovery | Retain explicit UNKNOWN |
| No automatic logical-operation retry | Retain |
| One connection per byte-stream session | Retain |
| No global simulation clock | Leave to applications and profiles |
| No distributed transaction | Leave outside the protocol |
| Size-dependent response behavior after session expiry | Document |
| Application-defined state semantics | Require documentation before making reproducibility claims |

Changing these properties to satisfy every adjacent market would recreate much of NCP 1's complexity.

---

## P3 — Post-v2.0 roadmap

Only advance these items when a real workload justifies their cost.

1. Shared-memory binding with interoperable buffer ownership.
2. Content-addressed bulk-object references.
3. Independently signed experiment manifests.
4. An application authority profile.
5. A reusable, formally characterized fencing primitive.
6. Optional independent request slots.
7. Typed contract-code generation.
8. C and C++ adapters.
9. TypeScript and Go support based on consumer demand.
10. Explicit world-state branching and restore lineage.
11. Durable logical-operation receipts for applications that require them.
12. FMI, HELICS, ROS 2 and other ecosystem adapters.

Avoid making these dependencies of an otherwise stable local exchange implementation.

---

# 6. Recommended freeze scope

The first line of the present specification says that `v2.0.0` freezes the text and that errata cannot change behavior.

That is incompatible with the December release record's unresolved scope decision.

Do not tag the current wording.

## 6.1 Freeze the corrected exchange core

| Specification surface | Recommendation |
|---|---|
| §§1–2, scope and terms | Freeze after correcting guarantee language |
| §§3–5, frame, JSON and arrays | Freeze |
| §§6.1–6.2, exchange messages | Freeze after validation clarification |
| §7, exchange | Freeze after P0 corrections |
| §9.1 rules 1–9, byte-stream exchange | Freeze |
| §10, transcripts | Freeze only after opening and completeness corrections |
| §11, contract identity | Freeze the identity and operation-description fundamentals |
| §12, limits | Freeze |
| §13.2, authentication-code placement and identity calculation | Freeze the wire behavior after confirming conformance |
| §14, conformance | Freeze a specifically enumerated core conformance class |
| §15, reserved names | Freeze |
| §17, extension negotiation rules | Freeze the general revision-selection mechanism |

A stable core implementation should be able to claim NCP 2 exchange conformance without implementing streams, Zenoh, lockstep or rounds.

## 6.2 Keep explicitly provisional

| Surface | Why |
|---|---|
| §6.3 and §8 streams | Missing application semantics and consumer evidence |
| §9.1.10 stream carriage | Depends on provisional stream behavior |
| §9.2 Zenoh | Resource, lifecycle, evidence and performance gaps |
| §11.1 schemas | No demonstrated independent consumer or mature typed tooling |
| Deployment key and TLS guidance | Principal and operational lifecycle remain incomplete |
| Lockstep revision 5 | Strong abstraction with incomplete persistence and consumer evidence |
| Rounds revision 3 | Unresolved membership, lifecycle, scalability and recovery problems |
| Profile composition | No stable execution lifecycle |
| Physical authority | Separate future qualification boundary |

Each provisional component needs its own revision, compatibility statement, promotion criteria, and unmistakable SDK documentation.

The migration plan already recommends substantially this partition. See `docs/design/NCP-2-MIGRATION.md:233–243,286–299`.

I would additionally condition transcript stability on correcting the issues reproduced in this review.

## 6.3 Release sequence

**Step 1 — Produce a corrected candidate.**  
Resolve the normative disagreements, generate the missing vectors, correct both SDKs, update the applicable Lean statements and model checks, and repair the transcript verifier.

**Step 2 — Establish independent interoperability.**  
Obtain another implementation without reference-source dependence. Feed every ambiguity back into the specification.

**Step 3 — Run revision-matched evidence.**  
Execute the complete core and binding gates, advisory gate, release build, competitive comparison, speed bisection, fault campaigns and NEST content validation applicable to the release claims.

**Step 4 — Freeze only the demonstrated surface.**  
Publish a stable exchange conformance class and independently version provisional extensions.

**Step 5 — Promote extensions individually.**  
Require a consumer, interoperable implementation, failure evidence, performance characterization, and explicit compatibility contract for each promotion.

The owner retains control of tagging, publication and release decisions.

---

# 7. What a skeptical systems reviewer would demand

The current repository has more evidence than many experimental protocols. It still lacks the experiments that answer its most important adoption questions.

I would require the following figures in a serious systems paper or adoption report.

## Figure 1 — Cost of equivalent semantics

Compare:

- Raw transport.
- Raw transport plus integrity checking.
- Raw transport plus retained replies and deduplication.
- Raw transport plus the complete NCP-equivalent client verdict machine.
- Raw transport plus equivalent recording.
- NCP with the same features enabled.

Run on gRPC, ZeroMQ or a simple socket implementation.

Report lines of application integration code, implementation complexity, median, p99, p99.9, CPU time, allocation count and memory traffic.

**Question answered:** What does adopting NCP actually save or cost compared with the credible 200-line alternative?

## Figure 2 — Execution certainty as a function of failure position

Use independently observable application transitions. Record failure outcomes according to defined stages of operation processing.

For each stage, report:

- Correct YES.
- Correct NO.
- UNKNOWN.
- Incorrect YES or NO.
- Lost result despite known execution.
- Successful profile recovery.
- Time to usable recovery.

Separate requested operation, started execution, completed state transition and durable effect.

**Question answered:** How much operational uncertainty does NCP remove?

## Figure 3 — Throughput and tail latency under realistic concurrency

Vary active sessions from 1 through the intended deployment limit.

Measure mixed small and large payloads, fast and slow applications, and different numbers of concurrent owners.

Report:

- Throughput.
- Median, p95, p99 and p99.9.
- RSS and peak allocated bytes.
- Worker count.
- Queue occupancy.
- CPU consumption.
- Session admission and rejection.
- Time to recover capacity.

**Question answered:** Where does the reference implementation saturate?

## Figure 4 — Network and binding sensitivity

Run Linux x86-64, Linux ARM64 and macOS ARM64, using multiple physical machines where relevant.

Compare pipes, Unix sockets, TCP, mutually authenticated TCP, native Zenoh and NCP-over-Zenoh.

Include controlled variation in delay, ordinary network loss, reordering and owner lifecycle behavior.

Measure complete-session success, UNKNOWN rates, retry count, bandwidth and tail latency.

**Question answered:** Is the transport independence observable beyond localhost?

## Figure 5 — End-to-end numerical reproducibility

Repeat the NEST content and timing campaigns with the actual candidate, including deterministic and stochastic workloads.

Distinguish:

- Exact transferred bytes.
- Equality of ordered event sequences.
- Equality of event multisets.
- Numerical tolerance where justified.
- Application state identity.
- Reproducibility after checkpoint recovery.
- End-to-end simulated-time overhead.

Publish relevant negative results.

**Question answered:** What scientific property does successful coupling preserve?

## Figure 6 — Rounds scaling and population stability

Measure 16, 64, 256, 1,024 and larger populations where feasible.

Report total bytes per round, record overhead, completion latency, deadline misses, exclusions, fairness, and resulting differences in application trajectories.

Compare full replicated records against a shared-record design.

**Question answered:** Does rounds remain scientifically and operationally useful at the claimed agent count?

## Figure 7 — Verifier acceptance matrix

Include independently constructed histories covering:

- Legitimate repeated requests.
- Multiple accepted openings.
- Expiry and restart.
- Missing and truncated records.
- Terminal responses.
- Failed sends.
- Invalid client continuations.
- Mixed sessions.
- Profiles and incomplete histories.

Report acceptance and rejection by each verifier separately for integrity, validity, and completeness.

**Question answered:** Can an independent reviewer trust what the evidence tool reports?

## Figure 8 — Independent implementation and integration cost

Have an external team implement the frozen protocol from the public specification.

Measure:

- Time to first interoperable exchange.
- Clarifications required.
- Number of normative ambiguities.
- Cross-language agreement.
- Conformance defects discovered.
- Application code required to adopt the alternative protocol and NCP.
- Maintenance effort after a contract upgrade.

**Question answered:** Is NCP genuinely easier to adopt than implementing equivalent behavior within existing infrastructure?

---

# 8. Final decision

## As a systems program committee reviewer

**Weak reject.**

The current work combines established mechanisms competently and has substantial implementation and evaluation effort behind it.

The research case remains incomplete because:

- The novelty relative to bounded replay caches and established RPC recovery work is insufficiently isolated.
- The competing minimal equivalent implementation is absent.
- The formal abstraction stops before several of the system's strongest advertised properties.
- The most important evidence is dominated by one hardware platform and one engineering lineage.
- Several normative components lack meaningful consumer qualification.

A stronger paper would concentrate on **the minimum state required to provide truthful execution knowledge for sequential scientific RPC under crash and message faults**, and evaluate that contribution against equivalent implementations.

That could become a defensible systems contribution.

## As a principal architect

**Adopt the corrected exchange core for controlled simulator coupling. Decline the full platform commitment.**

I would approve continued development of:

- The framing and numerical attachment format.
- The one-slot exchange protocol.
- The explicit execution-verdict machine.
- Corrected transcript verification.
- The lockstep recovery profile as an experimental extension.
- The independent conformance and formal verification infrastructure.

I would decline a stable commitment to rounds, streams, generalized authority, or the complete Zenoh deployment surface at revision 7.

## As the person deciding whether to freeze v2.0

**Do not freeze revision 7 as written.**

Issue another candidate that resolves the observed protocol disagreements and transcript failures. Obtain an independent implementation. Repeat the evidence against the actual candidate. Freeze the smallest coherent surface that has earned stability.

NCP 2 justifies its existence if it makes stateful scientific applications substantially easier to reason about after failures.

Its strongest asset is the precision with which it distinguishes what happened, what did not happen, and what cannot be known.

Every extension that weakens that precision is a liability.