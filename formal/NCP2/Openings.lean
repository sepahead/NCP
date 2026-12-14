/-
Openings and their nonces (spec 7.1 and 7.7, property 1, assumption A4).

The first exchange of every history is the acceptance of an `open` input, and its response carries
the nonce of that input. So two runs whose `open` inputs have different nonces have different first
responses, and `Chain.shared_prefix` then shows that they admit no common request after `open`.
-/
import NCP2.Client

namespace NCP2

variable {H : Frame → Id} {app : App}

/-- A step that starts the history from an empty one accepts an `open`, and the response carries
the nonce of the step's behavior. -/
theorem step_head {o : Owner} (hinv : Inv H o) (hempty : o.log = []) (r : Request) (b : Behavior)
    (x : Exchange) (hx : (step H app o r b).1.log.head? = some x) :
    x.request = r ∧ r.op = .openSession ∧
      ∃ bd, x.response = reply H r .ok none (.opened bd b.nonce) := by
  have hnone : o.session = none := by
    rcases hinv with ⟨hs, _, _⟩ | ⟨s, y, _, hc, _⟩
    · exact hs
    · exact absurd hempty hc.ne_nil
  unfold step at hx
  split at hx
  · simp [hempty] at hx
  rw [hnone] at hx
  simp only at hx
  unfold openStep at hx
  split at hx
  · split at hx
    · split at hx
      · simp [hempty] at hx
      · split at hx
        · split at hx
          · simp [hempty] at hx
          · simp only [List.head?_cons, Option.some.injEq] at hx
            subst hx
            rename_i hop _ _ bd _ _
            exact ⟨rfl, hop, bd, rfl⟩
        all_goals simp [hempty] at hx
    · simp [hempty] at hx
  · simp [hempty] at hx

/-- The first exchange of a history either was there before, or is the acceptance of an `open`
input whose nonce its response carries. -/
theorem run_head {o : Owner} (hinv : Inv H o) (inputs : List Input) (x : Exchange)
    (hx : (run H app o inputs).log.head? = some x) :
    o.log.head? = some x ∨
      ∃ r b bd, Input.req r b ∈ inputs ∧ r.op = .openSession ∧ x.request = r ∧
        x.response = reply H r .ok none (.opened bd b.nonce) := by
  induction inputs generalizing o with
  | nil => exact Or.inl hx
  | cons i rest ih =>
    rcases ih (inv_apply hinv i) hx with h | ⟨r, b, bd, hmem, hop, hreq, hresp⟩
    · cases i with
      | req r b =>
        by_cases hempty : o.log = []
        · obtain ⟨hreq, hop, bd, hresp⟩ := step_head hinv hempty r b x h
          exact Or.inr ⟨r, b, bd, by simp, hop, hreq, hresp⟩
        · obtain ⟨t, ht⟩ := step_log_prefix (H := H) (app := app) hinv r b
          left
          rw [← h]
          show o.log.head? = (step H app o r b).1.log.head?
          rw [← ht]
          cases hl : o.log with
          | nil => exact absurd hl hempty
          | cons a l => rfl
      | stop => exact Or.inl h
    · exact Or.inr ⟨r, b, bd, List.mem_cons_of_mem _ hmem, hop, hreq, hresp⟩

/-- The first exchange of every history from a new owner is the acceptance of an `open` input,
and its response body carries the nonce of that input. -/
theorem history_head (inputs : List Input) (x : Exchange)
    (hx : (run H app {} inputs).log.head? = some x) :
    ∃ r b bd, Input.req r b ∈ inputs ∧ r.op = .openSession ∧ x.request = r ∧
      x.response.body = .opened bd b.nonce := by
  rcases run_head (H := H) (app := app) inv_init inputs x hx with h | ⟨r, b, bd, hmem, hop, hreq, hresp⟩
  · simp at h
  · exact ⟨r, b, bd, hmem, hop, hreq, by rw [hresp]; rfl⟩

/-- The first exchange of every history from a new owner has outcome `ok`. -/
theorem history_head_ok (inputs : List Input) (x : Exchange)
    (hx : (run H app {} inputs).log.head? = some x) :
    x.response.outcome = .ok := by
  rcases run_head (H := H) (app := app) inv_init inputs x hx with h | ⟨r, b, bd, _, _, _, hresp⟩
  · simp at h
  · rw [hresp]; rfl

