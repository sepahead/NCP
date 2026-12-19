/-
The claims, without proofs. Review this file: it is what the proofs establish.

`Audit.lean` checks that each proved theorem has exactly the type stated here, and prints the
axioms that it uses. A change to a claim must change this file.
-/
import NCP2.Owner
import NCP2.Dialogue
import NCP2.Transcript
import NCP2.Rounds
import NCP2.Lockstep

namespace NCP2.Statements

open NCP2

/-- The admitted exchanges after any sequence of inputs to a new owner. -/
def history (H : Frame → Id) (app : App) (inputs : List Input) : List Exchange :=
  (run H app {} inputs).log

/-- The frames of a history. -/
def framesOf (xs : List Exchange) : List Frame :=
  xs.flatMap fun x => [.req x.request, .resp x.response]

/-- 7.7.1: no request is admitted twice. -/
def AtMostOnce : Prop :=
  ∀ (H : Frame → Id) (app : App) (inputs : List Input),
    ((history H app inputs).map (·.request)).Nodup

/-- 7.7.2: the admitted requests carry the sequence numbers 0, 1, 2, ... in order. -/
def InOrder : Prop :=
  ∀ (H : Frame → Id) (app : App) (inputs : List Input),
    (history H app inputs).map (·.request.seq) = List.range (history H app inputs).length

/-- 7.7.3: each admitted request after `open` acknowledges the identity of the response before it. -/
def Acknowledged : Prop :=
  ∀ (H : Frame → Id) (app : App) (inputs : List Input) (i : Nat)
    (h : i + 1 < (history H app inputs).length),
    ((history H app inputs)[i + 1]).request.ack =
      some (H (.resp ((history H app inputs)[i]).response))

/-- 7.3.8: nothing is admitted after an exchange that ends the session. -/
def NothingAfterEnd : Prop :=
  ∀ (H : Frame → Id) (app : App) (inputs : List Input) (i : Nat)
    (h : i + 1 < (history H app inputs).length), ¬ Ends ((history H app inputs)[i])

/-- 7.7.6: a `rejected` response changes no state. -/
def RejectedChangesNothing : Prop :=
  ∀ (H : Frame → Id) (app : App) (o : Owner) (r : Request) (b : Behavior),
    (step H app o r b).2.outcome = .rejected → (step H app o r b).1 = o

/-- 7.3.5: the kept request, sent again, gets the kept response again and changes nothing. -/
def RetransmissionIdentical : Prop :=
  ∀ (H : Frame → Id) (app : App) (inputs : List Input) (k : Exchange) (b : Behavior),
    (run H app {} inputs).kept = some k →
      step H app (run H app {} inputs) k.request b = (run H app {} inputs, k.response)

/-- 7.7.8: if the digest has no collision among the frames of two histories, equal identities of
their last responses imply equal histories. -/
def Commitment : Prop :=
  ∀ (H : Frame → Id) (app : App) (in₁ in₂ : List Input) (x₁ x₂ : Exchange),
    (history H app in₁).getLast? = some x₁ → (history H app in₂).getLast? = some x₂ →
    (∀ f ∈ framesOf (history H app in₁), ∀ g ∈ framesOf (history H app in₂), H f = H g → f = g) →
    H (.resp x₁.response) = H (.resp x₂.response) → history H app in₁ = history H app in₂

/-- 7.7.1, across openings: two runs whose actual openings never share a nonce (assumption A4) admit
no common request except `open` itself, if the digest has no collision among the frames of the two
histories. A restarted owner, or an owner that forgot a session, is a new run: a copy of a step
that an earlier opening admitted is never admitted again. -/
def OpeningsDisjoint : Prop :=
  ∀ (H : Frame → Id) (app₁ app₂ : App) (in₁ in₂ : List Input),
    Separate H app₁ app₂ in₁ in₂ →
    (∀ f ∈ framesOf (history H app₁ in₁), ∀ g ∈ framesOf (history H app₂ in₂), H f = H g → f = g) →
    ∀ r ∈ (history H app₁ in₁).map (·.request), r ∈ (history H app₂ in₂).map (·.request) →
      r.seq = 0

/-- 7.7.4: an `ok` response that the owner sent and that names the identity of a request `r` is the
response of exactly one execution of `r`, if no other request among the inputs shares `r`'s
identity. The assumption concerns only the frames of the run, so a collision-resistant digest can
meet it; no function from all frames to 256-bit digests is injective. -/
def OkIsOwnExecution : Prop :=
  ∀ (H : Frame → Id) (app : App) (inputs : List Input) (r : Request) (p : Response),
    p ∈ responses H app {} inputs → p.outcome = .ok → p.request = H (.req r) →
    (∀ q ∈ requests inputs, H (.req q) = H (.req r) → q = r) →
    ∃ x ∈ history H app inputs, x.request = r ∧ x.response = p ∧
      ∀ y ∈ history H app inputs, y.request = r → y = x

