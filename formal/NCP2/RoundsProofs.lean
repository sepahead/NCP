import NCP2.Rounds
import NCP2.Client

namespace NCP2.Rounds

theorem applied_sub (s : State) : (applied s).Sublist s.active :=
  List.filter_sublist

theorem inputs_agents (s : State) : (inputs s).map Prod.fst = applied s := by
  simp [inputs, Function.comp_def]

theorem inputs_exact (s : State) (m id : Nat) :
    (m, id) ∈ inputs s ↔ m ∈ s.active ∧ s.slots m = some id := by
  constructor
  · intro hm
    obtain ⟨a, ha, he⟩ := List.mem_map.mp hm
    obtain ⟨rfl, rfl⟩ := Prod.mk.inj he
    obtain ⟨active, occupied⟩ := List.mem_filter.mp ha
    refine ⟨active, ?_⟩
    cases slot : s.slots a with
    | none => simp [slot] at occupied
    | some request => rfl
  · rintro ⟨active, occupied⟩
    exact List.mem_map.mpr ⟨m, by simp [applied, active, occupied], by simp [occupied]⟩

theorem step_sub (s : State) (e : Event) : (transition s e).active.Sublist s.active := by
  cases e with
  | submit submission =>
    simp only [transition, reserve]
    split
    next accepted => exact List.Sublist.refl _
    next refused => exact List.Sublist.refl _
  | add _ | deadline | release _ => exact List.Sublist.refl _
  | close failure =>
    simp only [transition]
    split
    next readyNow => exact applied_sub s
    next blocked => exact List.Sublist.refl _

theorem after_sub (s : State) (events : List Event) :
    (after s events).active.Sublist s.active := by
  induction events generalizing s with
  | nil => exact List.Sublist.refl _
  | cons e es ih => exact (ih (transition s e)).trans (step_sub s e)

def Occupied (s : State) : Prop :=
  ∀ m id, s.slots m = some id → m ∈ s.active

theorem occupied_step {s : State} (h : Occupied s) (e : Event) :
    Occupied (transition s e) := by
  cases e with
  | submit submission =>
    simp only [transition, reserve]
    split
    next guards =>
      obtain ⟨_, _, active, _, _, _⟩ := guards
      intro agent request occupied
      dsimp only at occupied
      split at occupied
      next same => exact same.symm ▸ active
      next other => exact h agent request occupied
    next refused => exact h
  | add _ | deadline | release _ => exact h
  | close failure =>
    simp only [transition]
    split
    next readyNow => exact fun _ _ => nofun
    next blocked => exact h

theorem occupied_after {s : State} (h : Occupied s) (events : List Event) :
    Occupied (after s events) := by
  induction events generalizing s with
  | nil => exact h
  | cons e es ih => exact ih (occupied_step h e)

theorem closed_le (s : State) (e : Event) : s.closed ≤ (transition s e).closed := by
  cases e with
  | submit submission =>
    simp only [transition, reserve]
    split
    next accepted => exact Nat.le_refl _
    next refused => exact Nat.le_refl _
  | add _ | deadline | release _ => exact Nat.le_refl _
  | close failure =>
    simp only [transition]
    split
    next readyNow => exact Nat.le_succ _
    next blocked => exact Nat.le_refl _

theorem batch_facts (s : State) (events : List Event) :
    ∀ b ∈ batches s events, s.closed ≤ b.1.closed ∧ b.1.active.Sublist s.active ∧ ready b.1 := by
  induction events generalizing s with
  | nil => simp [batches]
  | cons e es ih =>
    have later : ∀ batch ∈ batches (transition s e) es,
        s.closed ≤ batch.1.closed ∧ batch.1.active.Sublist s.active ∧ ready batch.1 := by
      intro batch member
      obtain ⟨number, roster, permitted⟩ := ih _ batch member
      exact ⟨Nat.le_trans (closed_le s e) number, roster.trans (step_sub s e), permitted⟩
    cases e with
    | submit _ | add _ | release _ | deadline => exact later
    | close failure =>
      cases permitted : ready s with
      | false => simpa [batches, transition, permitted] using later
      | true =>
        simp only [batches, permitted, ↓reduceIte, List.mem_cons]
        intro batch member
        rcases member with rfl | tail
        · exact ⟨Nat.le_refl _, List.Sublist.refl _, permitted⟩
        · exact later batch (by simpa [transition, permitted] using tail)

theorem unique_batches (s : State) (events : List Event) :
    ((batches s events).map (fun b => b.1.closed)).Nodup := by
  induction events generalizing s with
  | nil => simp [batches]
  | cons e es ih =>
    cases e with
    | submit _ | add _ | release _ | deadline => exact ih _
    | close failure =>
      simp only [batches]
      split
      next permitted =>
        rw [List.map_cons, List.nodup_cons]
        refine ⟨?_, ih _⟩
        intro repeated
        obtain ⟨batch, member, sameNumber⟩ := List.mem_map.mp repeated
        have later : s.closed + 1 ≤ batch.1.closed := (batch_facts _ _ batch member).1
        change batch.1.closed = s.closed at sameNumber
        omega
      next blocked => exact ih _

theorem delivered {batch : State × Bool} {agent : Nat} {fits : Bool} {receipt : RoundRecord}
    (delivery : result batch agent fits = some receipt) :
    receipt = record batch.1 ∧ agent ∈ receipt.agents ∧ batch.2 = false ∧ fits = true := by
  unfold result at delivery
  split at delivery
  next guards =>
    obtain ⟨success, fitsReply, appliedAgent⟩ := guards
    cases delivery
    exact ⟨rfl, by simpa [record, inputs_agents] using appliedAgent,
      by simpa using success, fitsReply⟩
  next unavailable => contradiction

