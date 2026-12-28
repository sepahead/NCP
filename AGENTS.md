# NCP repository instructions

These instructions apply to each human or automated change in this repository.

## Authority and workflow

The owner authorizes agents to commit, push, and merge to `main`.
`main` has no branch protection. Run the applicable complete gate before each push.
NCP commits are unsigned. The repository configuration sets `commit.gpgsign=false`.
Do not add AI attribution or co-author trailers.

A tag, a release, a package publication, and a repository setting change remain
owner actions.

Preserve unrelated work and another agent's active scope. The shared checkout can
hold another agent's work. Use a separate worktree from `origin/main` when
working concurrently.

## Read before work

Read [`README.md`](README.md) and
[`DOCUMENTATION_STYLE.md`](DOCUMENTATION_STYLE.md) before you edit a maintained
document.

Before a protocol, security, transport, package, conformance, or claim change,
read these files:

- [`spec/NCP-2.md`](spec/NCP-2.md)
- [`spec/ncp2-rules.json`](spec/ncp2-rules.json)
- [`conformance/requirements.json`](conformance/requirements.json)
- [`docs/NCP-2-STATUS.md`](docs/NCP-2-STATUS.md)
- [`docs/NCP-2-EVIDENCE.md`](docs/NCP-2-EVIDENCE.md)
- [`SECURITY.md`](SECURITY.md)

## Agent index

[`agent-index.json`](agent-index.json) restates the operational facts of this file
for tools: entry documents, the delivery path, the local gates and when each
applies, generated and frozen artifacts, and ecosystem relations. This file stays the
operating contract. When you change a gate, a generated artifact, or a path that the
index names, update the index and run `python3 scripts/check_agent_index.py`.

## NCP 2 scope and status

This repository holds NCP 2 only. Historical NCP 1 code and evidence remain in
Git history and under the `v0.8.0`, `sdk-v1.0.0`, and `sdk-v1.0.1` tags.

NCP 2 is a release candidate: revision 8 of [`spec/NCP-2.md`](spec/NCP-2.md),
with the profiles [`spec/NCP-2-ROUNDS.md`](spec/NCP-2-ROUNDS.md) and
[`spec/NCP-2-LOCKSTEP.md`](spec/NCP-2-LOCKSTEP.md), and packages of the release
candidate version `2.0.0rc8` (Python) and `2.0.0-rc.8` (Rust). It is not tagged
and not published. Do not state that the candidate is published, signed,
production-ready, or externally certified.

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
`formal/check_formal.py` only after reviewing the statements, sources, and reports.
Every full check requires Lean. A quick check, missing case, or resource limit cannot qualify a change.
The external owner command returns 3 when the stop interface is absent.
The complete gate also runs all ten scenarios in Rust and Python.

## Measurements and evidence

For NCP 2 measurements, specify the question, schedule, comparison, and failure rule before a new run.
Check the full plan, counts, types, records, and adverse cases in ordinary and optimized Python.
See [the evidence review](docs/NCP-2-EVIDENCE.md) and [the measurement checks](benchmarks/check_measurements.py).
Distinguish a core state search from profile examples. Count each NEST reference once per trial.
Two hosts comparing with the same reference do not give two independent observations.
Keep the older revision, incorrect result, and affected comparisons when a check changes.

Keep recorded benchmark protocols, schedules, and raw results intact, and state the revision of the
SDKs with each new measurement. Run `benchmarks/comparison/speed-by-revision/run_bisection.py` after
a change of the SDKs.

Local evidence cannot satisfy an external or independent evidence floor. Keep a missing or
unexecuted gate recorded as **NOT RUN**.

## Security, safety, and science

- Verify every frame digest or HMAC-SHA-256 before parsing the frame.
- Never allow an authenticated session to disable digest verification.
- Keep TCP endpoints bound to loopback unless explicitly opted in; use TLS or Zenoh mTLS/ACL on untrusted networks.
- Enforce frame, JSON, nesting, and attachment bounds before allocation.
- Treat the body as final actuator authority.
- Do not describe NCP stops as physical safety certification.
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