/-- 7.7.5: a request that the owner declined never executes, after any further inputs. -/
def DeclinedIsFinal : Prop :=
  ∀ (H : Frame → Id) (app : App) (inputs more : List Input) (r : Request) (p : Response),
    p ∈ responses H app {} inputs → p.outcome = .declined → p.request = H (.req r) →
    (∀ q ∈ requests (inputs ++ more), H (.req q) = H (.req r) → q = r) →
    ∀ x ∈ history H app (inputs ++ more), x.request = r → ¬ Executed x

/-- 7.7.5: a request that got `shutdown` is never admitted, after any further inputs. -/
def ShutdownIsFinal : Prop :=
  ∀ (H : Frame → Id) (app : App) (inputs more : List Input) (r : Request) (p : Response),
    p ∈ responses H app {} inputs → p.code = some .shutdown → p.request = H (.req r) →
    (∀ q ∈ requests (inputs ++ more), H (.req q) = H (.req r) → q = r) →
    r ∉ (history H app (inputs ++ more)).map (·.request)

/-- 7.7.5, across restarts: a request that got `shutdown` in one run is never admitted in another
run whose actual openings do not share a nonce with the first run's (assumption A4). -/
def ShutdownIsFinalAcrossRestarts : Prop :=
  ∀ (H : Frame → Id) (app₁ app₂ : App) (in₁ in₂ : List Input) (r : Request) (p : Response),
    p ∈ responses H app₁ {} in₁ → p.code = some .shutdown → p.request = H (.req r) →
    Separate H app₁ app₂ in₁ in₂ →
    (∀ f ∈ framesOf (history H app₁ in₁), ∀ g ∈ framesOf (history H app₂ in₂), H f = H g → f = g) →
    (∀ q ∈ requests in₁, H (.req q) = H (.req r) → q = r) →
    r ∉ (history H app₂ in₂).map (·.request)

/-- 7.7.5, across restarts: a request that was declined in one run is never admitted in another run
whose actual openings do not share a nonce with the first run's (assumption A4). -/
def DeclinedIsFinalAcrossRestarts : Prop :=
  ∀ (H : Frame → Id) (app₁ app₂ : App) (in₁ in₂ : List Input) (r : Request) (p : Response),
    p ∈ responses H app₁ {} in₁ → p.outcome = .declined → p.request = H (.req r) →
    Separate H app₁ app₂ in₁ in₂ →
    (∀ f ∈ framesOf (history H app₁ in₁), ∀ g ∈ framesOf (history H app₂ in₂), H f = H g → f = g) →
    (∀ q ∈ requests in₁, H (.req q) = H (.req r) → q = r) →
    r ∉ (history H app₂ in₂).map (·.request)

/-- 7.7.6: every rejection except `seq_stale` means that the owner has not admitted the request. -/
def RejectionMeansNotAdmitted : Prop :=
  ∀ (H : Frame → Id) (app : App) (inputs : List Input) (r : Request) (b : Behavior),
    (step H app (run H app {} inputs) r b).2.outcome = .rejected →
    (step H app (run H app {} inputs) r b).2.code ≠ some .seqStale →
    r ∉ (history H app inputs).map (·.request)

/-- 7.5: for every digest, `seq_stale` can follow a successful call. -/
def StaleMayHaveExecuted : Prop :=
  ∀ H : Frame → Id, ∃ (app : App) (inputs : List Input) (r : Request) (b : Behavior),
    (step H app (run H app {} inputs) r b).2.code = some .seqStale ∧
    (∃ name, r.op = .call name) ∧
    ∃ x ∈ history H app inputs, x.request = r ∧ Executed x ∧ x.response.outcome = .ok

/-- 7.3.10: a stopped owner admits nothing: after a stop, the history does not change. -/
def NothingAfterStop : Prop :=
  ∀ (H : Frame → Id) (app : App) (inputs more : List Input),
    history H app (inputs ++ .stop :: more) = history H app inputs

/-- The owner admits only requests that it received. -/
def HistoryFromInputs : Prop :=
  ∀ (H : Frame → Id) (app : App) (inputs : List Input),
    ∀ x ∈ history H app inputs, x.request ∈ requests inputs

