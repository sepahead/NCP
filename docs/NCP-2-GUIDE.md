# NCP 2 in plain words

This guide explains NCP 2 for readers without a protocol background.
The [specification](../spec/NCP-2.md) gives the exact normative definition. If this guide and the specification differ, the specification governs.
NCP 2.0 is a release candidate at revision 7 of the specification. Tagging and package publication are owner actions.

## What NCP is for

Closed-loop research couples independent programs: a simulated brain such as NEST, a simulated body or world, monitors, and recorders.
Each program runs in its own process, and all programs advance in steps.
One program, the **client**, asks another program, the **owner**, to run one step and waits for the result.

NCP defines how requests and results travel between programs.
NCP guarantees four properties:

- No step runs twice, even when a message repeats.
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

Every message has an **identity**: a SHA-256 fingerprint of its exact bytes, 64 characters long.
Two different messages have different fingerprints in practice, and any change to a message changes its fingerprint.

Each request after `open` carries the identity of the last response that the client received.
This is the client's **receipt**. With it, the owner knows that the client has the previous result, and it can let go of that result.
NCP 1 sent the receipt as a separate message, so each step needed two round trips. NCP 2 needs one.

Because each request names the response before it, and each response names its request, the messages of a session form one chain.
The identity of the last response commits to every message of the session, as the last link of a chain holds all links before it.

## What a response tells the client

| Outcome | Meaning | What happens next |
| --- | --- | --- |
| `ok` | The owner ran the request once. The body is the result. | The session continues. |
| `declined` | The owner kept the request and did not run it, for example because the application found its body invalid (`body_invalid`), its state does not permit the request now (`conflict`), or the contract has no such operation (`unknown_op`). It never runs. A reason in the body tells a program what it can send next. | The session continues. |
| `rejected` | Only for `open`: the owner opened no session, for example because the contract does not match. | The client can send a corrected `open`. |
| `ended` | The session cannot continue. The code says whether the request ran, did not run, or possibly ran. | The client opens a new session if it needs one. |

"Possibly executed" means that the client cannot know whether the step ran: the owner failed during the step, the connection broke before the response arrived, or the owner forgot the session.
In a session, at most one call can be in this state, and it is always the last one.

A client that follows the rules gets `rejected` for a request other than `open` only in one case: the owner lost the session, by a restart or by expiry, and a delayed copy of the `open` request opened it again. An earlier copy of the request may have run before the loss, so the client ends the session and treats the request as possibly executed.

<a href="diagrams/ncp2-verdicts-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/ncp2-verdicts-dark.svg">
  <img src="diagrams/ncp2-verdicts-light.svg" alt="Three columns sort every NCP 2 answer by what the client may conclude. Executed: ok and result_too_large. Not executed: the declined codes, shutdown, bad_frame, and a rejected open. Possibly executed: every other rejection, owner_failure, session_expired, a code that the client does not know, and the four local events.">
</picture>
</a>

## When something goes wrong

| What happens | What NCP 2 does | What the client learns |
| --- | --- | --- |
| A message is damaged on the way | The receiver computes the fingerprint again and finds a difference. | No damaged request runs. On a pipe or a socket, the session ends. |
| A message is lost, on a link that can lose messages | The client sends the same request again. The owner recognizes it and sends its kept response again. | The result, from one run of the step. |
| A message arrives twice | The owner recognizes the copy and sends its kept response again. | The same result; the step ran once. |
| An old copy arrives late | The owner rejects it, because a later request has already run. | Nothing runs again. |
| The owner fails during a step | It answers `ended` with the code `owner_failure`. | The step possibly ran. |
| The owner restarts, or forgets an idle session | It answers a later request with `ended` and the code `session_expired`. Each opening has its own random nonce, so no copy of a request from before the restart can run again. | The request possibly ran. |
| The owner stops | It answers `ended` with the code `shutdown`, and never runs the request. | The request did not run. |
| The connection breaks | The session ends. | The request without a response possibly ran. |
| A result is larger than the session allows | The owner answers `ended` with the code `result_too_large`, the size, and the limit. | The step ran; only its result was too large to send. |

