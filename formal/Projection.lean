/-
NCP 2. Compare the three transitions with versions that cannot read old
verification records. The same events drive both sides. No condition on
the frame-to-identifier map is needed.
-/
import NCP2.Lockstep

namespace NCP2.Projection

variable (H : Frame → Id) (app : App)

def ownerState (o : Owner) : Owner := { o with log := [] }

def emitted (pair : Owner × Response) : Owner × Response :=
  (ownerState pair.1, pair.2)

private theorem openWithoutLog (o : Owner) (r : Request) (b : Behavior) :
    emitted (openStep H app (ownerState o) r b) = emitted (openStep H app o r b) := by
  simp only [openStep, ownerState]
  repeat' first | rfl | contradiction | simp only [*, ↓reduceIte] | split
  all_goals simp only [emitted, ownerState, *]

private theorem checkWithoutLog (o : Owner) (i : Option Id) (r : Request) (b : Behavior) :
    emitted (checkThenAdmit H app (ownerState o) i r b) =
      emitted (checkThenAdmit H app o i r b) := by
  simp only [checkThenAdmit, ownerState]
  repeat' first | rfl | contradiction | simp only [*, ↓reduceIte] | split
  all_goals simp only [emitted, ownerState, *]

theorem ownerStep (o : Owner) (r : Request) (b : Behavior) :
    emitted (step H app (ownerState o) r b) = emitted (step H app o r b) := by
  simp only [step, show (ownerState o).session = o.session from rfl,
    show (ownerState o).kept = o.kept from rfl, show (ownerState o).high = o.high from rfl]
  repeat' first | rfl | exact openWithoutLog H app o r b | apply checkWithoutLog | split

/-- Deleting all previously admitted exchanges changes neither the next response
    nor the observable state, for every subsequent input including a stop. -/
theorem ownerTrace (o : Owner) (events : List Input) :
    responses H app (ownerState o) events = responses H app o events ∧
    ownerState (run H app (ownerState o) events) = ownerState (run H app o events) := by
  induction events generalizing o with
  | nil => exact ⟨rfl, rfl⟩
  | cons e rest ih =>
    cases e with
    | stop => exact ih { o with stopped := true }
    | req r b =>
      have eq := ownerStep H app o r b
      have vis : ownerState (step H app (ownerState o) r b).1 =
          ownerState (step H app o r b).1 := congrArg Prod.fst eq
      have out : (step H app (ownerState o) r b).2 = (step H app o r b).2 :=
        by exact (congrArg Prod.snd eq : (emitted _).2 = (emitted _).2)
      have l := ih (step H app (ownerState o) r b).1
      have h := ih (step H app o r b).1
      rw [vis] at l
      simp only [responses, run, apply, out]
      exact ⟨congrArg (List.cons _) (l.1.symm.trans h.1), l.2.symm.trans h.2⟩

def prefixVerdicts (past : List Record) (c : Client) : Client :=
  { c with verdicts := past ++ c.verdicts }

theorem clientStepPrefix (past : List Record) (c : Client) (e : ClientEvent) :
    clientStep H (prefixVerdicts past c) e = prefixVerdicts past (clientStep H c e) := by
  cases e <;> simp only [clientStep, prefixVerdicts]
  repeat' first | rfl | contradiction | simp only [*, ↓reduceIte, List.append_assoc] | split

/-- Every old verdict survives as a prefix and the new verdicts are unchanged. -/
theorem clientTrace (past : List Record) (c : Client) (events : List ClientEvent) :
    clientRun H (prefixVerdicts past c) events = prefixVerdicts past (clientRun H c events) := by
  induction events generalizing c with
  | nil => rfl
  | cons e rest ih =>
    rw [clientRun, clientRun, clientStepPrefix, ih]

namespace Restart
open NCP2.Lockstep

/-- Every saved observation remains available by position. Any choices of
    history and term retention are possible at this point in the model. -/
theorem covers (w : World) (p : Snapshot) (h t : Bool) (saved : p ∈ w.saved) :
    ∃ i, w.saved[i]? = some p ∧
      (restore w i h t).clock = { p.known with history := if h then p.known.history else w.fresh } ∧
      (restore w i h t).term = (if t then p.term else 0) := by
  obtain ⟨i, hi⟩ := List.mem_iff_getElem?.mp saved
  exact ⟨i, hi, by simp only [restore, hi], by simp only [restore, hi]⟩

/-- A second transition system. No start list or count exists in its state,
    including in the data the caller can supply to a restart. -/
structure Visible where
  clock : Known
  term : Nat
  holder : Option Nat
  live : List Opening
  nextNonce : Nat
  limit : Option Nat
  epoch : Nat
  fresh : Nat
  saved : List (Known × Nat)

def savedPair (p : Snapshot) : Known × Nat := (p.known, p.term)

def project (w : World) : Visible :=
  ⟨w.clock, w.term, w.holder, w.live, w.nextNonce, w.limit, w.epoch,
    w.fresh, w.saved.map savedPair⟩

