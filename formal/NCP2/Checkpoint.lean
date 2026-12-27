/-
Lockstep with separate reservation, callback entry, and return. A successful
entry allocates its tick and request identity immediately. Until the callback
returns the monitor sees the previous clock, not a restorable checkpoint.
-/
import NCP2.Lockstep

namespace NCP2.Checkpoint
open Lockstep

inductive Phase where
  | free
  | checking (o : Opening) (r : Step)
  | active (previous : Known)

structure Machine (α : Type) where
  core : α
  phase : Phase := .free

inductive Action where
  | openSession (reader : Bool)
  | take (o : Opening) (term : Nat)
  | reserve (o : Opening) (r : Step)
  | cancelCheck
  | enter
  | finish (digest : Option Id)
  | checkpoint
  | restart (slot : Nat) (keepHistory keepTerm : Bool)

/-- The decision procedure needs a clock and an indication of successful
restore. It has no access to start records, saved counts or archive contents. -/
structure API (α : Type) where
  clock : α → Known
  epoch : α → Nat
  act : α → Lockstep.Event → α
  settle : α → Option Id → α

def recorded : API World :=
  ⟨World.clock, World.epoch, transition,
    fun w d => { w with clock := { w.clock with state := d } }⟩

def monitor {α} (ops : API α) (m : Machine α) : Known :=
  match m.phase with
  | .active previous => previous
  | _ => ops.clock m.core

/-- Return `none` for both validation and execution. The snapshot of the
application itself must be made under the same exclusion as this operation. -/
def tryCheckpoint {α} (ops : API α) (m : Machine α) : Option (Machine α) :=
  match m.phase with
  | .free => some ⟨ops.act m.core .save, .free⟩
  | _ => none

def turn {α} (ops : API α) (m : Machine α) : Action → Machine α
  | .restart i h t =>
    let w := ops.act m.core (.restart i h t)
    if ops.epoch w = ops.epoch m.core then m else ⟨w, .free⟩
  | .checkpoint => (tryCheckpoint ops m).getD m
  | .openSession reader => { m with core := ops.act m.core (.openSession reader) }
  | .take o term => match m.phase with
    | .free => ⟨ops.act m.core (.takeover o term), .free⟩
    | _ => m
  | .reserve o r => match m.phase with
    | .free => ⟨m.core, .checking o r⟩
    | _ => m
  | .cancelCheck => match m.phase with
    | .checking .. => ⟨m.core, .free⟩
    | _ => m
  | .enter => match m.phase with
    | .checking o r =>
      let w := ops.act m.core (.advance o r none)
      if (ops.clock w).tick = (ops.clock m.core).tick then ⟨m.core, .free⟩
      else ⟨w, .active (ops.clock m.core)⟩
    | _ => m
  | .finish digest => match m.phase with
    | .active _ => ⟨ops.settle m.core digest, .free⟩
    | _ => m

/-- Operator obligation, never a runtime test. -/
def Allowed (m : Machine World) : Action → Prop
  | .restart i h t => SafeRestart m.core (.restart i h t)
  | _ => True

def Permitted (m : Machine World) : List Action → Prop
  | [] => True
  | a :: as => Allowed m a ∧ Permitted (turn recorded m a) as

def countInFlight : Phase → Nat
  | .active _ => 1
  | _ => 0

end NCP2.Checkpoint
