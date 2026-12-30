# Known limitations of NCP 2

NCP 2 is a release candidate (revision 8 of [`spec/NCP-2.md`](spec/NCP-2.md),
packages `2.0.0rc8` in Python and `2.0.0-rc.8` in Rust). It is not tagged, not
published, and not certified for production use. None of the items below may be
hidden by a version bump, optimistic default, model review, or local-only test.

## Formal and empirical scope

- **Model scope.** The [48 protocol claims and six projection results](formal/README.md) concern Lean 4 models.
  The [20 operational claims](formal/COVERAGE.md) address selected concurrency, recovery, recording and scheduling decisions. They use only `propext`, `Classical.choice`, and `Quot.sound`
  among axioms. The fresh checker replays `AllProofs`. Each of 51 selected model
  changes affects its target proof. Rule 5.7 still requires evidence before retaining
  a history after restart. `ClientTruthfulAcrossRestarts` assumes separate openings
  and valid origins and identities across runs; it does not show that an SDK,
  storage device, or operator enforces those assumptions. See
  [the evidence review](docs/NCP-2-EVIDENCE.md).
- **Finite execution checks.** The [bounded searches](model/README.md) check Python
  core (5,150,954 states), Lockstep (565,424 with one fault or 13,621,815 with two),
  and Rounds (1,862). The compiled Rust search covers 35,947 core states with up to
  three faults. Separate Rust checks cover eight Lockstep assertions and eight Rounds
  examples.
- **Recorded content.** At `c07127c` each of two hosts matched 33,082,902 reference
  spikes and 86,356,800 voltage samples in 216 trials. In 5,071,542 reference spikes
  the offset bits differed from positive zero. The test compared whole runs with
  multiplicities; it did not check which reply carried each event. Separate
  per-reply checks ran in [content protocol 6](benchmarks/nest-campaign/step-replay/README.md)
  across 576 trials.
- **Missing reports.** Protocols 10 to 12 have 9,690 fault trials. Of these, 360
  tested the owner after a client died. Of 9,330 step schedules, 841 have no step
  report. The logs show 3,611 starts for 4,296 uncertain steps and no contradictory
  verdict in the recorded cases. Nine separate long runs have 6.6 million calls.
- **One author.** The same author wrote the specification, both SDKs, the vectors,
  the Lean models, and the model checks. The two SDKs are two implementations by
  one author. The [Go witness](conformance/go/README.md) is separate source written from the specification and vectors, not a third-party implementation or full SDK.
- **Speed.** The [November comparison](docs/NCP-2-EVIDENCE.md#e09-one-pipe-case-and-twelve-ratios) used different days and power sources.
  A Python pipe call with zero spikes took 1.69 times as long in the later study. The median of twelve ratios was 1.50.
  The [December diagnostic](benchmarks/comparison/speed-by-revision/README.md#third-run) measured 35.6 µs for Python and 9.5 µs for Rust at `3d9e213`.
  Neither result measures revision 8.
- **Missed targets.** [Comparison protocol 6](benchmarks/comparison/README.md#results-of-protocol-6) did not establish H5 or R1.
  Python and HTTP changed order between blocks at 1,788 spikes.
  With 10,000 neurons and 5 ms steps, the [Rust wall-time difference](docs/NCP-2-EVIDENCE.md#e07-two-nest-timing-questions) was 264.0 µs per exchange. G3 required at most 150 µs.
- **One computer.** The listed timing and fault studies used a macOS laptop with local links and loopback TCP.
  [Local Linux containers](benchmarks/linux-local/README.md) share a kernel. Neither those containers nor hosted test jobs establish behavior across physical hosts.

## Implementation and protocol boundaries

- **Surfaces.** No TypeScript or C++ SDK exists for NCP 2. The Rust SDK has no TLS
  for TCP (use Unix domain sockets, an external TLS proxy, or the optional
  [Zenoh binding](bindings/zenoh/README.md) with mutual TLS). Supported platforms
  are Linux and macOS; Windows is not tested. The Rust SDK takes nonces and session
  identifiers from the operating system generator through `getrandom` on every
  platform and panics if that generator fails rather than falling back to a weaker
  source (rule 7.1.5).
- **Recovery.** Never restore a live opening. A replacement Lockstep writer needs a successful `take`, not just the tick or term.
  An exact matching request and tick establish a start, not completion.
  A negative verdict needs the exact prior clock and history. After restart it also needs a consistent state and evidence across all starts.
  Include failed and in-flight steps. See [checkpoint limits](spec/NCP-2-LOCKSTEP.md#71-checkpoint-procedure-informative).
  The [optional round lookup](docs/NCP-2-ROUND-RECEIPTS.md) only returns retained evidence. Absence is not a refusal.
- **Dispatch.** A [checked call](docs/design/checked-calls.md) tests the opening lease on the owner clock just before admitting the callback.
  The deadline does not force a decision, callback start, completion or physical action by a given time.
  A [topology](python/examples/topology.md) cannot roll back a partial tick.
  The [route selector](bindings/iceoryx2/README.md) trusts the launcher's evidence. Never move a pending call to another connection.

- **Dependencies.** The current [dependency status](SECURITY.md#dependency-status) distinguishes a disabled
  feature from a patched library, and the optional plot stack from the measurement tools.
- **Consumers.** The [inventory](docs/design/NCP-2-MIGRATION.md#current-consumer-inventory) covers specific components. It does not establish production use of any profile.
- **Streams.** A sequence jump reveals a gap. Without another message, the subscriber may never detect a lost final message.

## Safety and scientific non-claims

- NCP 2 is not a certified hardware emergency stop and makes no real-time or
  physical-safety claim. The body remains final actuator authority.
- Simulation outputs, spikes, rates, and controller outputs are research and control
  artifacts, not experimental recordings, paper reproductions, calibrated posteriors,
  or proof of model validity.
- NCP has not been certified as hard real-time, safety-critical, medical, aviation,
  automotive, military, or industrial-control infrastructure.

## Unexecuted gates (NOT RUN)

- An independent second implementation of the frozen core by another author.
- An external security and specification review.
- Multi-host Linux network qualification and sustained load campaigns.
- Clean-room reproduction, final `2.0.0` launch packages, signatures, SBOM,
  provenance, and registry publication.

See [`docs/release/NCP-2.0.0.md`](docs/release/NCP-2.0.0.md#gates-for-the-tag) for
the authoritative tag gate table.
