import NCP2.Lockstep

namespace NCP2.Lockstep

theorem Known.ext {first second : Known}
    (tick : first.tick = second.tick) (state : first.state = second.state)
    (request : first.request = second.request) (history : first.history = second.history) :
    first = second := by
  cases first
  cases second
  cases tick
  cases state
  cases request
  cases history
  rfl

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

theorem valid_save {w : World} (valid : Valid w) : Valid (transition w .save) := by
  refine ⟨valid.current, ?_, ?_, ?_⟩
  · intro saved member
    rcases List.mem_cons.mp member with rfl | earlier
    · exact valid.current
    · exact valid.past saved earlier
  · intro saved member
    rcases List.mem_cons.mp member with rfl | earlier
    · exact fun _ => rfl
    · exact valid.line saved earlier
  · intro first firstSaved second secondSaved
    rcases List.mem_cons.mp firstSaved with rfl | oldFirst
    · rcases List.mem_cons.mp secondSaved with rfl | oldSecond
      · exact fun _ => rfl
      · exact fun same => (valid.line second oldSecond same.symm).symm
    · rcases List.mem_cons.mp secondSaved with rfl | oldSecond
      · exact valid.line first oldFirst
      · exact valid.archive first oldFirst second oldSecond

theorem valid_restore {w : World} (valid : Valid w) (slot : Nat)
    (keepHistory keepTerm : Bool)
    (safe : keepHistory = true → ∀ p, w.saved[slot]? = some p → p.count = w.starts.length) :
    Valid (restore w slot keepHistory keepTerm) := by
  unfold restore
  split
  next saved found =>
    have member := List.mem_of_getElem? found
    obtain ⟨oldHistory, requestOrigin⟩ := valid.past saved member
    refine ⟨⟨?_, requestOrigin⟩, ?_, ?_, valid.archive⟩
    · cases keepHistory with
      | false => exact Nat.lt_succ_self _
      | true => exact Nat.lt_succ_of_lt oldHistory
    · intro other archived
      obtain ⟨earlier, origin⟩ := valid.past other archived
      exact ⟨Nat.lt_succ_of_lt earlier, origin⟩
    · intro other archived sameHistory
      cases keepHistory with
      | false => exact absurd sameHistory (Nat.ne_of_lt (valid.past other archived).1)
      | true =>
        have aligned := valid.archive other archived saved member sameHistory
        rw [safe rfl saved found] at aligned
        exact aligned
  next notSaved => exact valid

theorem valid_step {w : World} (valid : Valid w) (event : Event) (safe : SafeRestart w event) :
    Valid (transition w event) := by
  cases event with
  | openSession _ => exact ⟨valid.current, valid.past, valid.line, valid.archive⟩
  | save => exact valid_save valid
  | restart saved keepHistory keepTerm =>
    apply valid_restore valid saved keepHistory keepTerm
    intro retaining
    subst keepHistory
    exact safe
  | takeover opening term =>
    simp only [transition, take]
    split
    next accepted => exact ⟨valid.current, valid.past, valid.line, valid.archive⟩
    next refused => exact valid
  | advance opening request result =>
    simp only [transition, execute]
    split
    next guards =>
      obtain ⟨_, _, _, _, nextTick, _⟩ := guards
      refine ⟨⟨valid.current.1, ?_⟩, ?_, ?_, valid.archive⟩
      · intro identity recorded
        cases recorded
        exact List.mem_append_right _ (List.mem_singleton_self _)
      · intro saved member
        obtain ⟨earlier, origin⟩ := valid.past saved member
        exact ⟨earlier, fun id named => List.mem_append_left _ (origin id named)⟩
      · intro saved member sameHistory
        have before := valid.line saved member sameHistory
        simp only [Option.getD_some, snapshot, List.length_append, List.length_singleton] at before ⊢
        omega
    next refused => exact valid

