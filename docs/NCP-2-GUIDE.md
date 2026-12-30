# NCP 2 in plain words

**A timeout is not a refusal.** Suppose a neural simulation advances 20 ms and the reply gets lost.
A new call could advance the same network another 20 ms. The controller would use the wrong interval for its next decision.

NCP 2 is a release candidate. The [specification](../spec/NCP-2.md) defines the rules. The [release record](release/NCP-2.0.0.md) lists the open checks.

## What NCP is for

A **client** asks an **owner** to perform an operation. A NEST owner can advance a neural circuit.
A separate CREBAIN owner can advance a simulated body. The application contract defines the data, units and effects of each operation.

Under the [exchange assumptions](../spec/NCP-2.md#77-properties), the owner starts each wire request numbered above zero **at most once**.
The client can receive a verdict about that request, not about another request for the same action.
Execution means the operation started. It does not establish completion, persistence or delivery of the result to another program.
If the client crashes, it may leave no verdict.

Give each mutable simulation one writer. Keep the client under one driver until it has checked and published the result.
Use independent sessions for independent simulations. The [module map](NCP-2-MODULES.md) shows how two worlds can use one observation.

## One step at a time

<a href="diagrams/ncp2-call-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/ncp2-call-dark.svg">
  <img src="diagrams/ncp2-call-light.svg" alt="A client and an owner exchange four requests and four responses: open, two steps, and close. Each request after open carries the identity of the last response as its receipt. Side notes explain the open, the receipt, a lost response, and the hash chain. A note at the bottom says that after a failure at most one call of the session is uncertain.">
</picture>
</a>

A **session** is one conversation between one client and one owner.

1. Send `open` with the application name, contract identity, requested frame limit and required features.
2. Check the returned contract, limit and features before sending work. Stop if an essential feature is missing.
3. Send one request. Wait for its reply before sending the next new request.
4. Check the result against the contract and the expected state of the simulation.
5. On a normal exit, send `close` and check its answer.

Each accepted `open` has a fresh **nonce**. It distinguishes openings even if a delayed copy uses the same session identifier.
Each new request after `open` names the last accepted response in `ack`.
The owner can then release that reply. The acknowledgment needs no extra round trip.

A frame's **identity** is the 32-byte digest written as 64 lowercase hexadecimal characters.
It covers the bytes before the digest, including padding. The default is SHA-256. Authenticated mode uses HMAC-SHA-256 with a shared key.

Both endpoints must follow the rules. The guarantees require:

- detection of changed frames, or a binding that delivers unchanged bytes,
- authenticated frames or a link limited to the two endpoints,
- distinct digests for distinct frames in these runs,
- a different nonce for every opening, including after a restart.

A plain digest does not identify a sender. An unchecked local receiver relies on its link for integrity.
Each admitted request after `open` names its preceding reply. Each reply to an admission names its request.
The last such reply identifies that chain, not every arrival, rejection or retry.

## What a response tells the client

The table concerns a **step**. First check that the response belongs to this request.

| Response | Did this step start? | Next action |
| --- | --- | --- |
| `ok` | Yes. The reply contains a result. | Check the result before using it. |
| `declined` | No. The owner admitted the request but will never execute it. | Correct the cause. Use the next number for a new request. |
| `rejected` | Unknown. The owner refused this frame. An earlier copy could have run. | End the session. Reconcile the state. |
| `ended` with `result_too_large` | Yes. The result exceeded a size limit. | End the session. Do not repeat the step to fetch the result. |
| `ended` with a valid `shutdown` or `bad_frame` for this request | No. See the binding rule below. | End the session. |
| Other `ended`, final timeout or lost connection | Unknown. | Stop. Reconcile the state before another action. |

A rejected `open` is different. The client has not opened a session. Use a fresh identifier for a corrected `open`.
A delayed copy of `open` can create another opening. It must not cause an irreversible application action.

For a decline, use the code and any known `ncp.reason`, not the human text in `detail`.
At most one request per session can have an unknown verdict. It is the last request.

**An unusable result does not reverse a start.** For example, a population count can have the correct type but refer to the wrong interval.
Stop that loop. Do not use the old clock or replace the missing observation with zero.

<a href="diagrams/ncp2-verdicts-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/ncp2-verdicts-dark.svg">
  <img src="diagrams/ncp2-verdicts-light.svg" alt="Three columns sort every NCP 2 answer by what the client may conclude. Executed: ok and result_too_large. Not executed: the declined codes, shutdown, bad_frame, and a rejected open. Possibly executed: every other rejection, owner_failure, session_expired, a code that the client does not know, and the four local events.">
</picture>
</a>

## When something goes wrong

| Failure or repetition | Rule |
| --- | --- |
| Lost reply on a retrying link | Resend only the same bytes within the retry budget, on the same live opening. |
| Duplicate of the last admitted request | While the owner holds the reply, it returns those bytes. It does not call the application again. |
| Duplicate during execution | The owner must finish retaining the reply or discard the opening before it can admit more work. |
| Older request after a later admission | `seq_stale` rejects the copy, not the original operation. |
| Validation or execution failed | `owner_failure` cannot tell the client which phase failed. A crash may leave no reply. |
| Owner lost the opening | An otherwise valid step can get `session_expired` within the 64 KiB opening limit. Larger frames can be dropped or end the connection. |
| Damaged reply | The receiver may discard it after the owner has already started the step. |

A byte stream can carry a `bad_frame` or `shutdown` notice that names no request.
It rules out a start only if the protocol, session and previous reply bind it to this pending request.
Otherwise the client must keep the outcome unknown. Zenoh ignores notices without a request name.
See [rule 7.6.2](../spec/NCP-2.md#76-client-rules).

<a href="diagrams/ncp2-outcomes-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/ncp2-outcomes-dark.svg">
  <img src="diagrams/ncp2-outcomes-light.svg" alt="Four cards for the outcomes ok, declined, rejected, and ended, and eight cards for the events that can happen to a call, such as a damaged, lost, repeated, or late message, an owner failure, and a broken connection, each with what the client learns. A note says that at most one call of a session is possibly executed, and it is the last one.">
</picture>
</a>

The owner applies [section 7.3](../spec/NCP-2.md#73-owner-rules) in order and stops at the first applicable exit.
For example, it checks for an exact duplicate before checking whether the session ended.
It can therefore replay a retained `close` reply without reopening the session.

<a href="diagrams/ncp2-ladder-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/ncp2-ladder-dark.svg">
  <img src="diagrams/ncp2-ladder-light.svg" alt="Thirteen rules in section 7.3. Take the first applicable exit. If none applies the owner admits the request, releases its previous reply and keeps the new reply until the next admission or loss of the opening.">
</picture>
</a>

## Large data

The largest frame during `open` is 64 KiB. The client requests a limit from 64 KiB to 64 MiB.
The default request in the SDKs is 1 MiB. The session uses the smaller of the request and the owner's maximum.
The limit covers the **whole frame**. The JSON region also has its own 1 MiB limit.

Use binary **attachments** for numeric arrays. For example, store neuron identifiers, grid steps and spike offsets separately.
The [NEST example](NCP-2-NEST.md#preserve-a-spike-between-grid-points) shows why rounding an offset can change a spike time.

<a href="diagrams/ncp2-frame-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/ncp2-frame-dark.svg">
  <img src="diagrams/ncp2-frame-light.svg" alt="A frame drawn as four parts in a row: a 12-byte header, the JSON text, the attachments, and a 32-byte digest, with the byte offsets 0, 12, 12 + J, and 12 + J + A. A card under each part explains it, and a note explains why one fingerprint protects the whole frame.">
</picture>
</a>

## Streams

For live data, such as sensor readings, NCP 2 also has **streams**: a publisher sends numbered messages to any number of subscribers.
After the first message, each names the preceding message. A subscriber that still has
the previous state checks the next link. A jump gives the number of skipped messages.
It does not prove that these messages will never arrive. The subscriber drops late copies.
It can miss a lost final message. On joining or after losing state it cannot check the prefix.
There is no automatic replay. Use a separate freshness rule when old readings can cause harm.

A [checked call stream](design/checked-calls.md) is a bounded queue of requests, not a publication stream.
The bound includes active and waiting work. Cancel only a waiting item. Cancellation cannot undo a callback.
The owner checks one lease for the opening on its own monotonic clock.
At equality the grant has expired. The check gates admission, not completion. The caller's response timer is separate.

If several worlds need the same observation, [route one result](../python/examples/topology.md). Do not call the same kernel once per world.
For several inputs to one part, combine them in a fixed order. Advance the world once.
The [route selector](../bindings/iceoryx2/README.md) can choose an eligible link before `open`. Never move a pending call to a different link.

<a href="diagrams/ncp2-bindings-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/ncp2-bindings-dark.svg">
  <img src="diagrams/ncp2-bindings-light.svg" alt="Pipes, Unix sockets, TCP and Zenoh have different delivery rules. Streams report gaps. Rounds order shared inputs. Three optional choices are local iceoryx2, bounded checked calls and a topology with one writer per kernel or world.">
</picture>
</a>

## Records that can be checked

A **transcript** is an optional local record. The recorder writes an outgoing frame **before** sending it.
It records an incoming frame after receiving the whole frame. A failed send stays in the record.
A recorded reply can also be lost between the recorder and the client, as in the [two-world example](../benchmarks/application-loop/RESULTS.md).

With the Python SDK installed, run `python3 -m ncp verify FILE --json`. For an authenticated file, also supply `--key-file PATH`.
The verifier checks recorded bytes, links, sequence and direction. A closed recording can contain an incomplete session.
A complete session requires its answers and a successful close on each applicable opening, with no session protocol problems.
The owner record includes all its successful openings. A client follows only its selected opening.

Only a version 1 recording can omit `nonce`, and only with one distinct successful `open` response for that session identifier.
An explicit `null` is not an omission. Live peers must always supply the nonce.

Keep the final digest and application evidence separately. Consistency does not prove delivery, execution or a particular physical connection.
Without authentication, someone who can replace the file can replace its digests too.

<a href="diagrams/ncp2-transcript-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/ncp2-transcript-dark.svg">
  <img src="diagrams/ncp2-transcript-light.svg" alt="Three numbered cards: record each frame first, the chain of requests and responses, and the check afterwards. Below them, the eight frames of one session in two rows: request 0 open, response 0 ok, then two steps, close, and their responses, each joined to the next. A note says what a transcript shows and that it is not signed.">
</picture>
</a>

## Steps of a simulation

The [Lockstep profile](../spec/NCP-2-LOCKSTEP.md) gives one opening permission to advance the clock.
`open` reports the clock. **It does not transfer control or decide recovery.**

Suppose a client knows tick 40 and loses the reply for tick 41.

1. Stop sending on the old opening.
2. Open a new session with a fresh identifier. Require Lockstep revision 5 and permission to take control.
3. Send `ncp.lockstep.take` with the reported term after the loss. Check that the successful response increments the term by one.
4. Use only that successful `take` response to decide what happened.

| Clock in the response | Decision about the missing step |
| --- | --- |
| Tick 41 and the exact request identity | It started. This does not prove completion. |
| Tick 40, the exact previous state digest, previous request identity and same history | It never started, provided the restart rule holds. |
| Anything else | Keep the outcome unknown. Another writer may have moved the clock. |

**Restart rule.** A monitor can still see tick 40 while step 41 is running.
Use [`try_checkpoint`](../spec/NCP-2-LOCKSTEP.md#71-checkpoint-procedure-informative) to copy application state and its clock together between transitions.
Fence the old owner. Preserve the history only with evidence that the saved prefix includes every start, even failed or unfinished ones.
Otherwise use a fresh history. Never restore the opening.

For several clients sharing a world, [Rounds](../spec/NCP-2-ROUNDS.md) collects inputs and orders them by member.
The [optional receipt lookup](NCP-2-ROUND-RECEIPTS.md) can recover a retained result. A missing entry cannot prove that a request never ran.

<a href="diagrams/ncp2-lockstep-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/ncp2-lockstep-dark.svg">
  <img src="diagrams/ncp2-lockstep-light.svg" alt="A time line of a client and an owner in four steps: a step is delayed, the client recovers in a new session and takes the ticks with a request, a copy of the first open arrives, and the delayed step arrives. Two cards compare the result: with a session name as the holder, the step ran after the verdict that it did not; when only a take takes the ticks, it is declined.">
</picture>
</a>

## How fast it is

Check the result before comparing times. [Content protocol 6](../benchmarks/nest-campaign/step-replay/README.md)
matches 691,200 replies per client against stepped NEST. A single delayed spike can
change a decision while leaving the total intact. In the [separate MUSIC experiment](../benchmarks/nest-campaign/music-threads/README.md)
counts also hid repeated cell trains. These are different links and different tests.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/ncp2/ncp2-reply-boundaries-dark.svg">
  <img src="figures/ncp2/ncp2-reply-boundaries-light.svg" alt="The average spike count changes over twenty replies. Moving a spike from reply 12 to 13 changes a seven-spike decision even though the total stays 38. Voltage samples first appear in reply 2." width="1050">
</picture>

The following timings describe **revision 7, not RC8**, on one Apple M4 Max laptop.
[Comparison protocol 6](../benchmarks/comparison/README.md#results-of-protocol-6) at `c07127c` measured a checked pipe round trip with no spikes.
The medians were 9.7 µs for Rust and 34.5 µs for Python. NCP 1.0.1 took 37.2 and 473.6 µs, respectively.
The older programs also used different implementations. These ratios do not isolate the cost of the wire format.

<a href="../benchmarks/comparison/results-6/figures/versions_light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../benchmarks/comparison/results-6/figures/versions_dark.svg">
  <img src="../benchmarks/comparison/results-6/figures/versions_light.svg" alt="NCP 1.0.1 and NCP 2 call times over pipes in protocol 6 (commit c07127c) for four language pairs at three message sizes. The older medians are 3.84 to 152 times as large.">
</picture>
</a>

[NEST protocol 6](../benchmarks/nest-campaign/README.md#in-short-protocol-6-and-content-protocol-5-december-2026-sdks) at `93fa84a` measured time outside owner work after each 1 ms step.
For six Brunel settings without returned spike arrays, the medians ranged from 23.3 to 34.0 µs with a Rust host.
They ranged from 46.9 to 66.5 µs with a Python host.

Returning full spikes asks a different question. With 10,000 neurons and 5 ms steps, the Rust host missed its 150 µs wall-time target.
The difference from direct stepping was 264.0 µs per exchange.
Time outside owner work was 130.7 µs. [Passing the second test does not reverse the first result](NCP-2-EVIDENCE.md#e07-two-nest-timing-questions).

<a href="../benchmarks/nest-campaign/results-6/figures/overhead_light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../benchmarks/nest-campaign/results-6/figures/overhead_dark.svg">
  <img src="../benchmarks/nest-campaign/results-6/figures/overhead_light.svg" alt="Protocol 6 (December 2026 SDKs): time added per 1 ms step of the Brunel network, on a logarithmic scale: 7.5 to 11.2 µs for a raw round trip, 23.3 to 34.0 µs for NCP 2 with a Rust host, 46.9 to 66.5 µs with a Python host, and 216.2 to 521.3 µs for NCP 1.0.1.">
</picture>
</a>

[Multi-agent protocol 2](../benchmarks/multi-agent/results-2/summary.md) at `93fa84a` measured two different arrangements:

- **256 independent owners without artificial delay.** `call_all` took 1.03 ms in Rust and 2.98 ms in Python. Eight Rust workers took 644.5 µs.
- **64 members of one world.** A round took a median of 749.5 µs in Rust and 2,697.1 µs in Python. Both programs produced the same final state digest.

These measurements are not a comparison of thread counts inside NEST.
The [README tables](../README.md#ncp-2-benchmarks-speed-lag-and-correctness) include tail times. The [revision diagnostic](../benchmarks/comparison/speed-by-revision/README.md) was exploratory.

## How NCP 2 compares with other tools

<a href="diagrams/ncp2-why-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/ncp2-why-dark.svg">
  <img src="diagrams/ncp2-why-light.svg" alt="The tested NCP 2 calls bind each request to the last reply and can report an uncertain start. Other rows describe the specific benchmark programs. The links differ.">
</picture>
</a>

Use the same link, payload, integrity check and recovery rules before drawing a conclusion.
[NCP 2 compared with other tools](design/NCP-2-COMPARISON.md) distinguishes measured programs from descriptions of other systems.
A transport echo is not a full neurorobotics workload.

In the earlier Python TCP tests, NCP took 47.8 µs and plain ZeroMQ took 63.0 µs without spikes.
At 1 MiB per reply, NCP took 898.6 µs. ZeroMQ took 181.9 µs without the added digest and 929.2 µs with it.

With matching link types and added SHA-256, the selected comparisons against gRPC and Zenoh held for Rust and against gRPC for Python.
The broader tests H5 and R1 failed. At 1,788 spikes, HTTP beat Python NCP over a pipe in two of three blocks.
See the [block data](NCP-2-EVIDENCE.md#e06-incorrect-published-percentiles).

For precise spikes or electrical coupling, start with the [required observations](NCP-2-NEST.md), not a transport ranking.
The tested MUSIC paths did not use NCP. A mismatch on one installation does not establish a limit of MUSIC.

<a href="../benchmarks/comparison/results-6/figures/integrity_light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../benchmarks/comparison/results-6/figures/integrity_dark.svg">
  <img src="../benchmarks/comparison/results-6/figures/integrity_light.svg" alt="Call time of NCP 2 in protocol 6 (commit c07127c) against gRPC, ZeroMQ, HTTP/1.1, Zenoh, and a raw pipe that each add a SHA-256 fingerprint to every message, for Rust and Python across 0, 127, 1,788, and 87,381 spikes per call (~16 B to 1 MiB), on log scales. Raw pipes can take less time and lack the session rules.">
</picture>
</a>

## How we know that it works

Each check answers a different question:

- **Models.** Lean checks [48 protocol claims and six projection results](../formal/README.md), plus [20 operational claims](../formal/COVERAGE.md). These are not proofs of the SDK binaries.
- **Implementations.** Both owners matched the [compiled model](../formal/ORACLE.md) on 20,000 generated traces. Client and recording checks use separate cases.
- **Coverage.** The [state searches](../model/README.md) have finite bounds. The [conformance map](../conformance/requirements.json) distinguishes tests from assumptions and gaps.
- **Failure.** The [historical fault studies](NCP-2-EVIDENCE.md#e05-denominators-in-fault-tests) included 9,690 trials, not 9,690 observed step outcomes. The retained logs show 3,611 starts among 4,296 uncertain step reports.
- **Application.** The [RC8 study](../benchmarks/nest-campaign/gap-owner/README.md) compared each returned event with direct NEST, including its first read. The earlier [whole-run test](NCP-2-EVIDENCE.md#e08-which-event-was-available) could miss a correct event in the wrong reply.

## What NCP 2 does not do

- NCP can check a schema. The application must still check units, time, roster and the meaning of each result.
- A shared key identifies a key holder, not a particular person. It does not make a message fresh.
  Use [authenticated links and access controls](../SECURITY.md) on untrusted networks. Physical commands require separate authority and independent safeguards.
- No exchange can roll back another owner's step. See [coordination across sessions](design/NCP-2-DESIGN.md#11-coordination-across-sessions).
- A session cannot survive an owner crash. [Lockstep](#steps-of-a-simulation) can resolve some starts. It does not reconstruct lost output.
- Publication streams do not guarantee delivery.

## Words used here

| Word | Meaning |
| --- | --- |
| Client | The program that sends requests and waits for their results. |
| Owner | The program that runs the requests of a session. |
| Session | One conversation between one client and one owner, from `open` to its end. |
| Message, frame | One request, response, or stream message, as bytes. |
| Identity, fingerprint | The SHA-256 digest or HMAC-SHA-256 of the frame bytes before its digest field. |
| Receipt | The identity of the last response, carried by the next request. The specification calls it `ack`. |
| Contract | A document in which an application describes its steps and data. NCP compares contracts by their identity. |
| Declined | The owner kept its reply. The request did not start and never will. |
| Nonce | A random value that the owner draws for each opening of a session. It makes the chains of two openings different. |
| Possibly executed | Available evidence does not establish whether the step started. |
| Transcript | A local record of attempted sends and complete receives. Its chain can be checked offline. |

## Read more

- [Specification](../spec/NCP-2.md): the exact rules.
- [Design record](design/NCP-2-DESIGN.md): the reasons for each decision and the alternatives that were measured.
- [What NCP 2 changes from NCP 1](design/NCP-1-SHORTCOMINGS.md): each known shortcoming of NCP 1, what NCP 2 does about it, and the work that is still open.
- [NCP 2 compared with other tools](design/NCP-2-COMPARISON.md): what NCP 2 adds, what it lacks, and when to use another tool.
- [Python SDK](../python/README.md) and [Rust SDK](../rust/README.md): how to use NCP 2 in a program.
