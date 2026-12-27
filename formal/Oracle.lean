/-
Model oracle. See ORACLE.md for the client and transcript grammar.

The conformance harness `../model/conformance.py --oracle` sends one input per line and compares the
real owners' outcomes and codes with the ones printed here. The step function is `NCP2.step`, the
function that `NCP2.Owner` and `NCP2.Client` prove safe.
The restart command resets the core owner only. The separate `x` commands
exercise bounded operational projections. No command certifies SafeRestarts.

Input, one per line:
  reset     a new owner, for a new trace
  restart   a new owner in the same trace: the identities printed so far stay valid
  stop
  req SEQ OP ACK BAD FAIL BIG SESSION PROTOCOL NONCE OPEN
    OP        open | close | ping | step | unknown
    ACK       - | an identity printed earlier by this oracle
    BAD       1 if the application must find the body invalid, 2 if its state must not permit
              the request (code conflict), else 0
    FAIL      1 if the application must raise when it executes the request, else 0
    BIG       1 if the result must be too large for the session, else 0
    SESSION   1 for the harness's session, 2 for another one
    PROTOCOL  2, or another number
    NONCE     the nonce of an opening that this request makes
    OPEN      the application's verdict on an open body: accept | body_invalid |
              contract_mismatch | bound_unacceptable | refused
Output, one line per input: OUTCOME CODE IDENTITY (CODE and IDENTITY are - when absent), or - for
reset, restart, and stop.

Identities are hashes of the abstract frames; the oracle stops with an error if two different
frames ever share one, so every run it completes is a run of the model under an injective digest.
-/
import NCP2
import SafetyOracle

open NCP2

def codeName : Code → String
  | .wrongProtocol => "wrong_protocol" | .notOpen => "not_open" | .alreadyOpen => "already_open"
  | .wrongSession => "wrong_session" | .seqStale => "seq_stale" | .seqGap => "seq_gap"
  | .seqConflict => "seq_conflict" | .ackMissing => "ack_missing" | .ackMismatch => "ack_mismatch"
  | .unknownOp => "unknown_op" | .bodyInvalid => "body_invalid" | .conflict => "conflict"
  | .contractMismatch => "contract_mismatch" | .boundUnacceptable => "bound_unacceptable"
  | .refused => "refused" | .sessionEnded => "session_ended" | .resultTooLarge => "result_too_large"
  | .ownerFailure => "owner_failure" | .sessionExpired => "session_expired" | .shutdown => "shutdown"

def outcomeName : Outcome → String
  | .ok => "ok" | .declined => "declined" | .rejected => "rejected" | .ended => "ended"

def digest (f : Frame) : Id := (hash f).toNat

/-- The harness's application: one operation, `step` (name 0). The body of an `open` request
encodes the application's verdict on it. -/
def harnessApp : App where
  known name := name == 0
  opening body := match body with
    | 0 => .accept 65536
    | 1 => .bodyInvalid
    | 2 => .contractMismatch
    | 3 => .boundUnacceptable
    | _ => .refused

def openCode : String → Option Nat
  | "accept" => some 0 | "body_invalid" => some 1 | "contract_mismatch" => some 2
  | "bound_unacceptable" => some 3 | "refused" => some 4 | _ => none

