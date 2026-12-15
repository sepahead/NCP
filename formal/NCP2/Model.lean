/-
The NCP 2 owner as a Lean model (spec/NCP-2.md, sections 6 and 7).

The model follows owner rules 7.3.2 to 7.3.13 for one decoded request. Rule 7.3.1 (bad frames)
belongs to the binding and is outside the model. Identities are digests of frames; the model takes
the digest function `H` as a parameter and compares identities exactly where the rules do.
-/

namespace NCP2

/-- The identity of a frame: its SHA-256 digest (spec 3), kept abstract. -/
abbrev Id := Nat

inductive Op where
  | openSession
  | close
  | ping
  | call (name : Nat)
  deriving DecidableEq, Repr, Hashable

inductive Outcome where
  | ok
  | declined
  | rejected
  | ended
  deriving DecidableEq, Repr, Hashable

/-- The codes that an owner sends in reply to a decoded request. -/
inductive Code where
  | wrongProtocol | notOpen | alreadyOpen | wrongSession | seqStale | seqGap | seqConflict
  | ackMissing | ackMismatch | unknownOp | bodyInvalid | conflict | contractMismatch
  | boundUnacceptable | refused | sessionEnded | resultTooLarge | ownerFailure | sessionExpired
  | shutdown
  deriving DecidableEq, Repr, Hashable

/-- A request (spec 6.1). Bodies are abstract numbers. -/
structure Request where
  protocol : Nat
  session : Nat
  seq : Nat
  op : Op
  ack : Option Id
  body : Nat
  deriving DecidableEq, Repr, Hashable

/-- Response bodies, abstractly. The body of an `open` response carries the session bound and
the nonce of the opening (section 7.1, rule 5). -/
inductive Body where
  | empty
  | detail
  | result (value : Nat)
  | opened (bound nonce : Nat)
  | tooLarge (size bound : Nat)
  | jsonLimit (size limit : Nat)
  deriving DecidableEq, Repr, Hashable

/-- A response to a request (spec 6.2). `request` is the identity of the request it answers. -/
structure Response where
  session : Nat
  seq : Nat
  request : Id
  outcome : Outcome
  code : Option Code
  body : Body
  deriving DecidableEq, Repr, Hashable

inductive Frame where
  | req (r : Request)
  | resp (p : Response)
  deriving DecidableEq, Repr, Hashable

/-- The verdict of section 7.1 on the body of an `open` request. -/
inductive OpenVerdict where
  | accept (bound : Nat)
  | bodyInvalid
  | contractMismatch
  | boundUnacceptable
  | refused
  deriving DecidableEq, Repr

/-- Abstract processing after ruling out a decline (rule 7.3.12). -/
inductive AppResult where
  | result (value : Nat)
  | error
  | tooLarge (size : Nat)
  | checkFailure
  | invalidResult
  | jsonTooLarge (size : Nat)
  deriving DecidableEq, Repr

/-- What the application and the owner do at one step: the application's verdict on the body of
a call and, if the owner executes the call, its result (rule 7.3.12); and the nonce that the
owner chooses if the step opens a session (section 7.1, rule 5). These are inputs of each step,
so they can depend on application state. The model has no independent state for the application.
An application that declines a call chooses `conflict` if the owner's current state does not
permit it, and `body_invalid` otherwise. -/
structure Behavior where
  valid : Bool
  result : AppResult
  nonce : Nat := 0
  conflict : Bool := false
  deriving DecidableEq, Repr

/-- The parts of the application that stay fixed: the operations of its contract (rule 7.3.12)
and its verdict on the body of an `open` request (section 7.1). -/
structure App where
  known : Nat → Bool
  opening : Nat → OpenVerdict

/-- One exchange that the owner admitted: the request and the response that it kept. -/
structure Exchange where
  request : Request
  response : Response
  deriving DecidableEq, Repr

/-- The owner state of section 7.2. The protocol keeps the identity of the kept request; the
model keeps the request itself, from which the owner uses only its identity. `stopped` says that
the owner stops (rule 7.3.10). `log` is ghost state for the proofs: every admitted exchange,
`open` first. -/
structure Owner where
  session : Option Nat := none
  bound : Nat := 65536
  high : Nat := 0
  kept : Option Exchange := none
  ended : Bool := false
  stopped : Bool := false
  log : List Exchange := []
  deriving Repr

/-- An exchange ends the session: a `close`, or a response with outcome `ended` (rule 7.3.13). -/
def Ends (x : Exchange) : Prop := x.request.op = .close ∨ x.response.outcome = .ended

instance (x : Exchange) : Decidable (Ends x) := by unfold Ends; infer_instance

/-- Conservative admission classification. This includes validation failures.
It cannot establish that the application handler ran. See Invoked. -/
def Executed (x : Exchange) : Prop := x.response.outcome ≠ .declined

instance (x : Exchange) : Decidable (Executed x) := by unfold Executed; infer_instance

/-- Positive execution evidence for the client. A large result has no delivered value. -/
def Returned (x : Exchange) : Prop :=
  x.response.outcome = .ok ∨
    (x.response.outcome = .ended ∧ x.response.code = some .resultTooLarge)

/-- Handler entry for a call reaching rule 7.3.12, given the behavior of that turn.
Here valid means no decline. Validation itself can still fail. -/
def Invoked (app : App) (name : Nat) (b : Behavior) : Prop :=
  app.known name = true ∧ b.valid = true ∧ b.result ≠ .checkFailure

/-- One input of the owner: a decoded request with the application's behavior, or the owner's
own decision to stop (rule 7.3.10). -/
inductive Input where
  | req (r : Request) (b : Behavior)
  | stop

