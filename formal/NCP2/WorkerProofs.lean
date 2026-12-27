import NCP2.Worker
import NCP2.Owner

namespace NCP2.Worker

variable (H : Frame → Id) (bound : Nat)

/-- A reservation made before a stop may still enter. A stop in an idle
state excludes all future entries. -/
private def Blocked (n : Nat) : Lane → Prop
  | .idle k stop => n ≤ k.request.seq ∨ stop
  | .reserved r _ => n < r.seq
  | .running r _ => n ≤ r.seq
  | .retired => True

/-- A replay can still deny the last request, but not after entry. -/
private def Past (n : Nat) : Lane → Prop
  | .idle k _ => n ≤ k.request.seq ∧ (k.request.seq = n → verdictOf k.response ≠ .notRun)
  | .reserved r _ => n < r.seq
  | .running r _ => n ≤ r.seq
  | .retired => True

private theorem postVerdict (r : Request) (result : Completion) :
    verdictOf (afterStart H bound r result) ≠ .notRun := by
  cases result <;> simp [afterStart, reply, verdictOf]

private theorem progress (s : Lane) (e : Event) (n : Nat) :
    let (t, out) := turn H bound s e
    (Blocked n s → ¬ Starts n out ∧ Blocked n t) ∧
    (Past n s → ¬ Denies n out ∧ Past n t) ∧
    (Starts n out → Blocked n t ∧ Past n t) ∧
    (Denies n out → Blocked n t) := by
  cases s <;> cases e <;> simp [turn, Blocked, Past, Starts, Denies, commit]
  · rename_i k stop r
    by_cases eq : r = k.request
    · simp [eq]; grind
    by_cases legal : nextCall H k r
    · have seq := legal.2.2.1
      cases stop <;> simp [eq, legal, reply, verdictOf] <;> grind
    · simp [eq, legal]; exact fun a b => ⟨a, b⟩
  · rename_i what
    cases what <;> simp [reply, verdictOf] <;> omega
  · simp [postVerdict]; omega

private theorem future (s : Lane) (events : List Event) (n : Nat) :
    ∀ v ∈ trace H bound s events,
      (Blocked n s → ¬ Starts n v) ∧ (Past n s → ¬ Denies n v) := by
  induction events generalizing s with
  | nil => simp [trace]
  | cons e rest ih =>
    intro v member
    obtain ⟨a, b, _⟩ := progress H bound s e n
    rcases List.mem_cons.mp member with rfl | later
    · exact ⟨fun h => (a h).1, fun h => (b h).1⟩
    · obtain ⟨x, y⟩ := ih _ v later
      exact ⟨fun h => x (a h).2, fun h => y (b h).2⟩

theorem traceSafety (s : Lane) (events : List Event) :
    (trace H bound s events).Pairwise Compatible := by
  induction events generalizing s with
  | nil => exact .nil
  | cons e rest ih =>
    refine .cons ?_ (ih _)
    intro v member n
    obtain ⟨_, _, start, denial⟩ := progress H bound s e n
    obtain ⟨x, y⟩ := future H bound _ rest n v member
    exact ⟨fun h => ⟨x (start h).1, y (start h).2⟩, fun h => x (denial h)⟩

theorem isolate (p : Pool) (i : Nat) (jobs : List Job) :
    observe H bound p i jobs = trace H bound (p i) (localEvents i jobs) := by
  induction jobs generalizing p with
  | nil => rfl
  | cons job rest ih =>
    by_cases h : job.1 = i
    · simp [observe, ih, localEvents, dispatch, h, trace]
    · simp [observe, ih, localEvents, dispatch, h, Ne.symm h]

theorem interleavedSafety (p : Pool) (i : Nat) (jobs : List Job) :
    (observe H bound p i jobs).Pairwise Compatible := by
  rw [isolate]
  exact traceSafety ..

/-- Entry is not a prediction from the final reply. Only the successful
validation of an actual reservation crosses this boundary. -/
theorem entrySource (s : Lane) (e : Event) (r : Request) :
    (turn H bound s e).2 = .enter r ↔
      ∃ stop, s = .reserved r stop ∧ e = .checked .pass := by
  cases s <;> cases e <;> simp [turn, commit]
  · grind
  · rename_i what
    cases what <;> simp

/-- An existential chain is proof information. The lane itself contains only
its current phase and the one retained or reserved pair or request. -/
private def Backed (root : Exchange) : Lane → Prop
  | .idle k _ => ∃ xs, Chain H (root :: xs) k
  | .reserved r _ | .running r _ => ∃ xs k, Chain H (root :: xs) k ∧ nextCall H k r
  | .retired => True

private theorem extend (root : Exchange) (r : Request) (stop : Bool) (p : Response)
    (before : Backed H root (.reserved r stop)) (named : p.request = H (.req r)) :
    Backed H root (commit r p stop).1 := by
  obtain ⟨xs, k, chain, _, _, seq, ack, live, call⟩ := before
  refine ⟨xs ++ [Exchange.mk r p], Chain.extend (root :: xs) k ⟨r, p⟩ chain
    (seq.trans chain.last_seq) ack named ?_ live⟩
  intro opening
  change r.op = .openSession at opening
  simp [opening] at call

