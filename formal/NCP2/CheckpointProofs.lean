import NCP2.Checkpoint
import NCP2.LockstepProofs
import Projection

namespace NCP2.Checkpoint
open Lockstep Projection.Restart

def executable : API Visible :=
  ⟨Visible.clock, Visible.epoch, direct,
    fun v d => { v with clock := { v.clock with state := d } }⟩

def erase (m : Machine World) : Machine Visible := ⟨project m.core, m.phase⟩

private theorem one (m : Machine World) (a : Action) :
    turn executable (erase m) a = erase (turn recorded m a) := by
  obtain ⟨w, p⟩ := m
  cases a <;> cases p <;> simp only [turn, tryCheckpoint, executable, recorded, erase,
    actProjection, Option.getD_none, Option.getD_some]
  all_goals try rfl
  case enter.checking o r =>
    by_cases same : (transition w (.advance o r none)).clock.tick = w.clock.tick <;>
      simp only [project, same, ↓reduceIte]
  all_goals simp only [project]; grind

/-- Any interleaving, even an operator error, has the same executable trace
prefixes after deleting all start records and all checkpoint counts. -/
theorem erasure (m : Machine World) (actions : List Action) :
    actions.foldl (turn executable) (erase m) = erase (actions.foldl (turn recorded) m) := by
  induction actions generalizing m with
  | nil => rfl
  | cons a rest ih => simp only [List.foldl_cons, one, ih]

/-- The difference is strict while a start is in flight. A condition only on
starts *after* a live monitor read would miss such a step. -/
structure Sound (m : Machine World) : Prop where
  valid : Valid m.core
  cut : ∀ p ∈ m.core.saved, p.count + countInFlight m.phase ≤ m.core.starts.length

private theorem preserve {m : Machine World} (good : Sound m) (a : Action) (ok : Allowed m a) :
    Sound (turn recorded m a) ∧ m.core.starts <+: (turn recorded m a).core.starts := by
  obtain ⟨w, ph⟩ := m
  obtain ⟨valid, cut⟩ := good
  change Valid w at valid
  change ∀ p ∈ w.saved, p.count + countInFlight ph ≤ w.starts.length at cut
  have unchanged : Sound ⟨w, ph⟩ := ⟨valid, cut⟩
  have prior : ∀ p ∈ w.saved, p.count ≤ w.starts.length := by
    intro p mem
    have := cut p mem
    omega
  have quiet : Sound ⟨w, .free⟩ := ⟨valid, prior⟩
  cases a with
  | openSession reader =>
    exact ⟨⟨valid_step valid (.openSession reader) trivial, cut⟩, List.prefix_refl _⟩
  | checkpoint =>
    cases ph with
    | checking _ _ | active _ => exact ⟨unchanged, List.prefix_refl _⟩
    | free =>
      refine ⟨⟨valid_save valid, ?_⟩, List.prefix_refl _⟩
      intro p mem
      rcases List.mem_cons.mp mem with rfl | old
      · exact Nat.le_refl _
      · exact prior p old
  | reserve o r =>
    cases ph with
    | free => exact ⟨⟨valid, prior⟩, List.prefix_refl _⟩
    | checking _ _ | active _ => exact ⟨unchanged, List.prefix_refl _⟩
  | cancelCheck =>
    cases ph with
    | checking _ _ => exact ⟨quiet, List.prefix_refl _⟩
    | free | active _ => exact ⟨unchanged, List.prefix_refl _⟩
  | finish digest =>
    cases ph with
    | free | checking _ _ => exact ⟨unchanged, List.prefix_refl _⟩
    | active _ =>
      exact ⟨⟨⟨valid.current, valid.past, valid.line, valid.archive⟩, prior⟩, List.prefix_refl _⟩
  | take o term =>
    cases ph with
    | checking _ _ | active _ => exact ⟨unchanged, List.prefix_refl _⟩
    | free =>
      have v := valid_step valid (.takeover o term) trivial
      simp only [turn, recorded, transition, Lockstep.take] at v ⊢
      split at v
      next accepted =>
        simp [accepted] at v ⊢
        exact ⟨v, prior⟩
      next rejected =>
        simp only [rejected, ↓reduceIte, Option.getD_none]
        exact ⟨quiet, List.prefix_refl _⟩
  | enter =>
    cases ph with
    | free | active _ => exact ⟨unchanged, List.prefix_refl _⟩
    | checking o r =>
      have v := valid_step valid (.advance o r none) trivial
      simp only [turn, recorded, transition, execute] at v ⊢
      split at v
      next accepted =>
        simp [accepted] at v ⊢
        refine ⟨v, ?_⟩
        intro p mem
        simp only [countInFlight, List.length_append, List.length_singleton]
        exact Nat.succ_le_succ (prior p mem)
      next rejected =>
        simp only [rejected, ↓reduceIte, Option.getD_none]
        exact ⟨quiet, List.prefix_refl _⟩
  | restart i h t =>
    have v := valid_step valid (.restart i h t) ok
    simp only [turn, recorded, transition, restore] at v ⊢
    obtain ⟨_|p, eq⟩ : ∃ x, w.saved[i]? = x := ⟨_, rfl⟩
    · simp only [eq, ↓reduceIte]; exact ⟨unchanged, List.prefix_refl _⟩
    · simp only [eq, Nat.succ_ne_self, ↓reduceIte] at v ⊢
      exact ⟨⟨v, prior⟩, List.prefix_refl _⟩