/-- Under the result hypothesis below, the expected response carries precisely that value. -/
def successfulTurn (c : Nat × Nat × Behavior) : Turn :=
  let (name, body, behavior) := c
  ⟨.call name, body, behavior, .ok, none,
    match behavior.result with
    | .result v => .result v
    | _ => .empty⟩

/-- Preserve the original owner-only projection. Also drive both endpoints through
the same calls and a close with arbitrary body and behavior, checking every response. -/
def FaultFreeProgress : Prop :=
  ∀ (H : Frame → Id) (app : App) (s body bound : Nat) (b0 : Behavior)
    (calls : List (Nat × Nat × Behavior)),
    app.opening body = .accept bound →
    (∀ call ∈ calls, let (name, _, behavior) := call
        app.known name = true ∧ behavior.valid = true ∧ ∃ v, behavior.result = .result v) →
    let r0 : Request :=
      { protocol := 2, session := s, seq := 0, op := .openSession, ack := none, body }
    (honestCalls H app s (step H app {} r0 b0).1 1 (step H app {} r0 b0).2 calls).log.map
        (fun x => (x.request.op, x.request.body)) =
      (.openSession, body) :: calls.map (fun (name, body, _) => (.call name, body)) ∧
    ∀ last bₙ,
      let plan := opening body bound b0 :: calls.map successfulTurn ++ [closing last bₙ]
      Completed H (drive H app {session := s} {} plan) (expected H s 0 none plan)

/-- 7.7.7: a client that follows section 7.6 has at most one verdict "possibly executed" in a
session, and it is the last. -/
def UnknownIsLast : Prop :=
  ∀ (H : Frame → Id) (s : Nat) (cfg : Binding) (events : List ClientEvent) (i : Nat)
    (h : i + 1 < (clientRun H { session := s, binding := cfg } events).verdicts.length),
    ((clientRun H { session := s, binding := cfg } events).verdicts[i]).verdict ≠ .unknown

/-- Rule 7.6.4 reserves the rejected verdict for open. See ClientReplies for the transition. -/
def RejectedOnlyForOpen : Prop :=
  ∀ (H : Frame → Id) (s : Nat) (cfg : Binding) (events : List ClientEvent),
    ∀ x ∈ (clientRun H { session := s, binding := cfg } events).verdicts, x.verdict = .rejected →
      x.request.op = .openSession

/-- At the supplied owner prefix and after any extension, ran means one exact ok or
resultTooLarge exchange. NotRun excludes every nondeclined admission.
Named arrivals need response origin. Complete stream bindings need StreamOrigin. This is a set inclusion, with
no clock or causal ordering between the two traces. -/
def ClientTruthful : Prop :=
  ∀ (H : Frame → Id) (app : App) (s : Nat) (cfg : Binding) (events : List ClientEvent) (inputs more : List Input),
    (∀ p ∈ received events, p ∈ responses H app {} inputs) →
    (cfg.lossy = false → ∀ key ∈ notices events, StreamOrigin H (run H app {} inputs) key) →
    (∀ x ∈ (clientRun H { session := s, binding := cfg } events).verdicts,
      ∀ q ∈ requests (inputs ++ more), H (.req q) = H (.req x.request) → q = x.request) →
    ∀ x ∈ (clientRun H { session := s, binding := cfg } events).verdicts,
      (x.verdict = .ran → ∃ y ∈ history H app (inputs ++ more), y.request = x.request ∧ Executed y ∧
        x.response = some y.response ∧ Returned y ∧
        ∀ z ∈ history H app (inputs ++ more), z.request = x.request → z = y) ∧
      (x.verdict = .notRun → ∀ y ∈ history H app (inputs ++ more), y.request = x.request → ¬ Executed y)

