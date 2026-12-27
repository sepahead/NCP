/- Local opt-in policies, not new core outcomes or wire fields. -/
import NCP2.Model

namespace NCP2.Options

/-- Include any earlier bounds retained in a service high-water mark. -/
def ceiling (bounds : List Nat) : Nat := bounds.foldr max 65536

/-- Abstract boundary after a service-level decode, before owner handling.
`held` is the bound at handling, not a stale observation from enqueue. -/
inductive RouteResult where
  | drop | noSession | held
  deriving DecidableEq

def receive (service size : Nat) (decoded : Bool) (held : Option Nat) : RouteResult :=
  if size > service || !decoded then .drop
  else match held with
    | none => if size ≤ 65536 then .noSession else .drop
    | some bound => if size ≤ bound then .held else .drop

structure Grant where
  session : Nat
  nonce : Nat
  durationMs : Nat
  issuedNs : Nat

/-- Compare the owner clock only. Guard subtraction explicitly: Nat
subtraction alone would accept a timestamp before issuance. -/
def live (g : Grant) (session nonce duration nowNs : Nat) : Bool :=
  session == g.session && nonce == g.nonce && duration == g.durationMs &&
    g.issuedNs ≤ nowNs && nowNs - g.issuedNs < g.durationMs * 1000000

inductive Gate where
  | decline | unknown | callback
  deriving DecidableEq

def lease (g : Grant) (session nonce duration validateNs invokeNs : Nat) : Gate :=
  if live g session nonce duration validateNs then
    if live g session nonce duration invokeNs then .callback else .unknown
  else .decline

structure Ticket where
  token : Nat
  bytes : Nat
  deriving DecidableEq

structure Queue where
  waiting : List Ticket := []
  active : Option Ticket := none
  sealed : Bool := false
  next : Nat := 1

def charged (q : Queue) := q.active.toList ++ q.waiting

def fits (slots budget : Nat) (q : Queue) : Bool :=
  (charged q).length ≤ slots && ((charged q).map Ticket.bytes).sum ≤ budget

inductive Change where
  | submit (cost : Nat)
  | cancel (token : Nat)
  | dispatch
  | seal
  | release (terminal : Bool)

/-- One transition per linearized queue operation. Costs include the full
reserved envelope. They are not a model of peak process memory. -/
def apply (slots budget : Nat) (q : Queue) : Change → Queue
  | .submit cost =>
    let t := { q with waiting := q.waiting ++ [⟨q.next, cost⟩], next := q.next + 1 }
    if !q.sealed && fits slots budget t then t else q
  | .cancel i => { q with waiting := q.waiting.filter (fun x => x.token != i) }
  | .dispatch => match q.active, q.waiting with
    | none, t :: ts => { q with active := some t, waiting := ts }
    | _, _ => q
  | .seal => { q with sealed := true }
  | .release terminal =>
    if terminal then { sealed := true, next := q.next } else { q with active := none }

inductive Transport where
  | iceoryx | pipe | unix | loopback | tls | zenoh
  deriving DecidableEq

inductive Protection where
  | privateLocal | mutualTls | mutualTlsAcl
  deriving DecidableEq

structure Policy where
  sameHost : Bool
  bound : Nat
  label : Option String

structure Route where
  transport : Transport
  offered : Bool
  available : Bool
  capacity : Nat
  protection : Protection
  label : Option String
  deriving DecidableEq

def eligible (p : Policy) (r : Route) : Bool :=
  65536 ≤ p.bound && p.bound ≤ 67108864 && p.label != some "" &&
  r.offered && r.available && p.bound ≤ r.capacity && r.capacity ≤ 67108864 &&
  r.label == p.label &&
    match r.transport with
    | .zenoh => r.protection == .mutualTlsAcl
    | .tls => r.protection == .mutualTls
    | _ => p.sameHost && r.protection == .privateLocal

/-- A choice from an ordered deployment manifest before any connection attempt. -/
def select (p : Policy) (routes : List Route) := routes.find? (eligible p)

namespace Waves

/-- Registration order within each wave, not the observed completion order.
`ok` includes all receipt checks. Launch failures can stop the driver earlier. -/
abbrev Plan := List (List Nat)

def dispatched (ok : Nat → Bool) : Plan → List Nat
  | [] => []
  | wave :: rest => wave ++ (if wave.all ok then dispatched ok rest else [])

/-- One barrier between waves. A failed tick leaves no permitted next tick. -/
def tick (plan : Plan) (ok : Nat → Bool) (next : Option Nat) (requested : Nat) :
    Option Nat × List Nat :=
  if next = some requested then
    let sent := dispatched ok plan
    (if sent.all ok then some (requested + 1) else none, sent)
  else (next, [])

/-- A kernel, network, population and optional neuron form one source.
Each edge names a destination world and a part. -/
structure Edge where
  source : Nat × Nat × Nat × Option Nat
  world : Nat
  part : Nat
  deriving DecidableEq

/-- Half-open observation windows in microseconds, (start, end]. -/
def window (tick duration lag : Nat) : Nat × Nat :=
  let stop := tick * duration - lag
  (stop - duration, stop)

structure Sample where
  stamp : Nat
  response : Id
  count : Nat
  deriving DecidableEq

def inputs (edges : List Edge) (lookup : Nat × Nat × Nat × Option Nat → Sample) (w : Nat) :=
  (edges.filter (fun e => e.world == w)).map (fun e => (e, lookup e.source))

end Waves
end NCP2.Options
