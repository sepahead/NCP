/-
Optional application contract round.receipts. One history, one trusted
member pin per channel. A lookup cannot start a step. Encoded outputs are
immutable byte lists; a successful return supplies every member's output.
-/
import NCP2.RoundData

namespace NCP2.Receipts
open RoundData

abbrev Bytes := List UInt8
abbrev Outputs := Nat → Bytes

structure Key where
  member : Nat
  round : Nat
  request : Id
  deriving DecidableEq

def key (p : Packet) : Key := ⟨p.member, p.round, p.identity⟩

structure Row where
  ticket : Key
  result : Option Bytes
  deriving DecidableEq

abbrev Batch := List Row

def snapshot (limit : Nat) (out : Outputs) (p : Packet) : Row :=
  let data := out p.member
  ⟨key p, if 0 < data.length ∧ data.length ≤ limit then some data else none⟩

inductive Phase where
  | collecting | applying | stopped
  deriving DecidableEq

structure Front where
  table : Table
  phase : Phase := .collecting

structure Journal where
  front : Front
  saved : List Batch := []

def empty (r : Rounds.Roster) : Journal := ⟨⟨{ core := Rounds.start r }, .collecting⟩, []⟩

inductive Action where
  | submit (pin : Nat) (p : Packet)
  | add (p : Packet)
  | deadline
  | release (opening : Nat)
  | beginBatch
  | success (out : Outputs)
  | failed
  | query

/-- While applying, the slots still identify the pending requests. This
projection does not expose the separate monitor counter for a sealed batch. -/
def advance (w : Front) : Action → Front
  | .release opening =>
    let orphan := w.phase == .collecting && w.table.core.bound.any (fun binding =>
      binding.2 == opening && (w.table.slot binding.1).isSome)
    ⟨move w.table (.release opening), if orphan then .stopped else w.phase⟩
  | .query => w
  | .failed => { w with phase := .stopped }
  | .success _ =>
    if w.phase = .applying ∧ Rounds.ready w.table.core then
      ⟨move w.table (.close false), .collecting⟩
    else w
  | .beginBatch =>
    if w.phase = .collecting ∧ Rounds.ready w.table.core then { w with phase := .applying } else w
  | .submit pin p =>
    if w.phase = .collecting ∧ pin = p.member then { w with table := move w.table (.submit p) } else w
  | .add p => if w.phase = .collecting then { w with table := move w.table (.add p) } else w
  | .deadline => if w.phase = .collecting then { w with table := move w.table .deadline } else w

def publication (limit : Nat) (w : Front) : Action → Option Batch
  | .success out =>
    if w.phase = .applying then (invoke w.table).map (List.map (snapshot limit out)) else none
  | _ => none

def turn (window limit : Nat) (s : Journal) (a : Action) : Journal :=
  let saved := match publication limit s.front a with
    | none => s.saved
    | some rows => (rows :: s.saved).take window
  ⟨advance s.front a, saved⟩

/-- Proof observation, newest first. Unlike the implementation, this sequence
never evicts. `turn` does not consult it. -/
def publications (limit : Nat) (w : Front) : List Action → List Batch
  | [] => []
  | a :: rest => publications limit (advance w a) rest ++ (publication limit w a).toList

inductive Status where
  | refused
  | unknown
  | pending
  | committed (retained : Bool) (data : Option Bytes)
  deriving DecidableEq

def inFlight (w : Front) (t : Key) : Bool :=
  w.phase != .stopped && (w.table.slot t.member).map key == some t

def lookup (s : Journal) (history pin prior : Nat) (t : Key) (includeResult : Bool) : Status :=
  if pin ≠ t.member then .refused
  else if prior ≠ history then .unknown
  else if inFlight s.front t then .pending
  else match s.saved.flatten.find? (fun r => r.ticket == t) with
    | none => .unknown
    | some r => .committed r.result.isSome (if includeResult then r.result else none)

end NCP2.Receipts
