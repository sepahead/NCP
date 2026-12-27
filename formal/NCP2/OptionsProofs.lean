import NCP2.Options

namespace NCP2.Options

theorem ceilingBound (bounds : List Nat) (legal : ∀ n ∈ bounds, n ≤ 67108864) :
    65536 ≤ ceiling bounds ∧ ceiling bounds ≤ 67108864 ∧ ∀ n ∈ bounds, n ≤ ceiling bounds := by
  induction bounds with
  | nil => simp [ceiling]
  | cons x xs ih =>
    obtain ⟨lo, hi, covers⟩ := ih (fun n mem => legal n (List.mem_cons_of_mem _ mem))
    have limit := legal x (List.mem_cons_self ..)
    change 65536 ≤ max x (ceiling xs) ∧ max x (ceiling xs) ≤ 67108864 ∧ _
    refine ⟨by omega, by omega, ?_⟩
    intro n mem
    change n ≤ max x (ceiling xs)
    rcases List.mem_cons.mp mem with rfl | tail
    · omega
    · have := covers n tail
      omega

theorem receiveBounds (service size : Nat) (decoded : Bool) (held : Option Nat) :
    (receive service size decoded held ≠ .drop ↔
      decoded = true ∧ size ≤ service ∧ size ≤ held.getD 65536) ∧
    (receive service size decoded held = .held → held.isSome) := by
  cases held <;> cases decoded <;> simp [receive] <;> grind

theorem callbackGate (g : Grant) (s n d a b : Nat) :
    (lease g s n d a b = .callback ↔
      s = g.session ∧ n = g.nonce ∧ d = g.durationMs ∧
      g.issuedNs ≤ a ∧ a < g.issuedNs + d * 1000000 ∧
      g.issuedNs ≤ b ∧ b < g.issuedNs + d * 1000000) ∧
    (live g s n d a → g.issuedNs + d * 1000000 ≤ b → lease g s n d a b = .unknown) := by
  simp only [lease]
  split <;> try split
  all_goals simp [live] at *; grind

private theorem lighter (xs : List Ticket) (f : Ticket → Bool) :
    ((xs.filter f).map Ticket.bytes).sum ≤ (xs.map Ticket.bytes).sum := by
  induction xs with
  | nil => exact Nat.le_refl _
  | cons x xs ih => cases h : f x <;> simp [h] <;> omega

private theorem bounded (q : Queue) (slots budget : Nat) (within : fits slots budget q)
    (e : Change) : fits slots budget (apply slots budget q e) := by
  cases e with
  | submit cost =>
    simp only [apply]
    split
    next ok => exact (Bool.and_eq_true_iff.mp ok).2
    next => exact within
  | dispatch =>
    cases q with
    | mk waiting active sealed next =>
      cases active <;> cases waiting <;> exact within
  | «seal» => exact within
  | release terminal =>
    cases terminal
    · simp [apply, fits, charged] at within ⊢
      omega
    · simp [apply, fits, charged]
  | cancel token =>
    have size := lighter q.waiting (fun t => t.token != token)
    have count := List.length_filter_le (fun t : Ticket => t.token != token) q.waiting
    simp [apply, fits, charged] at within ⊢
    omega

theorem queueBudget (slots budget : Nat) (events : List Change) :
    let q := events.foldl (apply slots budget) {}
    (charged q).length ≤ slots ∧ ((charged q).map Ticket.bytes).sum ≤ budget := by
  have h : fits slots budget {} := by simp [fits, charged]
  have aux (q : Queue) (good : fits slots budget q) :
      fits slots budget (events.foldl (apply slots budget) q) := by
    induction events generalizing q with
    | nil => exact good
    | cons e es ih => exact ih _ (bounded q slots budget good e)
  simpa only [fits, Bool.and_eq_true, decide_eq_true_eq] using aux _ h

theorem cancelQueued (slots budget token : Nat) (q : Queue) :
    let next := apply slots budget q (.cancel token)
    next.active = q.active ∧ next.waiting.Sublist q.waiting ∧
      ∀ t ∈ next.waiting, t.token ≠ token := by
  refine ⟨rfl, List.filter_sublist, ?_⟩
  intro t mem
  exact bne_iff_ne.mp (List.mem_filter.mp mem).2

theorem terminalFence (slots budget : Nat) (q : Queue) (events : List Change) :
    let z := events.foldl (apply slots budget) (apply slots budget q (.release true))
    z.sealed ∧ charged z = [] := by
  have fixed (e : Change) :
      apply slots budget { sealed := true, next := q.next } e = { sealed := true, next := q.next } := by
    cases e <;> simp [apply]
  simp only [apply, ↓reduceIte]
  induction events with
  | nil => exact ⟨rfl, rfl⟩
  | cons e rest ih => simpa only [List.foldl_cons, fixed] using ih

