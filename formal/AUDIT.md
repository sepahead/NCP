# NCP 2 formal audit, 15 December 2026

The review used the supplied 34-claim working tree at base `4adf5f1`, including its uncommitted changes.
That commit alone contains 22 claims. [Statements.lean](Statements.lean) gives the 48 current propositions.
[Audit.lean](Audit.lean) reports the axioms of their proofs. The trace results below extend the earlier README summaries.
The [core specification](../spec/NCP-2.md) is revision 7.
The prior claims concern core exchange and admitted histories. None established either profile's state transitions.

## Findings that change the interpretation

1. **Term reuse is legal.** [Lockstep rule 5.7](../spec/NCP-2-LOCKSTEP.md#5-owner-rules) permits keeping history H and omitting the saved term.
   Opening A takes term 1. Save without stepping. Restart with H and term 0. Opening B takes term 1.
   `LockstepTermReuse` proves `SafeRestarts` for the whole trace and checks both holders. Historical uniqueness of a holder for each (H, term) is false.
   A successful take increments the current term. Equal terms along an interval without a restart imply equal holders.
2. **Admission is insufficient evidence of a handler call.** The previous `Executed` predicate counted all nondeclined admissions, including failed validation.
   Rust can produce the same `owner_failure` before and after handler entry. The response alone cannot identify the branch.
   The model now separates check failure, application error and invalid result. `TerminalCalls` checks `Invoked` using the turn's behavior.
   The original conservative `Executed` test remains in force. A negative verdict excludes even a validation failure for that request.
3. **The old client was a lossy client without retries.** It ignored all mismatches and could not express stream notices.
   The revised client distinguishes the two bindings and compares the complete pending request across retries.
   The old named-only safety conclusions follow by choosing lossy delivery and zero retries.
4. **No collision assumption establishes provenance.** Matching notice fields alone cannot prove nonexecution for an invented notice.
   `StreamOrigin` requires a stopped owner with the actual session and kept response, and A3 on its log.
   Stopping models the end of input on that connection. It need not set a particular SDK flag.
5. **Exclusion gives a safety property.** [Rounds revision 3](../spec/NCP-2-ROUNDS.md#5-owner-rules) cannot guarantee elapsed time without scheduling and application assumptions.
   If a reserved request never finishes entering the round, the barrier must keep the round open even after the deadline.

## Trace results and proof checks

The proof modules classify the actual owner and client transitions into named cases.
The classifications are proved from `step` and `clientStep`. Each recorded verdict carries evidence for its source.
`Record` names its fields `request`, `verdict` and `response`. The oracle reads those same fields.

- `ClientGuards` proves that every reachable ended client has no pending request.
  Every suffix preserves the entire state, including the sequence, acknowledgement and verdict list.
  This also holds for any supplied ended state with no pending request.
  A fabricated ended state with a pending request can still process a reply.
- `RetryIdentical` bounds sends from one through the configured retry count plus one for every pending request.
  A stream has exactly one send. On every prefix without a matching named reply, the exact request and verdict log
  persist or the client ends with no pending request. This includes timeouts, blocked sends and ignored arrivals.
- `NamelessReplaySafe` proves equality of the complete lossy client states before and after removing all notices from any event list.
- `LockstepOpenReadOnly` excludes each issued reader nonce from the holder on every suffix, including after a restart.
  The proof tracks fresh nonces and excludes any live writer with the reader's nonce.
- `LockstepStepGuard` proves that ticks cannot decrease within an epoch and every start exceeds the initial tick.
  This includes traces with rollbacks. A reader or a non-holder cannot execute.
- `RoundsBarrier` preserves a partial bijection between agents and sessions.
  Every waiting agent is active and has an occupied slot. Every emitted batch starts from a nonfailed state
  with arrivals, no waiting additions and either expiry or full coverage. A ready close clears expiry.

The [generated matrix](README.md#proofs-affected-by-each-mutant) covers 51 mutations.
The earlier 47 include `restore_reuses_history`, which now weakens the history-retention precondition to permit stale snapshots.
Four additional mutations test the following obligations.

| Mutation | Defect | Required proof failures |
| --- | --- | --- |
| `restore_keeps_holder` | Restore retains the old holder. | `LockstepFence` |
| `reader_takes_holder` | Take accepts a reader. | `LockstepOpenReadOnly` |
| `rounds_keep_expired` | Finish carries the previous deadline into the new round. | `RoundsBarrier`, `RoundsReachable` |
| `rounds_rebind_session` | Reserve skips the agent and session compatibility check. | `RoundsBarrier` |

Only `propext`, `Classical.choice` and `Quot.sound` are permitted.
Compared with the earlier README table, `RejectedChangesNothing`, `ShutdownIsFinalAcrossRestarts`,
`ClientGuards`, `RetryIdentical`, `LockstepTermMonotonic` and `LockstepStepGuard` now use `propext` and `Quot.sound`.

## Branch review of the original claims

### Owner

[Model.lean](NCP2/Model.lean) projects [owner.rs](../rust/src/owner.rs) after decoding.
The order below follows `step`, `open` and `call`. The table identifies each original claim that bears on the branch.

| Branch and claims | Review |
| --- | --- |
| §§6.1, 7.3.1–2. `RejectedChangesNothing`, `HistoryFromInputs` | Rust checks request shape unless `foreign` recognizes another protocol. Lean starts at a decoded request and rejects a different protocol. It does not validate JSON, foreign envelopes or the bytes of rejection bodies. State equality concerns protocol fields and the log. It does not constrain observers or handler side effects. |
| §§7.1, 7.3.3. `StoppedBeforeOpen`, `NothingAfterStop` | Without a session, positive sequence gives expiry. Zero with another operation gives `not_open`. Open checks ack, then the supplied body verdict. Refusal on stop follows shape, contract and bound checks. Rust filters grants, encodes the response and can refuse after handler cleanup. Lean supplies a fixed policy per body, the effective bound and a nonce. It cannot show that negotiation, cleanup or random generation was correct. |
| §§7.3.4–6. `RetransmissionIdentical`, `RejectionMeansNotAdmitted`, `StaleMayHaveExecuted` | Wrong session precedes replay. The kept sequence compares request identities before end or stop. A mismatch gives conflict. Lower sequences are stale. Rust uses a residual ≤ test. Lean now also uses ≤, including malformed states with a session and no kept pair. The owner invariant excludes those states. The stale example is existential. A rejection outside the stale case excludes prior admission only in that opening. |
| §§7.3.7–9. `InOrder`, `AtMostOnce`, `Acknowledged`, `NothingAfterEnd`, `HistoryPrefix` | Gap, end, missing ack and wrong ack checks precede admission. These proofs count admitted pairs, including declines. An acknowledgement is field equality. It does not establish an actual client read. A kept terminal reply can still be replayed. Extensions preserve the log, including after stop or end. |
| §7.3.10. `ShutdownIsFinal`, `ShutdownIsFinalAcrossRestarts` | A repeated open at the next sequence is rejected before the stop check. Named shutdown requires an otherwise admissible request with the kept ack. Local exclusion uses request identity. Cross-run exclusion uses separate nonces and collision freedom. These two claims alone say nothing about nameless shutdown. |
| §§7.3.11–13. `DeclinedIsFinal`, `DeclinedIsFinalAcrossRestarts`, `ExecutionOutcomes` | Close and ping ignore body. Unknown operation, invalid body and conflict are kept declines. Rust uses contract and feature routing, schema checks, handler validation and reason checks. Lean supplies known operation, decline class and behavior. It collapses reason, detail and fallback encoding. A decline cannot execute in a later extension. Across openings the entire declined request is excluded under the stated identity assumptions. |
| §§7.3.12–13, 7.7.4. `OkIsOwnExecution`, `TerminalCalls` | A sent ok has one exact pair under local request identity. Terminal delivery now covers JSON oversize and frame oversize separately, plus all three failure classes. The size classification is input. The proofs do not calculate encoded size or infer hardware or durable effects. |
| §§7.1.5, 7.7.1, 7.7.8. `OpeningsDisjoint`, `Commitment` | A common positive request forces a common chain root. Only actual openings require separate nonces. Open itself may repeat. Commitment compares two nonempty logs under cross-list collision freedom. It requires a trusted comparison identity to detect substitution. |
| Normal delivery. `FaultFreeProgress`, `ClosedLoopProgress` | The first retains the owner projection and exact successful calls. The second includes pings and all three decline classes. The schedule delivers each turn once, in order, through close. Neither establishes progress under loss or an unresponsive application. |

### Client

[ClientModel.lean](NCP2/ClientModel.lean) follows [client.rs](../rust/src/client.rs) at the event boundary.

| Branch and claims | Review |
| --- | --- |
| `request`, `receive`, `bad_header`, `closed`. `ClientGuards` | Pending and ended block sends. An open requires no open session. Other operations require one. The model uses a no-op for a usage error. Invalid or unmatched arrivals end a pending stream call with uncertainty. Lossy delivery ignores them. Closure ends either binding. Operation syntax, encoding and local size errors precede this projection. |
| Named receive. `ClientReplies`, `ClientReceipts` | Match session, sequence and request identity after projecting a bad named protocol to invalid. A malformed open ends without an ack. Rust checks the full negotiated body. Lean only tests the opening shape. Non-open ok now preserves Rust's opened flag even in unreachable client states. A decline advances. Close ok ends. Receipts cover matched named responses. A nameless event has no named receipt. |
| Rejection. `RejectedOnlyForOpen`, `RejectedOpenEvidence` | Only open can yield a rejected verdict and allow retry. A non-open rejection causes terminal uncertainty. A sending step for an open rejection is required only in runs that actually sent it. Other runs can have admitted that open. |
| Endings, retries and notices. `UnknownIsLast`, `ClientTruthful`, `ClientTruthfulAcrossRestarts` | Result oversize gives positive evidence. Named shutdown or decline gives negative evidence. Other modeled endings give uncertainty. Retries keep the pending request. A negative notice must name the pending session and a present ack. No earlier request in that stopped log can acknowledge its last response. A separate opening cannot contain the same ack under A3 and A4. The proofs compare finite traces by membership. For a time-specific conclusion, supply the matching owner prefix at that time. |

The SDKs compare notice fields to the client state. Lean compares them to the pending request.
These coincide for a correctly generated positive request. Open carries no ack.
Rust and Python handle null names before the named protocol-version comparison.
Their message shape checks admit more inputs than a conforming owner emits, including a named `ended/bad_frame`.
The oracle's named grammar follows the decoded owner vocabulary. It omits those out-of-contract combinations.
The model does not prove equivalence on arbitrarily fabricated client states or malformed replies.
Rust uses `u32` for retries and sends. With a maximum retry budget the increment can overflow. The proof uses naturals.

### Transcript

[Transcript.lean](NCP2/Transcript.lean) checks one decoded opening.
[transcript.rs](../rust/src/transcript.rs) verifies actual recording files.

| Claim | Review |
| --- | --- |
| `TranscriptSound` | Empty gives fresh. Invalid is absorbing. The opening requires protocol 2, sequence zero, no ack, matching names and an opening response. Successors require the same session, the next sequence, the predecessor digest, a live predecessor and a permitted operation and response shape. A prefix can pass without close. |
| `TranscriptComplete` | Every nonempty model log scans with the actual bound and kept pair. Rejections, repeated copies, expiry and shutdown do not appear in that projection. The new JSON oversize and diagnostic failure branches also scan. Completeness concerns owner histories only. |
| `TranscriptCommitment` | The final response identity commits to accepted abstract pairs under cross-list collision freedom. This differs from the recording file's digest or HMAC chain. |

Rust tracks direction, pending identities, repeats, new opening nonces, terminal events, nameless bindings and unanswered requests.
It also checks record integrity, time, streams and truncation.
The scan has no such inputs. It imposes operation-specific admitted shapes that Rust's file verifier does not generally check.
For example, the scan requires an empty successful ping result. The SDK file verifier does not enforce that body rule.
The scanner's abstract numbers cannot establish a plausible negotiated bound, valid nonce syntax or actual oversize.

## Profile assumptions

[Lockstep.lean](NCP2/Lockstep.lean) uses atomic operations after core admission and application validation.
[lockstep.rs](../rust/src/lockstep.rs) reserves a validated operation and serializes clock changes with a mutex and condition variable.
The model does not check that synchronization, the feature handshake, decline details, or the client's three-attempt loop.
An execution records its start even on application failure. A fresh history uses a never-reused number.
A restart may restore any saved snapshot. It clears live openings and the holder.
Saving the initial state and restoring it with a fresh history and zero term models a cold restart.
An optional ceiling permits the SDK limit of 9007199254740991 or unbounded natural counters.
**Rule 5.7 is an operational precondition for `LockstepJudgeTruthful`.**
The operator must establish `SafeRestarts` for the run. At each restart that requests history retention,
the snapshot's start count must equal the start count immediately before that event.
At `4dc4746`, membership compared the complete snapshot. The comparison included a count of starts.
Choosing a different count alone could turn a restore into a no-op. The operator had no such input.
Now a position selects an actual saved entry. The count occurs in the proof condition only.
For an absent position, the model does nothing. For a saved entry the owner follows `keepHistory`.
The [six additional results](README.md#can-an-unavailable-observation-change-a-decision)
show which observations the transition can ignore. They also show a limit of recovery.
If a step started after the save, the operator must choose a fresh history.

[`unsafe_reuse_false_notRun`](NCP2/LockstepProofs.lean) proves a counterexample.
Opening 0 takes term 1 and saves the clock at tick 0. Request 7 starts tick 1 and produces state 42.
The owner then restores the saved clock, keeps its history and resets the term.
Opening 1 takes term 1 successfully. The judge reports `notRun` for tick 1 and request 7.
The saved count is zero and the start log contains exactly `[(1, 7)]`. The trace violates `SafeRestarts`.

Under the precondition, the judge proof starts with a saved observation, a successful recovery take and a symbolic request identity.
It establishes log membership by tick and identity. Associating that identity with one real request requires A3 and core admission.
`LockstepFence` checks that every accepted restore clears the holder. Its takeover guarantee requires a distinct takeover nonce and no later take from the abandoned nonce.
Rust's `restored` accepts caller-supplied data. The caller must enforce the history rule and restore a genuine saved clock.
The model does not establish that the caller did so. The oracle's restart command resets the core owner only.

[Rounds.lean](NCP2/Rounds.lean) models one history for a nonempty distinct roster.
[Python Rounds](../python/ncp/rounds.py) and the concurrent Rust Rounds draft reserve a slot before adding its body.
Both iterate the declared roster, exclude missing members, distribute identities and stop on application failure.
The Rust draft appeared after the initial snapshot. Its branch review was read-only.
The model uses session numbers for handler instances and filters the active roster instead of storing the first missed round.
Expiry is a scheduler event. A late submission cannot enter the expired round. The scheduler may resubmit it after close.
An addition identifies the reserved agent. The model omits application payloads, error reasons, waiting threads and attachment layouts.
The proof concerns ordered inputs and the decoded record in a fitting successful reply.
It does not prove deterministic application behavior, transport delivery, time bounds, or permanent exclusion across history changes.
