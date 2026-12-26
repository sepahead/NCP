# NCP 2.0.0 release record

Status: prepared on 11 November 2026, rebuilt on 17 and 19 November 2026, updated on 15 December 2026, and refreshed on 26 December 2026. The 26 December 2026 update removes legacy NCP 1 surfaces from `main` (preserved in Git history and tags), updates NCP 2 dependencies and workflow pins, refactors both SDKs and Zenoh bindings without wire changes, and refreshes the reproducible RC7 build records. Release-candidate versions stay at `2.0.0rc7` (Python) and `2.0.0-rc.7` (Rust). Final `2.0.0` launch packages are not built yet pending owner co-author and freeze decisions. Tagging and publication are owner actions. The tagged commit changes versions to `2.0.0`, and the owner rebuilds archives from that commit (section "Owner steps").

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
| `sepahead-ncp-core-2.0.0-rc.7.crate` | 100,954 | `48166d4697135aa017e7eb47def93d0df6356a78d9ee7326095ce36ca48ffc9f` |
| `sepahead_ncp-2.0.0rc7-py3-none-any.whl` | 129,610 | `9f40784b86696d18b70e71a6d0dde84fe0f9ec27ddefd77674dc2251d532d23d` |
| `sepahead_ncp-2.0.0rc7.tar.gz` | 125,976 | `943d6358ef4fc0dad483c7c8cf6f78d04732bf29f21e13f80a068879fd69b375` |
| `sepahead_ncp_zenoh-2.0.0rc7-py3-none-any.whl` | 14,278 | `69c879a64268fa4697e38eb2bb94b49fd01c66b367c1898f8e3787a333c387da` |
| `sepahead_ncp_zenoh-2.0.0rc7.tar.gz` | 13,034 | `18fc54fe26590639f9a09117248718e6084e1141a6ac366d525e92d9ac1c09ae` |

The Python package ships the conformance vectors (`ncp/vectors.json`) for `python -m ncp conformance`. Those vectors make up most of its size.

- With the same tools (see below), a rebuild from any commit with the same package files and lockfiles gives the same five files.
- The crate archive was made from a copy outside Git. `cargo publish` from the tagged commit adds `.cargo_vcs_info.json`, with the commit, so the published archive differs from this one by that file.
- The crate `sepahead-ncp-zenoh` depends on `sepahead-ncp-core` from the registry, so it can be packaged and published only after `sepahead-ncp-core` is.

The checksums are in [`evidence/release/ncp-2.0.0/SHA256SUMS`](../../evidence/release/ncp-2.0.0/SHA256SUMS).

## Build environment

- Host: Apple M4 Max running macOS 26.5.1
- Python: 3.14.0 with pinned `build` 1.6.1 and `setuptools` 84.2.1
- Rust: 1.99.1 with Cargo 1.99.1

## Dependencies

[`evidence/release/ncp-2.0.0/dependencies.json`](../../evidence/release/ncp-2.0.0/dependencies.json) lists every resolved Rust package of both crates with its version, source, checksum, and license. It also lists the requirements of both Python packages.

The packages require compatible ranges (such as `serde` 1.0.230 or later 1.x) rather than exact pins. An exact pin in a library breaks consumers whose other dependencies need a newer release. Lockfiles pin the exact versions tested in checks and artifacts, and `dependencies.json` records them.

- `sepahead-ncp` requires only Python 3.11 or later.
- `sepahead-ncp-zenoh` (Python) requires `sepahead-ncp` 2.0.0rc7 or later 2.x and `eclipse-zenoh` 1.10.2 or later 1.x (EPL-2.0 OR Apache-2.0). Tests use 1.10.2.
- `sepahead-ncp-core` uses five direct crates: `getrandom` 0.4.4, `serde` 1.0.230, `serde_json` 1.0.157, `sha2` 0.11.3, and `socket2` 0.6.7 (27 resolved packages total). Each package permits MIT or Apache-2.0, and `unicode-ident` also permits Unicode-3.0. One crate (`r-efi` 7.2.0) builds only for UEFI targets.
- `sepahead-ncp-zenoh` (Rust) resolves 317 packages with Zenoh 1.10.2. Zenoh crates use EPL-2.0 OR Apache-2.0, `webpki-roots` uses CDLA-Permissive-2.0, and `option-ext` 0.2.0 (via `dirs`) uses MPL-2.0, which requires changed distributed files to stay available as source. All other crates use permissive licenses (MIT, Apache-2.0, BSD, ISC, or Zlib).
- The binding lockfile holds `lz4_flex` 0.10.0 via `zenoh-transport`. Advisory GHSA-vvp9-7p8x-rfvv (RUSTSEC-2026-0041) affects decompression under `transport_compression`. This binding does not enable `transport_compression`.
- `scripts/check_ncp2_advisories.sh` checks both Rust lockfiles against RustSec for advisories, licenses, sources, and banned features. The core crate has zero exceptions. The binding has five exceptions because Zenoh 1.10.2 is the latest 1.x release: the banned-feature advisory above and four unmaintained notices without vulnerabilities (`paste`, `unsafe-libyaml`, `rustls-pemfile`, and `humantime`).

## Checks

The recorded commit passed three local checks on macOS:

