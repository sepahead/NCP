<!--
Thanks for contributing to NCP 2! Repository HEAD is the NCP 2 release candidate
(revision 7 of spec/NCP-2.md). Please fill out the checklist below.
-->

## Summary

<!-- What does this PR do, and why? Link any related issue (e.g. "Closes #123"). -->

## Checklist

- [ ] Tests added or updated for the change
- [ ] `scripts/check_ncp2.sh` (full mode, with Lean) passes locally
- [ ] `scripts/check_ncp2_zenoh.sh` passes locally (if SDKs, bindings, or spec changed)
- [ ] `scripts/check_ncp2_advisories.sh` passes locally (if Rust manifests, lockfiles, or deny policies changed)
- [ ] `python3 scripts/check_markdown_links.py` and `python3 scripts/check_agent_index.py` pass locally
- [ ] Generated artifacts (`conformance/vectors.json`, `python/ncp/vectors.json`, diagrams) were regenerated, not hand-edited
- [ ] Unexecuted external gates remain recorded as `NOT RUN`

## Wire or rule change?

- [ ] This PR **does not** change the NCP 2 wire format or specification rules

If it **does** change the wire format or specification rules, all of the following are required:

- [ ] `spec/NCP-2*.md`, `spec/ncp2-rules.json`, both SDKs, Zenoh bindings, Lean models, generated vectors, and `conformance/requirements.json` updated together
- [ ] `formal/mutants.py --check README.md` and `formal/check_formal.py` pass

## Notes for reviewers

<!-- Anything reviewers should pay special attention to (tricky bits, performance impact, open gaps). -->
