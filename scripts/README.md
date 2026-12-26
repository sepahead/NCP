# NCP 2 maintenance and verification scripts

These scripts verify the NCP 2 specification, SDKs, Zenoh bindings, formal proofs,
advisories, documentation links, diagrams, and release archives. Local gates do not
publish, sign, tag, or replace independent certification.

## Verification gates

| Script | Purpose |
| --- | --- |
| `check_ncp2.sh [--quick]` | Complete local NCP 2 gate: rules and requirements parity, generated vectors, retained measurement checks, Rust core (`fmt`, `clippy`, `test`, `examples`), Python SDK, conformance scenarios, bounded model checks (`simulate`, `lockstep`, `rounds`, Rust), Lean 4 build/audit/oracle/mutant checks, and differential fuzzing (200,000 cases in full mode). Requires Lean in both modes; only full mode qualifies a change. |
| `check_ncp2_zenoh.sh` | Optional Zenoh binding gate (`bindings/zenoh`): Rust `fmt`/`clippy`/`test`, Python tests, cross-language Rust/Python sessions, mutual TLS, and access control. |
| `check_ncp2_advisories.sh [--offline]` | RustSec advisory, license, source, and banned-feature gate (`cargo-deny 0.19.9`) for `rust/Cargo.lock` and `bindings/zenoh/rust/Cargo.lock` using `ncp2-deny-core.toml` and `ncp2-deny-zenoh.toml`, including the `transport_compression` ban self-test. |
| `check_ncp2_rules.py` | Verifies that `spec/ncp2-rules.json`, `rust/src/messages.rs`, `python/ncp/messages.py`, and related constants agree. |
| `check_ncp2_requirements.py` | Verifies that `conformance/requirements.json` maps every normative line of `spec/NCP-2*.md` to existing tests, vectors, model checks, or Lean claims. |

## Documentation, diagrams, and packaging

| Script | Purpose |
| --- | --- |
| `check_markdown_links.py [--self-test]` | Checks every repository-relative Markdown link and anchor plus repository wording policy. |
| `check_agent_index.py` | Validates `agent-index.json` schema, referenced paths, scripts, and absence of machine-specific paths. |
| `gen_diagrams.py [--check\|--write-font-metrics\|--check-font-metrics]` | Generates and validates all 20 NCP 2 light/dark SVG diagrams in `docs/diagrams/` and checks `assets/logo-{light,dark}.svg` for font metrics, overlap, contrast (>= 4.5:1), and SVG accessibility. |
| `gen_ncp2_figures.py` | Regenerates the publication light/dark SVG figures in `docs/figures/ncp2/` from retained benchmark data. |
| `build_ncp2_release.py OUT_DIR [--records DIR] [--python PYTHON]` | Verifies version coherence, license copies, and package README URLs, then builds reproducible twice-compared Python wheels/sdists and the Rust core `.crate` archive with `SHA256SUMS` and `dependencies.json`. |
