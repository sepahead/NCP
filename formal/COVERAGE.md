# Operational proof coverage

A start and a reply are different events. Stop a worker after entry but before it encodes a reply.
The application can have changed state even when the client receives nothing.
The worker must not offer the previous chain as evidence of no start.

[Supplement.lean](Supplement.lean) states the operational claims. [SafetyAudit.lean](SafetyAudit.lean) binds each claim to its proof.
The [original statements](Statements.lean) still describe atomic exchanges, client traces, admitted chains and two profiles.
These models do not certify the SDKs, a clock, a deployment, hardware, or a physical action.

## How to use this map

1. Match the operation below to its model and preconditions.
2. Read the exact proposition before relying on its conclusion.
3. Compare the implementation with the named checks in [test_oracle.py](test_oracle.py).
4. When behavior changes, review the model, statements, examples and discarded information together.

A proof covers arbitrary values of its quantified types. An executable comparison covers only the supplied cases.
The new comparisons use Python. `test_owner_ledger` also runs Rust on the same files.
`test_receipts_in_both_directions` compares Rust and Python with each other and with Lean.
The [original comparisons](ORACLE.md) with both SDKs remain separate.

## One worker per opening

[Worker](NCP2/Worker.lean) and [its proofs](NCP2/WorkerProofs.lean) separate validation, entry, return and abandonment.
A turn is one indivisible state change. Two workers can interleave their turns in any order.
One worker cannot execute two turns simultaneously. The SDK must enforce this exclusion through commit, including on reentry.
The model does not prove a mutex implementation or assume that all waits end.

| Claim | Result and boundary | SDK check |
| --- | --- | --- |
| `ReservationBeforeStart` | Only a successful check of a reserved call enters execution. While occupied, another offer cannot take the reservation. From a valid opening, each entry has a predecessor chain, even without a reply. With distinct roots and A3 on both prefixes, another chain cannot contain or admit this request. | `test_staged_worker`, `test_validation_is_not_entry` |
| `InterleavedStarts` | Project any interleaving onto one opening. The effects equal that worker's local trace. No sequence has two entries or both entry and a named negative verdict, in either order. | `test_staged_worker` |
| `CommitOrRetire` | A finished call keeps the matching response. A copy gets that same response even after a stop. Failure or invalid output gives `unknown`, not a decline. Abandonment emits nothing, permanently. | `test_staged_worker` |
| `AtomicCallAgreement` | For a legal, known application call, the staged terminal response agrees with the original `step` and `admit`. This comparison does not predict a result at reservation time. | `test_staged_worker` and the original [owner comparison](../model/conformance.py) |
| `VersionAndLoss` | Closure of a pending request gives `unknown`. A foreign-version notice cannot give `notRun`. A lossy client ignores it. | `test_notice_version`, `test_unmatched_and_closed` |

