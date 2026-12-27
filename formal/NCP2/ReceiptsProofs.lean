import NCP2.Receipts
import NCP2.RoundsProofs

namespace NCP2.Receipts
open RoundData

variable (window limit : Nat)

private theorem prepend (xs ys : List Batch) :
    (xs ++ ys.take window).take window = (xs ++ ys).take window := by
  rw [List.take_append, List.take_append, List.take_take, Nat.min_eq_left (Nat.sub_le ..)]

private theorem retained (s : Journal) (short : s.saved.length ≤ window) (events : List Action) :
    (events.foldl (turn window limit) s).saved =
      (publications limit s.front events ++ s.saved).take window := by
  induction events generalizing s with
  | nil => simp [publications, List.take_of_length_le short]
  | cons a rest ih =>
    have first : (turn window limit s a).saved =
        ((publication limit s.front a).toList ++ s.saved).take window := by
      unfold turn
      cases publication limit s.front a <;> simp [List.take_of_length_le short]
    have bound : (turn window limit s a).saved.length ≤ window := by rw [first]; simp; omega
    rw [List.foldl_cons, ih _ bound, first, prepend, publications, List.append_assoc]
    rfl

theorem exactWindow (r : Rounds.Roster) (events : List Action) :
    let s := events.foldl (turn window limit) (empty r)
    s.saved = (publications limit (empty r).front events).take window ∧ s.saved.length ≤ window := by
  have eq := retained window limit (empty r) (Nat.zero_le _) events
  simp only [empty, List.append_nil] at eq ⊢
  rw [eq]
  simp; omega

/-- Query and release cannot evict an older receipt. A failed or interrupted
batch removes pending status without adding any positive evidence. -/
theorem nonpublication (s : Journal) (o history pin prior : Nat) (t : Key) (showResult : Bool) :
    turn window limit s .query = s ∧
    (turn window limit s (.release o)).saved = s.saved ∧
    (∀ held data, lookup s history pin prior t showResult = .committed held data →
      lookup (turn window limit s (.release o)) history pin prior t showResult = .committed held data) ∧
    (turn window limit s .failed).saved = s.saved ∧
    inFlight (turn window limit s .failed).front t = false := by
  refine ⟨rfl, rfl, ?_, rfl, rfl⟩
  intro held data committed
  have done : inFlight s.front t = false := by
    unfold lookup at committed
    cases busy : inFlight s.front t with
    | false => rfl
    | true => simp [busy] at committed; grind
  have still : inFlight (turn window limit s (.release o)).front t = false := by
    simp only [turn, advance, inFlight]
    split
    · rfl
    · exact done
  unfold lookup at committed ⊢
  rw [still]
  rw [done] at committed
  exact committed

theorem authorize (s : Journal) (history pin prior : Nat) (p : Packet) (includeResult : Bool)
    (wrong : pin ≠ p.member) :
    turn window limit s (.submit pin p) = s ∧
    lookup s history pin prior (key p) includeResult = .refused := by
  simp [turn, advance, publication, lookup, key, wrong]

theorem classify (s : Journal) (history pin prior : Nat) (t : Key) (includeResult : Bool) :
    (lookup s history pin prior t includeResult = .pending ↔
      pin = t.member ∧ prior = history ∧ s.front.phase ≠ .stopped ∧
      (s.front.table.slot t.member).map key = some t) ∧
    (lookup s history pin prior t includeResult = .unknown ↔
      pin = t.member ∧ (prior ≠ history ∨
        (inFlight s.front t = false ∧ ∀ row ∈ s.saved.flatten, row.ticket ≠ t))) := by
  have absent : s.saved.flatten.find? (fun r => r.ticket == t) = none ↔
      ∀ row ∈ s.saved.flatten, row.ticket ≠ t := by
    rw [List.find?_eq_none]
    simp only [beq_iff_eq, ne_eq]
  have active : inFlight s.front t = true ↔ s.front.phase ≠ .stopped ∧
      (s.front.table.slot t.member).map key = some t := by simp [inFlight]
  rw [← absent, ← active]
  unfold lookup
  by_cases member : pin = t.member
  · by_cases same : prior = history
    · cases status : inFlight s.front t <;>
        cases found : s.saved.flatten.find? (fun r => r.ticket == t) <;> simp [member, same]
    · simp [same, member]
  · simp [member]

private theorem source (w : Front) (events : List Action) (batch : Batch)
    (mem : batch ∈ publications limit w events) :
    ∃ pre post out ps, events = pre ++ .success out :: post ∧
      (pre.foldl advance w).phase = .applying ∧ invoke (pre.foldl advance w).table = some ps ∧
      batch = ps.map (snapshot limit out) := by
  induction events generalizing w with
  | nil => cases mem
  | cons a rest ih =>
    rcases List.mem_append.mp mem with later | here
    · obtain ⟨pre, post, out, ps, rfl, busy, ready, eq⟩ := ih _ later
      exact ⟨a :: pre, post, out, ps, rfl, busy, ready, eq⟩
    · cases a <;> simp [publication] at here
      rename_i out
      obtain ⟨busy, ps, ready, eq⟩ := here
      exact ⟨[], rest, out, ps, rfl, busy, ready, eq.symm⟩

