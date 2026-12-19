# NCP repository instructions

These instructions apply to each human or automated change in this repository.

## Authority and workflow

The owner authorizes agents to commit, push, and merge to `main`.
`main` has no branch protection. Run the applicable complete gate before each push.
NCP commits are unsigned. The repository configuration sets `commit.gpgsign=false`.
Do not add AI attribution or co-author trailers.

A tag, a release, a package publication, and a repository setting change remain
owner actions. The [owner decisions](docs/governance/owner-decisions-2026-10-01.md)
state when the `v1.0.0` tag can follow the technical gates.

Preserve unrelated work and another agent's active scope. The shared checkout can
hold another agent's work. Use a separate worktree from `origin/main`.

## Read before work

Read [`README.md`](README.md) and
[`DOCUMENTATION_STYLE.md`](DOCUMENTATION_STYLE.md) before you edit a maintained
document.

Before a protocol, security, transport, package, conformance, migration, or claim
change, read these files:

- [`NEURO_CYBERNETIC_PROTOCOL.md`](NEURO_CYBERNETIC_PROTOCOL.md)
- [`contract/manifest.v1.json`](contract/manifest.v1.json)
- [`conformance/manifest.v1.json`](conformance/manifest.v1.json)
- [`docs/1.0-scope.md`](docs/1.0-scope.md)
- [`SECURITY.md`](SECURITY.md)
- [`RELEASE_READINESS.md`](RELEASE_READINESS.md)

Before an NCP 1.0 provider or consumer task, read these files completely:

- [`docs/implementation/NCP_1_0_RESUMPTION.md`](docs/implementation/NCP_1_0_RESUMPTION.md)
- [`docs/implementation/NCP_1_0_TASK_LEDGER.md`](docs/implementation/NCP_1_0_TASK_LEDGER.md)
- [`docs/handoff/NCP_V1_0_ECOSYSTEM_FINALIZATION_BLUEPRINT.md`](docs/handoff/NCP_V1_0_ECOSYSTEM_FINALIZATION_BLUEPRINT.md)

Also read all scoped instructions in the target repository.

## Agent index

[`agent-index.json`](agent-index.json) restates the operational facts of this file
for tools: entry documents, the delivery path, the local gates and when each
applies, generated and frozen artifacts, and ecosystem relations. This file stays the
operating contract. When you change a gate, a generated artifact, or a path that the
index names, update the index and run `python3 scripts/check_agent_index.py`.

## Current development-profile boundary

The first bounded local development profile remains a reference control.
It does not define the complete final product v1 scope.
Final v1 requires independently selectable adapters, optional compositions, and declared profiles for many entities and multiple sensor modalities.
CREBAIN must work standalone.
Prisoma must own embodied-agent and world-model experiments.
Engram integration must be optional, with no mandatory all-project bundle.
These product requirements remain open until their implementations and qualification gates pass.
Read the [reference-profile registry](local/release.v1.json) and [owning scope](docs/local-v1/README.md) before changing that surface.
The reference profile's intended tag remains `local-v1.0.0`.
Its standalone Rust and independent Python packages have separate identities from the broader candidate.
The local descriptor defines contract identity only; publication requires separate immutable evidence.
Local scope decisions cannot promote a failed scientific, provenance, or operating requirement.
The bootstrap and operational gates both remain required before the reference release `local-v1.0.0`.
The `ncp-local` packages are released separately as a library under the tags `sdk-v1.0.0` and `sdk-v1.0.1`; these releases claim no application qualification.
Read the [SDK release record](local/modular/SDK_RELEASE.md) before changing either rule.

The remaining candidate-specific rules apply to the broader protocol and its retained migration surfaces.
They do not silently add remote capabilities or authority to this reference profile.

## Broader candidate boundary

Repository HEAD is the unreleased and release-blocked `1.0.0-rc.1` candidate.
Its wire is `1.0`. Its compact proto contract hash is `163acc57d8a62b66`.

The latest immutable release is `v0.8.0`. It uses a different wire.

Do not state that a manifest change, local test, or frozen baseline releases or
certifies 1.0. Do not state that the candidate is published, signed,
production-ready, or consumer-certified.

The frozen Engram wire-0.8 inventory is historical migration input. Engram has a
native-1.0 migration in progress. That worktree is not an installed artifact.
It is not a live certification result.

Do not infer migration from copied protocol files. Do not create a silent
consumer-specific fork. Update the consumer runtime, descriptor, fixtures, and
transport behavior together.

## NCP 2

NCP 2 replaces the NCP 1 surfaces once their consumers have moved
([design record](docs/design/NCP-2-DESIGN.md),
[migration plan](docs/design/NCP-2-MIGRATION.md)). It is a release candidate:
revision 7 of [`spec/NCP-2.md`](spec/NCP-2.md), with the profiles
[`spec/NCP-2-ROUNDS.md`](spec/NCP-2-ROUNDS.md) and
[`spec/NCP-2-LOCKSTEP.md`](spec/NCP-2-LOCKSTEP.md), and packages of the release
candidate version 2.0.0rc7 (Python) and 2.0.0-rc.7 (Rust). It is not tagged and
not published.

