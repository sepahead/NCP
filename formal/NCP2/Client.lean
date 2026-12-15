/-
What a client can conclude from a response (spec 7.4, 7.5, and 7.7, properties 4 to 6).

The argument is compositional. A network can lose, repeat, delay, or reorder frames, but it cannot
make a response that the owner did not send, under two assumptions: changed frames are detected
(by the digest check, or because the binding is a reliable stream), and no third party sends frames
with valid digests (a digest is not an authentication code; the binding or authenticated frames
authenticate the peer). Under them it is enough to know what each response that the owner sends
says about its history, now and at every later time.
-/
import NCP2.Owner

namespace NCP2

variable {H : Frame → Id} {app : App}

theorem mem_eq_of_nodup_map {α β : Type} {f : α → β} :
    ∀ {xs : List α}, (xs.map f).Nodup → ∀ {x y : α}, x ∈ xs → y ∈ xs → f x = f y → x = y
  | [], _, _, _, hx, _, _ => by cases hx
  | z :: zs, h, x, y, hx, hy, hf => by
    rw [List.map_cons, List.nodup_cons] at h
    have notin : ∀ w ∈ zs, f w ≠ f z := fun w hw hwz => h.1 (hwz ▸ List.mem_map_of_mem hw)
    rcases List.mem_cons.1 hx with rfl | hx' <;> rcases List.mem_cons.1 hy with rfl | hy'
    · rfl
    · exact absurd hf.symm (notin y hy')
    · exact absurd hf (notin x hx')
    · exact mem_eq_of_nodup_map h.2 hx' hy' hf

theorem Chain.seq_nodup {xs : List Exchange} {y : Exchange} (hc : Chain H xs y) :
    (xs.map (·.request.seq)).Nodup := by
  rw [hc.seqs]; exact List.nodup_range

theorem run_append (o : Owner) (a b : List Input) :
    run H app o (a ++ b) = run H app (run H app o a) b := by
  induction a generalizing o with
  | nil => rfl
  | cons i rest ih => exact ih _

/-- The admitted history only grows: every step keeps it as a prefix. -/
theorem step_log_prefix {o : Owner} (hinv : Inv H o) (r : Request) (b : Behavior) :
    o.log <+: (step H app o r b).1.log := by
  have effect := step_effect H app o r b
  generalize step H app o r b = result at *
  cases effect with
  | rejected | expired | replay | shutdown => exact List.prefix_refl _
  | opened _ fresh =>
    rcases hinv with ⟨_, empty, _⟩ | ⟨_, _, current, _⟩
    · simp [empty]
    · rw [fresh] at current
      contradiction
  | admitted => exact ⟨_, rfl⟩

theorem apply_log_prefix {o : Owner} (hinv : Inv H o) (i : Input) :
    o.log <+: (apply H app o i).log := by
  cases i with
  | req r b => exact step_log_prefix hinv r b
  | stop => exact List.prefix_refl _

theorem run_log_prefix {o : Owner} (hinv : Inv H o) (inputs : List Input) :
    o.log <+: (run H app o inputs).log := by
  induction inputs generalizing o with
  | nil => exact List.prefix_refl _
  | cons i rest ih => exact (apply_log_prefix hinv i).trans (ih (inv_apply hinv i))

/-- Every keepable response is the response of an exchange in the history. -/
theorem step_response_logged {o : Owner} (hinv : Inv H o) (r : Request) (b : Behavior)
    (h : Keepable (step H app o r b).2) :
    ∃ x ∈ (step H app o r b).1.log, x.response = (step H app o r b).2 := by
  have effect := step_effect H app o r b
  generalize step H app o r b = result at *
  cases effect with
  | rejected | expired | shutdown => simp [Keepable, reject, reply] at h
  | replay last kept =>
    obtain ⟨chain, _, _⟩ := kept_facts hinv kept
    exact ⟨last, chain.last_mem, rfl⟩
  | opened => exact ⟨_, List.mem_singleton_self _, rfl⟩
  | admitted => exact ⟨_, List.mem_append_right _ (List.mem_singleton_self _), rfl⟩

/-- Every keepable response that the owner sends belongs to an exchange in the history at every
later time. -/
theorem responses_logged {o : Owner} (hinv : Inv H o) (inputs : List Input)
    {p : Response} (hp : p ∈ responses H app o inputs) (hk : Keepable p) :
    ∃ x ∈ (run H app o inputs).log, x.response = p := by
  induction inputs generalizing o with
  | nil => cases hp
  | cons i rest ih =>
    cases i with
    | req r b =>
      rcases List.mem_cons.1 hp with rfl | hp'
      · obtain ⟨z, hz, hzp⟩ := step_response_logged hinv r b hk
        exact ⟨z, (run_log_prefix (inv_step hinv r b) rest).subset hz, hzp⟩
      · exact ih (inv_step hinv r b) hp'
    | stop => exact ih (inv_stop hinv) hp

/-- A response with outcome `ok` or `declined` is keepable: only `ended` responses admit nothing
besides rejections. -/
theorem step_keepable {o : Owner} (hinv : Inv H o) (r : Request) (b : Behavior)
    (h : (step H app o r b).2.outcome = .ok ∨ (step H app o r b).2.outcome = .declined) :
    Keepable (step H app o r b).2 := by
  have effect := step_effect H app o r b
  generalize step H app o r b = result at *
  cases effect with
  | rejected | expired | shutdown => simp [reject, reply] at h
  | replay last kept =>
    obtain ⟨_, _, keepable⟩ := kept_facts hinv kept
    exact keepable
  | opened => simp [Keepable, reply]
  | admitted => exact answer_keepable _ _ _

theorem responses_keepable {o : Owner} (hinv : Inv H o) (inputs : List Input) {p : Response}
    (hp : p ∈ responses H app o inputs) (h : p.outcome = .ok ∨ p.outcome = .declined) :
    Keepable p := by
  induction inputs generalizing o with
  | nil => cases hp
  | cons i rest ih =>
    cases i with
    | req r b =>
      rcases List.mem_cons.1 hp with rfl | hp'
      · exact step_keepable hinv r b h
      · exact ih (inv_step hinv r b) hp'
    | stop => exact ih (inv_stop hinv) hp

/-- Every rejection except `seq_stale` means that the owner has never admitted the request. -/
theorem step_rejected_not_logged {o : Owner} (hinv : Inv H o) (r : Request) (a : Behavior)
    (hrej : (step H app o r a).2.outcome = .rejected)
    (hcode : (step H app o r a).2.code ≠ some .seqStale) :
    r ∉ o.log.map (·.request) := by
  intro hmem
  obtain ⟨x, hx, rfl⟩ := List.mem_map.1 hmem
  rcases hinv with ⟨_, hl, _⟩ | ⟨s, y, hs, hc, hk, hh, _, hl⟩
  · rw [hl] at hx; cases hx
  obtain ⟨hsess, hprot, hkeep⟩ := hl x hx
  have hseqle : x.request.seq ≤ o.high := by
    have hin : x.request.seq ∈ List.range o.log.length := by
      rw [← hc.seqs]; exact List.mem_map_of_mem hx
    have := hc.last_seq
    simp at hin; omega
  have hstep : step H app o x.request a =
      if x.request.seq = o.high then
        (if H (.req x.request) = H (.req y.request) then (o, y.response)
         else (o, reject H x.request .seqConflict))
      else checkThenAdmit H app o (some (H (.resp y.response))) x.request a := by
    unfold step; simp [hprot, hs, hsess, hk]
  rw [hstep] at hrej hcode
  split at hrej
  next sameSeq =>
    split at hrej
    next sameIdentity =>
      obtain ⟨_, _, notRejected, _, _⟩ := hl y hc.last_mem
      exact notRejected hrej
    next differentIdentity =>
      have sameEntry := mem_eq_of_nodup_map hc.seq_nodup hx hc.last_mem (by simp [sameSeq, hh])
      exact differentIdentity (by rw [sameEntry])
  next differentSeq =>
    simp [differentSeq, checkThenAdmit, hseqle, reject, reply] at hcode

/-- For every digest `H`, a delayed copy of an executed request is rejected with `seq_stale` once a
later request has executed. So `seq_stale` says that this frame executed nothing, not that the
request never executed. The requests acknowledge the real identities `H (.resp p0)` and
`H (.resp p1)`, so the run is a correct one for any digest. -/
theorem seqStale_after_execution (H : Frame → Id) :
    let app : App := { known := fun _ => true, opening := fun _ => .accept 65536 }
    let r0 : Request := { protocol := 2, session := 1, seq := 0, op := .openSession, ack := none, body := 0 }
    let p0 := reply H r0 .ok none (.opened 65536 0)
    let r1 : Request :=
      { protocol := 2, session := 1, seq := 1, op := .call 0, ack := some (H (.resp p0)), body := 0 }
    let p1 := reply H r1 .ok none (.result 1)
    let r2 : Request :=
      { protocol := 2, session := 1, seq := 2, op := .call 0, ack := some (H (.resp p1)), body := 1 }
    let o := run H app {} [.req r0 ⟨true, .result 0, 0, false⟩, .req r1 ⟨true, .result 1, 0, false⟩,
                           .req r2 ⟨true, .result 2, 0, false⟩]
    (step H app o r1 ⟨true, .result 1, 0, false⟩).2.code = some .seqStale ∧
      (∃ name, r1.op = .call name) ∧
      ∃ x ∈ o.log, x.request = r1 ∧ Executed x ∧ x.response.outcome = .ok := by
  simp [run, apply, step, openStep, checkThenAdmit, admit, answer, reply, reject, Ends, Executed]

/-- A step adds to the history only the request that it handles. -/
theorem step_log_sub {o : Owner} (r : Request) (b : Behavior) :
    ∀ x ∈ (step H app o r b).1.log, x ∈ o.log ∨ x.request = r := by
  have effect := step_effect H app o r b
  generalize step H app o r b = result at *
  cases effect with
  | rejected | expired | replay | shutdown => exact fun _ member => Or.inl member
  | opened =>
    intro entry member
    obtain rfl := List.mem_singleton.mp member
    exact Or.inr rfl
  | admitted =>
    intro entry member
    rcases List.mem_append.mp member with earlier | latest
    · exact Or.inl earlier
    · obtain rfl := List.mem_singleton.mp latest
      exact Or.inr rfl

/-- The history contains only requests that the owner received. -/
theorem run_log_sub {o : Owner} (inputs : List Input) :
    ∀ x ∈ (run H app o inputs).log, x ∈ o.log ∨ x.request ∈ requests inputs := by
  induction inputs generalizing o with
  | nil => intro x hx; exact Or.inl hx
  | cons i rest ih =>
    cases i with
    | req r b =>
      intro x hx
      rcases ih x hx with h | h
      · rcases step_log_sub r b x h with h' | h'
        · exact Or.inl h'
        · exact Or.inr (by simp [requests, h'])
      · exact Or.inr (by simp [requests, h])
    | stop =>
      intro x hx
      rcases ih x hx with h | h
      · exact Or.inl h
      · exact Or.inr h

/-- Property 4: an `ok` response that the owner sent and that names the identity of the client's
request `r` is the response of exactly one execution of `r`, if no other request in the history
shares `r`'s identity. Under the assumptions in the header, this covers every network. -/
theorem ok_is_own_execution {o : Owner} (hinv : Inv H o) (inputs : List Input)
    {p : Response} {r : Request} (hp : p ∈ responses H app o inputs) (hok : p.outcome = .ok)
    (hreq : p.request = H (.req r))
    (hinj : ∀ q ∈ (run H app o inputs).log.map (·.request), H (.req q) = H (.req r) → q = r) :
    ∃ x ∈ (run H app o inputs).log, x.request = r ∧ x.response = p ∧
      ∀ x' ∈ (run H app o inputs).log, x'.request = r → x' = x := by
  obtain ⟨x, hx, hxp⟩ :=
    responses_logged hinv inputs hp (responses_keepable hinv inputs hp (Or.inl hok))
  rcases inv_run_from (app := app) hinv inputs with ⟨_, hl, _⟩ | ⟨s, y, _, hc, _⟩
  · rw [hl] at hx; cases hx
  have hxr : x.request = r :=
    hinj _ (List.mem_map_of_mem hx) (by rw [← hc.resp_req x hx, hxp, hreq])
  refine ⟨x, hx, hxr, hxp, fun x' hx' hx'r => ?_⟩
  exact mem_eq_of_nodup_map hc.requests_nodup hx' hx (by simp [hx'r, hxr])

/-- A keepable response that the owner sent for request `r` stays the only exchange of `r` in
every later history: the answer to an admitted request never changes. -/
theorem kept_is_final {o : Owner} (hinv : Inv H o) (inputs more : List Input)
    {p : Response} {r : Request} (hp : p ∈ responses H app o inputs) (hk : Keepable p)
    (hreq : p.request = H (.req r))
    (hinj : ∀ q ∈ (run H app o (inputs ++ more)).log.map (·.request),
      H (.req q) = H (.req r) → q = r) :
    ∃ x ∈ (run H app o (inputs ++ more)).log, x.request = r ∧ x.response = p ∧
      ∀ x' ∈ (run H app o (inputs ++ more)).log, x'.request = r → x' = x := by
  obtain ⟨x, hx, hxp⟩ := responses_logged hinv inputs hp hk
  have hlater : x ∈ (run H app o (inputs ++ more)).log := by
    rw [run_append]
    exact (run_log_prefix (inv_run_from hinv inputs) more).subset hx
  rcases inv_run_from (app := app) hinv (inputs ++ more) with ⟨_, hl, _⟩ | ⟨s, y, _, hc, _⟩
  · rw [hl] at hlater; cases hlater
  have hxr : x.request = r :=
    hinj _ (List.mem_map_of_mem hlater) (by rw [← hc.resp_req x hlater, hxp, hreq])
  refine ⟨x, hlater, hxr, hxp, fun x' hx' hx'r => ?_⟩
  exact mem_eq_of_nodup_map hc.requests_nodup hx' hlater (by simp [hx'r, hxr])

