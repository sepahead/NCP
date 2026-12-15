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
  intro H app s bd k xs name body b known valid
  have hn : ¬ k.request.seq + 1 ≤ k.request.seq := by omega
  refine ⟨?_, ?_, ?_, ?_, ?_⟩
  all_goals
    intros
    simp [Invoked, terminalDelivery, expectedExchange, Executed, Returned, deliver, readyClient,
      readyOwner, clientStep, step, checkThenAdmit, answer, admit, reply, Ends, verdictOf, *]

theorem clientGuards : ClientGuards := by
  intro H c
  constructor
  · intro op body h
    simp [clientStep, h.symm]
  · constructor
    · intro p h
      cases hp : c.pending with
      | none => simp [clientStep, hp, unexpected]
      | some r => simp [clientStep, hp, unexpected, h r hp]
    · exact ⟨rfl, rfl⟩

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
  have outcome : p.outcome = .rejected := by
    rw [rej] at hv
    unfold verdictOf at hv
    split at hv <;> simp_all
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
  intro H app inputs x hx
  obtain ⟨y, _, verify⟩ := transcriptComplete H app inputs (List.ne_nil_of_mem hx)
  obtain ⟨_, _, _, _, shape⟩ := (scan_sound verify).2 x hx
  unfold admittedBody at shape
  split at shape <;> simp_all [Returned, Executed, verdictOf]

theorem namelessReplaySafe : NamelessReplaySafe := by
  intro H c n
  cases h : c.pending with
  | none => simp [clientStep, h]
  | some r =>
    cases n with
    | mk code session kept =>
      cases code <;> cases kept <;> cases ha : r.ack <;>
        simp [clientStep, h, ha]

theorem retryIdentical : RetryIdentical := by
  intro H c
  constructor
  · intro op body hp
    simp only [clientStep, hp]
    repeat' split
    all_goals simp [hp]
  · rfl

open Lockstep

theorem lockstepOpenReadOnly : LockstepOpenReadOnly := by
  intro w reader
  simp [observe]

theorem lockstepTermMonotonic : LockstepTermMonotonic := by
  refine ⟨?_, later_run⟩
  intro w o t
  unfold take
  split
  · rename_i h
    rw [h.2.2.1]
  · rfl

theorem lockstepTermReuse : LockstepTermReuse := by
  unfold LockstepTermReuse
  decide

theorem lockstepStepGuard : LockstepStepGuard := by
  intro w o r result
  unfold execute
  split
  · rename_i h
    rw [h.2.2.2.2.1]
  · rfl

theorem lockstepJudgeTruthful : LockstepJudgeTruthful := by
  intro tick state limit events w p hp o t z ht target id
  have good : Valid w := valid_run tick state limit events
  unfold take at ht
  split at ht
  · cases ht
    simp only [judge]
    split
    · rename_i h
      obtain ⟨i, rfl⟩ := Option.isSome_iff_exists.mp h.2.1
      refine ⟨fun _ => ⟨i, rfl, h.2.2, h.1, ?_⟩, by simp, by simp, ?_⟩
      · rw [← h.1]
        exact good.current.2 i h.2.2
      · intro same
        have := congrArg Known.tick same
        omega
    · split
      · rename_i h
        obtain ⟨a, b, c, d, e⟩ := h
        have line := good.line p hp d.symm
        simp only [snapshot, a, Nat.add_left_cancel_iff] at line
        refine ⟨by simp, (fun _ => ⟨?_, e, line⟩), by omega, by simp⟩
        exact Known.mk.injEq _ _ _ _ _ _ _ _ |>.mpr ⟨a, b, c, d⟩
      · rename_i hn hm
        refine ⟨by simp, by simp, ?_, ?_⟩
        · exact fun a b c => absurd ⟨a, b, c⟩ hn
        · intro same tickEq
          exact absurd (by simp [same, tickEq]) hm
  · contradiction

open Rounds

theorem roundsDeterministicOrder : RoundsDeterministicOrder := by
  intro r es b hb
  have sub := (applied_sub b.1).trans (batch_facts _ _ b hb).2.1
  rw [inputs_agents]
  refine ⟨sub, r.distinct.sublist sub, inputs_exact _, ?_⟩
  intro t ha hs
  simp [inputs, applied, ha, funext hs]

theorem roundsRecordAgreement : RoundsRecordAgreement := by
  intro r es b hb recd
  have nd := r.distinct.sublist (batch_facts _ _ b hb).2.1
  obtain ⟨a, d, p⟩ := partition _ nd
  refine ⟨rfl, rfl, rfl, a, d, p, ?_, ?_⟩
  · intro m fits
    simp [result, recd, record, inputs_agents]
  · intro c hc m n fm fn x y hx hy eq
    rw [(delivered hx).1, (delivered hy).1] at eq ⊢
    have same := mem_eq_of_nodup_map (unique_batches _ _) hb hc (Nat.add_right_cancel eq)
    rw [same]

theorem roundsExclusionPermanent : RoundsExclusionPermanent := by
  intro s f hr m hm events
  simp only [Rounds.transition, hr, ↓reduceIte]
  have absent : m ∉ (finish s f).active := by
    have empty := (List.mem_filter.mp hm).2
    intro mem
    have full := (List.mem_filter.mp mem).2
    cases h : s.slots m <;> simp_all
  have later : m ∉ (after (finish s f) events).active :=
    fun h => absent ((after_sub _ events).subset h)
  refine ⟨later, ?_, ?_, ?_⟩
  · have occ := occupied_after (s := finish s f) (by simp [Occupied, finish]) events
    cases h : (after (finish s f) events).slots m with
    | none => rfl
    | some id => exact absurd (occ _ _ h) later
  · intro q hq
    simp [reserve, hq, later]
  · intro b hb
    rw [record, inputs_agents]
    exact fun h => absent (((applied_sub _).trans (batch_facts _ _ b hb).2.1).subset h)

theorem roundsFailureFinal : RoundsFailureFinal := by
  intro s hr events
  simp only [Rounds.transition, hr, ↓reduceIte]
  obtain ⟨⟨f, a, w, slots⟩, eq, empty⟩ :=
    stopped_after (s := finish s true) (by simp [Stopped, finish]) events
  exact ⟨f, eq, a, w, slots, empty⟩

theorem roundsBarrier : RoundsBarrier := by
  intro s
  refine ⟨?_, ?_, ?_, ?_⟩
  · intro q e f a b k h
    simp [reserve, e, f, a, b, k, h, ready]
  · simp [ready, and_assoc]
  · intro f
    simp [batches]
  · intro f h
    simp [Rounds.transition, h]

theorem lockstepFence : LockstepFence := by
  intro w o t z ht old different events abandoned r result
  have off : z.holder ≠ some old.nonce := by
    unfold take at ht
    split at ht
    · cases ht
      exact fun he => different (Option.some.inj he.symm)
    · contradiction
  simp [execute, fenced z old.nonce events off abandoned]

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