theorem valid_run (tick : Nat) (state limit : Option Nat) (events : List Event)
    (safe : SafeRestarts (initial tick state limit) events) :
    Valid (run (initial tick state limit) events) := by
  have start : Valid (initial tick state limit) :=
    ⟨⟨Nat.zero_lt_succ _, by simp [initial]⟩, by simp [initial], by simp [initial], by simp [initial]⟩
  generalize initial tick state limit = world at *
  induction events generalizing world with
  | nil => exact start
  | cons event rest ih =>
    obtain ⟨permitted, suffixSafe⟩ := safe
    exact ih _ suffixSafe (valid_step start event permitted)

/-- Both counters advance within an epoch. A change of holder requires a new term. -/
structure Later (before after : World) : Prop where
  epoch : before.epoch ≤ after.epoch
  within : before.epoch = after.epoch →
    before.clock.tick ≤ after.clock.tick ∧ before.term ≤ after.term ∧
      (before.term = after.term → before.holder = after.holder)

theorem Later.refl (w : World) : Later w w :=
  ⟨Nat.le_refl _, fun _ => ⟨Nat.le_refl _, Nat.le_refl _, fun _ => rfl⟩⟩

theorem later_step (w : World) (event : Event) : Later w (transition w event) := by
  cases event with
  | openSession _ | save =>
    exact ⟨Nat.le_refl _, fun _ => ⟨Nat.le_refl _, Nat.le_refl _, fun _ => rfl⟩⟩
  | takeover opening term =>
    simp only [transition, take]
    split
    next accepted =>
      exact ⟨Nat.le_refl _, fun _ => ⟨Nat.le_refl _, Nat.le_succ _, fun same =>
        absurd same (Nat.ne_of_lt (Nat.lt_succ_self _))⟩⟩
    next refused => exact Later.refl w
  | advance opening request result =>
    simp only [transition, execute]
    split
    next guards =>
      obtain ⟨_, _, _, _, nextTick, _⟩ := guards
      have increases : w.clock.tick ≤ request.tick := nextTick.symm ▸ Nat.le_succ _
      exact ⟨Nat.le_refl _, fun _ => ⟨increases, Nat.le_refl _, fun _ => rfl⟩⟩
    next refused => exact Later.refl w
  | restart saved keepHistory keepTerm =>
    simp only [transition, restore]
    split
    next found =>
      exact ⟨Nat.le_succ _, fun same => absurd same (Nat.ne_of_lt (Nat.lt_succ_self _))⟩
    next missing => exact Later.refl w

theorem later_run (w : World) (events : List Event) : Later w (run w events) := by
  induction events generalizing w with
  | nil => exact Later.refl w
  | cons event rest ih =>
    obtain ⟨epochStep, withinStep⟩ := later_step w event
    obtain ⟨epochRest, withinRest⟩ := ih (transition w event)
    change Later w (run (transition w event) rest)
    refine ⟨Nat.le_trans epochStep epochRest, ?_⟩
    intro sameEpoch
    obtain ⟨tickStep, termStep, holderStep⟩ := withinStep (by omega)
    obtain ⟨tickRest, termRest, holderRest⟩ := withinRest (by omega)
    refine ⟨Nat.le_trans tickStep tickRest, Nat.le_trans termStep termRest, ?_⟩
    intro sameTerm
    exact (holderStep (by omega)).trans (holderRest (by omega))

theorem fenced (w : World) (old : Nat) (events : List Event) (excluded : w.holder ≠ some old)
    (abandoned : ∀ o t, Event.takeover o t ∈ events → o.nonce ≠ old) :
    (run w events).holder ≠ some old := by
  induction events generalizing w with
  | nil => exact excluded
  | cons event rest ih =>
    apply ih (transition w event) _ (fun o t member => abandoned o t (List.mem_cons_of_mem _ member))
    cases event with
    | openSession _ | save => exact excluded
    | advance opening request result =>
      simp only [transition, execute]
      split
      next accepted => exact excluded
      next refused => exact excluded
    | restart saved keepHistory keepTerm =>
      simp only [transition, restore]
      split
      next found => exact nofun
      next missing => exact excluded
    | takeover opening term =>
      simp only [transition, take]
      split
      next accepted =>
        intro same
        exact abandoned opening term (List.mem_cons_self ..) (Option.some.inj same)
      next refused => exact excluded

