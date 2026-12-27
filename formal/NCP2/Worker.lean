/-
One established opening, decoded application calls only. Each turn is a
linearization point. An offer while occupied waits outside the lane or fails
locally. It can be offered again. Nothing here assumes delivery or fairness.
-/
import NCP2.ClientModel

namespace NCP2.Worker

inductive Lane where
  | idle (kept : Exchange) (stopping : Bool)
  | reserved (request : Request) (stopping : Bool)
  | running (request : Request) (stopping : Bool)
  | retired
  deriving DecidableEq

inductive Check where
  | pass | decline | fault

/-- Failures during validation are not callback returns. -/
inductive Completion where
  | value (v : Nat)
  | raised | invalid
  | tooLarge (n : Nat) | jsonTooLarge (n : Nat)

def Completion.result : Completion → AppResult
  | .value v => .result v
  | .raised => .error
  | .invalid => .invalidResult
  | .tooLarge n => .tooLarge n
  | .jsonTooLarge n => .jsonTooLarge n

inductive Event where
  | offer (request : Request)
  | checked (result : Check)
  | finish (result : Completion)
  | stop
  | abandon

/-- `emit` makes a response available. The transport can still lose it.
`other` abstracts nonadmission, not an invented negative execution verdict. -/
inductive Effect where
  | other | busy | silent
  | enter (request : Request)
  | emit (pair : Exchange)
  deriving DecidableEq

variable (H : Frame → Id) (bound : Nat)

def nextCall (k : Exchange) (r : Request) : Prop :=
  r.protocol = 2 ∧ r.session = k.request.session ∧ r.seq = k.request.seq + 1 ∧
  r.ack = some (H (.resp k.response)) ∧ ¬ Ends k ∧ r.op matches .call _

instance (k : Exchange) (r : Request) : Decidable (nextCall H k r) := by
  unfold nextCall
  infer_instance

def afterStart (r : Request) : Completion → Response
  | .value v => reply H r .ok none (.result v)
  | .raised => reply H r .ended (some .ownerFailure) .empty
  | .invalid => reply H r .ended (some .ownerFailure) .detail
  | .tooLarge n => reply H r .ended (some .resultTooLarge) (.tooLarge n bound)
  | .jsonTooLarge n => reply H r .ended (some .resultTooLarge) (.jsonLimit n 1048576)

def commit (r : Request) (p : Response) (stopping : Bool) : Lane × Effect :=
  (.idle ⟨r, p⟩ stopping, .emit ⟨r, p⟩)

/-- The old reply is not accessible from a reservation. No outcome is guessed
at entry. If even the fallback cannot be retained, abandon the entire lane. -/
def turn : Lane → Event → Lane × Effect
  | .retired, _ | _, .abandon => (.retired, .silent)
  | .idle k _, .stop => (.idle k true, .silent)
  | .reserved r _, .stop => (.reserved r true, .silent)
  | .running r _, .stop => (.running r true, .silent)
  | .idle k stop, .offer r =>
    if r = k.request then (.idle k stop, .emit k)
    else if nextCall H k r then
      if stop then (.idle k stop, .emit ⟨r, reply H r .ended (some .shutdown) .empty⟩)
      else (.reserved r false, .silent)
    else (.idle k stop, .other)
  | s, .offer _ => (s, .busy)
  | .reserved r stop, .checked .pass => (.running r stop, .enter r)
  | .reserved r stop, .checked .decline =>
    commit r (reply H r .declined (some .bodyInvalid) .detail) stop
  | .reserved r stop, .checked .fault =>
    commit r (reply H r .ended (some .ownerFailure) .empty) stop
  | .running r stop, .finish result => commit r (afterStart H bound r result) stop
  | s, _ => (s, .silent)

/-- Observations are outputs, not fields that a decision can inspect. -/
def trace (s : Lane) : List Event → List Effect
  | [] => []
  | e :: es => (turn H bound s e).2 :: trace (turn H bound s e).1 es

def Starts (n : Nat) : Effect → Prop
  | .enter r => r.seq = n
  | _ => False

def Denies (n : Nat) : Effect → Prop
  | .emit x => x.request.seq = n ∧ verdictOf x.response = .notRun
  | _ => False

/-- Every pair of positions in the trace, not just adjacent turns. -/
def Compatible (a b : Effect) : Prop :=
  ∀ n, (Starts n a → ¬ Starts n b ∧ ¬ Denies n b) ∧ (Denies n a → ¬ Starts n b)

/-- An interleaving may choose any opening between two turns of a worker. -/
abbrev Pool := Nat → Lane
abbrev Job := Nat × Event

def dispatch (p : Pool) (j : Job) : Pool :=
  fun i => if i = j.1 then (turn H bound (p i) j.2).1 else p i

def observe (p : Pool) (i : Nat) : List Job → List Effect
  | [] => []
  | j :: jobs =>
    let rest := observe (dispatch H bound p j) i jobs
    if j.1 = i then (turn H bound (p i) j.2).2 :: rest else rest

def localEvents (i : Nat) (jobs : List Job) : List Event :=
  (jobs.filter (fun j => j.1 == i)).map Prod.snd

/-- A version check precedes any use of a byte-stream shutdown or bad-frame notice. -/
def noticeEvent (protocol : Nat) (n : Notice) : ClientEvent :=
  if protocol = 2 then .nameless n else .invalid

end NCP2.Worker