/-- Two runs whose `open` inputs never share a nonce have different first responses. -/
theorem openings_head_ne {app₁ app₂ : App} {in₁ in₂ : List Input}
    (hnonce : ∀ r₁ b₁ r₂ b₂, Input.req r₁ b₁ ∈ in₁ → Input.req r₂ b₂ ∈ in₂ →
      r₁.op = .openSession → r₂.op = .openSession → b₁.nonce ≠ b₂.nonce)
    {x₁ x₂ : Exchange}
    (h₁ : (run H app₁ {} in₁).log.head? = some x₁)
    (h₂ : (run H app₂ {} in₂).log.head? = some x₂) :
    x₁.response ≠ x₂.response := by
  obtain ⟨q₁, b₁, bd₁, hm₁, hop₁, -, hb₁⟩ := history_head (H := H) (app := app₁) in₁ x₁ h₁
  obtain ⟨q₂, b₂, bd₂, hm₂, hop₂, -, hb₂⟩ := history_head (H := H) (app := app₂) in₂ x₂ h₂
  intro heq
  have hbody : x₁.response.body = x₂.response.body := congrArg (·.body) heq
  rw [hb₁, hb₂] at hbody
  injection hbody with _ hn
  exact hnonce q₁ b₁ q₂ b₂ hm₁ hm₂ hop₁ hop₂ hn

