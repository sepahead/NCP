/-
Offline checks on a single opening's admitted exchanges. The input is already decoded and
paired. This is the exchange chain in 7.7.8, a projection of the records in section 10.
-/
import NCP2.Model

namespace NCP2

/-- Admitted outcomes in the abstract body language. Only a call may fail or be declined. -/
def admittedBody (bound : Nat) (x : Exchange) : Bool :=
  match x.request.op, x.response.outcome, x.response.code, x.response.body with
  | .openSession, .ok, none, .opened bd _ => bd == bound
  | .ping, .ok, none, .empty | .close, .ok, none, .empty => true
  | .call _, .ok, none, .result _ => true
  | .call _, .declined, some .unknownOp, .detail
  | .call _, .declined, some .bodyInvalid, .detail
  | .call _, .declined, some .conflict, .detail => true
  | .call _, .ended, some .ownerFailure, .empty
  | .call _, .ended, some .ownerFailure, .detail => true
  | .call _, .ended, some .resultTooLarge, .jsonLimit _ 1048576 => true
  | .call _, .ended, some .resultTooLarge, .tooLarge _ bd => bd == bound
  | _, _, _, _ => false

/-- State of the offline verifier. An invalid prefix cannot recover. -/
inductive Scan where
  | fresh
  | invalid
  | last (bound : Nat) (exchange : Exchange)
  deriving DecidableEq, Repr

def scanStep (H : Frame → Id) (state : Scan) (x : Exchange) : Scan :=
  let r := x.request
  let p := x.response
  if r.protocol = 2 ∧ p.session = r.session ∧ p.seq = r.seq ∧ p.request = H (.req r) then
    match state with
    | .invalid => .invalid
    | .fresh =>
      match p.body with
      | .opened bd _ =>
        if r.op = .openSession ∧ r.ack = none ∧ r.seq = 0 ∧ admittedBody bd x then
          .last bd x
        else .invalid
      | _ => .invalid
    | .last bd y =>
      if r.session = y.request.session ∧ r.seq = y.request.seq + 1 ∧
          r.ack = some (H (.resp y.response)) ∧ r.op ≠ .openSession ∧
          ¬ Ends y ∧ admittedBody bd x then .last bd x
      else .invalid
  else .invalid

/-- Accept exactly when the fold returns `.last bound y`. A prefix need not end in a close. -/
def scan (H : Frame → Id) (xs : List Exchange) : Scan :=
  xs.foldl (scanStep H) .fresh

end NCP2
