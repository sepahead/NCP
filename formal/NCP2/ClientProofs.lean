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

/-- The client invariant: an ended client has no outstanding request; an unknown verdict is the
last one and ends the client; and no verdict before the last is unknown. -/
def CInv (c : Client) : Prop :=
  (c.ended = true → c.pending = none) ∧
  (∀ x ∈ c.verdicts.getLast?, x.2.1 = .unknown → c.ended = true) ∧
  (∀ (i : Nat) (h : i + 1 < c.verdicts.length), (c.verdicts[i]'(by omega)).2.1 ≠ .unknown)

theorem cinv_append {c : Client} (hinv : CInv c) {r : Request} (hp : c.pending = some r)
    (x : Record) :
    ∀ (i : Nat) (h : i + 1 < (c.verdicts ++ [x]).length),
      ((c.verdicts ++ [x])[i]'(by omega)).2.1 ≠ .unknown := by
  intro i h
  have hnot : c.ended = false := by
    cases hend : c.ended
    · rfl
    · rw [hinv.1 hend] at hp; cases hp
  simp only [List.length_append, List.length_singleton] at h
  rw [List.getElem_append_left (by omega)]
  by_cases hi : i + 1 < c.verdicts.length
  · exact hinv.2.2 i hi
  · have hlast : c.verdicts.getLast? = some (c.verdicts[i]'(by omega)) := by
      rw [List.getLast?_eq_getElem?]; simp [show c.verdicts.length - 1 = i by omega]
    intro hu
    have := hinv.2.1 _ hlast hu
    rw [hnot] at this; cases this

theorem cinv_step {c : Client} (hinv : CInv c) (e : ClientEvent) : CInv (clientStep H c e) := by
  cases e with
  | send op body =>
    simp only [clientStep]
    split
    · exact hinv
    rename_i hfree
    have hnot : c.ended = false := by
      cases hend : c.ended
      · rfl
      · simp [hend] at hfree
    split
    · split
      · exact hinv
      · exact ⟨fun h => by simp_all, fun x hx hu => by simpa using hinv.2.1 x hx hu, hinv.2.2⟩
    · split
      · exact ⟨fun h => by simp_all, fun x hx hu => by simpa using hinv.2.1 x hx hu, hinv.2.2⟩
      · exact hinv
  | receive p =>
    simp only [clientStep]
    split
    · exact hinv
    rename_i r hp
    split
    · split
      · split
        · exact ⟨fun _ => rfl, fun _ _ _ => rfl, cinv_append hinv hp _⟩
        · refine ⟨fun _ => rfl, ?_, cinv_append hinv hp _⟩
          intro x hx hu; simp at hx; subst hx; cases hu
      · refine ⟨fun _ => rfl, ?_, cinv_append hinv hp _⟩
        intro x hx hu; simp at hx; subst hx; cases hu
      · split
        · refine ⟨fun _ => rfl, ?_, cinv_append hinv hp _⟩
          intro x hx hu; simp at hx; subst hx; cases hu
        · exact ⟨fun _ => rfl, fun _ _ _ => rfl, cinv_append hinv hp _⟩
      · exact ⟨fun _ => rfl, fun _ _ _ => rfl, cinv_append hinv hp _⟩
    · split
      · exact hinv
      · exact ⟨fun _ => rfl, fun _ _ _ => rfl, cinv_append hinv hp _⟩
  | closed =>
    simp only [clientStep]
    split
    · exact ⟨fun _ => by assumption, fun _ _ _ => rfl, hinv.2.2⟩
    · rename_i r hp
      exact ⟨fun _ => rfl, fun _ _ _ => rfl, cinv_append hinv hp _⟩
  | timeout | nameless _ | invalid =>
    simp only [clientStep]
    split
    · exact hinv
    rename_i r hp
    split
    · exact hinv
    · exact ⟨fun _ => rfl, fun _ _ _ => rfl, cinv_append hinv hp _⟩

theorem cinv_run {c : Client} (hinv : CInv c) (events : List ClientEvent) :
    CInv (clientRun H c events) := by
  induction events generalizing c with
  | nil => exact hinv
  | cons e rest ih => exact ih (cinv_step hinv e)

/-- Property 7, first part: at most one verdict of a session is "possibly executed", and it is the
last one. -/
theorem unknown_is_last (s : Nat) (cfg : Binding) (events : List ClientEvent) :
    ∀ (i : Nat) (h : i + 1 < (clientRun H { session := s, binding := cfg } events).verdicts.length),
      ((clientRun H { session := s, binding := cfg } events).verdicts[i]'(by omega)).2.1 ≠ .unknown :=
  (cinv_run (H := H) (c := { session := s, binding := cfg })
    ⟨fun h => by simp at h, fun x hx => by simp at hx, fun i h => by simp at h⟩ events).2.2

/-- A verdict has a source in the event stream. The response is the one that arrived,
including when it gave an unknown verdict. -/
def Evidence (H : Frame → Id) (cfg : Binding) (es : List ClientEvent) (x : Record) : Prop :=
  (x.2.1 = .rejected → x.1.op = .openSession) ∧
    match x.2.2 with
    | none => x.2.1 = .unknown ∨ (x.2.1 = .notRun ∧ cfg.lossy = false ∧
        ∃ k, x.1.ack = some k ∧ (x.1.session, k) ∈ notices es)
    | some p => p ∈ received es ∧ p.session = x.1.session ∧ p.seq = x.1.seq ∧
        p.request = H (.req x.1) ∧ (x.2.1 ≠ .unknown → verdictOf p = x.2.1)

theorem evidence_step (c : Client) (e : ClientEvent) (x : Record)
    (hx : x ∈ (clientStep H c e).verdicts) : x ∈ c.verdicts ∨ Evidence H c.binding [e] x := by
  cases e <;> simp only [clientStep] at hx
  all_goals repeat' split at hx
  all_goals first | exact Or.inl hx | skip
  all_goals
    rcases List.mem_append.1 hx with old | new
    · exact Or.inl old
    obtain rfl := List.mem_singleton.1 new
    right
    simp [Evidence, received, notices, verdictOf, *]
    try split <;> simp_all
  rename_i h
  exact h.2.2.2 ▸ Option.isSome_iff_exists.mp h.2.2.1

theorem binding_step (c : Client) (e : ClientEvent) :
    (clientStep H c e).binding = c.binding := by
  cases e <;> simp only [clientStep] <;> repeat' split
  all_goals rfl

theorem evidence_mono {cfg : Binding} {es fs : List ClientEvent} {x : Record}
    (h : Evidence H cfg es x) (sub : received es ⊆ received fs)
    (subN : notices es ⊆ notices fs) : Evidence H cfg fs x := by
  refine ⟨h.1, ?_⟩
  have he := h.2
  cases hp : x.2.2 <;> simp only [hp] at he ⊢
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
    (hx : x ∈ (clientRun H { session := s, binding := cfg } events).verdicts) (hu : x.2.1 ≠ .unknown) (hn : x.2.1 ≠ .notRun) :
    ∃ p, x.2.2 = some p ∧ p.request = H (.req x.1) ∧ verdictOf p = x.2.1 ∧ p ∈ received events := by
  have h := (record_evidence s cfg events x hx).2
  cases hp : x.2.2 <;> simp only [hp] at h
  · exact absurd (h.resolve_left hu).1 hn
  · exact ⟨_, rfl, h.2.2.2.1, h.2.2.2.2 hu, h.1⟩

theorem rejected_only_open (s : Nat) (cfg : Binding) (events : List ClientEvent) :
    ∀ x ∈ (clientRun H { session := s, binding := cfg } events).verdicts, x.2.1 = .rejected →
      x.1.op = .openSession :=
  fun x hx => (record_evidence s cfg events x hx).1

theorem verdictOf_ran {p : Response} (h : verdictOf p = .ran) :
    p.outcome = .ok ∨ (p.outcome = .ended ∧ p.code = some .resultTooLarge) := by
  revert h; unfold verdictOf
  split <;> simp_all

theorem verdictOf_notRun {p : Response} (h : verdictOf p = .notRun) :
    p.outcome = .declined ∨ (p.outcome = .ended ∧ p.code = some .shutdown) := by
  revert h; unfold verdictOf
  split <;> simp_all

theorem notice_chain {o : Owner} {key : Nat × Id} (hi : Inv H o)
    (ho : StreamOrigin H o key) : ∃ z, Chain H o.log z ∧ H (.resp z.response) = key.2 := by
  obtain ⟨z, hk, he⟩ := ho.2.2.1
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
    have resp := Frame.resp.inj (ho.2.2.2 _ hc.last_frames.2 _
      (frames_mem_resp mem) (Option.some.inj link))
    have req := Frame.req.inj (ho.2.2.2 _ hc.last_frames.1 _ (frames_mem_req mem)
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

/-- Ran has a unique exact positive response. NotRun rules out execution in every
extension that meets the request identity assumption. -/
theorem client_truthful (app : App) (s : Nat) (cfg : Binding) (events : List ClientEvent)
    (inputs more : List Input)
    (hrecv : ∀ p ∈ received events, p ∈ responses H app {} inputs)
    (origin : cfg.lossy = false → ∀ key ∈ notices events, StreamOrigin H (run H app {} inputs) key)
    (hinj : ∀ x ∈ (clientRun H { session := s, binding := cfg } events).verdicts,
      ∀ q ∈ requests (inputs ++ more), H (.req q) = H (.req x.1) → q = x.1) :
    ∀ x ∈ (clientRun H { session := s, binding := cfg } events).verdicts,
      (x.2.1 = .ran → ∃ y ∈ (run H app {} (inputs ++ more)).log, y.request = x.1 ∧ Executed y ∧
          x.2.2 = some y.response ∧ Returned y ∧
        ∀ z ∈ (run H app {} (inputs ++ more)).log, z.request = x.1 → z = y) ∧
      (x.2.1 = .notRun → ∀ y ∈ (run H app {} (inputs ++ more)).log, y.request = x.1 →
        ¬ Executed y) := by
  intro x hx
  have hev := certain_record (H := H) s cfg events
  have hlog : ∀ q ∈ (run H app {} (inputs ++ more)).log.map (·.request),
      H (.req q) = H (.req x.1) → q = x.1 := by
    intro q hq hqh
    obtain ⟨y, hy, rfl⟩ := List.mem_map.1 hq
    rcases run_log_sub (H := H) (app := app) (o := {}) (inputs ++ more) y hy with h | h
    · simp at h
    · exact hinj x hx _ h hqh
  constructor
  · intro hran
    obtain ⟨p, hret, hreq, hv, hsrc⟩ := hev x hx (by rw [hran]; decide) (by rw [hran]; decide)
    have hp := hrecv p hsrc
    rw [hran] at hv
    have hk : Keepable p := by
      rcases verdictOf_ran hv with ho | ⟨ho, hc⟩
      · exact responses_keepable inv_init inputs hp (Or.inl ho)
      · simp [Keepable, ho, hc]
    obtain ⟨y, hy, hyr, hyp, huniq⟩ := kept_is_final inv_init inputs more hp hk hreq hlog
    refine ⟨y, hy, hyr, ?_, hyp.symm ▸ hret, ?_, huniq⟩
    · rcases verdictOf_ran hv with ho | ⟨ho, _⟩ <;> simp [Executed, hyp, ho]
    · unfold Returned
      rw [hyp]
      exact verdictOf_ran hv
  · intro hnot y hy hyr
    have evidence := (record_evidence s cfg events x hx).2
    cases ret : x.2.2 with
    | none =>
      rw [ret] at evidence
      obtain ⟨_, lossless, key, ack, source⟩ := evidence.resolve_left (by simp [hnot])
      have ho := origin lossless _ source
      rw [run_append, (stopped_run ho.1 more).2] at hy
      exact absurd (List.mem_map.2 ⟨y, hy, hyr⟩) (notice_final (inv_run inputs) ho ack)
    | some p =>
      rw [ret] at evidence
      obtain ⟨hsrc, _, _, hreq, hproof⟩ := evidence
      have hv := hproof (by simp [hnot])
      have hp := hrecv p hsrc
      rw [hnot] at hv
      rcases verdictOf_notRun hv with ho | ⟨_, hc⟩
      · exact declined_is_final inv_init inputs more hp ho hreq hlog y hy hyr
      · have hnotin := shutdown_is_final inv_init inputs more hp hc hreq
          (fun q hq hqh => hinj x hx q hq hqh)
        exact absurd (List.mem_map.2 ⟨y, hy, hyr⟩) hnotin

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
      ∀ k : Fin runs.length, ∀ q ∈ requests runs[k].2, H (.req q) = H (.req x.1) → q = x.1) :
    ∀ x ∈ (clientRun H { session := s, binding := cfg } events).verdicts,
      (x.2.1 = .ran →
        ∃ k : Fin runs.length, ∃ y ∈ (run H runs[k].1 {} runs[k].2).log,
          y.request = x.1 ∧ Executed y ∧
          x.2.2 = some y.response ∧ Returned y ∧
          (∀ z ∈ (run H runs[k].1 {} runs[k].2).log, z.request = x.1 → z = y) ∧
          (x.1.seq > 0 → ∀ j : Fin runs.length, j ≠ k →
            x.1 ∉ (run H runs[j].1 {} runs[j].2).log.map (·.request))) ∧
      (x.2.1 = .notRun →
        ∀ k : Fin runs.length, ∀ y ∈ (run H runs[k].1 {} runs[k].2).log,
          y.request = x.1 → ¬ Executed y) := by
  intro x hx
  have hev := certain_record (H := H) s cfg events
  have hlog : ∀ k : Fin runs.length,
      ∀ q ∈ (run H runs[k].1 {} runs[k].2).log.map (·.request),
        H (.req q) = H (.req x.1) → q = x.1 := by
    intro k q hq hqh
    obtain ⟨y, hy, rfl⟩ := List.mem_map.1 hq
    rcases run_log_sub (H := H) (app := runs[k].1) (o := {}) runs[k].2 y hy with h | h
    · simp at h
    · exact hinj_r x hx k _ h hqh
  constructor
  · intro hran
    obtain ⟨p, hret, hreq, hv, hsrc⟩ := hev x hx (by rw [hran]; decide) (by rw [hran]; decide)
    obtain ⟨k, hp⟩ := hrecv p hsrc
    rw [hran] at hv
    have hk : Keepable p := by
      rcases verdictOf_ran hv with ho | ⟨ho, hc⟩
      · exact responses_keepable inv_init runs[k].2 hp (Or.inl ho)
      · simp [Keepable, ho, hc]
    obtain ⟨y, hy, hyr, hyp, huniq⟩ :=
      kept_is_final inv_init runs[k].2 [] hp hk hreq (by simpa using hlog k)
    simp only [List.append_nil] at hy huniq
    have hexec : Executed y := by
      rcases verdictOf_ran hv with ho | ⟨ho, _⟩ <;> simp [Executed, hyp, ho]
    have hreturned : Returned y := by
      unfold Returned
      rw [hyp]
      exact verdictOf_ran hv
    refine ⟨k, y, hy, hyr, hexec, hyp.symm ▸ hret, hreturned, huniq, fun hpos j hjk hmem => ?_⟩
    have hseq0 := openings_disjoint_apps runs[k].2 runs[j].2 (hnonce k j (Ne.symm hjk))
      (hinj_f k j (Ne.symm hjk)) x.1 (List.mem_map.2 ⟨y, hy, hyr⟩) hmem
    omega
  · intro hnot j y hy hyr
    have evidence := (record_evidence s cfg events x hx).2
    cases ret : x.2.2 with
    | none =>
      rw [ret] at evidence
      obtain ⟨_, lossless, key, ack, source⟩ := evidence.resolve_left (by simp [hnot])
      obtain ⟨k, ho⟩ := origin lossless _ source
      by_cases hjk : j = k
      · subst j
        exact absurd (List.mem_map.2 ⟨y, hy, hyr⟩) (notice_final (inv_run _) ho ack)
      · exact absurd (List.mem_map.2 ⟨y, hy, hyr⟩)
          (notice_separate runs[k].2 runs[j].2 ho ack (hnonce k j (Ne.symm hjk)) (hinj_f k j (Ne.symm hjk)))
    | some p =>
      rw [ret] at evidence
      obtain ⟨hsrc, _, _, hreq, hproof⟩ := evidence
      have hv := hproof (by simp [hnot])
      obtain ⟨k, hp⟩ := hrecv p hsrc
      rw [hnot] at hv
      by_cases hjk : j = k
      · subst hjk
        rcases verdictOf_notRun hv with ho | ⟨_, hc⟩
        · exact declined_is_final inv_init runs[j].2 [] hp ho hreq (by simpa using hlog j) y
            (by simpa using hy) hyr
        · have hnotin := shutdown_is_final inv_init runs[j].2 [] hp hc hreq
            (by simpa using fun q hq => hinj_r x hx j q hq)
          simp only [List.append_nil] at hnotin
          exact absurd (List.mem_map.2 ⟨y, hy, hyr⟩) hnotin
      · have hnotin : x.1 ∉ (run H runs[j].1 {} runs[j].2).log.map (·.request) := by
          rcases verdictOf_notRun hv with ho | ⟨_, hc⟩
          · exact declined_across_restarts runs[k].2 runs[j].2 hp ho hreq (hnonce k j (Ne.symm hjk))
              (hinj_f k j (Ne.symm hjk)) (fun q hq => hinj_r x hx k q hq)
          · exact shutdown_across_restarts runs[k].2 runs[j].2 hp hc hreq (hnonce k j (Ne.symm hjk))
              (hinj_f k j (Ne.symm hjk)) (fun q hq => hinj_r x hx k q hq)
        exact absurd (List.mem_map.2 ⟨y, hy, hyr⟩) hnotin

end NCP2
