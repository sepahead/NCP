/-
Each claim of `Statements.lean`, proved from the library, with the axioms it uses.

The gate requires the printed axioms to be `propext`, `Classical.choice`, and `Quot.sound` only.
-/
import NCP2
import Statements

namespace NCP2.Audit

open NCP2 NCP2.Statements

theorem atMostOnce : AtMostOnce :=
  fun _ _ inputs => run_at_most_once inputs

theorem inOrder : InOrder := by
  intro H app inputs
  unfold history at *
  rcases run_chain (H := H) (app := app) inputs with h | ⟨y, hc⟩
  · simp [h]
  · exact hc.seqs

theorem acknowledged : Acknowledged := by
  intro H app inputs i h
  unfold history at *
  rcases run_chain (H := H) (app := app) inputs with h' | ⟨y, hc⟩
  · simp [h'] at h
  · exact hc.ack_index i h

theorem nothingAfterEnd : NothingAfterEnd := by
  intro H app inputs i h
  unfold history at *
  rcases run_chain (H := H) (app := app) inputs with h' | ⟨y, hc⟩
  · simp [h'] at h
  · exact hc.live_index i h

theorem rejectedChangesNothing : RejectedChangesNothing :=
  fun _ _ _ _ _ h => step_rejected h

theorem retransmissionIdentical : RetransmissionIdentical :=
  fun _ _ inputs _ b hk =>
    step_retransmit (inv_run inputs) hk b

theorem commitment : Commitment := by
  intro H app in₁ in₂ x₁ x₂ h₁ h₂ hinj hid
  unfold history at *
  rcases run_chain (H := H) (app := app) in₁ with e₁ | ⟨y₁, hc₁⟩
  · simp [e₁] at h₁
  rcases run_chain (H := H) (app := app) in₂ with e₂ | ⟨y₂, hc₂⟩
  · simp [e₂] at h₂
  rw [hc₁.getLast] at h₁; cases h₁
  rw [hc₂.getLast] at h₂; cases h₂
  exact hc₁.unique hc₂ hinj hid

theorem openingsDisjoint : OpeningsDisjoint :=
  fun _ _ _ a b hn hi => openings_disjoint_apps a b hn hi

theorem historyFromInputs : HistoryFromInputs := by
  intro H app inputs x hx
  rcases run_log_sub (H := H) (app := app) (o := {}) inputs x hx with h | h
  · simp at h
  · exact h

theorem okIsOwnExecution : OkIsOwnExecution := by
  intro H app inputs r p hp hok hreq hinj
  refine ok_is_own_execution inv_init inputs hp hok hreq fun q hq hqr => hinj q ?_ hqr
  obtain ⟨x, hx, rfl⟩ := List.mem_map.1 hq
  exact historyFromInputs H app inputs x hx

theorem declinedIsFinal : DeclinedIsFinal := by
  intro H app inputs more r p hp hd hreq hinj
  refine declined_is_final inv_init inputs more hp hd hreq fun q hq hqr => hinj q ?_ hqr
  obtain ⟨x, hx, rfl⟩ := List.mem_map.1 hq
  exact historyFromInputs H app (inputs ++ more) x hx

theorem shutdownIsFinal : ShutdownIsFinal :=
  fun _ _ inputs more _ _ hp hs hreq hinj =>
    shutdown_is_final inv_init inputs more hp hs hreq hinj

theorem shutdownIsFinalAcrossRestarts : ShutdownIsFinalAcrossRestarts :=
  fun _ _ _ in₁ in₂ _ _ hp hs hreq hnonce hinj_f hinj_r =>
    shutdown_across_restarts in₁ in₂ hp hs hreq hnonce hinj_f hinj_r

theorem declinedIsFinalAcrossRestarts : DeclinedIsFinalAcrossRestarts :=
  fun _ _ _ in₁ in₂ _ _ hp hd hreq hnonce hinj_f hinj_r =>
    declined_across_restarts in₁ in₂ hp hd hreq hnonce hinj_f hinj_r

theorem rejectionMeansNotAdmitted : RejectionMeansNotAdmitted :=
  fun _ _ inputs r b hrej hcode => step_rejected_not_logged (inv_run inputs) r b hrej hcode

theorem staleMayHaveExecuted : StaleMayHaveExecuted :=
  fun H => ⟨_, _, _, _, seqStale_after_execution H⟩

theorem nothingAfterStop : NothingAfterStop := by
  intro H app inputs more
  unfold history
  rw [run_append]
  exact (stopped_run (H := H) (app := app) (o := { run H app {} inputs with stopped := true }) rfl more).2

theorem closedLoopProgress : ClosedLoopProgress := by
  intro H app s body bd last b₀ bₙ ts accept h
  simp only [List.cons_append, drive, deliver_open s body bd b₀ accept, Option.bind_some, expected]
  let x := expectedExchange H s 0 none (opening body bd b₀)
  exact drive_rest s bd last bₙ x [x] ts h

theorem faultFreeProgress : FaultFreeProgress := by
  intro H app s body bound b0 calls hopen hcalls r0
  have h0 := step_open (H := H) (app := app) (r := r0) (b := b0) rfl rfl rfl rfl hopen
  have ih := honestCalls_log H app s calls
    { session := some r0.session, bound, high := 0,
      kept := some ⟨r0, reply H r0 .ok none (.opened bound b0.nonce)⟩, ended := false,
      log := [⟨r0, reply H r0 .ok none (.opened bound b0.nonce)⟩] }
    1 (reply H r0 .ok none (.opened bound b0.nonce)) _ rfl rfl rfl rfl rfl rfl hcalls
  constructor
  · rw [h0, ih]
    simp [r0]
  · intro last bₙ
    apply closedLoopProgress H app s body bound last b0 bₙ _ hopen
    intro t ht
    obtain ⟨⟨name, data, b⟩, hc, rfl⟩ := List.mem_map.1 ht
    obtain ⟨known, valid, v, result⟩ := hcalls _ hc
    simpa [successfulTurn, show b.result = .result v from result] using
      Middle.call (app := app) name data v b known valid result

theorem unknownIsLast : UnknownIsLast :=
  fun _ s cfg events i h => unknown_is_last s cfg events i h

theorem rejectedOnlyForOpen : RejectedOnlyForOpen :=
  fun _ s cfg events => rejected_only_open s cfg events

theorem clientTruthful : ClientTruthful :=
  fun _ app s cfg events inputs more hrecv origin hinj =>
    client_truthful app s cfg events inputs more hrecv origin hinj

theorem clientTruthfulAcrossRestarts : ClientTruthfulAcrossRestarts :=
  fun _ s cfg events runs hrecv origin hnonce hinj_f hinj_r =>
    client_truthful_across_restarts s cfg events runs hrecv origin hnonce hinj_f hinj_r

theorem historyPrefix : HistoryPrefix := by
  intro H app inputs more o
  unfold history
  rw [run_append]
  have hi : Inv H o := inv_run inputs
  refine ⟨run_log_prefix hi more, ?_⟩
  rintro (ended | stopped)
  · rcases hi with ⟨_, _, _, live⟩ | ⟨s, _, hs, _⟩
    · simp [ended] at live
    · exact ended_run hs ended more
  · exact (stopped_run stopped more).2

theorem stoppedBeforeOpen : StoppedBeforeOpen := by
  intro H app o r b bd hs stop prot op seq ack accept
  simp [step, openStep, reject, hs, stop, prot, op, seq, ack, accept]

theorem terminalCalls : TerminalCalls := by
  intro H app session bound previous log name body behavior known valid
  have nextSeq := Nat.not_succ_le_self previous.request.seq
  have delivered (code : Code) (payload : Body) (verdict : Verdict)
      (answerForCall : ∀ request : Request, request.op = .call name →
        answer H app bound request behavior = reply H request .ended (some code) payload)
      (classification : (code = .ownerFailure ∧ verdict = .unknown) ∨
        (code = .resultTooLarge ∧ verdict = .ran)) :
      terminalDelivery H app session bound previous log name body behavior code payload verdict := by
    let request : Request := ⟨2, session, previous.request.seq + 1, .call name,
      some (H (.resp previous.response)), body⟩
    have ending := answerForCall request rfl
    dsimp only [request] at ending
    unfold terminalDelivery
    refine ⟨?_, ?_, ?_⟩
    · rcases classification with ⟨rfl, _⟩ | ⟨rfl, _⟩ <;> simp [Executed, expectedExchange]
    · rcases classification with ⟨rfl, rfl⟩ | ⟨rfl, rfl⟩ <;> simp [Returned, expectedExchange]
    · simp [deliver, readyClient, readyOwner, clientStep, step, checkThenAdmit, nextSeq,
        ending, admit, expectedExchange, Ends, reply]
      rcases classification with ⟨rfl, rfl⟩ | ⟨rfl, rfl⟩ <;> rfl
  refine ⟨?_, ?_, ?_, ?_, ?_⟩
  · intro error
    refine ⟨⟨known, valid, by simp [error]⟩, delivered _ _ _ ?_ (.inl ⟨rfl, rfl⟩)⟩
    intro request operation
    simp [answer, operation, known, valid, error]
  · intro size tooLarge
    refine ⟨⟨known, valid, by simp [tooLarge]⟩, delivered _ _ _ ?_ (.inr ⟨rfl, rfl⟩)⟩
    intro request operation
    simp [answer, operation, known, valid, tooLarge]
  · intro checkFailure
    refine ⟨fun invoked => ?_, delivered _ _ _ ?_ (.inl ⟨rfl, rfl⟩)⟩
    · obtain ⟨_, _, passed⟩ := invoked
      exact passed checkFailure
    · intro request operation
      simp [answer, operation, known, valid, checkFailure]
  · intro invalid
    refine ⟨⟨known, valid, by simp [invalid]⟩, delivered _ _ _ ?_ (.inl ⟨rfl, rfl⟩)⟩
    intro request operation
    simp [answer, operation, known, valid, invalid]
  · intro size jsonLimit
    refine ⟨⟨known, valid, by simp [jsonLimit]⟩, delivered _ _ _ ?_ (.inr ⟨rfl, rfl⟩)⟩
    intro request operation
    simp [answer, operation, known, valid, jsonLimit]

theorem clientGuards : ClientGuards := by
  refine ⟨?_, fun _ _ ended idle => ended_client_run ended idle, ?_⟩
  · intro H c
    refine ⟨?_, ?_, rfl, rfl⟩
    · intro operation body blocked
      simp [clientStep, blocked.symm]
    · intro response mismatch
      cases pending : c.pending with
      | none => simp [clientStep, pending, unexpected]
      | some request => simp [clientStep, pending, unexpected, mismatch request pending]
  · intro H session cfg events client ended
    have idle := (initial_client_valid (H := H) session cfg events).cleared ended
    exact ⟨idle, ended_client_run ended idle⟩

theorem clientReplies : ClientReplies := by
  intro H c r p pending session seq req
  simp only [clientStep, pending, session, seq, req, and_self, ↓reduceIte, replyState]
  cases ho : p.outcome with
  | ok => cases r.op <;> cases p.body <;> simp [openBody]
  | declined => rfl
  | rejected => rfl
  | ended =>
    simp only [verdictOf, ho]
    cases p.code with
    | none => rfl
    | some code => cases code <;> rfl

theorem clientReceipts : ClientReceipts := by
  intro H s cfg events x hx p ret
  have source := (record_evidence s cfg events x hx).2
  rw [ret] at source
  obtain ⟨arrived, session, seq, req, _⟩ := source
  refine ⟨arrived, session, seq, req, ?_⟩
  intro app inputs more hp hk hinj
  obtain ⟨y, hy, hyr, hyp, _⟩ := kept_is_final inv_init inputs [] hp hk req (by
    rw [List.append_nil]
    intro q hq he
    obtain ⟨z, hz, rfl⟩ := List.mem_map.1 hq
    exact hinj _ (historyFromInputs H app inputs z hz) he)
  rw [List.append_nil] at hy
  have hy' := (historyPrefix H app inputs more).1.subset hy
  refine ⟨y, hy', hyr, by rw [hyp, ret], ?_⟩
  intro z hz hzr
  exact mem_eq_of_nodup_map (atMostOnce H app _) hz hy' (hzr.trans hyr.symm)

theorem rejectedOpenEvidence : RejectedOpenEvidence := by
  intro H s cfg events x hx rej
  obtain ⟨p, ret, req, hv, arrived⟩ := certain_record s cfg events x hx (by simp [rej]) (by simp [rej])
  have outcome := verdictOf_rejected (hv.trans rej)
  refine ⟨rejectedOnlyForOpen H s cfg events x hx rej, p, arrived, ret, outcome, ?_⟩
  intro app inputs hp hinj
  obtain ⟨pre, r, b, post, rfl, he⟩ := response_step inputs hp
  have hi := inv_run (H := H) (app := app) pre
  have reject : (step H app (run H app {} pre) r b).2.outcome = .rejected := by rw [he, outcome]
  have member : r ∈ requests (pre ++ .req r b :: post) := by
    clear he hi reject hp hinj
    induction pre with
    | nil => simp [requests]
    | cons i _ ih => cases i <;> simp [requests, ih]
  have same := hinj r member ((step_rejection_names hi r b reject).symm.trans
    ((congrArg Response.request he).trans req))
  subst r
  refine ⟨pre, b, post, rfl, Prod.ext (step_rejected reject) he, ?_⟩
  intro stale
  exact step_rejected_not_logged hi _ _ reject (by rw [he]; exact stale)

theorem transcriptSound : TranscriptSound := by
  intro H xs bd y h
  obtain ⟨hc, good⟩ := scan_sound h
  refine ⟨hc, hc.getLast, hc.requests_nodup, hc.seqs,
    fun i hi => ⟨hc.ack_index i hi, hc.live_index i hi⟩, ?_⟩
  intro x hx
  obtain ⟨prot, session, sess, seq, body⟩ := good x hx
  exact ⟨prot, session, sess, seq, hc.resp_req x hx, body⟩

theorem transcriptComplete : TranscriptComplete := by
  intro H app inputs o h
  have hi : Inv H o := inv_run inputs
  rcases hi with ⟨_, hl, _⟩ | ⟨_, y, _, _, hk, _⟩
  · exact absurd hl h
  have ht : Tracks H o := tracks_initial inputs
  exact ⟨y, hk, by simpa [Tracks, hk] using ht⟩

theorem transcriptCommitment : TranscriptCommitment := by
  intro H xs ys a b x y hx hy inj diff eq
  exact diff ((scan_sound hx).1.unique (scan_sound hy).1 inj eq)

theorem executionOutcomes : ExecutionOutcomes := by
  intro H app inputs entry logged
  obtain ⟨last, _, verified⟩ := transcriptComplete H app inputs (List.ne_nil_of_mem logged)
  obtain ⟨_, _, _, _, shape⟩ := (scan_sound verified).2 entry logged
  cases outcome : entry.response.outcome with
  | ok => exact Or.inl ⟨Or.inl outcome, by simp [Executed, outcome], by simp [verdictOf, outcome]⟩
  | declined =>
    refine Or.inr (Or.inl ⟨rfl, ?_, ?_, ?_⟩)
    · simp [Executed, outcome]
    · simp [Returned, outcome]
    · simp [verdictOf, outcome]
  | rejected =>
    cases entry.request.op <;> simp [admittedBody, outcome] at shape
  | ended =>
    have codes : entry.response.code = some .ownerFailure ∨
        entry.response.code = some .resultTooLarge := by
      unfold admittedBody at shape
      rw [outcome] at shape
      split at shape
      next opening => contradiction
      next ping => contradiction
      next close => contradiction
      next successfulCall => contradiction
      next unknownOperation => contradiction
      next invalidBody => contradiction
      next conflict => contradiction
      next failureCode empty => exact Or.inl failureCode
      next failureCode detail => exact Or.inl failureCode
      next oversizedCode jsonLimit => exact Or.inr oversizedCode
      next oversizedCode frameLimit => exact Or.inr oversizedCode
      next invalid => contradiction
    rcases codes with failure | oversized
    · refine Or.inr (Or.inr ⟨rfl, failure, ?_, ?_, ?_⟩)
      · simp [Executed, outcome]
      · simp [Returned, outcome, failure]
      · simp [verdictOf, outcome, failure]
    · exact Or.inl ⟨Or.inr ⟨outcome, oversized⟩, by simp [Executed, outcome],
        by simp [verdictOf, outcome, oversized]⟩

theorem namelessReplaySafe : NamelessReplaySafe := by
  refine ⟨?_, fun _ _ lossy => discard_notices lossy⟩
  intro H client notice
  cases pending : client.pending with
  | none => simp [clientStep, pending]
  | some request =>
    have recognized : notice.code ≠ .other ↔ notice.code = .shutdown ∨ notice.code = .badFrame := by
      cases notice.code with
      | shutdown | badFrame | other => simp
    have bound : notice.kept.isSome ∧ notice.kept = request.ack ↔
        ∃ identity, request.ack = some identity ∧ notice.kept = some identity := by
      constructor
      · rintro ⟨present, same⟩
        obtain ⟨identity, kept⟩ := Option.isSome_iff_exists.mp present
        exact ⟨identity, same.symm.trans kept, kept⟩
      · rintro ⟨identity, ack, kept⟩
        exact ⟨Option.isSome_iff_exists.mpr ⟨identity, kept⟩, kept.trans ack.symm⟩
    simp only [clientStep, pending, recognized, bound]

theorem retryIdentical : RetryIdentical := by
  refine ⟨?_, ?_, fun _ _ _ pending => unanswered_run pending⟩
  · intro H client
    refine ⟨?_, rfl⟩
    intro operation body idle
    cases ended : client.ended with
    | true => simp [clientStep, idle, ended]
    | false =>
      cases operation with
      | openSession =>
        cases opened : client.opened with
        | true => simp [clientStep, idle, ended, opened]
        | false => simp [clientStep, idle, ended, opened]
      | close | ping | call _ =>
        cases opened : client.opened with
        | true => simp [clientStep, idle, ended, opened]
        | false => simp [clientStep, idle, ended, opened]
  · intro H session cfg events
    exact send_bound_run (H := H) (c := { session, binding := cfg }) (by simp [SendBound]) events

open Lockstep

theorem lockstepOpenReadOnly : LockstepOpenReadOnly := by
  constructor
  · intro world reader
    simp [observe]
  · intro tick state limit before more
    obtain ⟨allocated, _⟩ := reachable tick state limit before
    have protectedReader := reader_run allocated more
    refine ⟨rfl, protectedReader.excluded, ?_⟩
    intro request result
    simp [execute]

theorem lockstepTermMonotonic : LockstepTermMonotonic := by
  constructor
  · intro world opening term
    unfold take
    split
    next guards =>
      obtain ⟨_, _, current, _⟩ := guards
      rw [current]
    next refused => rfl
  · intro world events
    obtain ⟨epoch, within⟩ := later_run world events
    refine ⟨epoch, ?_⟩
    intro sameEpoch
    obtain ⟨_, term, holder⟩ := within sameEpoch
    exact ⟨term, holder⟩

theorem lockstepTermReuse : LockstepTermReuse := by
  refine ⟨?_, rfl, rfl, rfl, rfl, rfl, Nat.lt_succ_self _, rfl⟩
  -- The sole history-retaining restart immediately follows the save.
  refine ⟨trivial, trivial, trivial, ?_, trivial, trivial, trivial⟩
  intro p found
  have eq : snapshot (Lockstep.run (initial 0 none none) reusePrefix) = p :=
    Option.some.inj found
  subst p
  rfl

theorem lockstepStepGuard : LockstepStepGuard := by
  constructor
  · intro world opening request result
    unfold execute
    split
    next guards =>
      obtain ⟨_, _, _, _, nextTick, _⟩ := guards
      rw [nextTick]
    next refused => rfl
  · intro tick state limit before world
    obtain ⟨_, floor⟩ := reachable tick state limit before
    refine ⟨?_, floor.starts, ?_⟩
    · intro more later sameEpoch
      obtain ⟨monotone, _, _⟩ := (later_run world more).within sameEpoch
      exact monotone
    · intro opening request result forbidden
      rcases forbidden with reader | notHolder
      · simp [execute, reader]
      · simp [execute, notHolder]

theorem lockstepJudgeTruthful : LockstepJudgeTruthful := by
  intro tick state limit events safe world saved archived opening term taken takeover target identity
  have valid : Valid world := valid_run tick state limit events safe
  unfold take at takeover
  split at takeover
  next accepted =>
    cases takeover
    simp only [judge]
    split
    next ran =>
      obtain ⟨atTarget, present, named⟩ := ran
      obtain ⟨request, rfl⟩ := Option.isSome_iff_exists.mp present
      obtain ⟨_, origin⟩ := valid.current
      refine ⟨fun _ => ⟨request, rfl, named, atTarget, ?_⟩, nofun, fun _ _ _ => rfl, ?_⟩
      · rw [← atTarget]
        exact origin request named
      · intro sameClock nextTick
        have sameTick := congrArg Known.tick sameClock
        omega
    next noMatch =>
      split
      next unchanged =>
        obtain ⟨sameTick, sameState, sameRequest, sameHistory, nextTick⟩ := unchanged
        have aligned := valid.line saved archived sameHistory.symm
        simp only [snapshot, sameTick, Nat.add_left_cancel_iff] at aligned
        have sameClock : world.clock = saved.known := by
          exact Known.ext sameTick sameState sameRequest sameHistory
        refine ⟨nofun, fun _ => ⟨sameClock, nextTick, aligned⟩, ?_, fun _ _ => rfl⟩
        exact fun atTarget present named => absurd ⟨atTarget, present, named⟩ noMatch
      next changed =>
        refine ⟨nofun, nofun, ?_, ?_⟩
        · exact fun atTarget present named => absurd ⟨atTarget, present, named⟩ noMatch
        · intro sameClock nextTick
          exact absurd (by simp [sameClock, nextTick]) changed
  next refused => contradiction

open Rounds

theorem roundsDeterministicOrder : RoundsDeterministicOrder := by
  intro r es b hb
  obtain ⟨_, activeRoster, _⟩ := batch_facts _ _ b hb
  have sub := (applied_sub b.1).trans activeRoster
  rw [inputs_agents]
  refine ⟨sub, r.distinct.sublist sub, inputs_exact _, ?_⟩
  intro t ha hs
  simp [inputs, applied, ha, funext hs]

theorem roundsRecordAgreement : RoundsRecordAgreement := by
  intro r es b hb recd
  obtain ⟨_, activeRoster, _⟩ := batch_facts _ _ b hb
  have nd := r.distinct.sublist activeRoster
  obtain ⟨appliedOnce, missingOnce, coverage⟩ := partition _ nd
  refine ⟨rfl, rfl, rfl, appliedOnce, missingOnce, coverage, ?_, ?_⟩
  · intro m fits
    simp [result, recd, record, inputs_agents]
  · intro c hc m n fm fn x y hx hy eq
    rw [(delivered hx).1, (delivered hy).1] at eq ⊢
    have same := mem_eq_of_nodup_map (unique_batches _ _) hb hc (Nat.add_right_cancel eq)
    rw [same]

theorem roundsExclusionPermanent : RoundsExclusionPermanent := by
  intro state failure permitted agent missingMember events
  simp only [Rounds.transition, permitted, ↓reduceIte]
  have excluded : agent ∉ (finish state failure).active := by
    obtain ⟨_, empty⟩ := List.mem_filter.mp missingMember
    intro appliedMember
    obtain ⟨_, occupied⟩ := List.mem_filter.mp appliedMember
    cases slot : state.slots agent with
    | none => simp [slot] at occupied
    | some request => simp [slot] at empty
  have absent : agent ∉ (after (finish state failure) events).active :=
    fun member => excluded ((after_sub _ events).subset member)
  refine ⟨absent, ?_, ?_, ?_⟩
  · have occupied := occupied_after (s := finish state failure) (by simp [Occupied, finish]) events
    cases slot : (after (finish state failure) events).slots agent with
    | none => rfl
    | some request => exact absurd (occupied agent request slot) absent
  · intro submission sameAgent
    simp [reserve, sameAgent, absent]
  · intro batch member
    obtain ⟨_, activeRoster, _⟩ := batch_facts _ _ batch member
    rw [record, inputs_agents]
    intro appliedMember
    exact excluded (activeRoster.subset ((applied_sub _).subset appliedMember))

theorem roundsFailureFinal : RoundsFailureFinal := by
  intro state permitted events
  simp only [Rounds.transition, permitted, ↓reduceIte]
  obtain ⟨⟨failed, noArrivals, noWaiters, slots⟩, closed, empty⟩ :=
    stopped_after (s := finish state true) (by simp [Stopped, finish]) events
  exact ⟨failed, closed, noArrivals, noWaiters, slots, empty⟩

theorem roundsBarrier : RoundsBarrier := by
  constructor
  · intro state
    refine ⟨?_, ready_iff state, ?_, ?_, ?_⟩
    · intro submission onTime live eligible compatiblePair nextRound vacant
      simp [reserve, onTime, live, eligible, compatiblePair, nextRound, vacant, ready]
    · intro failure
      simp [batches]
    · intro failure blocked
      simp [Rounds.transition, blocked]
    · intro failure permitted
      simp [Rounds.transition, permitted, finish]
  · intro roster events state
    have initialBarrier : Barrier (start roster) :=
      ⟨fun _ => nofun, fun _ => nofun⟩
    have current := barrier_after initialBarrier events
    refine ⟨current.paired, current.reserved, ?_⟩
    intro batch failure member
    obtain ⟨_, _, permitted⟩ := batch_facts _ _ (batch, failure) member
    exact (ready_iff batch).mp permitted

theorem lockstepFence : LockstepFence := by
  constructor
  · intro world slot saved archived keepHistory keepTerm
    simp [restore, archived]
  · intro world opening term taken takeover old different events abandoned request result
    have displaced : taken.holder ≠ some old.nonce := by
      unfold take at takeover
      split at takeover
      next accepted =>
        cases takeover
        exact fun same => different (Option.some.inj same.symm)
      next refused => contradiction
    simp [execute, fenced taken old.nonce events displaced abandoned]

theorem roundsReachable : RoundsReachable := by
  intro r m member k
  induction k with
  | zero => exact ⟨[], rfl, rfl, member, rfl, rfl, rfl, rfl, fun _ => rfl⟩
  | succ k ih =>
    obtain ⟨es, closed, live, active, free, time, wait, arrivals, empty⟩ := ih
    refine ⟨es ++ [.submit ⟨m, 0, k + 1, k⟩, .deadline, .add m, .close false, .release 0], ?_⟩
    simp only [after] at *
    simp [List.foldl_append, Rounds.transition, reserve, compatible, ready, finish, applied,
      closed, live, active, free, time, wait, arrivals, empty]

end NCP2.Audit

#print axioms NCP2.Audit.namelessReplaySafe
#print axioms NCP2.Audit.retryIdentical

#print axioms NCP2.Audit.atMostOnce
#print axioms NCP2.Audit.inOrder
#print axioms NCP2.Audit.acknowledged
#print axioms NCP2.Audit.nothingAfterEnd
#print axioms NCP2.Audit.rejectedChangesNothing
#print axioms NCP2.Audit.retransmissionIdentical
#print axioms NCP2.Audit.commitment
#print axioms NCP2.Audit.openingsDisjoint
#print axioms NCP2.Audit.okIsOwnExecution
#print axioms NCP2.Audit.declinedIsFinal
#print axioms NCP2.Audit.shutdownIsFinal
#print axioms NCP2.Audit.shutdownIsFinalAcrossRestarts
#print axioms NCP2.Audit.declinedIsFinalAcrossRestarts
#print axioms NCP2.Audit.rejectionMeansNotAdmitted
#print axioms NCP2.Audit.staleMayHaveExecuted
#print axioms NCP2.Audit.nothingAfterStop
#print axioms NCP2.Audit.historyFromInputs
#print axioms NCP2.Audit.faultFreeProgress
#print axioms NCP2.Audit.unknownIsLast
#print axioms NCP2.Audit.rejectedOnlyForOpen
#print axioms NCP2.Audit.clientTruthful
#print axioms NCP2.Audit.clientTruthfulAcrossRestarts
#print axioms NCP2.Audit.historyPrefix
#print axioms NCP2.Audit.stoppedBeforeOpen
#print axioms NCP2.Audit.closedLoopProgress
#print axioms NCP2.Audit.terminalCalls
#print axioms NCP2.Audit.clientGuards
#print axioms NCP2.Audit.clientReplies
#print axioms NCP2.Audit.clientReceipts
#print axioms NCP2.Audit.rejectedOpenEvidence
#print axioms NCP2.Audit.transcriptSound
#print axioms NCP2.Audit.transcriptComplete
#print axioms NCP2.Audit.transcriptCommitment
#print axioms NCP2.Audit.executionOutcomes
#print axioms NCP2.Audit.lockstepOpenReadOnly
#print axioms NCP2.Audit.lockstepTermMonotonic
#print axioms NCP2.Audit.lockstepTermReuse
#print axioms NCP2.Audit.lockstepStepGuard
#print axioms NCP2.Audit.lockstepJudgeTruthful
#print axioms NCP2.Audit.roundsDeterministicOrder
#print axioms NCP2.Audit.roundsRecordAgreement
#print axioms NCP2.Audit.roundsExclusionPermanent
#print axioms NCP2.Audit.roundsFailureFinal
#print axioms NCP2.Audit.roundsBarrier
#print axioms NCP2.Audit.lockstepFence
#print axioms NCP2.Audit.roundsReachable
