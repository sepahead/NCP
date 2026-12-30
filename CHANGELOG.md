# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Correction to earlier comparisons, 29 December 2026

- [Recalculate 840 scheduled runs](docs/NCP-2-EVIDENCE.md#e09-one-pipe-case-and-twelve-ratios). The November summary confused one pipe case with a median across cases.
  The Python ratio for a checked pipe with zero spikes was 1.69, not 1.50. The corresponding Rust ratio was 1.22.
  Outside NCP 2, 49 of 100 configurations moved by more than 3%. These are not RC8 measurements.
- Correct the remaining [design-table percentiles](docs/NCP-2-EVIDENCE.md#e06-incorrect-published-percentiles). Count each shared NEST reference once.
  Keep all schedules, measurements and failed criteria unchanged.
- Distinguish a start from a usable observation, a recording from delivery and a lease check from a completion deadline.

### NCP 2 simulator evidence, 28 December 2026

- Check [RC8 Python and Rust owners](benchmarks/nest-campaign/gap-owner/README.md) against direct NEST 3.10.0 and 3.11.0. Retain the precise event rows and the complete electrical-coupling runs. Neither check changes the SDK or wire.
- Show [four layouts, one precise spike and one measured voltage response](docs/NCP-2-NEST.md). Distinguish a NEST worker from a scheduler worker and an electrical synapse from delayed feedback.

### NCP 2 revision 8, 27 December 2026

- Document the [module boundaries](docs/NCP-2-MODULES.md). Check package dependencies, ordinary exchange paths and six forbidden changes. Keep the offline analysis out of both SDKs.
- Run the [Engram and CREBAIN loop](benchmarks/application-loop/RESULTS.md) without development overrides. Compare four layouts per NEST build and stop on a reply hidden after recording. Add a simulator-free reader for 94 recordings.
- Add the [simulated command export study](benchmarks/route-evidence/README.md), a six-bit field for one grouped-error model, a checked lower bound, 120 recordings and independent readback. This is not a wire extension.
- Find the Rust ledger probe's dependencies in the locked Cargo output when libraries use separate directories. Keep the Zenoh test module after the implementation. These changes affect the gates, not the core SDKs.
- Keep wire version 2. Mark the candidate `2.0.0rc8` in Python and `2.0.0-rc.8` in Rust. No tag or publication.
- Keep a reply or retire the opening after a callback. Fix repeated starts, false declines, closing an outstanding split call, and wrong-version notices. Handle noncontiguous and empty array inputs.
- Separate observed clocks from checkpoints. Preserve typed inputs and member order in Rounds. Release membership before terminal delivery without discarding replay evidence.
- Track distinct openings in a transcript. Keep the single-opening historical exception for version 1 recordings, not for live exchanges.
- Add checked calls, a bounded producer queue, an owner-side admission lease and ordered routing for multiple simulations. Add optional iceoryx2 exchanges and pre-opening selection. A Zenoh attempt now has one response budget across ignored traffic.
- Extend the Lean model, executable comparisons and adverse controls. Add a Go witness for a subset of the exchange. Compare Python and Rust NCP owners with PyNEST and test a separate MUSIC link by cell and event time.
- Keep the original studies and unsuccessful predictions. Add a replay of 1,575 selected uncertain reports, matched measurement plans and fresh-source qualification tools.
- Check selected dependency graphs and prepare unsigned Rust source inventories. A disabled compression feature is not an upstream fix. See the [release record](docs/release/NCP-2.0.0.md).

### NCP 2 streamline, package updates, and SDK refactoring, 26 December 2026

- Remove legacy NCP 1 surfaces (`local/`, `ncp-core/`, `ncp-cpp/`, `ncp-gateway/`, `ncp-python/`,
  `ncp-ts/`, `ncp-zenoh/`, `proto/`, `schemas/`, `contract/`, `docs/local-v1/`, legacy workflows,
  and legacy scripts) from `main`. Historical NCP 1 code stays in Git history and under the tags
  `v0.8.0`, `sdk-v1.0.0`, and `sdk-v1.0.1`.
- Update NCP 2 dependencies and workflow pins: `getrandom` 0.4.4 (reducing `sepahead-ncp-core`
  from 29 to 27 resolved crates), `sha2` 0.11.3, `socket2` 0.6.7, Zenoh transitive lockfile crates,
  `setuptools` 84.2.1, CI `numpy` 2.5.5, pinned GitHub Actions SHAs, and a repository hygiene job
  in `.github/workflows/ncp2.yml`.
- Refactor the Rust SDK and Zenoh binding without wire changes: single-pass frame validation and
  single-pass transcript verification, stack-linked zero-allocation schema paths, `O(log N)`
  contract operation lookup, static-dispatch `StreamListener` transport abstraction, three socket
  file descriptors per stream connection instead of four, and zero `clippy::redundant_clone`,
  `clippy::needless_collect`, `clippy::manual_let_else`, or rustdoc warnings.
- Refactor the Python SDK and Zenoh binding without wire or hot-path call-count regressions:
  replace 11 parallel transcript verification tables with `_SessionState` and `_Verifier`, check
  request bounds before frame assembly and hashing, migrate `Executed` to `enum.StrEnum`, add
  `TypeGuard[str]` narrowing, and reach zero `ruff` and zero `mypy` issues across all 15 source
  modules.
- Refresh the reproducible `2.0.0rc7` / `2.0.0-rc.7` build records in `evidence/release/ncp-2.0.0/`
  and `docs/release/NCP-2.0.0.md`. No package version was bumped, tagged, or published.

### Publication and build dependencies, 22 December 2026

- The proposed pypdf 6.21.4 update still falls in the
  [affected range](https://github.com/advisories/GHSA-vxwm-8m4v-3m2w).
  Pin the [7.4.2 wheel](https://pypi.org/project/pypdf/7.4.2/) for the publication check.
  Run `scripts/check_ncp_system_design_pdf.sh --check` to compare bytes.
  Run it again with `--cross-toolchain` and the installed reader in
  `NCP_PUBLICATION_PYTHON` to test the parser. The 29 controls, mathematical text
  and 15 ordered diagrams passed with ordinary and optimized Python 3.12.
- Test Pillow 13.0.0 for the four historical plots. For the optional earlier
  guide use its tested environment (`docs/local-v1/requirements-docs-tested.txt`,
  archived in Git history) with Python 3.13.7, including svglib 2.3.1 and pypdf 7.4.2.
  The eight pages retain the same extracted text. The new rendering differs
  in glyph placement. The archived PDF and its previous build at `479ae41`
  remain identifiable. The optional guide describes an earlier profile.
- Build the standalone Python package with setuptools 84.1.0.
  The build runs without isolation after installing its own tool list.
  Updating only the package manifest left the previous builder in that list.
  Check both inputs and retain the reference at `8346549`.
  Of 21 files, 18 must still match exactly. The other three must match
  the two earlier Rust dependency edits and the single Python builder edit.
  Reject extra edits, including an altered build requirement.
- Test rustls 0.23.46 in the separate ingress prototype. None of these changes
  alters the NCP 2 wire, its SDKs or a published package.

### NCP 2 evidence and simulation records, 19 December 2026

- [The review](docs/NCP-2-EVIDENCE.md) traces eight findings to their inputs and
  downstream claims. The revision 7 wire format remains unchanged.
- Register the figure generator and refresh the shared inventories. Their dependency
  check rejected the withdrawn `pin-project-lite` 0.2.17 in the root lockfile.
  Update that pin to 0.2.19. The current policy check also requires `serde_json`
  1.0.157 in the three workspaces it checks together (root, local and ADR examples).
  Retain the check, historical tags, protocol rules and both NCP 2 lockfiles.
- Select a real saved state in the Lean Lockstep model. The six [additional proofs](formal/Projection.lean)
  cover the effect of deleting proof records and the need for fresh history on restart.
  Remove temporary proof placeholders from mutant analysis. Require stock replay and
  the target diagnostics. The quick mode cannot report completion of the full check.
- Check the Rust client's actual timeout verdict. Stop accepting empty checks, missing
  results, type coercions, state exhaustion and silent skips. A command without a stop
  interface reports partial coverage. [The searches](model/README.md) give the exact bounds.
- Correct 67 percentiles, the number of Lockstep transitions, the distinct fault
  denominators and the offset counts. Check the original schedules and regenerate
  the two timing tables. Preserve the failures of H5, R1 and G3.
- [Compare each reply](benchmarks/nest-campaign/step-replay/README.md) on 576 matched
  trials with eight seeds per setting. The two clients matched every stepped device
  observation. The [MUSIC comparison](benchmarks/nest-campaign/music-threads/README.md)
  retains 64 event records and a separate figure. In this build 48 runs differed.
  Neither result establishes a speed advantage or real-time delivery.

### NCP 2: December 2026 hardening, formal-proof expansion, benchmarks, and unified publication figures

- **Formal verification expanded and de-obfuscated (`formal/`):** 48 kernel-checked Lean 4 claims
  (`leanchecker --fresh Audit` clean, `{propext, Classical.choice, Quot.sound}` only) covering the
  core owner and client, nameless byte-stream notices, bounded retries, offline transcript
  verification, unbounded Lockstep (with explicit `SafeRestarts` precondition and constructive
  counterexamples `LockstepTermReuse` and `unsafe_reuse_false_notRun`), and unbounded N-member
  Rounds. All 51 of 51 adversarial Lean mutants fail their target proofs.
- **Modular channel parity and Rust `Rounds` profile:** added `rust/src/rounds.rs` (full parity
  with Python `Rounds`), composable channel abstractions (`MemoryChannel`, `TappedChannel`,
  `Box<dyn Channel>`, `serve_channel`) across both SDKs, `model/rounds.py` (1,862 worlds, 12/12
  mutants), `rust/examples/rust_model_check.rs` (originally 36,352 compiled Rust worlds at `faults <= 3`,
  superseded by [35,947 after correcting the check](docs/NCP-2-EVIDENCE.md#e03-a-false-timeout-verdict-passed-the-rust-model-check),
  3/3 mutants), and `test_oracle.py` (24 cross-SDK client and transcript oracle checks).
- **December 2026 speed recovery (`3d9e213`):** hot-path optimizations in the Python SDK reduced
  Python calls per exchange from 292 (and 248 after `9df6b71`) to 162 without changing wire rules
  or pure immutable state machines. In the third speed bisection, Python dropped to 35.6 µs
  (0.913 times the selected median or 0.909 times the full median of pre-rev-1 protocol 2) and Rust dropped to 9.5 µs.
- **Refreshed empirical campaigns on clean commit `c07127c`:**
  - Comparison protocol 6 (420 runs): 9.7 µs Rust and 34.5 µs Python at 0 spikes per call; H1–H4,
    R2 and R3 hold. H5 (8/9) and R1 fail on two reversals against plain HTTP/1.1 at 1,788 spikes
    per call (21 KiB).
  - Equivalent-semantics layered baseline (192 runs): direct measurement of NCP 2 against plain
    raw transport, raw + SHA-256, and raw + SHA-256 + framing + session/reply cache + transcript.
  - Zenoh binding benchmark (120 runs): 65.1 µs Rust Zenoh (+12.5 µs, 1.24x over raw Zenoh +
    SHA-256 at 0 spikes per call; 1.03x at 1 MiB / 87,381 spikes per call).
  - Fault protocols 10 (4,560 trials over Unix sockets and TCP), 11 (960 trials over Zenoh), and
    12 (commit `93fa84a`: 4,170 pipe fault trials plus 9 bounded soaks totaling 6.6M calls with
    +0.00% Rust–Rust and Python–Python RSS growth). No recorded verdict contradicted the
    start log. Of 9,690 trials, 360 tested the owner after a client kill. Another 841
    yielded no step report. E9 applies only to protocol 12 in this set.
  - NEST exact-content protocol 5 (216 trials across eight networks of seven NEST neuron models):
    Each client matched 33,082,902 spikes (5,071,542 offsets differing in bits from
    positive zero) and 86,356,800 float64 voltage readings.
  - NEST step-timing protocol 6 (commit `93fa84a`, 774 of 774 runs, 0 disturbed): 23.3–34.0 µs
    (Rust) and 46.9–66.5 µs (Python) per 1 ms Brunel step, 39.1–130.7 µs full spikes per step,
    G1/G2/G4–G7 hold. G3 failed at 264.010 µs against the 150 µs wall time limit.
  - Multi-agent protocol 2 (commit `93fa84a`, 390 of 390 runs, 0 disturbed): adds Rust `Rounds`
    (`ncp::Rounds`, 749.5 µs at 64 agents and 4.03 ms at 256 agents, 2.09–4.00x faster than Python
    `Rounds` with bit-exact 64-hex SHA-256 `final_state` parity, R6 holds), Rust `split` 644.5 µs
    at 256 owners, Python `call_all` 733.9 µs at 64 owners, and MPI rank-0 overhead <= 3.4 µs up
    to 1,788 spikes per call.
  - Two-fault Lockstep exhaustive model check refreshed on the December 2026 optimized Python SDK
    (commit `9ae9aa6`): 13,621,815 reachable worlds and 36,362,645 transitions, S1–S7, L1, and
    progress all hold.
- **Computational neuroscience comparison, unified figures, and STE alignment:** expanded
  `docs/design/NCP-2-COMPARISON.md` with primary-source comparisons against MUSIC, HBP/EBRAINS
  NRP-core, TVB–NEST, Blue Brain ZeroEQ/Monsteer/Brion and SONATA, CoreNEURON/Neurodamus, Arbor,
  NEST Server/Desktop/Insite, and PyNN; unified all 86 NCP 2 diagrams, executive figures, and
  benchmark plots to one publication palette and explicit spikes-per-call notation; aligned
  maintained NCP 2 documentation to the STE-aligned repository style profile (`DOCUMENTATION_STYLE.md`).

### NCP 2: checks after revision 7 (no wire change)

- The evidence ran again with the speed changes of `9df6b71`, from the clean commit `47a61a4`, by
  protocols fixed and pushed before their runs (`7a9d7a9`). Every correctness result held:
  fault-campaign protocol 8 (4,560 trials over Unix domain sockets and TCP, E1 to E8), protocol 9
  (960 trials over Zenoh, E1 to E4, Z1, Z2), and NEST content protocol 4 (216 trials, 66,165,804
  spikes and 172,713,600 samples bit for bit, the same totals as content protocol 3).
- Comparison protocol 5 (420 runs, none disturbed): R2, R3, S1, and S2 hold. R1 does not, because
  in Python HTTP/1.1 was faster than NCP 2 over a pipe at 1788 spikes. A small call took 9.9 µs in
  Rust and 52.4 µs in Python (protocol 3: 11.0 and 65.6 µs). The ratios to protocol 3 include a
  change of the power source: protocol 3 ran on battery and protocol 5 on the adapter.
- A second run of the speed bisection, with all nine commits in alternating rounds: the speed
  changes take Python from 60.0 to 53.6 µs (revision 2: 37.1 µs) and remove 47 of the 99 function
  calls that revisions 3 to 7 added. In Rust, they have no measurable effect (9.8 µs, revision 2:
  9.0 µs). Correction: the commit message of `9df6b71` says that the Rust time returned to that of
  revision 2. That was a quick test of ten rounds. The bisection does not confirm it.
- The README gains a section "Why NCP 2 exists", which states the four failures that NCP 2
  prevents with their evidence and its cost, and a section "Further work" at its end, which lists
  all work that remains. Its call-time tables now give protocol 5. The `ncp2-why` diagram gives
  the times of protocol 5, and no longer says that NCP 2 has the fastest small call in Python: it
  is as fast as ZeroMQ there. The status document, the guide, the comparison document, the design
  record, the migration plan, the release record, the known limitations, and AGENTS.md follow.
- `analyze.py` names the SDKs of protocol 5 in the source line of its figures.
- Faster SDKs without a change of the frame format, of a rule, or of a verdict. The speed
  bisection found the cost of revision 3 in work that each call did and did not need:
  - Python: the client and the owner build the next state with its constructor instead of
    `dataclasses.replace`. A check at import keeps the order of the fields.
  - Python and Rust: an owner and a client build an event only for an observer that uses it. The
    default observer uses only `application_error` and `server_error`. Rust observers gain the
    provided method `Observer::wants`, which is `true` unless an observer overrides it.
  - Rust: the client copies the body of a response only for an outcome other than `ok`, and the
    client and the owner make the next state without a copy of the outstanding request or of the
    old kept response.
  - Python: the frame decoder parses a frame a second time only when `-0` can be a JSON number,
    at the start or after `:`, `,`, or `[`. Before, a session identifier with a UUID group that
    starts with `0` caused a second parse of every frame in about 4 percent of sessions.

  In one process, a Python exchange of client and owner took 24.3 µs instead of 29.0 µs (revision
  2: 18.5 µs). Over a pipe, in ten alternating rounds, a small call took 52.8 µs instead of
  60.6 µs in Python and 9.2 µs instead of 9.6 µs in Rust. New tests check the -0 rule and that an
  observer still gets every event. Both NCP 2 gates pass.
- The release artifacts are rebuilt for the speed changes. Two builds gave the same files. The
  Python core packages and the Rust core crate changed, and the Zenoh packages did not.
- New document [`docs/NCP-2-STATUS.md`](docs/NCP-2-STATUS.md): the state of NCP 2 in plain words.
  NCP 2 is a release candidate, not final and not ready for production use. It lists the
  evidence and its limits, what blocks the tag, what production use needs after the tag, and
  why revision 7 is slower than the SDKs of comparison protocol 2.
- Speed bisection by revision (`benchmarks/comparison/speed-by-revision`, a diagnostic fixed
  before its runs, not a preregistered protocol): 320 alternating runs of the SDKs of protocol 2
  and of revisions 1 to 7, none disturbed. Revision 3 adds 0.9 of the 1.0 µs in Rust and 19.6 of
  the 24.7 µs in Python, and 92 Python function calls to each exchange. Revision 3 rebuilt both
  SDKs around pure state machines, so that the model check and the conformance check drive the
  real code. The state copies and the checks of every message come from this change. Revision 7
  itself added almost nothing. The change was not an experiment, but its cost was not measured
  until comparison protocol 3. The bisection also found that the Python decoder parses every
  frame twice in about 4 percent of sessions, when the random session identifier contains `-0`.
- Corrected: the README, the guide, the known limitations, the design record, the migration
  plan, and the release record no longer say or suggest that revision 7 made each call slower.
  They name revision 3.
- Comparison protocol 4 (fixed before its runs) timed NCP 2 revision 7 in Rust against iceoryx2
  0.10.0, request and response over zero-copy shared memory with both ends polling: 84 runs, none
  disturbed or failed. Q1 and Q2 hold: iceoryx2 is faster than NCP 2 over every link up to 1788
  spikes (0.79 to 1.25 µs against 10.9 to 34.2 µs over a pipe), and also with the same SHA-256
  check (0.96 to 16.0 µs). At 1 MiB with the check, the digests dominate every arm. The new crate
  `benchmarks/comparison/harness/rust-shm` keeps the harness of protocols 2 and 3 unchanged.
- Fault-campaign protocol 7 (fixed before its trials) ran revision 7 over the Zenoh binding: 960
  sessions of the Python client against the Python and the Rust owner, with queries and replies
  dropped, duplicated, and delayed, earlier requests and the `open` replayed, two faults on two
  requests, and owners killed with and without a restart. All six hypotheses hold: no wrong result,
  no step run twice or out of order, every verdict true against the owner's execution log, every
  session with network faults only completed, and every session without its owner ended early.
- Comparison protocol 3 (fixed before its runs) timed revision 7 against the systems of protocol 2:
  420 runs, none disturbed or failed. R2 and R3 hold: with the same integrity check and the same
  kind of connection, NCP 2 is faster than gRPC and Zenoh in Rust and than gRPC in Python. R1 does
  not: in Python, HTTP/1.1 was faster than NCP 2 over a pipe at 127 spikes in one block and at 1788.
- **Correction, 29 December:** the [per-setting calculation](docs/NCP-2-EVIDENCE.md#e09-one-pipe-case-and-twelve-ratios) supersedes the original speed summary.
  The checked pipe ratios were 1.22 in Rust and 1.69 in Python. The other configurations did not all stay within 3%.
  The [alternating diagnostic](benchmarks/comparison/speed-by-revision/README.md) found the largest increase at revision 3.

- NEST content protocol 3 (fixed before its trials) checked revision 7 with eight networks of
  seven NEST neuron models, Hodgkin-Huxley, Izhikevich, generalized integrate-and-fire with escape
  noise, precise spike times, and the Brunel network with STDP among them, at 1 to 8 threads and
  1 and 5 ms steps: in all 216 trials, the Python and the Rust host received exactly what NEST alone
  produced: over both hosts, 66,165,804 spikes, 10,143,084 of them with an offset off the grid,
  and 172,713,600 samples of the membrane potential, every float64 bit for bit. A self-test shows that the
  comparison detects a value one unit in the last place off.
- The figures of the comparison, NEST, and multi-agent benchmarks are drawn again from their
  retained results, at the width at which GitHub shows them: 8.6 inches, with text of at least
  10 pt (about 13 px on screen) instead of 7 to 8.5 pt shrunk to 75 percent, larger markers, a
  title, a subtitle, and a source line that names the protocol, the date, and the commit of the
  SDKs. The analyses and tables are unchanged byte for byte. Each figure in the READMEs and the
  guide links to its SVG, so that a reader can open it alone and zoom; the NCP 1 and local SDK
  documents keep their bytes, because the task ledger and its receipts bind them. The documents now say that
  the benchmarks ran with the SDKs before revision 3, as their commits show, instead of revision 2.
- The fault campaign ran again with revision 7 of the SDKs (protocol 6, fixed before its trials):
  4,560 trials over Unix domain sockets and TCP, with both clients and both owners, and all eight
  hypotheses hold, among them that no trial accepts a wrong result and that what each client
  learned is true. Its harness is ported to the interfaces of revision 7, and a smoke run found
  that the Rust echo owner exits when its standard input closes; the trial program now keeps it
  open. Until now the campaign had run only with revision 2.
- The model check of the lockstep profile ran for revision 5 with two faults, outside the gate:
  13,621,815 worlds, and every property holds (`model/lockstep.py --faults 2`, at `e6ed8a8`).
  Until now only revision 4 had a run with two faults.
- `scripts/check_ncp2_advisories.sh` checks the lockfiles of `sepahead-ncp-core` and of the Rust
  Zenoh binding against the RustSec database with cargo-deny 0.19.9: advisories, licenses,
  sources, and banned features. Until now no workflow scanned these two lockfiles. The workflow
  `NCP 2 advisories` runs the gate on each change of a manifest, a lockfile, or a policy, and every
  Monday, because a new advisory can apply to a lockfile that did not change.
- The core's policy, `scripts/ncp2-deny-core.toml`, has no exception and refuses a second version
  of any package. The binding's policy, `scripts/ncp2-deny-zenoh.toml`, has five exceptions, none
  of which has a fix that the binding can select under Zenoh 1.10.2, the latest 1.x release:
  RUSTSEC-2026-0041 for `lz4_flex` 0.10.0, whose affected decompression Zenoh compiles only with
  `transport_compression`, and the maintenance notices of `paste`, `unsafe-libyaml`,
  `rustls-pemfile`, and `humantime`. The policy refuses `transport_compression`, and a self-test
  enables it in a copy of the manifest and requires the refusal. The gate fails when an exception
  no longer matches a package, so the list stays exact.

### NCP 2.0 release candidate, revision 7 (17 November 2026; tag and publication follow)

An advisory design review of revision 6 (read-only, not certification evidence) found no defect in
the exchange. It found that a restore of a lockstep owner to an earlier saved clock gave the verdict
"did not run" for a step that had run, and text that a freeze needs.
[`docs/design/NCP-2-DESIGN.md`](docs/design/NCP-2-DESIGN.md#16-revision-7) gives each decision
with its check, and
[`docs/design/NCP-2-MIGRATION.md`](docs/design/NCP-2-MIGRATION.md#10-from-revision-6-to-revision-7-of-ncp-2)
lists the changes for programs.

- **Wire: decline reasons.** The code `conflict` (the body is valid, the owner's current state does
  not permit the request) next to `body_invalid`, and the member `ncp.reason` with a reason that a
  program acts on. Reasons of profiles are registered in `spec/ncp2-rules.json`; an operation of a
  contract can list its application's reasons in `ncp.reasons`. A reason never changes a verdict.
  The Lean model gains the code, and its proofs hold unchanged; the owner model check gains an
  application whose verdict depends on its state, and a mutant that does not keep a `conflict`.
- **Breaking: lockstep profile revision 5.** A history identity in the clock: "did not run" needs
  it, so a restore after which a step can have started gives no verdict instead of a false one.
  The revision on the wire, `{"rev": [5]}`; codes, reasons, and facts for every decline; readers,
  which may only read the clock; `unknown_op` for an operation of the feature that the profile does
  not define; and what a verifier of a transcript can check. The model check's property S1 is now
  strict across restores, and a new property S7 checks every reason; seventeen known defects.
- **Breaking: rounds profile revision 3.** The feature `ncp.rounds` with its revision, a report of
  the last closed round and a history identity, an order of checks with codes, reasons, and facts,
  and a restart rule. The review's outline of a redesign with the recovery of a lost request, which
  it called revision 3, becomes revision 4; the profile says so.
- **Text that a freeze needs.** A client ignores unknown members of a body whose outcome is not
  `ok` (6.2); a verifier ignores unknown members of a transcript header (10.1); one key for each
  address (13.2); a later incompatible Zenoh binding takes another key prefix (9.2); every profile
  puts its revision on the wire, registers its reasons, and says what a verifier can check (17).
- **Versions.** The packages carry the release candidate of the revision, `2.0.0rc7` (Python) and
  `2.0.0-rc.7` (Rust), and so do the implementation strings of `open` responses and transcripts;
  the tagged commit says `2.0.0`. Supported platforms: Linux and macOS; Windows is not tested.

### NCP 2.0 release candidate, revision 6 (15 November 2026; tag and publication follow)

A second advisory consult by a language model (read-only, not certification evidence) found that
recovery in the lockstep profile could still give a false "did not run": on the Zenoh binding with
a reused session identifier, with a client opened before the step, and after a restart to the same
tick with another state. A copy of `open` also took the ticks from the live client. All come from
one choice: the takeover happened at `open`, which rule 7.1.8 says can be repeated.
[`docs/design/NCP-2-DESIGN.md`](docs/design/NCP-2-DESIGN.md#15-revision-6) gives each decision with
its check, and
[`docs/design/NCP-2-MIGRATION.md`](docs/design/NCP-2-MIGRATION.md#9-from-revision-5-to-revision-6-of-ncp-2)
lists the changes for programs.

- **Breaking: lockstep profile revision 4.** An `open` only reports the clock, now with a term. The
  feature operation `ncp.lockstep.take` takes the ticks and returns the final clock, from which a
  recovery reads its verdict; "did not run" needs the whole clock that the client knew. A late take
  of an abandoned session is declined by its term.
- **Wire: feature operations** (section 15, rule 3, and rule 7.3.12). An operation `F.N` of an
  enabled feature `F` goes to its profile, without the contract; in every other session it stays
  `declined` with `unknown_op`. Rule 7.1.8: a profile MUST NOT let the acceptance of `open` change
  state that outlives the session. One owner scenario vector.
- **A model check of the lockstep profile**, `model/lockstep.py`, in the gate: the Python SDK's owner
  and client in every reachable state with one fault, restarts to an earlier saved clock included,
  six safety properties, a stable holder, progress, and a self-test of thirteen known defects, at
  least one for each property.
- **Fixed after a third advisory review of the draft** (read-only, not certification evidence):
  - The Rust lockstep client reported `Error::Usage`, whose `executed()` is No, after a step or a
    take that ran with a malformed `ok`, and after a recovery without a verdict. Both SDKs now end
    the session with `local.protocol` and the request executed; a recovery without a verdict
    returns Unknown and goes on from the clock of the take.
  - A take named the term of the `open` response, not the term that the owner told last
    (profile, rule 4.1). `LockstepClient` keeps the term, and `take()` takes the ticks again in the
    same session.
  - The largest values and tick 0 (profile rules 5.2, 5.4, and 5.7): a take at the largest term is
    declined without `ncp.lockstep`, an owner at the largest tick declines every step, both SDKs
    bound the restored tick, and the state digest starts as the application's digest.
  - Owner responses with data of the handler are bounded: `ncp.` members of a `declined` body that
    do not fit the session bound are left out, and an `open` whose response would not fit 65,536
    bytes is refused (rules 7.3.12 and 7.1.5).
  - The lockstep check never fired its progress property; it now does, and it explores restarts to
    an earlier saved clock. `conformance/requirements.json` now maps every normative line of both
    profiles.
- **Fixed after a verification of those fixes** (read-only, advisory; it stopped at a usage limit
  after four checkpoints):
  - A take or a step whose `ok` response lacks a member of the clock now ends the session with
    `local.protocol` and the request executed, in both SDKs; Python raised `KeyError`.
  - `LockstepClient.take()` keeps the term that a decline names, so the next take names it
    (profile, rule 4.1); a recovery whose take is declined ends that session.
  - The owner keeps only plain JSON in feature parameters and in the `ncp.` members of a
    `declined` body, as the Rust SDK; `Lockstep::new` refuses a state digest of the wrong length.
  - The lockstep check excused a recovery without a verdict after any step of another client or
    any restart; the excuse is now exact, and a thirteenth defect shows the difference. The
    requirements map covers the numbered rules of section 15.
- Both SDKs: a profile can add members whose names start with `ncp.` to a `declined` body; Rust gains
  `Lockstep::restored`. Three figures in the guide: the verdict map, the owner's checks in order, and
  lockstep recovery.
- Section 13.2 says whom a key identifies: a group of programs, so one key for each pair of programs
  whose frames must be told apart.

### NCP 2.0 release candidate, revision 5 (14 November 2026; tag and publication follow)

An advisory review of revision 4 by a language model (read-only, not certification evidence) found no
defect in the exchange, one defect that made a verdict of the lockstep profile false, and a conflict
between contract schemas and the profiles. The frame format and the exchange stay.
[`docs/design/NCP-2-DESIGN.md`](docs/design/NCP-2-DESIGN.md#14-revision-5) gives each decision with
its finding and its check, and
[`docs/design/NCP-2-MIGRATION.md`](docs/design/NCP-2-MIGRATION.md#8-from-revision-4-to-revision-5-of-ncp-2)
lists the changes for programs and the open work.

- **Fixed: lockstep profile revision 3.** Both SDKs named the holder of the ticks by the session
  identifier. A copy of an earlier `open`, replayed on another connection, or a recovery that used
  the same session identifier on another connection, gave an earlier opening the ticks again, and its
  delayed step ran after the recovery had said that it did not run and never would. The holder is now
  an opening. A copy of `open` still takes the ticks; the profile states that this costs liveness,
  not truth. Tests in both SDKs fail on the code of revision 4.
- **Breaking (API):** `OpenInfo` and `Request` carry `nonce`, the nonce of the opening, in both SDKs.
  `Lockstep.holder` and `lockstep::Clock::holder` hold that nonce.
- **Wire:** `additionalProperties` does not apply to members whose names start with `ncp.`, so a
  closed request schema no longer declines every lockstep step (section 11.1). Five schema vectors.
- `spec/ncp2-rules.json` names the revision, and the rules check compares it with the specification
  and with the conformance vectors, which said revision 3 for revision 4.
- **Fixed (Rust SDK):** nonces and session identifiers come from the generator of the operating
  system through `getrandom` 0.3.4 on every platform. The SDK fell back to the process's hash keys,
  a counter, and the time without an error when it could not read `/dev/urandom`, and always on
  Windows; it now panics instead of using a weaker source (rule 7.1.5).

### NCP 2.0 release candidate, revision 4 (13 November 2026; tag and publication follow)

An advisory review of revision 3 by a language model (read-only, not certification evidence) found
thirteen issues, two of them critical. Revision 4 closes all of them; the frame format stays.
[`docs/design/NCP-2-DESIGN.md`](docs/design/NCP-2-DESIGN.md#13-revision-4) gives each decision with
its finding and its check, and
[`docs/design/NCP-2-MIGRATION.md`](docs/design/NCP-2-MIGRATION.md#7-from-revision-3-to-revision-4-of-ncp-2)
lists the changes for consumers.

- **Breaking: responses that name no request are bound to the owner's chain.** `bad_frame` and
  `shutdown` were constant, so under a shared key a party on the path could replay one from another
  connection, and the client concluded "not executed" for a request that had executed. Their body now
  names the owner's session and kept response; a client trusts them only when both match, and a client
  on Zenoh ignores them. The model check replays such responses, with a twelfth mutant.
- **Breaking: lockstep profile revision 2.** A delayed step of an old session could execute after a
  recovery had read the tick before it. An `open` with the feature now takes over the ticks and fences
  every earlier session, the tick names the request that produced it, and a step counts as executed
  once its application runs, also if it then fails.
- **Breaking:** a request of another protocol version gets `wrong_protocol` whatever its other members;
  array shapes have at most 32 dimensions and an exact number of elements; a client refuses an `open`
  response without a valid nonce.
- The Zenoh servers take a key, check every frame before they read it, apply the handshake bound to
  sessions that they do not hold, and authenticate their own responses (rule 9.2.10). They raise the
  bound of a new session before they answer its `open`, so a large first request is never dropped.
  Rule 9.2.9 says that the other checks come before `shutdown`.
- Transcript verification (section 10.3): two different responses to one admitted request fail, an
  owner's transcript with correct rejections passes, a verifier given a key refuses a transcript without
  one, and the chain of a record shorter than a digest is defined. Six new transcript vectors.
- Table 7.5 and `spec/ncp2-rules.json` separate what the owner knows from the client's verdict; the
  rules check also compares the limits of section 12 with the text.
- Section 8 states the stream rules in the order of the SDKs, allows bounded state, and states that a
  key does not prevent the replay of old streams.
- Claims at their scope: the proof row of the design record, `ShutdownIsFinal`, client crashes,
  conformance of the profiles, and the rounds profile under keys.
- Smaller rules: nonces from a cryptographically secure generator and no restore of an opening; an
  `open` that is safe to repeat; a corrected `open` with a new session identifier; no expiry of a
  session with a request in progress; authentication codes compared in constant time; a Python TLS
  client needs the server's name.
- Interfaces: `Ended.request` and `Error::Ended { request, .. }` name the request that a verdict is
  about; `ncp_zenoh.Server(..., key=)` and `ServeOptions::key`; `messages.foreign` and
  `messages::foreign`; `frame::MAX_RANK`.
- Vectors: 63 frames, 39 messages, 16 client cases, and 19 transcripts. The requirement map covers 84
  lines.

### NCP 2.0 release candidate, revision 3 (13 November 2026; tag and publication follow)

A review questioned the rules of revision 2 from first principles, and an exhaustive check of the
SDKs found one more gap. Revision 3 changes the session rules and the interfaces of both SDKs; the
frame format stays. [`docs/design/NCP-2-DESIGN.md`](docs/design/NCP-2-DESIGN.md#12-revision-3) gives
each decision with its finding and its check, and
[`docs/design/NCP-2-MIGRATION.md`](docs/design/NCP-2-MIGRATION.md#6-from-revision-2-to-revision-3-of-ncp-2)
lists the changes for consumers.

- **Breaking: the outcome `declined`.** A request that the application finds invalid, or that names an
  operation that the contract lacks, is admitted and kept, and never executes. Revision 2 rejected it
  and kept nothing, so a copy that arrived after the application changed its verdict could execute
  although the client had been told that nothing ran. `rejected` now means "not admitted", and client
  rules 7.6.8 and 7.6.9 are gone.
- **Breaking: a nonce for each opening.** The `open` response carries at least 128 random bits, so an
  owner that restarts or forgets a session can no longer be opened again into a chain that a copy of
  an old step continues.
- **Breaking: rule 7.6.4.** A rejection of a request other than `open` ends the session, and the
  request is possibly executed. A delayed copy of `open` can open a lost session again, and a later
  call then gets `ack_mismatch` or `seq_gap` although an earlier copy may have run. The exhaustive model
  check found this case in its first run.
- `session_expired` on every binding for a request with `seq` greater than 0 of a session that the
  owner does not hold; `shutdown` from a stopping owner, also as a response that names no request on
  byte streams; `ncp.ping`; `features` in `open`; optional HMAC-SHA-256 frames with a shared key;
  contract schemas in a closed subset of JSON Schema, and several contracts of one application for one
  owner; transcript version 2 with a chain over its records and an end record (version 1 stays
  readable); streams with unique publisher instances, `joined`, `conflict`, an end message, a bound
  for each frame, and a limit on the streams that a subscriber keeps.
- The lockstep profile (`spec/NCP-2-LOCKSTEP.md`), in both SDKs. Revision 2 of the rounds profile
  declines a request that breaks its rules and lets a member take a new session.
- Both SDKs are rebuilt around pure state machines: the owner's `step` and the client's `request`,
  `receive`, `time_out`, and `closed`. The blocking drivers, the servers, the Zenoh bindings, the model
  check, and the vectors drive the same functions. New: observers of events, servers with limits for
  sessions, frames, and idle time, TLS for TCP in Python, a channel to a child process that ends the
  child, and the command-line tool `python -m ncp` (`verify`, `inspect`, `id`, `call`, and
  `conformance`, which runs the vectors against another implementation's programs).
- The Zenoh servers run each session in its own thread and stop as rule 9.2.9 says; the tests cover
  the access control of the client's side as well as the owner's.
- Verification: the Lean models of the owner and of a client that follows the client rules prove
  nineteen claims, among them that openings with different nonces share no request, that a stopped
  owner admits nothing, and that a rejection reaches a client only for `open`; eleven model mutants
  each break the proof of the claim that they target. `model/simulate.py` replaces
  `model/ncp2_model.py`: it drives the real Python client and owner through about 2.6 million states
  with up to two faults and checks the eight properties in each, with eleven SDK mutants.
  `model/conformance.py` compares the Python and Rust owners with the compiled Lean model on random
  traces with copies, restarts, and stops. `conformance/requirements.json` maps each of the 82
  requirement lines of the specification to its checks, and `spec/ncp2-rules.json` states the codes
  and limits as data that a check compares with the specification, both SDKs, and the Lean model.
  The fuzzer also compares the message checks and varies the bound. New vectors cover 1,024 and 1,025
  attachments, and new tests the bound of a subscriber.
- The packages are marked `Development Status :: 4 - Beta` instead of stable, and describe NCP 2 as
  at-most-once with a truthful outcome; the Python package ships the vectors.
- The benchmarks and the fault campaign ran with revision 2 of the SDKs; they have not run again.

### NCP 2.0.0 (prepared for release; tag and publication follow)

- Two independent advisory reviews of the specification found two ways in which a client of the
  Zenoh binding could learn something false; both are corrected without a change of the frame bytes:
  - After an owner restart, the repeat of a request that had executed was answered `not_open`,
    which the codes table defined as "did not execute". Rule 9.2.7 now answers a request with `seq`
    greater than 0 of a session that the owner does not hold, because it forgot the session or
    restarted, with `ended` and `session_expired` (possibly executed). The Zenoh servers drop their
    bounded list of forgotten sessions, whose eviction caused the same false answer. Client rule
    7.6.8 also treats `not_open` to a request other than `open` as possibly executed.
  - A request rejected with `body_invalid` could still execute when another copy of the same frame,
    sent again after a timeout, arrived after other sessions had changed the application's verdict.
    Client rule 7.6.9: a client that sent a request frame more than once treats such a rejection as
    possibly executed and ends the session. Section 7.7 now states that the properties concern one
    owner instance; no Lean statement changes.
- A failure of the application while it checks a body now ends the session with `owner_failure`, as a
  failure during execution does (rule 7.3.11); it no longer escapes the owner. The Python Zenoh server
  no longer stops for every session on a deeply nested payload or on any error of one query.
- The Zenoh servers refuse an `open` above `max_sessions` live sessions (4,096 by default) with the new
  rejection code `refused` (rule 7.1.4); 2.0 clients handle an unknown code by its outcome.
- The rounds profile states that a server handling one request at a time for all sessions, such as
  the 2.0.0 Zenoh servers, cannot serve it. README, design record, package READMEs, and diagrams now
  say "at most once" with a known or possibly-executed outcome where they said "exactly once", correct
  two red-team rows, and describe the CREBAIN controllers as spiking populations that carry a
  proportional-derivative signal computed in Python.
- The specification is final (`spec/NCP-2.md`, with the rounds profile `spec/NCP-2-ROUNDS.md`), and the
  packages are version 2.0.0: `sepahead-ncp` (Python), `sepahead-ncp-core` (Rust), and the Zenoh
  binding `sepahead-ncp-zenoh` for both. The Rust crates can be published; the Python packages are
  marked stable. [`docs/release/NCP-2.0.0.md`](docs/release/NCP-2.0.0.md) records the artifacts,
  their checksums, the dependencies, and the checks.
- Every package carries both license texts. `scripts/build_ncp2_release.py` checks that the four
  packages share one version, that each binding requires exactly that core version, and that the
  package READMEs link with absolute URLs to files and headings that exist, because they become the
  PyPI and crates.io pages. It builds every artifact twice from fresh copies of the tracked files
  and requires identical bytes; it rewrites each source distribution with fixed times, so that the
  source distributions are reproducible too. A Python test ties `ncp.IMPLEMENTATION` to the
  package version.
- The packages require ranges of their dependencies instead of exact versions: `serde`
  1.0.229 or a later 1.x release, `eclipse-zenoh` and `zenoh` 1.10.2 or a later 1.x release, and
  the core 2.0.0 or a later 2.x release for the binding. An exact requirement in a library forces
  every consumer onto one version: CREBAIN, for example, pins Zenoh 1.9.0, and with an exact
  requirement it could add the binding only at Zenoh 1.10.2 and then follow no later Zenoh
  release without a new binding release. The lockfiles still fix the tested versions, and the
  release script rejects an exact requirement.
- A transcript records a frame before its program sends it (specification section 10). The
  byte-stream channels of both SDKs recorded it after the write, so a program that stopped
  while sending could leave out a request that its peer had executed; the Zenoh bindings
  already recorded first. A transcript now holds every request that a peer may have
  executed, and a frame whose sending failed stays recorded as sent. A test in each SDK
  sends through a broken writer and finds the frame in the transcript.
- Six new NCP 2 diagrams, drawn and checked by `scripts/gen_diagrams.py` in light and dark
  versions: one frame and its fingerprint, the three outcomes and what happens when something
  goes wrong, links with streams and rounds, transcripts and their hash chain, the comparison
  of built-in guarantees and call times with gRPC, ZeroMQ, Zenoh, and HTTP/1.1, and NEST
  networks flying CREBAIN drones in the closed loop. The guide gains a section on transcripts,
  and the README a section on the closed loop.
- The README has a section of NCP 2 benchmarks: the median and 99th-percentile time of one call
  for NCP 2, NCP 1.0.1, gRPC, ZeroMQ, HTTP/1.1, Zenoh, and a raw pipe, with the result under
  the same integrity check; the time added to each step of a NEST simulation, median and 99th
  percentile, with MUSIC's time and its exactness; correctness (exact spikes, fault trials,
  rounds, proofs); and scale. The plain-language guide gives the tail latencies, and both SDK
  READMEs give their own numbers.

- [`spec/NCP-2.md`](spec/NCP-2.md) defines NCP 2: one request/response protocol
  over pipes, Unix domain sockets, and TCP. An optional Zenoh binding is specified
  and implemented in separate packages (see below). A frame is a JSON header and binary attachments,
  followed by the SHA-256 digest of its bytes; the digest is the frame's identity.
  Each request carries the identity of the previous response, so a call takes one
  round trip and the accepted exchanges form a hash chain. Streams and transcripts
  that a verifier checks offline are part of the core.
  [`docs/design/NCP-2-DESIGN.md`](docs/design/NCP-2-DESIGN.md) records the
  decisions, the rejected alternatives, and the measurements behind them.
- [`python/`](python/README.md) (standard library only) and
  [`rust/`](rust/README.md) (`serde`, `serde_json`, `sha2`, `socket2`) implement
  frames, owners, clients, streams, and transcripts. Both pass the shared vectors
  in `conformance/`, and their decoders agree on 200,000 random, edited, and
  damaged frames in each gate run.
- [`formal/`](formal/README.md) holds a Lean 4 model of the owner rules
  (specification 7.3) and proofs that hold for every sequence of requests: no
  request executes twice; accepted requests carry the sequence numbers 0, 1, 2,
  ... and each acknowledges the response before it; a rejection changes nothing;
  and nothing is accepted after an ending response. The client-side theorems
  assume that changed frames are detected and that no third party forges frames.
  `Statements.lean` lists every claim for review. The gate allows only Lean's
  three standard axioms and replays the proofs with `leanchecker`. The compiled
  model is a test oracle: both SDK owners match it on 20,000 random traces, and
  each of five defects put into the Python owner makes a trace fail. The SDKs and
  the codec are tested, not proved.
- The proofs corrected the specification: `seq_stale` can answer a delayed copy
  of a request that did execute, so the code says only that this frame executed
  nothing.
- A soundness review of the proofs changed four things. `OkIsOwnExecution`
  assumed that no possible request, sent or not, shares the identity of the
  client's request. A 256-bit digest maps far more possible requests to each
  identity, so for SHA-256 such requests almost certainly exist, although nobody
  can find one, and the theorem said nothing about the real digest. Collision
  resistance supports the assumption only for the requests that reached the owner,
  and the theorem now assumes exactly that. (An earlier description argued from
  counting alone; counting rules out only a digest without any collision, not this
  assumption about one request.) The application's verdict on a body is now an input of each step, like
  its result, so the proofs also cover an application whose verdict depends on its
  state. Two claims are new: the owner executes only requests that it received,
  and a client that follows section 7.6 over a network without faults gets every
  call executed, in order, which rules out a model that is safe because it
  executes nothing. The specification now says how an owner answers a malformed
  `open` request and that it ignores the body of `close`, as both SDKs and the
  model already did, and property 5 excludes `seq_stale`, as the proofs do.
- The proofs build with Lean 4.35.0, the current stable release, using only Lean's
  core library.
- `formal/mutants.py` measures what the claims constrain. Six defects injected into the
  owner model each break the proof of the claim that forbids them. The script replaces the
  failing proofs with `sorry` until the build succeeds and reads the axioms of each claim, so
  it checks which claims lost their proofs instead of assuming it. For an owner that rejects
  every call, exactly the progress claim and the `seq_stale` example lose theirs; the other
  ten claims, every safety claim among them, still prove. The gate runs the mutants after
  the Lean proofs. The formal README publishes the resulting table of claims against
  defects, and the gate fails if the published table differs from the run: a blank cell is
  a proof that the claim still holds without that rule, and an `x` only a failed proof.
- On one Apple M4 Max ([`benchmarks/comparison`](benchmarks/comparison/README.md),
  H2), a Rust echo call takes a median of 9.1 µs (NCP 1.0.1: 35.6 µs) and a
  Python echo call 38.6 µs (NCP 1.0.1: 466 µs). In protocol 3 of the NEST
  campaign ([`benchmarks/nest-campaign`](benchmarks/nest-campaign/README.md)), all
  774 runs delivered exactly the spikes that NEST recorded, including steps of a
  10,000-neuron network whose results exceed the 65,536-byte frame of NCP 1.0.x.
  The timing of that run was disturbed; protocol 4, which adds clock and power
  checks, repeats it.
- [`scripts/check_ncp2.sh`](scripts/check_ncp2.sh) is the gate. The `NCP 2`
  workflow runs it on Linux and macOS, with the Lean proofs on Linux.
- A TCP endpoint does not use a connection on which `TCP_NODELAY` cannot be set
  (specification 9.1, rule 6). The Python TCP and Unix servers close a connection
  whose setup fails and keep serving; before, a client that connected and closed
  at once could stop a Python server (`EINVAL` on macOS).
- Python servers: `stop()` now closes the listening socket on Linux as well. There,
  closing a socket does not wake a thread blocked in `accept`, so a stopped server
  kept accepting connections and could serve one more session. A failed `accept`
  (a peer that reset first, or no free descriptor) no longer stops a server, and a
  defect of the owner factory is reported on standard error, as `socketserver`
  does, while the server keeps serving.
- Clients in both SDKs: when the connection closes or fails before a response
  arrives, the session now ends and the request is reported as possibly executed
  (specification 7.6, rule 7): Python raises `Ended` and Rust returns `Error::Ended`,
  each with the code `closed` and `executed` set to `unknown`. Before, a closed pipe
  or socket escaped as an input/output error and left the client usable, and in
  Python a response with a bad header escaped as `FrameError` instead of
  `ProtocolError`. New tests in both SDKs fail on the old code. The SDK READMEs
  list the errors that a call reports and when nothing was sent.
- [`benchmarks/fault-campaign`](benchmarks/fault-campaign/README.md) has a second
  protocol, for NCP 2, fixed before its trials: damaged, truncated, and repeated
  frames, killed owners and clients, stalls, oversized results and requests, raising
  handlers, and soaks of up to 1,000,000 calls. Each owner logs every execution
  before it runs, and each trial compares the log with what the client learned. For
  it, the Rust echo owner example writes that log when `NCP_EXECUTION_LOG` is set, and
  the Rust bench client keeps one call time in K with `--keep-every K`.
- Fault-campaign protocol 2 ran on 2 November 2026: in 4,170 trials, no client accepted
  a wrong result, no owner executed a step twice or out of order, and no client learned
  anything false about a step (E1 to E8). E9 failed in one sample: the last sample of
  one soak fell while the owner exited. Afterwards, the records showed that the relay
  drew its bit or cut from the same seed as the frame index, so that the positions of
  the flips depended on the frame; protocol 3 repeats the trials with independent draws.
- Fault-campaign protocol 3 ran on 2 November 2026 with independent draws: in 4,170
  trials, every hypothesis held, E1 to E9. Every one of 3,120 damaged frames ended its
  session, the 100 header flips reached every frame position, and the 24 flips that made
  a length larger ended with the client's time limit. Nine soaks of 200,000 to
  1,000,000 calls grew in memory by at most 0.69 %, with constant open descriptors.
- Comparison protocol 2 ran on 2 November 2026 on the power adapter, with no disturbed
  run: H1 to H5 held again (R1), and with the same SHA-256 check of each message and the
  same kind of connection, NCP 2 was faster than gRPC and Zenoh in Rust (R2, 9 of 9) and
  than gRPC in Python (R3, 6 of 6). In an exploratory comparison, the fastest NCP 2 arm
  was faster than every other system with the same check in both languages at every
  size, 1 MiB included. The README leads with NCP 2, with a table of these results.
- `call_all` in both SDKs sends every request before it reads the first response,
  instead of one thread for each session (Rust) or a thread pool (Python). Each session
  still has one request outstanding. In a pilot with Rust echo owners, a round over
  64 sessions took 240 µs with a Rust host instead of 641 µs, and 758 µs with a
  Python host instead of 2,401 µs; with one session, the threads had made a call about
  three times slower in Rust and nearly four times slower in Python. An error of one session, including a request above the bound, is returned
  in its place and leaves the other sessions in step; Python refuses a client that
  appears twice. Python's `executor` argument is removed. New tests in both SDKs check
  the order of sends and receives and fail on the previous order.
- [`spec/NCP-2-ROUNDS.md`](spec/NCP-2-ROUNDS.md) specifies the rounds profile, and the
  Python SDK implements it: `ncp.Rounds` serves many agents, each in its own session,
  and applies one request of each agent per round, in the fixed order of the members.
  Every agent receives the same record of the round: the agents whose requests it
  applied, the identities of those requests, and the members that missed it.
  `ncp.RoundRecord.of` checks that the record lists the agent's own request. A member
  without a request at the deadline is excluded from later rounds, so an agent that
  stops delays the others once. For it, `Owner.request_identity` gives a handler the
  identity of the request that it validates or executes, and `Result.request` gives a
  client the identity of the request that a result answers. `tests/test_rounds.py`
  covers order, agreement, the deadline, rejections, failed steps, and the client
  check; six injected defects each fail a test. Spec section 15 names the profile.
- `connect_unix` in both SDKs tries a refused connection again, for up to 10 s in Rust
  and until its `timeout` in Python. An owner refuses connections while its queue of
  connections that it has not yet accepted is full: when 256 agents of the multi-agent
  benchmark connected at once, macOS, which keeps 128, refused some of them. The Python
  servers now ask for the largest queue that the system allows. A test in each SDK
  lets a listener with a queue of one connection accept eight clients only after
  200 ms; both fail without the retry.
- `ncp.Rounds`: each request now waits on its own event instead of a condition that all
  requests share, and the owner counts the requests that are reserved but not yet added
  instead of scanning them on each arrival. The behaviour is the same: the tests pass,
  and seven injected defects each fail one of them. The time of a round with 256 agents
  did not change measurably.
- The audit artifacts (`evidence/audit/`) are regenerated: the three commits before this
  one changed scanned files without regenerating them, and the machine-contract gate of
  the main CI workflow failed on them.
- [`benchmarks/multi-agent`](benchmarks/multi-agent/README.md) has a protocol fixed before
  its runs: one host with up to 256 owners (`call_all` against one thread for each
  session, threads that each use `call_all` on a share, one call after another, and plain
  pipes), up to 256 agents sharing one owner in rounds or in the order of arrival, and an
  owner made of 1 to 8 MPI processes that serves one session from rank 0. Thirteen
  hypotheses with decision rules; the runner checks the conditions of each run and
  resumes after an interruption.
- The multi-agent benchmark ran on 3 November 2026 (375 runs, none failed): all 13
  hypotheses held. With `call_all`, one host finished a round over 256 owners in 0.92 ms
  (Rust) and 2.8 ms (Python), 1.9 to 3.8 times faster than one thread for each session or
  one call after another, and NCP 2 added 2.2 µs (Rust) and 9.2 µs (Python) per session to
  plain pipes. In rounds, 1 to 256 agents agreed on every round and the world's final
  state was the same in every run; rounds cost 1.4 to 2.3 times as much as applying
  requests on arrival. An MPI owner with 1 to 8 ranks added 4 to 11 µs per call up to
  1788 spikes, and all 521 million spikes checked were exact. The README, the guide, the
  design record, and both SDK READMEs report the results; the Rust README says when to
  split many sessions over threads.
- Rust SDK: `set_unix_timeout` sets a time limit for each receive on a Unix domain socket
  channel, as `set_tcp_timeout` does for TCP; both are now exported at the crate root and
  described in the README. A channel to a child process over pipes still has no time limit,
  because the standard library cannot wait on a pipe with one. New tests against an owner
  that stalls check both limits over real sockets; the Unix test fails without the setter.
- Rust SDK: `spawn_unix` starts an owner whose standard input and output are one end of a
  Unix domain socket pair, so that a client can set a time limit for a child process
  without a new dependency; `spawn` keeps pipes, which the benchmarks measured. Tests run a
  session with the Python reference owner over a socket pair and end the wait for a child
  that never answers.
- [`benchmarks/fault-campaign`](benchmarks/fault-campaign/README.md#protocol-4-ncp-2-over-sockets-and-with-the-rust-client)
  has a fourth protocol, fixed before its trials: the scenarios of protocol 3 over Unix
  domain sockets and TCP, with the Python client and a new Rust client, against the Python
  and the Rust owner, 4,560 trials. The owners run as servers, a relay over sockets changes
  frames, and a killed client must leave its owner able to serve a new session.
- `benchmarks/conditions.py`: a runner can allow runs on battery (`require_ac=False`), with
  at least 10 % left, because the benchmark computer now runs mostly on battery in its
  High Power mode. Every reading records the power source, the battery level, and the
  energy mode. The protocols that already ran keep the rule of the power adapter.

- [`python/tests/test_composition.py`](python/tests/test_composition.py) is the
  modular-composition test of the design record, now in `scripts/check_ncp2.sh`: a host
  runs a closed loop of stand-in neural, body, monitor, and recorder modules, each in its
  own process, with every subset of the optional monitor and recorder, without a fault
  and with a kill, a stall, or a raising handler in each module present. A fault in the
  neural module or the body ends the run at its step with executed `unknown`; a fault in
  an optional module never stops the loop; every transcript verifies, except the
  unanswered request of a killed or stalled module; the same seed gives the same message
  bodies; and the optional modules change none of the loop's bodies. A recorder that dies
  while its messages still fit in the pipe is noticed only by its exit status after the
  run, because a stream has no responses; the host reports that loss as after the last
  step.

- Fault-campaign protocol 4 ran on 9 November 2026 over Unix domain sockets and TCP,
  with the Python and the Rust client: 4,554 of its 4,560 trials ended with a result,
  and none broke a criterion. Six `kill-owner` trials with the Rust owner ended without
  a result because the driver's cleanup did not catch `EPERM`, which macOS returns for
  `killpg` while a killed owner is a zombie; by the protocol's rule, none of E1 to E8
  holds formally. Protocol 5, fixed after these results, corrects the cleanup in
  `fault_client4.py` (and in `benchmarks/multi-agent/run.py`) and runs every trial
  again with new draws. The six error messages are redacted to `<checkout>`, as
  `results-4/REDACTION.json` records.

- Fault-campaign protocol 5 ran on 11 November 2026: every one of its 4,560 trials over
  Unix domain sockets and TCP, with the Python and the Rust client against both owners,
  ran, and all eight hypotheses hold. No trial accepted a wrong result, executed a step
  twice, or reported a step falsely; every damaged frame ended its session; every
  stall ended after 2.00 to 2.01 s; and every killed client left an owner that served a
  new session within 0.004 s.

- [`bindings/zenoh`](bindings/zenoh/README.md) implements the Zenoh binding of
  specification 9.2 as optional packages, `sepahead-ncp-zenoh` for Python (module
  `ncp_zenoh`) and for Rust (library `ncp_zenoh`), on Zenoh 1.10.2 with TCP and TLS links
  only. Exchanges travel as queries and replies on `ncp/x/<service>`, streams as
  publications on `ncp/s/<name>`; the client's channel is lossy, so it sends a request
  again after its time limit, and the owner answers a repeat with its kept response. A
  server keeps one owner for each session and forgets a session after 10 minutes without
  a request. The specification gains rule 9.2.7 and the ending code `session_expired`
  (possibly executed) for a forgotten session, and both SDKs list that code. Their
  tests, in `scripts/check_ncp2_zenoh.sh` and the workflow `NCP 2 Zenoh binding`, cover
  lost replies and queries (each step still runs once), damaged frames, independent
  sessions, expiry, streams, mutual TLS that refuses a client of another certificate
  authority, access control that admits only the named certificate, and a Python client
  with the Rust owner and the reverse. The binding is not yet measured in a benchmark.

### Security: dependency updates in the root lockfile (no wire change)

- RUSTSEC-2026-0386: the safe `AsyncFd` constructors of `tokio` violate I/O
  safety and can lead to a use-after-free. The root lockfile moves `tokio` from
  1.52.3 to the patched 1.54.1; no crate of the workspace uses `AsyncFd`. The
  local SDK and ADR-semantics lockfiles contain no `tokio`. The two quarantined
  authenticated-ingress prototypes pin `tokio` 1.52.3 exactly as part of their
  retained evidence; they belong to no package, do not use `AsyncFd`, and stay as
  recorded.
- The current RustSec database (`640bf5a9`) reported vulnerabilities in the Zenoh
  transport stack of the root `Cargo.lock`. The lockfile now resolves
  `quinn-proto` 0.11.19 (RUSTSEC-2026-0338 to -0342), `rustls` 0.23.46
  (RUSTSEC-2026-0346 to -0349), `rustls-webpki` 0.103.16 (RUSTSEC-2026-0382),
  and `webpki-roots` and `webpki-root-certs` 1.0.10 (RUSTSEC-2026-0381 and -0383).
  The `quinn-proto` update also moves `rustls-platform-verifier` to 0.7.1 and
  removes several duplicate crates. All updates are semver-compatible.
- `deny.toml` and the reviewed findings of the supply-chain generator record the
  unmaintained `unsafe-libyaml` 0.2.11 (RUSTSEC-2024-0449), which reaches the
  lockfile only through `serde_yaml` in `zenoh-config` 1.9.0 and has no fix. It is
  a maintenance notice without a vulnerability, like the two recorded before it.
- The supply-chain evidence is regenerated at the advisory revision `640bf5a9`,
  and again at `21d909e4` for `tokio`. `cargo deny` passes for the root, the local
  SDK, and the ADR-semantics lockfiles, and the `ncp-zenoh` and `ncp-gateway` tests
  pass. The local SDK lockfile has none of these crates.
- `deny.toml` and the reviewed findings record the unmaintained `humantime` 2.3.0
  (RUSTSEC-2026-0542, in the RustSec database since 17 November 2026), which reaches
  the root lockfile through `uhlc` 0.8.2 and `zenoh-util` 1.9.0. Every release of `uhlc`
  depends on it, so no fix is reachable. It is a maintenance notice without a
  vulnerability. The supply-chain evidence is regenerated at the advisory revision
  `472a4c9a`.

### Local SDK 1.0.1 (no wire change)

- Both `ncp-local` packages are version 1.0.1, released under the tag
  `sdk-v1.0.1`. Every check, every public interface, the descriptors, and every
  byte on the wire are unchanged. `local/modular/SDK_RELEASE.md` records the
  release and its evidence.
- Rust: the profile digest is derived once per process. In 1.0.0, each
  `LocalResponse::verify_integrity` call derived it again from the 41 KB
  descriptor, about 150 µs. Request and response digests use a typed projection
  without an intermediate `serde_json::Value`. The owner serializes each response
  once, writes the digest into the placeholder of the last member, and keeps that
  digest instead of parsing its own output. Unit tests compare the typed and the
  generic digests and the single-serialization bytes.
- Python: `preflight` uses `_RunScanner`, a subclass of the unchanged reference
  scanner that matches whole runs of whitespace, unescaped ASCII strings, and
  numbers with regular expressions. The client encodes each request once, and the
  owner encodes each response once. A differential run of 5,138,806 inputs gave
  identical scanner results, and `tests/test_run_scanner.py` repeats a seeded
  subset.
- The released and the 1.0.1 SDKs write the same 48-line Rust owner transcript and
  the same 70-line Python transcript, which includes `LocalClient` frames over
  real pipes.
- The owner moved the SDK reference revision of `scripts/check_local_sdk.py` from
  `de751d4` to `8346549`, the 1.0.1 sources. `scripts/check_local_scope.py` now
  requires version 1.0.1 through `SDK_VERSION`.
- `benchmarks/local-sdk-exchange/` records two runs under protocols fixed before
  them. Run 2 compares 1.0.0 with 1.0.1: a Rust lockstep call without spikes took
  359 µs and 41 µs (median paired ratio 8.9), a Python call 1518 µs and 504 µs
  (3.0), a Rust client with a Python owner 976 µs and 227 µs (4.3). All 140 runs
  were valid and all four hypotheses hold. A framed echo between two processes
  took 7 µs in Rust and 15 µs in Python. `PERFORMANCE.md` summarizes the result,
  and the diagrams and the system-design PDF state SDK 1.0.1.

### Documentation and publication (no wire change)

- Added `benchmarks/nest-coupling/`, a preregistered benchmark of 13 October 2026
  that couples a NEST 3.10.0 network to a peer process through the Python local
  SDK 1.0.0 and through MUSIC 1.2.1. It holds the preregistration and its SHA-256,
  the harness exactly as run, all raw outputs, the analysis, the NEST build script,
  test-suite results, conda package lists, and run times in UTC. All 120 timed runs
  were valid. MUSIC added about 25 ms for each 2 s run, and the NCP exchange added
  about 1.5 ms for each lockstep exchange. `NEST_REALTIME.md` and `PERFORMANCE.md`
  summarize it. The published raw files replace one local checkout path, and
  `results/REDACTION.json` records the digests before and after.
- Reran the three NEST benchmark scripts with a NEST 3.10.0 build that includes
  MPI, MUSIC, and OpenMP. `docs/figures/nest-3.10.0-stepwise-control.json` holds the
  raw outputs and a same-session control with conda-forge NEST 3.9.0. For 1 ms
  chunks the slowdown is 1.10. The same NEST 3.9.0 build gave 1.145 in the same
  session and 1.448 on 7 October, so most of the earlier difference comes from the
  session. Both benchmark records now name the computer: an Apple MacBook Pro
  (Mac16,5) with an M4 Max chip, 128 GB of memory, and macOS 26.5.1.
- Added `agent-index.json`, a machine-readable index of the operational facts in
  `AGENTS.md`: entry documents, the delivery path, the local gates and when each
  applies, generated and frozen artifacts, and ecosystem relations.
  `scripts/check_agent_index.py` fails when a named path or script is missing, a
  gate identifier repeats, or a machine-specific path appears; CI and
  `scripts/check.sh` run it. `AGENTS.md` now also names the supply-chain inventory
  gate that a generator change needs.
- Fixed the firing-rate normalisation of `scripts/bench_realtime.py`. The spike
  recorder accumulates events over every timed repetition, but `fire_hz` divided by
  one repetition's biological time, so rows that ran three repetitions reported
  three times the per-second rate. The script now divides by the number of timed
  repetitions, records it as `timed_reps`, and has a `--self-test` that runs in CI
  without NEST. The NEST 3.9.0 rerun rates are about 6.29–6.96 Hz, not
  18.86–20.88 Hz; the retained JSON is unchanged. The historical 12.3–13.5 Hz
  values carry the same error for cells that ran three repetitions, and the
  statement that `fire_hz` came from the first repetition was incorrect.
  `NEST_REALTIME.md`, `PERFORMANCE.md`, the plot footer and the script docstring no
  longer state a ~13 Hz regime.
- Made the NEST 3.9.0 rerun section precise: the recurrent indegree is 500 (400
  excitatory and 100 inhibitory inputs), the 640,914-spike check covers 21 prepared
  chunked runs and three single-run references by aggregate count only, the speed
  values are the fastest observed runs, the counter probe does not certify that the
  interpreter lock is held at every instant, and the threaded loop makes one extra
  transport call. The figure is re-exported with these corrections.

- The four historical performance plots in `docs/plots/` now name a font fallback
  after DejaVu Sans. Without it, a browser that lacks DejaVu Sans drew the labels in
  its default serif. Arial and Helvetica are narrower than DejaVu Sans, so no label
  overflows; Verdana was rejected because the overlap footer overflowed by 4.3 px.
  `scripts/plot_perf.py` adds the fallback, and `--check` reproduces the plots.
- Added a rerun of the three NEST benchmark scripts on NEST 3.9.0 to
  `NEST_REALTIME.md`, with a figure and the raw outputs in `docs/figures/`. Added a
  section with a figure to `docs/implementation/CLOSED_LOOP_MATH.md` that shows how a
  one-step stale command makes a stable teaching loop unstable. Both figures embed
  their fonts and have an opaque background, so they render the same in light and
  dark themes.
- Rewrote the agent instructions. `AGENTS.md` gained an authority-and-workflow section
  (agents may commit, push, and merge to `main`; tags, releases, packages, and
  settings stay owner actions) and an artifact-classes section that names the
  tracked-file audit inventory. `CLAUDE.md` imports `AGENTS.md`.
- Rebuilt the system-design PDF as a standalone report for the modular SDK, the
  fixed-role profile, and the `1.0.0-rc.1` candidate. It defines its notation,
  derives each equation from named assumptions, audits all 63 equations, and cites
  the source or record of each claim. It uses the pid-rs publication design
  language and LuaLaTeX with embedded OpenType fonts.
- Regenerated all fifteen diagrams from one generator with measured font metrics.
  The generator rejects overflowing text, detached or crossing connectors, and text
  contrast below 4.5:1. Six figures are new. Markdown shows the light or dark SVG
  that matches the reader's color scheme and links both files for zoom.
- Added a Lean 4 core file that checks the discrete arithmetic of the report, with
  a local and CI check that pins Lean 4.23.0.
- Extended the cross-toolchain PDF text check to the decorative page ground. It
  still rejects faded, pattern-filled, or clipped body text.
- These changes add no wire, identifier, or release authority. External and
  independent gates remain **NOT RUN**.

### 1.0.0-rc.1 candidate (breaking; not released)

- Changed the wire to `1.0` and compact protobuf-structure hash to
  `163acc57d8a62b66`; added a generated complete normative SHA-256 manifest.
- Clarified realm, session generation, stream epoch, stream, plane, and route
  terminology across current candidate documentation. This changes the complete
  normative SHA-256 digest but does not change the wire-1.0 protobuf structure or
  compact hash.
- Added a non-normative B01 architecture-decision and executable-challenge cut
  for all eleven PROPOSED ADRs, including modular observer/security closure,
  fail-closed selector-allocation, bounded canonical evidence, and
  review-candidate validation. B01 remains `IN_PROGRESS`; the allocation state
  remains `INCOMPLETE_FAIL_CLOSED` and `NOT_REVIEWED`; external, independent,
  consumer, and release gates remain **NOT RUN**.
- Replaced the B01 review transport with closed Version 2 schemas and tools.
  Version 1 responses are historical and cannot enter the current route.
  No wrapper or upgrade path converts them.
  The packet, request subject, decision set, and source-record contract remain unchanged.
  Private preflight emits an unauthenticated candidate and grants no authority.
  External verification, admission, and adjudication remain unimplemented.
  The shared reader now rejects FIFO replacement without blocking.
  The selector evidence closure rotates that identity without changing its review subject.
- Added a non-normative B01 low-overhead runtime and ecosystem recommendation.
  It selects prepared contexts, bounded single-owner state, one-decode data
  paths, an allocation-independent local ESTOP latch, and provider-first role
  adapters. It also records current implementation conflicts. It does not close
  an ADR, authorize the rebaseline, or change the candidate wire.
- Reopened B01 candidate claims after cross-repository review found two unresolved
  boundaries. The declared metadata-entry ceiling has no accepted message-class
  and decoded-path assignment or equal preallocation enforcement. Checked codec
  and plant paths can invent missing values, lose unit consistency, and do not
  enforce installed-profile Active admission. The ADR amendments remain **PROPOSED**;
  normative bytes, the compact hash, and release status are unchanged.
- Added a non-normative standalone-handoff audit cut and reviewer-commentable
  `T000`–`T119` review ledger. All tasks remain open, release authorization remains
  false, the requested `0.9` line requires a separately reviewed normative
  rebaseline, and no DOI or Zenodo archive is assigned.
- Added a separate schema-2.0 max-effort handoff source index, updated-cut audit,
  and reviewer-commentable `T000`–`T145` review ledger. Exact guards retain all
  146 tasks and 2,920 lens reviews as `OPEN`, record the handoff's serial-DAG/wave
  contradiction and stale 268-vector claim, and preserve `NO_GO` without rewriting
  the earlier 120-task history.
- Added a reproducible 21-column file-review ledger for all 828 immutable Git blobs
  in the reviewed cut. It records the completed internal AI-assisted inspection,
  zero independent reviews, open findings, and no release authorization.
- Added deterministic local threat, latent-path, supply-chain, requirement-
  traceability, and convergence artifacts. The generated controls retain OPEN and
  NOT-RUN states and cannot turn repository inspection into release authorization.
- Added an exact 14-vector canonical-JSON matrix across all 16 ordered Rust,
  TypeScript, Python-FFI, and C-FFI surface pairs, plus a schema-discovered proof
  for every reachable TypeScript stable-integer path. The FFI rows are explicitly
  Rust wrappers rather than independent implementations.
- Added a bounded validation-only wire-0.8 capture migration path that rejects
  missing units, frames, session lineage, authority, epistemic status, or stream
  continuity instead of guessing a native-1.0 reconstruction.
- Added deterministic CycloneDX 1.6, dependency/feature/generator/asset, license,
  vulnerability, and provenance-policy evidence, plus a manual held-dossier
  workflow for exact-revision double builds, checksums, and hosted attestations.
  The workflow cannot tag or publish and does not satisfy any external gate until
  one immutable final artifact set is actually built and independently verified.
- Patched both NCP Zenoh dependency roots to the reviewed immutable
  `zenoh-transport 1.9.0` backport at
  `9045545b72a77602a87f40203cb614b48157b4bc`. The backport selects fixed
  `lz4_flex 0.11.6`, updates its `twox-hash` dependency to `2.1.3`, and selects
  non-yanked `spin 0.9.9` and `0.10.1`. Its qualification lock also selects fixed
  `crossbeam-epoch 0.9.20`, `rand 0.8.6` and `0.9.4`, `quinn-proto 0.11.15`,
  `rustls-webpki 0.103.13`, and `serde_with 3.21.0`. Its pinned
  `cargo-deny 0.19.9` gate rejects yanked lock entries and current RustSec
  vulnerabilities. This removes `RUSTSEC-2026-0041` from both root locks. The
  checker verifies the exact fork
  revision, tree, tracked files, and reviewed delta from the checksum-bound
  registry source. Cargo does not verify Git signatures. Root patches do not
  propagate from a published library dependency. Without the consuming-root patch,
  each normalized source archive resolves registry `zenoh-transport 1.9.0` to
  advisory-affected `lz4_flex 0.10.0` and its `twox-hash 1.6.3` dependency. The
  checker does not compile that fallback. It applies the exact patch at each
  consuming test root before compilation. Exact resolution and fetch can use
  network access. Cargo dependency access is offline only during compile and test.
  The checker claims no host or child-process network isolation and no host
  filesystem isolation. Receipt schema v3 retains the exact conditioned locks and
  three checksum-bound registry crates. It classifies fork source verification and
  upstream delta verification as point-in-time local-process attestations and does
  not retain the exact fork source bytes.
  It runs the fork's compression-enabled library tests and exact
  `security_backport` regression. It records point-in-time source comparisons for
  both consumers before and after the compile phase. It does not retain a
  compiler-input trace or command transcript. The result is only
  `CONDITIONAL_PASS`, with `package_self_contained=false`,
  `self_contained_distribution_gate=OPEN_FAIL_CLOSED`, `decision=NO_GO`, and
  `release_authorized=false`. The candidate remains release-blocked.
- Hardened candidate package construction against Git replacement refs,
  repository-local export attributes, ambient Python imports, caller Cargo
  configuration, credential environment variables, archive path attacks, and
  unbounded archive expansion. Crate inspection bounds GNU and PAX extension
  metadata before parsing and streams regular members from validated extents in
  fixed chunks. Thus, Python tar read-ahead cannot reject a valid crate or relax
  the metadata limits. The builder now binds each archived file to the exact
  replacement-disabled Git blob and mode. The npm builder materializes the same
  type of exact tree directly. Outer package stages use isolated Python and a fresh,
  config-free Cargo home that receives one locked fetch before compilation is
  forced offline. The npm receipt now binds all 132 files in the installed
  TypeScript package to a reviewed Bun-lock, registry-integrity, and normalized
  package-tree control before and after compilation. It also distinguishes the
  45-byte compiler launcher from the complete compiler package and binds the Node
  executable. The normalized tree covers regular-file contents only. The registry
  tarball digest is a reviewed expected association: its bytes are neither retained
  nor read by the builder, so the receipt does not claim build-observed derivation.
  Receipts retain tool hashes but no local absolute paths. The
  dossier verifier recomputes retained bytes and receipt consistency; it does not
  rebuild packages or reexecute builder-local comparison, install, or behavior
  attestations.
- Ran exact hosted CI `29414498370` and held-dossier workflow `29414924349`
  successfully for source `ef357d20692f707e185495dcfd16b16556fec264`. The held
  artifact `8342883563` has SHA-256
  `b2228a89232e3751a3fc205dbda1f66cc07eac7c1f7811f5cdea0a44d6277ed5`;
  its nine packages plus aggregate checksum subject passed constrained exact-source
  verification against SLSA attestation `35446154` (Rekor `2172913900`, canonical
  bundle-object SHA-256
  `eac629acd68a9e2f63097508655fb9ea77ebdeae192c15818c2a0d8df08be9f5`),
  and the aggregate CycloneDX attestation `35446158` (Rekor `2172913945`, canonical
  bundle-object SHA-256
  `fc85bb970b4835128f0b1a71818c38a330bd306528b238058aa4d43b6fdff2c9`).
  This is one-platform held candidate evidence with `release_authorized=false`,
  not a tag, publication, DOI/archive deposit, final publisher signature,
  independent clean-room reproduction, multi-platform release set, or external
  certification. At that historical source, `RUSTSEC-2026-0041` and the
  unavailable `production-secure` principal binding were release holds. The
  current backport remediation is outside that held dossier. The principal
  binding and all external gates remain unresolved, and the decision remains
  `NO_GO`.
- Made the Python source distribution carry a lockfile resolved for its exact
  two-crate packaged workspace. Candidate construction now performs a strict
  offline-only pruning of the full workspace lock, forces Cargo network access off,
  proves that no retained package identity or non-edge metadata changed, rebuilds
  the sdist twice, and requires the extracted source and rewritten dependency edges
  to resolve to the exact all-feature package closure under `--locked --offline`.
  Hosted CI runs this focused preflight before a held dossier can be attempted.
- Unified direct and sdist-rebuilt Python wheels on one locked, offline, stripped
  release-profile command with incremental compilation disabled. Direct wheels use
  separate clean targets and exact byte comparison; the sdist-rebuilt wheel retains
  independent install, identity, and behavior smoke. This avoids path-sensitive
  development-link UUID variation while retaining normal Mach-O `LC_UUID` and
  linker-generated ad-hoc code-signature metadata; it does not imply a publisher
  signature or release authorization.
- Canonicalized local Rust package patch paths before Cargo resolves staged and
  extracted unpublished dependencies, preventing filesystem aliases such as macOS
  `/var` and `/private/var` from producing different package identities while
  retaining the exact `--locked` guard.
- Made the tag-triggered packaging workflow fail before archive construction while
  `release_allowed=false`, and renamed `scripts/check.sh` output as local preflight
  evidence so a green local run cannot be mistaken for external release approval.
- Previously bound the `RUSTSEC-2026-0041` transitive exposure to Zenoh 1.9.0's
  exact resolved feature graph. The current candidate replaces that risk
  disposition with the exact fixed backport above. Default features and transport
  compression remain disabled, and downstream feature unification is unsupported.
- Updated `anyhow` to 1.0.103, removing its resolved advisory while retaining the
  separately documented Zenoh/`lz4_flex` exposure at that source and its disabled
  compression path.
- Added public-registry namespace ownership as an explicit pre-release gate. Local
  archives remain packageability evidence only because the intended crates.io
  `ncp-core` and PyPI `ncp` distribution names identify unrelated projects.
- Reclassified historical performance plots and comparisons as non-normative,
  removed unmatched cross-system faster/slower claims, and made SVG generation
  deterministic with exact tool versions and strict benchmark-input validation.
- Corrected the Zenoh ACL to an exact default-deny source/destination flow matrix,
  concrete one-session action/data routes, and four protocol-closed RPC verbs;
  removed unused DELETE authority and added broad-selector, wildcard-publisher,
  and negative RPC-role probes. Also centralized pre-copy `ZBytes` frame admission,
  added a single-fault missing-authority CloseSession vector, pinned Buf remote
  generator versions/revisions, and regenerated current-wire diagrams. These are
  local candidate improvements; live security and other external acceptance gates
  remain **NOT RUN**.
- Added closed identity/role/plane claims, named security profiles and digests,
  session-bound authority leases, idempotent mutation contexts, authenticated
  responder receipts, plant profiles, stable capability negotiation, and explicit
  channel requirements.
- Added one universal bounded-JSON policy, four-plane queue semantics, audit/event
  registries, a mandatory self-describing exact-set corpus, and an independent
  TypeScript validator/client.
- Made Rust and TypeScript safety-governor output pass semantic validation and
  bounded-JSON preflight over exact serialized bytes. Safe frames now use an
  atomic full-union, negotiated-only, then empty-channel fallback. A missing or
  noncanonical attributable stream/session envelope latches locally and returns a
  non-wire error. A successful standalone result is a bounded wire-shape
  candidate, not publisher admission. The governor owns no stream-position
  allocator or high-water mark, and existing fail-safe normalization to `seq=1`
  does not establish freshness. The owning publisher must assign and admit the
  next fresh position together with the exact route and live generation. Python
  maps the error to `ValueError`; the C ABI returns `NULL`. This changes
  informative candidate APIs, not wire 1.0.
- Changed the breaking candidate API `NeuroControlLoop::tick` from `CommandFrame`
  to `Result<CommandFrame, ControlLoopTickError>`. Errors distinguish loop-local
  candidate exhaustion, transport-owned stream exhaustion, synchronous transport
  rejection, a panic during transport admission, invalid or inconsistent
  transport-admission positions, and `SafetyGovernError`. Loop-local exhaustion
  occurs before the controller runs. The other errors occur after controller or
  governor work but before local admission success and status emission. An unwind
  or invalid admitted result has ambiguous transport-side effects and never grants
  local operation success. The loop contains the panic and permanently retires
  that loop/transport binding; later ticks perform no sensor, controller, command,
  or status work, and recovery requires fresh construction. `Ok` with an
  accepted sensor carries a wire-valid transport position that stays on one epoch,
  strictly advances for a new slot, and exactly repeats for pending replacement;
  it means bounded local slot admission, not network delivery. Before the first
  accepted sensor, `Ok` is only the local governed fallback plus status; the
  command is not offered to the transport. A trustworthy tick-clock high-water
  sample is retained even when governance or
  command admission returns an error, so a later rewind cannot re-anchor liveness.
  A controller panic latches retirement of that controller within the loop. It is
  never stepped or trusted again, later ticks remain non-Active, and recovery
  requires a fresh loop/controller generation because unwind containment cannot
  prove partially mutated controller state safe.
  This changes the informative Rust API, not wire 1.0.
- Corrected the plane registry to expose named sensor/command routes but only one
  exact observation route, and made action overflow explicitly retain the highest
  fail-safe severity (`ESTOP` over HOLD/non-active over Active) with equal-severity
  latest-wins replacement.
- Split the machine release policy into required pre-release gates and non-blocking
  post-publication validations, adding the missing performance/resource profile and
  structural regression checks for both phases.
- Upgraded the candidate Markdown gate to verify same-file and cross-file
  GitHub-style heading anchors, duplicate-heading suffixes, explicit HTML anchors,
  and non-ignored untracked candidate documents.
- Reconciled current documentation with Engram's explicit in-progress native-1.0
  migration without treating it as installed/live certification, and time-bounded
  the earlier dirty-worktree receipts that migration and later normative edits
  superseded.
- Qualified NEST recorder-drain complexity and chunk/RNG invariance, separated Zenoh
  wire DROP from adapter-side replacement, and made clear that physical-chip output
  needs a future provenance discriminator rather than a false simulation label.
- Made `ErrorFrame.code` required and closed over the error registry. Missing or
  unknown codes fail validation; generic malformed-message RPC failures use
  `NCP-WIRE-001`, contained implementation failures use `NCP-INTERNAL-001`, and
  diagnostics no longer substitute for machine-readable classification.
- Corrected lifecycle correlation across the Rust and independent TypeScript
  validators: nested step/run stimuli now match the outer generation, session IDs
  use the 64-byte UTF-8 ceiling, successful receipts require `succeeded`, error
  receipts require `rejected`/`cancelled` plus the exact session pair, and the typed
  Zenoh client fences replies by generation, operation ID, and request digest.
  Generated schemas now require every `SessionRef` and `StreamPosition` identity
  member. This is a wire-1.0 candidate correction with an updated complete
  normative digest; it does not change the protobuf structure/compact hash or
  release/certify the candidate.
- Added package, wire, compact-proto, complete-contract, and non-certifying build
  identity introspection across Rust, TypeScript, Python, C/C++, and the gateway.
  The checked-in RC reports `unreleased-worktree`; it is not a source revision.
- Froze the wire-1.0 JSON candidate baseline at `conformance/baseline/v1.0.0` and
  added exact/current and additive-compatibility verification. This is an audit
  snapshot only; it is not a tag or release claim.
- Added a read-only released-baseline registry and gate that binds the annotated
  tag object, peeled commit, fixed path, and exact Git subtree for every frozen
  `v0.5.0`–`v0.8.0` baseline. Missing, extra, changed, symlinked, or moved content
  and missing, moved, or lightweight tags fail; this is an integrity check, not a
  new release, signature, or artifact-certification claim.
- Replaced the stale Buf comparison to `v0.7.0` with a registry-derived same-major
  gate. The initial `ncp.v1` candidate explicitly has no released v1 baseline and
  is never compared with intentionally incompatible `ncp.v0`; after a v1 release is
  registered, later v1 work compares with the latest verified annotated release's
  peeled commit. Deterministic hostile tests reject malformed, moved, reordered,
  mismatched, or symlinked registry/tag/proto inputs.
- The complete local `scripts/check.sh` matrix passed for the current dirty
  candidate snapshot on 2026-07-14, including five clean Rust package archives,
  an installed abi3 wheel, root/nested npm tarballs, the C++ demo, real local TCP
  Zenoh tests, bounded pure-Python JSONL ingress, dependency policy, and Buf. The
  run was a dirty, uncommitted worktree and is therefore time-bound preflight, not
  immutable release evidence; external pre-release gates remain not run and
  release-blocking.
- Closed every operational enum except `Mode`; unknown modes retain their exact
  string for relay but never authorize actuation and govern as HOLD. Unknown model,
  channel, stimulus, observation, simulation, role, or requirement values now fail
  at their semantic use sites across Rust, TypeScript, schemas, and hostile corpus
  cases.
- Bounded reply admission before owned allocation in local and Zenoh Rust RPC paths,
  the browser WebSocket client, gateway bridge, and the dependency-free PyNEST E2E
  client. Oversized transport diagnostics are prefix-bounded and preserve the
  stable `NCP-LIMIT-001` classification.
- Removed the Engram-specific default WebSocket URL from the TypeScript package;
  callers must supply a deployment endpoint. Binary browser replies are rejected
  without conversion, and outer UTF-8 byte counting no longer creates a duplicate
  `TextEncoder` allocation.
- Advanced the locked transitive `spin` 0.9.8/0.10.0 releases immediately after
  upstream yanked those lines to the non-yanked compatible replacements
  0.9.9/0.10.1; no advisory waiver or source fork was introduced.
- Closed the final Zenoh queue-policy drift: control admission now uses the
  normative 128-request ceiling, and typed observation subscriptions use an
  explicit 64-frame drop-oldest queue with a cumulative low-cardinality counter.
- Bound typed Zenoh perception and action payloads to the exact `session_id`
  encoded in their publish/subscribe key, including same-session enforcement for
  ESTOP, and added cross-session publish and raw-bypass subscriber regressions.
- Made authority renewal issuer- and holder-authenticated and legal only while the
  existing receiver-local monotonic deadline is strictly unexpired. Expired renewal
  fails to HOLD and requires a newer acquisition; serialized lease possession alone
  no longer renews authority.
- Made ESTOP reset a real generation retirement in the reference state: the old
  `AuthorityMachine` closes permanently and the old `ActionBuffer` retires. Neither
  can reopen, reacquire, renew, reconnect, or reactivate; fresh `SessionOpened`
  state is required. Python adds `ActionBuffer.is_retired()`, and the C ABI adds
  `ncp_action_buffer_is_retired`.
- Removed all expiry-based stream re-anchoring. Action buffers and the reference
  loop bind one declaration to one epoch/high-water forever. A
  `CommandWatchdog` tracks sequence within a caller-scoped stream context and
  requires a fresh instance for a fresh declaration. Lower or equal positions and
  foreign epochs remain rejected after expiry at the complete admission boundary,
  and restart requires a fresh declaration.
- Required positive own-stream positions for `ControlStatus` and `LinkStatus`, made
  the reference loop publish 1..2^53−1 without repeating the maximum, and enforced
  `LinkStatus.observed_stream`/`last_arrival_seq` joint presence and high-water
  coherence in Rust and TypeScript.
- Changed `ControlTransport::send_command` to return `CommandSendOutcome` so the loop
  distinguishes accepted slots, prepublication replacement, exhausted
  transport-owned streams, and synchronous rejection. Accepted and replaced
  outcomes carry the exact transport-assigned position. The loop does not falsely
  advance its caller-side candidate position after replacement or rejection.
- Reworked `ZenohControlTransport` around one transport-owned action epoch/sequence
  allocator shared by Active, HOLD, and ESTOP. An attempted put consumes its
  position. Ambiguous fail-safe delivery latches Active rejection until a newly
  submitted fail-safe at a new position succeeds; exact-byte/position busy retry is
  forbidden, and `fail_safe_delivery_pending()` exposes the state.
- Routed C/C++ `ncp_validate` through the canonical bounded-JSON preflight before
  generic deserialization, including oversized, depth/node-budget, and duplicate
  top-level-key regressions.
- Corrected the secure-adapter boundary: TLS/ACL config validation cannot bind an
  `IdentityClaim` when the current Zenoh callback surface exposes no authenticated
  peer principal. `ZenohBus::open_secure` now fails closed before transport open;
  configuration fixtures and local tests are not production-security evidence.
- Added an explicit authenticated terminating 0.8→1.0 translation API. Ambiguous or
  context-free legacy inputs fail closed; `ncp-gateway` remains a same-wire native
  lifecycle edge and is not the migration translator.
- Excluded bare `NCPB`, `BulkObservation`, protobuf runtime transport, gRPC,
  delegation, and transparent proxying from stable 1.0.
- Kept the candidate release-blocked pending live security, two independent
  installed non-Rust peers, fault/soak, fuzz/sanitizer, performance, supply-chain,
  clean-room, and qualification of all eleven exact consumer and extension role
  subjects. The historical six-surface inventory is not a role receipt.
  Publication follows those gates; install and emergency-revocation validation
  follow publication.

## [SDK 1.0.0] - 2026-09-28

A separate release line for the standalone `ncp-local` packages, tagged
`sdk-v1.0.0`. It changes no wire value, protocol package version, contract
manifest, or released baseline.

### Released

- `ncp-local` `1.0.0` for Rust and Python: the modular owner and client contract,
  the local-lockstep descriptor, bounded frames and buffers, exact typed digests,
  retained outcomes, and acknowledgements.
- GitHub release assets: the Python wheel, the Rust package archive, a source
  archive of the tagged tree, SHA-256 and SHA-512 checksum lists, and a provenance
  record.

### Not released

- The `1.0.0-rc.1` protocol candidate (wire `1.0`). The protocol tag `v1.0.0`
  stays reserved.
- The fixed-role reference release `local-v1.0.0`. Its receipts remain open.
- Modular product v1 and any package-registry upload.

### Evidence

- The complete local gate and the hosted CI run for the tagged commit, reproducible
  wheel and package-archive builds, and a clean installation that passes the SDK
  suites. The provenance record attached to the release reports each result.

## [0.8.0] - 2026-07-12

### Wire 0.8 (breaking)

The `v0.8.0` release speaks wire `0.8` with contract hash `d1b50a2d8a265276`. It
replaces the overloaded top-level `seq` with typed stream identity and source
correlation, fences session incarnations, and requires session identity on the
control plane. Its frozen JSON baseline (`conformance/baseline/v0.8.0/`),
cross-language release gates, and coordinated consumer pins establish it as the
latest immutable release. This is increment 1 of the wire-0.8 line
(see `docs/wire-0.8-stream-identity.md`); authority leasing (F-02), `publisher_id`
binding, and applied-command/stop acknowledgements are deferred to later increments.

#### Changed (wire contract and addressing)

- The single top-level `seq` — overloaded as an origin delivery sequence on
  `SensorFrame` but a source echo on `CommandFrame` / plane `ObservationFrame`,
  which `LinkMonitor`/`ActionBuffer` then misread as delivery loss (F-01) — is
  deleted and `reserved` (number **and** name) on every data-plane frame. There is
  no 0.8 alias.
- Every data-plane frame carries `stream: StreamPosition {epoch, seq}`: `epoch` is
  an opaque per-incarnation UUIDv4 (equality-only, unordered), `seq` starts at 1
  per epoch and strictly increases. `stream` is the **only** sequence read for loss
  accounting, `LinkMonitor`, and `ActionBuffer`.
- `source: StreamPosition` carries the directly-driving frame's `{epoch, seq}` for
  correlation/provenance only (never loss accounting). `source` **absence** replaces
  the old observation `seq == 0` sentinel; `command.source` is scoped to the
  enclosing frame's session, and cross-session source references are invalid.
- A server-issued `session: SessionRef {generation}` is issued on
  `SessionOpened(ok=true)` and required on every post-open session-scoped frame
  (Step/Run/Close/SessionClosed/Stimulus and the data plane), conditional on
  `ErrorFrame` (both or neither). The effective session identity is the inseparable
  pair `(session_id, generation)`, validated atomically under the session lock
  **before any side effect**, with no key→`session_id` or active→`generation` repair.
- `session_id` is now **required on the control plane** (`SensorFrame`,
  `CommandFrame`, `ControlStatus`) for transport-agnosticism: the normative gRPC
  `Control` stream has no Zenoh key to recover identity from, so the frame is
  self-describing and the Zenoh key becomes a redundant equality-checked binding.
- `t` is uniformly this publisher's local monotonic creation time scoped to
  `stream.epoch`; the driving sensor's time travels explicitly in optional
  `source_t`. No frame smuggles another peer's clock into `t`.
- `LinkStatus` reports the monitored stream's `observed_stream` (`{active epoch,
  forward high-water seq}`), its own `stream`, and `session`; `last_arrival_seq`
  is optional. Reorder/duplicate diagnostic counters are deferred until a bounded
  reorder window is normatively fixed.

#### Safety and robustness

- Receivers key stream state by `(session generation + authenticated publisher +
  routing key + message kind)` and keep `active_epoch`/`last_seq`/`retired_epochs`.
  A foreign random epoch cannot auto-replace the active stream (the foreign-epoch
  hijack is closed); a retired epoch is rejected even with a large seq; a duplicate
  or stale `seq` never refreshes the command watchdog.
- Session fencing rejects stale-generation and wrong-`session_id` traffic before any
  stimulus, advance, close, TTL refresh, epoch/seq state change, mode change, or
  ESTOP latch — a wrong-session ESTOP does not latch.

### Migration

Consumers re-pin to `v0.8.0` and move every `.seq` join to the typed
`stream`/`source` `{epoch, seq}` (observers correlate on `source`; bodies stamp
`stream`, copy `source`, and carry `session_id`/`session.generation`). See
`docs/wire-0.8-stream-identity.md` §11.

## [0.7.1] - 2026-07-11

Wire `0.7` and `CONTRACT_HASH=f05e328cad20959d` are unchanged from `v0.7.0`.
This patch replaces no tag: `v0.7.0` remains immutable.

### Fixed

- Updated the one `ncp-zenoh` format invocation rejected by the mandatory Rust
  1.88 Clippy `uninlined_format_args` lint, restoring a green release gate.
- The generic consumer re-pin tool now updates an explicit Cargo dependency
  `version` constraint together with its Git `tag`; previously a `0.6.0`
  constraint could make a correct `v0.7.0` tag fail dependency resolution.

### Changed

- Advanced the post-release Buf breaking baseline to the first wire-0.7 tag,
  `v0.7.0`, while keeping that frozen wire baseline unchanged for every 0.7 patch.

## [0.7.0] - 2026-07-11

### Wire 0.7 (breaking)

The `v0.7.0` release speaks wire `0.7` with contract hash
`f05e328cad20959d`. Its frozen JSON baseline, cross-language release gates, and
coordinated consumer pins establish it as the latest immutable release.

#### Changed (wire contract and addressing)

- Lifecycle RPC requests use exact transport keys
  `{realm}/rpc/{request_kind}` (`open_session`, `step_request`, `run_request`,
  `close_session`); servers declare `{realm}/rpc/*`. Structured `wire key`
  annotations now participate in `CONTRACT_HASH`, allowing per-verb transport ACLs.
- Every JSON `int64` value is restricted to ±(2^53−1), preventing Rust/C/Python
  peers from accepting values a JavaScript peer rounds to different bytes. The
  validators also agree with JSON Schema/JavaScript that integral spellings such
  as `1.0` and `1e0` are integers, while fractions remain invalid.
- Wire-version components share one exact grammar in every SDK: one or two
  unsigned ASCII-decimal `u64` components, with no sign, whitespace, patch, or
  overflow. TypeScript uses `BigInt` so it does not impose an accidental 2^53
  parser limit that Rust/Python/C++ lack.
- Rust preserves unknown non-empty enum strings for diagnostics and lossless relay,
  but all wire enums except `Mode` are closed at semantic ingress. `Mode` alone is
  same-major extensible: only exact `mode="active"` grants actuation, and every
  unknown/additive mode is governed as HOLD. Rust also rejects
  programmatic `Mode::Unknown("active")` collisions before validation or
  serialization, so an in-memory non-authority cannot canonicalize into authority.
- `kind`, nested stimulus identity, complete successful-session provenance, and
  explicit scientific-boundary assertions are enforced rather than fabricated.
- RPC failures are typed/versioned `ErrorFrame`s, and clients verify reply session
  identity before accepting a success.
- Observation maps are keyed by a unique series name, while each nested
  `Observation.port` retains the negotiated port. Multiple recordables from one
  port are therefore representable without collisions.
- `SessionOpened` success/failure fields are internally consistent: successful
  replies require matching top-level/provenance backends and no error; failures
  require an explanation and carry no success provenance.
- Envelope timestamps are now unambiguous: `t` is producer-local monotonic
  seconds, `seq` is the cross-plane join key, and `sim_time_ms` / observation
  sample times are simulation milliseconds.

#### Safety and robustness

- Active commands require a finite positive TTL, at least one finite command
  channel, complete finite predictive steps, and finite positive horizon cadence.
  Horizons are bounded by TTL and `MAX_HORIZON_STEPS = 65_536`; enforced TTL is
  capped at 60 seconds.
- Safety-governor and ActionBuffer ingress now fail closed on malformed wire
  envelopes in Rust, Python, TypeScript, and C/C++, while an inbound ESTOP still
  latches before validation.
- Safety-limit negotiation no longer trusts the first declared channel:
  `from_capabilities` selects only canonical `pose_position` /
  `velocity_setpoint` specs and requires `vec3`, width 3, and exact `m` / `m/s`
  units when the corresponding limit is enabled. Live tick-0 and horizon values
  repeat the unit/width gate, so mislabeled or truncated vectors HOLD instead of
  understating magnitude. Rust/TS and the shared cross-language govern corpus pin
  the behavior.
- Geofence enforcement is prospective under the documented kinematic command
  model, not merely reactive: it projects the
  canonical velocity trajectory through the full TTL/horizon actuation window,
  preserves safe inward motion, and HOLDs or truncates before a crossing. An
  unsafe first future step now HOLDs the entire command because an empty horizon
  means legacy tick-0 replay, not immediate drain. TTL expires at the deadline
  (`>=`), never one scheduler tick later; sensor freshness uses the same inclusive
  boundary. Geofence projection also requires matching effective sensor/command
  coordinate frames.
- Resetting an ESTOP-latched `ActionBuffer` clears the buffered command, sequence
  anchor, and watchdog timestamp; reset alone can never revive pre-ESTOP
  actuation. Stateful buffer decisions are pinned in the shared behavior corpus.
- Every non-Active command clears `ActionBuffer` actuation before envelope/sequence
  rejection, so a duplicate or malformed HOLD cannot leave the previous Active
  horizon running. Total-silence escalation and current geofence evaluation run
  before command-mode validation, so a controller's HOLD cannot mask sustained
  sensor silence or an already-breached boundary and suppress ESTOP.
- `CommandWatchdog` retains a local clock high-water mark: a backward/non-finite
  step revokes authority until time catches up **and a fresh command arrives**;
  merely reaching the old timestamp cannot revive a stale setpoint.
- `NeuroControlLoop` rejects invalid sensors/rates, does not step a controller on
  stale input, rejects an in-place sensor epoch restart, permanently retires a
  controller after panic, detects cross-tick and mid-tick clock reversal, echoes
  sensor seq/t/frame, and normalizes TTL before geofence projection. It publishes
  no action before a truthful stamped sensor exists and never turns invalid output
  into actuation. A restart requires a fresh declaration and loop/controller.
- `LinkMonitor` rejects unstamped/precision-unsafe sequence values, uses an
  inclusive CUSUM threshold, and caps JSON counters.
- Bulk encoding/decoding is fallible and bounded: duplicate/control-character
  names, non-zero padding, overlapping regions, conflicting payload columns,
  type-confused observation columns, non-finite reconstructed data, unchecked
  narrowing, and allocation amplification are rejected. Directory width is
  capped at 4,096 columns and region overlap validation is `O(n log n)`, closing
  the former pairwise-parser CPU amplification path.
- `CodecSpec::encode_checked` / `decode_checked` validate complete wire frames,
  finite monotonic ranges, supported rate/readout modes, unique mappings, safe
  neuron counts, and bounded component counts; bindings expose the checked path
  instead of silently encoding invalid inputs.
- Bare NCPB blocks are no longer accepted as observation frames. `BulkBlock`
  remains a golden-vector-pinned local/offline codec until a complete negotiated
  `BulkObservation` implementation ships in every SDK.

#### Security and deployment

- Realms are validated segment-by-segment; `Keys::try_new`, transport boundaries,
  and `ncp-gateway` reject wildcard/empty/control-character realm injection,
  including the invisible JavaScript-whitespace BOM (`U+FEFF`).
- The validated realm is immutable after construction, and fallible session/entity
  key builders let every wire-facing path reject key injection without panicking.
- The secure deployment assets now distinguish a complete mTLS/default-deny router
  (`deploy/zenoh-access-control.json5`) from strict peer clients
  (`deploy/zenoh-client-secure.json5`), with a safe exact-realm renderer.
- `ZenohBus::open_secure` requires client mode, TLS-only explicit endpoints, no
  listeners/discovery, CA + client credentials, and hostname verification.
- Local and Zenoh servers share one RPC boundary validator: exact selector and
  payload kind, request/reply session identity, response kind, typed error
  attribution, and handler panic containment are enforced before delivery.
- Zenoh RPC handlers execute on Tokio's blocking pool behind a 64-request cap
  covering both backend execution and reply delivery; completed tasks are reaped
  preferentially under sustained load. `serve_rpc` returns an abortable
  serve/reply task (an already executing synchronous call finishes normally),
  per-session subscriptions can be released, and closing a wrapper never closes
  a session borrowed with `from_session`.
- Generated JSON Schemas no longer publish deserialize-only failure sentinels as
  defaults. Required/const fields advertise no default, invalid NaN-as-null TTL
  annotations are removed, and the legitimate optional `mode="hold"` default is
  pinned by a recursive safety guard.
- Subscriber callback panics are contained, preventing one malformed sample from
  terminating a long-lived Zenoh subscription or suppressing healthy LocalBus
  subscribers; LocalBus queryable panics become explicit errors.
- Raw and typed Zenoh RPC clients expose per-call timeouts for long step/run
  simulations, avoiding accidental conflict with the gateway's backend timeout.
- `ZenohControlTransport` uses one latest-wins command dispatcher instead of one
  spawned task per tick. The pending slot is bounded to one frame, HOLD/ESTOP
  cannot be overwritten by Active, and a failed fail-safe publish is retried
  ahead of later actuation.
- NCP-aware data-plane subscriptions validate frames before callback delivery.
  Observation publishers/subscribers also bind payload `session_id` to the
  session encoded in the transport key, closing cross-session misrouting.
- The ACL grants command/observation/RPC authority only to the authenticated
  commander, sensor publication only to the robot, and read-only aligned data-plane
  access to observers.
- The live ACL verifier proves authorization with observer-received randomized
  nonces, same-plane positive baselines, denied-delivery absence, and a no-client-
  certificate quarantine check; local `put()` success is never treated as proof.

#### Conformance and supply chain

- Proto↔schema parity now checks types, cardinality, reverse coverage, nested
  required fields, enum strings, and lifecycle transport keys. The frozen-baseline
  manifest records recursive `$defs` shape for the forthcoming 0.7 snapshot.
- The shared behavior corpus exercises the stricter validation and safety outcomes
  across Rust, Python, TypeScript, and C/C++.
- CI actions are SHA-pinned with least-privilege permissions/timeouts; Bun installs
  are frozen, exact tool versions are used, and the audited dependency graph is
  refreshed.
- `scripts/check.sh` is now a complete local release gate, including isolated
  maturin wheel tests, the real C++ ABI demo, reproducible generated artifacts,
  schema/default/baseline checks, ACL proof self-tests, `cargo-deny`, and `buf`.

## [0.6.0] - 2026-07-06

**Wire 0.6 — the enforcement cut.** A **breaking** release: `NCP_VERSION` moves
`0.5 → 0.6`, so 0.5 and 0.6 peers fail closed against each other (pre-1.0 exact
`(major, minor)`). The break is **semantic, with an unchanged serialization** —
no proto field/type/encoding changed, so `CONTRACT_HASH` stays
`24e8e6e31e1dec8a`; what changed is what a conforming peer MUST send and what
receivers accept. Every pinned consumer re-pins to `v0.6.0` in lockstep.

### Changed (identity)

- **npm scope renamed `@sepehrmn/ncp` → `@sepahead/ncp`**, completing the
  `sepahead` org rename. This supersedes the earlier "keep the old scope"
  decision: the package is a git-tag import alias (never registry-published),
  and 0.6.0 already re-pins every consumer in lockstep, so the rename rides the
  same coordinated break at zero extra cost. Consumers update the dependency
  key and their `from '@sepahead/ncp'` imports when re-pinning.

### Changed (wire 0.6 — acceptance rules; breaking)

- **`ncp_version` is mandatory and value-checked on EVERY message** (closes the
  audited data-plane gap): `required_fields()` lists it for every `kind`,
  `gen-schemas` injects it into every schema's `required` plus a `const` pin,
  `validate()` rejects absent/incompatible versions, and an absent version now
  deserializes to a detectable `""` (field-level serde default) instead of
  silently defaulting to the receiver's own. Same for an absent `kind`.
- **Closed-loop seq discipline is mandatory** (removes the `seq == 0`
  always-accept escape hatch): `sensor_frame`/`command_frame` require a stamped,
  strictly-increasing `seq >= 1`; `CommandWatchdog`/`ActionBuffer` never accept
  `seq < 1` (an ESTOP still latches regardless — a fail-safe is never dropped);
  the `NeuroControlLoop` treats an unstamped sensor as absent and consumes only
  ACCEPTED frames (a replayed regression can no longer steer or be echoed).
  **Restart recovery without a wire epoch field:** a strictly-LOWER seq
  re-anchors a new stream epoch only once the stream has already expired; an
  EQUAL seq never re-anchors (no duty-cycled liveness from a frozen/replayed
  frame); the loop resets its `LinkMonitor` on an epoch re-anchor (new
  `LinkMonitor::reset`).
- **Observation-plane seq stamping is normative:** an `observation_frame`
  PUBLISHED on the observation plane must echo the driving `SensorFrame.seq`
  (`>= 1`; enforced by `ncp-zenoh::publish_observation`); `seq == 0` remains the
  pull/RPC-reply form (`validate()` allows `>= 0` for the kind; negatives
  reject).
- **`SafetyGovernor` latches on an INBOUND ESTOP command** instead of
  downgrading it to a non-latching HOLD — "a fail-safe is never dropped" now
  holds at every layer (new `inbound_estop_latches` corpus vector, replayed by
  all four language runners).

### Added

- **`ncp_core::WireFrame` + `decode_validated`** — the one-call typed data-plane
  ingress (kind check + version gate + seq bound, no `serde_json::Value`
  detour); wired into `ncp-zenoh`'s subscriber and publish gates
  (`put_sensor*`, `publish_command*` — ESTOP always passes, `publish_observation`
  — NCPB bulk blocks pass through). `ZenohNcpClient` RPC replies are now
  `validate()`d; `ZenohControlTransport::send_command` refuses to publish a
  wire-invalid frame (loud for Active, silent for the benign pre-first-sensor
  HOLD; ESTOP always publishes).
- **ncp-ts plant-side safety port** (`safety.ts`): `SafetyGovernor`,
  `CommandWatchdog`, `ActionBuffer`, `maxHorizonLen`, `assertWireFrame` — the TS
  peer now replays the FULL `govern` corpus (previously out-of-scope) plus
  seq/ttl/latch self-checks in `check-behavior.mjs`; the client hard-gates every
  reply's `ncp_version`.
- **Persistent (latching) governors in the bindings** — `ncp.Governor` (Python
  class) and `ncp_governor_new/govern/reset/is_estopped/note_link/safety_ok/free`
  (C ABI): the ESTOP latch survives across calls, which the one-shot
  `govern`/`ncp_govern` wrappers cannot provide by construction (they remain for
  stateless/corpus use, now documented as such). Latch regression tests in both
  bindings + the C++ demo.
- **`conformance/baseline/v0.6.0/`** — the frozen wire-0.6 baseline
  (`check_wire_baseline.py --freeze`).
- New behavior-corpus vectors: mandatory-version + seq-bound `validate` cases,
  wire-flip `check_version` cases, and `inbound_estop_latches` (govern).

### Fixed

- `diagnose_version` now flags an ABSENT or non-string `ncp_version` instead of
  returning `None` (the data plane can log why a version-less frame was
  dropped).
- The `ncp_validate` (C ABI) / `ncp.validate` (Python) canonical output now
  round-trips the kind-injected document, so an omitted-`kind` input yields the
  declared kind instead of a fabricated or empty one.
- Two golden vectors (`run_request.json`, `step_request.json`) carried a stale
  nested `"ncp_version": "0.2"` — now `0.6` like the rest of the corpus.
- Stale `"0.4"` version example in the `ncp_version()` C-ABI doc comment.

### Migration (consumers)

Re-pin to `tag = "v0.6.0"`, then: stamp `seq` starting at 1 on every published
`sensor_frame` (strictly increasing per stream), echo it on `command_frame`,
carry `ncp_version` on every message (SDK constructors do this), and stamp
`ObservationFrame.seq = driving sensor seq` when publishing on the observation
plane. Receivers: decode via `decode_validated` (Rust), `assertWireFrame` (TS),
`validate` (Python/C ABI). Unknown `kind`s on glob subscriptions should be
skipped before validation (additive kinds remain non-breaking). Onboarding a
NEW consumer still requires zero NCP-repo changes: pin the tag, stamp/echo seq,
carry the version, and drop a `.ncp-consumer` descriptor in YOUR repo.

## [0.5.3] - 2026-07-05

Safety-governor and link-monitor hardening plus a documentation-accuracy pass —
**no wire change**. `NCP_VERSION` stays `0.5` and `CONTRACT_HASH` stays
`24e8e6e31e1dec8a`; every fix is local (fail-closed) behaviour. Same-`0.5` peers
interoperate, so a re-pin is not strictly required — but it is how a consumer
actually *receives* these safety fixes, so re-pinning is recommended.

### Fixed (additional safety hardening, this release)

- **`ncp-core/src/resilience.rs` — `ActionBuffer::active` fail-OPEN on `mode=Init`.**
  The actuation gate was a DENYLIST (`Hold | Estop` HOLD, everything else drives),
  so an `Init` command — or any `Mode` variant added later — actuated by default.
  It is now an ALLOWLIST: only `Active` drives; every other mode fails safe to HOLD.
- **`ncp-core/src/safety.rs` — total link loss now escalates to latched ESTOP.**
  The CUSUM jam burst (`note_link`) only fires on *arriving* gappy frames, so a
  fully silent link sat in self-clearing HOLD forever. `govern` now escalates HOLD
  → latched ESTOP once total sensor silence exceeds `LINK_LOSS_ESTOP_FACTOR` (20)
  command-timeout deadlines (capped at `MAX_TTL_MS`), matching `note_link`'s stated
  intent. Wire-invisible: derived from the existing `command_timeout_ms`.
- **`ncp-core/src/safety.rs` — non-Active inbound mode normalized to HOLD.** The
  governor now returns a zeroed HOLD for any non-`Active` inbound command (defense
  in depth with the `ActionBuffer` allowlist), never forwarding an actuating
  setpoint under a non-Active mode.
- **`ncp-core/src/safety.rs` — bad `command_timeout_ms` now trips `config_fail_closed`.**
  A non-finite / non-positive timeout already forced HOLD, but `safety_ok()` still
  reported healthy; it now latches `config_fail_closed` so a misconfigured timeout
  is reported rather than silently wedged in a "healthy" HOLD.
- **`conformance/behavior/vectors.json`** gains cross-language govern vectors for the
  new behaviours (`link_collapse_escalates_estop`, `init_mode_holds`) and retunes
  `stale_sensor_holds` to a genuinely transient dropout — starting to close the
  gap that the fail-closed hardening had no cross-language conformance coverage.
- **`ncp-zenoh/examples/uav_drone_loop.rs`**: `% 10 == 0` → `.is_multiple_of(10)`
  (clean under newer clippy; `is_multiple_of` is available at the 1.88 MSRV).

### Fixed (from the prior hardening slice)

- **`ncp-core/src/safety.rs`**: a non-finite or negative `SafetyLimits` value
  (`NaN`/`±Inf`/`< 0` for `geofence_radius_m` or `max_speed_mps`) no longer
  silently *disables* enforcement. Because `NaN > 0.0` and `-5.0 > 0.0` are both
  false, the geofence/speed gates used to skip entirely (fail-OPEN); `govern` now
  latches `config_fail_closed`, HOLDs, and reports `safety_ok() == false`. `0.0`
  remains the documented "disabled" value. (`KNOWN_LIMITATIONS.md` medium ×2.)
- **`ncp-core/src/safety.rs`**: the sensor-staleness check and the
  `CommandWatchdog` deadline no longer fail OPEN on a backward (non-monotonic)
  clock step — `now_s < last` / `now_s < t` is now treated as stale/expired
  (HOLD), completing the earlier non-finite-clock guard.
- **`ncp-core/src/resilience.rs`**: `LinkMonitor` gap arithmetic (`seq - e`,
  `exp - first`) uses `saturating_sub`, so a mixed-sign extreme `seq` from a
  garbage/hostile peer can no longer overflow (debug panic / release wrap) and
  silently fail the jam detector open.
- **`ncp-core/src/resilience.rs`**: `max_horizon_len` returns `0` (no replay) for
  a non-finite `ttl_ms`/`horizon_dt_ms` instead of `usize::MAX` (from an
  `Inf as usize` saturation), so a garbage/`+Inf` ttl cannot authorise an
  effectively unbounded predictive horizon.

  All four add regression tests (`ncp-core` suite: 84 lib tests passing) and are
  `rustfmt` + `clippy -D warnings` clean; the cross-language behavior-conformance
  corpus is unaffected (its `govern` vectors all use finite, positive limits and
  forward clocks).

### Docs

- **`KNOWN_LIMITATIONS.md`**: rewritten to track each finding's **current
  status** rather than assert "none applied yet". All **3 high-severity** safety
  findings are marked resolved (commit `0672168`), plus the safety/resilience
  fixes above — **9 of 35 resolved**, 26 open (23 `safe`, 3 `wire-breaking`).
  Still-open items keep their concrete proposed fixes; the `codec` encode-fallback
  item is annotated as parity-coupled with Engram's `codec.py`.
- **`README.md`, `INTEGRATING.md`, `PERFORMANCE.md`, `RATIONALE.md`,
  `ROADMAP.md`**: corrected the stale "35 findings, none/3-high not yet applied"
  claim to reflect that the 3 high findings are fixed (9 of 35 resolved).
- **`INTEGRATING.md`**: added a worked **Engram (commander) + Prisoma (observer)**
  integration section — the RPC/version/advisory-hash policy a commander serves,
  and the real `ncp-observer` `open_realm` → `subscribe_{sensors,commands,
  observations}` → `(V,L,D,A)` (join on `seq`) → `finalize` observer flow.

## [0.5.2] - 2026-06-25

Code, CI, and documentation fixes — **no wire change**. `NCP_VERSION` stays
`0.5` and `CONTRACT_HASH` stays `24e8e6e31e1dec8a`; **`v0.5.0` remains the wire
baseline** (the `buf breaking` origin) and a `v0.5.0` peer is wire-identical to a
`v0.5.2` peer.

### Fixed

- **`ncp-cpp/examples/demo.cpp`**: the demo checked for version `"0.1"` but
  `ncp_version()` returns `"0.5"` — the pass condition was impossible and the
  demo always exited 1. Fixed to `"0.5"`. The `ncp.h` comment was stale too.
- **`ncp-core/src/keys.rs`**: key-segment validation (`debug_assert!` → `assert!`)
  is now enforced in release builds, not just debug. A caller passing a
  wildcard/slash-bearing session id (key-injection / cross-session leak) now
  panics fail-closed in every build, matching the runtime `check_id` guard
  `ncp-zenoh` already enforces at the transport boundary.
- **`ncp-python/src/lib.rs`**: docstring example showed `NCP_VERSION` as `"0.4"`;
  corrected to `"0.5"`.
- **`ncp-python/tests/test_smoke.py`**: `validate` smoke assertion was truthy-only
  (would pass on any non-empty string); now checks the canonical JSON contains
  the expected `kind` field.
- **`ROADMAP.md`**: stale release list (`v0.2.0`–`v0.2.8`) updated to
  `through v0.5.x`.

### Added

- **C++ demo smoke in CI**: `ncp-cpp/examples/demo.cpp` is now compiled and run
  in the `build-test` CI job, so a stale version string or a broken C ABI
  surface fails the gate (the demo version mismatch above shipped unnoticed
  because it was never CI'd).
- **Binding coverage notes**: `ncp-cpp/README.md` and `ncp-ts/README.md` now
  document which `ncp-core` modules are exposed through the binding and which
  are Rust-core-only, so the READMEs don't overstate the binding surface.

## [0.5.1] - 2026-06-22

Documentation, diagram, and tooling patch — **no wire change**. `NCP_VERSION` stays
`0.5` and `CONTRACT_HASH` stays `24e8e6e31e1dec8a`; **`v0.5.0` remains the wire
baseline** (the `buf breaking` origin) and a `v0.5.0` peer is wire-identical to a
`v0.5.1` peer.

### Added

- **Publication-grade performance plots** (`scripts/plot_perf.py` → `docs/plots/`): the
  real-time-factor scaling sweep and the I/O-overlap ceiling, rendered as committed
  light/dark SVGs and embedded in `PERFORMANCE.md`.

### Changed

- **Bespoke "Instrument Datasheet" SVG diagrams** replace the five Mermaid diagrams
  (topology, ecosystem, version handshake, safety FSM, session sequence) — one semantic,
  colourblind-safe design system with light/dark variants, generated by
  `scripts/gen_diagrams.py` and embedded via a `prefers-color-scheme` `<picture>`.
- **Renamed the example analysis / observer consumer to `prisoma`** throughout the docs,
  diagrams, and code comments (naming only — no wire effect; the separate `pid-rs`
  submodule, PID estimators and not an NCP consumer, is untouched).

### Fixed

- `PERFORMANCE.md` overlap-ceiling formula was inverted; corrected to
  `(compute+work)/max(compute,work)`.
- `RESILIENCE.md` safety-FSM note overstated ESTOP as latch-last; it emits a *zeroed*
  frame, matching `ncp-core/src/safety.rs`.
- `scripts/repin-ncp.sh` bash-3.2 empty-array guard; the e2e cross-language runner now
  tracks the wire version from the behavior corpus.

## [0.5.0] - 2026-06-21

The stable-wire cut. The deliberate, once-before-adoption breaking change that makes
`0.5` the baseline a stable wire is measured against, plus the release-readiness
checklist closed in full.

### Changed

- **BREAKING — the wire is cut `0.4` → `0.5`.** The three bare proto `string mode`
  fields are promoted to proto enums so `buf breaking` covers their value sets:
  `SimConfig.mode` → a new `SimMode {stream, batch}`, and `CommandFrame.mode` /
  `ControlStatus.mode` → the existing `Mode {init, active, hold, estop}`. The Rust
  serde reference already used these enums; the proto was the laggard. The JSON wire is
  **unchanged for known values** (serde/Pydantic still emit the lowercase strings) — the
  `string`→enum protobuf type change is what makes it `buf`-breaking. `NCP_VERSION` is
  now `0.5`; pre-1.0 the minor is breaking, so a `0.4` peer and a `0.5` peer
  fail-closed-reject each other (never silently mis-decode).
- **`CONTRACT_HASH` recomputed: `24e8e6e31e1dec8a`** (was `2cf0763ad61e4f1c`) — the
  FNV-1a of the new canonical proto. Advisory (a mismatch is logged, not rejected), but
  it moved because the proto moved; re-pinned in lockstep across `ncp-core`, `ncp-ts`,
  the behavior corpus, and the binding smoke tests.
- **Consumers re-pin to `tag = v0.5.0`** once (the downstream half of the wire cut).
- **sepahead/NCP#5 resolved: keep int64-as-JSON-numbers.** Range-guarded; a second wire
  break to adopt ProtoJSON int64-as-strings is not worth it. Documented in the proto header.

### Added

- **Safety governor over a real transport** (`ncp-zenoh/tests/safety_governor_over_wire.rs`).
  The HOLD/ESTOP/clamp authority is now proven across two independent Zenoh sessions over
  a real tcp link, not just in-process: corpus-driven `govern` verdicts **and the ESTOP
  latch surviving the wire**. (RELEASE_READINESS blocker #1.)
- **Frozen JSON-wire baseline gate** (`scripts/check_wire_baseline.py`,
  `conformance/baseline/v0.5.0/`). Extends `buf`'s proto-only breaking guarantee to the
  whole serde/Pydantic JSON wire: an additive-only diff (no removed field / enum value,
  no newly-required field, no type change within a wire version) of the current schemas
  vs the frozen v0.5.0 snapshot. Wired into `scripts/check.sh` + the CI conformance job.
  (RELEASE_READINESS blocker #3.)
- **Single-source wire-version assert + mixed-version e2e.** `NCP_VERSION` and
  `CONTRACT_HASH` are cross-checked against the behavior corpus header
  (`behavior_conformance.rs`) and across `{ncp-core, ncp-ts, corpus}`
  (`check-version-coherence.sh`); a `0.4` peer is proven fail-closed-rejected by a `0.5`
  server over both the engram cross-process and the Zenoh transports, with the matching
  `0.5↔0.5` happy path kept. (RELEASE_READINESS should-fix #4.)
- **Reply-side + nested-unknown forward-compat tolerance** (`ncp-core`; the engram
  Pydantic peer mirrors it): future fields in replies and in nested messages decode, and
  the engram enum mirror (`_missing_` → `UNKNOWN`, `Mode` → `HOLD`) completes the
  cross-language forward-compat the Rust `#[serde(other)] Unknown` started.
  (RELEASE_READINESS blocker #2 + should-fix #5.)

### Fixed

- **Unknown enum variants are now forward-compatible (additive-non-breaking).** An
  adversarial review found a real hole: the descriptive wire enums (`Observable`,
  `StimulusKind`, `NetworkRefKind`, `EntityRole`, `ChannelKind`, `Role`) derived
  `Deserialize` with no catch-all, so a peer that introduced a new enum string *within
  the same wire version* made every older peer **hard-reject the whole frame** — while
  `buf breaking` reports added enum values as non-breaking (gate and impl disagreed).
  Added a `#[serde(other)] Unknown` sentinel to each (mirroring `Mode`'s existing
  fail-safe-to-`Hold`), so an unrecognized value deserializes to `Unknown` instead of
  erroring. It is a **deserialization catch-all only** (`schemars(skip)` + `ts(skip)`),
  so the JSON Schema, the TS types, and `CONTRACT_HASH` are **unchanged** — pure
  runtime tolerance, no wire change. New test
  `unknown_enum_variant_is_forward_compatible_not_rejected`.

### Added

- **Live cross-process / cross-language end-to-end tests (`e2e/`).** Proves the wire
  contract flows across a real process + language boundary over a real transport —
  **without NEST or `zenoh-python`** (the backend is separable from the contract;
  engram's NEST-free `MockBackend` emits real `Observation` frames):
  - `ncp-zenoh/tests/cross_session_rpc.rs` — two **independent Zenoh sessions** over a
    real tcp link (multicast off) drive the full `open→step→run→close` RPC through the
    typed `ZenohNcpClient` (incl. the version + advisory-contract handshake), asserting
    the scientific-boundary discriminators survive the **production** medium. Gates via
    `cargo test`.
  - `ncp-core/examples/ncp_tcp_client.rs` + `e2e/run_cross_language_e2e.py` — a **Rust**
    client drives the **real Python** engram server (`bridge_server --backend mock`)
    over a localhost-TCP socket, proving a crebain/prisoma-style Rust peer interoperates
    with the Python server across a genuine process + language boundary.
  - (engram side) a cross-process pytest spawns the real `SessionService` as a separate
    process and asserts the lifecycle + **forward/backward compatibility** (unknown
    future field accepted, omitted optionals defaulted) — the additive,
    non-breaking-evolution guarantee, complementing the `buf breaking` wire gate.

### Documentation

- **NEST chunking / calibration / GIL / MUSIC, documented and source-verified.**
  `NEST_REALTIME.md` gains a thorough "chunking question" section answering, from the
  NEST 3.9 source, that (1) `calibrate()`→`pre_run_hook()` runs **once per `Prepare()`**,
  not per `Run()` (`node_manager.cpp::prepare_node_` is reached only from `prepare_nodes()`
  in `Prepare()`; `run()` calls only the IO-manager hook) — so NCP's Prepare-once pattern
  pays calibration once, and the "recalibrate every chunk" cost is the `Simulate()`-per-chunk
  anti-pattern NCP avoids; (2) **MUSIC also chunks** at `min_delay` ticks (NEST maps MUSIC
  ports inside that same once-per-`Prepare` calibrate; `run()` clamps to `min_delay`), so it
  is *not* a tax MUSIC escapes; (3) chunking is **bit-identical science** (ring buffers
  deliver at full delay across boundaries); (4) the only residual is a small *fixed*
  per-`Run()` cost that *vanishes* for big networks. Adds implementer caveats (snap
  `chunk_ms` to a `min_delay` multiple; prefer scheduled-time generators).
- **Corrected the MUSIC latency claim** in `NEST_REALTIME.md`/`PERFORMANCE.md`: MUSIC is
  buffered pairwise `MPI_Send`/`MPI_Recv` (Djurfeldt 2010, PMC2846392) with a tick-bound
  closed-loop floor (~70 ms @ 1 ms tick → ~350 ms @ 50 ms; Weidel 2016), **not** a
  low-microsecond shared-memory hop — NCP's ~0.1–1 ms transport is *under* that floor, so
  NCP is not slower (if anything faster) on single-loop reaction latency. The GIL-held
  verdict is re-stated as source-verified unchanged through NEST 3.10, and the headline
  "1.68× overlap" is re-labelled an off-GIL-contingent busy-spin *ceiling* (engram's
  deployed Python NEST path is serial; the native overlap lives only in the Rust gateway).
- **`scripts/verify_nest_chunking.py`** — a runnable NEST-3.9 proof: counts the
  `prepare_nodes()` log line (Prepare+N×Run → 1; Simulate×N → N), measures the fixed
  per-`Run` overhead, and asserts **bit-identical spike times + STDP weights** for
  chunked vs monolithic.
- **Citation + version corrections** (cross-project triple-check vs primary sources):
  the DDS/Zenoh latency benchmark is by **Liang et al. 2023** (arXiv:2303.09419 —
  Liang, Yuan & Lin), not "Zhang"; dropped an unsupported "Zenoh ~7 µs experimental
  low-latency profile" claim that the cited paper does not contain (added the paper's
  actual zenoh-pico ~5 µs single-machine figure); and bumped six stale `v0.4.3` tag
  pins in the README to the released **`v0.4.4`** (the BibTeX/manifests/CHANGELOG were
  already 0.4.4).

### Changed

- **NCP is now project-neutral — no consumer name baked into the protocol.** The
  load-bearing fix: `ncp_core::DEFAULT_REALM` changed from the project-specific
  `"engram/ncp"` to the neutral `"ncp"`. A realm is *addressing*, not a credential —
  a deployment chooses its own (an Engram fleet may standardise on `"engram/ncp"`,
  and its consumers target that string), but the protocol names no consumer. Also:
  - The Zenoh ACL template (`deploy/zenoh-access-control.json5`) is now **role-based**
    — the privileged command-publisher subject is `commander` (not `engram`), with
    `{realm}` neutralised to `ncp/…`; `scripts/check_acl_template.py`, `SECURITY.md`,
    and `deploy/README.md` track the rename.
  - Doc/comment de-privileging across `ncp-core` (keys/bus/transport), `ncp-zenoh`,
    `ncp-cpp` (ABI comments + demo), `ncp-python`, `ncp-ts`, the README, the
    `NEURO_CYBERNETIC_PROTOCOL` spec, `INTEGRATING.md`, and the gateway README: Engram
    is now consistently presented as ONE example commander/backend, not THE consumer.
  - **Flow-preserving:** the live `engram↔crebain`/`engram↔prisoma` rendezvous stays
    `"engram/ncp"`, now named explicitly by each consumer (their deployment choice)
    rather than inherited from NCP's default. Wire `0.4` unchanged; the proto, schemas,
    and golden vectors were already neutral and are untouched.

## [0.4.4] - 2026-06-21

Patch — **wire `0.4` unchanged** (no consumer re-pin). Cross-language behavioral parity.

### Added

- **ncp-python is now built + behaviorally gated in CI.** A dedicated `ncp-python` CI
  job builds the abi3 wheel via maturin (`--locked`) and installs it, then runs the
  behavioral corpus through the binding with `NCP_REQUIRE_BINDING=1` (which turns the
  previous skip-as-pass into a HARD failure if the wheel didn't build/import) plus a
  codec round-trip smoke test (`encode_rates`→`decode_command`, the one binding path
  the decision corpus doesn't cover). Closes the long-standing gap where the binding
  was only `cargo check`ed, so a runtime regression of the `CommandFrame.mode`
  ACTIVE-vs-HOLD class could have shipped green. The bare conformance step in
  `build-test` still skips cleanly (no binding there); the Rust/C++ runners gate
  regardless.

- **Cross-language behavioral parity (all four peers).** All four SDK peers now replay
  the shared decision corpus (`conformance/behavior/vectors.json`), so a divergence in
  any one peer's decision logic fails CI:
  - **TypeScript gained the hard version gate.** `ncp-ts` previously stamped
    `ncp_version` on every request but had no way to *check* one. Added `checkVersion()`
    + `NcpVersionError`, mirroring `ncp_core::check_version` exactly (pre-1.0 requires an
    exact `major.minor` match; strict throws; an unparseable version always throws). So
    TS now honours the same handshake principles as the Rust/Python/C++ peers
    (version gate + advisory contract hash + scientific boundary).
  - **C++ behavioral runner.** `ncp-cpp/tests/behavior_corpus.rs` drives the full corpus
    through the C ABI (`ncp_check_version`/`ncp_contract_status`/`ncp_validate`/
    `ncp_govern`); gates via `cargo test`.
  - **TS behavioral runner.** `ncp-ts/scripts/check-behavior.mjs` replays the subset the
    thin client implements (checkVersion/contractStatus/scientific-boundary) and
    fail-loud-lists `govern` + required-field `validate` as out-of-scope; gates in the
    `ts-dist` CI job. Wire `0.4` unchanged (additive; rebuilt `ncp-ts/dist`).

- **Behavioral conformance corpus.** `conformance/behavior/vectors.json` is a
  language-neutral `{function, input, expect}` decision corpus that pins *runtime
  behavior* (not just wire shape): `check_version` accept/reject/raise, `contract_status`
  advisory match/mismatch/absent, `validate` required-field + scientific-boundary, and the
  safety-governor HOLD/ESTOP/speed-clamp/watchdog outcomes. The Rust reference is pinned to
  it by `ncp-core/tests/behavior_conformance.rs` (gates in CI via `cargo test`, so the
  corpus can never claim an outcome the reference does not produce), and the Python binding
  is replayed against the identical corpus by `scripts/check_behavior_vectors.py` (skips
  with exit 0 until maturin builds `ncp` in CI; the Rust half gates regardless). Wired into
  `scripts/check.sh` and the CI conformance job. Wire `0.4` unchanged.
- **`contract_status` exposed to Python.** `ncp.contract_status(peer_hash)` returns the
  advisory tag (`"match"` / `"not_advertised"` / `"mismatch"`), mirroring
  `ncp_core::contract_status`, so the Python peer can run the advisory handshake check (and
  the behavioral corpus covers it in both languages). Additive; wire `0.4` unchanged.

## [0.4.3] - 2026-06-21

Patch — **wire `0.4` unchanged** (no consumer re-pin). Cross-language parity + governance.

### Added

- **C++ contract-hash parity.** The C ABI now exposes `ncp_contract_hash()` and an
  advisory `ncp_contract_status(peer_hash)` (`1`=match, `0`=not advertised, `2`=mismatch),
  mirroring `ncp_core::ContractStatus` — so all four peers (Rust, Python, TS, C++) share
  the contract-hash mechanism. (`ncp.h` updated.)
- **TS scientific-boundary validator.** `ncp-ts` exports `assertScientificBoundary()` +
  `NcpScientificBoundaryError`, enforcing the mandatory `is_simulation_output=true` /
  `calibrated_posterior=false` discriminators on an inbound `observation_frame` /
  `session_opened.provenance`, so a TS consumer can reject a frame that quietly claims
  calibrated / non-simulation status (mirrors the boundary pins `ncp_core::validate`
  enforces).
- **Governance:** a reproducible P0 mTLS+ACL validation checklist (`SECURITY.md`) and a
  pre-tag release runbook (`CONTRIBUTING.md`); the repo now enforces immutable `v*` tags
  via a GitHub ruleset (no delete/force-update).

## [0.4.2] - 2026-06-21

Patch — **wire `0.4` unchanged** (no consumer re-pin). NCP now **owns its JSON-Schema
generation** proto-first; the schema-from-a-consumer inversion is gone.

### Changed

- **Schema ownership cutover.** The committed `schemas/*.schema.json` are now generated
  by `gen-schemas` from the `ncp-core` serde reference types (schemars) — not from a
  downstream consumer's Pydantic models. The generator injects the `kind` discriminator
  `const` and the `required` array from the `required_fields()` validation contract
  (now `pub`), and the field defaults come straight from the Rust types — so the
  `CommandFrame.mode` fail-safe default (`hold`) is now **intrinsic and cannot drift**.
  CI **regenerates and diffs** the schemas on every run (`gen-schemas` + `diff`), so a
  Rust type change that isn't regenerated fails CI.
- `scripts/check_proto_schema_parity.py` adapted to the schemars projection (names a
  `$defs` type by its key, and reads the `oneOf` enum form schemars emits for enums with
  documented variants — restoring wire-string parity coverage for `Observable` /
  `StimulusKind`). `required_fields` is now `pub` (the generator's source of truth for
  `required`).
- Engram (`backend/neurocontrol`) is now a pure **consumer** of the NCP-owned schema:
  `export_schemas.py` is deprecated (no longer the source), and `test_schema_drift`
  checks engram's Pydantic models stay **field-compatible** with the vendored NCP schema
  (rather than producing it).

## [0.4.1] - 2026-06-21

Patch release — **wire `0.4` unchanged** (no consumer re-pin required; v0.4.0 and v0.4.1
interoperate). Safety fix + cross-language parity + documentation consistency.

### Fixed

- **Safety: `CommandFrame.mode` fail-safe default.** The committed JSON Schema (generated
  from engram's Pydantic) documented an omitted `mode` defaulting to the *actuating*
  `"active"`, contradicting the normative Rust reference (`default_command_mode()` →
  `Mode::Hold`). A `CommandFrame` built without an explicit mode must fail-safe to
  `hold`, never actuate. Fixed the engram Pydantic default to `Mode.HOLD`; the schema now
  reads `"hold"`. (The proto↔schema parity guard checks field-sets, not defaults, so it
  never caught this — see the new guard below.)
- Documentation drift: the `OpenSession`/`SessionOpened.contract_hash` field docs (Rust +
  the ts-rs-generated TS bindings) and the proto comments still described the handshake as
  *fail-closed-rejecting* a hash mismatch; corrected to **advisory** (the v0.4 behavior).

### Added

- **Schema-default safety guard** (`scripts/check_schema_defaults.py`, wired into CI): every
  committed schema field DEFAULT must equal the normative Rust reference (runs the
  proto-first `gen-schemas`). Closes the gap the parity guard left; would have caught the
  `mode` bug above.
- **TypeScript contract-hash parity.** `ncp-ts` now exports `NCP_CONTRACT_HASH` and an
  advisory `contractStatus()` (mirrors `ncp_core::contract_status`); `NeuroSimClient.open`
  sends the hash and logs a reply-mismatch advisory (does not throw). The
  version-coherence guard now also pins `CONTRACT_HASH` across `ncp-core` ↔ `ncp-ts`.

### Documentation

- Markdown consistency pass: version strings synced to `0.4` across
  `NEURO_CYBERNETIC_PROTOCOL.md`, `CONTRIBUTING.md`, `proto/README.md`, `schemas/README.md`,
  `ncp-python` docs, `VERSIONING.md`. `CONTRIBUTING.md`/`NEURO_CYBERNETIC_PROTOCOL.md`
  updated to the additive-is-non-breaking + advisory-handshake policy. `SECURITY.md` notes
  `contract_hash` is a drift detector, not a security control. `schemas/README.md` documents
  the proto-first `gen-schemas` path + the staged cutover. Consumer names removed from the
  versioning prose (protocol is consumer-agnostic).

## [0.4.0] - 2026-06-21

**Decoupling + robustness release (wire `0.3` → `0.4`).** Batches the structural fixes
into ONE bump (no more dribble): a consumer-neutral protocol identity, a contract
handshake that no longer breaks version-compatible flows, and a versioning policy where
additive evolution is non-breaking. A `0.3` peer is fail-closed rejected on version; all
consumers re-pin to `tag = v0.4.0` **once**, and future additive changes need no re-pin.

### Changed (breaking: wire `0.3` → `0.4`)

- **Protocol-identity decoupling.** The proto `package` is renamed
  `engram.ncp.v0 → ncp.v0` — the normative contract names *itself*, not a consumer.
  This is **wire-neutral** (NCP's JSON wire uses `kind` discriminators and `ncp-core`
  hand-written serde, not the prost package) and now **hash-neutral**: `canonical_proto`
  was refactored to hash only the *wire-semantic* content (message/field/enum), dropping
  the non-wire `syntax`/`package`/`import`/`option` lines, so naming changes no longer
  move `CONTRACT_HASH`. (The deployment *realm* `engram/ncp` is unchanged — it names the
  deployment, not the protocol, and is the live `engram↔crebain`/`prisoma` rendezvous.)
- **The contract handshake is now ADVISORY, not fail-closed.** `negotiate` gates on
  `ncp_version` (hard compatibility) and returns a `ContractStatus` (`Match` /
  `NotAdvertised` / `Mismatch`); a hash mismatch is **logged, not rejected**, so a
  version-compatible flow keeps working when a peer is on a newer contract revision
  (e.g. it added an optional field). A `verify_contract` strict opt-in remains for
  deployments that mandate an exact revision. Server (engram `SessionService.handle`)
  and client (`ncp-zenoh::open`) both log the advisory instead of failing.
- **Additive evolution is non-breaking (versioning policy).** Adding an optional field
  or new message type no longer bumps the minor (protobuf/serde ignore unknown fields);
  the minor bumps only for genuinely incompatible changes. This corrects the
  over-aggressive rule that forced the `v0.2.5/6/7/8` and `0.2→0.3` re-pins. `VERSIONING.md`
  rewritten accordingly; `ncp_version` is the compatibility gate, `CONTRACT_HASH` the
  advisory identity signal. `CONTRACT_HASH` = `2cf0763ad61e4f1c`.
- Engram (`backend/neurocontrol`) mirrors all of the above: semantic `canonical_proto`,
  advisory `contract_advisory`/`negotiate`, `NCP_VERSION` `0.4`. Proto enum/role comments
  de-named from NEST/Engram specifics to neutral "backend"/"commander" wording.

### Added

- **Proto-first, NCP-owned JSON-Schema generation (`gen-schemas`).** A new
  `ncp-core` `schema` feature derives `schemars::JsonSchema` on the wire types and a
  `gen-schemas` binary (`cargo run -p ncp-core --features schema --bin gen-schemas`)
  emits `schemas/*.schema.json` **from the serde reference types** — which are the
  conformance-locked reference impl of `proto/ncp.proto` and carry the enum wire
  strings in their `#[serde(rename)]`. This is the ownership infrastructure that
  removes the inversion where schemas were generated from a downstream consumer
  (engram's Pydantic). Off by default (zero impact on the default build/CI). The
  generator is verified to emit faithful field-sets and wire-string enums; the
  **cutover** (replacing the committed schemas, adapting the parity/conformance
  guards to the schemars shape + preserving the `kind` const, and migrating engram to
  consume rather than produce) is staged as the next step.

### Changed

- **Consumer pin tooling is now consumer-agnostic (decoupling).** NCP no longer names
  or enumerates any consumer. `scripts/check-consumer-pins.sh` and
  `scripts/repin-ncp.sh` **discover** consumers by globbing siblings for a
  `.ncp-consumer` descriptor (committed in the consumer's own repo), and CI's
  consumer-pin step keys off that glob. Onboarding a new consumer now requires **zero
  NCP-repo changes** — it commits a `.ncp-consumer` to its own repo. Documented in
  `INTEGRATING.md` §"Registering a consumer"; `CONTRIBUTING.md` / `scripts/README.md`
  de-named the specific consumers.
- `ncp-python` now exposes `CONTRACT_HASH` (alongside `NCP_VERSION`) so Python
  consumers import the canonical hash from the core instead of hardcoding it.

### Documentation

- Corrected `README.md` / `schemas/README.md`: JSON Schemas are the proto's JSON
  projection emitted from the reference Pydantic models (not "via buf") and parity-
  guarded against the proto; `ncp_version` shown as `0.3`. Flagged proto-native schema
  generation (so NCP owns its own schema source) as a tracked decoupling item.

- Documented `CONTRACT_HASH`: why it is a hardcoded constant (runtime has no proto;
  contract-identity; cross-language anchor; CI-guarded so it cannot drift) plus the
  considered `include_str!`+`LazyLock` alternative. Expanded the `ncp_core::CONTRACT_HASH`
  docstring and added `VERSIONING.md` §"Contract hash" + the landed handshake section.

## [0.3.0] - 2026-06-21

**Wire bump `0.2` → `0.3` (breaking, pre-1.0 minor-is-breaking).** A `0.2` peer is
fail-closed rejected by the version guard; all consumers must re-pin to `tag = v0.3.0`.
The `buf breaking` baseline moves to `v0.3.0` (the first tag of wire `0.3`).

### Added

- **Symmetric, fail-closed contract-hash handshake.** `OpenSession` and
  `SessionOpened` carry a new `contract_hash` field (proto field 9; serde
  `Option<String>` defaulting to our own `CONTRACT_HASH`). The client half
  (`ncp-zenoh::ZenohNcpClient::open`) now calls `negotiate(version, hash)` instead of
  only `check_version`, rejecting a `SessionOpened` whose advertised hash differs; the
  server half (engram's `SessionService.handle`) verifies the incoming
  `OpenSession.contract_hash` before dispatch. This turns the contract-pinning from a
  local-only function into an on-the-wire, peer-negotiated check (closes the ROADMAP P1
  "carry the hash in the handshake envelope" item).
- **Cross-language contract-hash parity.** The Python peer
  (`backend/neurocontrol/protocol.py`) gains a byte-identical port of `canonical_proto`
  / `contract_hash_of_proto` / `verify_contract` / `negotiate`, so Rust and Python
  independently recompute the same `CONTRACT_HASH` from the proto (verified against the
  vendored proto in engram's tests).

### Changed

- **`CONTRACT_HASH` is comment-insensitive** (landed in this cycle): hashed over a
  *canonicalized* proto (`ncp_core::canonical_proto` — `//` and `/* */` comments
  stripped respecting string literals, whitespace normalized) via
  `contract_hash_of_proto`, so a comment-/formatting-only edit no longer flips it (the
  churn the `v0.2.5`/`v0.2.6` entries documented). With the new envelope field the
  pinned value is `3e639fb1aa20e530`.
- `NCP_VERSION` `0.2` → `0.3` (Rust `ncp-core` and Python `backend/neurocontrol`);
  every JSON Schema's `ncp_version` default and all golden conformance vectors bump to
  `0.3`; ts-rs bindings regenerated for the new field.
- `scripts/check-version-coherence.sh` now also verifies the `README.md` bibtex
  `version = {…}` against Cargo/npm/CITATION (the drift that left the bibtex at `0.2.7`).

### Fixed

- `README.md` bibtex citation example was stale (`0.2.7`); now coherent with the release.

## [0.2.8] - 2026-06-20

### Security

- `ncp-zenoh`: secure-by-default transport. `ZenohBus::open`/`open_realm` now open a
  **hardened default** config with multicast scouting disabled, so a default
  deployment no longer auto-advertises on the LAN (peers still connect via explicit
  `connect`/`listen` endpoints). Added `ZenohBus::open_secure`,
  `ZenohBus::with_config_file`, and the `NCP_ZENOH_CONFIG` env hook (honored by
  `open`/`open_realm` and the `ncp-gateway` binary) to load the shipped per-plane ACL
  config (`deploy/zenoh-access-control.json5`). Loading fails closed — a missing or
  malformed config aborts the open rather than falling back to an open default, and
  `open_secure` refuses to start when `NCP_ZENOH_CONFIG` is unset. Documented that the
  realm is *addressing, not a credential*. No wire/proto change.

## [0.2.7] - 2026-06-20

Release-coherence fix. **No wire change** — `ncp_version` stays `0.2` and the conformance vectors are
unchanged. v0.2.6 was tagged but its crate manifests and the `@sepehrmn/ncp` npm package still
self-identified as `0.2.5` (the manifest version bump was omitted), so a consumer pinning `tag=v0.2.6`
compiled a crate reporting `0.2.5`. This release bumps the workspace crates and the npm package to
`0.2.7` so the git tag, the Cargo manifests, and the npm package agree. Consumers should re-pin from
v0.2.6 to v0.2.7. (v0.2.6 is left intact — tags are immutable once consumed.)

## [0.2.6] - 2026-06-20

Rebrand-only release. **No wire shape change** — `ncp_version` stays `"0.2"` and the JSON/binary
vectors are unchanged. **Compat note:** `CONTRACT_HASH` rebumped (`4c31db5c8eafbcf7` →
`07f829cabbd1684a`) because the proto's issue-reference comment changed; peers that exchange the
contract hash in `negotiate()` must run the same release, so upgrade the fleet together — this is
the designed contract-revision signal, not a wire break.

- Repointed all repository URLs from `github.com/sepehrmn/NCP` to
  `github.com/sepahead/NCP` (GitHub account rename); the `@sepehrmn/ncp` npm
  package name is unchanged (it is the published identity pinned by consumers).
  The proto's issue-reference comment changed too, so `CONTRACT_HASH` rebumped
  (`4c31db5c8eafbcf7` → `07f829cabbd1684a`); no wire/field/enum change.

## [0.2.5] - 2026-06-20

Conformance, validation, versioning, and supply-chain hardening — the v0.2.4
follow-on found by a 20-lens review. **No wire shape change** — `ncp_version` stays
`"0.2"` and the JSON/binary vectors are unchanged. **Compat note:** the proto's
version-policy comments were corrected (no field/enum/wire change), which rebumps
`CONTRACT_HASH` (`c35c4897a317049f` → `4c31db5c8eafbcf7`). Peers that exchange the
contract hash in `negotiate()` must run the same release, so upgrade the fleet
together — this is the designed contract-revision signal, not a wire break.

### Fixed
- **Conformance validator is now honest.** `check_conformance_vectors.py` no longer
  short-circuits `anyOf` (every nullable field — units, seed, durations, recordable,
  provenance — was previously unchecked) and gained primitive `type` checks, so a
  `{"type":"null"}` branch actually rejects a non-null and wrong-typed scalars fail.
- **Two-way proto↔schema parity.** `check_proto_schema_parity.py` added a reverse
  pass: a proto message with no JSON Schema (e.g. `BulkObservation`) and no
  documented allowlist entry now fails, closing the schema-only blind spot.
- **Language bindings validate like the reference.** `ncp-python` and `ncp-cpp`
  `validate()` previously only did a typed serde round-trip (silently defaulting a
  missing required field, round-tripping a tampered discriminator clean); they now
  delegate to `ncp_core::validate` first, and `link_status` was added to both
  dispatch tables (the one wire kind they were missing).
- **Version policy text matched the code.** The proto comments and the spec /
  VERSIONING docs said receivers check the "major only"; corrected to the actual
  exact `(major, minor)` pre-1.0 fail-closed rule (the README was already right).

### Added
- **`validate()` pins the scientific-boundary discriminators.** A frame asserting
  `calibrated_posterior=true` or `is_simulation_output=false` (top-level on
  `observation_frame`, or in `session_opened.provenance`) is now rejected, not
  trusted — mirroring the proto "always false"/"always true" contract.
- **Corpus coverage 4 → 13 kinds** with a coverage gate (every schema `kind` must
  have a golden vector), a `required_fields()`↔schema drift test, and a
  cross-language `ncp-cpp` corpus test that drives every JSON vector through the
  C ABI.
- **Supply-chain gate:** `cargo-deny` (advisories / licenses / bans / sources) +
  `deny.toml`, `--locked` on all CI cargo steps and the release publish dry-runs, a
  release tag↔version guard, and a `cargo check` of `ncp-python` (was never compiled
  in CI). The local `check.sh` now runs the parity + conformance gates too.

### Security
- **Glob subscribes enforce `check_id`** and the client `open()` runs the version
  handshake (carried over from the v0.2.4 transport work). `cargo-deny` documents
  three transitive advisories pinned by `zenoh 1.9.0` (lz4_flex block-API OOB,
  `paste`/`rustls-pemfile` unmaintained) with remove-when conditions.

## [0.2.4] - 2026-06-20

Safety, validation, and security hardening — the remaining major findings from the
10-lens protocol audit after v0.2.3. No wire change — `ncp_version` stays `"0.2"`;
all changes are plant-side/behavioral fixes, fail-safe deserialization, receive-path
validation, a sensor-plane ACL invariant, observability, and normative docs, so
existing peers and conformance vectors are unaffected. Crates/package `0.2.4`.

### Fixed
- **Real-time: `ActionBuffer`/`CommandWatchdog` reject stale & reordered commands.**
  A duplicate/reordered/replayed `CommandFrame` could overwrite a newer one and
  rewind the replay clock, and a trickle of stale commands kept the watchdog
  deadline "fresh" (fail-open during a blackout). Now: monotonic-forward `seq`
  acceptance drops them (`seq == 0` escape hatch for pull/sim streams) and the
  watchdog refreshes only on a strictly-advancing `seq`; an ESTOP still latches even
  if stale.
- **Safety: an unknown `mode` string deserializes to `HOLD`** rather than
  hard-erroring the whole `CommandFrame` (complements the v0.2.3 absent-mode→HOLD).
- **Resilience: bulk parallel columns must agree in length.** `observation_from_bulk`
  rejects a block whose `times`/`values`/`senders` disagree — fail closed at the
  untrusted-bytes boundary instead of silently pairing mismatched arrays.
- **Interop/safety: wrong-`kind` RPC replies are rejected** before the typed decode,
  so a misrouted but valid-JSON reply no longer becomes an all-default response.

### Security
- **Sensor-plane PUT is access-controlled, symmetric to the command plane.** The
  perception plane is a control input — a spoofed `SensorFrame` steers the controller
  and defeats the geofence (false-data injection) — so `check_acl_template.py` now
  enforces sensor-PUT → `robot` (and self-tests every run), and `SECURITY.md`
  documents the threat + remedy (publisher access control per DDS-Security / SROS2).

### Added
- `diagnose_version()` + a sensor-subscriber diagnostic so a dropped,
  version-incompatible frame is observable rather than silently ignored.

### Documentation
- A **normative action-plane liveness conformance clause**: a plant **MUST** fail
  safe (HOLD) on expired `ttl_ms` and **MUST NOT** actuate on a stale setpoint (the
  wire only detects a gap; the plant owns the safe state — RFC 2119/8174;
  IEC 61508 / ISO 13849 framing).

## [0.2.3] - 2026-06-20

Contract-vs-implementation reconciliations from a 10-lens protocol soundness audit.
No wire change — `ncp_version` stays `"0.2"`; the changes are a behavioral safety
fix, a fail-safe deserialization default, and doc corrections, so existing peers
and conformance vectors are unaffected. Crates/package `0.2.3`.

### Fixed
- **Real-time: `CommandFrame.seq` now echoes the originating `SensorFrame.seq`.**
  `NeuroControlLoop::tick()` overwrote it with the loop's own free-running counter,
  breaking the normative split-plane V↔A join (an observer pairing action to sensor
  on `seq` would mispair). The loop's tick counter now lives only on `ControlStatus`.
- **Safety: a `CommandFrame` that omits `mode` now deserializes to `HOLD`, not
  `ACTIVE`.** An untrusted/partial wire frame must never default to actuating; added
  a fail-safe serde field default. Programmatic `CommandFrame::default()` is unchanged.

### Documentation
- **Transport QoS corrected to match the Zenoh binding.** It sets best-effort
  `CongestionControl::Drop` + priority + `express` only — NOT conflation/keep-last,
  reliability, or a wire TTL/`LIFESPAN`; `ttl_ms` is enforced plant-side by
  `CommandWatchdog`. Fixed the key scheme, the DDS-mapping table (now labelled
  "DDS mapping, not set today"), README, and RESILIENCE.
- **Versioning policy clarified.** `check_version`/`negotiate` are fail-closed
  *library* entry points, not yet auto-invoked on the data-plane receive path;
  per-session `open_session` negotiation remains a ROADMAP P1 target.

## [0.2.2] - 2026-06-19

Hardening pass against ROADMAP P0/P1/P2 and a full-repo review. No wire change —
`ncp_version` stays `"0.2"`; all additions are additive APIs, a config fix, docs,
and CI guards, so existing peers/vectors are unaffected. Crates/package `0.2.2`.

### Security
- **P0 / #7 — the per-plane ACL template now actually loads.** `deploy/zenoh-access-control.json5`
  used `"get"` in `messages`, which is not a valid Zenoh access-control token, so
  zenohd would reject the whole config — leaving the world-writable action plane
  with no mitigation while reading as "secured." Replaced with the correct tokens
  (`query` for the get/querier side; pure data-plane reads use `declare_subscriber`)
  and clarified that `cert_common_names` matches by **exact** string (not glob).
  Added `scripts/check_acl_template.py` (stdlib-only) as a CI guard: it fails on any
  invalid `messages` token and enforces the safety invariant that only the `engram`
  commander policy may PUT on `…/command/**`. Wired into `scripts/check.sh`.

### Fixed
- **Safety (critical): predictive horizon bypassed the speed clamp.** `SafetyGovernor::govern`
  clamped only the tick-0 command; `CommandFrame.horizon[1..]` — replayed verbatim
  by `ActionBuffer` through dropouts — passed unclamped, defeating `max_speed_mps`
  on every tick after 0. Now every horizon step is speed-clamped with the same
  logic, and a step that cannot be enforced (absent/non-finite velocity) truncates
  the horizon there so replay HOLDs rather than emitting an unbounded setpoint.
- **Safety: staleness/watchdog backstops failed OPEN on a non-finite clock.** A NaN
  `now_s` made `(now_s - last) > timeout` evaluate false ("fresh") in both
  `SafetyGovernor::govern` and `CommandWatchdog::should_hold`; both now treat any
  non-finite clock input as stale/expired (HOLD).
- **Versioning: `check_version` coerced a malformed minor to 0 (latent fail-open).**
  A present-but-garbage minor (`"0.GARBAGE"`) or extra component (`"0.2.1"`) silently
  parsed to a `0` minor; minor parsing is now as strict as major (reject non-numeric
  / trailing components), so the fail-closed guard cannot become fail-open.
- **Codec: a dropped readout population decoded to full-reverse actuation.**
  `CodecSpec::decode` mapped an absent population to the value-range low bound
  (e.g. −1.5 m/s — commanded motion the governor's magnitude clamp passes). It now
  maps to the documented neutral midpoint (0.0 for a symmetric range).
- **Resilience: reordering permanently inflated `loss_rate`.** `LinkMonitor` counted
  a later-arriving (merely reordered) seq as a permanent loss, spuriously escalating
  the burst/HOLD fail-safe. It now reconciles out-of-order arrivals against a bounded
  missing-seq set, decrementing `lost`. `LinkMonitor::new` also validates/clamps
  `ref_loss` (to `[0,0.99]`) and `threshold` (>0, finite) so an out-of-range param
  can no longer disable or false-trip the jam detector.

### Added
- **P1 — wire-contract pinning.** `ncp_core::CONTRACT_HASH` (FNV-1a of `proto/ncp.proto`),
  `fnv1a_hex`, `verify_contract`, and `negotiate(version, contract_hash)` — a single
  "negotiate, reject, never coerce" handshake gate that detects a post-agreement
  schema mutation (the "rug-pull" class). A conformance test recomputes the hash from
  the real proto, so a proto edit that forgets to bump the constant fails CI.

### Changed
- **P2 — dual licensing.** Moved to `MIT OR Apache-2.0` (the Rust-ecosystem norm):
  `LICENSE` → `LICENSE-MIT`, added `LICENSE-APACHE`, and updated `Cargo.toml`,
  `package.json`, `CITATION.cff`, and the README license section/badge.

## [0.2.1] - 2026-06-17

Patch release: no wire change (`ncp_version` stays `"0.2"`); fixes a shipped-artifact
defect, doc accuracy, and documentation consistency. Crates/package versioned `0.2.1`.

### Fixed
- **The shipped TS package announced the wrong wire version.** The git-tracked,
  published `ncp-ts/dist` (the `@sepehrmn/ncp` build artifact) still stamped
  `ncp_version "0.1"` after the `0.2` source bump — so a JS/TS peer would be
  version-rejected by the Rust/Python peers. Rebuilt `dist` to `"0.2"`, pinned
  `typescript` for a reproducible build, and added a `ts dist up-to-date` CI job
  that fails when `dist` drifts from source.
- Doc accuracy in `ncp-core::bulk`: `Column::as_f64`/`as_i64` now note the lossy
  (i64→f64 >2^53 / float→int) arms not exercised by the codec; `BulkBlock::encode`
  documents its size limits; the `ncp-cpp` version-doc example says `"0.2"`.

### Changed
- Documentation consistency sweep across the markdown set (version strings, MSRV
  1.88, `v0.2.x` feature coverage for the bulk codec / ACL / governance / neuron
  families, and cross-link integrity).

## [0.2.0] - 2026-06-17

Pre-1.0 / pre-release: the wire contract may still change. The crates are versioned
`0.2.0` in `Cargo.toml` and the wire `ncp_version` string is `"0.2"`; tagged
`v0.2.0` (the first proto-bearing baseline, used by the `buf breaking` gate). The
`0.1`→`0.2` changes are additive, but a pre-1.0 minor bump is fail-closed by the
version guard, so peers must speak `0.2`.

### Added
- Initial protocol + Rust reference SDK (`ncp-core`, `ncp-zenoh`, `ncp-gateway`,
  `ncp-python`, `ncp-cpp`): QoS-differentiated Zenoh transport, a safety-gated
  action plane (mode/`ttl_ms`, latched ESTOP, fail-closed watchdog/geofence), and
  per-frame provenance.
- Two wire conformance guards: `ncp-core/tests/conformance.rs` (Rust serde ↔ JSON
  Schema) and `scripts/check_proto_schema_parity.py` (`proto/ncp.proto` ↔ JSON
  Schema — field-set + enum wire-string parity), both in CI.
- Buf scaffold (`buf.yaml` / `buf.gen.yaml`): lint, build and polyglot codegen
  (Rust/TS/Python) from `proto/ncp.proto`; `buf lint` in CI.
- **Neuron-family coverage (#10):** generic named-recordable + named-param wire —
  `Observable.binary_state`, `StimulusKind.rate_inject`, `RecordTarget.recordables`,
  `Observation.recordable`, `StimulusTarget.params` — so the contract serves NEST's
  point/conductance (`g_ex`/`g_in`/`w`), binary, and rate-based neuron families, not
  just spiking. Additive; the Engram reference backend wires it to NEST 3.9
  (`multimeter`/`step_rate_generator`/`spin_detector`), verified live.
- `VERSIONING.md` (SemVer wire policy + buf-breaking enforcement + version-negotiation
  target), a golden-vector **conformance corpus** (`conformance/vectors/` +
  `scripts/check_conformance_vectors.py`, in CI), and `deploy/zenoh-access-control.json5`
  (per-plane ACL template).
- **Bulk column codec (#6):** `ncp-core::bulk` — a packed little-endian, parse-free,
  random-access column block (`f32`/`f64`/`i32`/`i64`) for bulk observation arrays
  (spike trains, V_m traces), with the `BulkObservation` proto envelope. Additive,
  observation-plane-only (never the hot action loop); fully bounds-checked decode of
  untrusted bytes. A binary golden vector (`conformance/vectors/bulk_observation.bin`)
  + a Python reference decoder make it cross-language conformance-checked, byte-pinned
  to the Rust encoder.
- **Conformance corpus now spans JSON *and* binary (#9):** the validator checks the
  bulk binary vector via a stdlib reference decoder; `GOVERNANCE.md` documents the
  governance model + neutral-home path.
- **Action-plane authentication (#7):** corrected and completed the per-plane Zenoh
  ACL template into a functional default-deny policy (distinct engram/robot/observer
  subjects; only `engram` may publish commands; clients may query the RPC), and added
  concrete TLS+ACL enablement steps to `SECURITY.md` (DDS-Security / MAVLink-2-signing
  comparators already documented).
- `@sepehrmn/ncp` TypeScript package (`ncp-ts`): generated wire types, a
  transport-agnostic `NeuroSimClient`, and a WebSocket transport. The client
  surfaces server `{kind:"error"}` frames as thrown errors and rejects unsafe
  (>2^53) seeds.
- Release scaffolding (LICENSE, CITATION.cff, SECURITY.md, ROADMAP.md, this
  changelog, crates.io metadata) and CI.

### Changed
- **proto-native:** promoted `proto/ncp.proto` to the **normative wire contract**
  (previously a non-normative mirror). The JSON Schemas are its JSON projection and
  `ncp-core` is the reference implementation; all docs reconciled to this model.
- Named the protocol the **Neuro-Cybernetic Protocol (NCP)**.
- Vendored the spec, `.proto` definitions, and JSON schemas into the SDK so the
  wire contract ships with the reference implementation rather than living out of
  tree.

### Fixed
- **CI was red on every push and PR.** Transitive deps in `Cargo.lock` (`darling`,
  `time`/`time-core`, `rcgen`, `serde_with`, `home`) declare `rust-version 1.88`,
  and edition2024 deps need ≥1.85 — the pinned `1.81.0` toolchain could not even
  parse their manifests. Bumped the MSRV / CI toolchain to **1.88.0** (`Cargo.toml`,
  `ci.yml`, `release.yml`, README badge), unblocking the fmt/clippy/test gate and
  the dependabot dependency PRs.

[Unreleased]: https://github.com/sepahead/NCP/compare/v0.8.0...HEAD
[SDK 1.0.0]: https://github.com/sepahead/NCP/releases/tag/sdk-v1.0.0
[0.8.0]: https://github.com/sepahead/NCP/compare/v0.7.1...v0.8.0
[0.7.1]: https://github.com/sepahead/NCP/compare/v0.7.0...v0.7.1
[0.7.0]: https://github.com/sepahead/NCP/compare/v0.6.0...v0.7.0
[0.6.0]: https://github.com/sepahead/NCP/compare/v0.5.3...v0.6.0
[0.5.3]: https://github.com/sepahead/NCP/compare/v0.5.2...v0.5.3
[0.5.2]: https://github.com/sepahead/NCP/compare/v0.5.1...v0.5.2
[0.5.1]: https://github.com/sepahead/NCP/compare/v0.5.0...v0.5.1
[0.5.0]: https://github.com/sepahead/NCP/compare/v0.4.4...v0.5.0
[0.4.4]: https://github.com/sepahead/NCP/compare/v0.4.3...v0.4.4
[0.4.3]: https://github.com/sepahead/NCP/compare/v0.4.2...v0.4.3
[0.4.2]: https://github.com/sepahead/NCP/compare/v0.4.1...v0.4.2
[0.4.1]: https://github.com/sepahead/NCP/compare/v0.4.0...v0.4.1
[0.4.0]: https://github.com/sepahead/NCP/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/sepahead/NCP/compare/v0.2.8...v0.3.0
[0.2.8]: https://github.com/sepahead/NCP/compare/v0.2.7...v0.2.8
[0.2.7]: https://github.com/sepahead/NCP/compare/v0.2.6...v0.2.7
[0.2.6]: https://github.com/sepahead/NCP/compare/v0.2.5...v0.2.6
[0.2.5]: https://github.com/sepahead/NCP/compare/v0.2.4...v0.2.5
[0.2.4]: https://github.com/sepahead/NCP/compare/v0.2.3...v0.2.4
[0.2.3]: https://github.com/sepahead/NCP/compare/v0.2.2...v0.2.3
[0.2.2]: https://github.com/sepahead/NCP/compare/v0.2.1...v0.2.2
[0.2.1]: https://github.com/sepahead/NCP/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/sepahead/NCP/releases/tag/v0.2.0
