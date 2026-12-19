import NCP2.Lockstep
open NCP2
namespace ProjectionControls

def control : Request := ⟨2, 1, 0, .openSession, none, 0⟩
def packet : Response := ⟨1, 0, 0, .declined, none, .empty⟩
def older : Owner := { log := [⟨control, packet⟩] }
def client : Client := { session := 1, verdicts := [⟨control, .unknown, none⟩] }

/-- In the actual model, a log alone cannot cause a different reply. -/
theorem ownerCheck :
    let a : App := ⟨fun _ => true, fun _ => .accept 7⟩
    let b : Behavior := ⟨true, .result 0, 0, false⟩
    (step (fun _ => 0) a older control b).2.outcome = .ok := by decide

/-- Earlier verdicts cannot prevent a new send when no call is pending. -/
theorem clientCheck :
    (clientStep (fun _ => 0) client (.send .openSession 0)).pending = some control := by decide

open NCP2.Lockstep
def afterStart : World :=
  transition (NCP2.Lockstep.run (initial 0 none none) [.openSession false, .takeover ⟨0,false⟩ 0,
    .advance ⟨0,false⟩ ⟨1,none,7⟩ none]) .save

/-- A real start makes the saved count nonzero. A restore can still use a
    fresh history. -/
theorem restartCheck :
    (snapshot afterStart).count = 1 ∧
    snapshot afterStart ∈ afterStart.saved ∧
    (restore afterStart 0 false false).clock.history = 1 ∧
    (restore afterStart 1 false false).clock.history = 0 := by decide

end ProjectionControls
