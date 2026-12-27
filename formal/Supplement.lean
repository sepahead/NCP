/-
Additional operational claims. The previous atomic model and its claims stay
unchanged. See COVERAGE.md for the input projections and assumptions.
-/
import NCP2.Worker
import NCP2.CheckpointProofs
import NCP2.RoundData
import NCP2.RoundsProofs
import NCP2.LedgerProofs
import NCP2.Options
import NCP2.ReceiptsProofs

namespace NCP2.Supplement

section
open Worker

/-- The only entry edge is validation of an existing reservation. Offers
made during validation or execution cannot take over the occupied lane. -/
def ReservationBeforeStart : Prop :=
  (∀ H bound s e r, (turn H bound s e).2 = .enter r ↔
    ∃ stop, s = .reserved r stop ∧ e = .checked .pass) ∧
  (∀ H bound k r, nextCall H k r →
    turn H bound (.idle k false) (.offer r) = (.reserved r false, .silent) ∧
    (∀ s q, turn H bound (.reserved r s) (.offer q) = (.reserved r s, .busy)) ∧
    (∀ s q, turn H bound (.running r s) (.offer q) = (.running r s, .busy))) ∧
  (∀ H bound a, Chain H [a] a → ∀ events r,
    .enter r ∈ trace H bound (.idle a false) events →
    ∃ xs k, Chain H (a :: xs) k ∧ nextCall H k r ∧
      ∀ b ys j, Chain H (b :: ys) j → a.response ≠ b.response →
        (∀ f ∈ frames (a :: xs), ∀ g ∈ frames (b :: ys), H f = H g → f = g) →
        ¬ nextCall H j r ∧ r ∉ (b :: ys).map Exchange.request)

/-- In every opening of every interleaving, exclude pairs of entries and
entry/negative verdict pairs for the same sequence in either order. -/
def InterleavedStarts : Prop :=
  ∀ H bound p i jobs,
    observe H bound p i jobs = trace H bound (p i) (localEvents i jobs) ∧
    (observe H bound p i jobs).Pairwise Compatible

def CommitOrRetire : Prop :=
  (∀ H bound r stop result,
    let p := afterStart H bound r result
    let lane := Lane.idle ⟨r, p⟩ stop
    turn H bound (.running r stop) (.finish result) = (lane, .emit ⟨r, p⟩) ∧
    turn H bound lane (.offer r) = (lane, .emit ⟨r, p⟩) ∧
    p.request = H (.req r) ∧ p.seq = r.seq ∧ p.session = r.session ∧
    verdictOf p = (match result with | .raised | .invalid => .unknown | _ => .ran)) ∧
  (∀ H bound r result,
    turn H bound (.running r false) .stop = (.running r true, .silent) ∧
    trace H bound (.running r false) [.stop, .finish result, .offer r] =
      [.silent, .emit ⟨r, afterStart H bound r result⟩,
        .emit ⟨r, afterStart H bound r result⟩]) ∧
  (∀ H bound s events, turn H bound s .abandon = (.retired, .silent) ∧
    trace H bound .retired events = List.replicate events.length .silent)

def AtomicCallAgreement : Prop :=
  ∀ H bound app k r, nextCall H k r → ∀ name, r.op = .call name → app.known name = true →
    ∀ log (result : Completion),
    let o : Owner := { session := some k.request.session, high := k.request.seq,
                       kept := some k, bound, log }
    step H app o r { valid := true, result := result.result } =
      admit o r (afterStart H bound r result)

def VersionAndLoss : Prop :=
  ∀ H (c : Client) r, c.pending = some r → ∀ protocol, protocol ≠ 2 → ∀ notice,
    let lost := { c with pending := none, ended := true,
                         verdicts := c.verdicts ++ [⟨r, .unknown, none⟩] }
    clientStep H c .closed = lost ∧
    clientStep H c (noticeEvent protocol notice) = (if c.binding.lossy then c else lost)

end

section
open Checkpoint Lockstep

def CheckpointProjection : Prop :=
  ∀ m actions, List.foldl (turn executable) (erase m) actions =
    erase (List.foldl (turn recorded) m actions)