/-- 7.7.7, across restarts: every verdict "executed" and "not executed" of a client that follows
section 7.6 is true across any list of restarted owner runs whose actual openings never share a nonce
(assumption A4), if every response that arrives came from one of those runs and `H` has
no collision among the frames and requests involved (assumption A3). -/
def ClientTruthfulAcrossRestarts : Prop :=
  ∀ (H : Frame → Id) (s : Nat) (cfg : Binding) (events : List ClientEvent) (runs : List (App × List Input)),
    (∀ p ∈ received events, ∃ k : Fin runs.length, p ∈ responses H runs[k].1 {} runs[k].2) →
    (cfg.lossy = false → ∀ key ∈ notices events, ∃ k : Fin runs.length,
      StreamOrigin H (run H runs[k].1 {} runs[k].2) key) →
    (∀ (i j : Fin runs.length), i ≠ j →
      Separate H runs[i].1 runs[j].1 runs[i].2 runs[j].2) →
    (∀ (i j : Fin runs.length), i ≠ j →
      ∀ f ∈ framesOf (history H runs[i].1 runs[i].2),
      ∀ g ∈ framesOf (history H runs[j].1 runs[j].2), H f = H g → f = g) →
    (∀ x ∈ (clientRun H { session := s, binding := cfg } events).verdicts,
      ∀ k : Fin runs.length, ∀ q ∈ requests runs[k].2, H (.req q) = H (.req x.request) → q = x.request) →
    ∀ x ∈ (clientRun H { session := s, binding := cfg } events).verdicts,
      (x.verdict = .ran →
        ∃ k : Fin runs.length, ∃ y ∈ history H runs[k].1 runs[k].2,
          y.request = x.request ∧ Executed y ∧
          x.response = some y.response ∧ Returned y ∧
          (∀ z ∈ history H runs[k].1 runs[k].2, z.request = x.request → z = y) ∧
          (x.request.seq > 0 → ∀ j : Fin runs.length, j ≠ k →
            x.request ∉ (history H runs[j].1 runs[j].2).map (·.request))) ∧
      (x.verdict = .notRun →
        ∀ k : Fin runs.length, ∀ y ∈ history H runs[k].1 runs[k].2,
          y.request = x.request → ¬ Executed y)

/-- Every further input sequence preserves the exact prefix. Terminal histories are fixed. -/
def HistoryPrefix : Prop :=
  ∀ (H : Frame → Id) (app : App) (inputs more : List Input),
    let o := run H app {} inputs
    o.log <+: history H app (inputs ++ more) ∧
      (o.ended = true ∨ o.stopped = true → history H app (inputs ++ more) = o.log)

/-- A stopped owner refuses an otherwise acceptable opening without changing its state. -/
def StoppedBeforeOpen : Prop :=
  ∀ (H : Frame → Id) (app : App) (o : Owner) (r : Request) (b : Behavior) (bd : Nat),
    o.session = none → o.stopped = true → r.protocol = 2 → r.op = .openSession →
    r.seq = 0 → r.ack = none → app.opening r.body = .accept bd →
    step H app o r b = (o, reply H r .rejected (some .refused) .detail)

/-- Real sends and receives, once each, in order. The expected exchanges specify every
request, result, verdict and response independently of the two transition functions. -/
def ClosedLoopProgress : Prop :=
  ∀ (H : Frame → Id) (app : App) (s body bd last : Nat) (b₀ bₙ : Behavior) (ts : List Turn),
    app.opening body = .accept bd → (∀ t ∈ ts, Middle app t) →
    let plan := opening body bd b₀ :: ts ++ [closing last bₙ]
    Completed H (drive H app {session := s} {} plan) (expected H s 0 none plan)

/-- From synchronized live states, failure gives unknown, oversize gives ran.
Both keep the exact ending and stop both peers. Validation failure precedes handler entry. -/
def TerminalCalls : Prop :=
  ∀ (H : Frame → Id) (app : App) (s bd : Nat) (k : Exchange) (xs : List Exchange)
    (name body : Nat) (b : Behavior),
    app.known name = true → b.valid = true →
    (b.result = .error → Invoked app name b ∧
      terminalDelivery H app s bd k xs name body b .ownerFailure .empty .unknown) ∧
    (∀ size, b.result = .tooLarge size → Invoked app name b ∧
      terminalDelivery H app s bd k xs name body b .resultTooLarge (.tooLarge size bd) .ran) ∧
    (b.result = .checkFailure → ¬ Invoked app name b ∧
      terminalDelivery H app s bd k xs name body b .ownerFailure .empty .unknown) ∧
    (b.result = .invalidResult → Invoked app name b ∧
      terminalDelivery H app s bd k xs name body b .ownerFailure .detail .unknown) ∧
    (∀ size, b.result = .jsonTooLarge size → Invoked app name b ∧
      terminalDelivery H app s bd k xs name body b .resultTooLarge (.jsonLimit size 1048576) .ran)

def unexpected (c : Client) : Client :=
  match c.pending with
  | none => c
  | some r => if c.binding.lossy then c else
      { c with pending := none, ended := true, verdicts := c.verdicts ++ [⟨r, .unknown, none⟩] }

