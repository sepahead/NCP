# NCP 2.0.0 release record

Status: prepared on 11 November 2026, rebuilt on 17 and 19 November 2026, and updated on 15 December 2026. The December update covers SDK hardening, composable channels, Rust `Rounds` parity, 48 de-obfuscated Lean 4 proofs (51/51 mutants), Python hot-path optimization, and refreshed benchmark, fault, and NEST campaigns on commit `c07127c`. Release-candidate versions stay at `2.0.0rc7` (Python) and `2.0.0-rc.7` (Rust). Final `2.0.0` launch packages are not built yet pending owner co-author and freeze decisions. Tagging and publication are owner actions. The tagged commit changes versions to `2.0.0`, and the owner rebuilds archives from that commit (section "Owner steps").

## What 2.0.0 is

- The [NCP 2 specification](../../spec/NCP-2.md), release candidate, revision 7, with revision 3 of the [rounds profile](../../spec/NCP-2-ROUNDS.md) and revision 5 of the [lockstep profile](../../spec/NCP-2-LOCKSTEP.md).
- `sepahead-ncp` 2.0.0 (now `2.0.0rc7`), the Python SDK (module `ncp`), standard library only: [`python/`](../../python/README.md).
- `sepahead-ncp-core` 2.0.0 (now `2.0.0-rc.7`), the Rust SDK (library `ncp`): [`rust/`](../../rust/README.md).
- `sepahead-ncp-zenoh` 2.0.0 (now `2.0.0rc7` and `2.0.0-rc.7`), the optional Zenoh binding for Python and for Rust: [`bindings/zenoh/`](../../bindings/zenoh/README.md).
- Supported platforms: Linux and macOS, on which both gates run in hosted CI. Windows is not tested.

