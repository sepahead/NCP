import Std

/-
The integer projection of one named simulated axis. No claim about floating-point
code, file integrity, simulator fidelity, physical effects or delivery follows.
All four failure locations are hidden. The last field can depend only on q.
-/
namespace Wrist

structure Input where
  u : Fin 51
  v : Fin 11

def level (u v : Nat) := min 100 (50 + 10 * v - u)
def q (s : Input) := level s.u.val s.v.val

/-- Shift the origin by 50. The first two additions are inhibitory, the last
    one is excitatory. Natural subtraction clips at the lower limit. -/
theorem clipInOrder (x y z : Nat) :
    min 100 (50 - 10 * z - x + 10 * y) = level (min 50 (x + 10 * z)) (min 10 y) := by
  unfold level
  omega

structure Row (B : Type) where
  u : Fin 51
  v : Fin 11
  west : Fin 11
  command : Nat
  check : B

inductive Fault where
  | east | drive | body | journal

/-- Fields outside the chosen group are exact. In the group the original
    value is allowed too, so the model includes an unchanged export. -/
def Fits {B : Type} (f : Nat → B) (s : Input) (r : Row B) : Fault → Prop
  | .east => r.west = s.v ∧ r.command = q s ∧ r.check = f (q s)
  | .drive => r.u = s.u ∧ r.command = q s ∧ r.check = f (q s)
  | .body => r.u = s.u ∧ r.v = s.v ∧ r.west = s.v ∧ r.check = f (q s)
  | .journal => r.u = s.u ∧ r.v = s.v ∧ r.west = s.v ∧ r.command = q s

def Recovers {B : Type} (f : Nat → B) :=
  ∀ (s t : Input) (r : Row B) (i j : Fault), Fits f s r i → Fits f t r j → q s = q t

/-- Specialize the surviving-group intersection criterion. Only two of
    the intersections need a test. The converse constructs a common row. -/
theorem criterion {B : Type} (f : Nat → B) : Recovers f ↔
    (∀ s t : Input, s.u = t.u → f (q s) = f (q t) → q s = q t) ∧
    (∀ s t : Input, s.v = t.v → f (q s) = f (q t) → q s = q t) := by
  constructor
  · intro h
    constructor
    · intro s t hu hc
      exact h s t ⟨t.u, t.v, t.v, q s, f (q s)⟩ .drive .body
        ⟨hu.symm, rfl, rfl⟩ ⟨rfl, rfl, rfl, hc⟩
    · intro s t hv hc
      exact h s t ⟨t.u, t.v, t.v, q s, f (q s)⟩ .east .body
        ⟨hv.symm, rfl, rfl⟩ ⟨rfl, rfl, rfl, hc⟩
  · rintro ⟨hu, hv⟩ s t r i j ha hb
    have u := hu s t
    have v := hv s t
    have both (a : s.u = t.u) (b : s.v = t.v) : q s = q t := by simp [q, a, b]
    cases i <;> cases j <;> simp only [Fits] at ha hb <;> grind

/-- Reserve one label for positive saturation. -/
def fold (n : Nat) := if n = 100 then 51 else n % 51

theorem fitsSixBits (n : Nat) : fold n < 52 := by
  unfold fold
  split <;> omega

private theorem collision (a b : Nat) (ha : a ≤ 100) (hb : b ≤ 100) (h : fold a = fold b) :
    a = b ∨ (a < 100 ∧ b < 100 ∧ (a = b + 51 ∨ b = a + 51)) := by
  unfold fold at h
  split at h <;> split at h <;> omega

private theorem small (s : Input) (h : q s < 100) : q s = 50 + 10 * s.v.val - s.u.val := by
  unfold q level at *
  omega

private theorem cap (s : Input) : q s ≤ 100 := Nat.min_le_left _ _

/-- For fixed u two noncapped commands differ by a multiple of 10.
    For fixed v their difference is at most 50. Neither permits a gap of 51. -/
theorem recoverFold : Recovers fold := by
  apply (criterion fold).mpr
  constructor
  · intro s t hu hc
    rcases collision _ _ (cap s) (cap t) hc with he | ⟨hs, ht, gap⟩
    · exact he
    · have x := small s hs
      have y := small t ht
      omega
  · intro s t hv hc
    rcases collision _ _ (cap s) (cap t) hc with he | ⟨hs, ht, gap⟩
    · exact he
    · have x := small s hs
      have y := small t ht
      omega

private def exampleAt (i : Nat) (v : Fin 11) : Input := ⟨⟨50 - i, by omega⟩, v⟩
private theorem low (i : Nat) (hi : i ≤ 50) : q (exampleAt i 0) = i := by
  change min 100 (50 + 10 * 0 - (50 - i)) = i
  omega
private theorem high (i : Nat) : q (exampleAt i 10) = 100 := by
  change min 100 (50 + 10 * 10 - (50 - i)) = 100
  omega

/-- Every successful command-only labelling must use 52 distinct symbols:
    one per command 0 through 50, and a different symbol for 100. -/
theorem necessary {B : Type} (f : Nat → B) (h : Recovers f) :
    (∀ i j : Nat, i ≤ 50 → j ≤ 50 → f i = f j → i = j) ∧
    (∀ i : Nat, i ≤ 50 → f i ≠ f 100) := by
  obtain ⟨hu, hv⟩ := (criterion f).mp h
  constructor
  · intro i j hi hj
    have e := hv (exampleAt i 0) (exampleAt j 0) rfl
    rwa [low i hi, low j hj] at e
  · intro i hi he
    have e := hu (exampleAt i 0) (exampleAt i 10) rfl
    rw [low i hi, high i] at e
    have := e he
    omega

/-- The natural six-bit truncation fails even though the cap-aware one fits. -/
theorem truncationFails : ¬ Recovers (fun n => n % 64) := by
  intro h
  have he := ((criterion _).mp h).1 ⟨14, 0⟩ ⟨14, 7⟩ rfl (by decide)
  exact (by decide : ¬ q ⟨14, 0⟩ = q ⟨14, 7⟩) he

#print axioms clipInOrder
#print axioms criterion
#print axioms fitsSixBits
#print axioms recoverFold
#print axioms necessary
#print axioms truncationFails

end Wrist