/-- All assigned nonces are below the next fresh nonce, including the holder. -/
structure Allocated (w : World) : Prop where
  live : ∀ o ∈ w.live, o.nonce < w.nextNonce
  holder : ∀ n, w.holder = some n → n < w.nextNonce

theorem allocated_step {w : World} (allocated : Allocated w) (event : Event) :
    Allocated (transition w event) := by
  cases event with
  | openSession reader =>
    constructor
    · intro opening member
      rcases List.mem_cons.mp member with rfl | old
      · exact Nat.lt_succ_self _
      · exact Nat.lt_succ_of_lt (allocated.live opening old)
    · exact fun nonce held => Nat.lt_succ_of_lt (allocated.holder nonce held)
  | save => exact ⟨allocated.live, allocated.holder⟩
  | takeover opening term =>
    simp only [transition, take]
    split
    next guards =>
      refine ⟨allocated.live, ?_⟩
      intro nonce held
      cases held
      exact allocated.live opening guards.1
    next refused => exact allocated
  | advance opening request result =>
    simp only [transition, execute]
    split
    next accepted => exact ⟨allocated.live, allocated.holder⟩
    next refused => exact allocated
  | restart saved keepHistory keepTerm =>
    simp only [transition, restore]
    split
    next found => exact ⟨fun _ => nofun, fun _ => nofun⟩
    next missing => exact allocated

/-- A reader's nonce cannot identify a live writer, even after a restart. -/
structure ReadOnly (nonce : Nat) (w : World) : Prop where
  issued : nonce < w.nextNonce
  excluded : w.holder ≠ some nonce
  noWriter : ∀ o ∈ w.live, o.reader = false → o.nonce ≠ nonce

theorem readOnly_step {nonce : Nat} {w : World} (reader : ReadOnly nonce w) (event : Event) :
    ReadOnly nonce (transition w event) := by
  cases event with
  | openSession flag =>
    refine ⟨Nat.lt_succ_of_lt reader.issued, reader.excluded, ?_⟩
    intro opening member writer
    rcases List.mem_cons.mp member with rfl | old
    · exact (Nat.ne_of_lt reader.issued).symm
    · exact reader.noWriter opening old writer
  | save => exact ⟨reader.issued, reader.excluded, reader.noWriter⟩
  | takeover opening term =>
    simp only [transition, take]
    split
    next guards =>
      obtain ⟨live, writer, _, _⟩ := guards
      exact ⟨reader.issued, fun same => reader.noWriter opening live writer (Option.some.inj same),
        reader.noWriter⟩
    next refused => exact reader
  | advance opening request result =>
    simp only [transition, execute]
    split
    next accepted => exact ⟨reader.issued, reader.excluded, reader.noWriter⟩
    next refused => exact reader
  | restart saved keepHistory keepTerm =>
    simp only [transition, restore]
    split
    next found => exact ⟨reader.issued, nofun, fun _ => nofun⟩
    next missing => exact reader

theorem reader_run {w : World} (allocated : Allocated w) (events : List Event) :
    ReadOnly w.nextNonce (run (transition w (.openSession true)) events) := by
  have newlyIssued : ReadOnly w.nextNonce (transition w (.openSession true)) := by
    refine ⟨Nat.lt_succ_self _, ?_, ?_⟩
    · intro held
      exact Nat.lt_irrefl _ (allocated.holder _ held)
    · intro opening member writer
      rcases List.mem_cons.mp member with rfl | old
      · contradiction
      · exact Nat.ne_of_lt (allocated.live opening old)
  generalize transition w (.openSession true) = current at *
  induction events generalizing current with
  | nil => exact newlyIssued
  | cons event rest ih => exact ih _ (readOnly_step newlyIssued event)