/-- Two runs whose `open` inputs never share a nonce admit no common request except `open`. -/
theorem openings_disjoint_apps {app₁ app₂ : App} (in₁ in₂ : List Input)
    (hnonce : ∀ r₁ b₁ r₂ b₂, Input.req r₁ b₁ ∈ in₁ → Input.req r₂ b₂ ∈ in₂ →
      r₁.op = .openSession → r₂.op = .openSession → b₁.nonce ≠ b₂.nonce)
    (hinj : ∀ f ∈ frames (run H app₁ {} in₁).log, ∀ g ∈ frames (run H app₂ {} in₂).log,
      H f = H g → f = g) :
    ∀ r ∈ (run H app₁ {} in₁).log.map (·.request),
      r ∈ (run H app₂ {} in₂).log.map (·.request) → r.seq = 0 := by
  intro r hr₁ hr₂
  rcases run_chain (H := H) (app := app₁) in₁ with e₁ | ⟨y₁, hc₁⟩
  · rw [e₁] at hr₁; simp at hr₁
  rcases run_chain (H := H) (app := app₂) in₂ with e₂ | ⟨y₂, hc₂⟩
  · rw [e₂] at hr₂; simp at hr₂
  obtain ⟨a, ha, rfl⟩ := List.mem_map.1 hr₁
  obtain ⟨b, hb, hab⟩ := List.mem_map.1 hr₂
  obtain ⟨i, hi, rfl⟩ := List.getElem_of_mem ha
  obtain ⟨j, hj, rfl⟩ := List.getElem_of_mem hb
  have hsi := hc₁.seq_index i hi
  have hsj := hc₂.seq_index j hj
  have hij : i = j := by rw [← hsi, ← hsj, hab]
  subst hij
  rw [hsi]
  rcases Nat.eq_zero_or_pos i with h0 | hpos
  · exact h0
  · exfalso
    obtain ⟨k, rfl⟩ : ∃ k, i = k + 1 := ⟨i - 1, by omega⟩
    have hroot := hc₁.shared_prefix hc₂ hinj k hi hj hab.symm
    have h₁ : (run H app₁ {} in₁).log.head? = some ((run H app₁ {} in₁).log[0]'(by omega)) := by
      rw [List.head?_eq_getElem?, List.getElem?_eq_getElem (by omega)]
    have h₂ : (run H app₂ {} in₂).log.head? = some ((run H app₂ {} in₂).log[0]'(by omega)) := by
      rw [List.head?_eq_getElem?, List.getElem?_eq_getElem (by omega)]
    exact openings_head_ne hnonce h₁ h₂ hroot

/-- A request that got `shutdown` in one run is never admitted in another run whose `open` inputs
do not share a nonce with the first run's. -/
theorem shutdown_across_restarts {app₁ app₂ : App} (in₁ in₂ : List Input)
    {p : Response} {r : Request}
    (hp : p ∈ responses H app₁ {} in₁) (hs : p.code = some .shutdown) (hreq : p.request = H (.req r))
    (hnonce : ∀ r₁ b₁ r₂ b₂, Input.req r₁ b₁ ∈ in₁ → Input.req r₂ b₂ ∈ in₂ →
      r₁.op = .openSession → r₂.op = .openSession → b₁.nonce ≠ b₂.nonce)
    (hinj_f : ∀ f ∈ frames (run H app₁ {} in₁).log, ∀ g ∈ frames (run H app₂ {} in₂).log,
      H f = H g → f = g)
    (hinj_r : ∀ q ∈ requests in₁, H (.req q) = H (.req r) → q = r) :
    r ∉ (run H app₂ {} in₂).log.map (·.request) := by
  obtain ⟨z, hz, h_ack⟩ := responses_shutdown_ack inv_init in₁ hp hs hreq hinj_r
  rcases run_chain (H := H) (app := app₁) in₁ with e₁ | ⟨y₁, hc₁⟩
  · rw [e₁] at hz; cases hz
  rcases run_chain (H := H) (app := app₂) in₂ with e₂ | ⟨y₂, hc₂⟩
  · simp [e₂]
  have hp₁ : 0 < (run H app₁ {} in₁).log.length := by
    have := hc₁.ne_nil; cases h : (run H app₁ {} in₁).log <;> simp_all
  have hp₂ : 0 < (run H app₂ {} in₂).log.length := by
    have := hc₂.ne_nil; cases h : (run H app₂ {} in₂).log <;> simp_all
  have h₁ : (run H app₁ {} in₁).log.head? = some ((run H app₁ {} in₁).log[0]'hp₁) := by
    rw [List.head?_eq_getElem?, List.getElem?_eq_getElem hp₁]
  have h₂ : (run H app₂ {} in₂).log.head? = some ((run H app₂ {} in₂).log[0]'hp₂) := by
    rw [List.head?_eq_getElem?, List.getElem?_eq_getElem hp₂]
  exact hc₁.ack_disjoint hc₂ hinj_f (openings_head_ne hnonce h₁ h₂) hz h_ack

/-- A request that was declined in one run is never admitted in another run whose `open` inputs
do not share a nonce with the first run's. -/
theorem declined_across_restarts {app₁ app₂ : App} (in₁ in₂ : List Input)
    {p : Response} {r : Request}
    (hp : p ∈ responses H app₁ {} in₁) (hd : p.outcome = .declined) (hreq : p.request = H (.req r))
    (hnonce : ∀ r₁ b₁ r₂ b₂, Input.req r₁ b₁ ∈ in₁ → Input.req r₂ b₂ ∈ in₂ →
      r₁.op = .openSession → r₂.op = .openSession → b₁.nonce ≠ b₂.nonce)
    (hinj_f : ∀ f ∈ frames (run H app₁ {} in₁).log, ∀ g ∈ frames (run H app₂ {} in₂).log,
      H f = H g → f = g)
    (hinj_r : ∀ q ∈ requests in₁, H (.req q) = H (.req r) → q = r) :
    r ∉ (run H app₂ {} in₂).log.map (·.request) := by
  have hlog : ∀ q ∈ (run H app₁ {} in₁).log.map (·.request), H (.req q) = H (.req r) → q = r := by
    intro q hq hqh
    obtain ⟨x, hx, rfl⟩ := List.mem_map.1 hq
    rcases run_log_sub (H := H) (app := app₁) (o := {}) in₁ x hx with h | h
    · simp at h
    · exact hinj_r _ h hqh
  obtain ⟨x, hx, hxr, hxp, _⟩ :=
    kept_is_final inv_init in₁ [] hp (responses_keepable inv_init in₁ hp (Or.inr hd)) hreq
      (by simpa using hlog)
  simp only [List.append_nil] at hx
  intro hr₂
  have hr₁ : r ∈ (run H app₁ {} in₁).log.map (·.request) := List.mem_map.2 ⟨x, hx, hxr⟩
  have hseq0 : r.seq = 0 := openings_disjoint_apps in₁ in₂ hnonce hinj_f r hr₁ hr₂
  rcases run_chain (H := H) (app := app₁) in₁ with e₁ | ⟨y₁, hc₁⟩
  · rw [e₁] at hx; cases hx
  obtain ⟨i, hi, rfl⟩ := List.getElem_of_mem hx
  have hi0 : i = 0 := by rw [← hc₁.seq_index i hi, hxr, hseq0]
  subst hi0
  have hhead : (run H app₁ {} in₁).log.head? = some ((run H app₁ {} in₁).log[0]'hi) := by
    rw [List.head?_eq_getElem?, List.getElem?_eq_getElem hi]
  have hok := history_head_ok (H := H) (app := app₁) in₁ _ hhead
  rw [hxp, hd] at hok
  cases hok

end NCP2