/-- Property 5: a request that the owner declined never executes, at any later time. -/
theorem declined_is_final {o : Owner} (hinv : Inv H o) (inputs more : List Input)
    {p : Response} {r : Request} (hp : p ∈ responses H app o inputs) (hd : p.outcome = .declined)
    (hreq : p.request = H (.req r))
    (hinj : ∀ q ∈ (run H app o (inputs ++ more)).log.map (·.request),
      H (.req q) = H (.req r) → q = r) :
    ∀ x ∈ (run H app o (inputs ++ more)).log, x.request = r → ¬ Executed x := by
  intro x hx hxr
  obtain ⟨y, _, _, hyp, huniq⟩ :=
    kept_is_final hinv inputs more hp (responses_keepable hinv inputs hp (Or.inr hd)) hreq hinj
  rw [huniq x hx hxr]
  simp [Executed, hyp, hd]

/-- A shutdown is possible only for the next sequence with the kept acknowledgement. -/
theorem shutdown_facts {o : Owner} (hinv : Inv H o) (r : Request) (b : Behavior)
    (h : (step H app o r b).2.code = some .shutdown) :
    o.stopped = true ∧ (step H app o r b).1 = o ∧
    (step H app o r b).2.request = H (.req r) ∧ r.seq = o.high + 1 ∧
    ∃ last, o.kept = some last ∧ r.ack = some (H (.resp last.response)) := by
  have effect := step_effect H app o r b
  generalize step H app o r b = result at *
  cases effect with
  | rejected code ordinary => exact absurd (Option.some.inj h) ordinary
  | expired | opened => simp [reply] at h
  | replay last kept =>
    obtain ⟨_, _, _, _, noShutdown⟩ := kept_facts hinv kept
    exact absurd h noShutdown
  | admitted =>
    obtain ⟨_, _, noShutdown⟩ := answer_keepable (H := H) (app := app) o.bound r b
    exact absurd h noShutdown
  | shutdown last kept stopped nextSeq ack => exact ⟨stopped, rfl, rfl, nextSeq, last, kept, ack⟩

