# NCP versioning and compatibility

NCP 2 has one version for the protocol and its packages: `2.0.0`. The magic of every
frame (`NCP\x02`) and the member `ncp` of every message carry protocol version `2`.

- **Specification revisions.** Before the `v2.0.0` tag, the specification has
  revisions. Revision 7 is current ([`spec/NCP-2.md`](spec/NCP-2.md)). The
  [design record](docs/design/NCP-2-DESIGN.md) records what each revision changed.
  The `v2.0.0` tag freezes the selected text; afterwards, section 19 lists errata
  that change no behavior.
- **Release-candidate packages.** Before the tag, all four packages carry the
  release candidate of the current revision: `2.0.0rc7` in Python (`sepahead-ncp`,
  `sepahead-ncp-zenoh`) and `2.0.0-rc.7` in Rust (`sepahead-ncp-core`,
  `sepahead-ncp-zenoh`). Implementation strings in `open` responses and transcript
  headers carry the exact candidate version (`ncp-python/2.0.0rc7`,
  `ncp-rust/2.0.0-rc.7`). The tagged commit changes them to `2.0.0`.
- **Profile revisions.** Each opt-in profile carries its own revision inside feature
  parameters (specification section 17, rule 1): lockstep revision 5
  ([`spec/NCP-2-LOCKSTEP.md`](spec/NCP-2-LOCKSTEP.md)) and rounds revision 3
  ([`spec/NCP-2-ROUNDS.md`](spec/NCP-2-ROUNDS.md)).
- **Forward compatibility.** A later version can add codes, reasons, and members of
  the `open` response and of non-`ok` response bodies without a new protocol version:
  a receiver acts on the outcome of an unknown code, treats an unknown reason as the
  code alone, and ignores unknown members (specification sections 6.2, 7.1, and 7.5).
- **Package SemVer.** Packages follow Semantic Versioning. A breaking change to a
  public SDK interface requires a new major version, and each binding requires the
  core packages of its own major version.

## Historical NCP 1 releases

Historical NCP 1 code and evidence remain preserved in Git history and under the
immutable tags `v0.8.0`, `sdk-v1.0.0`, and `sdk-v1.0.1`. `v1.0.0` remains reserved
for the retired wire-1.0 candidate. See [`docs/design/NCP-2-MIGRATION.md`](docs/design/NCP-2-MIGRATION.md)
for consumer migration notes.
