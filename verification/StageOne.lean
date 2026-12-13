/- A finite model of the Callosum release boundary. No content judgments. -/
namespace Callosum

structure Evidence where
  currentRevision : Bool
  agreedQuestion : Bool
  exactTarget : Bool
  readerStakes : Bool
  outletChecked : Bool
  dissemination : Bool
  remainingFields : Bool
  datedStart : Bool

def release (e : Evidence) : Bool :=
  e.currentRevision && e.agreedQuestion && e.exactTarget && e.readerStakes &&
  e.outletChecked && e.dissemination && e.remainingFields && e.datedStart

theorem release_iff (e : Evidence) :
    release e = true ↔
    e.currentRevision = true ∧ e.agreedQuestion = true ∧ e.exactTarget = true ∧
    e.readerStakes = true ∧ e.outletChecked = true ∧ e.dissemination = true ∧
    e.remainingFields = true ∧ e.datedStart = true := by
  simp [release, and_assoc]

theorem target_and_audience (e : Evidence) (h : release e = true) :
    e.exactTarget = true ∧ e.readerStakes = true := by
  obtain ⟨_, _, target, stakes, _⟩ := (release_iff e).mp h
  exact ⟨target, stakes⟩

def revise (e : Evidence) : Evidence := {e with datedStart := false}

theorem needs_fresh_decision (e : Evidence) : release (revise e) = false := by
  simp [release, revise]

theorem stale_input (e : Evidence) (h : e.currentRevision = false) :
    release e = false := by
  simp [release, h]

def decode (i : Nat) : Evidence :=
  ⟨i.testBit 0, i.testBit 1, i.testBit 2, i.testBit 3, i.testBit 4,
    i.testBit 5, i.testBit 6, i.testBit 7⟩
#print axioms release_iff
#print axioms target_and_audience
#print axioms needs_fresh_decision
#print axioms stale_input
#eval (List.range 256).filter (fun i => release (decode i))
end Callosum