<a href="diagrams/ncp2-outcomes-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/ncp2-outcomes-dark.svg">
  <img src="diagrams/ncp2-outcomes-light.svg" alt="Four cards for the outcomes ok, declined, rejected, and ended, and eight cards for the events that can happen to a call, such as a damaged, lost, repeated, or late message, an owner failure, and a broken connection, each with what the client learns. A note says that at most one call of a session is possibly executed, and it is the last one.">
</picture>
</a>

These rules are proved for the owner (see [How we know that it works](#how-we-know-that-it-works)).

The owner checks each frame in a fixed order. A frame leaves at the first check that fails. Apart from an `open`, which opens the session, no check before the admission changes anything.

<a href="diagrams/ncp2-ladder-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/ncp2-ladder-dark.svg">
  <img src="diagrams/ncp2-ladder-light.svg" alt="Thirteen checks in the order of section 7.3 of the specification. A frame leaves at the first check that fails, with the outcome and code shown beside it. A frame that passes ten checks is admitted, and the owner keeps every answer from that point.">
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
Each stream message names the one before it, so a subscriber can see when messages are lost, arrive in the wrong order, or were changed.
Streams do not resend lost messages: for live data, the next reading is usually more useful than an old one.

Requests and streams travel over pipes, Unix domain sockets, TCP, or Zenoh. The frames and the rules are the same on each kind of link.

<a href="diagrams/ncp2-bindings-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/ncp2-bindings-dark.svg">
  <img src="diagrams/ncp2-bindings-light.svg" alt="Four cards for the links pipe pair, Unix socket, TCP, and Zenoh, with what each is for, and two cards for streams and for the rounds profile, in which many agents share one owner. A note says that the Python SDK needs only the standard library and the Rust SDK needs five crates.">
</picture>
</a>

## Records that can be checked

A program can keep a **transcript** of a session: every frame that it sent and received, in order.
It writes each frame to the transcript before it sends it, so the transcript holds every request that the other program may have carried out.
Because each request names the response before it, a verifier can check the whole session afterwards, and a single changed byte breaks the check.

<a href="diagrams/ncp2-transcript-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/ncp2-transcript-dark.svg">
  <img src="diagrams/ncp2-transcript-light.svg" alt="Three numbered cards: record each frame first, the chain of requests and responses, and the check afterwards. Below them, the eight frames of one session in two rows: request 0 open, response 0 ok, then two steps, close, and their responses, each joined to the next. A note says what a transcript shows and that it is not signed.">
</picture>
</a>

## Steps of a simulation

A simulation step changes state that outlives the session, so a lost session leaves a question: did the last step run?
The [lockstep profile](../spec/NCP-2-LOCKSTEP.md) numbers the steps with ticks, and one opening at a time holds them. After a lost session, the client opens a new one and takes the ticks with a request. The response gives the final tick, so the client learns whether its last step ran, and no copy of the old step can run afterwards. An `open` only reports the tick, so a copy of an old `open` takes nothing. The clock also names its history: if the owner restored a state after which a step can have started, the history is new, and the client gets no verdict instead of a false "did not run".

<a href="diagrams/ncp2-lockstep-light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/ncp2-lockstep-dark.svg">
  <img src="diagrams/ncp2-lockstep-light.svg" alt="A time line of a client and an owner in four steps: a step is delayed, the client recovers in a new session and takes the ticks with a request, a copy of the first open arrives, and the delayed step arrives. Two cards compare the result: with a session name as the holder, the step ran after the verdict that it did not; when only a take takes the ticks, it is declined.">
</picture>
</a>

## How fast it is

In [comparison protocol 6](../benchmarks/comparison/README.md#results-of-protocol-6) (15 December 2026, commit `c07127c`), one small call (0 spikes per call, ~16 B) over a pipe took **9.7 µs** in Rust and **34.5 µs** in Python on one Apple M4 Max laptop.
NCP 1.0.1 took 37.2 µs in Rust and 473.6 µs in Python. Across all language pairs and payload sizes up to 1,788 spikes per call (21 KiB), NCP 2 was **3.8 to 152 times faster**.

<a href="../benchmarks/comparison/results-6/figures/versions_light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../benchmarks/comparison/results-6/figures/versions_dark.svg">
  <img src="../benchmarks/comparison/results-6/figures/versions_light.svg" alt="NCP 1.0.1 and NCP 2 call times over pipes in protocol 6 (commit c07127c) for each language pair and spike count per call: NCP 2 is 3.8 to 152 times faster.">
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
  <img src="diagrams/ncp2-why-light.svg" alt="A table of NCP 2, gRPC, ZeroMQ, Zenoh, and HTTP/1.1. NCP 2 has four guarantees built in: a request sent again runs once, the client gets a true answer after a failure, each message has a SHA-256 fingerprint, and a verifier can check the session record. The others have none of them built in. The last column gives the time of a small call (0 spikes per call): 9.7 microseconds in Rust and 34.5 in Python for NCP 2, faster than gRPC, ZeroMQ, Zenoh, and HTTP/1.1.">
</picture>
</a>

| Tool | What it is for | Measured here (Protocol 6, commit `c07127c`) | What NCP 2 adds |
| --- | --- | --- | --- |
| gRPC | General calls between programs over HTTP/2 | In Rust, 35.1 µs over Unix socket and 47.6 µs over TCP (0 spikes/call). NCP 2 took 9.7 µs over a pipe and 25.2 µs over TCP. | At-most-once execution on retries, truthful verdicts after failure, per-frame SHA-256 checks, and hash-chained transcripts |
| ZeroMQ, HTTP/1.1, Zenoh | Messages and queries between programs | In Python, 56.4 to 76.8 µs for 0 spikes/call. NCP 2 took 34.5 µs over a pipe. | The same four built-in guarantees |
| MUSIC | Spike exchange between simulators inside one MPI job | In this NEST build, exact spikes only with 1 NEST thread. With T threads, only 1 channel in T carried its exact spike train. | Exact spikes with any thread count across separate processes |

The [comparison document](design/NCP-2-COMPARISON.md) also compares NCP 2 with HBP/EBRAINS platforms (NRP-core, TVB–NEST co-simulation, NEST Server), Blue Brain tools (ZeroEQ, SONATA, CoreNEURON), Arbor, PyNN, and co-simulation standards (FMI 3.0, DCP, HELICS, HLA), and lists what NCP 2 omits.

These values come from one Apple M4 Max laptop. At 1 MiB per call (87,381 spikes per call), tools without an integrity check are faster by about the time of SHA-256.
When every tool adds the same SHA-256 check at both ends, NCP 2 is the fastest measured protocol at every payload size (0, 127, 1,788, and 87,381 spikes per call, ~16 B to 1 MiB) in both Rust and Python. NCP 2 leads over pipes up to 1,788 spikes per call and over Unix sockets at 1 MiB.
Revision 3 slowed Python small calls when it introduced pure immutable state machines. The December 2026 optimization (`3d9e213`) cut Python function calls per exchange from 292 to 162, making Python faster than pre-revision-1 protocol 2 while keeping pure state machines and all revision-7 rules intact ([speed bisection](../benchmarks/comparison/speed-by-revision/README.md#third-run)).

<a href="../benchmarks/comparison/results-6/figures/integrity_light.svg">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../benchmarks/comparison/results-6/figures/integrity_dark.svg">
  <img src="../benchmarks/comparison/results-6/figures/integrity_light.svg" alt="Call time of NCP 2 in protocol 6 (commit c07127c) against gRPC, ZeroMQ, HTTP/1.1, Zenoh, and a raw pipe that each add a SHA-256 fingerprint to every message, for Rust and Python across 0, 127, 1,788, and 87,381 spikes per call (~16 B to 1 MiB), on log scales. NCP 2 is the fastest protocol in every panel in both Rust and Python.">
</picture>
</a>

## How we know that it works

- **Proofs.** Lean 4 proves **48 claims** for the owner, client, nameless byte-stream notices, retries, offline transcript scan, unbounded Lockstep (under explicit `SafeRestarts`, with constructive counterexamples `LockstepTermReuse` and `unsafe_reuse_false_notRun`), and unbounded N-member Rounds. The proofs use only `{propext, Classical.choice, Quot.sound}` and pass `leanchecker --fresh Audit` ([`formal/`](../formal/README.md), [branch audit](../formal/AUDIT.md)). All **51/51** injected model defects break their target proofs. The proofs cover the formal models, not the Rust or Python source code.
- **Exhaustive model checks.** Real SDK code runs through every reachable state of bounded sessions: **5.15 million** Python core states (up to two faults, 13/13 mutants), **565,424** Python Lockstep worlds in the gate (17/17 mutants, plus **13,621,815** worlds and **36,363,645** transitions with two faults on `9ae9aa6`), **1,862** Python Rounds worlds (R1–R9, 12/12 mutants), and **36,352** compiled Rust worlds (`faults <= 3`, 3/3 mutants, [`model/`](../model/README.md)).
- **Real SDKs against the proved model.** Python and Rust owners match the compiled Lean model on **20,000** random traces (159,841 requests, 10/10 self-test defects caught). Twenty-four client and transcript oracle checks pass across Python and Rust ([`formal/ORACLE.md`](../formal/ORACLE.md)).
- **Shared tests and differential fuzzing.** Rust and Python pass the same conformance vectors. Every specification requirement maps to its checks in `conformance/requirements.json`. Differential fuzzing compares both decoders on **200,000** random and damaged frames with zero differences ([`conformance/`](../conformance/README.md)).
- **Real faults and soaks.** On the December 2026 SDKs (`c07127c` and `93fa84a`), **9,690** real-process trials ran across Unix domain sockets and TCP ([protocol 10](../benchmarks/fault-campaign/README.md#results-of-protocols-10-and-11): 4,560, E1–E8), Zenoh ([protocol 11](../benchmarks/fault-campaign/README.md#results-of-protocols-10-and-11): 960, E1–E4, Z1–Z2, 840/840 network-only recoveries), and private pipes ([protocol 12](../benchmarks/fault-campaign/README.md#protocol-12-pipes-and-bounded-soaks-on-the-december-2026-sdks): 4,170 plus **9 bounded soaks totaling 6.6 million calls** with +0.00% Rust–Rust and Python–Python RSS growth and constant open descriptors, E1–E9). Zero wrong results, zero duplicate steps, and zero false verdicts occurred.
- **Exact data with NEST.** On commit `c07127c`, **216** trials ran across eight NEST networks and seven neuron models on 1 to 8 threads. Both Python and Rust hosts matched NEST's internal recorder bit for bit: **66,165,804 spikes** (**5,071,542** off-grid float64 offsets) and **172,713,600** float64 membrane-potential samples ([content protocol 5](../benchmarks/nest-campaign/README.md#results-of-content-protocol-5)).

## What NCP 2 does not do

- It does not check what a result means. Units, value ranges, and clocks belong to each application's contract.
- Without a key, it does not prove who sent a message. With a key that both sides share, every frame carries an HMAC that only a holder of the key can make. Pipes and local sockets rely on the operating system's access control. Across untrusted networks, TLS with certificates on both sides, or the [Zenoh binding](../bindings/zenoh/README.md) with mutual TLS and access control, is needed. Commands to physical machines need their own signed authority, which Haldir adds.
- It does not make several owners agree on one decision. The [design record](design/NCP-2-DESIGN.md#11-coordination-across-sessions) explains which patterns work across sessions and which need other tools.
- A session does not survive a crash of its owner. The client learns which call is uncertain and opens a new session. For a simulation that steps through ticks, the [lockstep profile](../spec/NCP-2-LOCKSTEP.md) lets the new session tell the client whether its last step ran.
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