Change an NCP 2 rule in one change that updates all of these together:

- the specification text;
- [`spec/ncp2-rules.json`](spec/ncp2-rules.json);
- both SDKs (`python/`, `rust/`) and the Zenoh bindings (`bindings/zenoh/`);
- the Lean models and their claims (`formal/`);
- the vectors, through `conformance/generate.py`;
- [`conformance/requirements.json`](conformance/requirements.json).

`scripts/check_ncp2.sh` fails when these disagree. Run it with `--quick` while
you edit and without it before a commit. Run `scripts/check_ncp2_zenoh.sh` after a
change to the bindings or to the SDKs, and `scripts/check_ncp2_advisories.sh` after a
change to a Rust manifest or lockfile of NCP 2 or to its policies `scripts/ncp2-deny-*.toml`.

Do not edit `conformance/vectors.json`, `python/ncp/vectors.json`, or the mutant
table of `formal/README.md`: run `conformance/generate.py` and
`formal/mutants.py --table`. The Lean proofs use only `propext`,
`Classical.choice`, and `Quot.sound`.

When a proof needs facts that a program cannot read, separate them from the decision.
Show that erasing the proof records preserves the observable behavior.
Keep the [restart example](formal/README.md#can-an-unavailable-observation-change-a-decision)
and the three negative controls. Update `formal/reviewed-sources.sha256` and its digest in
`formal/check_formal.py` only after reviewing the statements, sources and reports.
Every full check requires Lean. A quick check, missing case or resource limit cannot qualify a change.
The external owner command returns 3 when the stop interface is absent.
The complete gate also runs all ten scenarios in Rust and Python.

For NCP 2 measurements, specify the question, schedule, comparison and failure rule before a new run.
Check the full plan, counts, types, records and adverse cases in ordinary and optimized Python.
See [the evidence review](docs/NCP-2-EVIDENCE.md) and [the measurement checks](benchmarks/check_measurements.py).
Distinguish a core state search from profile examples. Count each NEST reference once per trial.
Two hosts comparing with the same reference do not give two independent observations.
Keep the older revision, incorrect result and affected comparisons when a check changes.

The NEST step-timing and multi-agent benchmarks ran with pre-rev-3 SDKs (23 October to
3 November 2026) and again on the December 2026 hardened and optimized SDKs at commit `93fa84a`
(NEST protocol 6 and multi-agent protocol 2, adding Rust `Rounds`). The comparison benchmark ran
with pre-rev-3 SDKs (protocols 1 and 2), with revision 7 (protocols 3 and 4), after commit
`9df6b71` (protocol 5), and on commit `c07127c` (protocol 6, equivalent-semantics baseline, Zenoh
benchmark, and third speed bisection). The fault campaign ran with pre-rev-3 SDKs (protocols 2 to 5),
with revision 7 (protocols 6 and 7), after `9df6b71` (protocols 8 and 9), on `c07127c` (protocols 10
and 11), and on `93fa84a` (protocol 12 over pipes plus 9 bounded soaks). NEST exact content ran
through content protocol 5 on `c07127c`. Keep their records, and state the revision of the SDKs
with each new measurement. Run `benchmarks/comparison/speed-by-revision/run_bisection.py` after
each change of the SDKs.

## Task coordination

Use the JSON task ledger only for coordination and evidence bookkeeping. It gives
no runtime authority or release authorization.

Do not hand-edit either generated Markdown ledger view. Edit the JSON source and
run its generator.

Start only a dependency-ready task. If no task is dependency-ready, do not start
a descendant because its files are convenient.

If you reopen a passing task, reset its evidence class. Invalidate each descendant
receipt that is bound to the changed content.

Local evidence cannot satisfy an external or independent evidence floor. Keep a
missing or unexecuted gate in a failure state.

For a passing task, retain the exact command output and artifact hashes. Make one
professional commit for each coherent passing part. Push the commit. Verify the
remote object. Record the receipt.

Do not put credentials, private keys, or local absolute paths in a receipt.

## Normative and generated sources

[`contract/manifest.v1.json`](contract/manifest.v1.json) generates the complete
normative source list and precedence. Treat a change as wire-visible unless you
can prove that it is not.

For a normative change, update all affected sources and outputs in one reviewed
change. This set can include:

- protobuf definitions
- Rust types and validators
- JSON Schemas
- canonical and behavior vectors
- the conformance manifest
- generated TypeScript
- FFI fixtures
- the compact hash
- the candidate baseline
- migration notes
- current documentation

Change the source before you run the generator. Do not hand-edit generated schemas,
generated TypeScript, copied test data, generated manifests, diagrams, or plots.

The compact `CONTRACT_HASH` is not the complete normative SHA-256 digest.
It is the FNV-1a hash of the canonical proto form. Comments and formatting do not
change it. The `contract_hash_matches_proto` test keeps the constant equal to it.

An unknown or default value must not grant identity, authority, capability,
channel, security, plant, lifecycle, or operation success. Apply JSON limits before
semantic allocation.

## Artifact classes

Classify each artifact before you change it.

- **Normative sources.** `contract/manifest.v1.json` lists them and their precedence.
- **Generated outputs.** Change the source, then run its generator. The ledger views
  use `python3 scripts/generate_implementation_ledger.py --write` in the pinned
  evidence environment.
- **Tracked-file audit inventory.** `evidence/audit/latent-path-inventory.v1.json`
  hashes every tracked text file, including this file. After a tracked change, run
  `python3 scripts/generate_audit_artifacts.py --write`. Then run
  `python3 scripts/check_audit_artifacts.py`.
- **Supply-chain inventory.** `evidence/supply-chain/inventory.v1.json` records each
  code generator, its outputs, and each tracked asset with a digest. After you change
  a generator, an asset, a fixture, or a dependency, run
  `python3 scripts/generate_supply_chain_evidence.py --check-assets-and-generators`.
  Regenerate the inventory with the pinned advisory database, as `scripts/check.sh` does.
- **Frozen baselines.** `scripts/check_wire_baseline.py` and
  `scripts/check_released_baselines.py` verify the frozen candidate and released
  baselines. Do not edit them.
- **Historical records.** Historical wire-0.8 text, immutable evidence, and frozen
  release history keep their bytes.

## Security, safety, and science

- Bind each payload identity to the verified transport principal and the
  default-deny manifest.
- Do not let `production-secure` downgrade.
- Limit `dev-loopback-insecure` to loopback or an absolute Unix-domain socket.
- Show an unmistakable insecure status for `dev-loopback-insecure`.
- Require a matching live session epoch and a bounded authority lease for active
  action and mutation.
- Require idempotency context and receipts for step, run, and close operations.
- Require a content-addressed plant profile for a plant role.
- Treat the body as final actuator authority.
- Do not describe NCP ESTOP as physical certification.
- Do not assume that a universal zero-safe action exists.
- Keep simulation output at `calibrated_posterior=false` and
  `is_simulation_output=true`.
- Do not claim paper reproduction or posterior calibration from protocol success.
- Treat external-model advice as non-normative. It cannot certify security,
  safety, interoperability, scale, or release readiness.

## Technical writing

Use the STE-aligned project profile in
[`DOCUMENTATION_STYLE.md`](DOCUMENTATION_STYLE.md) for new or substantially changed
maintained prose.

Use the correct standard name, `ASD-STE100`. Do not claim formal compliance or
certification without a qualified full-document review.

Preserve exact normative terms, requirements, identifiers, code, and historical
values. Technical truth and fail-closed meaning have priority over sentence limits
or a preferred word.

Do not rewrite generated files, immutable evidence, frozen release history,
licenses, or quoted text only to match the style profile.

Do not cite social-media posts. A post can be deleted or edited, and it can state an
opinion as a fact; that biases readers and agents and weakens scientific rigour.
State the substance in your own words with its date, cite the primary source, and
neither link the post nor name its author.

## Verification

Run focused tests while you edit. Run [`scripts/check.sh`](scripts/check.sh) before
a release-candidate handoff.

The complete local gate includes these checks:

- Rust format, lint, build, and tests
- Python wheel build, install, and tests
- C and C++ ABI checks
- TypeScript generation, build, and corpus checks
- proto and schema parity
- mandatory manifest coverage
- frozen candidate and released baselines
- security and plant profiles
- package archives
- dependency policy
- Buf checks

The following pre-release gates remain separate from the local gate:

- live mTLS, ACL, certificate rotation, and revocation
- two installed and independent non-Rust peers
- fault, soak, duration fuzz, and sanitizer campaigns
- performance qualification
- signatures, SBOM, and provenance
- clean-room reproduction
- all eleven exact consumer and extension role qualifications

`pid-rs` is not an NCP peer. It receives no NCP role receipt.

Record each gate as **NOT RUN** until exact evidence exists. Publication follows
the pre-release gates. Post-publication install and emergency-revocation checks
form a separate non-blocking phase.

## Repository and Git rules

Use `rg` for search and `apply_patch` for text edits. Preserve unrelated work in
a dirty worktree.

Do not weaken a guard only to make a test pass. Do not alter frozen wire-0.8 text
unless the text is current rather than historical.

Use the candidate and release terms consistently in all current documents.

Before you commit, inspect the full diff. Run the applicable complete gate.
Use a professional commit message. Push to `main` on `origin`, directly or through
a merged branch.

After you push, verify that the remote ref resolves to the pushed commit. State
what passed locally, what passed externally, and what remains **NOT RUN**.
