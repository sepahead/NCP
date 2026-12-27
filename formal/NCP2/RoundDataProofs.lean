import NCP2.RoundData
import NCP2.RoundsProofs

namespace NCP2.RoundData
open Rounds

/-- Index agreement includes the opening's whole packet, not just a
reconstructed body. `past` is proof information, never an input to move. -/
private def Stored (past : List Action) (s : Table) : Prop :=
  ∀ m, (s.slot m).map Packet.identity = s.core.slots m ∧
    ∀ p, s.slot m = some p → p.member = m ∧ p.round = s.core.closed + 1 ∧ .submit p ∈ past

private theorem advance (past : List Action) (s : Table) (a : Action) (h : Stored past s) :
    Stored (past ++ [a]) (move s a) := by
  have old (m : Nat) (p : Packet) (eq : s.slot m = some p) :
      p.member = m ∧ p.round = s.core.closed + 1 ∧ Action.submit p ∈ past ++ [a] := by
    obtain ⟨member, round, seen⟩ := (h m).2 p eq
    exact ⟨member, round, List.mem_append_left _ seen⟩
  intro m
  cases a with
  | deadline | release _ => exact ⟨(h m).1, old m⟩
  | add p => simp only [move]; split <;> exact ⟨(h m).1, old m⟩
  | close failed =>
    simp only [move]
    split
    · exact ⟨rfl, fun _ => nofun⟩
    · exact ⟨(h m).1, old m⟩
  | submit p =>
    simp only [move, reserve]
    by_cases accepted : !s.core.expired ∧ !s.core.failed ∧ p.header.agent ∈ s.core.active ∧
        compatible s.core p.header ∧ p.header.round = s.core.closed + 1 ∧ s.core.slots p.header.agent = none
    · have empty : s.core.slots p.member = none := accepted.2.2.2.2.2
      have correct : p.round = s.core.closed + 1 := accepted.2.2.2.2.1
      simp only [ite_eq_left accepted]
      by_cases same : m = p.member
      · subst m
        simp [Packet.header, empty, correct]
      · simp only [Packet.header, empty, ↓reduceIte, true_and, same]
        exact ⟨(h m).1, old m⟩
    · simp only [ite_eq_right accepted]
      split
      next impossible => simp [impossible.1] at impossible
      next => exact ⟨(h m).1, old m⟩

private theorem stored (r : Roster) (actions : List Action) : Stored actions (run r actions) := by
  have aux (s : Table) (past : List Action) (h : Stored past s) :
      Stored (past ++ actions) (actions.foldl move s) := by
    induction actions generalizing s past with
    | nil => simpa using h
    | cons a rest ih => simpa using ih _ _ (advance past s a h)
  exact aux { core := start r } [] (fun _ => ⟨rfl, fun _ => nofun⟩)

/-- Every table is a refinement of some prefix of the previous reservation
model. A wrong add token makes no transition in the old model. -/
private theorem refinement (r : Roster) (actions : List Action) :
    ∃ events, (run r actions).core = after (start r) events := by
  have aux (s : Table) : ∃ events, (actions.foldl move s).core = after s.core events := by
    induction actions generalizing s with
    | nil => exact ⟨[], rfl⟩
    | cons a rest ih =>
      obtain ⟨es, eq⟩ := ih (move s a)
      rw [List.foldl_cons, eq]
      cases a with
      | deadline => exact ⟨.deadline :: es, rfl⟩
      | release o => exact ⟨.release o :: es, rfl⟩
      | submit p =>
        refine ⟨.submit p.header :: es, ?_⟩
        simp only [move]; split <;> rfl
      | add p =>
        simp only [move]; split
        · exact ⟨.add p.member :: es, rfl⟩
        · exact ⟨es, rfl⟩
      | close f =>
        refine ⟨.close f :: es, ?_⟩
        simp only [move, after, List.foldl_cons, transition]; split <;> rfl
  exact aux _

