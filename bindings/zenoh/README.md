# The Zenoh binding of NCP 2

This directory holds the Zenoh binding of [specification section 9.2](../../spec/NCP-2.md#92-zenoh-binding) for Python ([`python/`](python), package `sepahead-ncp-zenoh`, module `ncp_zenoh`) and Rust ([`rust/`](rust), crate `sepahead-ncp-zenoh`, library `ncp_zenoh`).
Use this binding when closed-loop programs run on separate computers or over lossy networks. On one computer, pipes and Unix domain sockets (section 9.1) have fewer dependencies and lower latency.

The binding is optional. NCP 2 core packages do not depend on Zenoh: the Python SDK uses only the standard library, and the Rust SDK keeps its five direct crates. Both binding packages are tested with Zenoh 1.10.2 and accept later 1.x releases. The Rust binding selects TCP and TLS only. The Python package uses a separate binary distribution. It cannot constrain sessions that the application constructs. The [dependency note](../../SECURITY.md#dependency-status) explains why the version in a lockfile is not enough.
Package versions are `2.0.0rc8` (Python) and `2.0.0-rc.8` (Rust), the release candidate of revision 8. Tagging and publication are owner actions.

## How it works

- An owner serves on the Zenoh key `ncp/x/<service>`. A client sends each request frame as a Zenoh query payload to that key, and the owner replies with the response frame. Wire frames are identical to byte-stream frames.
- Because a network can lose messages, the client channel is *lossy*. If no reply arrives within the timeout (1 s by default), the client resends the identical request frame up to three times. The owner repeats the saved reply for its latest admitted request (rule 7.3.5). The at-most-one-start guarantee is for a positive-sequence wire request, not an application action.
- A receiver drops damaged frames without replying. The client retries until timeout.
- One service serves many sessions, with one owner per session identifier. A session idle for 10 minutes after its last response expires. An otherwise valid positive-sequence request for a forgotten session can receive `ended` with `session_expired` within the handshake bound. A larger request is dropped (rule 9.2.10). Either expiry or a timeout can follow a start. Expiry must exceed the client's full retry window (4 s by default). Above 4,096 live sessions (`max_sessions`), `open` receives `rejected` with `refused`.
- Streams travel as Zenoh publications on `ncp/s/<name>`. Subscribers verify them with core `Subscriber`, which reports lost, repeated, and changed messages.
- Service and stream names are Zenoh keys without wildcards: segments of letters, digits, `_`, `.`, and `-`, separated by `/`.
- The server checks each frame's digest or HMAC before parsing or routing (section 3, rule 5). Frames for unknown sessions use the 64 KiB handshake bound (rule 9.2.10). Oversize frames get no reply.
- Each session runs in its own thread (rule 9.2.8). A slow step in one session does not block other sessions, so the [rounds profile](../../spec/NCP-2-ROUNDS.md) runs over Zenoh. Within one session, requests execute serially in arrival order. An active in-flight session never expires.
- `stop(grace)` follows rule 9.2.9: rules 7.3.1 to 7.3.9 remain active so kept requests still receive kept replies, new `open` frames get `rejected` (`refused`), and newly admissible requests get `ended` (`shutdown`) without running. After `grace` seconds, the server undeclares the service.
- A step slower than one client timeout is not a failure: the client retries, and the owner returns its kept response once execution finishes. Because the client stops after its last retry (4 s by default), configure a longer timeout for long steps, such as `ZenohChannel(session, service, timeout=30)` in Python or `.with_timeout(Duration::from_secs(30))` in Rust. The Zenoh query timeout scales automatically to `max(10 s, channel timeout)`.

Each successful send starts one monotonic response budget. An ignored frame does **not** restart it. In `call_all`, time waiting for other channels counts too. At expiry no new dequeue starts, even if a matching reply is queued. An exact resend starts another budget and can accept a matching earlier reply. The Python client's explicit timeout can override the channel wait but cannot extend the underlying query. Set the channel timeout for long waits too.

This budget does not bound submission, parsing, scheduling or application completion. Use the [checked owner](../../docs/design/checked-calls.md) for an admission lease. Neither mechanism authorizes a retry in a new opening.

## Use it

Python, with the core package and `eclipse-zenoh` 1.10.2 or a later 1.x release installed:

```python
import zenoh, ncp, ncp_zenoh

# Owner: serve the application `Handler` on ncp/x/lab/nest, one owner for each session.
session = zenoh.open(config)
server = ncp_zenoh.Server(session, "lab/nest", lambda: ncp.Owner(contract, Handler())).start()

# Client: an ordinary ncp.Client over a Zenoh channel.
channel = ncp_zenoh.ZenohChannel(zenoh.open(config), "lab/nest")
with ncp.Client(channel, contract) as client:
    result = client.call("step", {"dt_ms": 1})

server.stop(grace=1.0)
```

Rust:

```rust
use ncp_zenoh::{Server, ServeOptions, ZenohChannel};

// Owner: declare the service; each session runs in its own thread.
let make_owner = move || ncp::Owner::new(contract.clone(), World::default());
let server = Server::declare(&session, "lab/nest", make_owner, ServeOptions::default())?;

// Client.
let channel = ZenohChannel::new(&session, "lab/nest")?;
let mut client = ncp::Client::new(channel, &contract);
client.open()?;
let result = client.call("step", serde_json::json!({"dt_ms": 1}), &[])?;
client.close()?;

server.stop(std::time::Duration::from_secs(1));
```

## Networks that are not trusted

Rule 9.2.6 requires TLS with client certificates and Zenoh access control on such networks.
`secure_config` (Python) and `secure_config` with `TlsFiles` (Rust) write a configuration with TLS links only, a certificate on both sides of each link (mutual TLS), names checked on connect, and no multicast scouting or gossip. Python also explicitly disables unicast and multicast compression.
Add access control on both sides before you open the sessions.
On the owner's side, this example lets only the client whose certificate has the common name `host-a` use the service `lab/nest`:

```json5
access_control: {
  enabled: true,
  default_permission: "deny",
  rules: [{ id: "ncp-exchange", messages: ["query", "reply", "declare_queryable"],
            flows: ["ingress", "egress"], permission: "allow", key_exprs: ["ncp/x/lab/nest"] }],
  subjects: [{ id: "host-a", cert_common_names: ["host-a"] }],
  policies: [{ rules: ["ncp-exchange"], subjects: ["host-a"] }],
}
```

On the client's side, the access control admits only the owner as the one that may declare the queryable and reply on the service key. Without it, any peer with a certificate of the same CA could declare `ncp/x/lab/nest` and answer the client's queries. This example admits only the owner whose certificate has the common name `nest-owner`:

```json5
access_control: {
  enabled: true,
  default_permission: "deny",
  rules: [
    { id: "send-queries", messages: ["query"], flows: ["egress"], permission: "allow",
      key_exprs: ["ncp/x/lab/nest"] },
    { id: "owner-replies", messages: ["reply", "declare_queryable"], flows: ["ingress"],
      permission: "allow", key_exprs: ["ncp/x/lab/nest"] },
  ],
  subjects: [{ id: "nest-owner", cert_common_names: ["nest-owner"] }],
  policies: [{ rules: ["send-queries", "owner-replies"], subjects: ["nest-owner"] }],
}
```

NCP checks message integrity, while Zenoh TLS and access control decide which peers may communicate. To authenticate every frame inside NCP as well, give the same shared key (section 13.2) to the client (`ncp.Client(..., key=K)`, `Client::with_key`), the server (`Server(..., key=K)`, `ServeOptions { key: Some(K), .. }`), and every owner (`ncp.Owner(..., key=K)`, `Owner::with_key`). The server verifies each request HMAC before parsing, authenticates server-generated responses, and drops any `open` whose owner key differs.

## Tests

[`scripts/check_ncp2_zenoh.sh`](../../scripts/check_ncp2_zenoh.sh) runs both test suites, Rust formatting and clippy lints, and cross-language tests. The suites in [`python/tests/test_zenoh.py`](python/tests/test_zenoh.py) and [`rust/tests/zenoh.rs`](rust/tests/zenoh.rs) verify these behaviors over loopback Zenoh sessions:

- A session with binary attachments produces a transcript that verifies offline.
- Lost replies and lost queries retry cleanly, and every step runs once.
- Damaged frames get no reply and the session continues. For valid frames within 65,536 bytes, unknown sessions return `session_expired` for `seq > 0` and `not_open` for non-`open` frames at `seq = 0`.
- After an owner restart, an earlier step reports as possibly executed. Repeated declined requests receive identical answers, validation failures end only their own session, deeply nested payloads drop safely, excess sessions get `refused`, and rejected `open` frames keep no session.
- Sessions are isolated: one slow step does not block other sessions, and a failing handler ends only its own session as possibly executed.
- Closing a session invokes `owner.finish` immediately while retaining the cached `close` reply for retries.
- Stopping a server answers kept requests with kept replies, later requests with `shutdown`, and new `open` frames with `refused`, then undeclares the service.
- Forgotten sessions can return `session_expired` for a small request. A large expired request can time out instead. Active steps longer than idle expiry stay alive.
- Subscribers accept ordered stream messages.
- Mutual TLS admits CA-signed clients and rejects untrusted CAs. Owner access control admits only named clients, and client access control admits only the named owner (blocking same-CA impostors).
- Cross-language interoperability (Python client to Rust owner and Rust client to Python owner) passes with lost replies.

## Measured latency and fault behavior

- **Latency ([Zenoh binding benchmark](../../benchmarks/zenoh-benchmark/README.md), commit `c07127c`, 120 runs on one Apple M4 Max host over loopback TCP peer mode):** Rust NCP 2 over Zenoh takes **65.1 µs** (0 spikes/call, ~16 B), **69.9 µs** (127 spikes/call, 1.5 KiB), **93.2 µs** (1,788 spikes/call, 21 KiB), and **1,127.7 µs** (87,381 spikes/call, 1 MiB). That adds **+12.5 µs (1.24x)** over raw Zenoh + SHA-256 at 0 spikes/call and **+36.1 µs (1.03x)** at 1 MiB. Cross-language Rust-to-Python takes **84.0 to 1,092.6 µs**, Python-to-Rust **105.4 to 1,175.7 µs**, and Python-to-Python **137.5 to 886.3 µs** (1.00x of Python NCP 2 TCP at 1 MiB).
- **Faults ([fault campaign protocol 11](../../benchmarks/fault-campaign/README.md#results-of-protocols-10-and-11), commit `c07127c`):** 960 trials across Rust and Python owners injected dropped queries and replies, duplicates, delays, replays, two simultaneous faults, and killed or restarted owners. Zero wrong results and zero false verdicts occurred, and 840/840 network-only trials completed cleanly (E1–E4 and Z1–Z2 hold).

## What this does not show

- Two Zenoh sessions on one computer over loopback TCP, without a router or multi-host network.
- Test TLS certificates are generated locally by `openssl` with elliptic-curve keys and 30-day lifetimes.
- The Rust lockfile holds `lz4_flex` 0.10.0 via `zenoh-transport` 1.10.2. Advisory GHSA-vvp9-7p8x-rfvv (RUSTSEC-2026-0041) affects decompression only when `transport_compression` is enabled. This binding disables that feature. Any program enabling `transport_compression` through another dependency compiles the affected code.
- `scripts/check_ncp2_advisories.sh` checks the Rust lockfile against RustSec with policy `scripts/ncp2-deny-zenoh.toml`. Its five exceptions exist because Zenoh 1.10.2 is the latest 1.x release: the banned-feature advisory above and four unmaintained notices without vulnerabilities (`paste`, `unsafe-libyaml`, `rustls-pemfile`, and `humantime`). The workflow `NCP 2 advisories` runs this check on changes and weekly.
