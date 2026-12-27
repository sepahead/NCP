# Recovering a lost round result in a running simulation

A lost reply does not justify another step. If the owner still has the result, a new opening can read it without applying the command again.
**If evidence is missing, stop or reconcile against application records. Never infer that the command did not run.**

This is an optional application contract in the [Python](../python/ncp/receipts.py) and [Rust](../rust/src/rounds/receipts.rs) SDKs.
It uses [Rounds revision 3](../spec/NCP-2-ROUNDS.md) and ordinary [NCP exchanges](../spec/NCP-2.md#7-exchange).
It does not change revision 3, add a reserved operation, or give conventional Rounds sessions a receipt store.

## When to use it

Suppose a simulation produces motor observations for two networks in one batch.
Network A gets its result. Network B loses its reply. A's round record can name B's input, but it does not contain B's output.
A monitor's `closed` counter is weaker still: it can advance before the callback returns.

With this contract, B can ask about its exact prior request. The query does not bind a member, consume a result or invoke the simulation.
A journal entry is evidence of a successful batch return in this owner process.
It does not prove durable completion, the original client's receipt of a reply, or the effect of a physical command.
The application controls output release. Use an application checkpoint or a durable effects log if a crash must preserve more evidence.

## Configure the owner

1. Use a **different contract**. The [example](../rust/examples/round_receipts.json) declares a typed `step` and the application operation `reconcile`.
   Its operation description contains `"round_receipts":{"version":1,"step":"step"}`. Replace the second `step` with the actual round operation when using another name.
2. Configure one coordinator before serving. In Python pass `receipts=ncp.receipts.Policy(window=2, result_bytes=131072)` to `ncp.Rounds`.
   In Rust call `world.with_receipts(receipts::Policy::new(2, 131072)?)?` with `use ncp::rounds::receipts`.
   For typed inputs, use ordinary Python array values or Rust `rounds::with_frames`.
3. For each connection, obtain the authorized roster member independently. Create its owner with `world.owner_for(member)` in Python or `world.owner_for(member)?` in Rust.
   Use a dedicated, access-controlled channel or a verified mapping from peer to member. Never take this name from the request, session identifier or `run`.
   A shared key alone does not identify a member. The loopback example assigns all connections to one member. It is not a multi-user access policy.

Both SDKs refuse unassigned members. The unrestricted `owner()` factory is a configuration error in receipt mode.
Use one coordinator for all members of the same world, not one per socket.

### Limits

Let M be the roster size, K the window and B the byte allowance per member result.
The journal keeps at most K successful batches. One additional batch is budgeted for preparation before publication.
The SDKs check all of these limits before service:

- K is an integer from 1 through 1,024. B is a nonnegative integer.
- `(K + 1) × M` is at most 65,536 result slots.
- `(K + 1) × M × B` is at most 67,108,864 encoded bytes.

B counts the owner's private encoding of `{"body": result}`, including the round record, attachments, padding and frame overhead.
Zero retains only identities. A result that exceeds B or the JSON limit yields `retained: false`. Never assume another implementation would produce the same encoded length.
The byte limit is for cached result data, not total process memory. Member names, IDs, pending slots, application buffers, encoding work and in-flight exchanges cost additional memory.

## Client procedure

Ask for both features with `receipts.features("b")` in Python or `receipts::features("b")` in Rust. Open the client normally.
The helper checks both grants before sending a command. Capture the returned ticket before waiting for the reply.

```python
from ncp import RoundRecord, receipts

pending, ticket = receipts.start(client, "b", "step", k, {"cmd": command})
# Preserve ticket independently if this client process may disappear.
reply = client.finish(pending)
record = RoundRecord.of(reply, "b", expected_round=k)
```

If the reply is lost, do not send this command again. Open another client on a channel authorized for B, with the same contract and feature request.
If no exact ticket survived, this mechanism cannot reconstruct it from the body.

```python
receipt = receipts.lookup(new_client, ticket, include_result=True)
if receipt.status == "committed" and receipt.result is not None:
    # The SDK checked the record against the prior member, round and request.
    # Check the application schema and domain rules before using the result.
    mismatch = new_client.contract.check_result("step", receipt.result)
```

The [Rust example](../rust/examples/round_receipts.rs) uses `receipts::start`, `Client::finish` and `receipts::lookup` with typed `u32[1]` values.
Neither helper retries the command or releases outputs. Any retry by the exchange itself concerns only the same request in the same opening.

| Observation | Meaning | Action |
| --- | --- | --- |
| `pending` | The owner reserved this request, is adding it or is applying the batch. | Wait or make a new read-only query. Do not send another step. |
| `committed`, retained | The owner published the successful batch and still had the result at lookup time. | Ask for the result if needed. Check the application data and decide whether to release it. |
| `committed`, not retained | The owner published the successful batch without caching this result. | Reconcile outputs separately. Reapplying the step can duplicate effects. |
| `unknown` | No matching entry. A different history, an evicted batch, a failed application and an unseen command can look the same. | Do not infer non-execution. Seek independent evidence or stop. |
| Query failure | The query produced no usable observation. | The query's verdict concerns the query, not the step. Preserve the original uncertainty. |

A status-only query is the default. A requested result can exceed the new opening's bound even if it fits B.
`result_too_large` then describes the query. A separate authorized opening can still request status or use a larger bound.
A replay of an identical lookup can return the original observation, including `pending`. Use a fresh query for a later observation.

## Application messages and checks

These names belong to the dedicated contract, not the `ncp.` namespace.

| Message | Fields |
| --- | --- |
| Requested features | `ncp.rounds: {"rev":[3]}` and `round.receipts: {"version":1,"member":"b"}` |
| Granted features | The ordinary Rounds report and `round.receipts: {"version":1,"member":"b","step":"step","window":2,"result_bytes":131072}` |
| `reconcile` request | Exactly `history`, `member`, `round`, `request`, `include_result` |
| `unknown` response | Exactly `status`, current owner `history`, channel `member` |
| `pending` response | Those fields plus the reserved `round` and original `request` identity |
| `committed` response | Those fields, `round`, original `request`, Boolean `retained`, and `result` only when requested and retained |

The ticket combines the original contract identity, history, pinned member, positive round number and exact command frame identity.
`history` is 32 lowercase hexadecimal characters. `request` is 64 lowercase hexadecimal characters. `include_result` is Boolean.
The command's proposed member and the query member both have to match the owner-assigned member.
The contract check precedes feature negotiation. A receipt owner rejects an incompatible `open` with `contract_mismatch` or `refused`.
A legacy peer can omit the feature. The new helpers do not fall back to an unprotected call.
A wrong member or malformed query is declined before the simulation callback. A well-formed but unmatched key returns `unknown`.

The outer response identifies the **lookup**. Inside the body, positive evidence names the original request from the owner's reservation or journal.
The helper compares the current grant, ticket and returned fields. It checks the member's row in a recovered `ncp.round_record` against the original request, not the query.
A malformed response is a protocol error, not a negative verdict on the step. Stop using that session.
An independent transcript verifier still accounts for each exchange separately. A later receipt does not fill a missing response in the original recording.

## Publication and failure

The coordinator marks the request pending at reservation. At closure it keeps that association while the application runs.
After all results pass the application result schema and the coordinator prepares the snapshots, it publishes the complete batch under one lock, before waking participants.
A retained snapshot contains independent bytes. A later change to an application buffer or a returned lookup does not alter the journal.
A failed callback or interrupted reservation publishes no entry. The history stops; earlier retained results remain readable.
Only success advances the journal window. Lookup, duplicate delivery, member release and transport cleanup never erase entries.
A new coordinator draws a new history and starts with no receipts.

The unchanged deadline and exclusion rules still apply. An authorized new opening can read before the old socket closes.
It cannot take a still-bound member, reverse exclusion or restart a failed batch. A client timeout is not cancellation.
The mechanism trades bounded copying and memory for a recovery opportunity. It cannot infer an arbitrary earlier state from a request ID.

## Reproduce the comparison

From the repository root:

```sh
cargo build --manifest-path rust/Cargo.toml --locked --example round_receipts
python3 -I python/tests/test_round_receipts.py --projection rust/target/debug/examples/round_receipts
```

The [Python driver](../python/tests/test_round_receipts.py) runs both language directions with local TCP. Standard input and output only control the test barriers.
For one member and K = 1, it pauses the first callback, reads `pending` and discards the first response.
The 70,000-character padding exceeds the original 65,536-byte bound. Another opening reads the typed result and checks its record.
The second successful batch evicts the first. The third fails and leaves the second receipt intact. A fresh owner reports `unknown` for the second ticket.
The driver emits both observation sequences as JSON. The controlled third failure also emits an expected application error on standard error.
The [Rust tests](../rust/tests/round_receipts.rs) and Python tests share [negative controls and budget cases](../rust/tests/data/round_receipts.json).
This local comparison does not establish independent interoperability, storage durability or multi-host qualification.