/-- Order is a deployment choice. Local-only transports cannot satisfy remote
requirements, even when faster or earlier in the manifest. -/
theorem routePolicy (p : Policy) (rs : List Route) (r : Route)
    (chosen : select p rs = some r) :
    (∃ pre post, rs = pre ++ r :: post ∧ ∀ skipped ∈ pre, eligible p skipped = false) ∧
    r.offered ∧ r.available ∧ 65536 ≤ p.bound ∧ p.bound ≤ r.capacity ∧
    r.capacity ≤ 67108864 ∧ p.label ≠ some "" ∧ r.label = p.label ∧
    (match r.transport with
     | .zenoh => r.protection = .mutualTlsAcl
     | .tls => r.protection = .mutualTls
     | _ => p.sameHost = true ∧ r.protection = .privateLocal) := by
  obtain ⟨ok, pre, post, order, first⟩ := List.find?_eq_some_iff_append.mp chosen
  refine ⟨⟨pre, post, order, ?_⟩, ?_⟩
  · simpa using first
  · cases t : r.transport <;> simp [eligible, t] at ok <;> grind

namespace Waves
variable (ok : Nat → Bool)

private theorem sub (plan : Plan) : (dispatched ok plan).Sublist plan.flatten := by
  induction plan with
  | nil => exact List.Sublist.refl _
  | cons wave rest ih =>
    simp only [dispatched, List.flatten_cons]
    split
    · exact ih.append_left _
    · exact (List.nil_sublist _).append_left _

/-- A plan groups registrations into waves before dispatch. Registration
order does not constrain which callback in a wave physically starts first. -/
theorem oncePerTick (plan : Plan) (next : Option Nat) (n : Nat)
    (unique : plan.flatten.Nodup) : (tick plan ok next n).2.Nodup := by
  unfold tick
  split
  · exact unique.sublist (sub ok plan)
  · exact List.nodup_nil

private theorem success (plan : Plan) :
    (dispatched ok plan).all ok = true ↔ ∀ i ∈ plan.flatten, ok i = true := by
  induction plan with
  | nil => simp [dispatched]
  | cons wave rest ih =>
    simp only [dispatched, List.flatten_cons, List.all_append]
    rw [← List.all_eq_true] at ih ⊢
    rw [List.all_append]
    cases wave.all ok <;> simp [ih]

/-- A failed wave still dispatches all its peers. Later waves are skipped,
including every world if a kernel failed. A wrong tick cannot restart a run. -/
theorem fence (pre : Plan) (wave : List Nat) (post : Plan) (i n : Nat)
    (member : i ∈ wave) (failed : ok i = false) :
    let plan := pre ++ wave :: post
    let result := tick plan ok (some n) n
    result.2 = dispatched ok (pre ++ [wave]) ∧ result.1 = none ∧
    ∀ later (outcomes : Nat → Bool), tick plan outcomes result.1 later = (none, []) := by
  have bad : wave.all ok = false := by
    cases h : wave.all ok with
    | false => rfl
    | true => exact absurd (List.all_eq_true.mp h i member) (by simp [failed])
  have stop : dispatched ok (pre ++ wave :: post) = dispatched ok (pre ++ [wave]) := by
    induction pre with
    | nil => simp [dispatched, bad]
    | cons w rest ih => simp [dispatched, ih]
  have no : (dispatched ok (pre ++ wave :: post)).all ok ≠ true := by
    intro h
    have := (success ok _).mp h i (by simp [member])
    simp [failed] at this
  simp only [tick, ↓reduceIte, no]
  simp [stop]

theorem worlds (kernels worlds : Plan) (i : Nat) (failed : ok i = false)
    (kernel : i ∈ kernels.flatten) :
    dispatched ok (kernels ++ worlds) = dispatched ok kernels := by
  obtain ⟨wave, found, mem⟩ := List.mem_flatten.mp kernel
  obtain ⟨pre, post, rfl⟩ := List.append_of_mem found
  have stopped (tail : Plan) :
      dispatched ok (pre ++ wave :: tail) = dispatched ok (pre ++ [wave]) := by
    simpa [tick] using (fence ok pre wave tail i 1 mem failed).1
  rw [List.append_assoc, List.cons_append, stopped (post ++ worlds), stopped post]

theorem nextTick (plan : Plan) (next : Option Nat) (n : Nat) :
    (next ≠ some n → tick plan ok next n = (next, [])) ∧
    ((tick plan ok (some n) n).1 = some (n + 1) ↔ ∀ i ∈ plan.flatten, ok i = true) := by
  constructor
  · intro wrong
    simp [tick, wrong]
  · simp only [tick, ↓reduceIte, success]
    split
    next yes => exact iff_of_true rfl yes
    next no => exact iff_of_false nofun no

theorem adjacent (tick duration lag : Nat) (valid : lag < duration) :
    (window tick duration lag).2 = (window (tick + 1) duration lag).1 ∧
    (window (tick + 1) duration lag).1 < (window (tick + 1) duration lag).2 := by
  simp only [window, Nat.succ_mul]
  omega

theorem fanIn (edges : List Edge) (lookup : Nat × Nat × Nat × Option Nat → Sample) (w : Nat) :
    let batch := inputs edges lookup w
    (batch.map Prod.fst).Sublist edges ∧
    ∀ e v, (e, v) ∈ batch ↔ e ∈ edges ∧ e.world = w ∧ v = lookup e.source := by
  simp [inputs, Function.comp_def, and_assoc]
  grind

end Waves
end NCP2.Options
