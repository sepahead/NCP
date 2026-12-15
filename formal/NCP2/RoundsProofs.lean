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
    exact ⟨active, by cases h : s.slots a <;> simp_all⟩
  · rintro ⟨active, occupied⟩
    exact List.mem_map.mpr ⟨m, by simp [applied, active, occupied], by simp [occupied]⟩

theorem step_sub (s : State) (e : Event) : (transition s e).active.Sublist s.active := by
  cases e <;> simp only [transition, reserve] <;> repeat' split
  all_goals first | exact List.Sublist.refl _ | exact applied_sub _

theorem after_sub (s : State) (events : List Event) :
    (after s events).active.Sublist s.active := by
  induction events generalizing s with
  | nil => exact List.Sublist.refl _
  | cons e es ih => exact (ih (transition s e)).trans (step_sub s e)

def Occupied (s : State) : Prop :=
  ∀ m id, s.slots m = some id → m ∈ s.active

theorem occupied_step {s : State} (h : Occupied s) (e : Event) :
    Occupied (transition s e) := by
  cases e <;> simp only [transition, reserve] <;> try split
  all_goals first | exact h | skip
  · rename_i checks
    intro m id hm
    simp only at hm
    split at hm
    · subst m
      exact checks.2.2.1
    · exact h m id hm
  · simp [Occupied, finish]

theorem occupied_after {s : State} (h : Occupied s) (events : List Event) :
    Occupied (after s events) := by
  induction events generalizing s with
  | nil => exact h
  | cons e es ih => exact ih (occupied_step h e)

theorem closed_le (s : State) (e : Event) : s.closed ≤ (transition s e).closed := by
  cases e <;> simp only [transition, reserve] <;> repeat' split
  all_goals simp [finish]

theorem batch_facts (s : State) (events : List Event) :
    ∀ b ∈ batches s events, s.closed ≤ b.1.closed ∧ b.1.active.Sublist s.active ∧ ready b.1 := by
  induction events generalizing s with
  | nil => simp [batches]
  | cons e es ih =>
    have next : ∀ b ∈ batches (transition s e) es,
        s.closed ≤ b.1.closed ∧ b.1.active.Sublist s.active ∧ ready b.1 := by
      intro b hb
      obtain ⟨le, sub, h⟩ := ih _ b hb
      exact ⟨Nat.le_trans (closed_le s e) le, sub.trans (step_sub s e), h⟩
    cases e <;> try exact next
    rename_i f
    cases hr : ready s with
    | false => simpa [batches, transition, hr] using next
    | true =>
      simp only [batches, hr, ↓reduceIte, List.mem_cons]
      intro b hb
      rcases hb with rfl | tail
      · exact ⟨Nat.le_refl _, List.Sublist.refl _, hr⟩
      · exact next b (by simpa [transition, hr] using tail)

theorem unique_batches (s : State) (events : List Event) :
    ((batches s events).map (fun b => b.1.closed)).Nodup := by
  induction events generalizing s with
  | nil => simp [batches]
  | cons e es ih =>
    cases e <;> try exact ih _
    rename_i f
    simp only [batches]
    split
    · rw [List.map_cons, List.nodup_cons]
      refine ⟨?_, ih _⟩
      intro mem
      obtain ⟨b, hb, he⟩ := List.mem_map.mp mem
      have le : s.closed + 1 ≤ b.1.closed := (batch_facts _ _ b hb).1
      change b.1.closed = s.closed at he
      omega
    · exact ih _

theorem delivered {b : State × Bool} {m : Nat} {fits : Bool} {r : RoundRecord}
    (h : result b m fits = some r) : r = record b.1 ∧ m ∈ r.agents ∧ b.2 = false ∧ fits = true := by
  unfold result at h
  split at h
  · rename_i checks
    cases h
    simpa [record, inputs_agents] using And.intro checks.2.2 (And.intro checks.1 checks.2.1)
  · contradiction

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
  obtain ⟨f, a, w, slots⟩ := hs
  cases e <;> simp [Stopped, transition, reserve, ready, f, a, w, slots]

theorem stopped_after {s : State} (hs : Stopped s) (events : List Event) :
    Stopped (after s events) ∧ (after s events).closed = s.closed ∧ batches s events = [] := by
  induction events generalizing s with
  | nil => exact ⟨hs, rfl, rfl⟩
  | cons e es ih =>
    obtain ⟨step, eq⟩ := stopped_step hs e
    obtain ⟨stop, same, empty⟩ := ih step
    refine ⟨stop, same.trans eq, ?_⟩
    cases e <;> try exact empty
    simpa [batches, transition, ready, hs.1] using empty

end NCP2.Rounds
