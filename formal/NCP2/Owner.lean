/-
Safety of the NCP 2 owner for every sequence of inputs (spec 7.7, properties 1, 2, 3, and 8).

The theorems quantify over every request and every behavior of the application, so they hold for
any client, any network, and any fault that delivers frames to the owner, in any number of steps.
-/
import NCP2.Chain

namespace NCP2

variable (H : Frame → Id) (app : App)

/-- A response that the owner keeps: every response to an admitted request. Rejections, and the
two endings that admit nothing (`session_expired` and `shutdown`), are not kept. -/
def Keepable (p : Response) : Prop :=
  p.outcome ≠ .rejected ∧ p.code ≠ some .sessionExpired ∧ p.code ≠ some .shutdown

instance (p : Response) : Decidable (Keepable p) := by unfold Keepable; infer_instance

/-- The owner invariant. Before `open`, nothing happened. After it, the log is a hash chain whose
last exchange is the kept one, `high` is its sequence number, `ended` says whether it ended the
session, and every admitted request belongs to the session and to protocol 2 and got a keepable
response. -/
def Inv (o : Owner) : Prop :=
  (o.session = none ∧ o.log = [] ∧ o.kept = none ∧ o.ended = false) ∨
  (∃ s y, o.session = some s ∧ Chain H o.log y ∧ o.kept = some y ∧ o.high = y.request.seq ∧
    o.ended = decide (Ends y) ∧
    ∀ x ∈ o.log, x.request.session = s ∧ x.request.protocol = 2 ∧ Keepable x.response)

variable {H app}

theorem inv_init : Inv H ({} : Owner) :=
  Or.inl ⟨rfl, rfl, rfl, rfl⟩

theorem Chain.last_seq {xs : List Exchange} {y : Exchange} (hc : Chain H xs y) :
    y.request.seq + 1 = xs.length := by
  cases hc with
  | start _ _ _ hseq _ => simp [hseq]
  | extend xs y x _ hseq _ _ _ _ => simp [hseq]

theorem Chain.last_mem {xs : List Exchange} {y : Exchange} (hc : Chain H xs y) : y ∈ xs := by
  cases hc <;> simp

theorem answer_fields (bound : Nat) (r : Request) (b : Behavior) :
    (answer H app bound r b).request = H (.req r) ∧ Keepable (answer H app bound r b) := by
  cases operation : r.op with
  | openSession | ping | close => simp [answer, operation, reply, Keepable]
  | call name =>
    simp only [answer, operation]
    split
    next unknown => simp [reply, Keepable]
    next known =>
      split
      next declined =>
        cases b.conflict <;> simp [reply, Keepable]
      next valid =>
        cases b.result with
        | result _ | error | checkFailure | invalidResult | jsonTooLarge _ | tooLarge _ =>
          simp [reply, Keepable]

theorem answer_request (bound : Nat) (r : Request) (b : Behavior) :
    (answer H app bound r b).request = H (.req r) :=
  (answer_fields bound r b).1

theorem answer_keepable (bound : Nat) (r : Request) (b : Behavior) :
    Keepable (answer H app bound r b) :=
  (answer_fields bound r b).2

