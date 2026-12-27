/- Bounded command adapters for the operational models. No SDK verdicts are
used as inputs. All hash-bearing exchanges are returned to the collision
check in Oracle.lean. See ORACLE.md for the abstractions. -/
import NCP2.Worker
import NCP2.Checkpoint
import NCP2.RoundData
import NCP2.Ledger
import NCP2.Options
import NCP2.Receipts

namespace NCP2.SafetyOracle

private def verdict : Verdict → String
  | .ran => "yes" | .notRun => "no" | .unknown => "unknown" | .rejected => "rejected"

private def bit : String → Option Bool
  | "0" => some false | "1" => some true | _ => none

private def numbers (xs : List Nat) := String.intercalate "," (xs.map toString)

private def root (H : Frame → Id) (nonce : Nat) : Exchange :=
  let r : Request := ⟨2, 1, 0, .openSession, none, 0⟩
  ⟨r, reply H r .ok none (.opened 65536 nonce)⟩

private def worker (H : Frame → Id) (code : Code → String) (tokens : List String) :
    Option (String × List Frame) := do
  let k := root H 1
  let r : Request := ⟨2, 1, 1, .call 0, some (H (.resp k.response)), 8⟩
  let events ← tokens.mapM (fun token => (match token with
    | "offer" => some (.offer r) | "pass" => some (.checked .pass)
    | "decline" => some (.checked .decline) | "fault" => some (.checked .fault)
    | "ok" => some (.finish (.value 8)) | "large" => some (.finish (.tooLarge 70000))
    | "error" => some (.finish .raised) | "invalid" => some (.finish .invalid)
    | "stop" => some .stop | "abandon" => some .abandon | _ => none : Option Worker.Event))
  let effects := Worker.trace H 65536 (.idle k false) events
  let observed := effects.map fun
    | .silent => "-" | .enter _ => "start" | .other => "other" | .busy => "busy"
    | .emit x => verdict (verdictOf x.response) ++ ":" ++ ((x.response.code.map code).getD "ok")
  let pairs := effects.filterMap (fun | .emit x => some x | _ => none)
  return (String.intercalate " " observed, .req r :: frames (k :: pairs))

private def book (H : Frame → Id) (tokens : List String) : Option (String × List Frame) := do
  let mut es : List Ledger.Event := []
  let mut pairs : List Exchange := []
  for token in tokens do
    let [kind, n] := token.splitOn ":" | none
    let k := root H (← n.toNat?)
    let r : Request := ⟨2, 1, 1, .close, some (H (.resp k.response)), 0⟩
    let x : Exchange ← match kind with
      | "open" | "pending" => some k
      | "close" => some ⟨r, reply H r .ok none .empty⟩
      | _ => none
    es := .received x.request :: es
    if kind != "pending" then es := .sent x :: es
    pairs := x :: k :: pairs
  let result := match Ledger.read H {} es.reverse with
    | none => "0 0"
    | some b => s!"{(Ledger.consistent H b).toNat} {(Ledger.complete H b).toNat}"
  return (result, frames pairs)

private def recovery (complete failed retain : Bool) : String := Id.run do
  let writer : Lockstep.Opening := ⟨0, false⟩
  let move := Checkpoint.turn Checkpoint.recorded
  let trySave := Checkpoint.tryCheckpoint Checkpoint.recorded
  let checking := ([.openSession false, .take writer 0, .checkpoint,
    .reserve writer ⟨1, none, 7⟩] : List Checkpoint.Action).foldl move
      ⟨Lockstep.initial 0 none none, .free⟩
  let active := move checking .enter
  let settled := move active (.finish (if failed then none else some 42))
  let selected := if complete then move settled .checkpoint else settled
  let restored := ([.restart 0 retain false, .openSession false, .take ⟨1, false⟩ 0] :
    List Checkpoint.Action).foldl move selected
  let clock := Checkpoint.monitor Checkpoint.recorded active
  let judged := Lockstep.judge clock 1 (some 7) restored.core.clock
  return s!"{(trySave checking).isSome.toNat} {(trySave active).isSome.toNat} {clock.tick} " ++
    s!"{settled.core.clock.tick} {verdict judged}"

private def rounds (tokens : List String) : Option String := do
  let mut es : List RoundData.Action := []
  for token in tokens do
    let [name, byte] := token.splitOn ":" | none
    let m ← name.toNat?
    let b ← byte.toNat?
    guard (b < 256)
    let p : RoundData.Packet := ⟨m, m, 1, m, 0, [[b.toUInt8], []]⟩
    es := .add p :: .submit p :: es
  let t := RoundData.run ⟨[1, 2, 3], by decide, by decide⟩ es.reverse
  let some ps := RoundData.invoke t | return "waiting"
  return String.intercalate " " (ps.map fun p =>
    s!"{p.member}:{numbers (p.attachments.flatten.map UInt8.toNat)}:{p.attachments.length}")