theorem step_shutdown {o : Owner} (hinv : Inv H o) (r : Request) (b : Behavior)
    (h : (step H app o r b).2.code = some .shutdown) :
    o.stopped = true ∧ (step H app o r b).1 = o ∧ r ∉ o.log.map (·.request) ∧
      (step H app o r b).2.request = H (.req r) := by
  obtain ⟨stopped, unchanged, named, nextSeq, last, kept, _⟩ := shutdown_facts hinv r b h
  obtain ⟨chain, high, _⟩ := kept_facts hinv kept
  refine ⟨stopped, unchanged, ?_, named⟩
  intro admitted
  obtain ⟨entry, member, rfl⟩ := List.mem_map.mp admitted
  have earlier : entry.request.seq ∈ List.range o.log.length := by
    rw [← chain.seqs]
    exact List.mem_map_of_mem member
  rw [List.mem_range, ← chain.last_seq, ← high, nextSeq] at earlier
  exact Nat.lt_irrefl _ earlier

/-- Property 5: a request that got `shutdown` is never admitted, at any later time, if no other
request among the inputs shares its identity. -/
theorem shutdown_is_final {o : Owner} (hinv : Inv H o) (inputs more : List Input)
    {p : Response} {r : Request} (hp : p ∈ responses H app o inputs) (hs : p.code = some .shutdown)
    (hreq : p.request = H (.req r))
    (hinj : ∀ q ∈ requests (inputs ++ more), H (.req q) = H (.req r) → q = r) :
    r ∉ (run H app o (inputs ++ more)).log.map (·.request) := by
  induction inputs generalizing o with
  | nil => cases hp
  | cons i rest ih =>
    cases i with
    | stop =>
      exact ih (inv_stop hinv) hp (fun q hq => hinj q (by simpa [requests] using hq))
    | req r' b =>
      rcases List.mem_cons.1 hp with rfl | hp'
      · obtain ⟨hstop, hsame, hnot, hname⟩ := step_shutdown hinv r' b hs
        have hr : r' = r := hinj r' (by simp [requests]) (by rw [← hname, hreq])
        subst hr
        show r' ∉ (run H app (apply H app o (.req r' b)) (rest ++ more)).log.map (·.request)
        simp only [apply, hsame]
        rw [(stopped_run (H := H) (app := app) hstop (rest ++ more)).2]
        exact hnot
      · exact ih (inv_step hinv r' b) hp' (fun q hq => hinj q (by simp [requests, hq]))

/-- A `shutdown` step answers a request that acknowledges the kept response in the owner's
history. -/
theorem step_shutdown_ack {o : Owner} (hinv : Inv H o) (r : Request) (b : Behavior)
    (h : (step H app o r b).2.code = some .shutdown) :
    ∃ y ∈ o.log, r.ack = some (H (.resp y.response)) := by
  obtain ⟨_, _, _, _, last, kept, ack⟩ := shutdown_facts hinv r b h
  obtain ⟨chain, _, _⟩ := kept_facts hinv kept
  exact ⟨last, chain.last_mem, ack⟩

/-- A request that got `shutdown` during a run acknowledged a response in that run's history. -/
theorem responses_shutdown_ack {o : Owner} (hinv : Inv H o) (inputs : List Input)
    {p : Response} {r : Request} (hp : p ∈ responses H app o inputs)
    (hs : p.code = some .shutdown) (hreq : p.request = H (.req r))
    (hinj : ∀ q ∈ requests inputs, H (.req q) = H (.req r) → q = r) :
    ∃ y ∈ (run H app o inputs).log, r.ack = some (H (.resp y.response)) := by
  induction inputs generalizing o with
  | nil => cases hp
  | cons i rest ih =>
    cases i with
    | stop =>
      exact ih (inv_stop hinv) hp (fun q hq => hinj q (by simpa [requests] using hq))
    | req r' b =>
      rcases List.mem_cons.1 hp with rfl | hp'
      · obtain ⟨_, _, _, hname⟩ := step_shutdown hinv r' b hs
        have hr : r' = r := hinj r' (by simp [requests]) (by rw [← hname, hreq])
        subst hr
        obtain ⟨y, hy, h_ack⟩ := step_shutdown_ack hinv r' b hs
        have hy' : y ∈ (step H app o r' b).1.log := (step_log_prefix hinv r' b).subset hy
        exact ⟨y, (run_log_prefix (inv_step hinv r' b) rest).subset hy', h_ack⟩
      · exact ih (inv_step hinv r' b) hp' (fun q hq => hinj q (by simp [requests, hq]))

/-- A sent response has a specific producing step. The prefix stops before that step. -/
theorem response_step {o : Owner} (inputs : List Input) {p : Response}
    (hp : p ∈ responses H app o inputs) :
    ∃ pre r b post, inputs = pre ++ .req r b :: post ∧
      (step H app (run H app o pre) r b).2 = p := by
  induction inputs generalizing o with
  | nil => cases hp
  | cons i rest ih =>
    have later (h : p ∈ responses H app (apply H app o i) rest) :
        ∃ pre r b post, i :: rest = pre ++ .req r b :: post ∧
          (step H app (run H app o pre) r b).2 = p := by
      obtain ⟨pre, r, b, post, rfl, he⟩ := ih h
      exact ⟨i :: pre, r, b, post, rfl, he⟩
    cases i with
    | stop => exact later hp
    | req r b =>
      rcases List.mem_cons.1 hp with rfl | h
      · exact ⟨[], r, b, rest, rfl, rfl⟩
      · exact later h

theorem step_rejection_names {o : Owner} (hinv : Inv H o) (r : Request) (b : Behavior)
    (h : (step H app o r b).2.outcome = .rejected) :
    (step H app o r b).2.request = H (.req r) := by
  have effect := step_effect H app o r b
  generalize step H app o r b = result at *
  cases effect with
  | rejected => rfl
  | expired | shutdown | opened => contradiction
  | replay last kept =>
    obtain ⟨_, _, notRejected, _, _⟩ := kept_facts hinv kept
    exact absurd h notRejected
  | admitted => exact absurd h (answer_keepable _ _ _).1

/-- An owner with a session and the end flag keeps its history even through further stops. -/
theorem ended_run {o : Owner} {s : Nat} (hs : o.session = some s)
    (he : o.ended = true) (inputs : List Input) : (run H app o inputs).log = o.log := by
  induction inputs generalizing o with
  | nil => rfl
  | cons i rest ih =>
    cases i with
    | stop => exact ih (o := { o with stopped := true }) hs he
    | req r b =>
      have same : (step H app o r b).1 = o := by
        have effect := step_effect H app o r b
        generalize step H app o r b = result at *
        cases effect with
        | rejected | expired | replay | shutdown => rfl
        | opened _ fresh => rw [hs] at fresh; contradiction
        | admitted _ _ _ _ live => rw [he] at live; contradiction
      simp only [run, apply, same]
      exact ih hs he

end NCP2