private theorem preserve (root : Exchange) (s : Lane) (e : Event) (before : Backed H root s) :
    Backed H root (turn H bound s e).1 := by
  cases s <;> cases e <;> first | exact before | exact True.intro | skip
  · rename_i k stop r
    by_cases eq : r = k.request
    · simpa only [turn, eq, ↓reduceIte] using before
    by_cases legal : nextCall H k r
    · cases stop with
      | false =>
        obtain ⟨xs, chain⟩ := before
        simp only [turn, eq, legal, Bool.false_eq_true, ↓reduceIte]
        exact ⟨xs, k, chain, legal⟩
      | true => simpa only [turn, eq, legal, ↓reduceIte] using before
    · simpa only [turn, eq, legal, ↓reduceIte] using before
  · rename_i r stop what
    cases what with
    | pass => exact before
    | decline => exact extend H root r stop (reply H r .declined (some .bodyInvalid) .detail) before rfl
    | fault => exact extend H root r stop (reply H r .ended (some .ownerFailure) .empty) before rfl
  · rename_i r stop result
    exact extend H root r stop (afterStart H bound r result) before (by cases result <;> rfl)

private theorem entryChain (root : Exchange) (r : Request) (s : Lane) (es : List Event)
    (initial : Backed H root s) (entry : .enter r ∈ trace H bound s es) :
    ∃ xs k, Chain H (root :: xs) k ∧ nextCall H k r := by
  induction es generalizing s with
  | nil => cases entry
  | cons e es ih =>
    rcases List.mem_cons.mp entry with now | later
    · obtain ⟨stop, rfl, _⟩ := (entrySource H bound s e r).mp now.symm
      exact initial
    · exact ih _ (preserve H bound root s e initial) later

/-- An actual entry has a predecessor chain even if the call never commits.
Under A3 on the two prefixes, a different root cannot reserve the same call,
or already contain it. No response to the in-flight call is assumed. -/
theorem rooted (a : Exchange) (opened : Chain H [a] a) (events : List Event) (r : Request)
    (entry : .enter r ∈ trace H bound (.idle a false) events) :
    ∃ xs k, Chain H (a :: xs) k ∧ nextCall H k r ∧
      ∀ b ys j, Chain H (b :: ys) j → a.response ≠ b.response →
        (∀ f ∈ frames (a :: xs), ∀ g ∈ frames (b :: ys), H f = H g → f = g) →
        ¬ nextCall H j r ∧ r ∉ (b :: ys).map Exchange.request := by
  obtain ⟨xs, k, chain, legal⟩ := entryChain H bound a r (.idle a false) events ⟨[], opened⟩ entry
  refine ⟨xs, k, chain, legal, ?_⟩
  intro b ys j other distinct injective
  have ack := legal.2.2.2.1
  refine ⟨?_, Chain.ack_disjoint chain other injective distinct chain.last_mem ack⟩
  intro again
  have eq := chain.unique other injective (Option.some.inj (ack.symm.trans again.2.2.2.1))
  exact distinct (congrArg Exchange.response (List.cons.inj eq).1)

theorem reservation (k : Exchange) (r : Request) (legal : nextCall H k r) :
    turn H bound (.idle k false) (.offer r) = (.reserved r false, .silent) ∧
    (∀ s q, turn H bound (.reserved r s) (.offer q) = (.reserved r s, .busy)) ∧
    (∀ s q, turn H bound (.running r s) (.offer q) = (.running r s, .busy)) := by
  have diff : r ≠ k.request := by
    intro eq
    have seq := legal.2.2.1
    rw [eq] at seq
    omega
  simp [turn, diff, legal]

theorem retained (r : Request) (stop : Bool) (result : Completion) :
    let p := afterStart H bound r result
    let lane := Lane.idle ⟨r, p⟩ stop
    turn H bound (.running r stop) (.finish result) = (lane, .emit ⟨r, p⟩) ∧
    turn H bound lane (.offer r) = (lane, .emit ⟨r, p⟩) ∧
    p.request = H (.req r) ∧ p.seq = r.seq ∧ p.session = r.session ∧
    verdictOf p = (match result with | .raised | .invalid => .unknown | _ => .ran) := by
  cases result <;> simp [turn, commit, afterStart, verdictOf, reply]

theorem latched (r : Request) (result : Completion) :
    turn H bound (.running r false) .stop = (.running r true, .silent) ∧
    trace H bound (.running r false) [.stop, .finish result, .offer r] =
      [.silent, .emit ⟨r, afterStart H bound r result⟩,
        .emit ⟨r, afterStart H bound r result⟩] := by
  simp [turn, trace, commit]

theorem abandoned (s : Lane) (events : List Event) :
    turn H bound s .abandon = (.retired, .silent) ∧
    trace H bound .retired events = List.replicate events.length .silent := by
  constructor
  · cases s <;> rfl
  induction events with
  | nil => rfl
  | cons e rest ih => simp [trace, turn, ih, List.replicate_succ]

/-- Bridge to the original atomic owner on the positive application branch.
The prior visible fields are those of the kept pair. No condition on the log. -/
theorem atomicCommit (app : App) (k : Exchange) (r : Request) (legal : nextCall H k r)
    (name : Nat) (op : r.op = .call name) (known : app.known name = true)
    (log : List Exchange) (result : Completion) :
    let o : Owner := { session := some k.request.session, high := k.request.seq,
                       kept := some k, bound, log }
    step H app o r { valid := true, result := result.result } =
      admit o r (afterStart H bound r result) := by
  obtain ⟨protocol, session, seq, ack, _, _⟩ := legal
  cases result <;> simp [step, checkThenAdmit, answer, protocol, session, seq, ack, op,
    known, Completion.result, afterStart, Nat.not_succ_le_self]

theorem clientLoss (c : Client) (r : Request) (pending : c.pending = some r)
    (protocol : Nat) (wrong : protocol ≠ 2) (notice : Notice) :
    let lost := { c with pending := none, ended := true,
                         verdicts := c.verdicts ++ [⟨r, .unknown, none⟩] }
    clientStep H c .closed = lost ∧
    clientStep H c (noticeEvent protocol notice) = (if c.binding.lossy then c else lost) := by
  simp [clientStep, noticeEvent, pending, wrong]

end NCP2.Worker
