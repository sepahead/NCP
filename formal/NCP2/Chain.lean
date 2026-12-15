/-
The accepted history of a session is a hash chain (spec 7.7, properties 2, 3, and 8).
-/
import NCP2.Model

namespace NCP2

variable (H : Frame → Id)

/-- The request and response frames of a list of exchanges. -/
def frames (xs : List Exchange) : List Frame :=
  xs.flatMap fun x => [.req x.request, .resp x.response]

/-- `Chain H xs y`: `xs` starts with `open` and `y` is its last exchange. Each later request carries the next sequence number and acknowledges the identity of the
response before it; each response names the identity of its request; and nothing follows an
exchange that ends the session. The relation alone does not check sessions, protocol
versions, outcomes or response bodies. See `TranscriptSound` for those checks. -/
inductive Chain : List Exchange → Exchange → Prop
  | start (x : Exchange)
      (hop : x.request.op = .openSession) (h_ack : x.request.ack = none)
      (hseq : x.request.seq = 0) (hreq : x.response.request = H (.req x.request)) :
      Chain [x] x
  | extend (xs : List Exchange) (y x : Exchange) (hc : Chain xs y)
      (hseq : x.request.seq = xs.length)
      (h_ack : x.request.ack = some (H (.resp y.response)))
      (hreq : x.response.request = H (.req x.request))
      (hop : x.request.op ≠ .openSession)
      (hlive : ¬ Ends y) :
      Chain (xs ++ [x]) x

variable {H}

theorem frames_append (xs ys : List Exchange) : frames (xs ++ ys) = frames xs ++ frames ys := by
  simp [frames, List.flatMap_append]

theorem Chain.last_frames {xs : List Exchange} {y : Exchange} (hc : Chain H xs y) :
    Frame.req y.request ∈ frames xs ∧ Frame.resp y.response ∈ frames xs := by
  cases hc <;> simp [frames]

theorem Chain.last_req {xs : List Exchange} {y : Exchange} (hc : Chain H xs y) :
    y.response.request = H (.req y.request) := by
  cases hc <;> assumption

theorem Chain.ne_nil {xs : List Exchange} {y : Exchange} (hc : Chain H xs y) : xs ≠ [] := by
  cases hc <;> simp

theorem Chain.getLast {xs : List Exchange} {y : Exchange} (hc : Chain H xs y) :
    xs.getLast? = some y := by
  cases hc <;> simp

/-- Properties 1 and 2: the sequence numbers of the accepted requests are 0, 1, 2, ..., so each
sequence number, and hence each request, is admitted at most once and without gaps. -/
theorem Chain.seqs {xs : List Exchange} {y : Exchange} (hc : Chain H xs y) :
    xs.map (·.request.seq) = List.range xs.length := by
  induction hc with
  | start x _ _ hseq _ => simp [hseq]
  | extend xs y x _ hseq _ _ _ _ ih => simp [List.range_succ, ih, hseq]

theorem Chain.requests_nodup {xs : List Exchange} {y : Exchange} (hc : Chain H xs y) :
    (xs.map (·.request)).Nodup := by
  have h := hc.seqs
  have hn : (xs.map (·.request.seq)).Nodup := by rw [h]; exact List.nodup_range
  rw [show xs.map (·.request.seq) = (xs.map (·.request)).map (·.seq) by simp] at hn
  exact List.Pairwise.of_map (·.seq) (fun a b h hab => h (by rw [hab])) hn

private theorem exchange_eq {x y : Exchange} (hq : x.request = y.request)
    (hp : x.response = y.response) : x = y := by
  cases x; cases y; simp_all

