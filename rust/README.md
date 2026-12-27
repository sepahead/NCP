# NCP 2 for Rust

The Rust core of [NCP 2](https://github.com/sepahead/NCP/blob/main/spec/NCP-2.md): at-most-once exchanges with a truthful outcome, and hash-chained streams, between independent programs.

- Crate name: `sepahead-ncp-core`. Library name: `ncp`.
- Rust 1.88 or later. No `unsafe` code.
- Version `2.0.0-rc.8`: the release candidate of revision 8 of the specification. `ncp::IMPLEMENTATION` names it in every `open` response and transcript header.
- Dependencies: `serde` and `serde_json` for JSON, `sha2` for SHA-256 (with the ARMv8 and x86 instructions), `socket2` to set socket buffer sizes, and `getrandom` for the random generator of the operating system, from which nonces and session identifiers come.

Add it from a checkout of this repository:

```toml
[dependencies]
ncp = { package = "sepahead-ncp-core", path = "../NCP/rust" }
serde_json = "1"
```

## An owner and a client

An owner runs an application's operations, and a client sends requests to the owner.
Both sides agree on a contract, a JSON document identified by the SHA-256 digest of its exact bytes (specification, section 11):

```json
{"ncp_contract": 1, "application": "counter", "version": "1", "operations": {"add": {}}, "streams": {}}
```

The owner serves one session on its standard input and output:

```rust
use ncp::{declined, AppError, Contract, Handler, Invalid, Owner, Reply, Request};
use serde_json::json;

struct Counter {
    total: i64,
}

impl Handler for Counter {
    fn validate(&mut self, request: &Request<'_>) -> Result<(), Invalid> {
        if !request.body["amount"].is_i64() {
            return Err(declined("amount must be an integer"));
        }
        Ok(())
    }

    fn execute(&mut self, request: &Request<'_>) -> Result<Reply, AppError> {
        self.total += request.body["amount"].as_i64().unwrap_or(0);
        Ok(json!({"total": self.total}).into())
    }
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let contract = Contract::from_bytes(std::fs::read("contract.json")?)?;
    let mut owner = Owner::new(contract, Counter { total: 0 });
    ncp::serve_stdio(&mut owner)?;
    Ok(())
}
```

The client starts the owner and calls it:

```rust
use ncp::{Client, Contract, Error};
use serde_json::json;
use std::process::Command;

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let contract = Contract::from_bytes(std::fs::read("contract.json")?)?;
    let mut client = Client::new(ncp::spawn(Command::new("./owner"))?, &contract);
    client.open()?;
    println!("{}", client.call("add", json!({"amount": 2}), &[])?.message["body"]); // {"total":2}
    println!("{}", client.call("add", json!({"amount": 3}), &[])?.message["body"]); // {"total":5}
    match client.call("add", json!({"amount": "three"}), &[]) {
        // It never runs, and the session goes on.
        Err(Error::Declined { code, .. }) => println!("{code}"), // body_invalid
        other => println!("unexpected: {other:?}"),
    }
    println!("{}", client.call("add", json!({"amount": 1}), &[])?.message["body"]); // {"total":6}
    client.close()?;
    Ok(())
}
```

`validate` must not change state: a declined request leaves the application unchanged.
To decline a valid request that current state does not permit, return `Err(ncp::conflict("world.busy", "busy"))`, and attach a reason to any decline with `.reason(...)`. A reason is a machine-readable name. List each operation's allowed reasons in its contract under `"ncp.reasons": ["world.busy"]`, and the owner returns no other application reason for that operation. Act on the code and `Error::reason()`, never on `detail` (which is for human readers).
`execute` runs each admitted request at most once, even when the client sends a request again after a lost response.
Dropping the channel returned by `spawn` terminates the child process.

## Outcomes

`Client::call` returns the decoded `ok` response or an `Error`. Each variant reports whether the request executed (specification, section 7.7, property 7), and `Error::executed()` exposes it uniformly:

| Error | Executed | Meaning |
| --- | --- | --- |
| `Error::Declined { code, .. }` | No, and never | The owner admitted the request and did not execute it. `code` is `body_invalid`, `conflict`, or `unknown_op`, and `Error::reason()` names the owner's reason for programs, if any. The session goes on. |
| `Error::Ended { code, executed, .. }` | `Yes`, `No`, or `Unknown` | The session is over. `code` is the owner's code, or a local one: `local.timeout`, `local.closed`, `local.protocol`, or `local.bad_frame`. `request` is the identity of the request that `executed` is about. |
| `Error::Rejected { code, .. }` | No | Only for `open`: the owner opened no session. |
| `Error::Usage(reason)` | No | The client refused the call before it sent anything, for example a call after the session ended, or a request larger than the session bound. |

A request is possibly executed (`Unknown`) only when the client cannot know: a time limit passed, the connection closed, the owner failed or forgot the session, or the owner lost the session and a delayed copy of `open` opened it again (rule 7.6.4).
At most one request of a session is possibly executed, and it is the last one.

A failed split call after a send retains the identity of that request. Abandonment is not a local refusal.
The owner retains a terminal response after a callback error. With unwinding enabled this includes a panic in the callback. It cannot retain one across an abort or process crash.

The client rules are also pure functions over a `ClientState` (`client::request`, `client::receive`, `client::time_out`, `client::closed`), and the owner rules one function over an `OwnerState` (`owner::step`), for drivers of your own.

## Arrays

Bulk numbers travel as typed attachments. Make an `Array`, put its reference in the body, and pass the array with the call:

```rust
let rates = ncp::Array::from_f64(&[1.5, 2.5, 4.0]);
let reply = client.call("set_rates", json!({"rates": rates.reference(0)}), &[rates])?;
```

The encoder checks that each array has exactly one reference with its own type and shape.
A received frame keeps its bytes once: `array_bytes(i)` returns a slice of the frame, and `array_f64(i)` and the other typed readers return the elements.

## Contracts and schemas

A contract can give each operation a `request` and a `result` schema, and each stream a `body` schema, in a closed subset of JSON Schema (specification, section 11.1).
The owner declines a request whose body does not match its schema with `body_invalid`, before it calls `validate`.
An owner can serve several contracts of one application, for example two versions during an upgrade: `Owner::with_contracts(vec![old, new], handler)`.

## Checked calls and shared simulations

- `ncp::calls::{CheckedOwner, CallStream}` adds [checked request and result types](https://github.com/sepahead/NCP/blob/main/docs/design/checked-calls.md), a bounded queue and an opening lease. The owner decides admission on its own monotonic clock. The ordinary exchange does not validate results automatically.
- `ncp::topology::Topology` [routes observations](https://github.com/sepahead/NCP/blob/main/python/examples/topology.md) between kernels and worlds. Register each mutable simulator once. Check every reply before advancing the next phase. A failed wave can leave work partially executed.
- The [iceoryx2 adapter](https://github.com/sepahead/NCP/blob/main/bindings/iceoryx2/README.md) is a separate source-only crate. It needs Rust 1.89 or later. Both endpoints must support the chosen route. There is no mid-session failover.

## Connections

| Connection | Owner side | Client side |
| --- | --- | --- |
| Pipes to a child process | `serve_stdio(&mut owner)` | `spawn(command)` |
| Socket pair to a child process (with timeouts) | `serve_stdio(&mut owner)` | `spawn_unix(command)` |
| Unix domain socket | `serve_unix(path, make_owner, limits)` | `connect_unix(path)` |
| TCP | `serve_tcp(address, false, make_owner, limits)` | `connect_tcp(address, false)` |
| Composable / in-process channels | `serve_channel(&mut owner, &mut ch)` | `MemoryChannel::pair()`, `TappedChannel`, `Box<dyn Channel>` |

A connection carries one session. `serve_unix` and `serve_tcp` call `make_owner()` for each connection, run each session in its own thread, and take `Limits` for session count, frame timeouts, and idle timeouts. `Server::stop` sends each session the shutdown response after the owner answers every request that it read.
TCP accepts only loopback addresses unless the second argument is `true`. Set `allow_remote = true` only on a trusted cluster network.
Between computers, or over a lossy network, use the optional [Zenoh binding](https://github.com/sepahead/NCP/blob/main/bindings/zenoh/README.md) (crate `sepahead-ncp-zenoh`) with mutual TLS and access control on untrusted networks.
`set_timeout(Some(limit))` on a socket channel sets a response time limit. If no response arrives in time, the session ends with `local.timeout` and `Executed::Unknown`. Pipes do not support timeouts, so start a child with `spawn_unix` when you need a timeout.
The socket binding sets 1 MiB socket buffers and `TCP_NODELAY`.
To call many sessions at once (homogeneous or heterogeneous via `Box<dyn Channel>`), use `ncp::call_all(&mut clients, op, bodies)` or `ncp::call_all_heterogeneous`.
It sends every request before reading the first response, so owners work in parallel without one thread per session, and returns each session's result in place.

The crate is tested on Linux and macOS. It also builds for Windows (without Unix domain socket functions), but Windows is not tested.

## Profiles, streams, and transcripts

`Rounds` and `RoundRecord` (`ncp::rounds`) implement revision 3 of the [rounds profile](https://github.com/sepahead/NCP/blob/main/spec/NCP-2-ROUNDS.md) in member order. Each successful reply includes the common record. A participant can still lose the reply.
Use `ncp::rounds::with_frames` when an input has attachments. The JSON-only callback declines these before reserving a member. A malformed record after `ok` is not evidence that the request never ran.
`ncp::rounds::receipts` supports [read-only reconciliation](https://github.com/sepahead/NCP/blob/main/docs/NCP-2-ROUND-RECEIPTS.md) under a separate contract and a trusted member assignment. Keep the original request ticket. Absence or eviction never shows that the step did not run.

`Lockstep` and `LockstepClient` implement revision 5 of the [lockstep profile](https://github.com/sepahead/NCP/blob/main/spec/NCP-2-LOCKSTEP.md). Each step names its target tick, and one opening at a time holds the ticks. After a lost session, a new session takes the ticks with `ncp.lockstep.take`, whose response can resolve some uncertain starts. A delayed copy of that step can no longer run, and a copy of an old `open` takes nothing.
Request the feature with `ncp::lockstep::parameters()`. `LockstepClient::recover` returns `Executed::Yes`, `No`, or `Unknown`, and continues in the new session in each case. Call `LockstepClient::take` to retake the ticks in the same session after a decline with reason `ncp.lockstep.holder`.
`clock()` is a monitor read, not a checkpoint. Use `try_checkpoint` to copy state and clock together between transitions. It returns `None` if busy.
Pass `Some(history)` to `Lockstep::restored` only if the checkpoint accounts for all starts, including failed or overlapping steps, and no later step started.
Otherwise pass `None`. A new history prevents a false negative. An exact tick and request match can still show a start. Use `lockstep.reader()` for a monitor that cannot take the ticks.
Make `Lockstep` the outermost handler of the owner. It reserves the clock from validating a take or step until execution finishes, so an outer handler that declines after validation leaves later takes and steps waiting. The application and clock share one lock, so while a step runs, other requests to the application wait.
`Publisher` numbers and chains stream messages under a unique stream identifier. `Subscriber` classifies each frame as accepted (with lost-message count), joined, repeat, conflict, broken chain, unknown contract, or bad frame.
`Tap` records every sent and received frame (`with_tap` or `TappedChannel`) in a hash-chained transcript, and `transcript::verify` checks digests, sequence numbers, acknowledgements, and chain integrity.
`transcript::verify_with_openings` also returns the individual opening evidence, in first-observation order within each session. A missing nonce marks a historical file, not an accepted live opening.
A tap submits the outgoing record before the frame. This is not a durable execution record or proof that the peer received a reply.

## Options

| Option | Default | Effect |
| --- | --- | --- |
| `Client::with_bound` | 1 MiB | The largest frame of the session, from 64 KiB to 64 MiB. The owner can lower it. |
| `Client::with_retries` | 3 | How often a lossy channel sends a request again. |
| `Owner::with_max_bound` | 1 MiB | The largest session bound that the owner accepts, from 64 KiB to 64 MiB. |
| `with_key` on `Owner`, `Client`, `Subscriber`, `Publisher` | none | Authenticates every frame with HMAC-SHA-256 and a key of at least 32 bytes (specification, section 13.2). |
| `without_digest_check` on `Owner`, `Client`, `Subscriber` | check on | Turns off the comparison of received digests. Use it only on pipes or a Unix domain socket with no other program between the two ends (specification, section 3, rule 5). |
| `with_observer` on `Owner`, `Client` | errors to standard error | Receives an `Event` for each step. `events::Silent` drops them. |

## Tests and examples

```sh
cargo test --release
```

The tests include the shared conformance vectors of `../conformance` and, when `python3` is available, a session with the Python owner.
The examples provide benchmark, model-checking, oracle, and conformance binaries: `echo_owner`, `bench_client`, `model_owner`, `conformance_owner`, `decode_corpus`, `lockstep_owner`, `oracle_probe`, and `rust_model_check`.
