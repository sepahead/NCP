"""Causal tests for the evidence readers. No compiler outputs are obtained here."""

from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_formal as proof
import mutants


class Evidence(unittest.TestCase):
    def test_inventory(self):
        files = proof.inputs()
        self.assertEqual(len(proof.roster(files)), 48)
        for key, old, new, cause in (
            ("Statements.lean", b"def AtMostOnce ", b"def InOrder ", "wrong statement inventory"),
            ("Audit.lean", b"theorem inOrder : InOrder", b"theorem inOrder : AtMostOnce", "proof headers"),
            ("expected/observation-axioms.txt", b"Restart.covers", b"Restart.other", "report inventory"),
            ("expected/core-axioms.txt", b"propext", b"sorryAx", "axioms:"),
        ):
            with self.subTest(key=key):
                self.assertIn(old, files[key])
                with self.assertRaisesRegex(ValueError, cause):
                    proof.roster({**files, key: files[key].replace(old, new, 1)})

    def test_supplement(self):
        files = proof.inputs()
        self.assertEqual(len(proof.supplement(files)), 20)
        for key, old, new, cause in (
            ("Supplement.lean", b"LeaseWindow", b"RouteSelection", "statement inventory"),
            ("SafetyAudit.lean", b" : LeaseWindow :=", b" : WaveBarrier :=", "proof headers"),
            ("expected/safety-axioms.txt", b"leaseWindow", b"another", "report inventory"),
            ("expected/safety-axioms.txt", b"Quot.sound", b"extra", "axioms:"),
            ("SafetyControls.lean", b"theorem expiry :", b"theorem other :", "control inventory"),
            ("ReceiptControls.lean", b"theorem evicted :", b"theorem other :", "receipt control"),
        ):
            with self.subTest(key=key):
                self.assertIn(old, files[key])
                with self.assertRaisesRegex(ValueError, cause):
                    proof.supplement({**files, key: files[key].replace(old, new, 1)})

    def test_symbolic_target(self):
        source = b"theorem target : True := by\n  trivial\n\ntheorem unrelated : True := by\n  trivial\n"
        error = b"Example.lean:2:2: error: unsolved goals\n"
        proof.target_failure(source, "Example", "target", error)
        for message in (b"", error + b"maximum heartbeats exceeded", error.replace(b":2:", b":5:"),
                        error.replace(b"Example", b"Elsewhere"), error.replace(b"unsolved goals", b"warning")):
            with self.subTest(message=message), self.assertRaises(ValueError):
                proof.target_failure(source, "Example", "target", message)

    def test_reports(self):
        name = "NCP2.Audit.atMostOnce"
        line = f"'{name}' depends on axioms: [propext]\n".encode()
        proof.reports(line, [name])
        for bad, cause in (
            (b"", "inventory"), (line + line, "repeated"),
            (line + b"warning\n", "invalid"),
            (line.replace(b"propext", b"propext, propext"), "axioms:"),
            (line.replace(b"propext", b"extra"), "axioms:"),
            (line.replace(b"]", b"] extra"), "invalid"),
            (line.replace(b"atMostOnce", b"atMostOnceExtra"), "inventory"),
        ):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, cause):
                proof.reports(bad, [name])

    def test_proof_location(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            audit = folder / "Audit.lean"
            audit.write_text("theorem test : True := by\n  trivial\n\ndef value := 2\n"
                             "#print axioms NCP2.Audit.test\n", encoding="utf-8")
            self.assertEqual(mutants.failed_proofs(folder, "error: Audit.lean:4:2: bad"), [])
            self.assertEqual(mutants.failed_proofs(folder, "error: Audit.lean:10:2: bad"), [])
            self.assertEqual(mutants.failed_proofs(folder, "error: Statements.lean:1:0: bad"), [])
            self.assertEqual(mutants.failed_proofs(folder, "error: Timeout"), [])
            found = mutants.failed_proofs(folder, "error: Audit.lean:2:2: bad")
            self.assertEqual(found, [("Audit.lean", "test", 0, 3)])
            mutants.remove_proof(folder, *found[0])
            self.assertEqual(audit.read_text(encoding="utf-8").strip(), "def value := 2")


if __name__ == "__main__":
    unittest.main()
