# NCP security

Report vulnerabilities through the repository's enabled
[private vulnerability report form](https://github.com/sepahead/NCP/security/advisories/new).
Do not include credentials, private keys, sensitive plant data, or exploit details
in a public issue.

## NCP 2 security boundaries

Section 13 of the [NCP 2 specification](spec/NCP-2.md) defines the security rules
of NCP 2 (release candidate, revision 8):

- **Integrity.** Every frame carries the SHA-256 digest of its bytes, and a receiver
  verifies it before parsing the frame. A digest is not an authentication code:
  anyone who can send frames can compute it.
- **Authentication.** With a shared key of at least 32 bytes, every frame carries
  an HMAC-SHA-256 in place of the digest (section 13.2). A receiver with a key
  rejects every unauthenticated or tampered frame and never disables digest
  verification. A shared key does not distinguish the two peers; key distribution
  and rotation belong to the deployment.
- **Peers and transport.** Pipes and Unix domain sockets rely on operating-system
  access control. SDK servers create Unix domain sockets with mode `0600`. TCP
  endpoints bind to loopback addresses unless an explicit option permits another
  address. On untrusted networks, use TLS with certificates on both sides, or the
  optional [Zenoh binding](bindings/zenoh/README.md) with mutual TLS and access
  control on both sides (rule 9.2.6).
- **Resource bounds.** A byte stream checks the header before reading the rest of the frame.
  Zenoh may already hold a transport payload. Check the service ceiling, then the integrity code before parsing.
  Check the actual session bound before dispatch. Use 65,536 bytes if there is no live session.
  A JSON region holds at most 1 MiB and 64 levels of nesting. A frame has at most 1,024 attachments.
  Size these limits together with the number of sessions, queue capacity and transport buffers.
- **Cryptographic randomness.** Nonces and session identifiers come from the
  operating system's cryptographically secure generator (rule 7.1.5). If the
  operating system returns no randomness, the SDK refuses to open a session or
  stream rather than falling back to a weaker source.
- **Physical authority.** NCP 2 grants no authority over physical machines. The
  body remains final actuator authority, and commands to physical actuators need
  their own signed authority and independent hardware safety controls.

## Dependency status

On 28 December 2026 the [Zenoh 1.10.2 dependency](https://crates.io/crates/zenoh-transport/1.10.2/dependencies) still selected `lz4_flex` 0.10.0.
The [upstream change](https://github.com/eclipse-zenoh/zenoh/pull/2499) had not merged. The [older transport backport](https://github.com/sepahead/zenoh-transport-lz4-backport/commit/9045545b72a77602a87f40203cb614b48157b4bc) is for 1.9.0. It does not satisfy the 1.10.2 transport pin.
Its `^0.10.0` requirement excludes the [fixed version 0.11.6](https://rustsec.org/advisories/RUSTSEC-2026-0041.html).
The [Rust policy](scripts/ncp2-deny-zenoh.toml) forbids `transport_compression`. This does not remove or patch the library.
Check the final application graph with `python3 -IB scripts/check_ncp2_dependencies.py --zenoh-app APP/Cargo.toml`.
Adding a second, newer copy of the codec does not replace the one used by the transport.

The Python wheel has its own compiled dependencies. Its 1.10.2 configuration defaults to compression off.
`secure_config` disables unicast and multicast compression explicitly. It cannot check a user-supplied session or the peer.
Keep compression off on both sides. Require mutual TLS and bilateral access control outside a trusted environment.
Only choose an [iceoryx2 pair](bindings/iceoryx2/README.md) for trusted, private local processes. A service name does not establish identity.

[Pillow 13.0.0](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9) in the separate plot environment still had no supported fixed release at this check.
The [measurement-only environment](benchmarks/comparison/requirements-run.txt) does not need the plot stack. Keep the original plotting environment for historical reproduction only, with trusted inputs. Neither SDK requires Pillow.

## Unexecuted gates

The following security gates remain **NOT RUN**:

- an external security review of the specification and both SDKs;
- multi-host qualification across separate machines over non-loopback networks;
- signed release artifacts, SBOM, and provenance.

See [`KNOWN_LIMITATIONS.md`](KNOWN_LIMITATIONS.md) and
[`docs/release/NCP-2.0.0.md`](docs/release/NCP-2.0.0.md) for the complete status.
