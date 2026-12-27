# Local NCP exchanges over iceoryx2

Use this optional adapter for **one trusted process pair on one host**.
The owner runs in Rust. The client runs in Rust or Python.
The Python client uses the native iceoryx2 wheel, not a proxy or a pipe.

This is a source-only candidate. It implements the SDK `Channel` interface for exchanges.
It does not add a wire version, a profile, a discovery protocol or a stream transport.
Section 9 of the [specification](../../spec/NCP-2.md#9-bindings) names the byte-stream and Zenoh bindings, not this adapter.
Neither core SDK imports iceoryx2.

## Which route fits?

| Given these conditions | Consider | Limit |
| --- | --- | --- |
| One program starts a child | A pipe pair | No shared-memory setup. The Rust pipe channel has no response timer. |
| Independent local processes need a socket and operating-system access control | A Unix domain socket | Use a private directory. This remains the local default for independent programs. |
| A trusted launcher can reserve shared memory and one worker per session | This iceoryx2 adapter | One request at a time. Polling, allocation, frame checks and copies still cost time. |
| Both endpoints use a private loopback environment | Loopback TCP | Loopback alone does not identify an owner. The SDK sets `TCP_NODELAY`. |
| Different hosts need point-to-point traffic | TCP with mutual TLS | Supply the TLS channel separately. Plain `connect_tcp` in Rust is not a TLS implementation. |
| Routed queries or publication streams need access control | [NCP over Zenoh](../zenoh/README.md) | Use separate owner keys, mutual TLS and access control on both sides. Test the actual deployment. |

[iceoryx2 0.11.0](https://docs.rs/iceoryx2/0.11.0/iceoryx2/) supports request/response, publish/subscribe, events and blackboards.
This adapter uses only byte slices over dedicated request/response ports.
The [upstream platform table](https://github.com/eclipse-iceoryx/iceoryx2/blob/7eb9f5d90673d2b174151ceb170c2bde394e48cc/README.md#supported-platforms) lists Linux and macOS as tier 2, with restricted security and safety features.
See the [Python distribution](https://pypi.org/project/iceoryx2/0.11.0/) for wheel availability.

[Zenoh 1.10.2](https://docs.rs/crate/zenoh/1.10.2/features) also offers shared memory as a separate Rust feature.
The [NCP Zenoh manifest](../zenoh/rust/Cargo.toml) selects TCP and TLS, disables default features and does not enable shared memory or compression.
The selector does not change Cargo features, configure Zenoh, or check the effective features of another application's dependency graph.
Do not enable `transport_compression` through another dependency. Check feature unification in the final executable.
For a Zenoh route, keep `available` false until the launcher has established that compression is off at both endpoints.
No selection result grants a dependency-policy exception.

## Choose once, before opening

The [Rust selector](src/selection.rs) also builds with `default-features = false` without iceoryx2.
The [Python selector](python/ncp_route.py) does not import the wheel.
Neither starts discovery, probes the network or infers a peer from its name.

1. Get one ordered list of routes to **the same authority and contract** from a trusted launcher.
2. Include only routes that meet all application requirements, including deadlines, confidentiality and endpoint identity.
3. Set `offered` only for a route the intended peer explicitly supports.
4. Set `available` only after checking local software, permissions, resource reservations and endpoint readiness.
5. Specify the required frame bound and credential label. Never pass a key as a label.
6. Call `Requirements.select` for a decision or `Requirements.prepare` for an unopened SDK client.

The first eligible route wins. The selector requires both flags and a capacity from the requested bound to 67,108,864 bytes.
The requested bound must be at least 65,536 bytes.
The credential labels must match exactly. `None` means SHA-256, not permission to downgrade a keyed route.
For HMAC, use a nonempty label and supply the corresponding key to `prepare` and the owner.
The client and owner still negotiate the actual bound in `open`.
Check that bound and the enabled features before the first operation.

The policy requires positive same-host knowledge **and** private local access for iceoryx2, pipes, Unix sockets and loopback TCP.
It requires mutual TLS for TLS TCP. For Zenoh it requires mutual TLS and bilateral access control, even on one host.
These are attestations from the launcher. The selector cannot inspect a certificate, an ACL or an IPC namespace through `Channel`.
The connector must construct the exact endpoint for the selected index and send no NCP frame.

For example, a Python launcher can supply a list of `Route` values and matching, already configured factories:

```python
from ncp_route import Requirements

policy = Requirements(same_host=verified_local, bound=65536, credential=key_label)
client = policy.prepare(routes, contract, frame_key, lambda i: factories[i](), timeout=2.0)
with client:
    client.ping()
```

If the launcher knows shared memory is unavailable, the selector can skip it for an explicitly eligible Unix or Zenoh route.
If nothing qualifies, `prepare` fails without calling a factory.
If setup fails, `prepare` returns the error. It does not try another route.
The selected client retains no fallback list. Its initial retry count is zero.
This does not change the ordinary Zenoh client's same-opening retry policy.

**Never transfer an outstanding request to another route.** Missing a reply can mean that the owner already started the operation.
Report that request as possibly executed. Reconcile the owner's state and outputs before a fresh opening.
A new opening is not permission to repeat an operation. Do not trigger durable effects on `open`.

## Run one pair

Use Rust 1.89.0 or newer, a C toolchain and libclang. The core crate keeps its own minimum Rust version.
Use matching iceoryx2 0.11.0 endpoints. Install the [Python wheel](https://pypi.org/project/iceoryx2/0.11.0/) in a dedicated Python 3.11 or newer environment for Python clients.

1. Generate a fresh name, for example with `ncp::random_session()`. Use 1–48 lowercase ASCII letters, digits or hyphens.
2. Start one `Server::bind(name, capacity, idle_timeout)` on the owner side. It creates the service and never joins an existing service.
3. Keep `server.stop_handle()` in the launcher. Run `server.serve_one(owner)` with a fresh `ncp::Owner` in a dedicated worker.
4. Signal readiness only after `bind` succeeds. Pass the name and capacity to the client through the trusted launcher.
5. Use `ncp_iceoryx2::connect(name, capacity, timeout)` or `ncp_iceoryx2.IceoryxChannel(name, capacity, timeout)` as the SDK channel.
6. Open the session, run the operations and close the client. Use seconds in Python and `Duration` in Rust.

For concurrent sessions, allocate one name and one server per pair.
Use one driver per client, including between `start` and `finish`.
Use `call_all` for independent sessions. Serialize all changes to one mutable simulation at its actual owner.
Several channels do not establish an order between owners.

### Resource and trust limits

- Reserve resources before launch. The name and the `ncp2_` prefix separate services but do not authenticate peers.
  Use a private IPC environment with only the intended processes. HMAC does not protect shared-memory metadata or provide encryption.
- Both endpoints use the same byte capacity. An NCP frame occupies one sample, not one fragment.
  The owner limits its negotiated bound to the smaller of its configured maximum and this capacity.
  The receiver checks the header and exact length before copying. The SDK checks SHA-256 or HMAC before JSON parsing.
  No shared-memory loan escapes into the handler or application result. This is **not** end-to-end zero-copy.
- There is one server, one client, one active request and one response slot. No overflow replaces an earlier frame.
  A second send cannot overwrite the outstanding request. A send to no server fails.
  The [upstream allocation formulas](https://github.com/eclipse-iceoryx/iceoryx2/blob/7eb9f5d90673d2b174151ceb170c2bde394e48cc/iceoryx2/src/service/static_config/request_response.rs) give three request chunks and six response chunks for these settings.
  Budget at least nine times the capacity per pair, plus metadata, mappings, SDK copies, cached results and application memory.
  For example, two 2 MiB pairs need at least 36 MiB of payload storage. Check the shared-memory quota, including in containers.
- Rust polls for up to 64 microseconds, then sleeps for up to 100 microseconds per poll.
  Python sleeps for 100 microseconds between empty reads. A scheduler can delay either program for longer.
  The client budget starts at send and includes time before `finish`. It does not bound setup, decoding or the owner's execution.
- `StopHandle.sessions()` reports zero or one live session, not a count of processes or pending samples.
  `stop()` requests retirement without waiting. The server checks for stop immediately before dispatch.
  Work already past that check can run. A queued request checked after stop cannot start a new operation.
  The server drains a published reply until the client releases it or the idle budget expires.
  An idle server cannot send an unsolicited reply. A client that loses a reply reports uncertainty.
- The server releases the owner on terminal outcomes and on ordinary failure. A process crash cannot run application cleanup.
  The idle timer never interrupts a handler. Run a simulator that can hang in a separate process.
  Request stop, wait for the launcher's finite grace period and join only workers that finished.
  If necessary, terminate and reap the isolated process. Quarantine its state and reconcile any pending operation.
  Do not start a second writer while the old writer could still act. Never restore an opening from a checkpoint.

## Check and compare

Run from the repository root. The [check script](check.sh) uses Rust 1.89.0 with `rustfmt` and `clippy`.
Use a local environment with `iceoryx2==0.11.0` and `flatbuffers==25.12.19`. The script does not install Python packages.

```sh
PYTHON=/path/to/venv/bin/python CARGO_BUILD_JOBS=2 bindings/iceoryx2/check.sh
```

The tests include real process pairs, Python in normal and optimized modes, a keyed transcript, independent blocked and live owners, and a Unix fallback.
For the same-session timeout test, the handler reports a start and then waits.
A timeout must not start the request again. The test releases the blocked handler and checks its close record.

Use [the exchange example](examples/exchange.rs) for local comparison. Build with `cargo build --release --locked --manifest-path bindings/iceoryx2/Cargo.toml --example exchange`.
The binary is `bindings/iceoryx2/target/release/examples/exchange` unless Cargo uses another target directory.

- `exchange iox2-server NAME` prints `ready NAME`, serves one session and exits.
- `exchange iox2-client CALLS WARMUP SPIKES NAME` opens, calls `spikes`, closes and prints one JSON summary.
  Use 0, 127, 1,788 or 87,381 spikes. Pass numbers without separators.
  The client checks the zero-spike count or attachment lengths. These checks do not establish content equivalence.
- The separate `benchmark` feature exposes a [raw byte control](src/benchmark.rs) under a different service name.
  It uses the same port settings and does not implement NCP. The harness supplies integrity checks and workload validation.

[Comparison protocol 4](../../benchmarks/comparison/README.md#results-of-protocol-4) timed raw iceoryx2 0.10.0 with busy polling, not this adapter.
The [Zenoh study](../../benchmarks/zenoh-benchmark/README.md) distinguished raw queries from complete NCP calls on loopback.
Neither study ranks this candidate. Predeclare matched workloads, byte checks, independent runs, failure accounting, CPU costs and latency tails before measuring.

The [local dependency policy](deny.toml) applies only to this crate. It has no advisory exceptions.
Local tests do not qualify a release. Sustained load, target-platform quotas, crash cleanup under load, independent review and multi-host qualification remain **NOT RUN** here.
