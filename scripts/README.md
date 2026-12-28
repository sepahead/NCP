# NCP 2 maintenance and verification scripts

These scripts verify the NCP 2 specification, SDKs, Zenoh bindings, formal proofs,
advisories, documentation links, diagrams, and release archives. Local gates do not
publish, sign, tag, or replace independent certification.

## Verification gates

| Script | Purpose |
| --- | --- |
| `check_ncp2.sh [--quick]` | Complete local NCP 2 gate: rules and requirements parity, generated vectors, retained measurement checks, Rust core (`fmt`, `clippy`, `test`, `examples`), Python SDK, conformance scenarios, bounded model checks (`simulate`, `lockstep`, `rounds`, Rust), Lean 4 build/audit/oracle/mutant checks, and differential fuzzing (200,000 cases in full mode). Requires Lean in both modes; only full mode qualifies a change. |
| `check_ncp2_modules.py` | Check [module boundaries](../docs/NCP-2-MODULES.md) in both packages. Trace an ordinary Python exchange on two threads. Use `python3 -IBS` and `python3 -OIBS`. |
| `../benchmarks/application-loop/verify.py` | Replay [all four Engram and CREBAIN layouts](../benchmarks/application-loop/RESULTS.md) and their two-world loss prefixes in both Python modes. No simulator installation is required. |
| `../benchmarks/route-evidence/verify.py` | Recompute the [offline study](../benchmarks/route-evidence/README.md) from its pinned inputs and recordings in both Python modes. The full gate also runs `check_proof.py` in that directory. It does not start NEST or benchmark a new PID build. |
| `check_ncp2_zenoh.sh` | Optional Zenoh binding gate (`bindings/zenoh`): Rust `fmt`/`clippy`/`test`, Python tests, cross-language Rust/Python sessions, mutual TLS, and access control. |
| `check_ncp2_advisories.sh [--offline]` | Check the locked core, Zenoh, optional IPC and PyO3 graphs against their own RustSec and license policies with `cargo-deny 0.20.2`. Require the compression-ban control to fail for the expected reason. |
| `check_ncp2_dependencies.py [--offline] [--zenoh-app PATH]` | Inspect actual locked graphs, including the maintained harnesses. The last argument selects an additional application Cargo manifest. An independent, newer `lz4_flex` does not replace the transport's dependency. |
| `check_ncp2_go.py` | Execute the [Go peer](../conformance/go/README.md) tests, including the race detector, the expected partial external check and Go-to-Rust pipes. |
| `check_ncp2_python.py SUITE` | Run a counted SDK suite with its compiled Rust peers. `check_ncp2.sh` sets the required `NCP_RUST_EXAMPLES` path. |
| `check_ncp2_consumers.py --commit SHA rust MANIFEST` or `... python MANIFEST` | [Select a consumer](#check-an-application) and compare an offline build graph or Python import with an approved Git object. |
| `check_ncp2_rules.py` | Verifies that `spec/ncp2-rules.json`, `rust/src/messages.rs`, `python/ncp/messages.py`, and related constants agree. |
| `check_ncp2_requirements.py` | Verifies that `conformance/requirements.json` maps every normative line of `spec/NCP-2*.md` to existing tests, vectors, model checks, or Lean claims. |

## Documentation, diagrams, and packaging

| Script | Purpose |
| --- | --- |
| `check_markdown_links.py [--self-test]` | Checks every repository-relative Markdown link and anchor plus repository wording policy. |
| `check_agent_index.py` | Validates `agent-index.json` schema, referenced paths, scripts, and absence of machine-specific paths. |
| `gen_diagrams.py [--check\|--write-font-metrics\|--check-font-metrics]` | Generates and validates all 24 NCP 2 light/dark SVG diagrams in `docs/diagrams/` and checks `assets/logo-{light,dark}.svg` for font metrics, overlap, contrast (>= 4.5:1), and SVG accessibility. |
| `gen_ncp2_figures.py` | Regenerates the publication light/dark SVG figures in `docs/figures/ncp2/` from retained benchmark data. |
| `build_ncp2_release.py OUT_DIR [--records DIR] [--python PYTHON] [--rust-sbom]` | Verifies version coherence, license copies, and package README URLs, then builds reproducible twice-compared Python wheels/sdists and the Rust core `.crate` archive with `SHA256SUMS` and `dependencies.json`. `--rust-sbom` adds unsigned CycloneDX 1.6 inventories of the Rust source graphs, not of deployed programs. |

## Check an application

Check **one explicitly selected application** against an approved full NCP Git commit. The commit must be available in this NCP repository. The provider checkout can point to a different commit. Use Python 3.11+, Git with `--no-lazy-fetch`, and a prepared offline Cargo cache. For cache isolation, set `CARGO_HOME` to a disposable copy. Use the actual application features.

```sh
python3 -B scripts/check_ncp2_consumers.py --commit "$SHA" rust "$APP/Cargo.toml"
python3 -B scripts/check_ncp2_consumers.py --commit "$SHA" rust "$APP/Cargo.toml" --no-default-features --features "$FEATURE"
python3 -B scripts/check_ncp2_consumers.py --commit "$SHA" python "$APP/pyproject.toml" --checkout "$SDK_ROOT"
python3 -B scripts/check_ncp2_consumers.py --commit "$SHA" python "$APP/pyproject.toml" --interpreter "$VENV/bin/python"
```

The Rust check covers a standalone application with one direct, normal core dependency. It checks the exact Git pin, version, lock, selected graph and package contents. The Python check requires one pinned direct SDK requirement and checks an isolated import. `--checkout` selects the NCP root or exported source, including `python/pyproject.toml`. Without it the probe checks an installed distribution. You can also select the interpreter for a checkout. These checks do not scan neighboring projects or archives.

This is an operator check of selected sources, not attestation. The launcher must enforce the selection in the real service. Check the deployed binary or interpreter, handshake, execution and receipts separately. Matching files do not prove compatibility or a result on the wire.

Run `python3 -IB scripts/test_ncp2_consumers.py` and `python3 -OIB scripts/test_ncp2_consumers.py` in a Git checkout to exercise the positive and negative cases without network access.