Pair README figures in `<picture>` light and dark SVGs with subtle hairline borders and no thick left-side vertical accent bars. Keep the `assets/zoom.svg` zoom button aligned and verify with `python3 scripts/gen_diagrams.py --check` and `python3 scripts/zoom_figures.py --check`.
Use the warm parchment light palette (`#F7F3E9` canvas, `#FCFBF7` card, `#EFE9DB` surface, `#D2E0E2` rule, `#2C3E50` ink, `#1F3F60`/`#1F6968`/`#916400`/`#743E37`/`#187052` accents) and the midnight sapphire dark palette (`#0D1826` canvas, `#142336` card, `#1B2E43` surface, `#2C435D` rule, `#FAF8F2` ink, `#6FA8DC`/`#4EC6C2`/`#E5BA48`/`#E0867B`/`#4BD19E` accents).

## Verification

Run focused checks while you edit, and run the complete local gates before pushing:

- `scripts/check_ncp2.sh` — rules, requirements, generated vectors, measurements, Rust core (`fmt`, `clippy`, `test`, `examples`), Python SDK, conformance scenarios, exhaustive model checks, Lean 4 proofs & mutant sensitivity, Lean-to-SDK oracles, and 200,000 differential fuzz frames.
- `scripts/check_ncp2_zenoh.sh` — Rust and Python Zenoh bindings, cross-language tests, mTLS, and ACL tests.
- `bindings/iceoryx2/check.sh` — local process exchanges with the [optional binding](bindings/iceoryx2/README.md) and the pre-opening selector.
- `python3 -IB scripts/check_ncp2_go.py` — the [Go witness](conformance/go/README.md), its race checks, shared corpus and Go and Rust pipe exchanges. Use a supported 64-bit Go toolchain.
- `scripts/check_ncp2_advisories.sh` — `cargo-deny` RustSec advisories, licenses, sources, and banned features (with compression-ban self-test).
- `python3 scripts/check_markdown_links.py --self-test && python3 scripts/check_markdown_links.py` — Markdown links and wording policy.
- `python3 scripts/gen_diagrams.py --check` — NCP 2 SVG diagram parity and accessibility contract.
- `python3 -IBS scripts/check_ncp2_modules.py` and `python3 -OIBS scripts/check_ncp2_modules.py` — inspect the core dependency boundary and trace an ordinary exchange.
- `python3 -IBS benchmarks/application-loop/verify.py` and `python3 -OIBS benchmarks/application-loop/verify.py` — verify the [Engram and CREBAIN loop](benchmarks/application-loop/RESULTS.md) from its recordings. Preserve its measured runner, plan and archive.
- `python3 -IBS benchmarks/route-evidence/verify.py` and `python3 -OIBS benchmarks/route-evidence/verify.py` — check the recorded [command export study](benchmarks/route-evidence/README.md). Run `python3 -IBS benchmarks/route-evidence/check_proof.py` for its separate Lean proof. Treat the programs and records named in `records/inputs.sha256` there as frozen. A new experiment needs a new record.
- `python3 scripts/check_agent_index.py` — machine-readable repository index.

External and independent gates remain separate from the local gates:

- an independent implementation by another author
- an external security and specification review
- multi-host Linux network qualification and sustained load
- signed release artifacts, SBOM, and provenance

Record each unexecuted gate as **NOT RUN** until exact evidence exists.

## Repository and Git rules

Do not weaken a guard only to make a test pass.
Do not hand-edit generated files (`conformance/vectors.json`, `python/ncp/vectors.json`, diagrams, or mutant tables).
Before you commit, inspect the full diff and run the applicable complete gates.
Use a professional commit message. Push to `main` on `origin`, directly or through a merged branch.
After you push, verify that the remote ref resolves to the pushed commit. State
what passed locally, what passed externally, and what remains **NOT RUN**.