/-- Property 8: the identity of the last response commits to the whole accepted history. If `H`
has no collision among the frames of two histories, equal identities of their last responses
imply equal histories. -/
theorem Chain.unique {xs ys : List Exchange} {x y : Exchange}
    (hx : Chain H xs x) (hy : Chain H ys y)
    (hinj : ∀ f ∈ frames xs, ∀ g ∈ frames ys, H f = H g → f = g)
    (h : H (.resp x.response) = H (.resp y.response)) : xs = ys := by
  induction hx generalizing ys y with
  | start x hop h_ack hseq hreq =>
    have hp : x.response = y.response := by
      have := hinj _ (by simp [frames]) _ hy.last_frames.2 h
      injection this
    have hq : x.request = y.request := by
      have hrid : H (.req x.request) = H (.req y.request) := by
        rw [← hreq, ← hy.last_req, hp]
      have := hinj _ (by simp [frames]) _ hy.last_frames.1 hrid
      injection this
    cases hy with
    | start => simp [exchange_eq hq hp]
    | extend ys' w y' _ _ h_ack' _ _ _ => rw [← hq, h_ack] at h_ack'; cases h_ack'
  | extend xs z x hc hseq h_ack hreq hop hlive ih =>
    have hxmem : Frame.req x.request ∈ frames (xs ++ [x]) ∧
        Frame.resp x.response ∈ frames (xs ++ [x]) := by simp [frames]
    have hp : x.response = y.response := by
      have := hinj _ hxmem.2 _ hy.last_frames.2 h
      injection this
    have hq : x.request = y.request := by
      have hrid : H (.req x.request) = H (.req y.request) := by
        rw [← hreq, ← hy.last_req, hp]
      have := hinj _ hxmem.1 _ hy.last_frames.1 hrid
      injection this
    cases hy with
    | start _ _ h_ack' _ _ => rw [← hq, h_ack] at h_ack'; cases h_ack'
    | extend ys' w y' hc' _ h_ack' _ _ _ =>
      rw [← hq, h_ack] at h_ack'
      injection h_ack' with hzw
      have hsub : ∀ f ∈ frames xs, ∀ g ∈ frames ys', H f = H g → f = g := by
        intro f hf g hg
        exact hinj f (by simp [frames_append, hf]) g (by simp [frames_append, hg])
      rw [ih hc' hsub hzw, exchange_eq hq hp]

theorem Chain.getElem_last {xs : List Exchange} {y : Exchange} (hc : Chain H xs y)
    (h : xs.length - 1 < xs.length) : xs[xs.length - 1] = y := by
  cases hc <;> simp

/-- Property 3, by position: request `i + 1` acknowledges the identity of response `i`. -/
theorem Chain.ack_index {xs : List Exchange} {y : Exchange} (hc : Chain H xs y) :
    ∀ (i : Nat) (h : i + 1 < xs.length), xs[i + 1].request.ack = some (H (.resp xs[i].response)) := by
  induction hc with
  | start x _ _ _ _ => intro i h; simp at h
  | extend xs y x hc _ h_ack _ _ _ ih =>
    intro i h
    simp only [List.length_append, List.length_singleton] at h
    by_cases hi : i + 1 < xs.length
    · rw [List.getElem_append_left hi, List.getElem_append_left (by omega)]
      exact ih i hi
    · have hi' : i + 1 = xs.length := by omega
      have hlast : xs[i]'(by omega) = y := by
        have := hc.getElem_last (by have := hc.ne_nil; cases xs <;> simp_all)
        simpa [show xs.length - 1 = i by omega] using this
      have e1 : (xs ++ [x])[i + 1] = x := by simp [hi']
      have e2 : (xs ++ [x])[i] = y := by rw [List.getElem_append_left (by omega)]; exact hlast
      rw [e1, e2, h_ack]

/-- Rule 7.3.8, by position: no exchange before the last ends the session. -/
theorem Chain.live_index {xs : List Exchange} {y : Exchange} (hc : Chain H xs y) :
    ∀ (i : Nat) (h : i + 1 < xs.length), ¬ Ends xs[i] := by
  induction hc with
  | start x _ _ _ _ => intro i h; simp at h
  | extend xs y x hc _ _ _ _ hlive ih =>
    intro i h
    simp only [List.length_append, List.length_singleton] at h
    rw [List.getElem_append_left (by omega)]
    by_cases hi : i + 1 < xs.length
    · exact ih i hi
    · have hlast : xs[i]'(by omega) = y := by
        have := hc.getElem_last (by have := hc.ne_nil; cases xs <;> simp_all)
        simpa [show xs.length - 1 = i by omega] using this
      rw [hlast]; exact hlive

/-- The request at position `i` of a chain has the sequence number `i`. -/
theorem Chain.seq_index {xs : List Exchange} {y : Exchange} (hc : Chain H xs y)
    (i : Nat) (h : i < xs.length) : (xs[i]'h).request.seq = i := by
  have := congrArg (·[i]?) hc.seqs
  simp [h] at this
  exact this

theorem frames_mem_req {xs : List Exchange} {x : Exchange} (h : x ∈ xs) :
    Frame.req x.request ∈ frames xs :=
  List.mem_flatMap.2 ⟨x, h, by simp⟩

theorem frames_mem_resp {xs : List Exchange} {x : Exchange} (h : x ∈ xs) :
    Frame.resp x.response ∈ frames xs :=
  List.mem_flatMap.2 ⟨x, h, by simp⟩

/-- Each response of a chain names the identity of its request. -/
theorem Chain.resp_req {xs : List Exchange} {y : Exchange} (hc : Chain H xs y) :
    ∀ x ∈ xs, x.response.request = H (.req x.request) := by
  induction hc with
  | start x _ _ _ hreq => intro z hz; simp at hz; subst hz; exact hreq
  | extend xs y x _ _ _ hreq _ _ ih =>
    intro z hz
    rcases List.mem_append.1 hz with hz | hz
    · exact ih z hz
    · simp at hz; subst hz; exact hreq

/-- Two hash chains that admit the same request after `open` have the same `open` response: each
request names the response before it, and each response names its request, down to `open`. If
`H` has no collision among the frames of the two chains, two openings whose `open` responses
differ, for example by their nonces, share no admitted request after `open` (property 1). -/
theorem Chain.shared_prefix {xs ys : List Exchange} {x y : Exchange}
    (hx : Chain H xs x) (hy : Chain H ys y)
    (hinj : ∀ f ∈ frames xs, ∀ g ∈ frames ys, H f = H g → f = g) :
    ∀ (i : Nat) (h₁ : i + 1 < xs.length) (h₂ : i + 1 < ys.length),
      (xs[i + 1]'h₁).request = (ys[i + 1]'h₂).request →
      (xs[0]'(by omega)).response = (ys[0]'(by omega)).response := by
  intro i
  induction i with
  | zero =>
    intro h₁ h₂ heq
    have a₁ := hx.ack_index 0 h₁
    have a₂ := hy.ack_index 0 h₂
    have hid : H (.resp (xs[0]'(by omega)).response) = H (.resp (ys[0]'(by omega)).response) := by
      have := a₁.symm.trans ((congrArg (·.ack) heq).trans a₂)
      injection this
    have := hinj _ (frames_mem_resp (List.getElem_mem (by omega))) _
      (frames_mem_resp (List.getElem_mem (by omega))) hid
    injection this
  | succ k ih =>
    intro h₁ h₂ heq
    have a₁ := hx.ack_index (k + 1) h₁
    have a₂ := hy.ack_index (k + 1) h₂
    have hid : H (.resp (xs[k + 1]'(by omega)).response) =
        H (.resp (ys[k + 1]'(by omega)).response) := by
      have := a₁.symm.trans ((congrArg (·.ack) heq).trans a₂)
      injection this
    have hresp : (xs[k + 1]'(by omega)).response = (ys[k + 1]'(by omega)).response := by
      have := hinj _ (frames_mem_resp (List.getElem_mem (by omega))) _
        (frames_mem_resp (List.getElem_mem (by omega))) hid
      injection this
    have hreq : (xs[k + 1]'(by omega)).request = (ys[k + 1]'(by omega)).request := by
      have r₁ := hx.resp_req (xs[k + 1]'(by omega)) (List.getElem_mem (by omega))
      have r₂ := hy.resp_req (ys[k + 1]'(by omega)) (List.getElem_mem (by omega))
      have hid' : H (.req (xs[k + 1]'(by omega)).request) =
          H (.req (ys[k + 1]'(by omega)).request) := by
        rw [← r₁, ← r₂, hresp]
      have := hinj _ (frames_mem_req (List.getElem_mem (by omega))) _
        (frames_mem_req (List.getElem_mem (by omega))) hid'
      injection this
    exact ih (by omega) (by omega) hreq

/-- The first exchange of a chain is an `open` with no acknowledgement. -/
theorem Chain.head_ack_none {xs : List Exchange} {x : Exchange} (hc : Chain H xs x) :
    (xs[0]'(by have := hc.ne_nil; cases xs <;> simp_all)).request.ack = none := by
  induction hc with
  | start _ _ h_ack _ _ => exact h_ack
  | extend xs y x hc _ _ _ _ _ ih =>
    have hpos : 0 < xs.length := by have := hc.ne_nil; cases xs <;> simp_all
    rw [List.getElem_append_left hpos]
    exact ih

/-- A request that acknowledges a response of one chain is never admitted in another chain whose
first response differs, if `H` has no collision among the frames of the two chains. -/
theorem Chain.ack_disjoint {xs ys : List Exchange} {x y : Exchange}
    (hx : Chain H xs x) (hy : Chain H ys y)
    (hinj : ∀ f ∈ frames xs, ∀ g ∈ frames ys, H f = H g → f = g)
    (hhead : (xs[0]'(by have := hx.ne_nil; cases xs <;> simp_all)).response ≠
      (ys[0]'(by have := hy.ne_nil; cases ys <;> simp_all)).response)
    {r : Request} {z : Exchange} (hz : z ∈ xs) (h_ack : r.ack = some (H (.resp z.response))) :
    r ∉ ys.map (·.request) := by
  intro hmem
  obtain ⟨w, hw, hwr⟩ := List.mem_map.1 hmem
  obtain ⟨j, hj, rfl⟩ := List.getElem_of_mem hw
  cases j with
  | zero =>
    have hnone := hy.head_ack_none
    rw [hwr, h_ack] at hnone
    cases hnone
  | succ k =>
    have ha := hy.ack_index k hj
    rw [hwr, h_ack] at ha
    injection ha with hid
    have hresp : z.response = (ys[k]'(by omega)).response := by
      have := hinj _ (frames_mem_resp hz) _ (frames_mem_resp (List.getElem_mem (by omega))) hid
      injection this
    have hreq : z.request = (ys[k]'(by omega)).request := by
      have hid' : H (.req z.request) = H (.req (ys[k]'(by omega)).request) := by
        rw [← hx.resp_req z hz, ← hy.resp_req _ (List.getElem_mem (by omega)), hresp]
      have := hinj _ (frames_mem_req hz) _ (frames_mem_req (List.getElem_mem (by omega))) hid'
      injection this
    obtain ⟨m, hm, rfl⟩ := List.getElem_of_mem hz
    have hmk : m = k := by
      have hsm := hx.seq_index m hm
      have hsk := hy.seq_index k (by omega)
      rw [← hsm, ← hsk, hreq]
    subst hmk
    cases m with
    | zero => exact hhead hresp
    | succ m' => exact hhead (hx.shared_prefix hy hinj m' hm (by omega) hreq)

end NCP2