/-- No new send overwrites a pending request or revives an ended client.
A mismatched frame is ignored on lossy bindings and ends a pending stream call.
An ended client with no pending request is absorbing. Every reachable ended
client has that form, so the entire state stays fixed on every suffix. -/
def ClientGuards : Prop :=
  (∀ (H : Frame → Id) (c : Client),
    (∀ op body, c.pending.isSome ∨ c.ended = true → clientStep H c (.send op body) = c) ∧
    (∀ p, (∀ r, c.pending = some r →
      ¬ (p.session = r.session ∧ p.seq = r.seq ∧ p.request = H (.req r))) →
      clientStep H c (.receive p) = unexpected c) ∧
    clientStep H c .invalid = unexpected c ∧
    clientStep H c .closed =
      match c.pending with
      | none => { c with ended := true }
      | some r => { c with pending := none, ended := true, verdicts := c.verdicts ++ [⟨r, .unknown, none⟩] }) ∧
  (∀ H (c : Client), c.ended = true → c.pending = none → ∀ events, clientRun H c events = c) ∧
  ∀ H session cfg events,
    let c := clientRun H { session, binding := cfg } events
    c.ended = true → c.pending = none ∧ ∀ more, clientRun H c more = c

/-- Independent description of the named response rules. Only a successful open needs
the modeled bound and nonce. A malformed one gives no acknowledgement. -/
def replyState (H : Frame → Id) (c : Client) (r : Request) (p : Response) : Client :=
  let finish := fun v =>
    { c with pending := none, ended := true,
             verdicts := c.verdicts ++ [⟨r, v, some p⟩] }
  let advance := fun v =>
    { c with pending := none, seq := p.seq, ack := some (H (.resp p)),
             verdicts := c.verdicts ++ [⟨r, v, some p⟩] }
  match p.outcome with
  | .ok =>
    match r.op, p.body with
    | .openSession, .opened _ _ => { advance .ran with opened := true, ended := false }
    | .openSession, _ => finish .unknown
    | _, _ => { advance .ran with ended := decide (r.op = .close) }
  | .declined => advance .notRun
  | .rejected =>
    if r.op = .openSession then
      { c with pending := none, verdicts := c.verdicts ++ [⟨r, .rejected, some p⟩] }
    else finish .unknown
  | .ended =>
    match p.code with
    | some .resultTooLarge => finish .ran
    | some .shutdown => finish .notRun
    | _ => finish .unknown

def ClientReplies : Prop :=
  ∀ (H : Frame → Id) (c : Client) (r : Request) (p : Response),
    c.pending = some r → p.session = r.session → p.seq = r.seq → p.request = H (.req r) →
    clientStep H c (.receive p) = replyState H c r p

/-- All recorded responses came from receive events. For every run that sent one of
them, if it is keepable (including a decline or owner failure), the exact pair occurs
once in the history and persists under extension. -/
def ClientReceipts : Prop :=
  ∀ (H : Frame → Id) (s : Nat) (cfg : Binding) (events : List ClientEvent),
    ∀ x ∈ (clientRun H { session := s, binding := cfg } events).verdicts, ∀ p, x.response = some p →
      p ∈ received events ∧ p.session = x.request.session ∧ p.seq = x.request.seq ∧ p.request = H (.req x.request) ∧
      ∀ (app : App) (inputs more : List Input), p ∈ responses H app {} inputs → Keepable p →
        (∀ q ∈ requests inputs, H (.req q) = H (.req x.request) → q = x.request) →
        ∃ y ∈ history H app (inputs ++ more), y.request = x.request ∧ x.response = some y.response ∧
          ∀ z ∈ history H app (inputs ++ more), z.request = x.request → z = y

/-- A rejected open has a real rejecting step in each run that sent that response.
A stale rejection can follow admission of a previous copy. No other run is constrained. -/
def RejectedOpenEvidence : Prop :=
  ∀ (H : Frame → Id) (s : Nat) (cfg : Binding) (events : List ClientEvent),
    ∀ x ∈ (clientRun H { session := s, binding := cfg } events).verdicts, x.verdict = .rejected →
      x.request.op = .openSession ∧ ∃ p ∈ received events, x.response = some p ∧ p.outcome = .rejected ∧
      ∀ (app : App) (inputs : List Input), p ∈ responses H app {} inputs →
        (∀ q ∈ requests inputs, H (.req q) = H (.req x.request) → q = x.request) →
        ∃ pre b post, inputs = pre ++ .req x.request b :: post ∧
          let o := run H app {} pre
          step H app o x.request b = (o, p) ∧
            (p.code ≠ some .seqStale → x.request ∉ o.log.map (·.request))

