# NCP security

Report vulnerabilities through the repository's enabled
[private vulnerability report form](https://github.com/sepahead/NCP/security/advisories/new).
Do not include credentials, private keys, sensitive plant data, or exploit details
in a public issue.

## NCP 2 security boundaries

Section 13 of the [NCP 2 specification](spec/NCP-2.md) defines the security rules
of NCP 2 (release candidate, revision 7):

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
- **Resource bounds.** Frame lengths are checked against the session bound before
  allocation. A JSON region holds at most 1 MiB, 64 levels of nesting, and 1,024
  attachments. Servers bound concurrent sessions, frame timeouts, and optional
  session idle time.
- **Cryptographic randomness.** Nonces and session identifiers come from the
  operating system's cryptographically secure generator (rule 7.1.5). If the
  operating system returns no randomness, the SDK refuses to open a session or
  stream rather than falling back to a weaker source.
- **Physical authority.** NCP 2 grants no authority over physical machines. The
  body remains final actuator authority, and commands to physical actuators need
  their own signed authority and independent hardware safety controls.

## Unexecuted gates

The following security gates remain **NOT RUN**:

- an external security review of the specification and both SDKs;
- multi-host qualification across separate machines over non-loopback networks;
- signed release artifacts, SBOM, and provenance.

See [`KNOWN_LIMITATIONS.md`](KNOWN_LIMITATIONS.md) and
[`docs/release/NCP-2.0.0.md`](docs/release/NCP-2.0.0.md) for the complete status.