private theorem inOrder {past : List Action} {s : Table} (h : Stored past s)
    (ms : List Nat) (occupied : ∀ m ∈ ms, (s.core.slots m).isSome) :
    (ms.filterMap s.slot).map (fun p => (p.member, p.identity)) =
      ms.map (fun m => (m, (s.core.slots m).getD 0)) := by
  induction ms with
  | nil => rfl
  | cons m rest ih =>
    have tail := ih (fun n mem => occupied n (List.mem_cons_of_mem _ mem))
    have first := occupied m (List.mem_cons_self ..)
    have eq := (h m).1
    cases slot : s.slot m with
    | none => simp [← eq, slot] at first
    | some p => simp [slot, tail, ← eq, ((h m).2 p slot).1]

theorem orderedPayloads (r : Roster) (actions : List Action) (ps : List Packet)
    (called : invoke (run r actions) = some ps) :
    let s := (run r actions).core
    (ps.map (fun p => (p.member, p.identity)) = inputs s) ∧
    (ps.map Packet.member).Sublist r.members ∧
    (ps.map Packet.member).Nodup ∧ s.waiting = [] ∧ Paired s.bound ∧
    (∀ p ∈ ps, .submit p ∈ actions ∧ p.round = s.closed + 1) := by
  have h := stored r actions
  obtain ⟨events, projected⟩ := refinement r actions
  generalize run r actions = t at *
  unfold invoke at called
  split at called
  next readyNow =>
    cases called
    have ids : (batch t).map (fun p => (p.member, p.identity)) = inputs t.core :=
      inOrder h _ (fun _ mem => (List.mem_filter.mp mem).2)
    have names : (batch t).map Packet.member = applied t.core := by
      rw [← inputs_agents, ← ids]; simp [Function.comp_def]
    have sub : ((batch t).map Packet.member).Sublist r.members := by
      rw [names, projected]
      exact (applied_sub _).trans (after_sub (start r) events)
    have barrier : Barrier t.core := by
      rw [projected]
      exact barrier_after (s := start r) ⟨by simp [Paired, start], by simp [start]⟩ events
    refine ⟨ids, sub, r.distinct.sublist sub, ?_, barrier.paired, ?_⟩
    · simp [ready] at readyNow
      exact readyNow.1.2
    · intro p mem
      obtain ⟨m, _, eq⟩ := List.mem_filterMap.mp mem
      have facts := ((h m).2 p eq).2
      exact ⟨facts.2, facts.1⟩
  next => contradiction

/-- In particular no occupied member can disappear, including one whose
attachment has length zero. No default payload fills an absent slot. -/
theorem batchExact (r : Roster) (actions : List Action) (p : Packet) :
    let t := run r actions
    p ∈ batch t ↔ t.slot p.member = some p := by
  have h := stored r actions
  obtain ⟨events, projected⟩ := refinement r actions
  generalize run r actions = t at *
  constructor
  · intro member
    obtain ⟨m, _, eq⟩ := List.mem_filterMap.mp member
    rw [((h m).2 p eq).1]
    exact eq
  · intro eq
    have occupied : Occupied t.core := by
      rw [projected]
      exact occupied_after (s := start r) (by simp [Occupied, start]) events
    have slot := (h p.member).1.symm
    rw [eq] at slot
    refine List.mem_filterMap.mpr ⟨p.member, ?_, eq⟩
    exact List.mem_filter.mpr ⟨occupied _ _ slot, by simp [slot]⟩

/-- Ending an older opening cannot remove a later binding to the same member. -/
theorem releaseExact (s : Table) (m current old : Nat) :
    (m, current) ∈ (move s (.release old)).core.bound ↔
      (m, current) ∈ s.core.bound ∧ current ≠ old := by
  simp [move, transition]

/-- No second packet can replace any part of the reserved input. -/
theorem immutable (r : Roster) (as : List Action) (m : Nat) (p q : Packet)
    (held : (run r as).slot m = some p) :
    (move (run r as) (.submit q)).slot m = some p := by
  have h := ((stored r as) m).1
  simp only [move]
  split
  next accepted =>
    have ne : m ≠ q.member := by
      intro eq
      rw [eq, accepted.1] at h
      rw [eq] at held
      simp [held] at h
    simp [ne, held]
  next => exact held

end NCP2.RoundData
