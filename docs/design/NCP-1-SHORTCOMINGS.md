# What NCP 2 changes from NCP 1

This comparison began on 2 November 2026. Corrections on 29 December distinguish the historical tests from revision 8 and the current release gates.
The [specification](../../spec/NCP-2.md) defines the rules. See the [design record](NCP-2-DESIGN.md), [older limitations](https://github.com/sepahead/NCP/blob/6424fb89ea24dd4494a1874fe6a284197d83fda2/KNOWN_LIMITATIONS.md) and [October reviews](reviews) for context.

## In short

The earlier local exchange used a separate acknowledgment. NCP 2 carries it in the next request.
A frame can now use a negotiated bound up to 64 MiB. The JSON region stays limited to 1 MiB.
One exchange supports several application contracts. It does not migrate an existing application automatically.

In [comparison protocol 6](../../benchmarks/comparison/results-6/summary.md) at `c07127c`, the older median pipe times were 3.84 to 152 times the corresponding NCP 2 medians.
The programs differed in more than the wire format. The larger [comparison](../NCP-2-EVIDENCE.md#e06-incorrect-published-percentiles) missed H5 and R1.
The [NEST wall-time target](../NCP-2-EVIDENCE.md#e07-two-nest-timing-questions) also failed in one setting. These are revision 7 measurements.

## Status words

| Word | Meaning |
| --- | --- |
| Fixed | NCP 2 removes the shortcoming. The last column says how this is checked. |
| By design | NCP 2 leaves the function to the applications on purpose. The row says where it belongs now. |
| Open | NCP 2 still has the shortcoming or has not shown the fix yet. Section 8 plans the work. |
| Deferred | Not supplied. The [design record](NCP-2-DESIGN.md#114-planned-and-deferred-profiles) lists the conditions for reconsideration. |

The historical NCP 1 line counts refer to `6424fb8`, without tests, generated files or build outputs. They are not counts for the present SDKs.

## 1. Structure and size

| # | Shortcoming of NCP 1 | What NCP 2 does | Status | Check |
| --- | --- | --- | --- | --- |
| 1 | Three overlapping protocol families: the lockstep local profile, the modular local profile, and the wire-1.0 candidate | One protocol with two patterns, exchange and stream, and two bindings, byte stream and Zenoh | Fixed | Specification, sections 1 and 6 to 9 |
| 2 | The lockstep and modular families each implemented admission, kept results, and acknowledgements | One exchange core | Fixed | Specification, section 7 |
| 3 | Overlapping implementations | Shared exchange rules, application contracts and optional profiles. Earlier revision 6 line counts are not measures of the current source. | Structure changed | [Module map](../NCP-2-MODULES.md) |
| 4 | The 41 kB descriptor mixed the protocol with one reference experiment's data types | Applications describe their operations and streams in their own contract documents, identified by their digest | Fixed | Specification, section 11 |
| 5 | SDK and wire versions were easy to confuse | Both SDKs use wire `2`. Check the package, contract, features and release candidate separately. | Distinct identities | [Versions](../../VERSIONING.md) |
| 6 | The names "local", "modular", and "wire 1.0" did not explain themselves | Exchange, stream, byte-stream binding, Zenoh binding | Fixed | Specification, section 2 |
| 7 | The remote family carried the Zenoh dependency tree and every RustSec advisory of October 2026 | The Python SDK uses only the standard library. The Rust SDK uses five direct crates: `serde`, `serde_json`, `sha2`, `socket2`, and `getrandom`. Zenoh stays in the optional binding. | Fixed for the core | `python/pyproject.toml`, `rust/Cargo.toml`, `scripts/check_ncp2_advisories.sh` |

## 2. Exchange semantics and speed

| # | Shortcoming of NCP 1 | What NCP 2 does | Status | Check |
| --- | --- | --- | --- | --- |
| 8 | A call needed two round trips: the request and a separate acknowledgement | The next request carries the identity of the last response. One round trip per call, and the session becomes a hash chain | Fixed | Lean proofs in [`formal/`](../../formal); model check in [`model/`](../../model) |
| 9 | Small pipe calls had high overhead | With zero spikes, Rust medians were 37.2 µs for 1.0.1 and 9.7 µs for NCP 2. Python medians were 473.6 and 34.5 µs. | Measured at `c07127c` | [Protocol 6](../../benchmarks/comparison/results-6/summary.md) |
| 10 | Coupled to NEST, an exchange cost 0.23 to 0.29 ms with the Rust host | 0.030 ms, the median of six configurations (target: at most 0.10 ms). Measured inside the processes, an exchange adds 23.3 to 34.0 µs, against 216.2 to 245.0 µs for NCP 1.0.1 | Fixed | [NEST campaign](../../benchmarks/nest-campaign/README.md#in-short-protocol-6-and-content-protocol-5-december-2026-sdks), protocol 6, G2 and G6 |
| 11 | A lost `open` reply could create another opening | The owner resends a retained reply to an identical copy. After loss of state, `open` can create another opening with a fresh nonce. | Limited to retained state | Specification, sections 7.1 and 7.3 |
| 12 | An oversized result left the start uncertain | `result_too_large` confirms the start and gives the failed size limit. It does not return the result. | Fixed for this reply | Specification, rules 7.3.12 and 7.5 |
| 13 | A small closed set of codes; a new code would break old peers | Each code has an outcome class. A receiver uses the outcome of a code that it does not know | Fixed | Specification, section 7.5 |
| 14 | A long step and a stalled peer looked alike | The client can limit its wait. A timeout still cannot distinguish those cases. | By design | Specification, sections 7.6 and 9.1 |
| 15 | Cancellation during execution | A queued call can be canceled before sending. Closing a connection does not stop an admitted operation. | By design | [Checked calls](checked-calls.md) |
| 16 | Resume required durable restart evidence | A positive-sequence wire request starts at most once under the exchange assumptions. Fresh requests can repeat the logical action. Never restore an opening. | No session resume | [Section 7.7](../../spec/NCP-2.md#77-properties) |

## 3. Data and limits

| # | Shortcoming of NCP 1 | What NCP 2 does | Status | Check |
| --- | --- | --- | --- | --- |
| 17 | Fixed 64 KiB frame bound | The client requests 64 KiB to 64 MiB. The SDK default is 1 MiB. The owner can lower the requested bound. | Fixed | Specification, sections 7.1 and 12 |
| 18 | Bulk data needed the modular family's separate buffer system | Every frame can carry binary attachments, aligned to 8 bytes and read in place | Fixed | Specification, section 5 |
| 19 | Spikes traveled as lists of JSON numbers, and digests needed a canonical form | Arrays travel as attachments, and the digest covers the exact bytes | Fixed | Comparison benchmark: the speedup grows with spikes per call |
| 20 | Full spike results exceeded 64 KiB at 10,000 neurons and 5 ms | The payload fit. In protocol 6 the paired wall-time difference was 264.010 µs per exchange, above 150 µs. | Size fixed, G3 failed | [Wall time and owner work](../NCP-2-EVIDENCE.md#e07-two-nest-timing-questions) |
| 21 | The lockstep run plan allowed at most three entities | NCP limits only frames: the bound, 1024 attachments, and the limits of section 12 | Fixed | Specification, section 12 |

## 4. Change over time

| # | Shortcoming of NCP 1 | What NCP 2 does | Status | Check |
| --- | --- | --- | --- | --- |
| 22 | Each edit of the descriptor made a new, incompatible profile, with no rule for optional extensions | The protocol grows without a new version: unknown codes are read by their outcome, clients ignore unknown members of the `open` response, and names that start with `ncp.` are reserved | Fixed for the protocol | Specification, sections 7.1, 7.5, and 15 |
| 23 | Wire-1.0 enumerations were closed and rejected unknown values | As row 22 | Fixed | As row 22 |

## 5. Evidence and tests

| # | Shortcoming of NCP 1 | What NCP 2 does | Status | Check |
| --- | --- | --- | --- | --- |
| 24 | The model check and the conformance tests were in a benchmark folder, not in the gate | The model conformance of both owners runs in the gate and in CI on Linux and macOS | Fixed | `scripts/check_ncp2.sh`, `.github/workflows/ncp2.yml` |
| 25 | No differential decoder checks | The full core gate compares the decoders on 200,000 frames. The quick check uses 20,000. | Fixed | `conformance/fuzz.py` |
| 26 | Proofs covered only report arithmetic | [48 protocol claims and six projection results](../../formal/README.md), plus [20 operational results](../../formal/COVERAGE.md). | Models only | [Evidence](../NCP-2-EVIDENCE.md) |
| 27 | The old gate took about 65 minutes | Quick and full modes have different scopes. The full gate requires Lean. No fixed time applies. | No general speed claim | `scripts/check_ncp2.sh` |
| 28 | Campaigns covered only NCP 1 | At `c07127c` and `93fa84a` the studies covered 9,690 fault trials. After 360 client deaths and 841 cases without step reports, 8,489 remained. | Historical evidence | [Denominators](../NCP-2-EVIDENCE.md#e05-denominators-in-fault-tests) |
| 29 | No independent second implementation | Two SDKs share the conformance vectors, but one author wrote both | Open | Section 8 |
| 30 | No composition test | Stand-ins test optional roles. The separate [application loop](../../benchmarks/application-loop/RESULTS.md) checks real simulator processes and lost world replies. | Tested configurations only | [Composition](../../python/tests/test_composition.py) |
| 31 | Missing package and supply-chain records | Candidate builds and inventories are not signed final packages. | Open | [Release record](../release/NCP-2.0.0.md) |

## 6. Security and authority

| # | Shortcoming of NCP 1 | What NCP 2 does | Status | Check |
| --- | --- | --- | --- | --- |
| 32 | The production-secure identity binding for Zenoh was not implemented | The optional Zenoh binding, in Python and Rust, carries NCP 2 frames as Zenoh queries, replies, and publications. Its tests show that mutual TLS refuses a client of another certificate authority and that access control admits only the named certificate; on networks that are not trusted, rule 9.2.6 requires both | Fixed | [`bindings/zenoh`](../../bindings/zenoh/README.md), `scripts/check_ncp2_zenoh.sh` |
| 33 | Protocol and plant authority were mixed | NCP does not grant authority over a device. Authorization, device limits and emergency stops require independent controls. | By design | Specification, section 13 |
| 34 | The local record was not signed | Transcripts check local attempt and receive order. They do not establish delivery or execution. A shared key is not a signature. | By design | Specification, sections 10 and 13 |

## 7. Documentation and languages

| # | Shortcoming of NCP 1 | What NCP 2 does | Status | Check |
| --- | --- | --- | --- | --- |
| 35 | The README led with evidence boundaries instead of the purpose | The README, the specification, and the SDK READMEs start with the purpose, and the README leads with NCP 2. [NCP 2 in plain words](../NCP-2-GUIDE.md) explains NCP 2 with figures for readers without a background in protocols | Fixed | [README](../../README.md), [guide](../NCP-2-GUIDE.md) |
| 36 | Legacy files sat next to current documents | NCP 1 left `main` on 26 December 2026. Consumers can still select historical commits. | Source separated, migrations incomplete | [Migration inventory](NCP-2-MIGRATION.md#current-consumer-inventory) |
| 37 | The reasons for the design were spread over many files | The design record collects them, and the comparison benchmark measures the alternatives | Fixed | Design record |
| 38 | Wire 1.0 included TypeScript and C++ packages | No NCP 2 SDK for these languages is supplied. Determine whether the consumer needs a bridge. | Open | Section 8 |

## 8. What is still open

Use the [release record](../release/NCP-2.0.0.md#gates-for-the-tag) for the complete list, not the number of fixed rows.

1. Verify each consumer, including any web or native bridge, against its own contract.
2. Obtain an implementation by another author and an external review. Two SDKs from one author do not meet that requirement.
3. Repeat the fault, content and performance studies for the selected SDKs. Keep failed criteria visible.
4. Resolve dependency notices and verify the exact final packages, provenance and signatures. Tagging and publication belong to the owner.