/-- The body records the BAD, FAIL, and BIG flags, so that requests that differ in them are
different frames with different identities, as in the harness. -/
def parseLine (line : String) : Option Input := do
  let parts := (line.splitOn " ").filter (· ≠ "")
  match parts with
  | ["stop"] => some .stop
  | ["req", seqS, opS, ackS, badS, failS, bigS, sessionS, protocolS, nonceS, openS] =>
    let seq ← seqS.toNat?
    let op ← match opS with
      | "open" => some Op.openSession | "close" => some Op.close | "ping" => some Op.ping
      | "step" => some (Op.call 0) | "unknown" => some (Op.call 1) | _ => none
    let ack ← if ackS == "-" then some none else (some ∘ some) <$> ackS.toNat? |>.join
    let session ← sessionS.toNat?
    let protocol ← protocolS.toNat?
    let nonce ← nonceS.toNat?
    let verdict ← openCode openS
    let bad := badS == "1" || badS == "2"
    let conflict := badS == "2"
    let fail := failS == "1"
    let big := bigS == "1"
    let body := if op = .openSession then verdict
      else (if bad then 2 else 0) + (if fail then 1 else 0) + (if big then 4 else 0)
        + (if conflict then 8 else 0)
    let request : Request := { protocol, session, seq, op, ack, body }
    let result := if fail then AppResult.error else if big then .tooLarge 0 else .result seq
    some (.req request { valid := !bad, conflict, result, nonce })
  | _ => none

def number : Option Nat → String
  | none => "-"
  | some n => toString n

def optionalNumber (s : String) : Option (Option Nat) :=
  if s == "-" then some none else some <$> s.toNat?

def parseOp : String → Option Op
  | "open" => some .openSession | "close" => some .close | "ping" => some .ping
  | "step" => some (.call 0) | "unknown" => some (.call 1) | _ => none

def parseBody (s : String) : Option Body := do
  match s.splitOn ":" with
  | ["empty"] => return .empty
  | ["detail"] => return .detail
  | ["opened", b, n] => return .opened (← b.toNat?) (← n.toNat?)
  | ["result", v] => return .result (← v.toNat?)
  | ["large", size, b] => return .tooLarge (← size.toNat?) (← b.toNat?)
  | ["json", size, limit] => return .jsonLimit (← size.toNat?) (← limit.toNat?)
  | _ => none

def parseReply (pending : Option Request) (s seq req out code body : String) :
    Option Response := do
  let id ← if req == "=" then pending.map (fun r => digest (.req r)) else req.toNat?
  let outcome ← match out with
    | "ok" => some Outcome.ok | "rejected" => some Outcome.rejected
    | "declined" => some Outcome.declined | "ended" => some Outcome.ended
    | _ => none
  let codes : List Code := [.wrongProtocol, .notOpen, .alreadyOpen, .wrongSession, .seqStale,
    .seqGap, .seqConflict, .ackMissing, .ackMismatch, .unknownOp, .bodyInvalid, .conflict,
    .contractMismatch, .boundUnacceptable, .refused, .sessionEnded, .resultTooLarge, .ownerFailure,
    .sessionExpired, .shutdown]
  let named ← if code == "-" then some none else some <$> codes.find? (codeName · == code)
  return ⟨← s.toNat?, ← seq.toNat?, id, outcome, named, ← parseBody body⟩

def parseClient (c : Client) : List String → Option ClientEvent
  | ["csend", op, body] => do return .send (← parseOp op) (← body.toNat?)
  | ["crecv", s, seq, req, out, code, body] => .receive <$> parseReply c.pending s seq req out code body
  | ["cnameless", code, s, k] => do
    let kind ← match code with
      | "shutdown" => some NoticeCode.shutdown | "bad_frame" => some NoticeCode.badFrame
      | "other" => some NoticeCode.other | _ => none
    return .nameless ⟨kind, ← optionalNumber s, ← optionalNumber k⟩
  | ["cnotice", version, s, k] => do
    return Worker.noticeEvent (← version.toNat?) ⟨.shutdown, ← optionalNumber s, ← optionalNumber k⟩
  | ["ctimeout"] => some .timeout
  | ["cinvalid"] => some .invalid
  | ["cclosed"] => some .closed
  | _ => none

def clientOutput (before after : Client) : String :=
  let event := if after.verdicts.length > before.verdicts.length then
      match after.verdicts.getLast?.map (·.verdict) with
      | some .ran => "ran" | some .notRun => "notRun"
      | some .unknown => "unknown" | some .rejected => "rejected" | none => "idle"
    else if after.pending.isSome && before.pending.isNone then "send"
    else if after.pending.isSome && after.sends > before.sends then "resend"
    else "idle"
  let pending := match after.pending with
    | none => "- - -"
    | some r => s!"{r.seq} {digest (.req r)} {after.sends}"
  s!"{event} {after.seq} {number after.ack} {after.opened.toNat} {after.ended.toNat} {pending}"

