/-
Rounds revision 3. One history, with identifiers for members, sessions and requests.
A reserve receives a well-formed round request from a feature-enabled session.
The scheduler can delay a ready close but cannot admit a late request.
-/
import NCP2.Model

namespace NCP2.Rounds

structure Roster where
  members : List Nat
  distinct : members.Nodup
  nonempty : members ≠ []

structure State where
  active : List Nat
  closed : Nat := 0
  failed : Bool := false
  bound : List (Nat × Nat) := []
  slots : Nat → Option Id := fun _ => none
  arrivals : List Nat := []
  waiting : List Nat := []
  expired : Bool := false

def start (r : Roster) : State := { active := r.members }

structure Submission where
  agent : Nat
  session : Nat
  round : Nat
  request : Id

def compatible (s : State) (q : Submission) : Bool :=
  s.bound.all fun (m, n) => (m == q.agent) == (n == q.session)

def reserve (s : State) (q : Submission) : State :=
  if !s.expired ∧ !s.failed ∧ q.agent ∈ s.active ∧ compatible s q ∧
      q.round = s.closed + 1 ∧ s.slots q.agent = none then
    { s with slots := fun m => if m = q.agent then some q.request else s.slots m,
             arrivals := s.arrivals ++ [q.agent], waiting := q.agent :: s.waiting,
             bound := if (q.agent, q.session) ∈ s.bound then s.bound else (q.agent, q.session) :: s.bound }
  else s

def ready (s : State) : Bool :=
  !s.failed && !s.arrivals.isEmpty && s.waiting.isEmpty &&
    (s.expired || s.active.all (fun m => (s.slots m).isSome))

def applied (s : State) : List Nat :=
  s.active.filter fun m => (s.slots m).isSome

def missing (s : State) : List Nat :=
  s.active.filter fun m => (s.slots m).isNone

/-- Inputs of the application in order. Only occupied slots occur in applied. -/
def inputs (s : State) : List (Nat × Id) :=
  (applied s).map fun m => (m, (s.slots m).getD 0)

structure RoundRecord where
  round : Nat
  agents : List Nat
  requests : List Id
  missing : List Nat
  deriving DecidableEq

def record (s : State) : RoundRecord :=
  ⟨s.closed + 1, (inputs s).map Prod.fst, (inputs s).map Prod.snd, missing s⟩

/-- A close calls the application once. Failure stops subsequent admissions.
Only the applied members remain eligible for the next round. -/
def finish (s : State) (failure : Bool) : State :=
  { active := applied s, closed := s.closed + 1, failed := failure, bound := s.bound }

inductive Event where
  | submit (q : Submission)
  | add (agent : Nat)
  | release (session : Nat)
  | deadline
  | close (failure : Bool)

def transition (s : State) : Event → State
  | .submit q => reserve s q
  | .add m => { s with waiting := s.waiting.erase m }
  | .release n => { s with bound := s.bound.filter (fun b => b.2 != n) }
  | .deadline => { s with expired := !s.arrivals.isEmpty }
  | .close f => if ready s then finish s f else s

def after (s : State) (events : List Event) : State := events.foldl transition s

/-- Ghost observations at the calls of the application, including failed attempts. -/
def batches (s : State) : List Event → List (State × Bool)
  | [] => []
  | .close f :: es =>
    if ready s then (s, f) :: batches (finish s f) es else batches s es
  | e :: es => batches (transition s e) es

/-- Projection onto delivered ok records. A failed application or an oversized
reply supplies no record. Absence of a delivery is always possible. -/
def result (b : State × Bool) (m : Nat) (fits : Bool) : Option RoundRecord :=
  if !b.2 ∧ fits ∧ m ∈ applied b.1 then some (record b.1) else none

end NCP2.Rounds
