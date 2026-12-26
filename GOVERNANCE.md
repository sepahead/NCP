# NCP governance

NCP aims to be a reusable, project-agnostic protocol with independently
interoperable implementations. Repository HEAD is the NCP 2 release candidate
(revision 7); it is not yet tagged, published, or adopted as a neutral standard.

## Current stewardship

The canonical repository is `sepahead/NCP`, maintained by Sepehr Mahmoudian. Changes
land through review and must follow [`CONTRIBUTING.md`](CONTRIBUTING.md). The
maintainer may reject a change that weakens interoperability, security, boundedness,
scientific honesty, body actuator authority, or evidence quality even when it is
convenient for one consumer.

No consumer owns protocol semantics. Consumers (`CREBAIN`, `Galadriel`, `Prisoma`,
`Haldir`, `Engram`) define their operations and payloads in their own contracts; the
core protocol does not add project-specific fields or topics.

## Normative authority

[`spec/NCP-2.md`](spec/NCP-2.md), [`spec/NCP-2-LOCKSTEP.md`](spec/NCP-2-LOCKSTEP.md),
[`spec/NCP-2-ROUNDS.md`](spec/NCP-2-ROUNDS.md), and [`spec/ncp2-rules.json`](spec/ncp2-rules.json)
define NCP 2. Implementations and examples are checked against them. A conflict
between the specification, rules data, vectors, SDKs, and Lean models fails the gate
and cannot be settled by choosing the more permissive artifact.

## Mechanical accountability

Governance depends on reproducible gates rather than trust:

- synchronized specification, rules data, requirements map, and generated conformance
  vectors;
- Rust and Python SDK tests, clippy/format checks, and 200,000 differential fuzz
  frames;
- exhaustive bounded model checks with mutation self-tests;
- Lean 4 proofs replayed cleanly with `leanchecker --fresh` and 51 proof-sensitivity
  mutants;
- Lean-to-SDK owner, client, and transcript oracle traces;
- RustSec advisory, license, and banned-feature checks (`cargo-deny`).

Skipped, missing, stale, or quick-only runs do not qualify a change. External-model
review is non-normative advice and cannot certify a gate.

## Release authority

Tagging `v2.0.0` and publishing packages are owner actions. See
[`docs/release/NCP-2.0.0.md`](docs/release/NCP-2.0.0.md#gates-for-the-tag) for the
complete tag gate table and [`docs/NCP-2-STATUS.md`](docs/NCP-2-STATUS.md) for open
blockers.

## Path to broader governance

After at least two independent implementations and multiple independent adopters
demonstrate sustained interoperability, the project should formalize a technical
steering process, conflict-of-interest rules, security response team, release
signers, and a neutral organizational home. Neutrality is earned by participation
and reproducible evidence, not declared by naming this repository a standard.
