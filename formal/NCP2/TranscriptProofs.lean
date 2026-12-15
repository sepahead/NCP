import NCP2.Transcript
import NCP2.Owner

namespace NCP2

variable {H : Frame → Id} {app : App}

theorem scan_snoc (xs : List Exchange) (x : Exchange) :
    scan H (xs ++ [x]) = scanStep H (scan H xs) x := by
  simp [scan, List.foldl_append]

private theorem snoc_induction {motive : List Exchange → Prop} (xs : List Exchange)
    (nil : motive []) (snoc : ∀ xs x, motive xs → motive (xs ++ [x])) : motive xs := by
  rw [← List.reverse_reverse xs]
  generalize xs.reverse = ys
  induction ys with
  | nil => exact nil
  | cons x ys ih => simpa using snoc ys.reverse x ih

theorem scan_fresh {xs : List Exchange} (h : scan H xs = .fresh) : xs = [] := by
  induction xs using snoc_induction with
  | nil => rfl
  | snoc xs x _ =>
    rw [scan_snoc] at h
    simp only [scanStep] at h
    split at h
    next matched =>
      cases prior : scan H xs with
      | invalid => simp [prior] at h
      | fresh =>
        simp only [prior] at h
        split at h
        next bound nonce opened =>
          split at h
          next accepted => contradiction
          next refused => contradiction
        next malformed => contradiction
      | last bound previous =>
        simp only [prior] at h
        split at h
        next accepted => contradiction
        next refused => contradiction
    next mismatch => contradiction

/-- Each accepted response names its request in all three fields. All exchanges share
the final session and satisfy the admitted outcome and body rules for one bound. -/
theorem scan_sound {xs : List Exchange} {bd : Nat} {y : Exchange}
    (h : scan H xs = .last bd y) :
    Chain H xs y ∧ ∀ x ∈ xs, x.request.protocol = 2 ∧ x.request.session = y.request.session ∧
      x.response.session = x.request.session ∧ x.response.seq = x.request.seq ∧
      admittedBody bd x = true := by
  induction xs using snoc_induction generalizing bd y with
  | nil => cases h
  | snoc xs x ih =>
    rw [scan_snoc] at h
    simp only [scanStep] at h
    split at h
    next fields =>
      obtain ⟨protocol, session, sequence, identity⟩ := fields
      cases prior : scan H xs with
      | invalid => simp [prior] at h
      | fresh =>
        simp only [prior] at h
        have empty := scan_fresh prior
        subst xs
        split at h
        next bound nonce opened =>
          split at h
          next start =>
            cases h
            obtain ⟨operation, ack, zero, body⟩ := start
            refine ⟨.start x operation ack zero identity, ?_⟩
            intro entry member
            obtain rfl := List.mem_singleton.mp member
            exact ⟨protocol, rfl, session, sequence, body⟩
          next refused => contradiction
        next malformed => contradiction
      | last bound previous =>
        simp only [prior] at h
        split at h
        next accepted =>
          cases h
          obtain ⟨sameSession, nextSeq, ack, operation, live, body⟩ := accepted
          obtain ⟨chain, checked⟩ := ih prior
          refine ⟨.extend _ _ _ chain (nextSeq.trans chain.last_seq) ack identity operation live, ?_⟩
          intro entry member
          rcases List.mem_append.mp member with earlier | last
          · rw [sameSession]
            exact checked entry earlier
          · obtain rfl := List.mem_singleton.mp last
            exact ⟨protocol, rfl, session, sequence, body⟩
        next refused => contradiction
    next mismatch => contradiction

/-- The scan state agrees with the owner's kept exchange and negotiated bound. -/
def Tracks (H : Frame → Id) (o : Owner) : Prop :=
  match o.kept with
  | none => scan H o.log = .fresh
  | some y => scan H o.log = .last o.bound y

theorem answer_shape (bound : Nat) (r : Request) (b : Behavior) (hop : r.op ≠ .openSession) :
    let p := answer H app bound r b
    p.session = r.session ∧ p.seq = r.seq ∧ admittedBody bound ⟨r, p⟩ = true := by
  cases operation : r.op with
  | openSession => contradiction
  | ping | close => simp [answer, operation, reply, admittedBody]
  | call name =>
    simp only [answer, operation]
    split
    next unknown => simp [admittedBody, reply, operation]
    next known =>
      split
      next declined =>
        cases b.conflict with
        | true | false => simp [admittedBody, reply, operation]
      next accepted =>
        cases b.result with
        | result _ | error | checkFailure | invalidResult | jsonTooLarge _ | tooLarge _ =>
          simp [admittedBody, reply, operation]

/-- At admission, the owner guards supply every link the scanner checks. -/
theorem tracks_check {o : Owner} {last : Exchange} (valid : Inv H o) (tracked : Tracks H o)
    (r : Request) (b : Behavior) (kept : o.kept = some last) (session : o.session = some r.session)
    (live : o.ended = false) (protocol : r.protocol = 2) (nextSeq : r.seq = o.high + 1)
    (ack : r.ack = some (H (.resp last.response))) (operation : r.op ≠ .openSession) :
    Tracks H (admit o r (answer H app o.bound r b)).1 := by
  rcases valid with ⟨empty, _⟩ | ⟨number, prior, current, chain, saved, high, ended, entries⟩
  · rw [empty] at session
    contradiction
  rw [saved] at kept
  cases kept
  rw [current] at session
  have sameSession := (Option.some.inj session).symm.trans (entries _ chain.last_mem).1.symm
  have predecessorLive : ¬ Ends last := by simpa [ended] using live
  rw [high] at nextSeq
  simp only [Tracks, saved] at tracked
  obtain ⟨responseSession, responseSeq, shape⟩ := answer_shape (H := H) (app := app) o.bound r b operation
  simp only [Tracks, admit, scan_snoc, tracked, scanStep]
  rw [ite_eq_left ⟨protocol, responseSession, responseSeq, answer_request _ _ _⟩]
  exact ite_eq_left ⟨sameSession, nextSeq, ack, operation, predecessorLive, shape⟩

theorem tracks_step {o : Owner} (valid : Inv H o) (tracked : Tracks H o) (r : Request) (b : Behavior) :
    Tracks H (step H app o r b).1 := by
  have effect := step_effect H app o r b
  generalize step H app o r b = result at *
  cases effect with
  | rejected | expired | replay | shutdown => exact tracked
  | opened bound _ _ protocol opening zero ack =>
    simp [Tracks, scan, scanStep, reply, admittedBody, protocol, zero, opening, ack]
  | admitted last kept session _ live protocol nextSeq ack operation =>
    exact tracks_check valid tracked r b kept session live protocol nextSeq ack operation

theorem tracks_run {o : Owner} (hinv : Inv H o) (ht : Tracks H o) (inputs : List Input) :
    Tracks H (run H app o inputs) := by
  induction inputs generalizing o with
  | nil => exact ht
  | cons i rest ih =>
    apply ih (inv_apply hinv i)
    cases i with
    | req r b => exact tracks_step hinv ht r b
    | stop => exact ht

theorem tracks_initial (inputs : List Input) : Tracks H (run H app {} inputs) :=
  tracks_run inv_init rfl inputs

end NCP2
