# Known limitations of NCP 2

NCP 2 is a release candidate (revision 8 of [`spec/NCP-2.md`](spec/NCP-2.md),
packages `2.0.0rc8` in Python and `2.0.0-rc.8` in Rust). It is not tagged, not
published, and not certified for production use. None of the items below may be
hidden by a version bump, optimistic default, model review, or local-only test.

## Formal and empirical scope

- **Model scope.** The [48 protocol claims and six further results](formal/README.md)
  concern Lean 4 models. They use only `propext`, `Classical.choice`, and `Quot.sound`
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
- **Speed and comparison limits.** Revision 3 rebuilt both SDKs around pure state
  machines and slowed small Python calls by 1.5x. Hot-path optimization in December
  2026 (`3d9e213`) recovered that slowdown without changing wire rules or immutable
  state: in the [third speed bisection](benchmarks/comparison/speed-by-revision/README.md#third-run),
  Python dropped to 35.6 µs (0.913 times the selected median or 0.909 times the full
  median of pre-rev-1 protocol 2) and Rust dropped to 9.5 µs. In
  [comparison protocol 6](benchmarks/comparison/README.md#results-of-protocol-6),
  a small call (0 spikes per call) takes 9.7 µs in Rust and 34.5 µs in Python.
  The Python and HTTP medians reverse order between blocks at 1,788 spikes (H5 and
  R1 failed), and the 150 µs NEST wall-time target failed at 10,000 neurons and 5 ms
  (G3: 264.0 µs). A comparison of medians cannot certify a deadline.
- **Single-host evidence only.** All benchmark and fault campaigns ran on one macOS
  laptop over local links and loopback TCP. None of the benchmarks or fault campaigns
  ran on Linux or across separate hosts. Only the test gates run on Linux in hosted CI.

## Implementation and protocol boundaries

- **Surfaces.** No TypeScript or C++ SDK exists for NCP 2. The Rust SDK has no TLS
  for TCP (use Unix domain sockets, an external TLS proxy, or the optional
  [Zenoh binding](bindings/zenoh/README.md) with mutual TLS). Supported platforms
  are Linux and macOS; Windows is not tested. The Rust SDK takes nonces and session
  identifiers from the operating system generator through `getrandom` on every
  platform and panics if that generator fails rather than falling back to a weaker
  source (rule 7.1.5).
- **Recovery.** Never restore a session after an owner restart. A lost reply can leave a start unknown.
  Lockstep can resolve some starts with an exact matching identity and tick. A negative verdict needs
  the same history and evidence for every start, including failed and overlapping steps.
  A monitor clock is not a checkpoint. Rounds revision 3 alone has no lost-result recovery.
- **Dispatch.** A [checked call](docs/design/checked-calls.md) can bound the time to an owner decision,
  not time to completion or actuation. A [topology](python/examples/topology.md) cannot roll back a partial tick.
  The [IPC selector](bindings/iceoryx2/README.md) trusts the launcher's route evidence. Never transfer
  an outstanding operation to another connection or silently reduce protection.
- **Dependencies.** The current [dependency status](SECURITY.md#dependency-status) distinguishes a disabled
  feature from a patched library, and the optional plot stack from the measurement tools.
- **Profiles without production consumers.** No external consumer exercises streams,
  the Zenoh binding, contract schemas, authenticated frames, feature operations,
  decline reasons, `ncp.reasons`, lockstep, or rounds in production yet.
- **Streams** provide ordering and loss detection, not guaranteed delivery.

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