/-- The nonempty admitted projection of one opening, independent of any owner run. -/
def TranscriptSound : Prop :=
  ∀ (H : Frame → Id) (xs : List Exchange) (bd : Nat) (y : Exchange),
    scan H xs = .last bd y →
    Chain H xs y ∧ xs.getLast? = some y ∧ (xs.map (·.request)).Nodup ∧
    xs.map (·.request.seq) = List.range xs.length ∧
    (∀ i, ∀ h : i + 1 < xs.length,
      xs[i+1].request.ack = some (H (.resp xs[i].response)) ∧ ¬ Ends xs[i]) ∧
    ∀ x ∈ xs, x.request.protocol = 2 ∧ x.request.session = y.request.session ∧
      x.response.session = x.request.session ∧ x.response.seq = x.request.seq ∧
      x.response.request = H (.req x.request) ∧ admittedBody bd x = true

/-- Each nonempty owner history verifies with the owner's actual bound and kept exchange. -/
def TranscriptComplete : Prop :=
  ∀ (H : Frame → Id) (app : App) (inputs : List Input),
    let o := run H app {} inputs
    o.log ≠ [] → ∃ y, o.kept = some y ∧ scan H o.log = .last o.bound y

/-- Against a trusted final response identity, any different exchange list fails
verification or gives a different final identity, under cross-list collision freedom. -/
def TranscriptCommitment : Prop :=
  ∀ (H : Frame → Id) (xs ys : List Exchange) (a b : Nat) (x y : Exchange),
    scan H xs = .last a x → scan H ys = .last b y →
    (∀ f ∈ framesOf xs, ∀ g ∈ framesOf ys, H f = H g → f = g) →
    xs ≠ ys → H (.resp x.response) ≠ H (.resp y.response)

/-- Admitted exchanges partition into a positive return, a decline, or a failure.
Executed includes validation failure. Only Returned justifies ran. -/
def ExecutionOutcomes : Prop :=
  ∀ (H : Frame → Id) (app : App) (inputs : List Input),
    ∀ x ∈ history H app inputs,
      (Returned x ∧ Executed x ∧ verdictOf x.response = .ran) ∨
      (x.response.outcome = .declined ∧ ¬ Executed x ∧ ¬ Returned x ∧
        verdictOf x.response = .notRun) ∨
      (x.response.outcome = .ended ∧ x.response.code = some .ownerFailure ∧
        Executed x ∧ ¬ Returned x ∧ verdictOf x.response = .unknown)

/-- Both directions of the chain check. No acknowledgement means no negative verdict. -/
def NamelessReplaySafe : Prop :=
  (∀ (H : Frame → Id) (c : Client) (n : Notice),
    clientStep H c (.nameless n) =
      match c.pending with
      | none => c
      | some r =>
        if c.binding.lossy then c else
        let v := if (n.code = .shutdown ∨ n.code = .badFrame) ∧
            n.session = some r.session ∧ (∃ k, r.ack = some k ∧ n.kept = some k)
          then Verdict.notRun else .unknown
        { c with pending := none, ended := true, verdicts := c.verdicts ++ [⟨r, v, none⟩] }) ∧
  ∀ H (c : Client), c.binding.lossy = true → ∀ events : List ClientEvent,
    clientRun H c (events.filter keepNamedEvents) = clientRun H c events

/-- A send starts at one. A retry changes only the send counter. Until a
matching reply, each prefix either keeps the exact request or ends the call. -/
def RetryIdentical : Prop :=
  (∀ (H : Frame → Id) (c : Client),
    (∀ op body, c.pending = none → (clientStep H c (.send op body)).pending.isSome →
      (clientStep H c (.send op body)).sends = 1) ∧
    clientStep H c .timeout =
      match c.pending with
      | none => c
      | some r =>
        if c.binding.lossy ∧ c.sends ≤ c.binding.retries then { c with sends := c.sends + 1 }
        else { c with pending := none, ended := true, verdicts := c.verdicts ++ [⟨r, .unknown, none⟩] }) ∧
  (∀ H session (cfg : Binding) events,
    let c := clientRun H { session, binding := cfg } events
    c.pending.isSome → 1 ≤ c.sends ∧ c.sends ≤ cfg.retries + 1 ∧
      (cfg.lossy = false → c.sends = 1)) ∧
  ∀ H (c : Client) request, c.pending = some request → ∀ events : List ClientEvent,
    (∀ event ∈ events, Unanswered H request event) →
    let after := clientRun H c events
    (after.pending = some request ∧ after.verdicts = c.verdicts) ∨
      (after.pending = none ∧ after.ended = true)

open Lockstep

