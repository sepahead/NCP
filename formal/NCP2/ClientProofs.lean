/-
What the verdicts of a client that follows section 7.6 mean (spec 7.7, property 7).

The client invariant bounds uncertainty. Evidence connects verdicts to matching arrivals.
The truthfulness theorems require response provenance and local collision assumptions.
They compare finite traces. Apply them at each causally matched prefix for a timed reading.
-/
import NCP2.Openings
import NCP2.ClientModel

namespace NCP2

variable {H : Frame → Id}

/-- A verdict has a source in the event stream. The response is the one that arrived,
including when it gave an unknown verdict. -/
def Evidence (H : Frame → Id) (cfg : Binding) (es : List ClientEvent) (x : Record) : Prop :=
  (x.verdict = .rejected → x.request.op = .openSession) ∧
    match x.response with
    | none => x.verdict = .unknown ∨ (x.verdict = .notRun ∧ cfg.lossy = false ∧
        ∃ k, x.request.ack = some k ∧ (x.request.session, k) ∈ notices es)
    | some p => p ∈ received es ∧ p.session = x.request.session ∧ p.seq = x.request.seq ∧
        p.request = H (.req x.request) ∧ (x.verdict ≠ .unknown → verdictOf p = x.verdict)


/-- Classify each transition once. The proof of a recorded verdict must show
both its source and why an unknown outcome is terminal. -/
inductive ClientEffect (H : Frame → Id) (c : Client) (event : ClientEvent) : Client → Prop where
  | ignored : ClientEffect H c event c
  | send (request : Request) (free : c.pending = none) (live : c.ended = false) :
      ClientEffect H c event { c with sends := 1, pending := some request }
  | retry (lossy : c.binding.lossy = true) (budget : c.sends ≤ c.binding.retries) :
      ClientEffect H c event { c with sends := c.sends + 1 }
  | closed (idle : c.pending = none) : ClientEffect H c event { c with pending := none, ended := true }
  | recorded (after : Client) (entry : Record) (pending : c.pending = some entry.request)
      (binding : after.binding = c.binding) (cleared : after.pending = none)
      (append : after.verdicts = c.verdicts ++ [entry])
      (terminal : entry.verdict = .unknown → after.ended = true)
      (source : Evidence H c.binding [event] entry) :
      ClientEffect H c event after

theorem verdictOf_rejected {p : Response} (verdict : verdictOf p = .rejected) :
    p.outcome = .rejected := by
  cases outcome : p.outcome with
  | rejected => rfl
  | ok | declined => simp [verdictOf, outcome] at verdict
  | ended =>
    cases code : p.code with
    | none => simp [verdictOf, outcome, code] at verdict
    | some reason => cases reason <;> simp [verdictOf, outcome, code] at verdict

theorem unknown_effect {c : Client} {event : ClientEvent} {r : Request}
    (pending : c.pending = some r) :
    ClientEffect H c event
      { c with pending := none, ended := true, verdicts := c.verdicts ++ [⟨r, .unknown, none⟩] } := by
  exact .recorded _ ⟨r, .unknown, none⟩ pending rfl rfl rfl (fun _ => rfl)
    ⟨nofun, Or.inl rfl⟩

