/-
Lockstep revision 5, after core admission and application validation.
Opening numbers and history numbers stand for fresh nonces. A snapshot is an
observation of the clock with a start count used only in statements and proofs.
Restart selects an actual saved entry by position, with the most recent at zero.
-/
import NCP2.ClientModel

namespace NCP2.Lockstep

structure Known where
  tick : Nat
  state : Option Id
  request : Option Id
  history : Nat
  deriving DecidableEq

structure Opening where
  nonce : Nat
  reader : Bool
  deriving DecidableEq

structure Snapshot where
  known : Known
  term : Nat
  count : Nat
  deriving DecidableEq

structure World where
  clock : Known
  term : Nat := 0
  holder : Option Nat := none
  live : List Opening := []
  nextNonce : Nat := 0
  limit : Option Nat := none
  epoch : Nat := 0
  fresh : Nat := 1
  saved : List Snapshot := []
  starts : List (Nat × Id) := []

def initial (tick : Nat) (state : Option Id) (limit : Option Nat) : World :=
  { clock := ⟨tick, state, none, 0⟩, limit }

def snapshot (w : World) : Snapshot := ⟨w.clock, w.term, w.starts.length⟩

def observe (w : World) (reader : Bool) : World × Opening × Known × Nat :=
  let o := Opening.mk w.nextNonce reader
  ({ w with live := o :: w.live, nextNonce := w.nextNonce + 1 }, o, w.clock, w.term)

def room (w : World) (n : Nat) : Bool :=
  w.limit.all (fun top => n < top)

def take (w : World) (o : Opening) (term : Nat) : Option World :=
  if o ∈ w.live ∧ o.reader = false ∧ term = w.term ∧ room w w.term then
    some { w with term := w.term + 1, holder := some o.nonce }
  else none

structure Step where
  tick : Nat
  ack : Option Id
  identity : Id

/-- The state after application, also on failure. A missing digest is none. -/
def execute (w : World) (o : Opening) (r : Step) (result : Option Id) : Option World :=
  if o ∈ w.live ∧ o.reader = false ∧ w.holder = some o.nonce ∧ room w w.clock.tick ∧
      r.tick = w.clock.tick + 1 ∧ r.ack = w.clock.state then
    some { w with clock := ⟨r.tick, result, some r.identity, w.clock.history⟩,
                  starts := w.starts ++ [(r.tick, r.identity)] }
  else none

/-- Rule 5.7 permits resetting the term independently of retaining the history.
An index selects the saved observation without reading its proof count.
The index is a model input. The wire format has no such field. -/
def restore (w : World) (slot : Nat) (keepHistory keepTerm : Bool) : World :=
  match w.saved[slot]? with
  | some p =>
    { w with clock := { p.known with history := if keepHistory then p.known.history else w.fresh },
             term := if keepTerm then p.term else 0, live := [], holder := none,
             epoch := w.epoch + 1, fresh := w.fresh + 1 }
  | none => w

inductive Event where
  | openSession (reader : Bool)
  | takeover (o : Opening) (term : Nat)
  | advance (o : Opening) (r : Step) (result : Option Id)
  | save
  | restart (slot : Nat) (keepHistory keepTerm : Bool)

def transition (w : World) : Event → World
  | .openSession reader => (observe w reader).1
  | .takeover o term => (take w o term).getD w
  | .advance o r result => (execute w o r result).getD w
  | .save => { w with saved := snapshot w :: w.saved }
  | .restart slot h t => restore w slot h t

def run (w : World) (events : List Event) : World := events.foldl transition w

/-- Rule 5.7 is an obligation on the operator. Every request to retain history
must refer to an observation with no subsequent starts, even across restarts. -/
def SafeRestart (w : World) : Event → Prop
  | .restart slot true _ => ∀ p, w.saved[slot]? = some p → p.count = w.starts.length
  | _ => True

def SafeRestarts (w : World) : List Event → Prop
  | [] => True
  | event :: rest => SafeRestart w event ∧ SafeRestarts (transition w event) rest

/-- Rust judge compares Known, which omits term. Recovery must use a later successful take. -/
def judge (known : Known) (tick : Nat) (identity : Option Id) (taken : Known) : Verdict :=
  if taken.tick = tick ∧ identity.isSome ∧ taken.request = identity then .ran
  else if taken.tick = known.tick ∧ taken.state = known.state ∧ taken.request = known.request ∧
      taken.history = known.history ∧ known.tick + 1 = tick then .notRun
  else .unknown

/-- A concrete trace permitted by rule 5.7. No step intervenes. -/
def reusePrefix : List Event := [.openSession false, .takeover ⟨0, false⟩ 0, .save]

def reuseSuffix : List Event :=
  [.restart 0 true false, .openSession false, .takeover ⟨1, false⟩ 0]

def reuseTrace : World × World :=
  let saved := run (initial 0 none none) reusePrefix
  (saved, run saved reuseSuffix)

end NCP2.Lockstep