The [README](../../README.md#ncp-2-benchmarks-speed-lag-and-correctness) summarizes the measurements, and [what NCP 2 changes from NCP 1](../design/NCP-1-SHORTCOMINGS.md) lists the evidence for each change and the work that remains.

## Artifacts

`scripts/build_ncp2_release.py` validates four rules before packaging:

- All four packages share one version across Python and Rust spelling.
- Each Zenoh binding requires that core version or a later compatible one.
- Every package includes both license texts.
- Every package README uses valid absolute URLs to existing files and headings.

The script builds each archive twice from fresh copies of Git-tracked package files with `SOURCE_DATE_EPOCH` set to `1794355200` (`2026-11-11T00:00:00Z`). It then checks that both builds match byte for byte and hold both licenses. Because `setuptools` writes build timestamps into source distributions, the script rewrites each source tarball in sorted file order with the fixed release timestamp and no owner metadata.

| File | Bytes | SHA-256 |
| --- | ---: | --- |
| `sepahead-ncp-core-2.0.0-rc.7.crate` | 78,817 | `6e783a2f5977b124234f308be767dac9ab93d6352b4a0b75d6215cfe7ce70257` |
| `sepahead_ncp-2.0.0rc7-py3-none-any.whl` | 120,408 | `b0bae3e6a12e933aa4fb336e4b19b5167303da7ef463ba0250cd2ec49dd61df3` |
| `sepahead_ncp-2.0.0rc7.tar.gz` | 117,261 | `f90d3a366f5bdd7ed8651ecd21911188e344a1738469117009ad84a57a1066d2` |
| `sepahead_ncp_zenoh-2.0.0rc7-py3-none-any.whl` | 14,120 | `5cca8c2109cc4264e6e32404581baa964c2cd61024f07ef53a45c96c62d98a79` |
| `sepahead_ncp_zenoh-2.0.0rc7.tar.gz` | 12,962 | `81f62a48eba8d73a400dad06619057d9e9b0f9d0fbfaa8c18f055a0710ac6dff` |

The Python package ships the conformance vectors (`ncp/vectors.json`) for `python -m ncp conformance`. Those vectors make up most of its size.

- With the same tools (see below), a rebuild from any commit with the same package files and lockfiles gives the same five files.
- The crate archive was made from a copy outside Git. `cargo publish` from the tagged commit adds `.cargo_vcs_info.json`, with the commit, so the published archive differs from this one by that file.
- The crate `sepahead-ncp-zenoh` depends on `sepahead-ncp-core` from the registry, so it can be packaged and published only after `sepahead-ncp-core` is.

The checksums are in [`evidence/release/ncp-2.0.0/SHA256SUMS`](../../evidence/release/ncp-2.0.0/SHA256SUMS).

## Build environment

- Host: Apple M4 Max running macOS 26.5.1
- Python: 3.15.0 with pinned `build` 1.6.1 and `setuptools` 84.1.0
- Rust: 1.99.1 with Cargo 1.99.1

## Dependencies

[`evidence/release/ncp-2.0.0/dependencies.json`](../../evidence/release/ncp-2.0.0/dependencies.json) lists every resolved Rust package of both crates with its version, source, checksum, and license. It also lists the requirements of both Python packages.

The packages require compatible ranges (such as `serde` 1.0.230 or later 1.x) rather than exact pins. An exact pin in a library breaks consumers whose other dependencies need a newer release. Lockfiles pin the exact versions tested in checks and artifacts, and `dependencies.json` records them.

- `sepahead-ncp` requires only Python 3.11 or later.
- `sepahead-ncp-zenoh` (Python) requires `sepahead-ncp` 2.0.0rc7 or later 2.x and `eclipse-zenoh` 1.10.2 or later 1.x (EPL-2.0 OR Apache-2.0). Tests use 1.10.2.
- `sepahead-ncp-core` uses five direct crates: `getrandom` 0.3.4, `serde` 1.0.230, `serde_json` 1.0.157, `sha2` 0.11.1, and `socket2` 0.6.5 (29 resolved packages total). Each package permits MIT or Apache-2.0, and `unicode-ident` also permits Unicode-3.0. Three crates (`r-efi`, `wasip2`, and `wit-bindgen`) build only for UEFI and WASI targets.
- `sepahead-ncp-zenoh` (Rust) resolves 312 packages with Zenoh 1.10.2. Zenoh crates use EPL-2.0 OR Apache-2.0, `webpki-roots` uses CDLA-Permissive-2.0, and `option-ext` 0.2.0 (via `dirs`) uses MPL-2.0, which requires changed distributed files to stay available as source. All other crates use permissive licenses (MIT, Apache-2.0, BSD, ISC, or Zlib).
- The binding lockfile holds `lz4_flex` 0.10.0 via `zenoh-transport`. Advisory GHSA-vvp9-7p8x-rfvv (RUSTSEC-2026-0041) affects decompression under `transport_compression`. This binding does not enable `transport_compression`.
- `scripts/check_ncp2_advisories.sh` checks both Rust lockfiles against RustSec for advisories, licenses, sources, and banned features. The core crate has zero exceptions. The binding has five exceptions because Zenoh 1.10.2 is the latest 1.x release: the banned-feature advisory above and four unmaintained notices without vulnerabilities (`paste`, `unsafe-libyaml`, `rustls-pemfile`, and `humantime`).

## Checks

The recorded commit passed three local checks on macOS:

- The NCP 2 gate (`scripts/check_ncp2.sh`): rules, requirements map, both SDKs, shared vectors, exhaustive Python and Rust model checks with mutants, Lean-to-SDK owner and client/transcript oracles, 48 Lean 4 proofs with `leanchecker` and 51 mutants, modular composition, and 200,000 differential fuzz frames.
- The Zenoh gate (`scripts/check_ncp2_zenoh.sh`).
- The reproducible release build check of versions, license texts, and README links.

Hosted CI runs `NCP 2` and `NCP 2 Zenoh binding` on Linux and macOS on each push.

## Gates for the tag

Each gate is PASS, with its evidence, NOT RUN, or OPEN, which is a decision of the owner. Local evidence is not independent evidence.

| Gate | State |
| --- | --- |
| Both NCP 2 gates on this computer (macOS) | PASS on 15 December 2026 (`scripts/check_ncp2.sh`, `scripts/check_ncp2_zenoh.sh`), including 48 de-obfuscated Lean proofs (`leanchecker --fresh Audit`, 51/51 mutants), Python core/lockstep/rounds model checks, compiled Rust model check, Lean-to-SDK owner & client/transcript oracles, and 200k differential fuzz frames |
| Both NCP 2 gates on Linux and macOS in hosted CI | The workflows `NCP 2` and `NCP 2 Zenoh binding` run them on each push; the run of the tagged commit is the evidence |
| Reproducible release build | Last rebuilt on 14 December 2026 (`2.0.0rc7` / `2.0.0-rc.7`, section "Artifacts"). **NOT RUN** for final `2.0.0` launch packages (deferred by owner decision pending co-authors and freeze scope) |
| Advisories, licenses, and sources of both Rust lockfiles | PASS on this computer on 15 December 2026 (`scripts/check_ncp2_advisories.sh`, section "Dependencies"); the workflow `NCP 2 advisories` repeats the check on each change and every week, and its run at the tagged commit is the evidence for the tag |
| Fault campaign on the revision that the tag names | PASS on this computer at commits `c07127c` and `93fa84a` (`worktree_clean = true`): protocol 10 (4,560 trials over Unix domain sockets and TCP, E1–E8 hold) and protocol 12 (4,170 pipe fault trials + 9 bounded soaks totaling 6.6M calls, +0.00% Rust/Py-Py RSS growth, E1–E9 hold; [fault campaign](../../benchmarks/fault-campaign/README.md#protocol-12-pipes-and-bounded-soaks-on-the-december-2026-sdks)) |
| Benchmarks on the revision that the tag names | PASS on this computer at commits `c07127c` and `93fa84a` (`worktree_clean = true`): comparison protocol 6 (420 runs: 9.7 µs Rust, 34.5 µs Python at 0 spikes/call; H1–H4, R2, R3 hold; H5 8/9 and R1 fail on block overlap against plain HTTP at 1,788 spikes/call, 21 KiB), [equivalent-semantics baseline](../../benchmarks/equivalent-baseline/README.md) (192 runs), [speed bisection run 3](../../benchmarks/comparison/speed-by-revision/README.md#third-run) (Python 35.6 µs, 0.913x of protocol 2), [multi-agent protocol 2](../../benchmarks/multi-agent/README.md#results-of-protocol-2-december-2026-sdks) (390 runs, 0 disturbed, Rust `Rounds` 749.5 µs at 64 agents / 4.03 ms at 256 agents, R6 holds), and [NEST step-timing protocol 6](../../benchmarks/nest-campaign/README.md#in-short-protocol-6-and-content-protocol-5-december-2026-sdks) (774 runs, 0 disturbed, 23.3–34.0 µs Rust / 46.9–66.5 µs Python per 1 ms step, G1/G2/G4–G7 hold) |
| Fault campaign on the Zenoh binding, with owner restarts, session expiry, delayed and repeated `open`, and replayed frames | PASS on this computer at commit `c07127c` (`worktree_clean = true`): protocol 11, 960 trials including two simultaneous faults, E1–E4 and Z1–Z2 all hold, 840/840 network-only trials completed ([fault campaign](../../benchmarks/fault-campaign/README.md#results-of-protocols-10-and-11)). Session expiry is covered by the binding's tests |
| Benchmark of the Zenoh binding | PASS on this computer at commit `c07127c` (`worktree_clean = true`): 120 runs across Rust, Python, and cross-language Rust/Python over loopback TCP peer mode (65.1 µs Rust Zenoh, +12.5 µs / 1.24x over raw Zenoh + SHA-256 at 0 spikes/call; 1.03x at 1 MiB / 87,381 spikes/call; [Zenoh benchmark](../../benchmarks/zenoh-benchmark/README.md)) |
| A consumer of the exchange over the byte-stream binding | PASS: CREBAIN's closed loop and NEST controller on revision 4 (CREBAIN `a1df34c`) |
| A consumer of streams, of the Zenoh binding, of contract schemas, of authenticated frames, of feature operations, of decline reasons, and of each profile | NOT RUN: none uses them yet |
| Model check of the lockstep profile | PASS with one fault for revision 5, in the NCP 2 gate (`model/lockstep.py`, 565,424 worlds, 17/17 mutants). Two faults: PASS on the December 2026 optimized SDKs at commit `9ae9aa6` (`13,621,815` worlds, `36,363,645` transitions; [`model/README.md`](../../model/README.md)). Unbounded Lean 4 proofs (`LockstepOpenReadOnly`, `LockstepTermMonotonic`, `LockstepTermReuse`, `LockstepStepGuard`, `LockstepJudgeTruthful`, `LockstepFence`) pass in `formal/` |
| Exact content with NEST on the revision that the tag names | PASS on this computer at commit `c07127c` (`worktree_clean = true`): content protocol 5, 216 trials across eight networks of seven NEST neuron models; 66,165,804 spikes (5,071,542 off-grid) and 172,713,600 float64 Vm samples exact bit for bit across Python and Rust hosts (K1, K2, V1, V2, S1, K3 hold; [NEST campaign](../../benchmarks/nest-campaign/README.md#results-of-content-protocol-5)) |
| Model check of the rounds profile | PASS in the NCP 2 gate: `model/rounds.py` (1,862 reachable worlds, 3,603 transitions, R1–R9 hold, 12/12 mutants) and compiled Rust `rust_model_check.rs` (36,352 worlds at `faults <= 3`, 3/3 mutants), plus unbounded Lean 4 proofs (`RoundsDeterministicOrder`, `RoundsRecordAgreement`, `RoundsExclusionPermanent`, `RoundsFailureFinal`, `RoundsBarrier`, `RoundsReachable`) |
| An implementation by another author | NOT RUN |
| External review | NOT RUN |
| Signatures, SBOM, and provenance of the published files | NOT RUN |
| Which parts the tag freezes | OPEN. The advisory design review of revision 6 recommends a freeze of the exercised core, with streams, the Zenoh binding, schemas, the key and TLS guidance, and both profiles provisional, each with its own revision. Revision 7 adds the text that it asked for before a freeze ([migration plan](../design/NCP-2-MIGRATION.md#open-work-after-revision-7)) |

## Owner steps

1. Decide which gates must pass before the tag and which parts the tag freezes.
2. In one commit, change all four package versions and the Python implementation string from the release candidate to `2.0.0`.
3. Run both NCP 2 gates and the release build, update the artifact table, and tag that commit `v2.0.0`. (NCP 1 wire releases used `v0.x`, `v1.0.0` remains reserved for the unreleased wire-1.0 candidate, and the local SDK used `sdk-v1.0.x`.)
4. In a clean checkout of the tag, run `python3 scripts/build_ncp2_release.py OUT --python PYTHON` with `build` 1.6.1 and compare `OUT/SHA256SUMS` with [`evidence/release/ncp-2.0.0/SHA256SUMS`](../../evidence/release/ncp-2.0.0/SHA256SUMS).
5. Publish the Python packages to PyPI (`sepahead-ncp` before `sepahead-ncp-zenoh`).
6. Publish the Rust crates to crates.io (`cargo publish` in `rust/`, then in `bindings/zenoh/rust/`).

## Not part of this release

- Consumers move from NCP 1 to NCP 2 one at a time ([migration plan](../design/NCP-2-MIGRATION.md)). NCP 1 stays on the main branch until the last consumer moves.
- Final `2.0.0` launch packages are not created yet. Release-candidate versions stay at `2.0.0rc7` and `2.0.0-rc.7` until the owner finalizes co-authors and freeze scope.