/-- Classify the actual pair returned by step. Only opening and admission
change the owner. A replay refers to the current kept pair. -/
inductive OwnerEffect (H : Frame → Id) (app : App) (o : Owner) (r : Request) (b : Behavior) :
    Owner × Response → Prop where
  | rejected (code : Code) (ordinary : code ≠ .shutdown) :
      OwnerEffect H app o r b (o, reject H r code)
  | expired : OwnerEffect H app o r b (o, reply H r .ended (some .sessionExpired) .empty)
  | replay (last : Exchange) (kept : o.kept = some last) :
      OwnerEffect H app o r b (o, last.response)
  | shutdown (last : Exchange) (kept : o.kept = some last) (stopped : o.stopped = true)
      (nextSeq : r.seq = o.high + 1) (ack : r.ack = some (H (.resp last.response))) :
      OwnerEffect H app o r b (o, reply H r .ended (some .shutdown) .empty)
  | opened (bound : Nat) (fresh : o.session = none) (running : o.stopped = false)
      (protocol : r.protocol = 2) (operation : r.op = .openSession) (zero : r.seq = 0)
      (ack : r.ack = none) :
      OwnerEffect H app o r b
        (let p := reply H r .ok none (.opened bound b.nonce)
         ({ o with session := some r.session, bound, high := 0, kept := some ⟨r, p⟩,
                   ended := false, log := [⟨r, p⟩] }, p))
  | admitted (last : Exchange) (kept : o.kept = some last) (session : o.session = some r.session)
      (running : o.stopped = false) (live : o.ended = false) (protocol : r.protocol = 2)
      (nextSeq : r.seq = o.high + 1) (ack : r.ack = some (H (.resp last.response)))
      (operation : r.op ≠ .openSession) :
      OwnerEffect H app o r b (admit o r (answer H app o.bound r b))

theorem open_effect {o : Owner} {r : Request} (b : Behavior) (fresh : o.session = none)
    (protocol : r.protocol = 2) : OwnerEffect H app o r b (openStep H app o r b) := by
  unfold openStep
  split
  next zero =>
    split
    next opening =>
      split
      next hasAck => exact .rejected _ (by decide)
      next noAck =>
        cases app.opening r.body with
        | accept bound =>
          dsimp only
          split
          next stopped => exact .rejected _ (by decide)
          next running =>
            exact .opened bound fresh (by simpa using running) protocol opening zero
              (by simpa using noAck)
        | bodyInvalid | contractMismatch | boundUnacceptable | refused =>
          exact .rejected _ (by decide)
    next notOpen => exact .rejected _ (by decide)
  next positive => exact .expired

theorem check_effect {o : Owner} {r : Request} (b : Behavior) (session : o.session = some r.session)
    (protocol : r.protocol = 2) :
    OwnerEffect H app o r b
      (checkThenAdmit H app o (o.kept.map fun last => H (.resp last.response)) r b) := by
  unfold checkThenAdmit
  split
  next stale => exact .rejected _ (by decide)
  next newer =>
    split
    next gap => exact .rejected _ (by decide)
    next noGap =>
      have nextSeq : r.seq = o.high + 1 := by omega
      split
      next ended => exact .rejected _ (by decide)
      next live =>
        cases ack : r.ack with
        | none => exact .rejected _ (by decide)
        | some identity =>
          dsimp only
          split
          next mismatch => exact .rejected _ (by decide)
          next matched =>
            obtain ⟨last, kept, named⟩ := Option.map_eq_some_iff.mp (Decidable.of_not_not matched)
            have link : r.ack = some (H (.resp last.response)) := by rw [ack, named]
            split
            next alreadyOpen => exact .rejected _ (by decide)
            next operation =>
              split
              next stopped => exact .shutdown last kept stopped nextSeq link
              next running =>
                exact .admitted last kept session (by simpa using running) (by simpa using live)
                  protocol nextSeq link operation

theorem step_effect (H : Frame → Id) (app : App) (o : Owner) (r : Request) (b : Behavior) :
    OwnerEffect H app o r b (step H app o r b) := by
  unfold step
  split
  next foreign => exact .rejected _ (by decide)
  next localProtocol =>
    have protocol : r.protocol = 2 := Decidable.of_not_not localProtocol
    cases session : o.session with
    | none => exact open_effect b session protocol
    | some number =>
      dsimp only
      split
      next wrongSession => exact .rejected _ (by decide)
      next sameSession =>
        have current : o.session = some r.session := by rw [Decidable.of_not_not sameSession, session]
        have checked := check_effect (H := H) (app := app) b current protocol
        cases kept : o.kept with
        | none => rw [kept] at checked; exact checked
        | some last =>
          dsimp only
          split
          next sameSeq =>
            split
            next sameIdentity => exact .replay last kept
            next conflict => exact .rejected _ (by decide)
          next differentSeq => rw [kept] at checked; exact checked

