# NCP 2.0.0 release record

**27 December 2026: revision 8 is a candidate, not a release.** The target includes all features together. The author list is unchanged. Do not infer that release qualification is complete from the package number or a successful local build.

## What 2.0.0 is

The [specification](../../spec/NCP-2.md) uses wire `2`, [Lockstep](../../spec/NCP-2-LOCKSTEP.md) revision 5 and [Rounds](../../spec/NCP-2-ROUNDS.md) revision 3. The [Python package](../../python/README.md) is `sepahead-ncp` `2.0.0rc8`. The [Rust crate](../../rust/README.md) is `sepahead-ncp-core` `2.0.0-rc.8`. The two `sepahead-ncp-zenoh` bindings use the corresponding versions.

The SDKs include [checked calls](../design/checked-calls.md), [simulation routes](../../python/examples/topology.md) and [bounded round receipts](../NCP-2-ROUND-RECEIPTS.md). These are optional agreements, not new wire versions. [Local IPC](../../bindings/iceoryx2/README.md) and the [Rust owner for PyNEST](../../benchmarks/nest-campaign/rust-owner/README.md) are separate source integrations. Neither is an extra registry package. Test each included path. The [migration table](../design/NCP-2-MIGRATION.md#current-consumer-inventory) separates components from whole projects.

## Artifacts

These are unsigned candidate files built twice on macOS. Each pair matched byte for byte. Verify their [checksums](../../evidence/release/ncp-2.0.0-rc.8/SHA256SUMS) and [dependency lists](../../evidence/release/ncp-2.0.0-rc.8/dependencies.json) separately. The timestamp `1794355200` is a fixed archive input, not a release date.

| Candidate file | Bytes | SHA-256 |
| --- | ---: | --- |
| `sepahead-ncp-core-2.0.0-rc.8.crate` | 125,766 | `bb1c463fa9f550c7729d4cd8ac4cd05b92f405e1041ace528ae4c9ec3d870573` |
| `sepahead_ncp-2.0.0rc8-py3-none-any.whl` | 166,470 | `fa59fa25e8ea8751dbc7ff9d146b8a6be839cef8e245893c6a5484c76b36110f` |
| `sepahead_ncp-2.0.0rc8.tar.gz` | 160,317 | `3ca01b87e67c97812b7ede972303b46ce35cfc55f04b31eab7a9f0dead700e6b` |
| `sepahead_ncp_zenoh-2.0.0rc8-py3-none-any.whl` | 15,034 | `4243eb4223ecc907594a460d5081e48bbecb1965d2469fd57ad09a55f2a4f08d` |
| `sepahead_ncp_zenoh-2.0.0rc8.tar.gz` | 13,971 | `67540a4b66124fb18383209eba2b1e0c1b9f89fb875b76e8554b343ce479feeb` |

The [RC7 checksums](../../evidence/release/ncp-2.0.0/SHA256SUMS) and [RC7 dependencies](../../evidence/release/ncp-2.0.0/dependencies.json) retain their original directory name. They are not checksums for RC8 or final `2.0.0`. The [earlier release record](https://github.com/sepahead/NCP/blob/51de40f4ba00d39da3d9f55898903bb7bde256dd/docs/release/NCP-2.0.0.md) identifies those inputs.

## Build environment

The reference build used Python 3.14.0, `build` 1.6.1, `setuptools` 84.2.1 and Cargo 1.99.1. With these tools installed, use a new output directory outside a clean checkout:

```sh
python3 -IB scripts/build_ncp2_release.py "$OUT" --python "$PYTHON" --rust-sbom
cmp "$OUT/SHA256SUMS" evidence/release/ncp-2.0.0-rc.8/SHA256SUMS
(cd "$OUT" && shasum -a 256 -c SHA256SUMS)
```

The builder checks matching package versions, license texts and README targets. It checks the release-candidate suffix against the specification revision. It normalizes the times, modes and member order of Python source archives. The local core crate is built without Git metadata. A registry archive may include additional VCS metadata. Inspect the bytes actually distributed.

## Dependencies

The Python core uses only the standard library. The Python Zenoh package accepts the matching core or a compatible later 2.x release and `eclipse-zenoh` 1.10.2 or a later 1.x version. The Rust core has five direct dependencies. Keep library requirements compatible and use exact application pins and lockfiles.

The four unsigned CycloneDX 1.6 source inventories cover the [core](../../evidence/release/ncp-2.0.0-rc.8/sepahead-ncp-core.cdx.json) (27 components), [Zenoh](../../evidence/release/ncp-2.0.0-rc.8/sepahead-ncp-zenoh.cdx.json) (317), [iceoryx2](../../evidence/release/ncp-2.0.0-rc.8/sepahead-ncp-iceoryx2.cdx.json) (120) and [NEST experiment](../../evidence/release/ncp-2.0.0-rc.8/nest-owner-check.cdx.json) (37). Counts include each root. These inventories do not describe the installed Python environments or signed binaries.

The [dependency status](../../SECURITY.md#dependency-status) includes the open Zenoh `lz4_flex` and plotting-stack Pillow notices. `cargo-deny` checks the selected Rust graphs under explicit policies. An inactive compression path, a current Python configuration, or a successful build does not mean the library is patched.

## Checks

Local evidence for the revision 8 implementation, not a later tag:

- The [complete core gate](../../scripts/check_ncp2.sh) compared 20,000 owner traces (159,841 requests) against Lean and both SDKs. It found no differences on 200,000 decoder inputs. It ran both SDKs' ten native scenarios. The external pipe command reports only nine and exits 3 because it cannot signal stop.
- The [formal checks](../../formal/COVERAGE.md) include 48 original claims, six projection results and 20 additional claims. Fresh replay, the 51 original targeted mutations and the separate operational negative controls concern the stated models, not the deployed programs.
- The [Zenoh gate](../../scripts/check_ncp2_zenoh.sh) ran 18 Rust integration tests, one Rust unit test and 43 Python tests in each interpreter mode. The [IPC gate](../../bindings/iceoryx2/check.sh) tested two languages on one host. The [Go witness](../../conformance/go/README.md) covers a subset and is not an outside implementation.
- The [evidence review](../NCP-2-EVIDENCE.md) separates historical studies, missing reports and the new regression cases. A replay of the earlier 9,690 fault trials or 576 content cases is not a new trial on this candidate.

## Gates for the tag

| Requirement | Evidence and outstanding work |
| --- | --- |
| Freeze scope | All features together. No core-only release. |
| Source and packages | Local candidate gates and double build above. Final `2.0.0` artifacts and hosted Linux and macOS checks at the exact tag candidate: **NOT RUN**. |
| Fresh faults, extended runs and content | [Candidate plan](../../benchmarks/qualification/README.md). A full result requires all cases on the recorded source and the independent readback. |
| Performance | [Matched plans](../../benchmarks/matched/README.md), full comparison and speed bisection. Earlier H5, R1 and G3 failed. Do not substitute another timing metric for a failed one. |
| Consumers | The [component table](../design/NCP-2-MIGRATION.md#revision-8-adoption) and [eight comparisons](../../benchmarks/application-loop/RESULTS.md) cover specific candidate paths. Check all required consumers on the final packages. [Source parity](../../scripts/README.md#check-an-application) is not runtime compatibility. |
| Open dependency notices | Unresolved. The local policy gate passed with RustSec `3efcfee55d810116c8a14adfd04077b56cf006b0` and a control that requires compression to be refused. |
| Sustained multi-host Linux qualification | **NOT RUN**. [Two local Linux containers](../../benchmarks/linux-local/README.md) still use one machine. No wireless inference. |
| Implementation by another author and external specification and security review | **NOT RUN**. |
| Published-file SBOM, signatures and provenance | **NOT RUN**. Neither a signed source commit nor an unsigned source inventory satisfies this gate. |

## Owner steps

1. Review the complete qualification record. Do not tag an SDK with missing evidence, unresolved release conditions or a failed required check.
2. Set the version metadata of the packages and source integrations together. Rebuild and test the final `2.0.0` artifacts, then verify the exact hosted revision and dependent consumers.
3. Only after those checks, tag the selected commit `v2.0.0`. Rebuild from the clean tag, compare the recorded archives and check an isolated installation.
4. Publish `sepahead-ncp` before its Python binding, and `sepahead-ncp-core` before its Rust binding. Rust Zenoh registry packaging needs the core crate to resolve at the registry.
5. Record, sign and verify the actual published files, their dependency inventory and their build provenance. Keep the immutable candidate records.

## Not part of this release

Legacy wire-1.0 and `ncp-local` packages remain in history. This record does not authorize operation of a physical actuator or certify any simulator or controller.
