/-
A client that follows section 7.6, as a Lean model (spec 7.6 and 7.7, property 7).

The client receives decoded events. Only a matching named response supplies a named receipt.
The binding determines whether to ignore other frames and whether to resend on timeout.
-/
import NCP2.Chain

namespace NCP2

/-- What a client concludes about one of its requests. -/
inductive Verdict where
  /-- The response confirms execution. An `open` can recur in other openings. -/
  | ran
  /-- The request never executes: `declined`, or `ended` with `shutdown`. -/
  | notRun
  /-- The owner did not admit this frame. -/
  | rejected
  /-- The request is possibly executed. -/
  | unknown
  deriving DecidableEq, Repr

/-- The verdict of a response that names the client's request (rules 7.6.3 to 7.6.5). -/
def verdictOf (p : Response) : Verdict :=
  match p.outcome, p.code with
  | .ok, _ => .ran
  | .declined, _ => .notRun
  | .rejected, _ => .rejected
  | .ended, some .resultTooLarge => .ran
  | .ended, some .shutdown => .notRun
  | .ended, _ => .unknown

/-- One verdict: the request, the verdict, and the response that gave it, if any. -/
structure Record where
  request : Request
  verdict : Verdict
  response : Option Response

structure Binding where
  lossy : Bool := true
  retries : Nat := 0

inductive NoticeCode where
  | shutdown | badFrame | other
  deriving DecidableEq

/-- An ended response with null names. Missing or invalid fields project to none. -/
structure Notice where
  code : NoticeCode
  session : Option Nat
  kept : Option Id

/-- A bound notice comes from the kept pair at stream termination. The last condition
is A3 restricted to the frames of this opening. -/
def StreamOrigin (H : Frame → Id) (o : Owner) (key : Nat × Id) : Prop :=
  o.stopped = true ∧ o.session = some key.1 ∧
  (∃ y, o.kept = some y ∧ H (.resp y.response) = key.2) ∧
  ∀ f ∈ frames o.log, ∀ g ∈ frames o.log, H f = H g → f = g

/-- The client state of section 7.6, with the verdicts as ghost state. -/
structure Client where
  session : Nat
  binding : Binding := {}
  sends : Nat := 1  -- significant only with pending
  seq : Nat := 0
  ack : Option Id := none
  pending : Option Request := none
  opened : Bool := false
  ended : Bool := false
  verdicts : List Record := []

inductive ClientEvent where
  /-- The client makes its next request: an `open` first, then calls and `close`. -/
  | send (op : Op) (body : Nat)
  /-- A response arrives. -/
  | receive (p : Response)
  | nameless (n : Notice)
  /-- A frame that fails decoding or the protocol version check. -/
  | invalid
  | closed
  | timeout

/-- The modeled part of 7.1.5. Numbers stand for decoded bound and nonce fields. -/
def openBody : Body → Bool
  | .opened _ _ => true
  | _ => false

/-- No matching named response. This includes all timeouts, blocked sends and
ignored frames. A closure or a stream error can terminate the pending call. -/
def Unanswered (H : Frame → Id) (r : Request) : ClientEvent → Prop
  | .receive p => ¬ (p.session = r.session ∧ p.seq = r.seq ∧ p.request = H (.req r))
  | _ => True

def keepNamedEvents : ClientEvent → Bool
  | .nameless _ => false
  | _ => true

section Client

variable (H : Frame → Id)

/-- Rules 7.6.1 to 7.6.7 for one event. -/
def clientStep (c : Client) : ClientEvent → Client
  | .send op body =>
    if c.ended ∨ c.pending.isSome then c
    else if op = .openSession then
      if c.opened then c
      else { c with sends := 1, pending := some ⟨2, c.session, 0, op, none, body⟩ }
    else if c.opened then
      { c with sends := 1, pending := some ⟨2, c.session, c.seq + 1, op, c.ack, body⟩ }
    else c
  | .receive p =>
    match c.pending with
    | none => c
    | some r =>
      if p.session = r.session ∧ p.seq = r.seq ∧ p.request = H (.req r) then
        match p.outcome with
        | .ok =>
          if r.op = .openSession ∧ openBody p.body = false then
            { c with pending := none, ended := true,
                     verdicts := c.verdicts ++ [⟨r, .unknown, some p⟩] }
          else { c with pending := none, seq := r.seq, ack := some (H (.resp p)),
                        opened := c.opened || r.op == .openSession,
                        ended := decide (r.op = .close),
                        verdicts := c.verdicts ++ [⟨r, .ran, some p⟩] }
        | .declined => { c with pending := none, seq := r.seq, ack := some (H (.resp p)),
                                verdicts := c.verdicts ++ [⟨r, .notRun, some p⟩] }
        | .rejected =>
          -- A lost session followed by a delayed open is one possible cause (7.6.4).
          if r.op = .openSession then
            { c with pending := none, verdicts := c.verdicts ++ [⟨r, .rejected, some p⟩] }
          else
            { c with pending := none, ended := true, verdicts := c.verdicts ++ [⟨r, .unknown, some p⟩] }
        | .ended => { c with pending := none, ended := true,
                             verdicts := c.verdicts ++ [⟨r, verdictOf p, some p⟩] }
      else if c.binding.lossy then c
      else { c with pending := none, ended := true, verdicts := c.verdicts ++ [⟨r, .unknown, none⟩] }
  | .invalid =>
    match c.pending with
    | none => c
    | some r =>
      if c.binding.lossy then c
      else { c with pending := none, ended := true, verdicts := c.verdicts ++ [⟨r, .unknown, none⟩] }
  | .nameless n =>
    match c.pending with
    | none => c
    | some r =>
      if c.binding.lossy then c -- nameless on Zenoh
      else
        let v := if n.code ≠ .other ∧ n.session = some r.session ∧
            n.kept.isSome ∧ n.kept = r.ack then Verdict.notRun else .unknown
        { c with pending := none, ended := true, verdicts := c.verdicts ++ [⟨r, v, none⟩] }
  | .closed =>
    match c.pending with
    | none => { c with ended := true }
    | some r => { c with pending := none, ended := true, verdicts := c.verdicts ++ [⟨r, .unknown, none⟩] }
  | .timeout =>
    match c.pending with
    | none => c
    | some r =>
      if c.binding.lossy ∧ c.sends ≤ c.binding.retries then
        { c with sends := c.sends + 1 }
      else { c with pending := none, ended := true, verdicts := c.verdicts ++ [⟨r, .unknown, none⟩] }

/-- The client after a sequence of events. -/
def clientRun (c : Client) : List ClientEvent → Client
  | [] => c
  | e :: rest => clientRun (clientStep H c e) rest

end Client

/-- The responses that arrive during a sequence of events. -/
def received : List ClientEvent → List Response
  | [] => []
  | .receive p :: rest => p :: received rest
  | _ :: rest => received rest

/-- Only complete binding fields can support a nameless negative verdict. -/
def notices : List ClientEvent → List (Nat × Id)
  | [] => []
  | .nameless n :: rest => (n.session.bind fun s => n.kept.map (s, ·)).toList ++ notices rest
  | _ :: rest => notices rest

end NCP2