def CheckpointCut : Prop :=
  (∀ tick state limit actions, Permitted ⟨initial tick state limit, .free⟩ actions →
    Sound (actions.foldl (turn recorded) ⟨initial tick state limit, .free⟩)) ∧
  (∀ w prev, Sound ⟨w, .active prev⟩ → ∀ i t p, w.saved[i]? = some p →
    let m : Machine World := ⟨w, .active prev⟩
    monitor recorded m = prev ∧ tryCheckpoint recorded m = none ∧
    ¬ Allowed m (.restart i true t) ∧
    (turn recorded m (.restart i false t)).core.clock.history ≠ p.known.history)

def RecoveryNegative : Prop :=
  ∀ before, Sound ⟨before, .free⟩ → ∀ actions,
    Permitted (turn recorded ⟨before, .free⟩ .checkpoint) actions →
    ∀ w, actions.foldl (turn recorded) (turn recorded ⟨before, .free⟩ .checkpoint) = ⟨w, .free⟩ →
    ∀ o term z, Lockstep.take w o term = some z → ∀ target id,
    judge before.clock target id z.clock = .notRun → z.starts = before.starts

end

section
open RoundData

def OrderedPayloads : Prop :=
  (∀ r actions ps, invoke (RoundData.run r actions) = some ps →
    let s := (RoundData.run r actions).core
    ps.map (fun p => (p.member, p.identity)) = Rounds.inputs s ∧
    (ps.map Packet.member).Sublist r.members ∧
    (ps.map Packet.member).Nodup ∧ s.waiting = [] ∧ Rounds.Paired s.bound ∧
    (∀ p ∈ ps, .submit p ∈ actions ∧ p.round = s.closed + 1)) ∧
  (∀ r actions p, let t := RoundData.run r actions
    p ∈ batch t ↔ t.slot p.member = some p)

def OpeningMembership : Prop :=
  (∀ s m current old, (m, current) ∈ (move s (.release old)).core.bound ↔
    (m, current) ∈ s.core.bound ∧ current ≠ old) ∧
  (∀ r as m p q, (RoundData.run r as).slot m = some p →
    (move (RoundData.run r as) (.submit q)).slot m = some p)

end

section
open Ledger

def OwnerOccurrences : Prop :=
  ∀ H events z, read H {} events = some z → consistent H z → ∀ r,
    (arrivals events).count r = ((answers events).map Exchange.request).count r

def AllOpeningsClosed : Prop :=
  ∀ H events z, read H {} events = some z → complete H z →
    z.rows ≠ [] ∧ (z.rows.map nonce).Nodup ∧
    (∀ x, x ∈ answers events ↔ Present z.rows x) ∧
    (∀ xs ∈ z.rows, ∃ k, Chain H xs k ∧ k.request.op = .close ∧ k.response.outcome = .ok)

end

section
open Options

def ReceiveBounds : Prop :=
  (∀ bounds, (∀ n ∈ bounds, n ≤ 67108864) →
    65536 ≤ ceiling bounds ∧ ceiling bounds ≤ 67108864 ∧ ∀ n ∈ bounds, n ≤ ceiling bounds) ∧
  (∀ service size decoded held,
    (receive service size decoded held ≠ .drop ↔
      decoded = true ∧ size ≤ service ∧ size ≤ held.getD 65536) ∧
    (receive service size decoded held = .held → held.isSome))

def LeaseWindow : Prop :=
  ∀ g s n d a b, (lease g s n d a b = .callback ↔
    s = g.session ∧ n = g.nonce ∧ d = g.durationMs ∧
    g.issuedNs ≤ a ∧ a < g.issuedNs + d * 1000000 ∧
    g.issuedNs ≤ b ∧ b < g.issuedNs + d * 1000000) ∧
    (live g s n d a → g.issuedNs + d * 1000000 ≤ b → lease g s n d a b = .unknown)

def QueueDiscipline : Prop :=
  (∀ slots budget events,
    let q := List.foldl (Options.apply slots budget) {} events
    (charged q).length ≤ slots ∧ ((charged q).map Ticket.bytes).sum ≤ budget) ∧
  (∀ slots budget token q, let next := Options.apply slots budget q (.cancel token)
    next.active = q.active ∧ next.waiting.Sublist q.waiting ∧
    ∀ t ∈ next.waiting, t.token ≠ token) ∧
  (∀ slots budget q events,
    let z := List.foldl (Options.apply slots budget) (Options.apply slots budget q (.release true)) events
    z.sealed ∧ charged z = [])

