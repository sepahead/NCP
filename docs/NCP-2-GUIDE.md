# NCP 2 in plain words

This guide explains NCP 2 for readers without a protocol background.
The [specification](../spec/NCP-2.md) gives the exact normative definition. If this guide and the specification differ, the specification governs.
NCP 2.0 is a release candidate at revision 8 of the specification. Tagging and package publication are owner actions.

## What NCP is for

Closed-loop research couples independent programs: a simulated brain such as NEST, a simulated body or world, monitors, and recorders.
The programs can run in separate processes. In a local test the two ends can also run on separate threads in one process.
One program, the **client**, asks another program, the **owner**, to run one step and waits for the result.
The [module map](NCP-2-MODULES.md) follows one observation from a neuron to two simulated worlds. It distinguishes the session owner from the application that controls a shared kernel.

NCP defines how requests and results travel between programs.
NCP guarantees four properties:

- Under [section 7.7](../spec/NCP-2.md#77-properties), one positive-sequence wire request starts at most once. A new request can repeat a logical action.
- The client always learns whether its step ran, did not run, or possibly ran.
- Both sides detect damaged messages.
- A session record shows which frames traveled and in which order.

NCP does not interpret step contents. Each application defines its steps and data in its **contract**.

## One step at a time

<a href="diagrams/ncp2-call-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/ncp2-call-dark.svg">
  <img src="diagrams/ncp2-call-light.svg" alt="A client and an owner exchange four requests and four responses: open, two steps, and close. Each request after open carries the identity of the last response as its receipt. Side notes explain the open, the receipt, a lost response, and the hash chain. A note at the bottom says that after a failure at most one call of the session is uncertain.">
</picture>
</a>

A **session** is one conversation between one client and one owner.
It starts with `open`, in which the client names the application and its contract, and it ends with `close` or with a failure.

The **identity** of a frame is its 32-byte digest as 64 lower-case hexadecimal characters.
The digest covers every byte before the digest field, including padding. By default the sender uses
SHA-256. In authenticated mode it uses HMAC-SHA-256 with a shared key.
The exchange argument assumes that different frames in the run have different digests. The receiver must detect every changed frame. A digest alone cannot identify its sender. See the [assumptions](NCP-2-EVIDENCE.md).

Each request after `open` carries the identity of the last response that the client accepted.
This is the client's **receipt**. With it, the owner knows that the client has the previous result, and it can let go of that result.
NCP 1 sent the receipt as a separate message, so each step needed two round trips. NCP 2 needs one.

Each reply to an admitted request names its request. Each admitted request after opening names
the preceding reply. Under the assumptions above the last such reply identifies this sequence
of admissions. Rejected frames, retries and notices need separate records.

## What a response tells the client

| Outcome | Meaning | What happens next |
| --- | --- | --- |
| `ok` | For a step, the owner started the exact request once and returned a result. An `open` can be accepted more than once. | The session continues unless the operation was `close`. |
| `declined` | The owner admitted this request and kept the reply. This request never executes. The body is invalid (`body_invalid`), the state prevents the action (`conflict`), or the operation is unknown (`unknown_op`). | The client can send a new request with the next number. An optional reason can guide that choice. |
| `rejected` | The owner rejected this frame. For `open` it created no session. For a later request an earlier copy may already have run. | For the latter case the client ends the session and reports possible execution. |
| `ended` | The session cannot continue. The code says whether the request ran, did not run, or possibly ran. | Reconcile any uncertain start before issuing a new action. |

"Possibly executed" means that the client cannot know whether the step ran: the owner failed during the step, the connection broke before the response arrived, or the owner forgot the session.
In a session, at most one call can be in this state, and it is always the last one.

A delayed copy of `open` can reopen a lost session. Another program can also use its identifier. Both cases can lead to rejection after opening. A new nonce prevents a later request from the old opening from being admitted in the new one.

<a href="diagrams/ncp2-verdicts-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/ncp2-verdicts-dark.svg">
  <img src="diagrams/ncp2-verdicts-light.svg" alt="Three columns sort every NCP 2 answer by what the client may conclude. Executed: ok and result_too_large. Not executed: the declined codes, shutdown, bad_frame, and a rejected open. Possibly executed: every other rejection, owner_failure, session_expired, a code that the client does not know, and the four local events.">
</picture>
</a>

## When something goes wrong

| What happens | What NCP 2 does | What the client learns |
| --- | --- | --- |
| A frame fails the digest check | The receiver discards it. A bad frame ends a byte-stream session. | The bad frame causes no execution. A damaged reply can follow a successful step. |
| A request or reply is lost on Zenoh | The client can resend the same bytes within the retry limit. If this request is the last one admitted and the owner still holds the opening, it repeats its saved reply. | The first copy may have run. With no valid reply after the final wait the client reports possible execution and stops. |
| An identical copy arrives while the owner still holds its reply | The owner returns the kept reply. | It does not call the application again. |
| A request arrives after a later admission in the same opening | The owner rejects it as stale. | This copy did no work. The original may have run. |
| An error occurs during validation or execution | A responding owner can send `ended` with the code `owner_failure`. A crash can prevent any reply. | The step possibly ran. |
| The owner lost the opening | Within 65,536 bytes an otherwise valid step can get `ended` with `session_expired`. A larger frame can be dropped on Zenoh or end the byte stream. | The original possibly ran. A fresh nonce keeps its delayed copies out of the new opening. Sending a **new** request can repeat the effect. |
| The owner stops before admitting a step | It returns `shutdown`. | A valid reply bound to the step rules out a start. |
| The connection breaks | The session ends. | The request without a response possibly ran. |
| A result is larger than the session allows | The owner answers `ended` with the code `result_too_large`, the size and the limit. | The step ran. Its result was too large to send. |

A pipe or socket can deliver a notice that names no request. The client can rule out
a start only for `bad_frame` or `shutdown` when the session and the identity of the
last reply match its pending request. Otherwise it reports possible execution.
Zenoh clients ignore notices that name no request. See [rule 7.6.2](../spec/NCP-2.md#76-client-rules).

<a href="diagrams/ncp2-outcomes-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/ncp2-outcomes-dark.svg">
  <img src="diagrams/ncp2-outcomes-light.svg" alt="Four cards for the outcomes ok, declined, rejected, and ended, and eight cards for the events that can happen to a call, such as a damaged, lost, repeated, or late message, an owner failure, and a broken connection, each with what the client learns. A note says that at most one call of a session is possibly executed, and it is the last one.">
</picture>
</a>

The [Lean model](../formal/README.md) covers selected rules under explicit assumptions.
The [checks](#how-we-know-that-it-works) also test the two implementations.

The owner checks each frame in a fixed order. The first applicable exit determines its action.
For example, the owner can still repeat its last reply after a close. It checks the sequence
number and request identity before it checks whether the session has ended.

<a href="diagrams/ncp2-ladder-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/ncp2-ladder-dark.svg">
  <img src="diagrams/ncp2-ladder-light.svg" alt="Thirteen rules in section 7.3. Take the first applicable exit. If none applies the owner admits the request, releases its previous reply and keeps the new reply until the next admission or loss of the opening.">
</picture>
</a>

## Large data

A message can carry arrays of numbers, such as the neurons and times of spikes, as binary **attachments** next to its text part.
A program can read an attachment in place, without converting it.
The client chooses the largest message size of a session when it opens it: from 64 KiB to 64 MiB, and 1 MiB by default.
NCP 1 had a fixed limit of 64 KiB, and a result above it stopped the run.

<a href="diagrams/ncp2-frame-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/ncp2-frame-dark.svg">
  <img src="diagrams/ncp2-frame-light.svg" alt="A frame drawn as four parts in a row: a 12-byte header, the JSON text, the attachments, and a 32-byte SHA-256 digest, with the byte offsets 0, 12, 12 + J, and 12 + J + A. A card under each part explains it, and a note explains why one fingerprint protects the whole frame.">
</picture>
</a>

## Streams

For live data, such as sensor readings, NCP 2 also has **streams**: a publisher sends numbered messages to any number of subscribers.
After the first message, each names the preceding message. A subscriber that still has
the previous state checks the next link. A jump gives the number of skipped messages.
It does not prove that these messages will never arrive. The subscriber drops late copies.
It can miss a lost final message. On joining or after losing state it cannot check the prefix.
There is no automatic replay. Use a separate freshness rule when old readings can cause harm.

The frame format is common to the bindings. The rules for damaged frames, retries and disconnection depend on the binding.
A [checked call stream](design/checked-calls.md) is a queue of requests, not a stream of publications.
Each item waits for the previous answer. Cancellation can remove a waiting item, not undo a callback.
The owner issues the deadline for the opening on its monotonic clock. Expiry can prevent admission, not bound completion.
A Zenoh response timer starts after each send. Ignored messages and time awaiting another channel consume that same budget.

When several simulated robots need one observation, [route the result](../python/examples/topology.md) rather than calling the same kernel repeatedly.
If two inputs affect one joint, decide how to combine them in a fixed order before advancing the body once.
The [route selector](../bindings/iceoryx2/README.md) can choose shared memory or another eligible link before opening a session.
It cannot move a pending call to a different link.

<a href="diagrams/ncp2-bindings-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/ncp2-bindings-dark.svg">
  <img src="diagrams/ncp2-bindings-light.svg" alt="Pipes, Unix sockets, TCP and Zenoh have different delivery rules. Streams report gaps. Rounds order shared inputs. Three optional choices are local iceoryx2, bounded checked calls and a topology with one writer per kernel or world.">
</picture>
</a>

## Records that can be checked

A program can keep a **transcript** of a session: every frame that it sent and received, in order.
It writes each frame to the transcript before it sends it, so the transcript holds every request that the other program may have carried out.
With a complete record the verifier checks identities, sequence numbers and links.
A log of a send attempt does not establish delivery or execution. A person who can
replace a complete unauthenticated record can also replace the reference digests.
Keep a trusted final digest and a record of what the owner actually did.

One identifier can appear on two connections. Use `ncp verify --json` to inspect each opening.
On the owner side every observed opening must close. A client follows only its selected opening.
A late, different answer to `open` can show another chain, even though the client never used it.
Old version 1 recordings can lack a nonce. This is a file-format exception, not permission for a live peer to omit one.

<a href="diagrams/ncp2-transcript-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/ncp2-transcript-dark.svg">
  <img src="diagrams/ncp2-transcript-light.svg" alt="Three numbered cards: record each frame first, the chain of requests and responses, and the check afterwards. Below them, the eight frames of one session in two rows: request 0 open, response 0 ok, then two steps, close, and their responses, each joined to the next. A note says what a transcript shows and that it is not signed.">
</picture>
</a>

## Steps of a simulation

A simulation step changes state that outlives the session, so a lost session leaves a question: did the last step run?
The [Lockstep profile](../spec/NCP-2-LOCKSTEP.md) numbers steps with ticks. One opening
at a time can advance the clock. A term counts transfers of control. An `open` reports
the clock. To take control, send `ncp.lockstep.take` with the current term and check
that the returned term increased by one. The owner now refuses old steps.

Suppose the clock showed tick 40. The client asked for tick 41 but lost the reply.
Open a new session with a new identifier and take control **after** the loss.
Only the successful take can give the recovery verdict.

- If it shows tick 41 and the identity of this request, the step started.
- If it shows tick 40 with the same state digest, previous request identity and history
  identity that the client knew, the step did not start and cannot start later.
- Otherwise keep the result uncertain. Another controller could have moved the clock.

Rule 5.7 is essential. Restore the tick, state digest and previous request together with
the matching application state. Give the clock a new history identity unless you know
that no step started after the save. Even a failed step counts. The previous clock alone
cannot supply that evidence. See [the two histories](NCP-2-EVIDENCE.md).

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

In [comparison protocol 6](../benchmarks/comparison/README.md#results-of-protocol-6) (15 December 2026, commit `c07127c`), one small call (0 spikes per call, ~16 B) over a pipe took **9.7 µs** in Rust and **34.5 µs** in Python on one Apple M4 Max laptop.
NCP 1.0.1 took 37.2 µs in Rust and 473.6 µs in Python. For the twelve pairs of pipe measurements up to 1,788 spikes (21 KiB), the ratio of the older median to the new median ranged from **3.84 to 152**. The implementations differ in more than the protocol.

<a href="../benchmarks/comparison/results-6/figures/versions_light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../benchmarks/comparison/results-6/figures/versions_dark.svg">
  <img src="../benchmarks/comparison/results-6/figures/versions_light.svg" alt="NCP 1.0.1 and NCP 2 call times over pipes in protocol 6 (commit c07127c) for four language pairs at three message sizes. The older medians are 3.84 to 152 times as large.">
</picture>
</a>

Coupled to NEST on the December 2026 SDKs ([NEST protocol 6](../benchmarks/nest-campaign/README.md#in-short-protocol-6-and-content-protocol-5-december-2026-sdks), commit `93fa84a`, 774 of 774 runs, 0 disturbed), an exchange after each 1 ms step added **23.3 to 34.0 µs** with a Rust host and **46.9 to 66.5 µs** with a Python host.
NCP 1.0.1 added 216.2 to 245.0 µs with Rust and 487.1 to 521.3 µs with Python. A raw round trip without a protocol took 7.5 to 11.2 µs.
At the 99th percentile, NCP 2 added at most 74.3 µs with Rust and 97.5 µs with Python. NCP 1.0.1 added up to 327.6 µs and 621.7 µs. Each value is the median of three repeated blocks.

<a href="../benchmarks/nest-campaign/results-6/figures/overhead_light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../benchmarks/nest-campaign/results-6/figures/overhead_dark.svg">
  <img src="../benchmarks/nest-campaign/results-6/figures/overhead_light.svg" alt="Protocol 6 (December 2026 SDKs): time added per 1 ms step of the Brunel network, on a logarithmic scale: 7.5 to 11.2 µs for a raw round trip, 23.3 to 34.0 µs for NCP 2 with a Rust host, 46.9 to 66.5 µs with a Python host, and 216.2 to 521.3 µs for NCP 1.0.1.">
</picture>
</a>

One host can also call many owners at once ([multi-agent protocol 2](../benchmarks/multi-agent/README.md#results-of-protocol-2-december-2026-sdks), commit `93fa84a`, 390/390 runs). Calling 256 owners and reading all 256 answers took **1.03 ms** in Rust (`call_all`, or **644.5 µs** with 8 threads each running `call_all`) and **2.98 ms** in Python. NCP 2 sends all requests before it reads the first response.
When 64 agents shared one world in rounds, one round took **749.5 µs** on the Rust `Rounds` owner (**3.60x faster** than Python `Rounds` at 2.70 ms, and **2.20x faster** than unordered Python arrival). Every agent received the same result, and Rust and Python `Rounds` produced the exact same 64-hex SHA-256 final state.

The [README benchmark section](../README.md#ncp-2-benchmarks-speed-lag-and-correctness) collects the main tables. The [comparison benchmark](../benchmarks/comparison/README.md), [equivalent-semantics baseline](../benchmarks/equivalent-baseline/README.md), [Zenoh benchmark](../benchmarks/zenoh-benchmark/README.md), [NEST campaign](../benchmarks/nest-campaign/README.md), and [multi-agent benchmark](../benchmarks/multi-agent/README.md) list every value, block range, and limit.
Every campaign fixed its protocol with a SHA-256 digest before its runs.

## How NCP 2 compares with other tools

<a href="diagrams/ncp2-why-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/ncp2-why-dark.svg">
  <img src="diagrams/ncp2-why-light.svg" alt="The tested NCP 2 calls bind each request to the last reply and can report an uncertain start. Other rows describe the specific benchmark programs. The links differ.">
</picture>
</a>

| Tool | What it is for | Measured here (Protocol 6, commit `c07127c`) | What NCP 2 adds |
| --- | --- | --- | --- |
| gRPC | General calls between programs over HTTP/2 | In Rust, 35.1 µs over Unix socket and 47.6 µs over TCP (0 spikes/call). NCP 2 took 9.7 µs over a pipe and 25.2 µs over TCP. | At-most-once execution on retries, truthful verdicts after failure, per-frame SHA-256 checks, and hash-chained transcripts |
| ZeroMQ, HTTP/1.1, Zenoh | Messages and queries between programs | In Python, 56.4 to 76.8 µs for 0 spikes/call. NCP 2 took 34.5 µs over a pipe. | The same four built-in guarantees |
| MUSIC | Spike exchange between simulators inside one MPI job | In this NEST build, exact spikes only with 1 NEST thread. With T threads, only 1 channel in T carried its exact spike train. | Exact spikes with any thread count across separate processes |

The [comparison document](design/NCP-2-COMPARISON.md) also compares NCP 2 with HBP/EBRAINS platforms (NRP-core, TVB–NEST co-simulation, NEST Server), Blue Brain tools (ZeroEQ, SONATA, CoreNEURON), Arbor, PyNN, and co-simulation standards (FMI 3.0, DCP, HELICS, HLA), and lists what NCP 2 omits.

These values come from one Apple M4 Max laptop. At 1 MiB per reply over TCP, Python NCP 2 took 898.6 µs. ZeroMQ took 181.9 µs without the added digest and 929.2 µs with it.
With added SHA-256 checks on the other programs, the selected same-link comparisons for Rust (R2) and Python (R3) held for 0, 127 and 1,788 spikes. The broader comparison H5 and its replication R1 failed. [Block data](NCP-2-EVIDENCE.md)
Revision 3 slowed Python small calls when it introduced pure immutable state machines. The December 2026 optimization (`3d9e213`) cut Python function calls per exchange from 292 to 162, with a lower median than the early baseline in this test, both before and after the exclusion of seven runs with a second parse ([speed bisection](../benchmarks/comparison/speed-by-revision/README.md#third-run)).

<a href="../benchmarks/comparison/results-6/figures/integrity_light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../benchmarks/comparison/results-6/figures/integrity_dark.svg">
  <img src="../benchmarks/comparison/results-6/figures/integrity_light.svg" alt="Call time of NCP 2 in protocol 6 (commit c07127c) against gRPC, ZeroMQ, HTTP/1.1, Zenoh, and a raw pipe that each add a SHA-256 fingerprint to every message, for Rust and Python across 0, 127, 1,788, and 87,381 spikes per call (~16 B to 1 MiB), on log scales. Raw pipes can take less time and lack the session rules.">
</picture>
</a>

## How we know that it works

The original model and revision 7 measurements below have different scopes. The [operational checks](../formal/COVERAGE.md) add the staged owner, concurrent openings, checkpoint and optional API decisions.

- **Proofs.** The [48 protocol claims and six further results](../formal/README.md) concern models. They use only `propext`, `Classical.choice` and `Quot.sound` among axioms. The fresh checker replays `AllProofs`. Each of 51 selected model changes affects its target proof. Rule 5.7 still requires evidence before retaining a history after restart.
- **Bounded models.** The [bounded searches](../model/README.md) check Python core (5,150,954 states), Lockstep (565,424 with one fault or 13,621,815 with two) and Rounds (1,862). The compiled Rust search covers 35,947 core states with up to three faults. Separate Rust checks cover eight Lockstep assertions and eight Rounds examples.
- **Real SDKs against the proved model.** Python and Rust owners match the compiled Lean model on **20,000** random traces (159,841 requests, 10/10 self-test defects caught). Twenty-four client and transcript oracle checks pass across Python and Rust ([`formal/ORACLE.md`](../formal/ORACLE.md)).
- **Shared tests and differential fuzzing.** Rust and Python pass the same conformance vectors. Every specification requirement maps to its checks in `conformance/requirements.json`. Differential fuzzing compares both decoders on **200,000** random and damaged frames with zero differences ([`conformance/`](../conformance/README.md)).
- **Fault trials.** Protocols 10 to 12 have 9,690 trials. Of these, 360 tested the owner after a client died. Of 9,330 step schedules, 841 have no step report. The logs show 3,611 starts for 4,296 uncertain steps and no contradictory verdict in the recorded cases. Nine separate long runs have 6.6 million calls. [Counting rules](NCP-2-EVIDENCE.md)
- **NEST.** At `c07127c` each of two hosts matched 33,082,902 reference spikes and 86,356,800 voltage samples in 216 trials. In 5,071,542 reference spikes the offset bits differed from positive zero. The test compared whole runs with multiplicities. It did not check which reply carried each event. [Reference and limits](NCP-2-EVIDENCE.md)

## What NCP 2 does not do

- It does not check what a result means. Units, value ranges, and clocks belong to each application's contract.
- Without a key, it does not prove who sent a message. With a key that both sides share, every frame carries an HMAC that only a holder of the key can make. Pipes and local sockets rely on the operating system's access control. Across untrusted networks, TLS with certificates on both sides, or the [Zenoh binding](../bindings/zenoh/README.md) with mutual TLS and access control, is needed. Commands to physical machines need their own signed authority and independent safeguards. These simulations do not install Haldir or authorize an actuator.
- It does not make several owners agree on one decision. The [design record](design/NCP-2-DESIGN.md#11-coordination-across-sessions) explains which patterns work across sessions and which need other tools.
- A session does not survive an owner crash. [Lockstep recovery](#steps-of-a-simulation)
  can resolve some uncertain starts. It cannot reconstruct a lost output or undo a step.
- Streams do not guarantee delivery.

## Words used here

| Word | Meaning |
| --- | --- |
| Client | The program that sends requests and waits for their results. |
| Owner | The program that runs the requests of a session. |
| Session | One conversation between one client and one owner, from `open` to its end. |
| Message, frame | One request, response, or stream message, as bytes. |
| Identity, fingerprint | The SHA-256 digest of a message's exact bytes. |
| Receipt | The identity of the last response, carried by the next request. The specification calls it `ack`. |
| Contract | A document in which an application describes its steps and data. NCP compares contracts by their identity. |
| Declined | The owner kept the request and did not run it. It never runs. |
| Nonce | A random value that the owner draws for each opening of a session. It makes the chains of two openings different. |
| Possibly executed | The client cannot know whether the step ran. |
| Transcript | A file with every message that one program sent and received. A message is written to it before it is sent, so a transcript holds every request that the other program may have carried out. A verifier checks its fingerprints and its chain. |

## Read more

- [Specification](../spec/NCP-2.md): the exact rules.
- [Design record](design/NCP-2-DESIGN.md): the reasons for each decision and the alternatives that were measured.
- [What NCP 2 changes from NCP 1](design/NCP-1-SHORTCOMINGS.md): each known shortcoming of NCP 1, what NCP 2 does about it, and the work that is still open.
- [NCP 2 compared with other tools](design/NCP-2-COMPARISON.md): what NCP 2 adds, what it lacks, and when to use another tool.
- [Python SDK](../python/README.md) and [Rust SDK](../rust/README.md): how to use NCP 2 in a program.
