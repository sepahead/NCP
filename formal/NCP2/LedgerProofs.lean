import NCP2.Ledger
import NCP2.TranscriptProofs

namespace NCP2.Ledger

variable {H : Frame → Id}

def Present (rows : Rows) (x : Exchange) : Prop := ∃ xs ∈ rows, x ∈ xs

private theorem accounted {rows next : Rows} {x : Exchange} (added : record H rows x = some next)
    (y : Exchange) : Present next y ↔ y = x ∨ Present rows y := by
  unfold record at added
  split at added
  next replay =>
    cases added
    obtain ⟨xs, mem, last⟩ := List.any_eq_true.mp replay
    have seen : Present rows x := ⟨xs, mem, List.mem_of_getLast? (beq_iff_eq.mp last)⟩
    exact ⟨Or.inr, fun h => h.elim (fun eq => eq.symm ▸ seen) id⟩
  next =>
    split at added
    next opening => cases added; simp [Present]
    next =>
      split at added
      next matched =>
        cases added
        constructor
        · rintro ⟨ys, mem, entry⟩
          obtain ⟨xs, old, rfl⟩ := List.mem_map.mp mem
          split at entry
          next =>
            rcases List.mem_append.mp entry with prior | last
            · exact Or.inr ⟨xs, old, prior⟩
            · exact Or.inl (List.mem_singleton.mp last)
          next => exact Or.inr ⟨xs, old, entry⟩
        · rintro (rfl | ⟨xs, mem, old⟩)
          · obtain ⟨xs, eq⟩ := List.length_eq_one_iff.mp matched
            have mem : xs ∈ rows.filter (follows H y.request) := by simp [eq]
            obtain ⟨prior, ok⟩ := List.mem_filter.mp mem
            refine ⟨_, List.mem_map.mpr ⟨xs, prior, rfl⟩, ?_⟩
            simp [ok]
          · refine ⟨_, List.mem_map.mpr ⟨xs, mem, rfl⟩, ?_⟩
            split <;> simp [old]
      next => contradiction

private theorem evidence {b z : Book} {events : List Event} (ok : read H b events = some z)
    (x : Exchange) : Present z.rows x ↔ x ∈ answers events ∨ Present b.rows x := by
  induction events generalizing b with
  | nil => cases ok; simp [answers]
  | cons e es ih =>
    cases e with
    | received r =>
      simp only [read, update] at ok
      split at ok
      next => exact ih (b := { b with pending := r :: b.pending }) ok
      next => contradiction
    | sent y =>
      simp only [read, update] at ok
      split at ok
      next owed =>
        cases eq : record H b.rows y with
        | none => simp [eq] at ok
        | some rows =>
          simp only [eq, Option.map_some, Option.bind_some] at ok
          rw [ih ok, accounted eq]
          simp [answers, or_assoc, or_comm, or_left_comm]
      next => contradiction

private theorem balance {b z : Book} {events : List Event} (ok : read H b events = some z)
    (r : Request) :
    b.pending.count r + (arrivals events).count r =
      z.pending.count r + ((answers events).map Exchange.request).count r := by
  induction events generalizing b with
  | nil => cases ok; rfl
  | cons e es ih =>
    cases e with
    | received q =>
      simp only [read, update] at ok
      split at ok
      next =>
        simp only [Option.bind_some] at ok
        have h := ih ok
        simp only [arrivals, answers, List.count_cons] at h ⊢
        omega
      next => contradiction
    | sent y =>
      simp only [read, update] at ok
      split at ok
      next owed =>
        cases eq : record H b.rows y with
        | none => simp [eq] at ok
        | some rows =>
          simp only [eq, Option.map_some, Option.bind_some] at ok
          have h := ih ok
          have pos := List.count_pos_iff.mpr owed
          by_cases same : y.request = r
          · subst r; simp [arrivals, answers] at h ⊢; omega
          · simp [arrivals, answers, same, Ne.symm same] at h ⊢
            exact h
      next => contradiction

/-- Every occurrence, including a duplicate after close, needs its own answer.
The tally is per request. An answer to a different request cannot balance it. -/
theorem occurrences {events : List Event} {z : Book} (ok : read H {} events = some z)
    (valid : consistent H z) (r : Request) :
    (arrivals events).count r = ((answers events).map Exchange.request).count r := by
  have h := balance ok r
  have empty : z.pending = [] := by simp [consistent] at valid; exact valid.1.1
  simpa [empty] using h

/-- Every observed admission, in particular every distinct successful open,
survives in a chain that ends in its own successful close. -/
theorem allOpenings {events : List Event} {z : Book} (ok : read H {} events = some z)
    (done : complete H z) :
    z.rows ≠ [] ∧ (z.rows.map nonce).Nodup ∧
    (∀ x, x ∈ answers events ↔ Present z.rows x) ∧
    (∀ xs ∈ z.rows, ∃ k, Chain H xs k ∧ k.request.op = .close ∧ k.response.outcome = .ok) := by
  simp [complete, consistent] at done
  obtain ⟨⟨⟨⟨_, unique⟩, scanned⟩, nonempty⟩, ended⟩ := done
  refine ⟨nonempty, unique, ?_, ?_⟩
  · intro x
    rw [evidence ok]
    simp [Present]
  · intro xs mem
    have h := scanned xs mem
    unfold checked at h
    cases validation : scan H xs with
    | fresh | invalid => simp [validation] at h
    | last _ k =>
      have chain := (scan_sound validation).1
      have stop := ended xs mem
      simp [closed, chain.getLast] at stop
      exact ⟨k, chain, stop⟩

end NCP2.Ledger
