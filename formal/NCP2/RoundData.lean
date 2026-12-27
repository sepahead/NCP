/- Ordered full requests behind the Rounds identifier projection. -/
import NCP2.Rounds

namespace NCP2.RoundData
open Rounds

/-- The opening token is fresh even when a delayed open repeats its session ID.
Body numbers stand for immutable decoded objects, not a count or digest of the
attachments. The nested lists retain every byte and each attachment boundary. -/
structure Packet where
  member : Nat
  opening : Nat
  round : Nat
  identity : Id
  body : Nat
  attachments : List (List UInt8)
  deriving DecidableEq

def Packet.header (p : Packet) : Submission := ⟨p.member, p.opening, p.round, p.identity⟩

structure Table where
  core : State
  slot : Nat → Option Packet := fun _ => none

inductive Action where
  | submit (p : Packet)
  | add (p : Packet)
  | release (opening : Nat)
  | deadline
  | close (failed : Bool)

/-- A reservation owns the immutable input. The add signals readiness only
for that same packet. Submission here follows feature and schema checks. -/
def move (s : Table) : Action → Table
  | .submit p =>
    let t := reserve s.core p.header
    if s.core.slots p.member = none ∧ t.slots p.member = some p.identity then
      ⟨t, fun m => if m = p.member then some p else s.slot m⟩
    else { s with core := t }
  | .add p =>
    if s.slot p.member = some p then { s with core := transition s.core (.add p.member) }
    else s
  | .release o => { s with core := transition s.core (.release o) }
  | .deadline => { s with core := transition s.core .deadline }
  | .close f => if ready s.core then ⟨finish s.core f, fun _ => none⟩ else s

def run (r : Roster) (actions : List Action) : Table :=
  actions.foldl move { core := start r }

def batch (s : Table) : List Packet := (applied s.core).filterMap s.slot

def invoke (s : Table) : Option (List Packet) :=
  if ready s.core then some (batch s) else none

end NCP2.RoundData