theorem receive_effect (H : Frame → Id) (c : Client) (p : Response) :
    ClientEffect H c (.receive p) (clientStep H c (.receive p)) := by
  cases pending : c.pending with
  | none => simp only [clientStep, pending]; exact .ignored
  | some r =>
    simp only [clientStep, pending]
    split
    next matched =>
      obtain ⟨session, sequence, identity⟩ := matched
      have arrived : p ∈ received [.receive p] := List.mem_singleton_self _
      cases outcome : p.outcome with
      | ok =>
        dsimp only
        split
        next malformed =>
          exact .recorded _ ⟨r, .unknown, some p⟩ pending rfl rfl rfl (fun _ => rfl)
            ⟨nofun, arrived, session, sequence, identity, fun certain => absurd rfl certain⟩
        next valid =>
          exact .recorded _ ⟨r, .ran, some p⟩ pending rfl rfl rfl nofun
            ⟨nofun, arrived, session, sequence, identity, fun _ => by simp [verdictOf, outcome]⟩
      | declined =>
        exact .recorded _ ⟨r, .notRun, some p⟩ pending rfl rfl rfl nofun
          ⟨nofun, arrived, session, sequence, identity, fun _ => by simp [verdictOf, outcome]⟩
      | rejected =>
        dsimp only
        split
        next opening =>
          exact .recorded _ ⟨r, .rejected, some p⟩ pending rfl rfl rfl nofun
            ⟨fun _ => opening, arrived, session, sequence, identity, fun _ => by simp [verdictOf, outcome]⟩
        next notOpen =>
          exact .recorded _ ⟨r, .unknown, some p⟩ pending rfl rfl rfl (fun _ => rfl)
            ⟨nofun, arrived, session, sequence, identity, fun certain => absurd rfl certain⟩
      | ended =>
        refine .recorded _ ⟨r, verdictOf p, some p⟩ pending rfl rfl rfl (fun _ => rfl)
          ⟨?_, arrived, session, sequence, identity, fun _ => rfl⟩
        intro rejected
        have impossible := verdictOf_rejected (p := p) rejected
        rw [outcome] at impossible
        contradiction
    next mismatch =>
      split
      next lossy => exact .ignored
      next stream => exact unknown_effect pending

theorem notice_effect (H : Frame → Id) (c : Client) (notice : Notice) :
    ClientEffect H c (.nameless notice) (clientStep H c (.nameless notice)) := by
  cases pending : c.pending with
  | none => simp only [clientStep, pending]; exact .ignored
  | some request =>
    simp only [clientStep, pending]
    split
    next lossy => exact .ignored
    next stream =>
      split
      next bound =>
        obtain ⟨_, session, present, sameAck⟩ := bound
        obtain ⟨identity, kept⟩ := Option.isSome_iff_exists.mp present
        refine .recorded _ ⟨request, .notRun, none⟩ pending rfl rfl rfl nofun
          ⟨nofun, Or.inr ⟨rfl, by simpa using stream, identity, sameAck.symm.trans kept, ?_⟩⟩
        simp [notices, session, kept]
      next unbound => exact unknown_effect pending

theorem client_effect (H : Frame → Id) (c : Client) (event : ClientEvent) :
    ClientEffect H c event (clientStep H c event) := by
  cases event with
  | send operation body =>
    simp only [clientStep]
    split
    next blocked => exact .ignored
    next allowed =>
      have free : c.pending = none := by simpa using (not_or.mp allowed).2
      have live : c.ended = false := by simpa using (not_or.mp allowed).1
      split
      next opening =>
        split
        next alreadyOpen => exact .ignored
        next fresh => exact .send _ free live
      next other =>
        split
        next opened => exact .send _ free live
        next unopened => exact .ignored
  | receive response => exact receive_effect H c response
  | nameless notice => exact notice_effect H c notice
  | closed =>
    cases pending : c.pending with
    | none => simp only [clientStep]; rw [pending]; exact .closed pending
    | some request => simp only [clientStep, pending]; exact unknown_effect pending
  | invalid =>
    cases pending : c.pending with
    | none => simp only [clientStep, pending]; exact .ignored
    | some request =>
      simp only [clientStep, pending]
      split
      next lossy => exact .ignored
      next stream => exact unknown_effect pending
  | timeout =>
    cases pending : c.pending with
    | none => simp only [clientStep, pending]; exact .ignored
    | some request =>
      simp only [clientStep, pending]
      split
      next retry =>
        rw [← pending]
        exact .retry retry.1 retry.2
      next exhausted => exact unknown_effect pending

