/- Concrete runs, independent of the universal proofs. Each injected model
change must falsify exactly the designated check in a temporary build. -/
import NCP2.Worker
import NCP2.Checkpoint
import NCP2.RoundData
import NCP2.Ledger
import NCP2.Options

namespace NCP2.SafetyControls

def key : Frame → Id
  | .req r => 10 + r.ack.getD 0
  | .resp p => match p.body with
    | .opened _ n => 100 + n
    | _ => 200 + p.request

def opening : Request := ⟨2, 1, 0, .openSession, none, 0⟩
def root (n : Nat) : Exchange := ⟨opening, reply key opening .ok none (.opened 65536 n)⟩
def stepReq : Request := ⟨2, 1, 1, .call 0, some 101, 0⟩

section
open Worker

theorem reservation :
    turn key 65536 (.idle (root 1) false) (.offer stepReq) =
      (.reserved stepReq false, .silent) := by decide

theorem duplicate :
    turn key 65536 (.running stepReq false) (.offer stepReq) =
      (.running stepReq false, .busy) := by decide

theorem postStart :
    let out := reply key stepReq .ended (some .ownerFailure) .detail
    trace key 65536 (.running stepReq false) [.stop, .finish .invalid, .offer stepReq] =
      [.silent, .emit ⟨stepReq, out⟩, .emit ⟨stepReq, out⟩] := by decide

theorem retire :
    trace key 65536 (.running stepReq true) [.abandon, .offer stepReq, .finish .raised] =
      [.silent, .silent, .silent] := by decide

end

section
open Checkpoint

def active : Machine Lockstep.World :=
  ([.openSession false, .take ⟨0, false⟩ 0, .checkpoint,
    .reserve ⟨0, false⟩ ⟨1, none, 7⟩, .enter] : List Action).foldl
    (turn recorded) ⟨Lockstep.initial 0 none none, .free⟩

theorem checkpoint :
    (monitor recorded active).tick = 0 ∧ active.core.starts = [(1, 7)] ∧
    (tryCheckpoint recorded active).isNone = true ∧
    (turn recorded active .checkpoint).core.saved.length = 1 := by decide

/-- Even without a return, retaining the old history can give a false NO.
The second restore changes history. Neither one tests a proof count. -/
theorem interrupted :
    let lookup := fun keep =>
      let recovered := ([.restart 0 keep false, .openSession false, .take ⟨1, false⟩ 0] :
        List Action).foldl (turn recorded) active
      Lockstep.judge (monitor recorded active) 1 (some 7) recovered.core.clock
    lookup true = .notRun ∧ lookup false = .unknown := by decide

end

section
open RoundData

def a : Packet := ⟨1, 10, 1, 51, 61, [[7, 0, 0, 0], []]⟩
def b : Packet := ⟨2, 11, 1, 52, 62, [[11, 0, 0, 0]]⟩

theorem payload :
    let t := RoundData.run ⟨[1, 2], by decide, by decide⟩
      [.submit b, .add b, .submit a, .deadline]
    invoke t = none ∧ invoke (move t (.add a)) = some [a, b] := by decide

theorem staleRelease :
    let t := RoundData.run ⟨[1], by decide, by decide⟩ [.submit a, .add a, .close false,
      .release 10, .submit { a with opening := 12, round := 2 }, .release 10]
    t.core.bound = [(1, 12)] := by decide

end

section
open Ledger

def closeOne : Exchange :=
  let r : Request := ⟨2, 1, 1, .close, some 101, 0⟩
  ⟨r, reply key r .ok none .empty⟩

def pair (x : Exchange) : List Ledger.Event := [.received x.request, .sent x]

theorem eachOpening :
    let b := read key {} (pair (root 1) ++ pair (root 2) ++ pair closeOne)
    (b.map (consistent key), b.map (complete key)) = (some true, some false) := by decide

theorem eachOccurrence :
    let b := read key {} (.received opening :: pair (root 1) ++ pair closeOne)
    b.map (consistent key) = some false := by decide

end

section
open Options

theorem bounds :
    receive 200000 65537 true none = .drop ∧
    receive 200000 65537 true (some 65536) = .drop ∧
    receive 200000 65537 true (some 65537) = .held := by decide

theorem expiry :
    let grant : Grant := ⟨1, 2, 1, 300⟩
    lease grant 1 2 1 299 300 = .decline ∧
    lease grant 1 2 1 300 1000300 = .unknown ∧
    lease grant 1 2 1 300 1000299 = .callback := by decide

theorem activeCharge :
    let z := ([.submit 6, .dispatch, .submit 5, .cancel 1] : List Change).foldl (Options.apply 2 10) {}
    z.active = some ⟨1, 6⟩ ∧ z.waiting = [] := by decide

theorem remote :
    let a : Route := ⟨.iceoryx, true, true, 65536, .privateLocal, none⟩
    let b : Route := ⟨.zenoh, true, true, 65536, .mutualTlsAcl, none⟩
    select ⟨false, 65536, none⟩ [a, b] = some b := by decide

theorem failedWave :
    Waves.tick [[1, 2], [3], [4, 5]] (fun i => i != 1) (some 1) 1 = (none, [1, 2]) := by decide

end
end NCP2.SafetyControls