- The [NCP 2 gate](../../scripts/check_ncp2.sh) checks rules, shared vectors, both SDKs, the compiled model and bounded searches. Rust uses examples for the two profiles. The [48 protocol claims and six further results](../../formal/README.md) concern models. They use only `propext`, `Classical.choice` and `Quot.sound` among axioms. The fresh checker replays `AllProofs`. Each of 51 selected model changes affects its target proof. Rule 5.7 still requires evidence before retaining a history after restart. The gate also checks recorded measurements. [Evidence, corrections and limits](../NCP-2-EVIDENCE.md)
- The Zenoh gate (`scripts/check_ncp2_zenoh.sh`).
- The reproducible release build check of versions, license texts, and README links.

The hosted workflows select changes by path. Check each required workflow on the exact proposed release source.

## Gates for the tag

The 15 December builds and checks retain their original scope. The [19 December review](../NCP-2-EVIDENCE.md) corrects the restart model, execution checks and counts. A historical pass grants no result on an unbuilt package.

Each gate is PASS, with its evidence, NOT RUN, or OPEN, which is a decision of the owner. Local evidence is not independent evidence.

| Gate | State |
| --- | --- |
| Both NCP 2 gates on this computer (macOS) | PASS on 26 December 2026 (`scripts/check_ncp2.sh`, `scripts/check_ncp2_zenoh.sh`), including 48 de-obfuscated Lean proofs (`leanchecker --fresh Audit`, 51/51 mutants), Python core/lockstep/rounds model checks, compiled Rust model check, Lean-to-SDK owner & client/transcript oracles, and 200k differential fuzz frames |
| Both NCP 2 gates on Linux and macOS in hosted CI | Open for the final release. Check the exact tag candidate. |
| Reproducible release build | Rebuilt on 26 December 2026 (`2.0.0rc7` / `2.0.0-rc.7`, section "Artifacts"). **NOT RUN** for final `2.0.0` launch packages (deferred by owner decision pending co-authors and freeze scope) |
| Advisories, licenses, and sources of both Rust lockfiles | PASS on this computer on 26 December 2026 (`scripts/check_ncp2_advisories.sh`, RustSec `bc59f0e1`, section "Dependencies"); the workflow `NCP 2 advisories` repeats the check on each change and every week, and its run at the tagged commit is the evidence for the tag |
| Fault campaign on the revision that the tag names | Open. Earlier sources `c07127c` and `93fa84a` only. Protocols 10 to 12 have 9,690 trials. Of these, 360 tested the owner after a client died. Of 9,330 step schedules, 841 have no step report. The logs show 3,611 starts for 4,296 uncertain steps and no contradictory verdict in the recorded cases. Nine separate long runs have 6.6 million calls. |
| Benchmarks on the revision that the tag names | Open. The December records measure `c07127c` and `93fa84a`. The wall time test G3 and comparisons H5 and R1 failed. [Details](../NCP-2-EVIDENCE.md) |
| Fault campaign on the Zenoh binding, with owner restarts, session expiry, delayed and repeated `open`, and replayed frames | PASS on this computer at commit `c07127c` (`worktree_clean = true`): protocol 11, 960 trials including two simultaneous faults, E1–E4 and Z1–Z2 all hold, 840/840 network-only trials completed ([fault campaign](../../benchmarks/fault-campaign/README.md#results-of-protocols-10-and-11)). Session expiry is covered by the binding's tests |
| Benchmark of the Zenoh binding | PASS on this computer at commit `c07127c` (`worktree_clean = true`): 120 runs across Rust, Python, and cross-language Rust/Python over loopback TCP peer mode (65.1 µs Rust Zenoh, +12.5 µs / 1.24x over raw Zenoh + SHA-256 at 0 spikes/call; 1.03x at 1 MiB / 87,381 spikes/call; [Zenoh benchmark](../../benchmarks/zenoh-benchmark/README.md)) |
| A consumer of the exchange over the byte-stream binding | PASS: CREBAIN's closed loop and NEST controller on revision 4 (CREBAIN `a1df34c`) |
| A consumer of streams, of the Zenoh binding, of contract schemas, of authenticated frames, of feature operations, of decline reasons, and of each profile | NOT RUN: none uses them yet |
| Model check of the lockstep profile | Bounded Python check. One fault gives 565,424 states. Two faults give 13,621,815 states and 36,362,645 transitions. Separate Rust scenarios. |
| Exact content with NEST on the revision that the tag names | Open. At `c07127c` each of two hosts matched 33,082,902 reference spikes and 86,356,800 voltage samples in 216 trials. In 5,071,542 reference spikes the offset bits differed from positive zero. The test compared whole runs with multiplicities. It did not check which reply carried each event. |
| Model check of the rounds profile | The Python search covers 1,862 states and 3,603 transitions. Twelve changes violate the expected conditions. Eight Rust scenarios supplement this search. [Boundaries](../../model/README.md) |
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

- Legacy NCP 1 code and documentation left `main` on 26 December 2026. Historical commits and tags (`v0.8.0`, `sdk-v1.0.0`, `sdk-v1.0.1`) keep those sources reachable for consumers that still pin them ([migration plan](../design/NCP-2-MIGRATION.md)).
- Final `2.0.0` launch packages are not created yet. Release-candidate versions stay at `2.0.0rc7` and `2.0.0-rc.7` until the owner finalizes co-authors and freeze scope.