theorem kept_facts {o : Owner} {last : Exchange} (valid : Inv H o) (kept : o.kept = some last) :
    Chain H o.log last ∧ o.high = last.request.seq ∧ Keepable last.response := by
  rcases valid with ⟨_, _, empty, _⟩ | ⟨_, previous, _, chain, current, high, _, entries⟩
  · rw [empty] at kept
    contradiction
  rw [current] at kept
  cases kept
  obtain ⟨_, _, keepable⟩ := entries _ chain.last_mem
  exact ⟨chain, high, keepable⟩

/-- Stopping changes only the `stopped` flag, so it keeps the invariant. -/
theorem inv_stop {o : Owner} (hinv : Inv H o) : Inv H { o with stopped := true } := by
  rcases hinv with ⟨hn, hl, hk⟩ | ⟨s, y, hs, hc, hk, hh, he, hl⟩
  · exact Or.inl ⟨hn, hl, hk⟩
  · exact Or.inr ⟨s, y, hs, hc, hk, hh, he, hl⟩

/-- The admitted step keeps the invariant. -/
theorem inv_admit {o : Owner} {s : Nat} {y : Exchange} {r : Request} {b : Behavior}
    (hs : o.session = some s) (hc : Chain H o.log y)
    (hh : o.high = y.request.seq) (he : o.ended = decide (Ends y))
    (hl : ∀ x ∈ o.log, x.request.session = s ∧ x.request.protocol = 2 ∧ Keepable x.response)
    (hseq : r.seq = o.high + 1) (h_ack : r.ack = some (H (.resp y.response)))
    (hop : r.op ≠ .openSession) (hlive : o.ended = false)
    (hsess : r.session = s) (hprot : r.protocol = 2) :
    Inv H (admit o r (answer H app o.bound r b)).1 := by
  refine Or.inr ⟨s, ⟨r, answer H app o.bound r b⟩, hs, ?_, rfl, rfl, rfl, ?_⟩
  · refine Chain.extend _ y _ hc ?_ h_ack (answer_request _ _ _) hop ?_
    · have := hc.last_seq; show r.seq = o.log.length; omega
    · rw [he] at hlive; simpa using hlive
  · intro x hx
    simp only [admit, List.mem_append, List.mem_singleton] at hx
    rcases hx with hx | rfl
    · exact hl x hx
    · exact ⟨hsess, hprot, answer_keepable _ _ _⟩

/-- Every step keeps the invariant. -/
theorem inv_step {o : Owner} (hinv : Inv H o) (r : Request) (b : Behavior) :
    Inv H (step H app o r b).1 := by
  have effect := step_effect H app o r b
  generalize step H app o r b = result at *
  cases effect with
  | rejected | expired | replay | shutdown => exact hinv
  | opened bound _ _ protocol opening zero ack =>
    refine Or.inr ⟨r.session, _, rfl, ?_, rfl, ?_, ?_, ?_⟩
    · exact Chain.start _ opening ack zero rfl
    · exact zero.symm
    · simp [Ends, reply, opening]
    · intro entry member
      obtain rfl := List.mem_singleton.mp member
      exact ⟨rfl, protocol, by simp [Keepable, reply]⟩
  | admitted last kept session _ live protocol nextSeq ack operation =>
    rcases hinv with ⟨fresh, _⟩ | ⟨number, previous, current, chain, saved, high, ended, entries⟩
    · rw [fresh] at session
      contradiction
    rw [saved] at kept
    cases kept
    rw [current] at session
    exact inv_admit current chain high ended entries nextSeq ack operation live
      (Option.some.inj session.symm) protocol

