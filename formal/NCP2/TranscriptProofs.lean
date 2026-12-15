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
    repeat' split at h
    all_goals contradiction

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
    · rename_i fields
      obtain ⟨prot, sess, seq, req⟩ := fields
      split at h
      · contradiction
      · rename_i fresh
        have empty := scan_fresh fresh
        subst xs
        split at h
        · split at h
          · rename_i start
            cases h
            obtain ⟨hop, ack, zero, body⟩ := start
            refine ⟨.start x hop ack zero req, ?_⟩
            intro z hz
            obtain rfl := List.mem_singleton.1 hz
            exact ⟨prot, rfl, sess, seq, body⟩
          · contradiction
        · contradiction
      · rename_i bound prev hp
        split at h
        · rename_i next
          cases h
          obtain ⟨same, succ, ack, hop, live, body⟩ := next
          obtain ⟨hc, good⟩ := ih hp
          refine ⟨.extend _ _ _ hc (succ.trans hc.last_seq) ack req hop live, ?_⟩
          intro z hz
          rcases List.mem_append.1 hz with hz | hz
          · rw [same]
            exact good z hz
          · obtain rfl := List.mem_singleton.1 hz
            exact ⟨prot, rfl, sess, seq, body⟩
        · contradiction
    · contradiction

/-- The scan state agrees with the owner's kept exchange and negotiated bound. -/
def Tracks (H : Frame → Id) (o : Owner) : Prop :=
  match o.kept with
  | none => scan H o.log = .fresh
  | some y => scan H o.log = .last o.bound y

theorem answer_shape (bound : Nat) (r : Request) (b : Behavior) (hop : r.op ≠ .openSession) :
    let p := answer H app bound r b
    p.session = r.session ∧ p.seq = r.seq ∧ admittedBody bound ⟨r, p⟩ = true := by
  cases ho : r.op with
  | openSession => contradiction
  | call name =>
    simp only [answer, ho]
    repeat' split
    all_goals simp [admittedBody, reply, ho]
  | _ => simp [answer, ho, reply, admittedBody]

theorem tracks_check {o : Owner} {y : Exchange} (r : Request) (b : Behavior)
    (ht : Tracks H o) (hk : o.kept = some y) (hh : o.high = y.request.seq)
    (he : o.ended = decide (Ends y)) (hs : r.session = y.request.session)
    (hp : r.protocol = 2) :
    Tracks H (checkThenAdmit H app o (some (H (.resp y.response))) r b).1 := by
  unfold checkThenAdmit
  repeat' split
  all_goals first | exact ht | skip
  rename_i hlt hgt live _ ack ha hm hop _
  have seq : r.seq = y.request.seq + 1 := by omega
  have h_ack : r.ack = some (H (.resp y.response)) := by
    rw [ha]
    simp at hm
    rw [hm]
  have hl : ¬ Ends y := by simpa [he] using live
  simp only [Tracks, hk] at ht
  obtain ⟨session, num, shape⟩ := answer_shape (H := H) (app := app) o.bound r b hop
  simp [Tracks, admit, scan_snoc, ht, scanStep, hp, session, num, answer_request, hs, seq,
    h_ack, hop, hl, shape]

theorem tracks_step {o : Owner} (hinv : Inv H o) (ht : Tracks H o) (r : Request) (b : Behavior) :
    Tracks H (step H app o r b).1 := by
  by_cases hp : r.protocol = 2
  · rcases hinv with ⟨hn, _, _⟩ | ⟨s, y, hs, hc, hk, hh, he, good⟩
    · simp only [step, hn, hp, ne_eq, not_true_eq_false, ↓reduceIte, openStep]
      repeat' split
      all_goals first | exact ht | skip
      rename_i zero hop ack _ bd _ _
      have ha : r.ack = none := by simpa using ack
      simp [Tracks, scan, scanStep, reply, admittedBody, hp, zero, hop, ha]
    · simp only [step, hp, hs, hk, ne_eq, not_true_eq_false, ↓reduceIte]
      split
      · exact ht
      rename_i heq
      split
      · split <;> exact ht
      · have hsession := (good y hc.last_mem).1
        exact tracks_check r b ht hk hh he (by simp_all) hp
  · simpa [step, hp] using ht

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