/-- A restore may roll back a tick, but every saved clock is above the same floor. -/
structure TickFloor (first : Nat) (w : World) : Prop where
  clock : first ≤ w.clock.tick
  saved : ∀ p ∈ w.saved, first ≤ p.known.tick
  starts : ∀ tick id, (tick, id) ∈ w.starts → first < tick

theorem tickFloor_step {first : Nat} {w : World} (floor : TickFloor first w) (event : Event) :
    TickFloor first (transition w event) := by
  cases event with
  | openSession _ => exact ⟨floor.clock, floor.saved, floor.starts⟩
  | save =>
    refine ⟨floor.clock, ?_, floor.starts⟩
    intro saved member
    rcases List.mem_cons.mp member with rfl | earlier
    · exact floor.clock
    · exact floor.saved saved earlier
  | takeover opening term =>
    simp only [transition, take]
    split
    next accepted => exact ⟨floor.clock, floor.saved, floor.starts⟩
    next refused => exact floor
  | advance opening request result =>
    simp only [transition, execute]
    split
    next guards =>
      obtain ⟨_, _, _, _, nextTick, _⟩ := guards
      have above : first < request.tick := by rw [nextTick]; exact Nat.lt_succ_of_le floor.clock
      refine ⟨Nat.le_of_lt above, floor.saved, ?_⟩
      intro tick identity started
      rcases List.mem_append.mp started with earlier | latest
      · exact floor.starts tick identity earlier
      · obtain ⟨rfl, rfl⟩ := Prod.mk.inj (List.mem_singleton.mp latest)
        exact above
    next refused => exact floor
  | restart saved keepHistory keepTerm =>
    simp only [transition, restore]
    split
    next p found => exact ⟨floor.saved p (List.mem_of_getElem? found), floor.saved, floor.starts⟩
    next missing => exact floor

theorem reachable (tick : Nat) (state limit : Option Nat) (events : List Event) :
    let w := run (initial tick state limit) events
    Allocated w ∧ TickFloor tick w := by
  have allocated : Allocated (initial tick state limit) :=
    ⟨fun _ => nofun, fun _ => nofun⟩
  have floor : TickFloor tick (initial tick state limit) :=
    ⟨Nat.le_refl _, fun _ => nofun, fun _ _ => nofun⟩
  generalize initial tick state limit = w at *
  induction events generalizing w with
  | nil => exact ⟨allocated, floor⟩
  | cons event rest ih => exact ih _ (allocated_step allocated event) (tickFloor_step floor event)

/-- Save at tick zero, start request 7, then reuse the stale history and take
again. The judge reports notRun although the log contains exactly that start. -/
theorem unsafe_reuse_false_notRun :
    let start := initial 0 none none
    let saved := run start reusePrefix
    let events := reusePrefix ++ [.advance ⟨0, false⟩ ⟨1, none, 7⟩ (some 42),
      .restart 0 true false, .openSession false]
    let recovery := run start events
    ¬ SafeRestarts start events ∧ snapshot saved ∈ recovery.saved ∧
      ∃ taken, take recovery ⟨1, false⟩ 0 = some taken ∧
        taken.starts = [(1, 7)] ∧ (snapshot saved).count = 0 ∧
        judge saved.clock 1 (some 7) taken.clock = .notRun := by
  intro start saved events recovery
  refine ⟨?_, List.mem_singleton_self _, _, rfl, rfl, rfl, rfl⟩
  intro safe
  obtain ⟨_, _, _, _, intervening, _⟩ := safe
  exact Nat.zero_ne_one (intervening (snapshot saved) rfl)

end NCP2.Lockstep
