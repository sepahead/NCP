# Moving the consumers to NCP 2

The initial plan dates from 26 October 2026. NCP 1 left `main` on 26 December. The original Git objects and the tags `v0.8.0`, `sdk-v1.0.0` and `sdk-v1.0.1` remain available. This is not evidence that every consumer has moved.

## Current consumer inventory

### Revision 8 adoption

These application builds select the same [NCP SDK source](https://github.com/sepahead/NCP/commit/52716db0f7448b1caf7ddc1bb9ddd788d34f69a0), `52716db0f7448b1caf7ddc1bb9ddd788d34f69a0`. It provides Python `2.0.0rc8` and Rust `2.0.0-rc.8` on wire `2`. The [later gate fix](https://github.com/sepahead/NCP/commit/3fd3bcefc8270ad4ce780dc9da57f1667e02d844) did not change either core implementation. A documentation commit is not a reason to repin a simulator.

| Application source | Check on the selected component | Where the result stops |
| --- | --- | --- |
| [CREBAIN `89ef72f`](https://github.com/sepahead/crebain/tree/89ef72fe93ef155a39794dee6f580e0a23848308/integrations/ncp2-nest-controller) | Resolve the Rust body and check the actual Python source before starting NEST. Both NEST 3.10.0 and 3.11.0 passed 600-step simulations and the [four route layouts](https://github.com/sepahead/crebain/tree/89ef72fe93ef155a39794dee6f580e0a23848308/integrations/ncp2-routes). | This does not switch the desktop, city or sensor integrations to wire 2. The body is a simulator. |
| Engram `836a6239` | The standalone `packages/ncp2-nest` service checks the complete package roster and loaded modules. The native launch tests passed locally on 3.9, 3.10.0 and 3.11.0. Contract `1.1.0` selects 3.11.0 explicitly. | The implementation needs access to the application source. The backend, older NEST package and Host API remain separate. Local tests do not establish a hosted build. |
| [Prisoma `1c17022`](https://github.com/sepahead/prisoma/tree/1c17022f0223039945e70905a276ae9ba7db170c/crates/ncp-loop-capture) | `prisoma-ncp-loop-capture --version` reports the linked Rust verifier. All four earlier loop captures produced unchanged journals. The importer rejects one session presented as two controllers. | Offline capture, not control. The [regenerated evidence](https://github.com/sepahead/prisoma/commit/f1e17526c90fc20979a942685ac8f962bbf876cf) does not promote a release. The observer and the modular transcript remain separate. |

**Check the opening, not just the lock.** Follow the [application checks](../../scripts/README.md#check-an-application). Reject wrong package versions, stale builds, a path override or an unknown application contract. A wire-2 handshake is not a certificate of which SDK is running.

### Before the migration

On 27 December 2026, the following components selected NCP 2 at `51de40f4ba00d39da3d9f55898903bb7bde256dd` (Python `2.0.0rc7`, Rust `2.0.0-rc.7`). These are source observations **before** the revision 8 update, not deployment claims. A project can have more than one NCP family in independent packages.

| Consumer revision | Component selecting NCP 2 | Separate paths, not covered by that selection |
| --- | --- | --- |
| [CREBAIN `4fd1979`](https://github.com/sepahead/crebain/tree/4fd1979359bce692c37ec8e39d22e6282d778383/src-tauri/crates/ncp-simulation) | The Rust body and closed-loop host pin the core. The NEST controller loads a Python SDK supplied by the caller. Check that source separately. | Desktop and headless features retain wire 1.0; the city and ground-sensor integrations retain `ncp-local`. |
| Engram `6f631b6c` | `packages/ncp2-nest`, a standalone Python NEST owner, has its own exact source roster. | The vendored workspace, `backend/neurocontrol`, older local package and Host API are not this NCP 2 adapter. |
| [Galadriel `e0f6cee`](https://github.com/sepahead/galadriel/tree/e0f6ceee8b2e5d81b32687395dec7f627f20ce99/crates/galadriel-local-adapter) | The independent adapter selects the core with `ncp-loop`. Its default library does not link it. | The root workspace's `ncp` and `ncp-live` use wire 1.0. A record-only assessment has no command authority. |
| [Prisoma `5ec5260`](https://github.com/sepahead/prisoma/tree/5ec526038355c8dcf3582fa33ba18662bb59a501/crates/ncp-loop-capture) | The loop importer verifies recorded runs. It does not control them. | The older observer is a wire-1.0 program. The sensor bridge and modular transcript use `ncp-local`. |

[Haldir `221c045`](https://github.com/sepahead/haldir/tree/221c0455bc732854ff0e5279b221bb83bfc44152) selected the wire-1.0 candidate. Its [experimental NCP 2 branch](https://github.com/sepahead/haldir/pull/35) at `93c3373` did not establish an NCP 2 dependency on `main`, a lineage transition or actuator authority. Cortexel listed a planned integration, not a runtime adapter. `pid-rs` can analyse a recorded experiment without acting as an NCP peer.

### From revision 7 to revision 8

Keep the full Git revision in the application. Resolve the actual feature graph using the application's own manifest and lockfile. Check the loaded module or the executable from that build, not a developer's default installation. Verify the implementation names **and** the application and contract in the opening records. A stale executable can still answer a wire-2 request.

- Do not restore an opening. A monitor sample is not a checkpoint. See [Lockstep rule 5.7](../../spec/NCP-2-LOCKSTEP.md).
- The Rust body-only `Rounds` callback rejects inputs with attachments. Use `rounds::with_frames` for typed commands. The request's own bytes, not another request's indices, define its arrays.
- In both SDKs inspect the pending identity and verdict after a split call is abandoned. A missing answer is not a local refusal.
- A session identifier need not identify one opening. Inspect `verify_with_openings` for individual chains. NCPT file versions 1 and 2 can both contain NCP 2 frames. Only the historical single-opening version 1 case can lack an opening nonce.
- [Checked calls](checked-calls.md) need explicit agreement. Under [pre-opening selection](../../bindings/iceoryx2/README.md), failure does not transfer a pending exchange to another route.

## 1. Original inventory of NCP 1

The following inventory is historical. It explains why the work was split by component. Read the [current consumer inventory](#current-consumer-inventory) for later pins.

NCP 1 has two surfaces that consumers use: the released local SDK `ncp-local` (1.0.0 and 1.0.1, under `local/`) and the unreleased wire-1.0 candidate (`ncp-core`, `ncp-zenoh`, and TypeScript `@sepahead/ncp`, at commit `2819dae`).
The counts list source references on `main` without vendored copies or documentation. They estimate scope rather than effort.

| Consumer (main) | Wire-1.0 candidate | Local SDK | Change rules |
| --- | --- | --- | --- |
| CREBAIN (`61a2884`) | The application (`src-tauri`) and `src-tauri/crates/ncp-headless`, behind the `ncp` feature: 135 `ncp_core::`, 4 `ncp_zenoh::`. `@sepahead/ncp` in `src/neuro` and the build scripts: 30 references | `src-tauri/crates/ncp-simulation`, the native responder that owns the simulation kernel, on 1.0.1: 5 `ncp_local::`. The force-city and ground-sensor integrations on 1.0.0 at `c0465d4`: 55 `ncp_local::`; their certificates bind that exact dependency | unsigned commits; agents may merge |
| Galadriel (`9514ca1`) | `crates/galadriel-ncp` (features `ncp`, `ncp-live`) and three uses in `galadriel-cli`: 21 `ncp_core::`, 8 `ncp_zenoh::` | `crates/galadriel-local-adapter` on 1.0.1: 8 `ncp_local::` | signed branch, pull request, squash merge; release records bind the lockfiles |
| Prisoma (`f2c507e`) | `crates/ncp-observer`: 11 `ncp_core::`, 1 `ncp_zenoh::` | `crates/ncp-local-capture` on 1.0.1: 12 `ncp_local::`. The Agent Bridge (`crates/agent-bridge-python`) and the modular transcript (`integrations/ncp-transcript`, Python, `c0465d4`) | agents may push to `main`; the capability matrix and release candidate bind sources |
| Haldir (`49c03ac`) | `crates/haldir-ncp10` (feature `real-ncp`) and `crates/haldir-transport-zenoh`: 21 `ncp_core::` in code | none | owner-approved, signed fast-forward only; epoch records; pinned RustSec snapshot |
| Engram / Paper2Brain (`91b7bc6`) | a vendored copy of the wire-1.0 workspace in `ncp/`, and its Python protocol module (`backend/neurocontrol`): 13 references | none | push to `main`, no pull requests; hosted CI is blocked by the spending limit, so gates run locally |

## 2. What NCP 2 offers in their place

| NCP 1 use | NCP 2 equivalent | Gap |
| --- | --- | --- |
| `ncp-local` lockstep client and owner | `ncp::Client` and `ncp::Owner` in the Rust package `sepahead-ncp-core` (library `ncp`) and the Python package `sepahead-ncp` (module `ncp`): one round trip per call, the acknowledgement in the next request | none: both SDKs bind pipes and child processes, Unix sockets, and TCP |
| Typed messages of the wire-1.0 candidate | NCP 2 frames: JSON region, attachments, digest identity; operations and streams named by a contract document | each consumer writes its own contract; no generated types |
| Zenoh transport (`ncp-zenoh`) | the Zenoh binding of specification 9.2: the optional packages in [`bindings/zenoh`](../../bindings/zenoh/README.md), Python `ncp_zenoh` and Rust `ncp_zenoh` | a session per service and session identifier, not per Zenoh key family; mutual TLS and access control in the Zenoh configuration |
| Sensor streams | NCP 2 streams: sequenced, hash-chained, loss reported (`Publisher`, `Subscriber`) | none |
| Transcripts | NCP 2 transcripts and their offline verifier (`Tap`, `verify`) | none |
| TypeScript `@sepahead/ncp` | none | **no TypeScript SDK** |

## 3. Order and reasons

The steps follow the design record. Within each step, the order is a suggestion.

1. **Local users.** Prisoma `ncp-local-capture`, Galadriel `galadriel-local-adapter`, and CREBAIN `ncp-simulation`. Each maps directly to the byte-stream binding. Prisoma can push to `main`. Galadriel needs a signed pull request with a refreshed license record for the updated lockfile.
2. **Former modular users.** CREBAIN's force-city and ground-sensor integrations, and Prisoma's Agent Bridge with its modular transcript. Existing certificates and evidence stay as dated records of the NCP 1 dependency. Moved code needs its own new evidence.
3. **The NCP 2 Zenoh binding**, as an optional package outside the core SDKs, built with TLS only and without QUIC (design record, decision 9). Then move former wire-1.0 users: Galadriel `galadriel-ncp` and its CLI, Prisoma `ncp-observer`, CREBAIN's application, and Haldir (which needs a new lineage epoch and an owner-approved signed fast-forward).
4. **Engram**, in agreement with its owner: replace the vendored wire-1.0 copy and its protocol module with the NCP 2 SDK. The NEST coupling in [`benchmarks/nest-campaign`](../../benchmarks/nest-campaign) already runs an NCP 2 owner inside NEST.
5. **A TypeScript SDK or a bridge**, only if CREBAIN's `src/neuro` still needs NCP after the Rust side moves.

## 4. Artifacts that must not change

Dated evidence and frozen descriptors stay byte for byte: CREBAIN's `engram.host.v1` vector and manifest, Prisoma's legacy Host API descriptor (`integrations/engram/manifest.json`), Galadriel's claim record CLM-008, and certificates binding NCP 1 dependencies.
A migration adds new files next to them and never edits them.

## 5. When a consumer has moved

- No dependency on `ncp-local`, `ncp-core`, `ncp-zenoh`, or `@sepahead/ncp` remains in manifests or lockfiles, except inside frozen artifacts.
- The consumer's own gates pass (run locally if hosted CI is unavailable) with recorded evidence.
- Consumer documentation names the NCP 2 contract that it uses.
- This migration table is updated.

When every row finishes, NCP 1 code (`local/`, `ncp-core`, `ncp-zenoh`, `ncp-ts`, `ncp-cpp`, `ncp-gateway`, `ncp-python`) leaves the main branch. Its final state stays reachable through the tag `ncp-1-archive` created by the owner. NCP 2.0 releases after its gates pass and the owner approves.

## 6. From revision 2 to revision 3 of NCP 2

Revision 3 of the specification (13 November 2026) changes the session rules (design record, [section 12](NCP-2-DESIGN.md#12-revision-3)) and the interfaces of both SDKs. A consumer of revision 2 moves in one change: its code, its pin of NCP, and its evidence.

### What changes on the wire

- Responses can have the outcome `declined`: the owner admitted the request and never executes it. `rejected` means "not admitted", and a conforming client sees it only for `open`. A rejection of any later request ends the session as possibly executed (rule 7.6.4).
- The `open` response carries a `nonce` and the `features` that the owner enabled.
- A request with `seq` greater than 0 of a session that the owner does not hold gets `ended` with `session_expired` on every binding.
- A stopping owner answers `ended` with `shutdown`.
- Optional: frames authenticated with a shared key (HMAC-SHA-256), contract schemas, and transcript version 2. A verifier still reads transcripts of version 1.

### Python (`ncp`)

| Revision 2 | Revision 3 |
| --- | --- |
| `ncp.Owner(application, contract_identity, handler, operations)` | `ncp.Owner(contract, handler)`, where `contract` is an `ncp.Contract`; a list of contracts of one application is allowed |
| Handler `validate(op, body)` and `execute(op, body)` | `validate(request)` and `execute(request)`: `request.op`, `request.body`, `request.arrays`, `request.seq`, `request.identity`, and more |
| `raise ncp.BodyInvalid(...)` in `validate` | `raise ncp.Declined(...)` |
| `ncp.Client(channel, application=..., contract=...)` | `ncp.Client(channel, contract)`; a context manager opens and closes the session |
| `channel, process = ncp.spawn(argv)` | `channel = ncp.spawn(argv)`; closing the channel ends the child |
| `ncp.Rejected` for an invalid body | `ncp.Declined`, with `code` `body_invalid` or `unknown_op`; the session goes on |
| `ncp.Ended` codes `timeout` and `closed` | `local.timeout`, `local.closed`, `local.protocol`, and `local.bad_frame`; `executed` is an `ncp.Executed` (`YES`, `NO`, `UNKNOWN`), which compares equal to `"yes"`, `"no"`, and `"unknown"` |
| `ncp.verify_transcript(path)` returns one report for each session | It returns one `Report`: `ok`, `sessions`, `streams`, and `problems` |
| `ncp.exchange` | `ncp.owner`, `ncp.client`, and `ncp.messages` |
| `ncp_zenoh.serve(...)` on the caller's thread | `ncp_zenoh.Server(...).start()` and `stop(grace)`, one thread for each session; `serve(..., stop=event)` still blocks until the event is set |

### Rust (`ncp`)

| Revision 2 | Revision 3 |
| --- | --- |
| `Owner::new(application, identity, handler, operations, max_bound)` | `Owner::new(contract, handler)`, then `with_max_bound`, `with_key`, `with_observer`; `Owner::with_contracts` for several contracts |
| `Handler::validate(&mut self, op, &Decoded) -> Result<(), String>` | `validate(&mut self, &Request<'_>) -> Result<(), Invalid>`; `declined("why")` makes the error |
| `Handler::execute(&mut self, op, &Decoded) -> Result<Reply, Box<dyn Error>>` | `execute(&mut self, &Request<'_>) -> Result<Reply, AppError>`; `request.body`, `request.op`, `request.owned_arrays()` |
| `Client::new(channel, application, identity)` | `Client::new(channel, &contract)` |
| `let (channel, child) = spawn(command)?` | `let channel = spawn(command)?`; dropping it ends the child |
| `Error::Rejected` for an invalid body; `Error::Ended { code, executed: &str }` | `Error::Declined { code, detail, body }`; `Error::Rejected` only for `open`; `Error::Ended { code, executed: Executed, detail, body }`; `Error::Usage` |
| `Channel::receive -> Result<Vec<u8>, Error>` | `-> Result<Vec<u8>, ChannelError>` (`BadFrame`, `Timeout`, `Closed`) |
| `transcript::verify(path)` | `transcript::verify(path, key)` returns one `Report` |
| `ncp::exchange` | `ncp::owner`, `ncp::client`, and `ncp::messages` |
| `ncp_zenoh::Server::run` on the caller's thread | `Server::declare` serves each session in its own thread; `Server::stop(grace)` |

### Consumers of revision 2

| Consumer | Uses | State |
| --- | --- | --- |
| CREBAIN | The native simulation and its closed loop (`src-tauri/crates/ncp-simulation`, Rust, pinned at `3b51a1b`) and the NEST controller (`integrations/ncp2-nest-controller`, Python) | Moves to revision 3 with a new pin |
| Prisoma, Galadriel, Haldir, Engram | NCP 1 surfaces (section 1) | Move directly to revision 3, in the order of section 3 |

## 7. From revision 3 to revision 4 of NCP 2

Revision 4 (13 November 2026) closes the findings of the design record, [section 13](NCP-2-DESIGN.md#13-revision-4). A consumer of revision 3 moves its pin and, where it uses the interfaces below, its code.

### What changes on the wire

- A response that names no request (`bad_frame`, `shutdown`) carries `{"session": S, "kept": K}` when the owner holds a session. A client trusts it only when both match. On Zenoh, the client ignores it.
- A request of another protocol version gets `rejected` with `wrong_protocol`, regardless of its other members.
- An array shape has at most 32 dimensions.
- A client refuses an `open` response without a valid nonce, so a revision-2 owner cannot open a session with it.
- Lockstep profile revision 2: feature parameters and `ncp.tick` carry `request`. Only the latest session that requested the feature can step.

### Python (`ncp`)

| Revision 3 | Revision 4 |
| --- | --- |
| `ncp.Ended` | Also `request`: the identity of the request that `executed` is about |
| `ncp.LockstepClient.uncertain`: the tick | `(tick, request identity)` |
| `ncp.Lockstep(handler, ops, tick=..., state=...)` | Also `request=`: the identity that produced a restored tick; `holder` names the session that can step |
| `ncp.TlsConfig` for a client without `server_name` | A client needs `server_name`: `ValueError` otherwise |
| `ncp_zenoh.Server(session, service, make_owner)` | Also `key=`: the server checks every frame with it; each owner needs the same key |

### Rust (`ncp`)

| Revision 3 | Revision 4 |
| --- | --- |
| `Error::Ended { code, executed, detail, body }` | Also `request: Option<String>` |
| `LockstepClient::uncertain: Option<u64>` | `Option<(u64, Option<String>)>` |
| `lockstep::Clock { tick, state }` | Also `request` and `holder` |
| `ncp_zenoh::ServeOptions`, which was `Copy` | Also `key: Option<Key>`; `Clone`, no longer `Copy` |
| — | `messages::foreign`, `frame::elements`, `frame::MAX_RANK` |

### Consumers of revision 4

State on 14 November 2026. Each pin names the NCP commit of the NCP 2 core that the consumer uses.

| Consumer | On NCP 2 | Still on NCP 1 |
| --- | --- | --- |
| CREBAIN | The native simulation and its closed loop (`src-tauri/crates/ncp-simulation`, pin `2e24ef5`) and the NEST controller (`integrations/ncp2-nest-controller`), on `main` at `a1df34c` | The application (`src-tauri`, feature `ncp`) and `ncp-headless` on the wire-1.0 candidate; `@sepahead/ncp` in `src/neuro`; the force-city and ground-sensor integrations on `ncp-local` 1.0.0 |
| Prisoma | The loop capture (`crates/ncp-loop-capture`, pin `2e24ef5`), on `main` at `6d5dde0` | `crates/ncp-observer` on the wire-1.0 candidate; the Agent Bridge and the modular transcript |
| Galadriel | The local adapter, which assesses CREBAIN loop runs (`crates/galadriel-local-adapter`, feature `ncp-loop`, pin `2e24ef5`), on `main` at `20ddc41` | `crates/galadriel-ncp` and its CLI on the wire-1.0 candidate |
| Haldir | None | `crates/haldir-ncp10` and `crates/haldir-transport-zenoh` on the wire-1.0 candidate |
| Engram | None | The vendored wire-1.0 workspace and its protocol module |

The remaining NCP 1 users share the wire-1.0 message families: sensor streams, advisories, and commands. They move together once NCP 2 contracts or profiles for those families exist (section 3, step 3).
Haldir's NCP pin lies inside the protected boundary of its signed lineage epoch 21. Moving it needs an epoch-22 transition, which the owner delivers, and a design of the Gate's commander lease over NCP 2, which has no authority machine.

## 8. From revision 4 to revision 5 of NCP 2

Revision 5 (14 November 2026) closes the findings of the design record, [section 14](NCP-2-DESIGN.md#14-revision-5). No consumer of revision 4 serves the lockstep profile or a contract with `ncp.schema`, so none must move its pin for these findings. A program that serves either moves.

### What changes on the wire

- `additionalProperties` no longer applies to members whose names start with `ncp.` (section 11.1). An owner of revision 5 admits a body with such a member that a closed schema of revision 4 declined.
- Lockstep profile revision 3: no message changes. The owner names the holder by its opening, so a copy of an earlier `open` no longer gives that opening the ticks again.
- The conformance vectors say revision 5, and `spec/ncp2-rules.json` names the revision.

### Python (`ncp`)

| Revision 4 | Revision 5 |
| --- | --- |
| `ncp.OpenInfo(session, contract, run, features)` | Also `nonce`: the nonce of the opening |
| `ncp.Request(op, body, arrays, seq, session, identity, contract, run, features)` | Also `nonce`: the nonce of the opening of the session |
| `ncp.Lockstep.holder`: a session identifier | The nonce of the opening that holds the ticks |
| `ncp.contract.check` with `additionalProperties` | Members whose names start with `ncp.` are exempt; `ncp.contract.RESERVED` |

### Rust (`ncp`)

| Revision 4 | Revision 5 |
| --- | --- |
| `OpenInfo { session, contract, run, features }` | Also `nonce: &str` |
| `Request { op, body, seq, session, identity, contract, run, features, decoded }` | Also `nonce: &str` |
| `lockstep::Clock::holder`: a session identifier | The nonce of the opening that holds the ticks |
| — | `contract::RESERVED` |

The Rust core also depends on `getrandom` 0.3.4. The lockfile of the Zenoh binding already holds it. The NCP 2 crates of the consumers (CREBAIN's `ncp-simulation`, Prisoma's `ncp-loop-capture`, and Galadriel's local adapter) add it when they move their pins, with `r-efi`, `wasip2`, and `wit-bindgen`, which only UEFI and WASI targets build. The core panics if the generator of the operating system fails, instead of using a weaker source.

### Contract upgrades

A contract's identity is the digest of its exact bytes, so a corrected word in a description is a new contract. Keep the document that the identity covers to names and schemas, and publish the prose next to it. To change a contract, let the owners accept both the old and the new contract first (rule 7.1.4.2), then move the clients. For streams, move the subscribers first, then the publishers.

### Open work after revision 5

The advisory review of revision 4 proposed this work, in this order:

Before the tag, the owner decides which parts it freezes. The review recommends a tag for the exercised core (frames, messages, the exchange, the byte-stream binding, transcripts, and contract identity), with sections 8, 9.2, and 11.1 and both profiles marked provisional, because no consumer uses them yet.

1. Lockstep: move takeover to an in-session request with an owner-issued term so replayed `open` frames take nothing (rule 7.1.8), and model-check both profiles before freezing. Revision 6 completed this for Lockstep (section 9). December 2026 added exhaustive model checking (`model/rounds.py`, `rust_model_check.rs`) and Lean 4 proofs for both Lockstep and Rounds.
2. Machine-readable decline reasons: a code for state-based refusal and a `reason` member.
3. A stream profile for sensors and advisories: stream type in the stream identifier, live stream announcements, start and liveness signals, time, and one key per publisher. Galadriel's `galadriel-ncp` is its first subscriber.
4. An authority profile for commands: the body owns the session, the Gate acquires a term-bound lease and token, each response reports remaining lease time, and ESTOP uses its own session. CREBAIN's application and Haldir (epoch 22) follow.
5. A Zenoh fault campaign and benchmark, plus re-running campaigns on the tagged revision (completed on `c07127c` for protocols 6, 10, 11, NEST content 5, and Zenoh).
6. A principal convention: one key and one service per pair of programs whose frames must stay distinct. Revision 6 defines this in section 13.2. Passing the transport peer identity to the application remains open.

## 9. From revision 5 to revision 6 of NCP 2

Revision 6 (15 November 2026) closes the findings of the design record, [section 15](NCP-2-DESIGN.md#15-revision-6). Its wire changes touch only the lockstep profile and `ncp.` feature operations. No consumer uses either yet, so no pin must move.

### What changes on the wire

- Feature operations (section 15, rule 3): an operation `F.N` of an enabled feature `F` routes to its profile. In every other session, the owner answers `declined` with `unknown_op`. A `declined` body may carry members starting with `ncp.`.
- Lockstep profile revision 4: `open` reports `{"tick", "state", "request", "term"}` and takes nothing. A stepping client sends `ncp.lockstep.take` with `{"term": E}` before its first step, and the response carries the final clock. A declined take or holder check carries `{"ncp.lockstep": {"term": E}}`. A profile-revision-3 client never takes the ticks, so the owner declines its steps. A revision-4 client ends a session with an owner that reports no term.
- The owner leaves out `ncp.` members of a `declined` body that would not fit the session bound, and refuses an `open` whose response would not fit 65,536 bytes (rules 7.3.12 and 7.1.5).

### Python (`ncp`)

| Revision 5 | Revision 6 |
| --- | --- |
| `ncp.Lockstep(handler, ops, tick=..., state=..., request=...)`: `open` takes the ticks; the state digest starts as `None` | `open` reports; `ncp.lockstep.take` takes them; also `term`, `term=` to restore it, and `clock()`. Without `state=`, the digest starts as the application's `state()`. `tick` and `term` are at most 2**53 − 1 |
| `ncp.LockstepClient(client)` reads the report | Also takes the ticks; also `request`, the request that produced the tick, `term`, the term that the owner told last, and `take()`, which takes the ticks again in the same session |
| `LockstepClient.recover(client)`: verdict from the report, by the tick; `ProtocolError` without a verdict | Verdict from the take, by the whole clock: `ncp.lockstep.judge`. Without a verdict, it returns `Executed.UNKNOWN`; with every verdict, it goes on in the new session. If the take is declined, it ends that session and raises |
| `LockstepClient.step` after an `ok` without the tick: `ProtocolError` | Ends the session and raises `Ended` with `local.protocol`, executed `YES`; so does a take or a step whose clock lacks a member |
| — | `ncp.lockstep.take(client, term=None)`, which returns the clock and the new term, `ncp.lockstep.report(client)`, `TAKE`, `TAKE_ATTEMPTS`, `MAX_TERM`, `MAX_TICK` |
| — | `ncp.messages.feature_of(op)` |
| A handler's `Declined(detail, body=...)`: the owner kept only `detail` | The owner also keeps the members of `body` whose names start with `ncp.` |

### Rust (`ncp`)

| Revision 5 | Revision 6 |
| --- | --- |
| `lockstep::Clock { tick, state, request, holder }` | Also `term` |
| `LockstepClient { tick, state, uncertain }` | Also `request` and `term`; `new` also takes the ticks; `take()` takes them again in the same session |
| `LockstepClient::recover`: `Error::Usage` without a verdict | `Ok(Executed::Unknown)` without a verdict; with every verdict, it goes on in the new session. If the take is declined, it ends that session and fails |
| `LockstepClient::step` after an `ok` without the tick: `Error::Usage`, whose `executed()` is No | Ends the session and returns `Error::Ended` with `local.protocol`, executed Yes; so does a take or a step whose clock lacks a member |
| `Lockstep::new`: the state digest starts as `None` | The application's `state()`; it panics if that digest does not have 1 to 128 characters |
| — | `lockstep::{TAKE, TAKE_ATTEMPTS, MAX_TERM, MAX_TICK, Known, take, judge}`; `take(client, term)` returns the clock and the new term; `judge` returns `Executed`; `Lockstep::restored(stepper, ops, tick, state, request, term)` |
| `Invalid::{Declined, Failed}` | Also `Invalid::DeclinedWith`, made with `declined_with` |
| — | `messages::feature_of` |

### Open work after revision 6

An advisory design review of revision 6 (16 November 2026, read-only, not certification evidence) found no defect in the exchange. It ranks the work that the remaining consumers need, in this order:

1. Decide freeze scope before tagging (owner action). The review recommends freezing sections 3 to 7 (without 6.3), section 9.1 rules 1 to 9, sections 10, 12, 14, and 15, section 11 (without 11.1), and the authentication-code placement rules of section 13.2. Streams (sections 6.3 and 8), the Zenoh binding, schemas, key/TLS guidance, and both profiles stay provisional with their own revisions. Revision 7 added the required forward-compatibility rules (unknown transcript header fields, unknown non-`ok` fields, one key per address, profile revision negotiation, incompatible Zenoh key prefixes, and supported platforms).
2. Include the revision in the implementation string (`ncp-python/2.0.0rc7`, `ncp-rust/2.0.0-rc.7`). The tagged commit changes this to `2.0.0`.
3. Run the fault campaign and benchmarks on the tagged revision, and obtain an independent decoder, owner, and client by another author for the frozen parts.
4. Lockstep revision 5: add a history identity in the clock so restores to earlier clocks return no verdict instead of a false "did not run", add wire profile revision, decline reasons, and read-only reader openings. CREBAIN's world is the first candidate consumer.
5. Machine-readable decline reasons: a body member `ncp.reason` with registered names.
6. A stream profile for sensors and advisories: stream type in the identifier, start message, time, liveness, explicit gaps and drops, digest references, and announcements. First users: Galadriel and CREBAIN's world.
7. An authority profile for commands, where the body owns the session and issues a term-bound lease, and the transport peer reaches the `open` handler. First users: CREBAIN's application and Haldir (epoch 22).
8. Rounds revision 4 (originally listed as revision 3): recovery, clock, and chained round identity when consumers need many agents in one world.
9. A composition document whose identity a run names, so transcripts prove a complete record of one declared run.

## 10. From revision 6 to revision 7 of NCP 2

Revision 7 (17 November 2026) closes the findings of the design record, [section 16](NCP-2-DESIGN.md#16-revision-7). Wire changes are additive for the core exchange and breaking for both profiles (which no consumer uses yet). A core-exchange consumer needs no code change when updating its pin to `2.0.0rc7` (Python) or `2.0.0-rc.7` (Rust).

### What changes on the wire

- The code `conflict` with outcome `declined`, alongside `body_invalid` and `unknown_op`. A revision-6 client treats it as an unknown code under `declined` (not executed).
- The member `ncp.reason` in `declined` responses and in `refused` rejections of `open`, plus `ncp.reasons` on contract operations. Adding `ncp.reasons` changes a contract's identity.
- A profile declines undefined operations of its feature with `unknown_op` (rule 7.3.12).
- Implementation strings in `open` responses and transcript headers name the release candidate (`ncp-python/2.0.0rc7`, `ncp-rust/2.0.0-rc.7`).
- Lockstep profile revision 5: a client requests `{"ncp.lockstep": {"rev": [5]}}`. A revision-5 owner enables nothing for `{}`. The report carries `{"rev": 5, "tick", "state", "request", "term", "history", "take"}`, and a take `ok` body also carries `history`. Profile declines use `conflict` plus a reason (except permanently invalid bodies), and undefined feature operations return `unknown_op`.
- Rounds profile revision 3: a client requests `{"ncp.rounds": {"rev": [3]}}`, and the owner declines the round operation without the feature. The report carries `{"rev": 3, "closed": K, "history": H}`. Declines follow the codes, reasons, and facts of rule 5.1.

### Python (`ncp`)

| Revision 6 | Revision 7 |
| --- | --- |
| `ncp.Declined(detail, code=..., body=...)`: the owner always sent `body_invalid` | Also `reason=`. The owner sends `code` if it is `body_invalid` or `conflict`, and `ncp.reason`; a client's `Declined` has `.reason`. Any other code, a reason that is not a name, or an application reason that the operation's `ncp.reasons` does not list ends the session with `owner_failure` |
| `ncp.Refused(detail)` | Also `reason=`; `ncp.Rejected` has `.reason` |
| — | `ncp.Contract.reasons(op)` |
| `ncp.Lockstep(handler, ops, tick=..., state=..., request=..., term=...)` | Also `history=`: pass it only with a saved clock after which no step started; without it, the owner draws a new history identity. `Lockstep.reader()` serves the clock to openings that may only read it |
| `features={"ncp.lockstep": {}}` | `features={ncp.lockstep.FEATURE: ncp.lockstep.PARAMETERS}`, which is `{"rev": [5]}` |
| `LockstepClient` knew `(tick, state, request)` | Also `history`; `ncp.lockstep.judge` and `take` use four members. `take` raises `UsageError` in an opening whose report says `"take": false` |
| — | `ncp.lockstep.REVISION`, `PARAMETERS`, `REASONS`, and a constant for each reason |
| `ncp.Rounds(...)` served the round operation in every session | Only in a session that enabled `ncp.rounds`: `features={ncp.rounds.FEATURE: ncp.rounds.PARAMETERS}`. Also `Rounds.history`, `ncp.rounds.report(client)`, `REVISION`, `PARAMETERS`, and `REASONS` |
| Package version `2.0.0` | `2.0.0rc7`; `sepahead-ncp-zenoh` requires `sepahead-ncp>=2.0.0rc7,<3` |

### Rust (`ncp`)

| Revision 6 | Revision 7 |
| --- | --- |
| `Invalid::{Declined(String), DeclinedWith(String, Map), Failed}` | `Invalid::{Declined(Decline), Failed}`. `Decline { code, reason, detail, members }` with `DeclineCode::{BodyInvalid, Conflict, UnknownOp}`. `declined(detail)` and `declined_with(detail, members)` stay; new are `conflict(reason, detail)`, `Invalid::reason`, and `Invalid::members` |
| `Refused(String)` | `Refused { detail, reason }`, made with `Refused::new(detail)` and `.reason(reason)` |
| — | `Error::reason()`, `Contract::reasons(op)`, `messages::{REASON, reason_of}` |
| `Lockstep::restored(stepper, ops, tick, state, request, term)` | Also `history: Option<String>`, as in Python. `Lockstep::reader()` |
| `lockstep::Known` with three members; `Clock` without a history | Four members, the history last; `Clock::history`; `LockstepClient::history` |
| `{"ncp.lockstep": {}}` | `lockstep::parameters()`, which is `{"rev": [5]}`; also `lockstep::{REVISION, REASONS, report}` and a constant for each reason |
| Crate version `2.0.0` | `2.0.0-rc.7`; `sepahead-ncp-zenoh` requires `sepahead-ncp-core` `2.0.0-rc.7` |

### Open work after revision 7

This list records the revision 7 plan. For the current decision and actual results use the [release record](../release/NCP-2.0.0.md#gates-for-the-tag).

1. The earlier proposal was a partial freeze. The current target is the full feature set together. Revision 7 already includes the forward-compatibility rules requested before a freeze.
2. Both gates pass in hosted CI at the tagged commit, and another author implements a decoder, owner, and client for the frozen core. On commits `c07127c`, `9ae9aa6`, and `93fa84a` (15–16 December 2026), the following single-host studies ran; some of their targets failed, including H5, R1 and G3: comparison protocol 6, equivalent-semantics baseline, Zenoh benchmark, speed bisection run 3, fault protocols 10 (Unix/TCP), 11 (Zenoh), and 12 (pipes + 6.6M soak calls), NEST content protocol 5, NEST step-timing protocol 6, multi-agent protocol 2 (including Rust `Rounds`), and the 2-fault Lockstep model check (13.6M worlds). If the SDKs change again before the tag, those campaigns and the speed bisection must run again.
3. CREBAIN's world as the first consumer of lockstep revision 5. It already checks a tick and state digest in its own contract without a holder or recovery.
4. A stream profile for sensors and advisories, first for Galadriel and CREBAIN's world.
5. An authority profile for commands with a lease and a term. First users are CREBAIN's application and Haldir (epoch 22, an owner action).
6. Rounds revision 4: recovery of a lost request, a chained round identity, and a miss rule when consumers need many agents in one world. (Exhaustive model checking of Rounds revision 3 and Rust `Rounds` parity are already complete in `model/rounds.py`, `rust_model_check.rs`, and `formal/`.)
7. A composition document whose identity a run names.
8. An SDK verifier helper that checks each profile's "Verification" rules on a transcript.
9. Profile extensions from the revision-6 review: binding-peer-scoped readers (requiring transport peer identity in `open`), an optional `parent` field in lockstep restore reports for branch trees, a shared holder state machine across profiles, and an owner wrapper that composes pure profile functions for model checking.
10. SDK speed (resolved in December 2026): revision 3 slowed small Python calls by 1.5x (292 function calls per exchange). Commit `9df6b71` fixed the `-0` second parse and cut Python calls to 248. Commit `3d9e213` added zero-semantics-change fast paths, cutting Python calls to **162** (`35.6 µs` in bisection run 3, **0.913** times the selected median or **0.909** times the full median of pre-rev-1 protocol 2, and `34.5 µs` in comparison protocol 6) while keeping pure immutable state machines intact. Future optimizations must keep all model-check, Lean, and vector invariants and verify with a new timed run.