private theorem smaller (w : Front) (a : Action) :
    (advance w a).table.core.active.Sublist w.table.core.active := by
  cases a with
  | query | failed | release _ => exact List.Sublist.refl _
  | beginBatch => simp [advance]; split <;> exact List.Sublist.refl _
  | deadline => simp only [advance]; split <;> exact List.Sublist.refl _
  | add p =>
    simp only [advance]
    split
    · simp only [move]; split <;> exact List.Sublist.refl _
    · exact List.Sublist.refl _
  | submit pin p =>
    simp only [advance]
    split
    · simp only [move]; split <;> exact Rounds.step_sub w.table.core (.submit p.header)
    · exact List.Sublist.refl _
  | success _ =>
    simp only [advance]
    split
    · simp only [move]; split
      · exact Rounds.applied_sub _
      · exact List.Sublist.refl _
    · exact List.Sublist.refl _

private theorem tableSize (w : Front) (events : List Action) :
    (events.foldl advance w).table.core.active.length ≤ w.table.core.active.length := by
  induction events generalizing w with
  | nil => exact Nat.le_refl _
  | cons a rest ih => exact Nat.le_trans (ih (advance w a)) (smaller w a).length_le

def byteCount (row : Row) := (row.result.getD []).length

private theorem rowSum (rows : List Row) (fits : ∀ row ∈ rows, byteCount row ≤ limit) :
    (rows.map byteCount).sum ≤ rows.length * limit := by
  induction rows with
  | nil => simp
  | cons row rest ih =>
    have head := fits row (List.mem_cons_self ..)
    have tail := ih (fun x mem => fits x (List.mem_cons_of_mem _ mem))
    simp only [List.length_cons, List.map_cons, List.sum_cons, Nat.succ_mul]
    omega

private theorem rowsSum (bs : List Batch) (members : Nat) (fits : ∀ b ∈ bs, b.length ≤ members) :
    bs.flatten.length ≤ bs.length * members := by
  induction bs with
  | nil => simp
  | cons b rest ih =>
    have head := fits b (List.mem_cons_self ..)
    have tail := ih (fun x mem => fits x (List.mem_cons_of_mem _ mem))
    simp only [List.length_cons, List.flatten_cons, List.length_append, Nat.succ_mul]
    omega

/-- The stored rows and encoded bytes, not allocator overhead or working
space inside the application or encoder. -/
theorem storage (r : Rounds.Roster) (events : List Action) :
    let rows := (events.foldl (turn window limit) (empty r)).saved.flatten
    rows.length ≤ window * r.members.length ∧
      (rows.map byteCount).sum ≤ window * r.members.length * limit := by
  obtain ⟨kept, size⟩ := exactWindow window limit r events
  let saved := (events.foldl (turn window limit) (empty r)).saved
  have bound : saved.flatten.length ≤ window * r.members.length := by
    refine Nat.le_trans (rowsSum saved r.members.length ?_) (Nat.mul_le_mul_right _ size)
    intro b mem
    rw [show saved = _ from kept] at mem
    obtain ⟨pre, _, _, ps, _, _, ready, rfl⟩ :=
      source limit (empty r).front events b (List.mem_of_mem_take mem)
    unfold invoke at ready
    split at ready
    next =>
      cases ready
      rw [List.length_map]
      exact Nat.le_trans (List.length_filterMap_le _ _)
        (Nat.le_trans (Rounds.applied_sub _).length_le (tableSize (empty r).front pre))
    next => contradiction
  refine ⟨bound, Nat.le_trans (rowSum limit saved.flatten ?_) (Nat.mul_le_mul_right _ bound)⟩
  intro row mem
  obtain ⟨b, bmem, member⟩ := List.mem_flatten.mp mem
  rw [show saved = _ from kept] at bmem
  obtain ⟨_, _, out, _, _, _, _, rfl⟩ :=
    source limit (empty r).front events b (List.mem_of_mem_take bmem)
  obtain ⟨p, _, rfl⟩ := List.mem_map.mp member
  simp only [byteCount, snapshot]
  split
  next ok => exact ok.2
  next => exact Nat.zero_le _

/-- A positive receipt comes from a complete successful batch, not the
closed counter. Optional bytes come from that exact member's encoded reply. -/
theorem evidence (r : Rounds.Roster) (events : List Action) (history pin prior : Nat)
    (t : Key) (includeResult held : Bool) (data : Option Bytes)
    (found : lookup (events.foldl (turn window limit) (empty r)) history pin prior t includeResult =
      .committed held data) :
    pin = t.member ∧ prior = history ∧
    ∃ pre post out ps p, events = pre ++ .success out :: post ∧
      (pre.foldl advance (empty r).front).phase = .applying ∧
      invoke (pre.foldl advance (empty r).front).table = some ps ∧ p ∈ ps ∧ key p = t ∧
      (held = true ↔ 0 < (out p.member).length ∧ (out p.member).length ≤ limit) ∧
      data = (if includeResult && held then some (out p.member) else none) := by
  unfold lookup at found
  split at found
  · contradiction
  next member =>
    split at found
    · contradiction
    next same =>
      split at found
      · contradiction
      split at found
      next missing => contradiction
      next row hit =>
        cases found
        have matched : row.ticket = t := by
          have := List.find?_some hit
          exact beq_iff_eq.mp this
        have mem := List.mem_of_find?_eq_some hit
        rw [(exactWindow window limit r events).1] at mem
        obtain ⟨batch, kept, rowMem⟩ := List.mem_flatten.mp mem
        obtain ⟨pre, post, out, ps, action, busy, ready, rfl⟩ :=
          source limit (empty r).front events batch (List.mem_of_mem_take kept)
        obtain ⟨p, packet, rfl⟩ := List.mem_map.mp rowMem
        refine ⟨by exact Classical.byContradiction member, by exact Classical.byContradiction same,
          pre, post, out, ps, p, action, busy, ready, packet, matched, ?_⟩
        simp only [snapshot]
        split <;> cases includeResult <;> simp_all

end NCP2.Receipts
