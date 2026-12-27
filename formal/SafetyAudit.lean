import Supplement
import NCP2.WorkerProofs
import NCP2.RoundDataProofs
import NCP2.OptionsProofs

namespace NCP2.SafetyAudit
open Supplement

theorem reservationBeforeStart : ReservationBeforeStart :=
  ⟨Worker.entrySource, Worker.reservation, Worker.rooted⟩

theorem interleavedStarts : InterleavedStarts :=
  fun H b p i jobs => ⟨Worker.isolate H b p i jobs, Worker.interleavedSafety H b p i jobs⟩

theorem commitOrRetire : CommitOrRetire :=
  ⟨Worker.retained, Worker.latched, Worker.abandoned⟩

theorem atomicCallAgreement : AtomicCallAgreement :=
  Worker.atomicCommit

theorem versionAndLoss : VersionAndLoss :=
  Worker.clientLoss

theorem checkpointProjection : CheckpointProjection :=
  Checkpoint.erasure

theorem checkpointCut : CheckpointCut :=
  ⟨Checkpoint.reachable, Checkpoint.inFlight⟩

theorem recoveryNegative : RecoveryNegative :=
  Checkpoint.negative

theorem orderedPayloads : OrderedPayloads :=
  ⟨RoundData.orderedPayloads, RoundData.batchExact⟩

theorem openingMembership : OpeningMembership :=
  ⟨RoundData.releaseExact, RoundData.immutable⟩

theorem ownerOccurrences : OwnerOccurrences :=
  fun _ _ _ => Ledger.occurrences

theorem allOpeningsClosed : AllOpeningsClosed :=
  fun _ _ _ => Ledger.allOpenings

theorem receiveBounds : ReceiveBounds :=
  ⟨Options.ceilingBound, Options.receiveBounds⟩

theorem leaseWindow : LeaseWindow :=
  Options.callbackGate

theorem queueDiscipline : QueueDiscipline :=
  ⟨Options.queueBudget, Options.cancelQueued, Options.terminalFence⟩

theorem routeSelection : RouteSelection :=
  Options.routePolicy

theorem waveBarrier : WaveBarrier :=
  ⟨Options.Waves.oncePerTick, Options.Waves.fence, Options.Waves.worlds, Options.Waves.nextTick⟩

theorem orderedContributions : OrderedContributions :=
  ⟨Options.Waves.fanIn, Options.Waves.adjacent⟩

theorem receiptEvidence : ReceiptEvidence :=
  ⟨Receipts.authorize, Receipts.classify, Receipts.evidence⟩

theorem receiptRetention : ReceiptRetention :=
  ⟨Receipts.exactWindow, Receipts.storage, Receipts.nonpublication⟩

end NCP2.SafetyAudit

#print axioms NCP2.SafetyAudit.reservationBeforeStart
#print axioms NCP2.SafetyAudit.interleavedStarts
#print axioms NCP2.SafetyAudit.commitOrRetire
#print axioms NCP2.SafetyAudit.atomicCallAgreement
#print axioms NCP2.SafetyAudit.versionAndLoss
#print axioms NCP2.SafetyAudit.checkpointProjection
#print axioms NCP2.SafetyAudit.checkpointCut
#print axioms NCP2.SafetyAudit.recoveryNegative
#print axioms NCP2.SafetyAudit.orderedPayloads
#print axioms NCP2.SafetyAudit.openingMembership
#print axioms NCP2.SafetyAudit.ownerOccurrences
#print axioms NCP2.SafetyAudit.allOpeningsClosed
#print axioms NCP2.SafetyAudit.receiveBounds
#print axioms NCP2.SafetyAudit.leaseWindow
#print axioms NCP2.SafetyAudit.queueDiscipline
#print axioms NCP2.SafetyAudit.routeSelection
#print axioms NCP2.SafetyAudit.waveBarrier
#print axioms NCP2.SafetyAudit.orderedContributions
#print axioms NCP2.SafetyAudit.receiptEvidence
#print axioms NCP2.SafetyAudit.receiptRetention
