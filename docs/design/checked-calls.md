# Checked calls with an owner deadline

Status: optional SDK experiment, application feature `sepahead.calls`, revision 1.
This is not a change to the [NCP 2 rules](../../spec/NCP-2.md).
It is not a release qualification or a hard real-time interface.

Use this mode for a bounded series of typed calls to one owner.
For example, a producer submits spike indices while a driver waits for a reply.
The queue holds local work. Only the driver sends requests.
If the next request needs the previous result, wait for that result before submitting it.
Use separate openings for independent owners. Protect a shared simulation kernel separately.

This is not a [publication stream](../../spec/NCP-2.md#8-streams).
A publication can reach many subscribers. A gap can reveal loss but cannot acknowledge a step.
Each checked call uses an ordinary exchange with one outstanding request and one kept response.

## Agreement before the first application request

Use a dedicated `CheckedOwner` handler for each opening.
Give the handler a synchronous callback, not a Lockstep or Rounds handler.
This mode does not compose their locks, membership or recovery rules.
It refuses mixed offers instead of silently ignoring another mode.

Both peers use the same contract bytes. The contract has at least one operation.
Every operation has `ncp.schema.request` and `ncp.schema.result`.
Each of those schemas specifies `type` or `ncp.array` at its root.
The [schema rules](../../spec/NCP-2.md#111-schemas) determine what they check.
For example, `type: object` alone does not require any named field and does not exclude an array attachment.
Use `ncp.array` to check the element type and shape. Specify units and channel order separately.
In Python, return plain JSON types or `ncp.Array`. Keep result buffers unchanged until the owner finishes encoding.
In Rust, return `Reply` with both the array references and the corresponding buffers.

This example shows the **entire** `features` object in each direction:

```json
{"sepahead.calls":{"rev":[1],"lease_ms":1000}}
```

```json
{"sepahead.calls":{"rev":1,"lease_ms":500}}
```

The offer lists revision 1 only. The grant selects that integer.
Both intervals are integers from 1 through 60000 milliseconds. Booleans and floating-point numbers are not integers.
The owner chooses the smaller of its limit and the requested interval.
A valid core `open` with an unsupported offer or untyped contract gives `refused` before an application callback.
The core rejects an offer with more than 32 features earlier, with `body_invalid`.
The client checks the grant, including its shape and upper bound, before sending any application request.
An accepted `open` without a usable grant gives `Unsupported` in Python or `OpenError::Unsupported` in Rust.
No automatic fallback occurs.
An unextended client and owner can still use their existing exchange without either adapter.

## Which clock decides?

The owner samples its monotonic clock when it issues the grant during `open`.
It stores only the session identifier, opening nonce, interval and local issue time for this grant.
The grant ends with the opening and does not survive a restart. The application callback never runs on `open`.
Repeating the same `open` in a live opening does not renew its grant.
A new opening has a new nonce and a different response chain.
Do not restore an old opening or move queued work to a new one.

The deadline is shared by all application calls in that opening. It is not a fresh interval for each call.
The owner uses `time.monotonic_ns()` in Python and `Instant` in Rust. No client timestamp crosses the link.
The condition is `0 <= owner_now - issued < granted_interval` in the same clock domain.
The interval includes time in the queue, transport, decoding and validation after issue.
The client cannot infer the remaining time from the grant.
This design requires a nondecreasing owner clock. Both adapters refuse a sample before issue.
They do not detect every fault in the clock. Suspend behavior depends on the operating system.

1. The core admits an in-order request to the exchange and checks its request schema.
2. The handler checks the opening and lease in `validate`. Expiry gives `declined/conflict` with no start.
3. Inside `execute`, the handler checks again immediately before it admits the application callback.
   Equality fails. Expiry here gives `ended/owner_failure`, not a late decline.
4. If the callback runs, the handler checks the result before returning it to the core.
   An invalid result or callback failure gives `ended/owner_failure`.

The final clock read is the application admission decision, not the time of the first instruction or physical effect.
Preemption can occur after that read. The callback can finish after expiry.
Do not use this check for a hard deadline, a later queue inside the callback, or actuator authority.
The body retains final actuator authority. Physical controls need separate safeguards.

## Flow control and termination

- Share only the producer handle `queue`. In Rust, clone the `Arc` returned by `queue()`.
  One driver calls `advance` and `close`. Python rejects overlapping driver calls. Rust requires exclusive access.
- Set `max_calls` from 1 through 65536 and `max_bytes` from 1 through 67108864.
  `usage` counts waiting **and** active tickets and their charged bytes.
- Each submission snapshots a local frame with the longest sequence, full-width placeholders and the actual operation, body and attachments.
  It includes the header, padding and digest. This frame never goes on the wire.
  The charge can reject a request near the frame bound that a shorter sequence would fit.
  It limits retained request bytes, not total memory, application data, temporary encoding space or transport buffers.
- The queue checks the request before it issues a local ticket. Do not mutate the input during submission.
  A shape error issues no ticket. `Full` also issues no ticket and never evicts another call.
  In Python, `Full` can mean another producer is encoding. Rust serializes producers during encoding.
- `advance` takes the oldest waiting ticket and runs one exchange. It returns `None` if the queue is empty at that instant.
  The core assigns the actual sequence and acknowledgment only at dispatch. The local ticket ordinal is not the sequence.
  The caller owns returned results. There is no accumulating result queue.
- `cancel` returns true only when it removes a waiting ticket. Dispatch removes the ticket before sending.
  A false return gives no execution verdict. No remote cancellation message exists.
- `seal` stops new submissions. To drain, seal and call `advance` until it returns `None`.
  `close` cancels the waiting suffix and closes the exchange. Inspect `queue.unsent` in Python or `queue().unsent()` in Rust.
  Close explicitly. Do not rely on finalizers for transport cleanup.

| Observation | Verdict for the active ticket | Driver action |
| --- | --- | --- |
| Checked `ok` | Yes | Return the result and release credit. |
| `declined` | No | Release credit. The next ticket can run. |
| Accepted `ok` with an invalid result | Yes | Report `ResultMismatch` with the original result. Stop. |
| `ended/result_too_large` | Yes | Stop. No usable result exists. |
| `ended/owner_failure`, lost session or final timeout | Unknown | Stop. Do not resubmit automatically. |
| Other terminal exchange error | The [core verdict](../../spec/NCP-2.md#75-codes) | Stop. |

On a terminal outcome, the driver seals the queue and records the waiting tickets as unsent.
The active ticket is **not** in that list. A cleanup failure does not change its verdict.
A retry on a lossy binding uses the exact pending request in the same opening.
While the owner keeps the response, it returns those bytes for a duplicate, even after the deadline.
It does not check the clock again. The next admission replaces that response. An older request then gets `seq_stale`.
Loss of the opening discards the response. The lease alone does not reclaim an idle session or close a shared transport.
Use the binding's lifetime and resource controls. A timeout can follow a start. A new request can repeat the logical action.

## Example

From the repository root, use `PYTHONPATH=python` to run this example against the local SDK.
It sends three little-endian unsigned 32-bit spike indices, including zero and the largest value.
Both threads use the same [test contract](../../python/tests/calls-contract.json).
The in-memory channel exercises the exchange without a network or a simulator.

```python
import struct
from threading import Thread

import ncp
from ncp.calls import CallStream, CheckedOwner

contract = ncp.Contract.load("python/tests/calls-contract.json")
owner = ncp.Owner(contract, CheckedOwner(lambda request: request.body, max_lease_ms=1000))
channel, peer = ncp.channel_pair(capacity=1)
worker = Thread(target=ncp.serve_channel, args=(owner, peer))
worker.start()
try:
    with CallStream(channel, contract, lease_ms=1000, max_calls=2, max_bytes=4096) as calls:
        spikes = ncp.Array("u32", [3], struct.pack("<III", 17, 0, 0xffffffff))
        ticket = calls.queue.submit("echo", spikes)
        calls.queue.seal()
        done = calls.advance()
        if done is None or done.ticket is not ticket:
            raise RuntimeError("missing completion")
        if done.error is not None:
            print(done.executed, calls.queue.unsent)
            raise done.error
        print(done.result.body.tolist())
finally:
    channel.close()
    worker.join()
```

Rust uses `CallStream::open(channel, &contract, limits)` or `open_with` for additional options.
Pass the references and attachment buffers together. Check `executed()` before propagating an error.

```rust
use ncp::calls::{CallStream, CheckedOwner, Limits};
use ncp::{Array, Contract, Owner, Reply};

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let contract = Contract::load("python/tests/calls-contract.json")?;
    let handler = CheckedOwner::new(|request| Ok(Reply {
        body: request.body.clone(),
        arrays: request.owned_arrays(),
    }), 1000)?;
    let mut owner = Owner::new(contract.clone(), handler);
    let (channel, mut peer) = ncp::channel_pair(1);
    let worker = std::thread::spawn(move || ncp::serve_channel(&mut owner, &mut peer, None));
    let limits = Limits { lease_ms: 1000, max_calls: 2, max_bytes: 4096 };
    let mut calls = CallStream::open(channel, &contract, limits)?;
    let spikes = Array::from_u32(&[17, 0, u32::MAX]);
    let ticket = calls.queue().submit("echo", spikes.reference(0), &[spikes])?;
    calls.queue().seal();
    let done = calls.advance().ok_or("missing completion")?;
    if done.ticket != ticket {
        return Err("wrong ticket".into());
    }
    if done.result.is_err() {
        eprintln!("{:?}, unsent: {:?}", done.executed(), calls.queue().unsent());
    }
    println!("{:?}", done.result?.array_u32(0));
    calls.close()?;
    worker.join().map_err(|_| "owner thread failed")??;
    Ok(())
}
```

## Alternatives and evidence limits

| Design | What it adds | What it does not establish |
| --- | --- | --- |
| Generated SDK types | Field names and some errors at build time | A peer can still return an invalid result. The owner still needs an admission check. |
| Existing contracts plus these adapters | Runtime checks at both peers, bounded local work and a negotiated opening deadline | No independent in-flight calls, remote cancellation, or per-call renewal. Snapshotting and schema checks cost work. |
| A new wire revision | Could carry independent deadlines, cancellation races and multiple sequence windows | Would need new acknowledgment, replay, retention, restart, compatibility and evidence rules. |

The existing exchange is sufficient for the second design. It needs no extra round trip per call.
A transcript can show the offered and granted intervals, opening chain, schemas with the supplied contract, and observed outcomes.
It cannot show the private clock samples, unsent tickets or completion of a physical action.
The base transcript verifier does not check the application feature.

Run these focused checks from the repository root with Python 3.11 or later:

```sh
python3 -I -S -B python/tests/test_calls.py
python3 -O -I -S -B python/tests/test_calls.py
cargo test --locked --manifest-path rust/Cargo.toml --lib calls::
cargo test --locked --manifest-path rust/Cargo.toml --test calls
```

The [Python tests](../../python/tests/test_calls.py) and [Rust tests](../../rust/tests/calls.rs) include rejection and loss cases.
The Rust tests also run both SDK directions over pipes. The private clock tests use scripted observations, not measured deadlines.
These are reference implementation checks. They do not establish independent interoperability, speed, or correspondence with a formal model.