/-- Each group supplies both sides independently. '=' is an optional harness shorthand. -/
def parseTranscript (last : Option Id) : List String → Option (List Exchange)
  | [] => some []
  | proto :: session :: seq :: op :: ack :: body :: s :: n :: req :: out :: code :: value :: rest => do
    let a ← if ack == "=" then some last else optionalNumber ack
    let r : Request := ⟨← proto.toNat?, ← session.toNat?, ← seq.toNat?, ← parseOp op, a, ← body.toNat?⟩
    let p ← parseReply (some r) s n req out code value
    return ⟨r, p⟩ :: (← parseTranscript (some (digest (.resp p))) rest)
  | _ => none

def scanOutput (xs : List Exchange) : String :=
  match scan digest xs with
  | .fresh => "fresh"
  | .invalid => "invalid"
  | .last bound y => s!"last {bound} {digest (.resp y.response)}"

abbrev Seen := List (Id × Frame)

def remember (seen : Seen) (fs : List Frame) : IO Seen := do
  let mut seen := seen
  for f in fs do
    match seen.find? (·.1 == digest f) with
    | some (_, g) => if g != f then throw (IO.userError "digest collision")
    | none => seen := (digest f, f) :: seen
  return seen

def resetClient (lossy retries session : String) : Option Client := do
  let l ← match lossy with
    | "0" => some false | "1" => some true | _ => none
  return { session := ← session.toNat?, binding := ⟨l, ← retries.toNat?⟩ }

partial def loop (stdin stdout : IO.FS.Stream) (o : Owner) (seen : Seen) (c : Client) : IO Unit := do
  let line ← stdin.getLine
  if line.isEmpty then return
  let line := line.trimAsciiEnd.toString
  let parts := (line.splitOn " ").filter (· ≠ "")
  let bad := IO.userError s!"cannot parse: {line}"
  let mut owner := o
  let mut client := c
  let mut known := seen
  let mut output := "-"
  match parts with
  | [] => return ← loop stdin stdout o seen c
  | ["reset"] =>
    owner := {}
    client := { session := 1 }
    known := []
  | ["restart"] => owner := {}
  | ["creset", l, n] =>
    let some fresh := resetClient l n "1" | throw bad
    client := fresh
  | ["creset", l, n, s] =>
    let some fresh := resetClient l n s | throw bad
    client := fresh
  | "x" :: fields =>
    let some (result, fs) := SafetyOracle.run digest codeName fields | throw bad
    known ← remember seen fs
    output := result
  | "tscan" :: fields =>
    let some xs := parseTranscript none fields | throw bad
    known ← remember seen (frames xs)
    output := scanOutput xs
  | _ =>
    if let some event := parseClient c parts then
      client := clientStep digest c event
      let fs := match event with
        | .receive p => [Frame.resp p]
        | _ => []
      known ← remember seen (client.pending.toList.map Frame.req ++ fs)
      output := clientOutput c client
    else
      let some input := parseLine line | throw bad
      match input with
      | .stop => owner := apply digest harnessApp o .stop
      | .req r b =>
        let (next, p) := step digest harnessApp o r b
        owner := next
        known ← remember seen [.req r, .resp p]
        let ident := if p.outcome == .rejected then "-" else toString (digest (.resp p))
        let code := match p.code with | some code => codeName code | none => "-"
        output := s!"{outcomeName p.outcome} {code} {ident}"
  stdout.putStrLn output
  stdout.flush
  loop stdin stdout owner known client

def main : IO Unit := do
  loop (← IO.getStdin) (← IO.getStdout) {} [] { session := 1 }