Each worker key must denote one opening, not a reusable session identifier.
The proof uses the [exchange assumptions](../spec/NCP-2.md#77-properties), including fresh opening nonces for distinct roots.
A busy offer represents no admission. A blocked caller can offer its request again after commit.
The model does not prescribe queue order. `other` omits the individual rejection codes.
The staged model treats a decoded request as an immutable value. Relating its equality to a wire identity requires A3 and faithful decoding.

`emit` makes a response available, not delivered. Named verdicts concern the request paired with that response.
For receipt matching and nameless notices, see `ClientTruthfulAcrossRestarts` and `NamelessReplaySafe` in the [original audit](README.md#the-48-claims).
The staged model does not compose all bindings and clients into one distributed execution.

## Checkpoints and recovery

[Checkpoint](NCP2/Checkpoint.lean) and [its proofs](NCP2/CheckpointProofs.lean) refine the [Lockstep model](NCP2/Lockstep.lean).
A reservation can fail validation without starting. A successful entry allocates the next tick and request identity.
A concurrent monitor still reports the prior clock. A checkpoint is unavailable during validation or execution.
The finish action supplies the digest if available. A failure does not erase a start.

| Claim | Result and boundary | SDK check |
| --- | --- | --- |
| `CheckpointProjection` | Project after any action list or run the same actions without start records and saved counts. All visible fields agree, even for an invalid operator choice. | `test_checkpoint_cut` |
| `CheckpointCut` | For permitted traces, every archived count is at most the number of starts. The inequality is strict with a callback in flight. Retaining any such older history violates the restart premise. | `test_checkpoint_cut` |
| `RecoveryNegative` | Start at a sound, quiescent checkpoint. After permitted actions and a successful recovery take, `notRun` implies equality of the entire start list with the saved prefix. | `test_checkpoint_cut` |

The history choice is an operator input, never a comparison against a proof-only count.
Save application state and clock under the same exclusion. Use fresh history without separate evidence that the checkpoint accounts for every start through restart.
This includes failed calls and calls already in progress at a monitor read.
The model does not prove that a copy is independent, that storage is durable, or that a process recorded every entry.

[The interrupted example](SafetyControls.lean) starts request 7, observes tick 0 and loses the process before return.
Restoring the old checkpoint with its history gives a false `notRun`. With fresh history the result is `unknown`.
The first trace violates the retention premise. The [original indistinguishability result](README.md#can-an-unavailable-observation-change-a-decision) also remains in force.

## Rounds data and ownership

[RoundData](NCP2/RoundData.lean) and [its proofs](NCP2/RoundDataProofs.lean) refine the [reservation model](NCP2/Rounds.lean).
One packet carries a member, fresh opening token, round, request identity, abstract body and an ordered list of byte lists.
A reservation fixes its input. Only the matching add releases its wait.

| Claim | Result and boundary | SDK check |
| --- | --- | --- |
| `OrderedPayloads` | A ready batch contains exactly the occupied packets. Each packet came from a submission for this round. The distinct members follow roster order. The identity projection equals `Rounds.inputs`, and no reservation is waiting. | `test_round_payloads` |
| `OpeningMembership` | A delayed release removes bindings only for that opening. A second submission cannot overwrite any part of an occupied slot. | `test_round_payloads` checks packet ownership. The stale-release case is a [closed control](SafetyControls.lean). |

The model starts after feature, operation and schema checks. It assumes immutable packet data and unique opening tokens.
Deadlines are events, not real clock readings. Closing and applying a batch are atomic in the underlying projection.
The proofs do not cover abort cleanup, waiters, zero-copy buffer lifetimes, array layout validation, or delivery of missing replies.

## Optional application receipts

[Receipts](NCP2/Receipts.lean) and [its proofs](NCP2/ReceiptsProofs.lean) concern a separate application contract, not standard Rounds revision 3.
The contract dedicates `reconcile` to the `round.receipts` feature.
The model starts after the client and owner check the contract, negotiated grants, member and request shape.

| Claim | Result and boundary | SDK check |
| --- | --- | --- |
| `ReceiptEvidence` | A wrong pin cannot reserve or read another member's receipt. Pending requires the exact live key. A committed answer identifies an earlier successful publication of a ready batch containing that member's request. If supplied, bytes come from that member's retained output. | `test_receipts_in_both_directions` |
| `ReceiptRetention` | The journal contains exactly the latest K successful publications, newest first. For M roster members and B bytes per member, at most K × M rows and K × M × B encoded bytes remain. Queries do not change the journal. Release cannot remove a committed receipt. Failure clears pending status without publishing. | `test_receipts_in_both_directions` |

The launcher must bind the channel to a member independently of any client assertion.
The same contract and history apply throughout one run. Use the original pending frame identity, not an identity from the step body.
A restart requires an empty journal and a fresh history. A wrong history, absent key or eviction gives `unknown`, never a negative execution verdict.
The opening token can change without changing the pinned member.

A success event supplies a complete map of immutable encoded results. A missing or invalid batch instead requires the failure event.
A release that orphans a collecting slot stops the batch. A lookup during application still sees pending status.
The SDK checks limits including an extra staging batch. The proof bounds stored rows and encoded bytes, not the encoder, staging allocations or total memory.
The model omits negotiation, authorization infrastructure, typed result validation and response delivery.
Publication is not durable storage or evidence of external completion. A lookup is not a retry.

## Owner recordings

[Ledger](NCP2/Ledger.lean) and [its proofs](NCP2/LedgerProofs.lean) check one owner session identifier across nonce-bearing openings.
Each input is a received request or a sent admitted response paired with its request. Kept replays are included.
The model checks eligibility at receipt, matches the current tip at admission, then applies [the original scan](NCP2/Transcript.lean) to each reconstructed chain.

| Claim | Result and boundary | SDK check |
| --- | --- | --- |
| `OwnerOccurrences` | Consistency requires equal numbers of received occurrences and answers for each request. One reply cannot discharge two owner arrivals. | `test_owner_ledger` |
| `AllOpeningsClosed` | Complete means at least one chain, distinct opening nonces, and a successful close on every chain. The reconstructed rows contain exactly the observed admitted pairs, ignoring multiplicity. | `test_owner_ledger` |

This is not a raw file verifier. It omits nonadmissions, client retry grouping, unselected client observations, framing, direction, timing and integrity checks.
It makes no claim about legacy version 1 recordings without a nonce. Such evidence cannot establish distinct roots by nonce freshness.
A complete recording does not prove that the recorder told the truth or that any application effect persisted.

## Bounds and local opt-ins

[Options](NCP2/Options.lean) and [its proofs](NCP2/OptionsProofs.lean) model selected decisions, not new core rules.

| Claim | Result and boundary | SDK check |
| --- | --- | --- |
| `ReceiveBounds` | The service maximum covers 65,536 bytes and every supplied legal bound, up to 67,108,864. A decoded frame must also fit the current opening, or 65,536 if absent. | Model [boundary control](SafetyControls.lean). No live service oracle. |
| `LeaseWindow` | Both owner readings must be in the half-open interval for the same session, nonce and grant. Expiry between validation and invocation gives `unknown`. | `test_lease_window` |
| `QueueDiscipline` | Count and byte limits include the active call. Cancellation affects only waiting tickets and preserves order. Terminal release seals an empty queue against all subsequent actions. | `test_queue_budget` |
| `RouteSelection` | A selected offer meets capacity, location, protection and credential-label checks. Every earlier offer was ineligible. | `test_route_policy` |
| `WaveBarrier` | With distinct registrations, each tick dispatches each owner at most once. A failed wave excludes later waves and fences later ticks. Kernel failure excludes worlds. | `test_wave_barrier` |
| `OrderedContributions` | World inputs retain the order of declared edges and the sample at each source. Adjacent observation windows meet without a gap for a fixed lag shorter than a tick. | `test_wave_barrier` checks fan-in order. Window arithmetic is a model result. |

The input `decoded` represents successful validation, not a proof of the decoder, verification order, or preallocation limits.
The caller supplies a negotiated grant, integer owner clock samples, unique tickets and the encoded size charge.
No proof bounds time between the last sample and a callback, finish time, or peak memory.
Route facts come from a deployment manifest. They cannot certify actual locality, credentials, link protection, availability or speed.

A plan supplies the wave partition and a Boolean receipt check per registration.
The model abstracts receipt validation, launch failure, hidden shared state and concurrent scheduler entry.
Dispatch is not evidence of a remote start. A wave failure cannot undo earlier calls or prevent a peer in the same wave from running.
Ordering does not make arbitrary simulations deterministic.

## Changing a claim

Review the [source inventory](reviewed-sources.sha256), the [axiom reports](expected/safety-axioms.txt) and the [adverse diagnostics](expected/reject-safety.txt).
The [checker](check_formal.py) requires a specific false example and a failure inside a named symbolic proof for each of 20 changes.
Five [receipt examples](ReceiptControls.lean) have their own [diagnostics](expected/reject-receipts.txt).
A missing control, unrelated error, or resource failure cannot substitute for either check.
These targeted checks are separate from the unchanged [48 by 51 matrix](README.md#proofs-affected-by-each-mutant).
Run the [formal commands](README.md#commands) after reviewing the exact changed sources and reports.
