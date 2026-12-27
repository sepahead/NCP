/-
Owner-side projection of §10.3, for one session identifier. Inputs are
received requests and sent, matched, admitted responses (including kept
replays). Include the corresponding request occurrence for each response.
The verifier infers the opening from the chain, not an input label.
-/
import NCP2.Transcript

namespace NCP2.Ledger

abbrev Rows := List (List Exchange)

structure Book where
  rows : Rows := []
  pending : List Request := []

inductive Event where
  | received (r : Request)
  | sent (x : Exchange)

variable (H : Frame → Id)

def follows (r : Request) (xs : List Exchange) : Bool :=
  match xs.getLast? with
  | some k => decide (r.session = k.request.session ∧ r.seq = k.request.seq + 1 ∧
      r.op ≠ .openSession ∧ r.ack = some (H (.resp k.response)) ∧ ¬ Ends k)
  | none => false

def eligible (rows : Rows) (r : Request) : Bool :=
  if r.seq = 0 then r.op == .openSession && r.ack.isNone
  else rows.any fun xs => follows H r xs || (xs.getLast?.map Exchange.request == some r)

def record (rows : Rows) (x : Exchange) : Option Rows :=
  if rows.any (fun xs => xs.getLast? == some x) then some rows
  else if x.request.op = .openSession then some ([x] :: rows)
  else if (rows.filter (follows H x.request)).length = 1 then
    some (rows.map (fun xs => if follows H x.request xs then xs ++ [x] else xs))
  else none

def update (b : Book) : Event → Option Book
  | .received r =>
    if eligible H b.rows r then some { b with pending := r :: b.pending } else none
  | .sent x =>
    if x.request ∈ b.pending then
      (record H b.rows x).map (fun rows => ⟨rows, b.pending.erase x.request⟩)
    else none

def read (b : Book) : List Event → Option Book
  | [] => some b
  | e :: es => (update H b e).bind (fun t => read t es)

def nonce (xs : List Exchange) : Option Nat := do
  let some x := xs.head? | none
  let .opened _ n := x.response.body | none
  some n

def checked (xs : List Exchange) : Bool :=
  match scan H xs with
  | .last _ _ => true
  | _ => false

def closed (xs : List Exchange) : Bool :=
  match xs.getLast? with
  | some x => x.request.op == .close && x.response.outcome == .ok
  | none => false

def consistent (b : Book) : Bool :=
  b.pending.isEmpty && decide (b.rows.map nonce).Nodup && b.rows.all (checked H)

def complete (b : Book) : Bool :=
  consistent H b && !b.rows.isEmpty && b.rows.all closed

def arrivals : List Event → List Request
  | [] => []
  | .received r :: es => r :: arrivals es
  | .sent _ :: es => arrivals es

def answers : List Event → List Exchange
  | [] => []
  | .received _ :: es => answers es
  | .sent x :: es => x :: answers es

end NCP2.Ledger