/-- Quantify over the reader actually issued after any prefix. Its nonce
stays excluded even after a restart removes the opening from the live list. -/
def LockstepOpenReadOnly : Prop :=
  (∀ (w : World) reader,
    let (z, o, report, term) := observe w reader
    z.clock = w.clock ∧ z.term = w.term ∧ z.holder = w.holder ∧
      report = w.clock ∧ term = w.term ∧ o = ⟨w.nextNonce, reader⟩ ∧ o ∈ z.live) ∧
  ∀ tick state limit before more,
    let w := Lockstep.run (initial tick state limit) before
    let (opened, reader, _, _) := observe w true
    let z := Lockstep.run opened more
    reader.reader = true ∧ z.holder ≠ some reader.nonce ∧
      ∀ request result, execute z reader request result = none

/-- Each successful take increments the checked term. Throughout an epoch,
two observations at the same term always have the same holder. -/
def LockstepTermMonotonic : Prop :=
  (∀ (w : World) o t, take w o t =
    if o ∈ w.live ∧ o.reader = false ∧ t = w.term ∧ room w w.term then
      some { w with term := t + 1, holder := some o.nonce } else none) ∧
  ∀ (w : World) events,
    let z := Lockstep.run w events
    w.epoch ≤ z.epoch ∧ (w.epoch = z.epoch →
      w.term ≤ z.term ∧ (w.term = z.term → w.holder = z.holder))

/-- Rule 5.7 refutes historical holder uniqueness indexed by history and term alone. -/
def LockstepTermReuse : Prop :=
  let (a, b) := reuseTrace
  SafeRestarts (initial 0 none none) (reusePrefix ++ reuseSuffix) ∧
    a.clock = b.clock ∧ a.term = 1 ∧ b.term = 1 ∧ a.holder = some 0 ∧ b.holder = some 1 ∧
    a.epoch < b.epoch ∧ b.starts = []

/-- Every prefix satisfies the step guards. Ticks are monotone between
restarts. Even after rollback, starts exceed the initial tick. -/
def LockstepStepGuard : Prop :=
  (∀ (w : World) (o : Opening) (r : Step) result,
    execute w o r result =
    if o ∈ w.live ∧ o.reader = false ∧ w.holder = some o.nonce ∧ room w w.clock.tick ∧
       r.tick = w.clock.tick + 1 ∧ r.ack = w.clock.state then
      some { w with clock := ⟨w.clock.tick + 1, result, some r.identity, w.clock.history⟩,
                    starts := w.starts ++ [(w.clock.tick + 1, r.identity)] }
    else none) ∧
  ∀ tick state limit before,
    let w := Lockstep.run (initial tick state limit) before
    (∀ more, let z := Lockstep.run w more
             w.epoch = z.epoch → w.clock.tick ≤ z.clock.tick) ∧
    (∀ started identity, (started, identity) ∈ w.starts → tick < started) ∧
    ∀ (opening : Opening) request result, opening.reader = true ∨ w.holder ≠ some opening.nonce →
      execute w opening request result = none

/-- Any saved observation, after any number of steps or restores. Recovery uses a
successful take. A positive verdict has a matching start. A negative verdict has
all four clock fields and exactly the original start count.
Rule 5.7 is an operational precondition. The caller must establish SafeRestarts.
Restore follows the caller's choice without checking the ghost start count. -/
def LockstepJudgeTruthful : Prop :=
  ∀ tick state limit events, SafeRestarts (initial tick state limit) events →
    let w := Lockstep.run (initial tick state limit) events
    ∀ p ∈ w.saved, ∀ o t z, take w o t = some z → ∀ target id,
      let v := judge p.known target id z.clock
      (v = .ran → ∃ i, id = some i ∧ z.clock.request = some i ∧ z.clock.tick = target ∧
        (target, i) ∈ z.starts) ∧
      (v = .notRun → z.clock = p.known ∧ p.known.tick + 1 = target ∧ z.starts.length = p.count) ∧
      (z.clock.tick = target → id.isSome → z.clock.request = id → v = .ran) ∧
      (z.clock = p.known → p.known.tick + 1 = target → v = .notRun)

open Rounds

/-- The order and identities of every application input, including a failed call.
Arrival permutations that preserve the slots and active roster give identical inputs. -/
def RoundsDeterministicOrder : Prop :=
  ∀ (r : Roster) events, ∀ b ∈ batches (start r) events,
    ((inputs b.1).map Prod.fst).Sublist r.members ∧
    ((inputs b.1).map Prod.fst).Nodup ∧
    (∀ m id, (m, id) ∈ inputs b.1 ↔ m ∈ b.1.active ∧ b.1.slots m = some id) ∧
    ∀ t : State, t.active = b.1.active → (∀ m, t.slots m = b.1.slots m) → inputs t = inputs b.1

