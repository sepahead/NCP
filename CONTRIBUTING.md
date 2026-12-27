# Contributing to NCP

Repository HEAD is the NCP 2 release candidate (revision 8 of
[`spec/NCP-2.md`](spec/NCP-2.md), packages `2.0.0rc8` in Python and `2.0.0-rc.8` in
Rust).

Contributions are welcome under the [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md).

## Before you start

Read these files first:

- [`AGENTS.md`](AGENTS.md)
- [`DOCUMENTATION_STYLE.md`](DOCUMENTATION_STYLE.md)
- [`spec/NCP-2.md`](spec/NCP-2.md)
- [`SECURITY.md`](SECURITY.md)
- [`docs/NCP-2-STATUS.md`](docs/NCP-2-STATUS.md)

## Protocol and SDK changes

Any change to an NCP 2 rule must update all affected surfaces together in one
coherent change:

- specification prose (`spec/NCP-2*.md`)
- rules data ([`spec/ncp2-rules.json`](spec/ncp2-rules.json))
- both SDKs (`rust/`, `python/`) and optional Zenoh bindings (`bindings/zenoh/`)
- Lean 4 models and proofs (`formal/`)
- bounded model checks (`model/`)
- conformance vectors via `python3 conformance/generate.py` (never edit generated
  JSON by hand)
- requirement coverage ([`conformance/requirements.json`](conformance/requirements.json))

Do not weaken a resource, security, or fail-closed guard. Do not hand-edit generated
vectors, diagrams, or the mutant table in `formal/README.md`.

## Documentation changes

Use the STE-aligned profile in [`DOCUMENTATION_STYLE.md`](DOCUMENTATION_STYLE.md).
Preserve exact normative terms and historical values. Run the link checker and
inspect the rendered document:

```sh
python3 scripts/check_markdown_links.py --self-test
python3 scripts/check_markdown_links.py
python3 scripts/gen_diagrams.py --check
python3 scripts/check_agent_index.py
```

## Build and test

Run focused checks while editing, then run the complete local gates before pushing:

```sh
scripts/check_ncp2.sh --quick
scripts/check_ncp2.sh
scripts/check_ncp2_zenoh.sh
scripts/check_ncp2_advisories.sh
python3 -IB scripts/check_ncp2_go.py
python3 -IB scripts/test_ncp2_consumers.py
python3 -OIB scripts/test_ncp2_consumers.py
PYTHON=/path/to/venv/bin/python bindings/iceoryx2/check.sh
```

Required tools: Rust 1.88 or later (`rustfmt`, `clippy`), Python 3.11 or later,
Lean 4 via `elan` (version pinned in `formal/lean-toolchain`), `cargo-deny` 0.20.2,
and `openssl` for the Zenoh TLS tests. The [Go witness](conformance/go/README.md)
needs Go 1.26 or later with race support. The [IPC tests](bindings/iceoryx2/README.md#check-and-compare)
need Rust 1.89.0, libclang, a private shared-memory environment and the matching Python wheel.
Run the numerical job with NumPy installed to include the schedule and array controls.
Use [the NEST instructions](benchmarks/nest-campaign/rust-owner/README.md) for actual simulator checks.

Treat a missing required tool or skipped case as a failure. A `--quick` run cannot
qualify a change for integration.

## Evidence and claims

Local tests do not close independent-implementation, external-review, multi-host
qualification, or signed-release gates. Keep every unexecuted gate recorded as
**NOT RUN**. External-model advice is non-normative and is not certification.

Simulation output is not a paper reproduction or a calibrated posterior. Protocol
stops are not certified hardware emergency stops.

## Commits and pull requests

Keep each change focused and reviewable. Include exact commands and results, and
list any gates that remain **NOT RUN**.

Contributions use the dual [MIT](LICENSE-MIT) or [Apache-2.0](LICENSE-APACHE)
license unless a file states another license.