structure CInv (c : Client) : Prop where
  cleared : c.ended = true → c.pending = none
  terminal : ∀ entry ∈ c.verdicts.getLast?, entry.verdict = .unknown → c.ended = true
  earlier : ∀ (i : Nat) (h : i + 1 < c.verdicts.length),
    (c.verdicts[i]'(by omega)).verdict ≠ .unknown

theorem cinv_append {c : Client} (valid : CInv c) {r : Request} (pending : c.pending = some r)
    (entry : Record) :
    ∀ (i : Nat) (h : i + 1 < (c.verdicts ++ [entry]).length),
      ((c.verdicts ++ [entry])[i]'(by omega)).verdict ≠ .unknown := by
  intro index beforeLast
  simp only [List.length_append, List.length_singleton] at beforeLast
  rw [List.getElem_append_left (by omega)]
  by_cases earlier : index + 1 < c.verdicts.length
  · exact valid.earlier index earlier
  · have last : c.verdicts.getLast? = some (c.verdicts[index]'(by omega)) := by
      rw [List.getLast?_eq_getElem?]
      simp [show c.verdicts.length - 1 = index by omega]
    intro unknown
    have ended := valid.terminal _ last unknown
    rw [valid.cleared ended] at pending
    contradiction

theorem cinv_step {c : Client} (valid : CInv c) (event : ClientEvent) :
    CInv (clientStep H c event) := by
  have effect := client_effect H c event
  generalize clientStep H c event = after at *
  cases effect with
  | ignored => exact valid
  | send request _ live =>
    exact ⟨fun ended => absurd ended (by simp [live]), valid.terminal, valid.earlier⟩
  | retry => exact ⟨valid.cleared, valid.terminal, valid.earlier⟩
  | closed _ => exact ⟨fun _ => rfl, fun _ _ _ => rfl, valid.earlier⟩
  | recorded after entry pending _ cleared append terminal _ =>
    refine ⟨fun _ => cleared, ?_, ?_⟩
    · intro last member unknown
      simp [append] at member
      subst last
      exact terminal unknown
    · simpa only [append] using cinv_append valid pending entry

theorem cinv_run {c : Client} (valid : CInv c) (events : List ClientEvent) :
    CInv (clientRun H c events) := by
  induction events generalizing c with
  | nil => exact valid
  | cons event rest ih => exact ih (cinv_step valid event)

theorem initial_client_valid (s : Nat) (cfg : Binding) (events : List ClientEvent) :
    CInv (clientRun H { session := s, binding := cfg } events) := by
  apply cinv_run
  exact ⟨fun _ => rfl, fun _ => nofun, fun _ impossible => by simp at impossible⟩

theorem unknown_is_last (s : Nat) (cfg : Binding) (events : List ClientEvent) :
    ∀ (i : Nat) (h : i + 1 < (clientRun H { session := s, binding := cfg } events).verdicts.length),
      ((clientRun H { session := s, binding := cfg } events).verdicts[i]'(by omega)).verdict ≠ .unknown :=
  (initial_client_valid s cfg events).earlier

theorem evidence_step (c : Client) (event : ClientEvent) (entry : Record)
    (member : entry ∈ (clientStep H c event).verdicts) :
    entry ∈ c.verdicts ∨ Evidence H c.binding [event] entry := by
  have effect := client_effect H c event
  generalize clientStep H c event = after at *
  cases effect with
  | ignored | send | retry | closed => exact Or.inl member
  | recorded after latest _ _ _ append _ source =>
    rw [append, List.mem_append, List.mem_singleton] at member
    rcases member with earlier | rfl
    · exact Or.inl earlier
    · exact Or.inr source

theorem binding_step (c : Client) (event : ClientEvent) :
    (clientStep H c event).binding = c.binding := by
  have effect := client_effect H c event
  generalize clientStep H c event = after at *
  cases effect with
  | ignored | send | retry | closed => rfl
  | recorded _ _ _ unchanged => exact unchanged

/-- No transition can change a terminal client once its pending slot is clear. -/
theorem ended_client_run {c : Client} (ended : c.ended = true) (idle : c.pending = none)
    (events : List ClientEvent) : clientRun H c events = c := by
  induction events with
  | nil => rfl
  | cons event rest ih =>
    have unchanged : clientStep H c event = c := by
      cases event with
      | send _ _ => simp [clientStep, ended]
      | receive _ | nameless _ | invalid | timeout => simp [clientStep, idle]
      | closed =>
        cases c
        simp [clientStep] at idle ended ⊢
        simp [idle, ended]
    rw [clientRun, unchanged, ih]

theorem discard_notices {c : Client} (lossy : c.binding.lossy = true) (events : List ClientEvent) :
    clientRun H c (events.filter keepNamedEvents) = clientRun H c events := by
  induction events generalizing c with
  | nil => rfl
  | cons event rest ih =>
    have nextLossy : (clientStep H c event).binding.lossy = true := by rw [binding_step, lossy]
    cases event with
    | nameless notice =>
      have ignored : clientStep H c (.nameless notice) = c := by
        cases pending : c.pending with
        | none | some _ => simp [clientStep, pending, lossy]
      simp only [List.filter_cons, keepNamedEvents, Bool.false_eq_true, ↓reduceIte,
        clientRun, ignored, ih lossy]
    | send _ _ | receive _ | timeout | invalid | closed =>
      simp only [List.filter_cons, keepNamedEvents, ↓reduceIte, clientRun]
      exact ih nextLossy

def SendBound (cfg : Binding) (c : Client) : Prop :=
  c.pending.isSome → 1 ≤ c.sends ∧ c.sends ≤ cfg.retries + 1 ∧
    (cfg.lossy = false → c.sends = 1)

theorem send_bound_step {c : Client} (bounded : SendBound c.binding c) (event : ClientEvent) :
    SendBound c.binding (clientStep H c event) := by
  have effect := client_effect H c event
  generalize clientStep H c event = after at *
  cases effect with
  | ignored => exact bounded
  | send => exact fun _ => ⟨Nat.le_refl _, Nat.succ_pos _, fun _ => rfl⟩
  | retry lossy budget =>
    exact fun _ => ⟨Nat.succ_pos _, Nat.succ_le_succ budget, fun stream => by
      rw [lossy] at stream
      contradiction⟩
  | closed => exact nofun
  | recorded _ _ _ _ cleared => simp [SendBound, cleared]

theorem send_bound_run {c : Client} (bounded : SendBound c.binding c) (events : List ClientEvent) :
    SendBound c.binding (clientRun H c events) := by
  induction events generalizing c with
  | nil => exact bounded
  | cons event rest ih =>
    have next := send_bound_step (H := H) bounded event
    rw [clientRun, ← binding_step (H := H) c event]
    exact ih (by rw [binding_step]; exact next)

/-- Before a matching reply, only termination can clear a pending request.
A retry changes the counter but no field of the request. -/
theorem unanswered_step {c : Client} {request : Request} (pending : c.pending = some request)
    (event : ClientEvent) (unanswered : Unanswered H request event) :
    let after := clientStep H c event
    (after.pending = some request ∧ after.verdicts = c.verdicts) ∨
      (after.pending = none ∧ after.ended = true) := by
  cases event with
  | send operation body => simp [clientStep, pending]
  | receive response =>
    change ¬ (response.session = request.session ∧ response.seq = request.seq ∧
      response.request = H (.req request)) at unanswered
    simp only [clientStep, pending, unanswered, ↓reduceIte]
    split
    next lossy => exact Or.inl ⟨pending, rfl⟩
    next stream => exact Or.inr ⟨rfl, rfl⟩
  | closed => simp [clientStep, pending]
  | timeout | invalid | nameless _ =>
    simp only [clientStep, pending]
    split
    next continuing => simp [pending]
    next terminal => exact Or.inr ⟨rfl, rfl⟩

theorem unanswered_run {c : Client} {request : Request} (pending : c.pending = some request)
    (events : List ClientEvent) (unanswered : ∀ event ∈ events, Unanswered H request event) :
    let after := clientRun H c events
    (after.pending = some request ∧ after.verdicts = c.verdicts) ∨
      (after.pending = none ∧ after.ended = true) := by
  induction events generalizing c with
  | nil => exact Or.inl ⟨pending, rfl⟩
  | cons event rest ih =>
    rw [clientRun]
    rcases unanswered_step pending event (unanswered event (List.mem_cons_self ..)) with
      ⟨sameRequest, sameVerdicts⟩ | ⟨cleared, ended⟩
    · have tail := ih sameRequest (fun e member => unanswered e (List.mem_cons_of_mem _ member))
      rw [sameVerdicts] at tail
      exact tail
    · rw [ended_client_run ended cleared]
      exact Or.inr ⟨cleared, ended⟩

theorem evidence_mono {cfg : Binding} {es fs : List ClientEvent} {x : Record}
    (h : Evidence H cfg es x) (sub : received es ⊆ received fs)
    (subN : notices es ⊆ notices fs) : Evidence H cfg fs x := by
  refine ⟨h.1, ?_⟩
  have he := h.2
  cases hp : x.response <;> simp only [hp] at he ⊢
  · rcases he with u | ⟨v, l, k, hk, hm⟩
    · exact .inl u
    · exact .inr ⟨v, l, k, hk, subN hm⟩
  · exact ⟨sub he.1, he.2⟩

theorem evidence_run (c : Client) (events : List ClientEvent) (x : Record)
    (hx : x ∈ (clientRun H c events).verdicts) : x ∈ c.verdicts ∨ Evidence H c.binding events x := by
  induction events generalizing c with
  | nil => exact Or.inl hx
  | cons e rest ih =>
    rcases ih (clientStep H c e) hx with h | h
    · rcases evidence_step c e x h with old | new
      · exact Or.inl old
      · right
        apply evidence_mono new <;> cases e <;> simp [received, notices]
    · rw [binding_step] at h
      right
      apply evidence_mono h <;> cases e <;> simp [received, notices]

theorem record_evidence (s : Nat) (cfg : Binding) (events : List ClientEvent) (x : Record)
    (hx : x ∈ (clientRun H { session := s, binding := cfg } events).verdicts) : Evidence H cfg events x := by
  rcases evidence_run _ _ _ hx with h | h
  · simp at h
  · exact h

theorem certain_record (s : Nat) (cfg : Binding) (events : List ClientEvent) (x : Record)
    (hx : x ∈ (clientRun H { session := s, binding := cfg } events).verdicts) (hu : x.verdict ≠ .unknown) (hn : x.verdict ≠ .notRun) :
    ∃ p, x.response = some p ∧ p.request = H (.req x.request) ∧ verdictOf p = x.verdict ∧ p ∈ received events := by
  have h := (record_evidence s cfg events x hx).2
  cases hp : x.response <;> simp only [hp] at h
  · exact absurd (h.resolve_left hu).1 hn
  · obtain ⟨arrived, _, _, identity, certain⟩ := h
    exact ⟨_, rfl, identity, certain hu, arrived⟩

theorem rejected_only_open (s : Nat) (cfg : Binding) (events : List ClientEvent) :
    ∀ x ∈ (clientRun H { session := s, binding := cfg } events).verdicts, x.verdict = .rejected →
      x.request.op = .openSession :=
  fun x hx => (record_evidence s cfg events x hx).1

theorem verdictOf_ran {p : Response} (h : verdictOf p = .ran) :
    p.outcome = .ok ∨ (p.outcome = .ended ∧ p.code = some .resultTooLarge) := by
  unfold verdictOf at h
  split at h
  next ok => exact Or.inl ok
  next declined => contradiction
  next rejected => contradiction
  next ended large => exact Or.inr ⟨ended, large⟩
  next shutdown => contradiction
  next other => contradiction

theorem verdictOf_notRun {p : Response} (h : verdictOf p = .notRun) :
    p.outcome = .declined ∨ (p.outcome = .ended ∧ p.code = some .shutdown) := by
  unfold verdictOf at h
  split at h
  next ok => contradiction
  next declined => exact Or.inl declined
  next rejected => contradiction
  next large => contradiction
  next ended shutdown => exact Or.inr ⟨ended, shutdown⟩
  next other => contradiction

theorem notice_chain {o : Owner} {key : Nat × Id} (hi : Inv H o)
    (ho : StreamOrigin H o key) : ∃ z, Chain H o.log z ∧ H (.resp z.response) = key.2 := by
  obtain ⟨_, _, ⟨z, hk, he⟩, _⟩ := ho
  rcases hi with ⟨_, _, h, _⟩ | ⟨_, y, _, hc, h, _⟩
  · simp [h] at hk
  · rw [h] at hk
    cases hk
    exact ⟨_, hc, he⟩

theorem notice_final {o : Owner} {key : Nat × Id} {r : Request} (hi : Inv H o)
    (ho : StreamOrigin H o key) (ack : r.ack = some key.2) : r ∉ o.log.map (·.request) := by
  obtain ⟨z, hc, he⟩ := notice_chain hi ho
  intro mem
  obtain ⟨x, hx, rfl⟩ := List.mem_map.1 mem
  obtain ⟨i, hi, rfl⟩ := List.getElem_of_mem hx
  cases i with
  | zero => rw [hc.head_ack_none] at ack; contradiction
  | succ k =>
    have link := hc.ack_index k hi
    rw [ack, ← he] at link
    have mem : o.log[k] ∈ o.log := List.getElem_mem (by omega)
    obtain ⟨_, _, _, injective⟩ := ho
    have resp := Frame.resp.inj (injective _ hc.last_frames.2 _
      (frames_mem_resp mem) (Option.some.inj link))
    have req := Frame.req.inj (injective _ hc.last_frames.1 _ (frames_mem_req mem)
      (by rw [← hc.last_req, ← hc.resp_req _ mem, resp]))
    have last := hc.last_seq
    rw [req, hc.seq_index] at last
    omega

theorem notice_separate {a b : App} (xs ys : List Input) {key : Nat × Id} {r : Request}
    (ho : StreamOrigin H (run H a {} xs) key) (ack : r.ack = some key.2)
    (hn : Separate H a b xs ys)
    (inj : ∀ f ∈ frames (run H a {} xs).log, ∀ g ∈ frames (run H b {} ys).log, H f = H g → f = g) :
    r ∉ (run H b {} ys).log.map (·.request) := by
  obtain ⟨z, hc, he⟩ := notice_chain (inv_run _) ho
  rcases run_chain (H := H) (app := b) ys with empty | ⟨_, hd⟩
  · simp [empty]
  rw [← he] at ack
  apply hc.ack_disjoint hd inj _ hc.last_mem ack
  apply openings_head_ne hn <;> rw [List.head?_eq_getElem?, List.getElem?_eq_getElem]

/-- Restrict request identity to the admitted projection of the same inputs. -/
theorem logged_identity (app : App) (inputs : List Input) {request : Request}
    (identity : ∀ q ∈ requests inputs, H (.req q) = H (.req request) → q = request) :
    ∀ q ∈ (run H app {} inputs).log.map (·.request), H (.req q) = H (.req request) → q = request := by
  intro candidate logged sameHash
  obtain ⟨entry, member, rfl⟩ := List.mem_map.mp logged
  rcases run_log_sub (H := H) (app := app) (o := {}) inputs entry member with prior | input
  · cases prior
  · exact identity _ input sameHash

theorem positive_witness {app : App} (inputs more : List Input) (entry : Record) {p : Response}
    (sent : p ∈ responses H app {} inputs) (recorded : entry.response = some p)
    (named : p.request = H (.req entry.request)) (positive : verdictOf p = .ran)
    (identity : ∀ q ∈ requests (inputs ++ more), H (.req q) = H (.req entry.request) → q = entry.request) :
    ∃ y ∈ (run H app {} (inputs ++ more)).log, y.request = entry.request ∧ Executed y ∧
      entry.response = some y.response ∧ Returned y ∧
      ∀ z ∈ (run H app {} (inputs ++ more)).log, z.request = entry.request → z = y := by
  have returned := verdictOf_ran positive
  have keepable : Keepable p := by
    rcases returned with ok | ⟨ended, large⟩
    · exact responses_keepable inv_init inputs sent (Or.inl ok)
    · simp [Keepable, ended, large]
  obtain ⟨exchange, member, request, response, unique⟩ :=
    kept_is_final inv_init inputs more sent keepable named (logged_identity app _ identity)
  refine ⟨exchange, member, request, ?_, by rw [response, recorded], ?_, unique⟩
  · rcases returned with ok | ⟨ended, _⟩
    · simp [Executed, response, ok]
    · simp [Executed, response, ended]
  · unfold Returned
    rw [response]
    exact returned

theorem negative_named {app : App} (inputs more : List Input) {r : Request} {p : Response}
    (sent : p ∈ responses H app {} inputs) (named : p.request = H (.req r))
    (negative : verdictOf p = .notRun)
    (identity : ∀ q ∈ requests (inputs ++ more), H (.req q) = H (.req r) → q = r) :
    ∀ entry ∈ (run H app {} (inputs ++ more)).log, entry.request = r → ¬ Executed entry := by
  rcases verdictOf_notRun negative with declined | ⟨_, shutdown⟩
  · exact declined_is_final inv_init inputs more sent declined named (logged_identity app _ identity)
  · intro entry member sameRequest
    have absent := shutdown_is_final inv_init inputs more sent shutdown named identity
    exact absurd (List.mem_map.mpr ⟨entry, member, sameRequest⟩) absent

/-- Ran has a unique exact positive response. NotRun rules out execution in every
extension that meets the request identity assumption. -/
theorem client_truthful (app : App) (s : Nat) (cfg : Binding) (events : List ClientEvent)
    (inputs more : List Input)
    (hrecv : ∀ p ∈ received events, p ∈ responses H app {} inputs)
    (origin : cfg.lossy = false → ∀ key ∈ notices events, StreamOrigin H (run H app {} inputs) key)
    (hinj : ∀ x ∈ (clientRun H { session := s, binding := cfg } events).verdicts,
      ∀ q ∈ requests (inputs ++ more), H (.req q) = H (.req x.request) → q = x.request) :
    ∀ x ∈ (clientRun H { session := s, binding := cfg } events).verdicts,
      (x.verdict = .ran → ∃ y ∈ (run H app {} (inputs ++ more)).log, y.request = x.request ∧ Executed y ∧
          x.response = some y.response ∧ Returned y ∧
        ∀ z ∈ (run H app {} (inputs ++ more)).log, z.request = x.request → z = y) ∧
      (x.verdict = .notRun → ∀ y ∈ (run H app {} (inputs ++ more)).log, y.request = x.request →
        ¬ Executed y) := by
  intro entry member
  constructor
  · intro ran
    obtain ⟨response, recorded, named, verdict, arrived⟩ :=
      certain_record s cfg events entry member (by simp [ran]) (by simp [ran])
    exact positive_witness inputs more entry (hrecv response arrived) recorded named
      (verdict.trans ran) (hinj entry member)
  · intro notRun
    have evidence := (record_evidence s cfg events entry member).2
    cases reply : entry.response with
    | none =>
      rw [reply] at evidence
      obtain ⟨_, stream, key, ack, source⟩ := evidence.resolve_left (by simp [notRun])
      have stopped := origin stream _ source
      intro exchange logged sameRequest
      rw [run_append, (stopped_run stopped.1 more).2] at logged
      have excluded := notice_final (inv_run inputs) stopped ack
      exact absurd (List.mem_map.mpr ⟨exchange, logged, sameRequest⟩) excluded
    | some response =>
      rw [reply] at evidence
      obtain ⟨arrived, _, _, named, certain⟩ := evidence
      have negative := (certain (by simp [notRun])).trans notRun
      exact negative_named inputs more (hrecv response arrived) named negative (hinj entry member)

/-- Property 7 across restarts: every verdict "executed" and "not executed" of a client that
follows section 7.6 is true across any list of restarted owner runs whose openings never share
a nonce, if every response that arrives came from one of those runs and `H` has no
collision among the frames and requests involved. -/
theorem client_truthful_across_restarts (s : Nat) (cfg : Binding) (events : List ClientEvent)
    (runs : List (App × List Input))
    (hrecv : ∀ p ∈ received events, ∃ k : Fin runs.length, p ∈ responses H runs[k].1 {} runs[k].2)
    (origin : cfg.lossy = false → ∀ key ∈ notices events, ∃ k : Fin runs.length,
      StreamOrigin H (run H runs[k].1 {} runs[k].2) key)
    (hnonce : ∀ (i j : Fin runs.length), i ≠ j →
      Separate H runs[i].1 runs[j].1 runs[i].2 runs[j].2)
    (hinj_f : ∀ (i j : Fin runs.length), i ≠ j →
      ∀ f ∈ frames (run H runs[i].1 {} runs[i].2).log,
      ∀ g ∈ frames (run H runs[j].1 {} runs[j].2).log, H f = H g → f = g)
    (hinj_r : ∀ x ∈ (clientRun H { session := s, binding := cfg } events).verdicts,
      ∀ k : Fin runs.length, ∀ q ∈ requests runs[k].2, H (.req q) = H (.req x.request) → q = x.request) :
    ∀ x ∈ (clientRun H { session := s, binding := cfg } events).verdicts,
      (x.verdict = .ran →
        ∃ k : Fin runs.length, ∃ y ∈ (run H runs[k].1 {} runs[k].2).log,
          y.request = x.request ∧ Executed y ∧
          x.response = some y.response ∧ Returned y ∧
          (∀ z ∈ (run H runs[k].1 {} runs[k].2).log, z.request = x.request → z = y) ∧
          (x.request.seq > 0 → ∀ j : Fin runs.length, j ≠ k →
            x.request ∉ (run H runs[j].1 {} runs[j].2).log.map (·.request))) ∧
      (x.verdict = .notRun →
        ∀ k : Fin runs.length, ∀ y ∈ (run H runs[k].1 {} runs[k].2).log,
          y.request = x.request → ¬ Executed y) := by
  intro entry member
  have identity := hinj_r entry member
  constructor
  · intro ran
    obtain ⟨response, recorded, named, verdict, arrived⟩ :=
      certain_record s cfg events entry member (by simp [ran]) (by simp [ran])
    obtain ⟨sender, sent⟩ := hrecv response arrived
    have witness := positive_witness runs[sender].2 [] entry sent recorded named
      (verdict.trans ran) (by simpa using identity sender)
    simp only [List.append_nil] at witness
    obtain ⟨exchange, logged, sameRequest, executed, receipt, returned, unique⟩ := witness
    refine ⟨sender, exchange, logged, sameRequest, executed, receipt, returned, unique, ?_⟩
    intro positive other different alsoLogged
    have shared := openings_disjoint_apps runs[sender].2 runs[other].2
      (hnonce sender other different.symm) (hinj_f sender other different.symm)
      entry.request (List.mem_map.mpr ⟨exchange, logged, sameRequest⟩) alsoLogged
    exact Nat.ne_of_gt positive shared
  · intro notRun other exchange logged sameRequest
    have evidence := (record_evidence s cfg events entry member).2
    have admitted : entry.request ∈ (run H runs[other].1 {} runs[other].2).log.map (·.request) :=
      List.mem_map.mpr ⟨exchange, logged, sameRequest⟩
    cases reply : entry.response with
    | none =>
      rw [reply] at evidence
      obtain ⟨_, stream, key, ack, source⟩ := evidence.resolve_left (by simp [notRun])
      obtain ⟨sender, stopped⟩ := origin stream _ source
      by_cases sameRun : sender = other
      · subst sender
        exact absurd admitted (notice_final (inv_run _) stopped ack)
      · have excluded := notice_separate runs[sender].2 runs[other].2 stopped ack
          (hnonce sender other sameRun) (hinj_f sender other sameRun)
        exact absurd admitted excluded
    | some response =>
      rw [reply] at evidence
      obtain ⟨arrived, _, _, named, certain⟩ := evidence
      have negative := (certain (by simp [notRun])).trans notRun
      obtain ⟨sender, sent⟩ := hrecv response arrived
      by_cases sameRun : sender = other
      · subst sender
        have final := negative_named runs[other].2 [] sent named negative (by simpa using identity other)
        rw [List.append_nil] at final
        exact final exchange logged sameRequest
      · have separate := hnonce sender other sameRun
        have injective := hinj_f sender other sameRun
        rcases verdictOf_notRun negative with declined | ⟨_, shutdown⟩
        · have excluded := declined_across_restarts runs[sender].2 runs[other].2 sent declined
            named separate injective (identity sender)
          exact absurd admitted excluded
        · have excluded := shutdown_across_restarts runs[sender].2 runs[other].2 sent shutdown
            named separate injective (identity sender)
          exact absurd admitted excluded

end NCP2