theorem partition (s : State) (nd : s.active.Nodup) :
    (record s).agents.Nodup ∧ (record s).missing.Nodup ∧
    ∀ m, (m ∈ (record s).agents ∨ m ∈ (record s).missing ↔ m ∈ s.active) ∧
         (m ∈ (record s).agents → m ∉ (record s).missing) := by
  simp only [record, inputs_agents]
  refine ⟨nd.sublist (applied_sub s), nd.sublist List.filter_sublist, ?_⟩
  intro m
  cases h : s.slots m <;> simp [applied, missing, h]

def Stopped (s : State) : Prop :=
  s.failed = true ∧ s.arrivals = [] ∧ s.waiting = [] ∧ ∀ m, s.slots m = none

theorem stopped_step {s : State} (hs : Stopped s) (e : Event) :
    Stopped (transition s e) ∧ (transition s e).closed = s.closed := by
  obtain ⟨failed, empty, nobody, slots⟩ := hs
  cases e with
  | submit _ => simp [Stopped, transition, reserve, failed, empty, nobody, slots]
  | close _ => simp [Stopped, transition, ready, failed, empty, nobody, slots]
  | add _ | release _ | deadline => simp [Stopped, transition, failed, empty, nobody, slots]

theorem stopped_after {s : State} (hs : Stopped s) (events : List Event) :
    Stopped (after s events) ∧ (after s events).closed = s.closed ∧ batches s events = [] := by
  induction events generalizing s with
  | nil => exact ⟨hs, rfl, rfl⟩
  | cons e es ih =>
    obtain ⟨step, eq⟩ := stopped_step hs e
    obtain ⟨stop, same, empty⟩ := ih step
    refine ⟨stop, same.trans eq, ?_⟩
    cases e with
    | submit _ | add _ | release _ | deadline => exact empty
    | close failure => simpa [batches, transition, ready, hs.1] using empty

/-- A session names at most one agent and an agent uses at most one session. -/
def Paired (bound : List (Nat × Nat)) : Prop :=
  ∀ first ∈ bound, ∀ second ∈ bound, first.1 = second.1 ↔ first.2 = second.2

theorem paired_cons {s : State} (paired : Paired s.bound) {q : Submission}
    (compatibleNow : compatible s q) : Paired ((q.agent, q.session) :: s.bound) := by
  have agrees (pair : Nat × Nat) (member : pair ∈ s.bound) :
      pair.1 = q.agent ↔ pair.2 = q.session := by
    have test := List.all_eq_true.mp compatibleNow pair member
    have same : (pair.1 == q.agent) = (pair.2 == q.session) := beq_iff_eq.mp test
    rw [← beq_iff_eq, ← beq_iff_eq (a := pair.2), same]
  intro first firstMember second secondMember
  rcases List.mem_cons.mp firstMember with rfl | earlier
  · rcases List.mem_cons.mp secondMember with rfl | other
    · exact iff_of_true rfl rfl
    · exact eq_comm.trans ((agrees second other).trans eq_comm)
  · rcases List.mem_cons.mp secondMember with rfl | other
    · exact agrees first earlier
    · exact paired first earlier second other

structure Barrier (s : State) : Prop where
  paired : Paired s.bound
  reserved : ∀ agent ∈ s.waiting, agent ∈ s.active ∧ (s.slots agent).isSome

theorem barrier_step {s : State} (before : Barrier s) (event : Event) :
    Barrier (transition s event) := by
  cases event with
  | submit submission =>
    simp only [transition, reserve]
    split
    next guards =>
      obtain ⟨_, _, active, compatibleNow, _, _⟩ := guards
      constructor
      · dsimp only
        split
        next existing => exact before.paired
        next newPair => exact paired_cons before.paired compatibleNow
      · intro agent waiting
        rcases List.mem_cons.mp waiting with rfl | earlier
        · exact ⟨active, by simp⟩
        · obtain ⟨eligible, occupied⟩ := before.reserved agent earlier
          refine ⟨eligible, ?_⟩
          dsimp only
          split
          next replaced => rfl
          next unchanged => exact occupied
    next refused => exact before
  | add agent =>
    refine ⟨before.paired, ?_⟩
    intro waiting member
    exact before.reserved waiting (List.mem_of_mem_erase member)
  | release session =>
    refine ⟨?_, before.reserved⟩
    intro first firstMember second secondMember
    exact before.paired first (List.mem_filter.mp firstMember).1 second
      (List.mem_filter.mp secondMember).1
  | deadline => exact ⟨before.paired, before.reserved⟩
  | close failure =>
    simp only [transition]
    split
    next permitted => exact ⟨before.paired, fun _ => nofun⟩
    next blocked => exact before

theorem barrier_after {s : State} (initial : Barrier s) (events : List Event) :
    Barrier (after s events) := by
  induction events generalizing s with
  | nil => exact initial
  | cons event rest ih => exact ih (barrier_step initial event)

theorem ready_iff (s : State) :
    ready s = true ↔ s.failed = false ∧ s.arrivals ≠ [] ∧ s.waiting = [] ∧
      (s.expired = true ∨ ∀ agent ∈ s.active, (s.slots agent).isSome) := by
  simp [ready, and_assoc]

end NCP2.Rounds
