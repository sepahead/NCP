import NCP2.Lockstep

namespace NCP2.Lockstep

/-- Within one history, the difference between tick and start count stays constant. -/
def Aligned (p q : Snapshot) : Prop :=
  p.known.history = q.known.history → p.known.tick + q.count = q.known.tick + p.count

def Origin (w : World) (k : Known) : Prop :=
  k.history < w.fresh ∧ ∀ id, k.request = some id → (k.tick, id) ∈ w.starts

structure Valid (w : World) : Prop where
  current : Origin w w.clock
  past : ∀ p ∈ w.saved, Origin w p.known
  line : ∀ p ∈ w.saved, Aligned p (snapshot w)
  archive : ∀ p ∈ w.saved, ∀ q ∈ w.saved, Aligned p q

theorem valid_save {w : World} (v : Valid w) :
    Valid (transition w .save) := by
  refine ⟨v.current, ?_, ?_, ?_⟩
  · intro p hp
    rcases List.mem_cons.mp hp with rfl | h
    · exact v.current
    · exact v.past p h
  · intro p hp
    rcases List.mem_cons.mp hp with rfl | h
    · exact fun _ => rfl
    · exact v.line p h
  · intro p hp q hq
    rcases List.mem_cons.mp hp with rfl | h <;> rcases List.mem_cons.mp hq with rfl | g
    · exact fun _ => rfl
    · exact fun he => (v.line q g he.symm).symm
    · exact v.line p h
    · exact v.archive p h q g

theorem valid_restore {w : World} (v : Valid w) (p : Snapshot) (h t : Bool) :
    Valid (restore w p h t) := by
  unfold restore
  split
  · rename_i mem
    have old := v.past p mem
    refine ⟨⟨?_, old.2⟩, ?_, ?_, v.archive⟩
    · simp only
      split
      · exact Nat.lt_succ_of_lt old.1
      · exact Nat.lt_succ_self _
    · intro q hq
      exact ⟨Nat.lt_succ_of_lt (v.past q hq).1, (v.past q hq).2⟩
    · intro q hq
      simp only [Aligned, snapshot, Bool.and_eq_true, beq_iff_eq]
      split
      · rename_i reuse
        rw [← reuse.2]
        exact v.archive q hq p mem
      · exact fun eq => absurd eq (Nat.ne_of_lt (v.past q hq).1)
  · exact v

theorem valid_step {w : World} (v : Valid w) (e : Event) :
    Valid (transition w e) := by
  cases e with
  | openSession _ => exact ⟨v.current, v.past, v.line, v.archive⟩
  | save => exact valid_save v
  | restart p h t => exact valid_restore v p h t
  | takeover o term =>
    simp only [transition, take]
    split
    · exact ⟨v.current, v.past, v.line, v.archive⟩
    · exact v
  | advance o r result =>
    simp only [transition, execute]
    split
    · rename_i checks
      simp only [Option.getD_some]
      refine ⟨⟨v.current.1, ?_⟩, ?_, ?_, v.archive⟩
      · intro id hi
        cases hi
        simp
      · intro p hp
        refine ⟨(v.past p hp).1, fun id hi => List.mem_append_left _ ((v.past p hp).2 id hi)⟩
      · intro p hp he
        have eq := v.line p hp he
        have tick := checks.2.2.2.2.1
        simp only [snapshot, List.length_append, List.length_singleton] at eq ⊢
        omega
    · exact v

theorem valid_run (tick : Nat) (state limit : Option Nat) (events : List Event) :
    Valid (run (initial tick state limit) events) := by
  have v : Valid (initial tick state limit) :=
    ⟨⟨Nat.zero_lt_succ _, by simp [initial]⟩, by simp [initial], by simp [initial], by simp [initial]⟩
  suffices ∀ w, Valid w → Valid (run w events) from this _ v
  induction events with
  | nil => exact fun _ h => h
  | cons e es ih => exact fun _ h => ih _ (valid_step h e)

/-- Equal term and equal restart count preserve the holder along a trace. -/
def Later (w z : World) : Prop :=
  w.epoch ≤ z.epoch ∧ (w.epoch = z.epoch →
    w.term ≤ z.term ∧ (w.term = z.term → w.holder = z.holder))

theorem later_step (w : World) (e : Event) : Later w (transition w e) := by
  cases e <;> simp only [transition, observe, take, execute, restore, Later] <;> repeat' split
  all_goals simp

theorem later_run (w : World) (events : List Event) : Later w (run w events) := by
  induction events generalizing w with
  | nil => exact ⟨Nat.le_refl _, fun _ => ⟨Nat.le_refl _, fun _ => rfl⟩⟩
  | cons e es ih =>
    obtain ⟨a, b⟩ := later_step w e
    obtain ⟨c, d⟩ := ih (transition w e)
    change Later w (run (transition w e) es)
    refine ⟨Nat.le_trans a c, fun eq => ?_⟩
    obtain ⟨f, g⟩ := b (by omega)
    obtain ⟨i, j⟩ := d (by omega)
    exact ⟨Nat.le_trans f i, fun _ => (g (by omega)).trans (j (by omega))⟩

/-- Once a new opening takes over, an abandoned opening cannot regain the holder
by any sequence of opens, advances, other takeovers or restores. -/
theorem fenced (w : World) (old : Nat) (events : List Event) (h : w.holder ≠ some old)
    (left : ∀ o t, Event.takeover o t ∈ events → o.nonce ≠ old) :
    (run w events).holder ≠ some old := by
  induction events generalizing w with
  | nil => exact h
  | cons e es ih =>
    apply ih (transition w e) _ (fun o t hm => left o t (List.mem_cons_of_mem _ hm))
    cases e <;> simp only [transition, observe, take, execute, restore] <;> repeat' split
    all_goals first | exact h | (simp; done) | skip
    rename_i o t _
    exact fun eq => left o t (by simp) (Option.some.inj eq)

end NCP2.Lockstep