private def gateName : Options.Gate → String
  | .callback => "callback" | .decline => "decline" | .unknown => "unknown"

private def queue (slots budget : Nat) (tokens : List String) : Option String := do
  let mut q : Options.Queue := {}
  let mut out := []
  for token in tokens do
    let change : Options.Change ← match token.splitOn ":" with
      | ["submit", n] => Options.Change.submit <$> n.toNat?
      | ["cancel", i] => Options.Change.cancel <$> i.toNat?
      | ["dispatch"] => some .dispatch | ["seal"] => some .seal
      | ["terminal"] => some (.release true) | ["release"] => some (.release false)
      | _ => none
    q := Options.apply slots budget q change
    let charged := Options.charged q
    out := s!"{charged.length}:{(charged.map Options.Ticket.bytes).sum}" :: out
  return String.intercalate " " out.reverse

private def route (same : Bool) (bound : Nat) (label : String) (tokens : List String) : Option String := do
  let tag := fun s => if s == "-" then none else some s
  let mut choices : List Options.Route := []
  for token in tokens do
    let [name, offer, avail, size, mode, credential] := token.splitOn ":" | none
    let kind ← ([.iceoryx, .pipe, .unix, .loopback, .tls, .zenoh] : List Options.Transport)[← name.toNat?]?
    let protection ← ([.privateLocal, .mutualTls, .mutualTlsAcl] : List Options.Protection)[← mode.toNat?]?
    choices := ⟨kind, ← bit offer, ← bit avail, ← size.toNat?, protection, tag credential⟩ :: choices
  let routes := choices.reverse
  let some found := Options.select ⟨same, bound, tag label⟩ routes | return "-"
  return toString (routes.idxOf found)

private def waves (failed : Nat) (tokens : List String) : Option String := do
  let plan ← tokens.mapM (fun s => (s.splitOn ",").mapM String.toNat?)
  let result := Options.Waves.tick plan (fun n => n != failed) (some 1) 1
  return s!"{result.1.getD 0} {numbers result.2}"

section
open Receipts

private def status : Status → String
  | .unknown => "unknown" | .refused => "refused" | .pending => "pending" | .committed .. => "committed"

/-- The two-direction protocol fixture. Bytes here project a whole result to
one nonempty retained value. The live clients check the actual typed values. -/
private def receipts : String :=
  let p : RoundData.Packet := ⟨1, 7, 1, 101, 7, []⟩
  let q : RoundData.Packet := ⟨1, 8, 2, 102, 11, []⟩
  let f : RoundData.Packet := ⟨1, 8, 3, 103, 13, []⟩
  let step := turn 1 131072
  let begin := fun s x => ([.submit 1 x, .add x, .beginBatch] : List Action).foldl step s
  let start := empty ⟨[1], by decide, by decide⟩
  let active := begin start p
  let done := step (step active (.success (fun _ => [8]))) (.release 7)
  let next := step (begin done q) (.success (fun _ => [12]))
  let failed := step (begin next f) .failed
  let read := fun s t => status (lookup s 1 1 1 t false)
  let absent : Key := ⟨1, 1, 0⟩
  let retained := lookup done 1 1 1 (key p) true == .committed true (some [8])
  String.intercalate " " [read start absent, read active (key p), read done (key p), read done absent,
    read next (key p), read failed (key f), read failed (key q), status (lookup start 2 1 1 (key q) false),
    toString retained]

end

def run (H : Frame → Id) (code : Code → String) : List String → Option (String × List Frame)
  | ["receipts"] => some (receipts, [])
  | "worker" :: tokens => worker H code tokens
  | "book" :: tokens => book H tokens
  | ["recovery", cut, failed, keep] => do return (recovery (← bit cut) (← bit failed) (← bit keep), [])
  | "rounds" :: tokens => do return (← rounds tokens, [])
  | ["lease", issue, ms, a, b] => do
    let g : Options.Grant := ⟨1, 2, ← ms.toNat?, ← issue.toNat?⟩
    return (gateName (Options.lease g 1 2 g.durationMs (← a.toNat?) (← b.toNat?)), [])
  | "queue" :: count :: budget :: tokens => do
    return (← queue (← count.toNat?) (← budget.toNat?) tokens, [])
  | "route" :: same :: bound :: label :: tokens => do
    return (← route (← bit same) (← bound.toNat?) label tokens, [])
  | "waves" :: failed :: tokens => do return (← waves (← failed.toNat?) tokens, [])
  | _ => none

end NCP2.SafetyOracle