def RoundsRecordAgreement : Prop :=
  ∀ (r : Roster) events, ∀ b ∈ batches (start r) events,
    let recd := record b.1
    recd.round = b.1.closed + 1 ∧ recd.agents = (inputs b.1).map Prod.fst ∧
    recd.requests = (inputs b.1).map Prod.snd ∧ recd.agents.Nodup ∧ recd.missing.Nodup ∧
    (∀ m, (m ∈ recd.agents ∨ m ∈ recd.missing ↔ m ∈ b.1.active) ∧
          (m ∈ recd.agents → m ∉ recd.missing)) ∧
    (∀ m fits, result b m fits = if b.2 = false ∧ fits = true ∧ m ∈ recd.agents
      then some recd else none) ∧
    ∀ c ∈ batches (start r) events, ∀ m n fitsM fitsN x y,
      result b m fitsM = some x → result c n fitsN = some y → x.round = y.round → x = y

/-- From any ready close, a missing member is absent from every later
active roster, reservation and application in the same history. -/
def RoundsExclusionPermanent : Prop :=
  ∀ (s : State) f, ready s → ∀ m ∈ (record s).missing, ∀ events,
    let next := Rounds.transition s (.close f)
    let z := after next events
    m ∉ z.active ∧ z.slots m = none ∧ (∀ q, q.agent = m → reserve z q = z) ∧
      ∀ b ∈ batches next events, m ∉ (record b.1).agents

def RoundsFailureFinal : Prop :=
  ∀ (s : State), ready s → ∀ events,
    let next := Rounds.transition s (.close true)
    let z := after next events
    z.failed = true ∧ z.closed = s.closed + 1 ∧ z.arrivals = [] ∧ z.waiting = [] ∧
      (∀ m, z.slots m = none) ∧ batches next events = []

/-- A valid reservation installs its identity and blocks close. The deadline
cannot bypass the barrier. A ready close produces exactly one batch. -/
def RoundsBarrier : Prop :=
  (∀ (s : State),
    (∀ q : Submission, s.expired = false → s.failed = false → q.agent ∈ s.active →
      compatible s q → q.round = s.closed + 1 → s.slots q.agent = none →
      let z := reserve s q
      z.slots q.agent = some q.request ∧ q.agent ∈ z.waiting ∧ ready z = false) ∧
    (ready s = true ↔ s.failed = false ∧ s.arrivals ≠ [] ∧ s.waiting = [] ∧
      (s.expired = true ∨ ∀ m ∈ s.active, (s.slots m).isSome)) ∧
    (∀ f, batches s [.close f] = if ready s then [(s, f)] else []) ∧
    (∀ f, ¬ ready s → Rounds.transition s (.close f) = s) ∧
    (∀ f, ready s → (Rounds.transition s (.close f)).expired = false)) ∧
  ∀ (roster : Roster) events,
    let s := after (start roster) events
    (∀ first ∈ s.bound, ∀ second ∈ s.bound, first.1 = second.1 ↔ first.2 = second.2) ∧
    (∀ agent ∈ s.waiting, agent ∈ s.active ∧ (s.slots agent).isSome) ∧
    ∀ (batch : State) failure, (batch, failure) ∈ batches (start roster) events →
      batch.failed = false ∧ batch.arrivals ≠ [] ∧ batch.waiting = [] ∧
        (batch.expired = true ∨ ∀ agent ∈ batch.active, (batch.slots agent).isSome)

def LockstepFence : Prop :=
  (∀ (w : World) (slot : Nat) p, w.saved[slot]? = some p → ∀ keepHistory keepTerm,
    (restore w slot keepHistory keepTerm).holder = none) ∧
  ∀ (w : World) o t z, take w o t = some z → ∀ old : Opening, old.nonce ≠ o.nonce →
    ∀ events, (∀ a u, Lockstep.Event.takeover a u ∈ events → a.nonce ≠ old.nonce) →
      ∀ r result, execute (Lockstep.run z events) old r result = none

/-- For any roster, any selected member can complete arbitrarily many rounds
on a schedule that supplies deadlines. No fairness assumption or time bound. -/
def RoundsReachable : Prop :=
  ∀ (r : Roster) m, m ∈ r.members → ∀ k : Nat, ∃ events,
    let s := after (start r) events
    s.closed = k ∧ s.failed = false ∧ m ∈ s.active ∧ s.bound = [] ∧ s.expired = false ∧
      s.waiting = [] ∧ s.arrivals = [] ∧ ∀ a, s.slots a = none

end NCP2.Statements