def direct (v : Visible) : Lockstep.Event → Visible
  | .openSession reader =>
      { v with live := ⟨v.nextNonce, reader⟩ :: v.live, nextNonce := v.nextNonce + 1 }
  | .save => { v with saved := (v.clock, v.term) :: v.saved }
  | .takeover o term =>
      if o ∈ v.live ∧ o.reader = false ∧ term = v.term ∧
          v.limit.all (fun top => v.term < top) then
        { v with holder := some o.nonce, term := term + 1 }
      else v
  | .advance o r result =>
      if o ∈ v.live ∧ o.reader = false ∧ v.holder = some o.nonce ∧
          v.limit.all (fun top => v.clock.tick < top) ∧ r.tick = v.clock.tick + 1 ∧
          r.ack = v.clock.state then
        { v with clock := ⟨r.tick, result, some r.identity, v.clock.history⟩ }
      else v
  | .restart i h t =>
      match v.saved[i]? with
      | none => v
      | some (clock, term) =>
        { v with clock := { clock with history := if h then clock.history else v.fresh },
                 term := if t then term else 0, live := [], holder := none,
                 epoch := v.epoch + 1, fresh := v.fresh + 1 }

theorem actProjection (w : World) (e : Lockstep.Event) :
    direct (project w) e = project (transition w e) := by
  cases e with
  | openSession _ => rfl
  | save => rfl
  | takeover o t =>
    by_cases ok : o ∈ w.live ∧ o.reader = false ∧ t = w.term ∧
        room w w.term
    · have hp : o ∈ (project w).live ∧ o.reader = false ∧ t = (project w).term ∧
          (project w).limit.all (fun top => (project w).term < top) := ok
      simp only [direct, transition, take]
      rw [ite_eq_left hp, ite_eq_left ok]
      rw [ok.2.2.1]
      rfl
    · have hp : ¬(o ∈ (project w).live ∧ o.reader = false ∧ t = (project w).term ∧
          (project w).limit.all (fun top => (project w).term < top)) := ok
      simp only [direct, transition, take]
      rw [ite_eq_right hp, ite_eq_right ok]
      rfl
  | advance o r info =>
    by_cases ok : o ∈ w.live ∧ o.reader = false ∧ w.holder = some o.nonce ∧
        room w w.clock.tick ∧ r.tick = w.clock.tick + 1 ∧
        r.ack = w.clock.state
    · have hp : o ∈ (project w).live ∧ o.reader = false ∧ (project w).holder = some o.nonce ∧
          (project w).limit.all (fun top => (project w).clock.tick < top) ∧
          r.tick = (project w).clock.tick + 1 ∧ r.ack = (project w).clock.state := ok
      simp only [direct, transition, execute]
      rw [ite_eq_left hp, ite_eq_left ok]
      rfl
    · have hp : ¬(o ∈ (project w).live ∧ o.reader = false ∧ (project w).holder = some o.nonce ∧
          (project w).limit.all (fun top => (project w).clock.tick < top) ∧
          r.tick = (project w).clock.tick + 1 ∧ r.ack = (project w).clock.state) := ok
      simp only [direct, transition, execute]
      rw [ite_eq_right hp, ite_eq_right ok]
      rfl
  | restart i h t =>
    simp only [direct, project, transition, restore, List.getElem?_map]
    cases eq : w.saved[i]? with
    | none => rfl
    | some p =>
      simp only [Option.map_some, savedPair]

/-- All corresponding states agree after any finite list of commands.
    Each caller still chooses whether to retain the history and term. -/
theorem projectedTrace (w : World) (events : List Lockstep.Event) :
    events.foldl direct (project w) = project (events.foldl transition w) := by
  induction events generalizing w with
  | nil => rfl
  | cons e rest ih =>
    simp only [List.foldl_cons, actProjection, ih]

/-- Pair the failure in the source proof 'unsafe_reuse_false_notRun' with a
    successful recovery in which no step started. The traces agree on every
    retained field after taking control again. The second violates rule 5.7. -/
def observation : World := Lockstep.run (initial 0 none none) reusePrefix

def recover (start : Bool) (retain : Bool) : World :=
  let w := if start then transition observation
    (.advance ⟨0, false⟩ ⟨1, none, 7⟩ (some 42)) else observation
  let cmds : List Lockstep.Event := [.restart 0 retain false, .openSession false, .takeover ⟨1, false⟩ 0]
  cmds.foldl transition w

theorem sameObservation :
    project (recover false true) = project (recover true true) ∧
    (recover false true).starts = [] ∧
    (recover true true).starts = [(1, 7)] ∧
    (recover true true).holder = some 1 ∧
    (recover true true).term = 1 ∧
    judge observation.clock 1 (some 7) (recover true true).clock = .notRun ∧
    judge observation.clock 1 (some 7) (recover true false).clock = .unknown :=
  ⟨rfl, rfl, rfl, rfl, rfl, rfl, rfl⟩

/-- No function of the post-recovery fields can recover this fact about starts
    in both cases. This says nothing against the judge under its precondition. -/
theorem cannotRecognize :
    ¬ ∃ f : Visible → Bool, ∀ b : Bool, f (project (recover b true)) = b := by
  rintro ⟨f, correct⟩
  have mismatch : false = true :=
    (correct false).symm.trans ((congrArg f sameObservation.1).trans (correct true))
  cases mismatch

end Restart

#print axioms ownerTrace
#print axioms clientTrace
#print axioms Restart.covers
#print axioms Restart.projectedTrace
#print axioms Restart.sameObservation
#print axioms Restart.cannotRecognize

end NCP2.Projection
