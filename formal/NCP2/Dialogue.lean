/-
An ideal delivery schedule and a separate specification of the expected exchanges.
Only the operation, request body and behavior are inputs to the driver.
-/
import NCP2.ClientModel

namespace NCP2

structure Turn where
  op : Op
  body : Nat
  behavior : Behavior
  outcome : Outcome
  code : Option Code
  result : Body

def opening (body bd : Nat) (b : Behavior) : Turn :=
  ⟨.openSession, body, b, .ok, none, .opened bd b.nonce⟩

def closing (body : Nat) (b : Behavior) : Turn :=
  ⟨.close, body, b, .ok, none, .empty⟩

/-- All nonterminal cases between opening and closing. The expected value of a valid
call is the exact result supplied by the application. -/
inductive Middle (app : App) : Turn → Prop where
  | call (name body v : Nat) (b : Behavior)
      (known : app.known name = true) (valid : b.valid = true) (result : b.result = .result v) :
      Middle app ⟨.call name, body, b, .ok, none, .result v⟩
  | unknown (name body : Nat) (b : Behavior) (hk : app.known name = false) :
      Middle app ⟨.call name, body, b, .declined, some .unknownOp, .detail⟩
  | decline (name body : Nat) (b : Behavior) (hk : app.known name = true) (hv : b.valid = false) :
      Middle app ⟨.call name, body, b, .declined,
        some (if b.conflict then .conflict else .bodyInvalid), .detail⟩
  | ping (body : Nat) (b : Behavior) : Middle app ⟨.ping, body, b, .ok, none, .empty⟩

variable (H : Frame → Id)

/-- Deliver only the actual pending request and actual response. Missing sends fail the run. -/
def deliver (app : App) (c : Client) (o : Owner) (t : Turn) : Option (Client × Owner) := do
  let sent := clientStep H c (.send t.op t.body)
  let r ← sent.pending
  let (next, p) := step H app o r t.behavior
  return (clientStep H sent (.receive p), next)

def drive (app : App) (c : Client) (o : Owner) : List Turn → Option (Client × Owner)
  | [] => some (c, o)
  | t :: ts => (deliver H app c o t).bind fun pair => drive app pair.1 pair.2 ts

def expectedExchange (s seq : Nat) (ack : Option Id) (t : Turn) : Exchange :=
  let r : Request := ⟨2, s, seq, t.op, ack, t.body⟩
  ⟨r, ⟨s, seq, H (.req r), t.outcome, t.code, t.result⟩⟩

def expected (s seq : Nat) (ack : Option Id) : List Turn → List Exchange
  | [] => []
  | t :: ts =>
    let x := expectedExchange H s seq ack t
    x :: expected s (seq + 1) (some (H (.resp x.response))) ts

/-- For nonterminal exchanges and a successful close. -/
def receipt (x : Exchange) : Record :=
  ⟨x.request, if x.response.outcome = .declined then .notRun else .ran, some x.response⟩

def Completed (result : Option (Client × Owner)) (xs : List Exchange) : Prop :=
  ∃ c o, result = some (c, o) ∧ o.log = xs ∧ c.verdicts = xs.map receipt ∧
    c.pending = none ∧ c.ended = true ∧ o.ended = true ∧ o.kept = xs.getLast? ∧
    c.seq = o.high ∧ c.ack = o.kept.map (fun x => H (.resp x.response))

/-- Synchronized states before each positive-sequence turn. -/
def readyClient (H : Frame → Id) (s : Nat) (k : Exchange) (xs : List Exchange) : Client :=
  { session := s, opened := true, seq := k.request.seq, ack := some (H (.resp k.response)),
    verdicts := xs.map receipt }

def readyOwner (s bound : Nat) (k : Exchange) (xs : List Exchange) : Owner :=
  { session := some s, bound, high := k.request.seq, kept := some k, log := xs }

/-- A terminal call is delivered with the precise response and verdict. The client
does not advance its acknowledgement on an ending. -/
def terminalDelivery (H : Frame → Id) (app : App) (s bd : Nat) (k : Exchange)
    (xs : List Exchange) (name body : Nat) (b : Behavior) (code : Code) (payload : Body)
    (v : Verdict) : Prop :=
  let t : Turn := ⟨.call name, body, b, .ended, some code, payload⟩
  let x := expectedExchange H s (k.request.seq + 1) (some (H (.resp k.response))) t
  let c := readyClient H s k xs
  Executed x ∧ (Returned x ↔ v = .ran) ∧
    deliver H app c (readyOwner s bd k xs) t =
      some ({ c with ended := true, verdicts := c.verdicts ++ [⟨x.request, v, some x.response⟩] },
            { readyOwner s bd x (xs ++ [x]) with ended := true })

/-- Original owner-only schedule for the operation and body projection. -/
def honestCalls (H : Frame → Id) (app : App) (s : Nat) :
    Owner → Nat → Response → List (Nat × Nat × Behavior) → Owner
  | o, _, _, [] => o
  | o, seq, p, (name, body, b) :: rest =>
    let r : Request :=
      { protocol := 2, session := s, seq, op := .call name, ack := some (H (.resp p)), body }
    honestCalls H app s (step H app o r b).1 (seq + 1) (step H app o r b).2 rest

end NCP2
