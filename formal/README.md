# Machine-checked model of NCP 2

Lean 4 checks 48 claims about the [NCP 2 exchange](../spec/NCP-2.md#7-exchange), admitted transcripts, Lockstep and Rounds.
[Statements.lean](Statements.lean) gives each proposition without its proof.
[Audit.lean](Audit.lean) proves each proposition and reports its axioms.
[Projection.lean](Projection.lean) has six additional results about information available during a run.
The [operational coverage map](COVERAGE.md) describes 20 further claims in [Supplement.lean](Supplement.lean).
They cover staged execution, recovery, ordered Rounds data, owner recordings and selected opt-in decisions.
[SafetyAudit.lean](SafetyAudit.lean) checks their types and reports their axioms.
The build uses Lean's core library and the version in [lean-toolchain](lean-toolchain).
The SDKs do not run the proofs. See the [branch audit](AUDIT.md) and [oracle protocol](ORACLE.md).

## The model

| File | Role |
| --- | --- |
| [Model.lean](NCP2/Model.lean) | Define decoded frames, application behavior, owner transitions, histories and opening nonces. |
| [Chain.lean](NCP2/Chain.lean) | Define a chain and prove its order, links, common prefixes and uniqueness. |
| [Owner.lean](NCP2/Owner.lean) | Preserve the owner invariant under each input. Check rejection, retransmission and stop. |
| [Client.lean](NCP2/Client.lean) | Relate owner responses to inputs, admissions and later history. Construct the stale request example. |
| [Openings.lean](NCP2/Openings.lean) | Trace a history to the nonce of its actual opening. Separate histories across restarts. |
| [ClientModel.lean](NCP2/ClientModel.lean) | Model sends, named and nameless responses, invalid frames, binding closure and retries. |
| [ClientProofs.lean](NCP2/ClientProofs.lean) | Prove client invariants, response evidence and verdicts across one or more owner runs. |
| [Dialogue.lean](NCP2/Dialogue.lean) | Drive both peers. Specify expected exchanges independently of the transitions. |
| [Progress.lean](NCP2/Progress.lean) | Prove delivery through close and the original projection of operations and request bodies. |
| [Transcript.lean](NCP2/Transcript.lean) | Scan a list of decoded, paired exchanges from one opening. Check links and admitted response shapes. |
| [TranscriptProofs.lean](NCP2/TranscriptProofs.lean) | Relate the scan to a chain and track the owner's bound and kept exchange. |
| [Lockstep.lean](NCP2/Lockstep.lean) and [proofs](NCP2/LockstepProofs.lean) | Model openings, takeover, stepping, snapshots and recovery across restarts. |
| [Rounds.lean](NCP2/Rounds.lean) and [proofs](NCP2/RoundsProofs.lean) | Model membership, reservations, ordered batches and delivery of round records. |
| [NCP2.lean](NCP2.lean) | Import the model and proof library. |
| [Oracle.lean](Oracle.lean) | Expose the owner, client and transcript scan as `ncp2-oracle`. |
| [mutants.py](mutants.py) | Measure which proofs fail after each isolated change to a definition. |

### How to read the claims

The variables range over all values of their Lean types, including arbitrary finite input and event lists.
An owner starts empty unless a claim supplies a state.
An input is a stop or a decoded request with the behavior for that step.
The application fixes its opening policy and known operations.
The input supplies validity, conflict, result and nonce. These values can depend on earlier events.

The **history** contains admitted request and response pairs in order.
A rejection, a replay of a kept response, `sessionExpired` and `shutdown` add no pair.
An exchange **ends** the session on `close` or outcome `ended`.
A **keepable** response has neither outcome `rejected` nor code `sessionExpired` or `shutdown`.

For an admitted pair, `Executed` means the outcome differs from `declined`.
This includes `ownerFailure`. `Invoked` distinguishes a modeled handler call from validation failure using the turn's behavior.
`Returned` means `ok` or `ended` with `resultTooLarge`. An oversized result supplies no value to the client.

The identity function `H` is arbitrary. Only the indicated claims require these hypotheses from section 7.7.

- **Request identity** for request `r` over given inputs means every input request with the identity of `r` equals `r`.
- **Cross-list identity** means equal identities imply equal frames when each frame comes from its respective list of admitted exchanges.
- **Separate openings** use distinct supplied nonces at steps that change an empty history to a nonempty history.
  Rejected opens and retransmissions impose no nonce condition.
- **Response origin** means every arrival occurs among the responses of the specified owner run or runs.
  This includes ignored named arrivals. Membership imposes no causal order or count on deliveries.
- **Stream origin** applies to complete notice bindings on a byte stream. Each pair must identify a stopped run's session and kept response.
  The frames in that history must be collision-free. Lossy delivery needs no such premise.

A **completed** plan delivers each request and response once in order.
The actual owner log equals the independently expected exchanges. The client records the exact responses, with `notRun` for declines and `ran` otherwise.
Both peers end with no pending client request. The owner keeps the last exchange.
The client's sequence equals the owner's high sequence. Its acknowledgement names the kept response.

## The 48 claims

The first 34 names come from the supplied working tree. All client event-list claims cover both bindings and any retry budget.
The table follows [Statements.lean](Statements.lean) in declaration order.
The last column reports the axioms of each proof. P means `propext`, C means `Classical.choice` and Q means `Quot.sound`.

| Claim | Statement | Proof method | Axioms |
| --- | --- | --- | --- |
| `AtMostOnce` | The list of admitted requests has no duplicates. | Derive distinct requests from the chain's distinct sequence numbers. | PCQ |
| `InOrder` | For a history of length `n`, its request sequences equal `List.range n`. | Induct on the chain, with a separate empty case. | PQ |
| `Acknowledged` | At every adjacent pair, the second request acknowledges the identity of the first response. | Apply the indexed acknowledgement lemma to the owner chain. | PQ |
| `NothingAfterEnd` | No exchange with a successor ends the session. | Use the live predecessor condition of chain extension. | PQ |
| `RejectedChangesNothing` | For any owner state, a step with outcome `rejected` returns the same state. | Classify the owner step into named cases. | PQ |
| `RetransmissionIdentical` | In any reachable state with a kept exchange, resending its request returns the kept response and unchanged state for any behavior. | Use the invariant and the equal identity branch. | PQ |
| `Commitment` | For two nonempty histories of the same application, cross-list identity and equal final response identities imply equal histories. | Follow response and acknowledgement links backward by induction. | PQ |
| `OpeningsDisjoint` | For two applications with separate openings and cross-list identity, every request in both histories has sequence zero. | A shared positive request forces equal opening responses and thus equal nonces. | PQ |
| `OkIsOwnExecution` | If a sent `ok` names `r`, request identity over the inputs gives exactly one exchange for `r` with that response. | Trace the sent response to the log and use request uniqueness. | PCQ |
| `DeclinedIsFinal` | If a sent decline names `r`, request identity over the extended inputs excludes `Executed` for every matching exchange throughout that history. | Preserve the kept decline and use uniqueness. | PCQ |
| `ShutdownIsFinal` | If a sent `shutdown` names `r`, request identity over the extended inputs excludes `r` from the entire extended history. | Use the shutdown step, sequence order and stop persistence. | PQ |
| `ShutdownIsFinalAcrossRestarts` | A `shutdown` sent for `r` in run one excludes admission of `r` in run two. Assume request identity in run one, separate openings and cross-list identity. | Show that the shutdown acknowledgement cannot belong to the other chain. | PQ |
| `DeclinedIsFinalAcrossRestarts` | A decline sent for `r` in run one excludes admission of `r` in run two. Assume request identity in run one, separate openings and cross-list identity. | Locate the positive-sequence decline and apply opening disjointness. | PCQ |
| `RejectionMeansNotAdmitted` | A rejection from a reachable state with code other than `seqStale` excludes the request from the preceding history. | Compare rejection branches with the owner invariant. | PCQ |
| `StaleMayHaveExecuted` | For every `H`, some call executes with `ok` and a later copy gets `seqStale`. | Evaluate an open, two calls and a copy of the first call. | PQ |
| `NothingAfterStop` | Appending a stop and any further inputs leaves the history unchanged. | Split the run and induct on inputs to the stopped owner. | PQ |
| `HistoryFromInputs` | Every admitted request occurs among the input requests. | Induct on inputs using one-step log inclusion. | PQ |
| `FaultFreeProgress` | Given an accepted open and known, valid calls with values, the owner logs exactly their operations and bodies in order. With any final close, both peers complete the plan with those exact values. | Induct on the owner schedule and specialize `ClosedLoopProgress`. | PCQ |
| `UnknownIsLast` | No client verdict with a successor is `unknown`. | Preserve the client invariant through the event list. | PQ |
| `RejectedOnlyForOpen` | Every client verdict `rejected` concerns `open`. | Trace the verdict to the client transition that recorded it. | PQ |
| `ClientTruthful` | Assume named and stream origin in the prefix and request identity for each verdict over the extended inputs. Each `ran` identifies the unique `Executed` and `Returned` exchange for its request with the recorded response. Each `notRun` excludes `Executed` for that request in the extended history. | Combine response evidence, owner finality and uniqueness. | PCQ |
| `ClientTruthfulAcrossRestarts` | Assume named and stream origin, request identity in every run, pairwise separate openings and pairwise cross-list identity. Each `ran` has the same exact unique witness in one run. Positive sequences exclude admission in every other run. Each `notRun` excludes execution in all runs. | Choose a sending run and apply local truth, opening disjointness and cross-run finality. | PCQ |
| `HistoryPrefix` | Every extension preserves the old log as a prefix. If the owner already ended or stopped, the logs are equal. | Compose step prefixes and apply the end and stop lemmas. | PQ |
| `StoppedBeforeOpen` | A stopped owner without a session receives a protocol-2 `open` with sequence zero, no acknowledgement and an acceptable body. It returns `rejected` with `refused` and `detail`, without changing state. | Reduce the opening branch. | P |
| `ClosedLoopProgress` | An accepted open, any list of `Middle` turns and any close complete the expected plan. Turns can be successful calls, unknown operations, invalid or conflicting calls, and pings. | Prove delivery of each turn and induct through close. | PCQ |
| `TerminalCalls` | From synchronized states, validation failure, application error and invalid result end with `ownerFailure` and `unknown`. Only validation failure lacks `Invoked`. Frame and JSON oversize end with `ran`. The client preserves sequence and acknowledgement. | Reduce each terminal delivery and inspect the call behavior. | PCQ |
| `ClientGuards` | Pending or ended blocks sends; mismatches and invalid frames leave lossy clients unchanged and end pending stream calls with `unknown`; closure ends either binding. Every reachable ended client has no pending request and stays unchanged across any suffix of events. | Classify `clientStep` and induct over arbitrary suffixes from ended states. | PQ |
| `ClientReplies` | For any pending request and matching response, the entire next state equals `replyState`. This includes the recorded response, verdict, acknowledgement, sequence and flags. | Split on outcome, operation, opening body and ending code. | PQ |
| `ClientReceipts` | Each recorded response arrived and matches its request's session, sequence and identity. In each sending run with request identity, a keepable response gives one exact pair for that request, unique through every extension. | Combine record evidence, kept response finality, prefix preservation and uniqueness. | PCQ |
| `RejectedOpenEvidence` | Each `rejected` verdict records an arriving rejection of `open`. In each sending run with request identity, some step rejects that request unchanged. Except for `seqStale`, the request is absent from that step's prior log. | Find the sending step and apply rejection identity and history lemmas. | PCQ |
| `TranscriptSound` | If `scan` returns `.last bd y`, the list is a chain ending at `y` with distinct requests, consecutive sequences from zero, correct acknowledgements and no successor after an end. All requests use protocol 2 and one session. Each response matches session, sequence and request identity, and `admittedBody bd` holds throughout. | Induct by appending one exchange and apply the chain lemmas. | PCQ |
| `TranscriptComplete` | For every nonempty owner history, some exchange `y` is kept and the scan returns `.last` with the owner's bound and `y`. | Preserve `Tracks` alongside the owner invariant. | PCQ |
| `TranscriptCommitment` | Under cross-list identity, distinct lists accepted by the scan have distinct final response identities. | Apply chain uniqueness to both sound scans. | PQ |
| `ExecutionOutcomes` | Each admitted exchange either returns and executes with `ran`, declines without execution or return with `notRun`, or ends in `ownerFailure` with `Executed`, no return and `unknown`. | Use completeness and soundness, then split on admitted response shapes. | PCQ |
| `NamelessReplaySafe` | Lossy delivery ignores every notice, and removing all notices from any event list leaves a lossy client's final state identical. On a stream with a pending request, only `shutdown` or `badFrame` with matching session and present acknowledgement gives `notRun`; all other notices give `unknown`. | Split on pending state, notice fields, and induct over filtered event lists. | PQ |
| `RetryIdentical` | A fresh send starts at one; timeouts increment only the send count while lossy retries remain (`1 <= sends <= retries + 1`, or `1` on streams); any unanswered prefix either keeps the exact pending request and verdicts or ends the call. | Preserve the send bound and pending-request invariant across arbitrary event lists. | PQ |
| `LockstepOpenReadOnly` | An open registers an opening and leaves clock, term, and holder unchanged. Every issued reader nonce stays excluded from `holder` and cannot execute across arbitrary suffixes, including after restarts. | Preserve nonce allocation and reader exclusion (`ReadOnly`) across `Lockstep.run`. | P |
| `LockstepTermMonotonic` | Take requires a live nonreader, matching term, and room to increment; it installs the holder and increases the term by one. Within a restart epoch, equal terms along a trace imply equal holders. | Induct on a trace and compose epoch, tick, and term inequalities. | PQ |
| `LockstepTermReuse` | Under `SafeRestarts`, two openings can hold term one successively with the same clock (including history) across a restart without steps. | Check `SafeRestarts` and evaluate a permitted term reset. | P |
| `LockstepStepGuard` | Execution requires a live nonreader holder, room, next tick, and current state digest. Within any epoch ticks are monotone, every recorded start exceeds the initial tick (even across rollbacks), and no reader or non-holder executes. | Preserve `TickFloor` and epoch monotonicity across `Lockstep.run`. | PQ |
| `LockstepJudgeTruthful` | Under the explicit operational precondition `SafeRestarts` (rule 5.7), after a successful take `ran` requires and follows from a matching target tick and present request identity in `starts`, and `notRun` requires and follows from the saved clock and next target tick with zero intervening starts. (`unsafe_reuse_false_notRun` proves violating `SafeRestarts` yields a false `notRun`.) | Preserve request origin and tick-to-start alignment across `SafeRestarts` traces. | PQ |
| `RoundsDeterministicOrder` | Every batch has distinct agents in roster order with the occupied active slots and their exact identities. Equal active lists and slot functions give equal inputs. | Preserve the sublist relation and inspect each selected slot. | PQ |
| `RoundsRecordAgreement` | Batch records have the next number and ordered identities. Applied and missing agents uniquely partition the active list. Successful fitting replies for the same round carry the same record. | Prove uniqueness of closed round numbers, then check reply construction. | PQ |
| `RoundsExclusionPermanent` | After a ready close, every missing member remains absent from active lists, slots and applications. A reservation for it leaves the state unchanged. | Active lists only shrink. Occupied slots require membership. | PQ |
| `RoundsFailureFinal` | All extensions of a failed ready close keep the failed flag, closed number and empty round. No batch follows. | Preserve the stopped state over each event. | PQ |
| `RoundsBarrier` | A valid reservation installs its identity and prevents immediate close, and a ready close clears expiry. Across all reachable traces, agent-session bindings stay a partial bijection, every waiting agent is active with an occupied slot, and every emitted batch starts from a ready state. | Preserve binding bijection and waiting-slot invariants across `Rounds.after`. | PQ |
| `LockstepFence` | Every accepted restore clears `holder`. After another nonce takes over, an old opening cannot execute after any trace without a take attempt from that old nonce. | Check restore holder clearance and preserve holder inequality across the trace. | P |
| `RoundsReachable` | For each roster, member and natural number K, some schedule closes K rounds successfully with that member still eligible. | Construct a schedule by induction with a deadline, addition, close and release each round. | PQ |

### What the client records

For a matching response, `replyState` clears the pending request and records the request, verdict and exact response.
An advance sets the sequence to the response sequence and acknowledges the response identity.
An ending without an advance preserves the previous sequence and acknowledgement.

| Matching response | Verdict | Other changes |
| --- | --- | --- |
| `ok` to `open` with `opened bound nonce` | `ran` | Advance, set opened and clear ended. |
| `ok` to `open` with any other body | `unknown` | End without advancing. |
| Other `ok` | `ran` | Advance, preserve opened and set ended exactly for close. |
| `declined` | `notRun` | Advance. |
| `rejected` to `open` | `rejected` | Preserve sequence, acknowledgement and flags. |
| Other `rejected` | `unknown` | End without advancing. |
| `ended` | `ran` for `resultTooLarge`, `notRun` for `shutdown`, otherwise `unknown` | End without advancing. |

## Can an unavailable observation change a decision?

Suppose the owner saves tick 0. Request 7 may start the next step before a crash.
The operator can restore tick 0 in either case. Can the client tell the cases apart?

At `4dc4746`, the model looked for the caller's entire snapshot in the saved list.
Equality included the count of starts kept for the proof.
For example, save the initial clock. Request a restore with a fresh history.
Change only the supplied count from 0 to 1. The old model rejects that restore silently.
The old check could change the history that the client observed. The SDKs had no such input.

Now the operator selects a saved entry by position. Zero selects the newest entry.
An absent entry leaves the model unchanged. This is a choice in the model, not a wire field.
The proof still needs the actual starts to state the condition in rule 5.7.
They cannot decide whether a restart occurs. The operator must supply evidence for retaining history.
If the operator lacks that evidence, use a fresh history.

| Result in [Projection.lean](Projection.lean) | What it establishes |
| --- | --- |
| `ownerTrace` | For every finite input list, erase the old owner log. The responses and final state outside the log stay the same. |
| `clientTrace` | Prepend any list of old verdicts. The client preserves this prefix and computes the same new verdicts and other state. |
| `Restart.covers` | Every saved observation can be selected. The two choices about history and term remain independent. |
| `Restart.projectedTrace` | Erase the start list and all saved counts. Every finite command list gives the same remaining fields as a second model without those records. |
| `Restart.sameObservation` | Restore tick 0 with its history and take control again. The entire remaining state agrees with and without a start of request 7. |
| `Restart.cannotRecognize` | No function of those fields can determine whether that start occurred in both examples. |

The second trace that retains history violates rule 5.7. It gives a false negative verdict.
Using a fresh history in that trace gives `unknown`. The example explains the need for the condition.
The theorem does not prove that a storage system, a simulator or an operator satisfies it.

## How the audit works

The gate checks that every proposition has one theorem of its stated type and one axiom report.
It rejects axioms outside the three listed above.
[check_formal.py](check_formal.py) checks the source inventory and builds the modules in an empty directory.
It compares 48 original, six projection and 20 supplemental axiom reports with the [expected records](expected).
An importer checks both sets of named propositions and imports the projection results and concrete controls.
`leanchecker --fresh --verbose AllProofs` replays the declarations with Lean's own kernel.
This step trusts the Lean installation and import reader. It adds axioms as axioms.
It does not check partial or unsafe code as proofs. In particular it does not prove the executable oracle.
The input hashes identify the reviewed bytes. They do not authenticate the reviewer or the toolchain.

Three [concrete controls](ProjectionControls.lean) must first compile.
Change the owner to consult its old log, the client to consult its old verdicts, or restart to read the saved count.
Each change must make its own proposition false. The check compares the exact Lean diagnostic.

The [operational controls](SafetyControls.lean) and [receipt controls](ReceiptControls.lean) test 15 and five changes, separately from the matrix below.
Each changed definition must compile without warnings in an isolated directory.
Only unchanged dependencies from the successful fresh build are reused.
The checker requires both the [exact false example](expected/reject-safety.txt) and a failure in the targeted symbolic proof.

## How strong the claims are

The mutation test changes one definition at a time in a temporary copy.
The 51 mutants change the owner, client, transcript scanner and both profiles.
Each changed module must compile with warnings treated as errors.
Then a build of `Audit` must fail in a proof.

Lake can stop before it checks dependent modules.
In each disposable copy the script removes only declarations that Lean reports as failed proofs.
It also removes their axiom queries. This exposes dependent failures on the next build.
It inserts no substitute proof. A separate importer checks reports for all remaining claims.
Each of the 51 changes affected every required target in its column.
The table includes dependent failures. A failed proof does not imply that its proposition is false.
The unmodified build must always contain every declaration.
The control `declines_every_call` must break exactly `StaleMayHaveExecuted`, `FaultFreeProgress`, `ClosedLoopProgress` and `TerminalCalls`.
The other 44 proofs still hold for that change.

| Mutant | Change | Required proof failures |
| --- | --- | --- |
| `skips_ack_check` | Compare only whether both identities exist. Allow an incorrect acknowledgement. | `Acknowledged` |
| `accepts_gaps` | Allow sequence numbers above the next number. | `InOrder` |
| `executes_after_end` | Remove the guard against admission after an end. | `NothingAfterEnd` |
| `reexecutes_retransmission` | Admit a copy of the kept request again. | `AtMostOnce` |
| `rejection_changes_state` | Change the high sequence on a missing acknowledgement. | `RejectedChangesNothing` |
| `declined_not_kept` | Return a decline without admitting and keeping it. | `DeclinedIsFinal` |
| `ignores_stop` | Ignore a stop before an otherwise admissible request. | `NothingAfterStop` |
| `constant_nonce` | Put zero in every successful opening response instead of the supplied nonce. | `OpeningsDisjoint` |
| `declines_every_call` | Decline every known call, including valid calls. | `FaultFreeProgress` |
| `rejected_call_continues` | Treat every rejection like a rejected open and let the client continue. | `RejectedOnlyForOpen` |
| `timeout_continues` | Leave the client active after its final timeout. | `UnknownIsLast` |
| `rejected_call_not_run` | Report a rejected non-open request as `notRun`. | `ClientTruthfulAcrossRestarts` |
| `stopped_opens` | Allow an acceptable open after a stop. | `StoppedBeforeOpen`, `NothingAfterStop` |
| `stale_erases_log` | Clear the log on a stale request. | `HistoryPrefix` |
| `wrong_call_value` | Return one more than the supplied result. | `ClosedLoopProgress`, `FaultFreeProgress` |
| `wrong_rejection_id` | Put request identity zero in a refusal. | `RejectedOpenEvidence` |
| `overwrites_pending` | Let a second send replace a pending request. | `ClientGuards` |
| `ignores_request_id` | Match a response by session and sequence alone. | `ClientGuards` |
| `malformed_open_ok` | Accept an empty body on a successful open. | `ClientReplies` |
| `changes_client_body` | Replace the recorded body of a successful response with an empty body. | `ClientReceipts`, `ClientTruthful`, `ClientTruthfulAcrossRestarts` |
| `decline_keeps_old_ack` | Keep the previous acknowledgement after a decline. | `ClosedLoopProgress`, `ClientReplies` |
| `close_continues` | Leave the client active after a successful close. | `ClosedLoopProgress`, `ClientReplies` |
| `failure_as_ran` | Map `ownerFailure` to `ran`. | `TerminalCalls`, `ClientReplies`, `ExecutionOutcomes` |
| `oversize_as_unknown` | Map `resultTooLarge` to `unknown`. | `TerminalCalls` |
| `scan_skips_ack` | Skip the link to the previous response. | `TranscriptCommitment`, `TranscriptSound` |
| `scan_skips_request` | Skip the response's request identity check. | `TranscriptSound` |
| `scan_splices_sessions` | Allow the session to change between exchanges. | `TranscriptSound` |
| `scan_after_end` | Allow an exchange after an end. | `TranscriptSound` |
| `scan_bad_open` | Skip the opening outcome and code check while still requiring an `opened` body. | `TranscriptSound` |
| `scan_bad_outcome` | Skip all admitted body and outcome checks after the opening. | `TranscriptSound` |
| `scan_loses_declines` | Reject a valid decline during the scan. | `TranscriptComplete` |
| `failure_not_started` | Exclude `ownerFailure` from `Executed`. | `ExecutionOutcomes` |
| `notice_skips_kept` | Accept a different kept identity. | `NamelessReplaySafe` |
| `notice_skips_session` | Accept another session. | `NamelessReplaySafe` |
| `notice_on_lossy` | Trust a notice on lossy delivery. | `NamelessReplaySafe` |
| `retry_changes_frame` | Change the pending body on retry. | `RetryIdentical` |
| `retry_off_by_one` | Drop the last permitted retry. | `RetryIdentical` |
| `open_takes_holder` | Make an opening the holder on open. | `LockstepOpenReadOnly` |
| `judge_ignores_history` | Omit the history check at recovery. | `LockstepJudgeTruthful` |
| `restore_reuses_history` | Weaken `SafeRestart` to permit stale history retention after intervening starts. | `LockstepJudgeTruthful` |
| `restore_keeps_holder` | Retain the old holder across a restore. | `LockstepFence` |
| `reader_takes_holder` | Allow `take` to accept a reader opening. | `LockstepOpenReadOnly` |
| `take_ignores_term` | Allow takeover with a stale term. | `LockstepTermMonotonic` |
| `step_ignores_holder` | Allow steps from another opening. | `LockstepStepGuard` |
| `rounds_ignore_exclusion` | Reserve a slot for an excluded member. | `RoundsExclusionPermanent` |
| `rounds_arrival_order` | Apply slots in arrival order. | `RoundsDeterministicOrder` |
| `rounds_after_failure` | Reserve a slot after failure. | `RoundsFailureFinal` |
| `rounds_skip_barrier` | Allow close with additions pending. | `RoundsBarrier` |
| `rounds_keep_expired` | Carry the previous round's expiry flag into the next round. | `RoundsBarrier`, `RoundsReachable` |
| `rounds_rebind_session` | Skip the agent-session compatibility check in `reserve`. | `RoundsBarrier` |
| `rounds_drop_ids` | Remove the request rows from the record. | `RoundsRecordAgreement` |

### Proofs affected by each mutant

The columns follow the mutant order above. Each `x` indicates a failed proof, possibly through a shared lemma.
It does not establish that the proposition is false.
A blank cell means the proof still checks with the allowed axioms.
The test samples specific changes. It cannot rule out every possible defect.
The gate compares this matrix with the output of `mutants.py --table`.

<!-- mutant-table:begin -->
| Claim | no ack check | gaps accepted | runs after end | re-executes copy | rejection changes state | decline not kept | stop ignored | constant nonce | declines every call | client goes on after rejection | client goes on after time limit | client trusts rejected call | opens after stop | stale clears log | wrong value | wrong rejection ID | overwrites pending | ignores request ID | empty open accepted | client drops body | old ack after decline | continues after close | failure means ran | oversize unknown | scan skips ack | scan skips request ID | scan mixes sessions | scan after end | scan accepts failed open | scan accepts rejection | scan drops decline | failure excluded | trusts wrong kept | trusts wrong session | trusts lossy notice | retry changes body | retry off by one | open takes holder | judge skips history | permit stale history | restore keeps holder | reader takes holder | take skips term | step skips holder | excluded member enters | arrival order | reserve after failure | skips reservations | expiry survives close | reuse bound session | drops identities |
| --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `AtMostOnce` | x | x | x | x | x | x | x | x |  |  |  |  | x | x |  | x |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `InOrder` | x | x | x | x | x | x | x | x |  |  |  |  | x | x |  | x |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `Acknowledged` | x | x | x | x | x | x | x | x |  |  |  |  | x | x |  | x |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `NothingAfterEnd` | x | x | x | x | x | x | x | x |  |  |  |  | x | x |  | x |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `RejectedChangesNothing` | x | x | x | x | x | x | x | x |  |  |  |  | x | x |  | x |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `RetransmissionIdentical` | x | x | x | x | x | x | x | x |  |  |  |  | x | x |  | x |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `Commitment` | x | x | x | x | x | x | x | x |  |  |  |  | x | x |  | x |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `OpeningsDisjoint` | x | x | x | x | x | x | x | x |  |  |  |  | x | x |  | x |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `OkIsOwnExecution` | x | x | x | x | x | x | x | x |  |  |  |  | x | x |  | x |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `DeclinedIsFinal` | x | x | x | x | x | x | x | x |  |  |  |  | x | x |  | x |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `ShutdownIsFinal` | x | x | x | x | x | x | x | x |  |  |  |  | x | x |  | x |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `ShutdownIsFinalAcrossRestarts` | x | x | x | x | x | x | x | x |  |  |  |  | x | x |  | x |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `DeclinedIsFinalAcrossRestarts` | x | x | x | x | x | x | x | x |  |  |  |  | x | x |  | x |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `RejectionMeansNotAdmitted` | x | x | x | x | x | x | x | x |  |  |  |  | x | x |  | x |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `StaleMayHaveExecuted` |  |  |  |  |  |  |  |  | x |  |  |  |  |  | x |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `NothingAfterStop` | x | x | x | x | x | x | x | x |  |  |  |  | x | x |  | x |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `HistoryFromInputs` | x | x | x | x | x | x | x | x |  |  |  |  | x | x |  | x |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `FaultFreeProgress` |  |  |  |  |  | x |  | x | x |  |  |  |  |  | x |  |  |  |  | x | x | x |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `UnknownIsLast` |  |  |  |  |  |  |  |  |  | x | x | x |  |  |  |  | x | x |  | x |  |  |  |  |  |  |  |  |  |  |  |  | x | x | x | x | x |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `RejectedOnlyForOpen` |  |  |  |  |  |  |  |  |  | x | x | x |  |  |  |  | x | x |  | x |  |  |  |  |  |  |  |  |  |  |  |  | x | x | x | x | x |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `ClientTruthful` | x | x | x | x | x | x | x | x |  | x | x | x | x | x |  | x | x | x |  | x |  |  | x |  |  |  |  |  |  |  |  | x | x | x | x | x | x |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `ClientTruthfulAcrossRestarts` | x | x | x | x | x | x | x | x |  | x | x | x | x | x |  | x | x | x |  | x |  |  | x |  |  |  |  |  |  |  |  | x | x | x | x | x | x |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `HistoryPrefix` | x | x | x | x | x | x | x | x |  |  |  |  | x | x |  | x |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `StoppedBeforeOpen` |  |  |  |  |  |  |  |  |  |  |  |  | x |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `ClosedLoopProgress` |  |  |  |  |  | x |  | x | x |  |  |  |  |  | x |  |  |  |  | x | x | x |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `TerminalCalls` |  |  |  |  |  |  |  |  | x |  |  |  |  |  |  |  |  |  |  |  |  |  | x | x |  |  |  |  |  |  |  | x |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `ClientGuards` |  |  |  |  |  |  |  |  |  | x | x | x |  |  |  |  | x | x |  | x |  |  |  |  |  |  |  |  |  |  |  |  | x | x | x | x | x |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `ClientReplies` |  |  |  |  |  |  |  |  |  | x |  | x |  |  |  |  |  |  | x | x | x | x | x | x |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `ClientReceipts` | x | x | x | x | x | x | x | x |  | x | x | x | x | x |  | x | x | x |  | x |  |  |  |  |  |  |  |  |  |  |  |  | x | x | x | x | x |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `RejectedOpenEvidence` | x | x | x | x | x | x | x | x |  | x | x | x | x | x |  | x | x | x |  | x |  |  |  |  |  |  |  |  |  |  |  |  | x | x | x | x | x |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `TranscriptSound` |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  | x | x | x | x | x | x | x |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `TranscriptComplete` | x | x | x | x | x | x | x | x |  |  |  |  | x | x |  | x |  |  |  |  |  |  |  |  | x | x | x | x |  | x | x |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `TranscriptCommitment` |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  | x | x | x | x | x | x | x |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `ExecutionOutcomes` | x | x | x | x | x | x | x | x |  |  |  |  | x | x |  | x |  |  |  |  |  |  | x | x | x | x | x | x | x | x | x | x |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `NamelessReplaySafe` |  |  |  |  |  |  |  |  |  | x | x | x |  |  |  |  | x | x |  | x |  |  |  |  |  |  |  |  |  |  |  |  | x | x | x | x | x |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `RetryIdentical` |  |  |  |  |  |  |  |  |  | x | x | x |  |  |  |  | x | x |  | x |  |  |  |  |  |  |  |  |  |  |  |  | x | x | x | x | x |  |  |  |  |  |  |  |  |  |  |  |  |  |  |
| `LockstepOpenReadOnly` |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  | x |  |  | x | x |  | x |  |  |  |  |  |  |  |
| `LockstepTermMonotonic` |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  | x |  |  |  | x | x | x |  |  |  |  |  |  |  |
| `LockstepTermReuse` |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  | x |  |  |  |  |  |  |  |  |  |  |  |
| `LockstepStepGuard` |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  | x |  |  | x |  |  | x |  |  |  |  |  |  |  |
| `LockstepJudgeTruthful` |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  | x | x |  |  |  | x |  |  |  |  |  |  |  |
| `RoundsDeterministicOrder` |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  | x |  |  |  |  |  |
| `RoundsRecordAgreement` |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  | x |  |  |  |  | x |
| `RoundsExclusionPermanent` |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  | x | x | x |  |  | x |  |
| `RoundsFailureFinal` |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  | x |  |  |  |  |
| `RoundsBarrier` |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  | x | x | x | x | x | x |  |
| `LockstepFence` |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  | x |  |  | x |  |  | x |  |  |  |  |  |  |  |
| `RoundsReachable` |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  |  | x |  |  |
<!-- mutant-table:end -->

## The model as a test oracle

[Oracle.lean](Oracle.lean) exposes `step`, `clientStep` and `scan` in `ncp2-oracle`.
[The focused tests](test_oracle.py) compare selected client and transcript cases with both SDKs.
[The differential test](../model/conformance.py) compares outcomes and codes for the same inputs to the Lean, Python and Rust owners.
It checks that repeated reference identities yield identical response bytes within each SDK.
It also checks the Python application's execution log for duplicates.

The traces include copies, gaps, stale requests, wrong sessions, different opening decisions, declines, failures, oversized results, stops and restarts.
The test requires coverage of the owner codes. Its separate `--self-test` must detect ten injected Python owner defects.
These tests do not compare every abstract result value with the SDKs.

## What is not proved

- **SDKs and specification.** No proof shows that either SDK or its bindings implement the model or that the model captures every specification rule.
  The differential test samples owner traces. It does not check every client trace.
- **Execution effects.** Entering the modeled execution branch does not establish a handler invocation, durable completion or any external effect.
  A repeated open can start another opening. A fresh request in a new opening can repeat a logical operation.
- **Transport and timing.** Events supply decoded notices, delivery, time limits and closures. The proofs omit client crashes, real clocks and eventual delivery.
  [The bounded SDK check](../model/simulate.py) includes nameless responses and replays.
- **Trust.** The model does not prove digest security, authentication, absence of forgery, nonce generation or correct restart practice.
  Response origin does not establish real-time causality.
- **Frames and limits.** Numbers represent identities, sessions and data.
  The proofs omit codecs, JSON parsing, attachment layout checks, bound negotiation, nonce syntax and full validation of opening responses.
  The supplemental models retain input bytes in Rounds and compare supplied frame sizes with limits.
  The behavior supplies the result size classification.
- **Transcript files.** The scan checks only a nonempty list of paired, admitted exchanges from one opening. A prefix can pass without a close.
  Acceptance does not show that an application produced the list or that the list is a complete recording.
  The scan omits raw records, directions, duplicate deliveries, unanswered requests, timestamps, file integrity, truncation, crash recovery and section 10 error reports.
  Commitment compares final response identities. Detecting substitution requires a trusted identity for comparison.
- **Streams and profiles.** The proofs omit streams, feature negotiation, operation routing and refinement to concurrent code.
  Lockstep assumes valid snapshots and serialized calls. Rounds covers one history and abstracts the scheduler. No proof bounds wall-clock delay.
  The separate bounded checks for lockstep and rounds are `model/lockstep.py` and `model/rounds.py`.
  [Additional oracle commands](ORACLE.md#operational-commands) run bounded projections of both profiles and the owner ledger.
  The [coverage map](COVERAGE.md) gives their inputs, exclusions and SDK checks.

## Commands

Run these commands in `formal/` with [elan](https://github.com/leanprover/elan) installed.

```sh
lake build --wfail
python3 -IBS test_formal.py
python3 -OIBS test_formal.py
python3 -IBS check_formal.py
python3 -I mutants.py --check README.md
python3 -I test_oracle.py
```

[The NCP 2 gate](../scripts/check_ncp2.sh) checks the reports and runs the differential tests.
To regenerate the matrix, run `python3 -I mutants.py --table` and copy only the emitted Markdown table between the markers.