theorem inv_apply {o : Owner} (hinv : Inv H o) (i : Input) : Inv H (apply H app o i) := by
  cases i with
  | req r b => exact inv_step hinv r b
  | stop => exact inv_stop hinv

theorem inv_run_from {o : Owner} (hinv : Inv H o) (inputs : List Input) :
    Inv H (run H app o inputs) := by
  induction inputs generalizing o with
  | nil => exact hinv
  | cons i rest ih => exact ih (inv_apply hinv i)

/-- The invariant holds after every sequence of inputs from the initial owner. -/
theorem inv_run (inputs : List Input) : Inv H (run H app {} inputs) :=
  inv_run_from inv_init inputs

/-- Properties 1, 2, 3, and 8 for every sequence of inputs: the admitted history is empty before
`open` and a hash chain after it. -/
theorem run_chain (inputs : List Input) :
    (run H app {} inputs).log = [] ∨ ∃ y, Chain H (run H app {} inputs).log y := by
  rcases inv_run (H := H) (app := app) inputs with ⟨_, hl, _⟩ | ⟨_, y, _, hc, _⟩
  · exact Or.inl hl
  · exact Or.inr ⟨y, hc⟩

/-- Property 1: no request is admitted twice, for every sequence of inputs. -/
theorem run_at_most_once (inputs : List Input) :
    ((run H app {} inputs).log.map (·.request)).Nodup := by
  rcases run_chain (H := H) (app := app) inputs with hl | ⟨y, hc⟩
  · simp [hl]
  · exact hc.requests_nodup

/-- A `rejected` response changes no state (rule 7.3, after the rules). -/
theorem step_rejected {o : Owner} {r : Request} {b : Behavior}
    (h : (step H app o r b).2.outcome = .rejected) :
    (step H app o r b).1 = o := by
  have effect := step_effect H app o r b
  generalize step H app o r b = result at *
  cases effect with
  | rejected | expired | replay | shutdown => rfl
  | opened => contradiction
  | admitted => exact absurd h (answer_keepable _ _ _).1

/-- Rule 7.3.5: the kept request, sent again, gets the kept response again and changes nothing. -/
theorem step_retransmit {o : Owner} {k : Exchange} (hinv : Inv H o) (hk : o.kept = some k)
    (b : Behavior) : step H app o k.request b = (o, k.response) := by
  rcases hinv with ⟨_, _, hn, _⟩ | ⟨s, y, hs, hc, hk', hh, _, hl⟩
  · rw [hn] at hk; cases hk
  rw [hk] at hk'; cases hk'
  have ⟨hsess, hprot, _⟩ := hl k hc.last_mem
  unfold step
  simp [hprot, hs, hsess, hk, hh]

/-- Once the owner stops, it stays stopped and admits nothing: every later state keeps the log. -/
theorem stopped_step {o : Owner} (hstop : o.stopped = true) (r : Request) (b : Behavior) :
    (step H app o r b).1.stopped = true ∧ (step H app o r b).1.log = o.log := by
  have effect := step_effect H app o r b
  generalize step H app o r b = result at *
  cases effect with
  | rejected | expired | replay | shutdown => exact ⟨hstop, rfl⟩
  | opened _ _ running | admitted _ _ _ running => exact absurd hstop (by simp [running])

theorem stopped_run {o : Owner} (hstop : o.stopped = true) (inputs : List Input) :
    (run H app o inputs).stopped = true ∧ (run H app o inputs).log = o.log := by
  induction inputs generalizing o with
  | nil => exact ⟨hstop, rfl⟩
  | cons i rest ih =>
    cases i with
    | req r b =>
      have ⟨h1, h2⟩ := stopped_step (H := H) (app := app) hstop r b
      have ⟨h3, h4⟩ := ih h1
      exact ⟨h3, h4.trans h2⟩
    | stop =>
      have ⟨h3, h4⟩ := ih (o := { o with stopped := true }) rfl
      exact ⟨h3, h4⟩

end NCP2