def RouteSelection : Prop :=
  ∀ p rs r, select p rs = some r →
    (∃ pre post, rs = pre ++ r :: post ∧ ∀ skipped ∈ pre, eligible p skipped = false) ∧
    r.offered ∧ r.available ∧ 65536 ≤ p.bound ∧ p.bound ≤ r.capacity ∧
    r.capacity ≤ 67108864 ∧ p.label ≠ some "" ∧ r.label = p.label ∧
    (match r.transport with
     | .zenoh => r.protection = .mutualTlsAcl
     | .tls => r.protection = .mutualTls
     | _ => p.sameHost = true ∧ r.protection = .privateLocal)

open Waves

def WaveBarrier : Prop :=
  (∀ ok (plan : Plan) next n, plan.flatten.Nodup → (tick plan ok next n).2.Nodup) ∧
  (∀ ok pre (wave : List Nat) post i n, i ∈ wave → ok i = false →
    let plan := pre ++ wave :: post
    let result := tick plan ok (some n) n
    result.2 = dispatched ok (pre ++ [wave]) ∧ result.1 = none ∧
    ∀ later outcomes, tick plan outcomes result.1 later = (none, [])) ∧
  (∀ ok (kernels worlds : Plan) i, ok i = false → i ∈ kernels.flatten →
    dispatched ok (kernels ++ worlds) = dispatched ok kernels) ∧
  (∀ ok plan next n, (next ≠ some n → tick plan ok next n = (next, [])) ∧
    ((tick plan ok (some n) n).1 = some (n + 1) ↔ ∀ i ∈ plan.flatten, ok i = true))

def OrderedContributions : Prop :=
  (∀ edges lookup w, let data := inputs edges lookup w
    (data.map Prod.fst).Sublist edges ∧
    ∀ e v, (e, v) ∈ data ↔ e ∈ edges ∧ e.world = w ∧ v = lookup e.source) ∧
  (∀ n duration lag, lag < duration →
    (window n duration lag).2 = (window (n + 1) duration lag).1 ∧
    (window (n + 1) duration lag).1 < (window (n + 1) duration lag).2)

end

section
open Receipts

/-- Opt-in application contract, after grant and schema checks. The pin
comes from the launcher. It is not a client assertion. -/
def ReceiptEvidence : Prop :=
  (∀ k b s h pin prior (p : RoundData.Packet) showResult, pin ≠ p.member →
    turn k b s (.submit pin p) = s ∧ lookup s h pin prior (key p) showResult = .refused) ∧
  (∀ s h pin prior t showResult,
    (lookup s h pin prior t showResult = .pending ↔
      pin = t.member ∧ prior = h ∧ s.front.phase ≠ .stopped ∧
      (s.front.table.slot t.member).map key = some t) ∧
    (lookup s h pin prior t showResult = .unknown ↔
      pin = t.member ∧ (prior ≠ h ∨
        (inFlight s.front t = false ∧ ∀ row ∈ s.saved.flatten, row.ticket ≠ t)))) ∧
  (∀ k b r (events : List Action) h pin prior t showResult held data,
    lookup (events.foldl (turn k b) (empty r)) h pin prior t showResult = .committed held data →
    pin = t.member ∧ prior = h ∧
    ∃ pre post out ps p, events = pre ++ .success out :: post ∧
      (pre.foldl advance (empty r).front).phase = .applying ∧
      RoundData.invoke (pre.foldl advance (empty r).front).table = some ps ∧ p ∈ ps ∧ key p = t ∧
      (held = true ↔ 0 < (out p.member).length ∧ (out p.member).length ≤ b) ∧
      data = (if showResult && held then some (out p.member) else none))

def ReceiptRetention : Prop :=
  (∀ k b r (events : List Action),
    let s := events.foldl (turn k b) (empty r)
    s.saved = (publications b (empty r).front events).take k ∧ s.saved.length ≤ k) ∧
  (∀ k b r (events : List Action),
    let rows := (events.foldl (turn k b) (empty r)).saved.flatten
    rows.length ≤ k * r.members.length ∧
      (rows.map byteCount).sum ≤ k * r.members.length * b) ∧
  (∀ k b s o h pin prior t showResult,
    turn k b s .query = s ∧ (turn k b s (.release o)).saved = s.saved ∧
    (∀ held data, lookup s h pin prior t showResult = .committed held data →
      lookup (turn k b s (.release o)) h pin prior t showResult = .committed held data) ∧
    (turn k b s .failed).saved = s.saved ∧ inFlight (turn k b s .failed).front t = false)

end
end NCP2.Supplement
