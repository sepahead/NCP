/- Additional closed counterexamples for the optional receipt contract. -/
import NCP2.Receipts

namespace NCP2.ReceiptControls
open Receipts

def start := empty ⟨[1], by decide, by decide⟩

def packet (n : Nat) : RoundData.Packet := ⟨1, 7, n, 100 + n, 42, []⟩

def ready (n : Nat) : List Action := [.submit 1 (packet n), .add (packet n)]

def publish (n : Nat) : List Action := ready n ++ [.beginBatch, .success (fun _ => [3, 2])]

def first := (publish 1).foldl (turn 1 2) start

theorem premature :
    let s := (ready 1 ++ [Action.success (fun _ => [3, 2])]).foldl (turn 1 2) start
    s.saved = [] := by decide

theorem wrongRequest :
    lookup first 5 1 5 ⟨1, 1, 102⟩ true = .unknown := by decide

theorem staleHistory :
    lookup first 5 1 4 (key (packet 1)) true = .unknown := by decide

theorem evicted :
    let next := (publish 2).foldl (turn 1 2) first
    lookup next 5 1 5 (key (packet 1)) true = .unknown := by decide

theorem withheld :
    let s := (publish 1).foldl (turn 1 1) start
    lookup s 5 1 5 (key (packet 1)) true = .committed false none := by decide

end NCP2.ReceiptControls
