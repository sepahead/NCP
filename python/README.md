# NCP 2 for Python

The reference SDK of [NCP 2](https://github.com/sepahead/NCP/blob/main/spec/NCP-2.md): at-most-once exchanges with a truthful outcome, and hash-chained streams, between independent programs.
It uses only the Python standard library.

- Distribution name: `sepahead-ncp`. Import name: `ncp`.
- Python 3.11 or later. NumPy is optional: the SDK sends NumPy arrays as typed attachments when NumPy is installed.
- Version `2.0.0rc8`: the release candidate of revision 8 of the specification. `ncp.IMPLEMENTATION` names it in every `open` response and transcript header.

Install it from a checkout of this repository:

```sh
pip install ./python
```

## An owner and a client

An owner runs an application's operations, and a client sends requests to the owner.
Both sides agree on a contract, a JSON document identified by the SHA-256 digest of its exact bytes (specification, section 11):

```json
{"ncp_contract": 1, "application": "counter", "version": "1", "operations": {"add": {}}, "streams": {}}
```

The owner, `owner.py`, serves one session on its standard input and output:

```python
import ncp

contract = ncp.Contract.load("contract.json")


class Counter:
    def __init__(self):
        self.total = 0

    def validate(self, request):
        if type(request.body.get("amount")) is not int:
            raise ncp.Declined("amount must be an integer")

    def execute(self, request):
        self.total += request.body["amount"]
        return {"total": self.total}


ncp.serve_stdio(ncp.Owner(contract, Counter()))
```

The client, `client.py`, starts the owner and calls it:

```python
import sys

import ncp

contract = ncp.Contract.load("contract.json")
with ncp.Client(ncp.spawn([sys.executable, "owner.py"]), contract) as client:
    print(client.call("add", {"amount": 2}).body)  # {'total': 2}
    print(client.call("add", {"amount": 3}).body)  # {'total': 5}
    try:
        client.call("add", {"amount": "three"})
    except ncp.Declined as declined:
        print(declined.code)  # body_invalid: it never runs, and the session goes on
    print(client.call("add", {"amount": 1}).body)  # {'total': 6}
```

`validate` must not change state: a declined request leaves the application unchanged.
To decline a valid request that current state does not permit, raise `ncp.Declined("busy", code="conflict", reason="world.busy")`. A reason is a machine-readable name. List each operation's allowed reasons in its contract under `"ncp.reasons": ["world.busy"]`, and the owner returns no other application reason for that operation. Act on `code` and `reason`, never on `detail` (which is for human readers).
`execute` starts at most once for each exact positive-sequence request under the [exchange assumptions](https://github.com/sepahead/NCP/blob/main/spec/NCP-2.md#77-properties).
The owner serializes its transition. A terminal result is kept for duplicates. If the owner cannot retain a reply it retires the opening.
Use one `Owner` per opening. Synchronize access to every shared mutable kernel separately. Do not call back into the same owner from a handler.
The `with` block opens and closes the session. Closing the channel returned by `spawn` terminates the child process.

## Outcomes

`Client.call` returns a `Result` with `body`, `arrays`, and `identity`, or raises one of these exceptions. Each one says whether the request executed (specification, section 7.7, property 7):

| Exception | Executed | Meaning |
| --- | --- | --- |
| `ncp.Declined` | No, and never | The owner admitted the request and did not execute it. `code` is `body_invalid`, `conflict`, or `unknown_op`, and `reason` names the owner's reason for programs, or is None. The session goes on. |
| `ncp.Ended` | `executed`: `YES`, `NO`, or `UNKNOWN` | The session is over. `code` is the owner's code, or a local one: `local.timeout`, `local.closed`, `local.protocol`, or `local.bad_frame`. `request` is the identity of the request that `executed` is about. |
| `ncp.Rejected` | No | Only for `open`: the owner opened no session. `code` says why, for example `refused`. |
| `ncp.UsageError` | No | The client refused the call before it sent anything, for example a call after the session ended, or a request larger than the session bound. |

A request is possibly executed (`UNKNOWN`) only when the client cannot know: a time limit passed, the connection closed, the owner failed or forgot the session, or the owner lost the session and a delayed copy of `open` opened it again (rule 7.6.4).
At most one request of a session is possibly executed, and it is the last one.
For a split call, retain the token from `start`. Closing before `finish` cannot undo a send. An abandoned call keeps its request identity and has an unknown outcome.
A successful result is evidence of execution, not a durable commitment or permission to apply another action.

## Arrays

Bulk numbers travel as typed attachments, not as JSON numbers.
Put an `ncp.Array` or a NumPy array anywhere in a body:

```python
rates = ncp.Array("f64", [3], struct.pack("<3d", 1.5, 2.5, 4.0))
result = client.call("set_rates", {"rates": rates})
```

A received array is an `ncp.Array` whose `data` is a view of the frame, without a copy.
A noncontiguous input is packed once in logical C order. Do not mutate a borrowed buffer during use.
An empty array can have a nonempty shape, such as `[3, 0]`.
`tolist()` gives a list, and `to_numpy()` a NumPy array.
The types are `u8`, `i8`, `u16`, `i16`, `u32`, `i32`, `u64`, `i64`, `f32`, and `f64`, little-endian.

## Contracts and schemas

A contract can give each operation a `request` and a `result` schema, and each stream a `body` schema, in a closed subset of JSON Schema (specification, section 11.1).
The owner declines a request whose body does not match its schema with `body_invalid`, before it calls `validate`.
`python -m ncp id contract.json` checks a contract and prints its identity.
An owner can serve several contracts of one application, for example two versions during an upgrade: `ncp.Owner([old, new], handler)`.

## Checked calls and shared simulations

- `from ncp.calls import CallStream, CheckedOwner` selects the optional [typed call mode](https://github.com/sepahead/NCP/blob/main/docs/design/checked-calls.md). Both ends must agree. Base exchanges check request schemas but do not impose result checks on clients. The driver checks each reply and bounds queued and active work by count and bytes. Its owner-issued lease bounds an admission decision, not completion.
- `from ncp.topology import Owner, Port, Route, Topology` selects the [local scheduler](https://github.com/sepahead/NCP/blob/main/python/examples/topology.md). This `Owner` is a scheduling registration, not the exchange handler `ncp.Owner`. Combine all routes for one mutable kernel or world before registering it.
- Use the optional [local shared-memory adapter](https://github.com/sepahead/NCP/blob/main/bindings/iceoryx2/README.md) for a trusted Python client and a Rust owner. Select a transport before `open`. Do not switch it to recover an outstanding call.

## Connections

| Connection | Owner side | Client side |
| --- | --- | --- |
| Pipes to a child process | `serve_stdio(owner)` | `spawn(argv)` |
| Unix domain socket | `UnixServer(make_owner, path).start()` | `connect_unix(path)` |
| TCP | `TcpServer(make_owner, host, port).start()` | `connect_tcp(host, port)` |
| Composable / in-process channels | `serve_channel(owner, ch)` | `MemoryChannel.pair()`, `TappedChannel(ch, tap)` |

A connection carries one session. `UnixServer` and `TcpServer` call `make_owner()` for each connection, run each session in its own thread, and accept `ncp.Limits` for session count, frame timeouts, and idle timeouts.
`stop()` sends each session the shutdown response after the owner answers every request that it read.
TCP accepts only loopback addresses unless you pass `allow_remote=True`. Between computers, use TLS with certificates on both sides (`tls=ncp.TlsConfig(ca, cert, key, server_name=...)`, where a client requires `server_name`), or use the optional [Zenoh binding](https://github.com/sepahead/NCP/blob/main/bindings/zenoh/README.md) (`ncp_zenoh`) with mutual TLS and access control.
Place each Unix domain socket in a directory accessible only to authorized users. The servers create sockets with mode `0600`.

To call many sessions at once, such as one per agent or subsystem, call `ncp.call_all(clients, op, bodies)` (or pass per-client operations for heterogeneous targets).
`call_all` sends every request before reading the first response, so owners work in parallel without one thread per session.
It returns a result or exception in each client's position. One failed session does not stop the others.

## Profiles

For many agents that share one owner, such as robots in one simulated world, `ncp.Rounds` implements the [rounds profile](https://github.com/sepahead/NCP/blob/main/spec/NCP-2-ROUNDS.md).
Each agent has its own session. The owner applies one request of each agent per round, in the fixed order of the members, and every agent receives the same record of the requests that the round applied:

```python
def step(round_number, inputs):  # inputs: (agent, body) in member order
    return {agent: {"seen": len(inputs)} for agent, body in inputs}

rounds = ncp.Rounds(contract, "act", ["drone-1", "drone-2"], step, deadline=1.0)
server = ncp.UnixServer(rounds.owner, "/run/world/world.sock").start()

# in each agent: ask for revision 3 of the profile, then k = 1, 2, 3, ...
client = ncp.Client(ncp.connect_unix("/run/world/world.sock"), contract,
                    features={ncp.rounds.FEATURE: ncp.rounds.PARAMETERS})
result = client.call("act", {"ncp.round": {"agent": "drone-1", "round": k}, "thrust": 0.4})
record = ncp.RoundRecord.of(result, "drone-1")  # checks that the round applied this request
```

Use `ncp.rounds.RequestStep(callback)` when the application needs the original request identities and typed inputs as well as the member names. Each valid receipt refers to its own opening and batch. A missed member is excluded from later rounds in revision 3.
For a [separate receipt contract](https://github.com/sepahead/NCP/blob/main/docs/NCP-2-ROUND-RECEIPTS.md), import `ncp.receipts` and pin the member on the owner side with `owner_for`. A query does not repeat the step. Evidence is bounded and does not survive an owner restart.

For one simulation that steps through ticks, `ncp.Lockstep` and `ncp.LockstepClient` implement revision 5 of the [lockstep profile](https://github.com/sepahead/NCP/blob/main/spec/NCP-2-LOCKSTEP.md). Each step names its target tick, and one opening at a time holds the ticks. After a lost session, a new session takes the ticks with `ncp.lockstep.take`, whose response can resolve some uncertain starts. A delayed copy of that step can no longer run, and a copy of an old `open` takes nothing.
Open the client with `features={ncp.lockstep.FEATURE: ncp.lockstep.PARAMETERS}`. `LockstepClient.recover` returns `Executed.YES`, `NO`, or `UNKNOWN`, and continues in the new session in each case. Call `LockstepClient.take()` to take the ticks again in the same session after a decline with reason `ncp.lockstep.holder`.
`clock()` is a monitor read. `try_checkpoint(copy_state)` returns a clock and a matching snapshot only between transitions. It returns `None` when busy.
On restore, supply the matching tick, state digest and last request identity. Reuse `history=` only when the saved prefix accounts for **every** start, including failed and in-flight work, and there was no later start. Otherwise draw a new history. The new history prevents a false negative. Even then an exact tick and request match can show a start.
Serve read-only monitors with `lockstep.reader()`. They cannot take the ticks.
Make `Lockstep` the outermost handler of the owner. It holds a lock from validating a take or step until execution finishes, so an outer handler that declines after validation leaves later takes and steps waiting. Other operations and the application's `open` run without that lock.

## Streams

A stream sends messages without responses, for example sensor values. Each message names the previous one, so a subscriber detects lost, repeated, and changed messages:

```python
publisher = ncp.Publisher("camera/left", contract.identity, send)  # a unique stream identifier
publisher.publish({"exposure_ms": 8})

subscriber = ncp.Subscriber({contract.identity})
delivery = subscriber.receive(frame)  # delivery.status: accepted, joined, repeat, broken_chain, ...
```

## Transcripts

A transcript records every frame that a program sends and receives, with a hash chain over the records. A verifier checks the digests, the sequence numbers, the acknowledgements, and the chain:

```python
tap = ncp.Tap("run-17.ncpt", recorder="host")
with ncp.Client(ncp.spawn(argv, tap=tap), contract) as client:
    ...
tap.close()
report = ncp.verify_transcript("run-17.ncpt")  # report.ok, report.sessions, report.problems
```

`python -m ncp verify run-17.ncpt` does the same from the command line, and `python -m ncp inspect` prints a transcript.
Use `ncp.transcript.verify_with_openings(path)` or `python -m ncp verify --json FILE` for per-opening evidence.
The owner has a closure obligation for each observed opening; a client follows only its selected chain.
A tap gives an outgoing record to the operating system before sending. This is not a durable start log or proof of peer delivery.
`Tap(path, buffered=True)` collects records in a buffer of 1 MiB instead: one system call fewer for each frame, but a crash loses the records in the buffer.
With `key=`, the chain is an HMAC, and only a holder of the key can verify or extend it.

## Security

NCP checks the integrity of every frame with its SHA-256 digest. A digest is not an authentication code.
To authenticate every frame, give both sides the same key of at least 32 bytes: `ncp.Owner(contract, handler, key=key)` and `ncp.Client(channel, contract, key=key)` (specification, section 13.2).
On networks that are not trusted, also use TLS with certificates on both sides.

## Options

| Option | Default | Effect |
| --- | --- | --- |
| `Client(bound=...)` | 1 MiB | The largest frame of the session, from 64 KiB to 64 MiB. The owner can lower it. |
| `Client(timeout=..., retries=...)` | none, 3 | The time limit for a response, in seconds, and how often a lossy channel sends a request again. |
| `Owner(max_bound=...)` | 1 MiB | The largest session bound that the owner accepts. |
| `check_digests=False` | on | Turns off the comparison of received digests. Use it only on pipes or a Unix domain socket with no other program between the two ends (specification, section 3, rule 5). |
| `observer=` | log errors | Receives an `ncp.Event` for each step of a client, an owner, or a server. The default logs failures of the application on the logger `ncp`. |

## Tests

```sh
python3 tests/test_ncp.py
python3 tests/test_rounds.py
python3 tests/test_conformance.py
python -m ncp conformance --decoder PROGRAM --owner PROGRAM   # another implementation
```

`NCP_RUST_EXAMPLES=<directory of the Rust examples>` also runs a session with the Rust owner.
The external owner interface cannot stop an owner during a call sequence.
With the supplied vectors it runs nine of ten scenarios. The command returns 3 for this partial check.
It returns 1 for a comparison failure. Run `python -m ncp conformance` for all Python cases.
The native Rust test `owner_scenarios` checks all ten scenarios, including the stop.
Use `--vectors` only for a named alternative input. It cannot certify the package copy.
The SDK is tested on Linux and macOS. Windows lacks Unix domain sockets in Python, and a pipe receive timeout fails there because `select` accepts only sockets. Pipes without timeouts and TCP are not tested on Windows.