section Step

variable (H : Frame → Id) (app : App)

def reply (r : Request) (outcome : Outcome) (code : Option Code) (body : Body) : Response :=
  { session := r.session, seq := r.seq, request := H (.req r), outcome, code, body }

def reject (r : Request) (code : Code) : Response := reply H r .rejected (some code) .detail

/-- Rule 7.3.12: the response to an admitted request. -/
def answer (bound : Nat) (r : Request) (b : Behavior) : Response :=
  match r.op with
  | .call name =>
    if app.known name = false then reply H r .declined (some .unknownOp) .detail
    else if b.valid = false then
      reply H r .declined (some (if b.conflict then .conflict else .bodyInvalid)) .detail
    else match b.result with
      | .result v => reply H r .ok none (.result v)
      | .error | .checkFailure => reply H r .ended (some .ownerFailure) .empty
      | .invalidResult => reply H r .ended (some .ownerFailure) .detail
      | .jsonTooLarge size => reply H r .ended (some .resultTooLarge) (.jsonLimit size 1048576)
      | .tooLarge size => reply H r .ended (some .resultTooLarge) (.tooLarge size bound)
  | _ => reply H r .ok none .empty

/-- Rules 7.3.11 to 7.3.13: admit the request, keep its response, and log the exchange. -/
def admit (o : Owner) (r : Request) (p : Response) : Owner × Response :=
  ({ o with high := r.seq, kept := some ⟨r, p⟩, ended := decide (Ends ⟨r, p⟩),
            log := o.log ++ [⟨r, p⟩] }, p)

/-- Section 7.1 and rule 7.3.3, for a request that arrives while no session is open. -/
def openStep (o : Owner) (r : Request) (b : Behavior) : Owner × Response :=
  if r.seq = 0 then
    if r.op = .openSession then
      if r.ack.isSome then (o, reject H r .bodyInvalid) else
      match app.opening r.body with
      | .accept bd =>
        if o.stopped then (o, reject H r .refused) else
        let p := reply H r .ok none (.opened bd b.nonce)
        ({ o with session := some r.session, bound := bd, high := 0, kept := some ⟨r, p⟩,
                  ended := false, log := [⟨r, p⟩] }, p)
      | .bodyInvalid => (o, reject H r .bodyInvalid)
      | .contractMismatch => (o, reject H r .contractMismatch)
      | .boundUnacceptable => (o, reject H r .boundUnacceptable)
      | .refused => (o, reject H r .refused)
    else (o, reject H r .notOpen)
  else (o, reply H r .ended (some .sessionExpired) .empty)

/-- Rules 7.3.6 to 7.3.13, with the identity of the kept response, if any. -/
def checkThenAdmit (o : Owner) (keptId : Option Id) (r : Request) (b : Behavior) :
    Owner × Response :=
  if r.seq ≤ o.high then (o, reject H r .seqStale)
  else if r.seq > o.high + 1 then (o, reject H r .seqGap)
  else if o.ended then (o, reject H r .sessionEnded)
  else match r.ack with
    | none => (o, reject H r .ackMissing)
    | some ack =>
      if keptId ≠ some ack then (o, reject H r .ackMismatch)
      else if r.op = .openSession then (o, reject H r .alreadyOpen)
      else if o.stopped then (o, reply H r .ended (some .shutdown) .empty)
      else admit o r (answer H app o.bound r b)

/-- One step of the owner: rules 7.3.2 to 7.3.13 for one decoded request. -/
def step (o : Owner) (r : Request) (b : Behavior) : Owner × Response :=
  if r.protocol ≠ 2 then (o, reject H r .wrongProtocol) else
  match o.session with
  | none => openStep H app o r b
  | some s =>
    if r.session ≠ s then (o, reject H r .wrongSession) else
    match o.kept with
    | some k =>
      if r.seq = o.high then
        if H (.req r) = H (.req k.request) then (o, k.response)
        else (o, reject H r .seqConflict)
      else checkThenAdmit H app o (some (H (.resp k.response))) r b
    | none => checkThenAdmit H app o none r b

/-- The owner after one input. -/
def apply (o : Owner) : Input → Owner
  | .req r b => (step H app o r b).1
  | .stop => { o with stopped := true }

/-- The owner after a sequence of inputs. -/
def run (o : Owner) : List Input → Owner
  | [] => o
  | i :: rest => run (apply H app o i) rest

/-- The responses that the owner sends during a sequence of inputs. -/
def responses (o : Owner) : List Input → List Response
  | [] => []
  | .req r b :: rest => (step H app o r b).2 :: responses (step H app o r b).1 rest
  | .stop :: rest => responses { o with stopped := true } rest

/-- The requests among the inputs. -/
def requests : List Input → List Request
  | [] => []
  | .req r _ :: rest => r :: requests rest
  | .stop :: rest => requests rest

end Step

/-- A4 concerns the nonce supplied at an actual opening, excluding rejected or replayed inputs. -/
def OpeningNonce (H : Frame → Id) (app : App) (o : Owner) (inputs : List Input) (n : Nat) : Prop :=
  ∃ pre r b post, inputs = pre ++ .req r b :: post ∧ r.op = .openSession ∧ b.nonce = n ∧
    (run H app o pre).log = [] ∧ (step H app (run H app o pre) r b).1.log ≠ []

def Separate (H : Frame → Id) (a b : App) (xs ys : List Input) : Prop :=
  ∀ n, OpeningNonce H a {} xs n → ¬ OpeningNonce H b {} ys n

end NCP2