theorem history {m : Machine World} (good : Sound m) (actions : List Action)
    (ok : Permitted m actions) :
    let z := actions.foldl (turn recorded) m
    Sound z ∧ m.core.starts <+: z.core.starts := by
  induction actions generalizing m with
  | nil => exact ⟨good, List.prefix_refl _⟩
  | cons a rest ih =>
    obtain ⟨next, grew⟩ := preserve good a ok.1
    obtain ⟨last, more⟩ := ih next ok.2
    exact ⟨last, grew.trans more⟩

theorem reachable (tick : Nat) (state limit : Option Nat) (actions : List Action)
    (ok : Permitted ⟨initial tick state limit, .free⟩ actions) :
    Sound (actions.foldl (turn recorded) ⟨initial tick state limit, .free⟩) := by
  have good : Sound ⟨initial tick state limit, .free⟩ :=
    ⟨valid_run tick state limit [] trivial, by simp [initial]⟩
  exact (history good actions ok).1

theorem inFlight (w : World) (prev : Known) (good : Sound ⟨w, .active prev⟩)
    (i : Nat) (t : Bool) (p : Snapshot) (saved : w.saved[i]? = some p) :
    let m : Machine World := ⟨w, .active prev⟩
    monitor recorded m = prev ∧ tryCheckpoint recorded m = none ∧
    ¬ Allowed m (.restart i true t) ∧
    (turn recorded m (.restart i false t)).core.clock.history ≠ p.known.history := by
  have mem := List.mem_of_getElem? saved
  have strict : p.count + 1 ≤ w.starts.length := good.cut p mem
  refine ⟨rfl, rfl, ?_, ?_⟩
  · intro safe
    have eq : p.count = w.starts.length := safe p saved
    omega
  · have fresh : p.known.history < w.fresh := (good.valid.past p mem).1
    simp [turn, recorded, transition, restore, saved, (Nat.ne_of_lt fresh).symm]

private theorem stillSaved {p : Snapshot} (m : Machine World) (a : Action)
    (mem : p ∈ m.core.saved) : p ∈ (turn recorded m a).core.saved := by
  obtain ⟨w, ph⟩ := m
  change p ∈ w.saved at mem
  cases a <;> cases ph <;>
    simp [turn, recorded, tryCheckpoint, transition, observe, take, execute, restore, mem]
  all_goals repeat' first | exact mem | split | simp only [Option.getD_none, Option.getD_some]

private theorem archive {p : Snapshot} (m : Machine World) (actions : List Action)
    (mem : p ∈ m.core.saved) : p ∈ (actions.foldl (turn recorded) m).core.saved := by
  induction actions generalizing m with
  | nil => exact mem
  | cons a rest ih => exact ih _ (stillSaved m a mem)

/-- Compare with an actual checkpoint from before the uncertain step. A
successful take after recovery returns the current clock. A negative verdict
requires equality of the entire start prefix, not just equal visible ticks. -/
theorem negative (before : World) (good : Sound ⟨before, .free⟩) (actions : List Action)
    (ok : Permitted (turn recorded ⟨before, .free⟩ .checkpoint) actions)
    (w : World) (endState : actions.foldl (turn recorded)
      (turn recorded ⟨before, .free⟩ .checkpoint) = ⟨w, .free⟩)
    (o : Opening) (term : Nat) (z : World)
    (took : Lockstep.take w o term = some z) (target : Nat) (id : Option Id)
    (no : judge before.clock target id z.clock = .notRun) :
    z.starts = before.starts := by
  have saved := archive (turn recorded ⟨before, .free⟩ .checkpoint) actions
    (List.mem_cons_self (a := snapshot before) (l := before.saved))
  rw [endState] at saved
  have afterSave := (preserve good .checkpoint trivial).1
  have h := history afterSave actions ok
  simp only [endState] at h
  have valid : Valid w := h.1.valid
  have earlier : before.starts <+: w.starts := h.2
  unfold Lockstep.take at took
  split at took
  next =>
    cases took
    simp only [judge] at no
    split at no
    · contradiction
    split at no
    next same =>
      have aligned := valid.line (snapshot before) saved same.2.2.2.1.symm
      have tick : w.clock.tick = before.clock.tick := same.1
      simp only [snapshot, tick, Nat.add_left_cancel_iff] at aligned
      exact (earlier.eq_of_length aligned.symm).symm
    next => contradiction
  next => contradiction

end NCP2.Checkpoint
