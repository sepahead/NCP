"""Rebuild the NCP 2 proof sources in isolation. Reject an incomplete replay."""

from hashlib import sha256
import os
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
REVIEW = "7c1dfa295577c934426f511f82cdafcf4f5e47af83b95305b7e8a974eafe5521"
REVISION = "eb6cafb7290e8bd5f2937522d8d804f58f02bafc"
BASE = ("Model", "Chain", "ClientModel", "Lockstep")
MODULES = BASE + ("Owner", "Client", "Openings", "Dialogue", "Progress", "ClientProofs",
                  "Transcript", "TranscriptProofs", "LockstepProofs", "Rounds", "RoundsProofs")
DEFECTS = (
    ("owner", "Model", "if r.protocol ≠ 2 then",
     "if !o.log.isEmpty then (o, reject H r .refused) else if r.protocol ≠ 2 then"),
    ("client", "ClientModel", "if c.ended ∨ c.pending.isSome",
     "if !c.verdicts.isEmpty ∨ c.ended ∨ c.pending.isSome"),
    ("restart", "Lockstep", "  | some p =>\n", "  | some p => if p.count ≠ 0 then w else\n"),
)
ADDITIONS = ("Worker", "Checkpoint", "RoundData", "Ledger", "Options", "Receipts")
# Each change must compile, falsify the designated closed example, and
# break the indicated symbolic proof. Do not count an unrelated build error.
FAULTS = (
    ("reservation", "Worker", "else (.reserved r false, .silent)",
     "else (.running r false, .enter r)", "reservation"),
    ("duplicate", "Worker", "| s, .offer _ => (s, .busy)",
     "| s, .offer copy => (s, .enter copy)", "reservation"),
    ("postStart", "Worker", "| .invalid => reply H r .ended (some .ownerFailure) .detail",
     "| .invalid => reply H r .declined (some .bodyInvalid) .detail", "retained"),
    ("retire", "Worker", "| .retired, _ | _, .abandon =>",
     "| .running r b, .abandon => (.running r b, .silent)\n  | .retired, _ | _, .abandon =>", "abandoned"),
    ("checkpoint", "Checkpoint", "| .free => some ⟨ops.act m.core .save, .free⟩",
     "| .free | .active _ => some ⟨ops.act m.core .save, .free⟩", "inFlight"),
    ("interrupted", "Checkpoint", "let w := ops.act m.core (.restart i h t)",
     "let w := ops.act m.core (.restart i (h || true) t)", "inFlight"),
    ("payload", "RoundData", "(applied s.core).filterMap s.slot",
     "((applied s.core).filterMap s.slot).map (fun p => { p with attachments := [] })", "batchExact"),
    ("staleRelease", "RoundData", "core := transition s.core (.release o)",
     "core := { transition s.core (.release o) with bound := [] }", "releaseExact"),
    ("eachOpening", "Ledger", "b.rows.all closed", "b.rows.any closed", "allOpenings"),
    ("eachOccurrence", "Ledger", "b.pending.erase x.request",
     "b.pending.filter (· != x.request)", "balance"),
    ("bounds", "Options", "if size ≤ 65536 then", "if size ≤ service then", "receiveBounds"),
    ("expiry", "Options", "nowNs - g.issuedNs < g.durationMs",
     "nowNs - g.issuedNs ≤ g.durationMs", "callbackGate"),
    ("activeCharge", "Options", "((charged q).map Ticket.bytes).sum ≤ budget",
     "(q.waiting.map Ticket.bytes).sum ≤ budget", "bounded"),
    ("remote", "Options", "p.sameHost && r.protection", "r.protection", "routePolicy"),
    ("failedWave", "Options", "if wave.all ok then dispatched", "if true then dispatched", "fence"),
)
RECEIPT_FAULTS = (
    ("premature", "Receipts", "if w.phase = .applying then", "if w.phase ≠ .stopped then", "source"),
    ("wrongRequest", "Receipts", "fun r => r.ticket == t", "fun r => r.ticket.round == t.round", "evidence"),
    ("staleHistory", "Receipts", "if prior ≠ history then", "if prior > history then", "evidence"),
    ("evicted", "Receipts", "(rows :: s.saved).take window", "(rows :: s.saved).take (window + 1)", "retained"),
    ("withheld", "Receipts", "data.length ≤ limit then", "data.length ≤ limit + 1 then", "storage"),
)
REPORT = re.compile(r"'([A-Za-z0-9._]+)' (?:depends on axioms: \[([^\]]+)\]|does not depend on any axioms)")
ALLOWED = {"propext", "Classical.choice", "Quot.sound"}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def checked(name, digest):
    path = ROOT / name
    data = path.read_bytes()
    require(path.is_file() and not path.is_symlink() and sha256(data).hexdigest() == digest,
            f"reviewed input changed: {name}")
    return data


def inputs():
    files = {}
    manifest = checked("reviewed-sources.sha256", REVIEW)
    for line in manifest.decode("ascii").splitlines():
        digest, name = line.split("  ")
        require(name not in files, f"repeated path: {name}")
        files[name] = checked(name, digest)
    expected = {"NCP2", "Statements", "Audit", "Projection", "ProjectionControls", "Supplement",
                "SafetyAudit", "SafetyControls", "ReceiptControls", "Oracle", "SafetyOracle"}
    expected.update("NCP2/" + stem for stem in MODULES + ADDITIONS)
    expected.update("NCP2/" + stem + "Proofs" for stem in ADDITIONS)
    require({name for name in files if name.endswith(".lean")} == {s + ".lean" for s in expected},
            "wrong Lean source inventory")
    return files


def reports(output, names):
    seen = set()
    for line in output.decode("utf-8").splitlines():
        match = REPORT.fullmatch(line)
        require(match and match[1] not in seen, f"invalid or repeated axiom report: {line}")
        seen.add(match[1])
        axioms = match[2].split(", ") if match[2] else []
        require(len(axioms) == len(set(axioms)) and set(axioms) <= ALLOWED, f"axioms: {line}")
    require(seen and seen == set(names) and len(names) == len(seen), "wrong report inventory")


def roster(files):
    """Match the source, the proof headers and the full set of printed names."""
    statements = files["Statements.lean"].decode()
    claims = re.findall(r"^def ([A-Z][A-Za-z]*) : Prop :=$", statements, re.MULTILINE)
    require(len(claims) == 48 and len(set(claims)) == 48, "wrong statement inventory")
    proof_names = {c[0].lower() + c[1:]: c for c in claims}
    headers = re.findall(r"^theorem (\w+) : (\w+) :=(?: by)?$", files["Audit.lean"].decode(), re.MULTILINE)
    require(len(headers) == 48 and dict(headers) == proof_names, "proof headers differ from the claims")
    reports(files["expected/core-axioms.txt"], ["NCP2.Audit." + t for t in proof_names])
    reports(files["expected/observation-axioms.txt"], [
        "NCP2.Projection." + name for name in
        ("ownerTrace", "clientTrace", "Restart.covers", "Restart.projectedTrace",
         "Restart.sameObservation", "Restart.cannotRecognize")])
    return proof_names


def supplement(files):
    claims = re.findall(r"^def ([A-Z][A-Za-z]*) : Prop :=$", files["Supplement.lean"].decode(), re.MULTILINE)
    require(len(claims) == 20 and len(set(claims)) == 20, "wrong supplemental statement inventory")
    proofs = {c[0].lower() + c[1:]: c for c in claims}
    headers = re.findall(r"^theorem (\w+) : (\w+) :=$", files["SafetyAudit.lean"].decode(), re.MULTILINE)
    require(len(headers) == 20 and dict(headers) == proofs, "supplemental proof headers differ")
    reports(files["expected/safety-axioms.txt"], ["NCP2.SafetyAudit." + t for t in proofs])
    examples = re.findall(r"^theorem (\w+) :$", files["SafetyControls.lean"].decode(), re.MULTILINE)
    require(len(FAULTS) == len(set(examples)) == 15 and examples == [f[0] for f in FAULTS],
            "wrong supplemental control inventory")
    receipts = re.findall(r"^theorem (\w+) :$", files["ReceiptControls.lean"].decode(), re.MULTILINE)
    require(len(RECEIPT_FAULTS) == len(set(receipts)) == 5 and receipts == [f[0] for f in RECEIPT_FAULTS],
            "wrong receipt control inventory")
    return proofs


def run(folder, command, status=0, output=b""):
    env = {key: value for key, value in os.environ.items()
           if not key.startswith(("LEAN_", "ELAN_TOOLCHAIN"))}
    env["LEAN_PATH"] = str(folder)
    result = subprocess.run(command, cwd=folder, env=env, capture_output=True, timeout=600)
    if (result.returncode != status or result.stderr or
            (output is not None and result.stdout != output)):
        raise RuntimeError(f"{command}: expected exit {status} and {output!r}, "
                           f"got {result.returncode}, {result.stdout!r}, {result.stderr!r}")
    return result.stdout


def compile_module(folder, stem, output=b""):
    obj = folder / (stem + ".olean")
    require(not obj.exists(), f"pre-existing object: {stem}")
    run(folder, ["lean", "-DwarningAsError=true", "-o", stem + ".olean", stem + ".lean"],
        output=output)
    require(obj.is_file() and not obj.is_symlink() and obj.stat().st_size, f"no output: {stem}")


def fresh(folder, files, pairs):
    version = run(folder, ["lean", "--version"], output=None).decode("ascii")
    require(re.fullmatch(r"Lean \(version 4\.35\.0, [^,\n]+, commit " + REVISION +
                         r", Release\)\n", version), version)
    print(version, end="")
    for stem in MODULES:
        compile_module(folder, "NCP2/" + stem)
    for stem in ("NCP2", "Statements", "ProjectionControls"):
        compile_module(folder, stem)
    for source, expected in (("Audit", "core"), ("Projection", "observation")):
        evidence = files[f"expected/{expected}-axioms.txt"]
        compile_module(folder, source, evidence)
        print(evidence.decode(), end="")
    extra = supplement(files)
    for stem in ADDITIONS:
        compile_module(folder, "NCP2/" + stem)
        compile_module(folder, "NCP2/" + stem + "Proofs")
    compile_module(folder, "Supplement")
    compile_module(folder, "SafetyControls")
    compile_module(folder, "ReceiptControls")
    # Check both oracle sources from the reviewed inventory too. Oracle I/O
    # and compilation are outside the proof boundary and not imported below.
    compile_module(folder, "SafetyOracle")
    compile_module(folder, "Oracle")
    evidence = files["expected/safety-axioms.txt"]
    compile_module(folder, "SafetyAudit", evidence)
    print(evidence.decode(), end="")
    # Check type correspondence again in an importer. Include every projection
    # and positive control in the same stock-kernel replay as all named claims.
    checker = ("import Audit\nimport Projection\nimport ProjectionControls\n"
               "import SafetyAudit\nimport SafetyControls\nimport ReceiptControls\n")
    for name, claim in pairs.items():
        checker += f"example : NCP2.Statements.{claim} := NCP2.Audit.{name}\n"
    for name, claim in extra.items():
        checker += f"example : NCP2.Supplement.{claim} := NCP2.SafetyAudit.{name}\n"
    (folder / "AllProofs.lean").write_text(checker, encoding="utf-8")
    compile_module(folder, "AllProofs")
    run(folder, ["leanchecker", "--fresh", "--verbose", "AllProofs"],
        output=b"replaying AllProofs with --fresh\n")
    print("Fresh replay completed for Audit, Projection, SafetyAudit and all positive controls.")


def challenge(folder, files, defect):
    label, module, before, after = defect
    source = folder / "NCP2" / (module + ".lean")
    content = source.read_text(encoding="utf-8")
    require(content.count(before) == 1, f"cannot insert defect in {module}")
    source.write_text(content.replace(before, after), encoding="utf-8")
    for stem in BASE:
        compile_module(folder, "NCP2/" + stem)
    diagnostic = files[f"expected/reject-{label}.txt"]
    require(diagnostic.count(b"error: Tactic `decide` proved that the proposition") == 1
            and diagnostic.endswith(b"is false\n"), f"unexpected control diagnostic: {label}")
    run(folder, ["lean", "-DwarningAsError=true", "ProjectionControls.lean"], 1, diagnostic)
    print(f"The {label} control rejected the change for its expected reason.")


def target_failure(source, stem, theorem, diagnostic):
    """Require a logical failure inside the designated symbolic proof."""
    lines = source.decode().splitlines()
    text = diagnostic.decode()
    require(not re.search(r"timed out|heartbeat|memory|recursion depth|interrupted|timeout", text, re.I),
            "resource failure is not a rejected control")
    pattern = (rf"^{re.escape(stem)}\.lean:(\d+):\d+: error: "
               r"(?:unsolved goals|Application type mismatch|Type mismatch|Function expected at|"
               r"omega could not prove|`grind` failed|Tactic `rfl` failed)")
    for location in re.findall(pattern, text, re.MULTILINE):
        pos = int(location) - 1
        require(0 <= pos < len(lines), "error outside the source")
        while pos and (not lines[pos] or lines[pos].startswith(" ")):
            pos -= 1
        if re.match(rf"^(?:private )?theorem {re.escape(theorem)}\b", lines[pos]):
            return
    raise ValueError(f"no proof failure in {stem}.{theorem}")


def challenge_safety(folder, positive, files, fault, diagnostic):
    label, module, before, after, target = fault
    # Only import objects just compiled in the successful fresh replay. Never
    # copy the challenged module, its proof, the examples or a Lake cache.
    for stem in ["Projection"] + ["NCP2/" + n for n in MODULES + ADDITIONS if n != module]:
        obj = stem + ".olean"
        (folder / obj).write_bytes((positive / obj).read_bytes())
    stem = "NCP2/" + module
    source = folder / (stem + ".lean")
    content = source.read_text(encoding="utf-8")
    require(content.count(before) == 1, f"cannot insert defect in {module}")
    source.write_text(content.replace(before, after), encoding="utf-8")
    compile_module(folder, stem)
    suite = "ReceiptControls.lean" if module == "Receipts" else "SafetyControls.lean"
    match = re.match(re.escape(suite.encode()) +
                     rb":(\d+):\d+: error: Tactic `decide` proved that the proposition\n", diagnostic)
    controls = files[suite].decode().splitlines()
    require(match and diagnostic.count(b"error:") == 1 and diagnostic.endswith(b"is false\n"),
            f"unexpected concrete diagnostic: {label}")
    pos = int(match[1]) - 1
    require(0 <= pos < len(controls) and controls[pos].endswith("by decide"), "not a closed control")
    while pos and controls[pos].startswith(" "):
        pos -= 1
    require(controls[pos] == f"theorem {label} :", f"wrong concrete target: {label}")
    run(folder, ["lean", "-DwarningAsError=true", suite], 1, diagnostic)
    proof = stem + "Proofs"
    errors = run(folder, ["lean", "-DwarningAsError=true", proof + ".lean"], 1, None)
    target_failure(files[proof + ".lean"], proof, target, errors)
    print(f"{label}: concrete counterexample and failure in {proof}.{target}.")


def main():
    files = inputs()
    pairs = roster(files)
    require(len(DEFECTS) == 3, "missing controls")
    supplement(files)
    diagnostics = files["expected/reject-safety.txt"].split(b"---\n")
    require(len(diagnostics) == len(FAULTS), "wrong supplemental diagnostic inventory")
    receipts = files["expected/reject-receipts.txt"].split(b"---\n")
    require(len(receipts) == len(RECEIPT_FAULTS), "wrong receipt diagnostic inventory")
    diagnostics.extend(receipts)
    with tempfile.TemporaryDirectory() as work:
        root = Path(work).resolve()
        for i, defect in enumerate((None, *DEFECTS, *FAULTS, *RECEIPT_FAULTS)):
            folder = root / str(i)
            (folder / "NCP2").mkdir(parents=True)
            for name, data in files.items():
                if name.endswith(".lean") or name == "lean-toolchain":
                    (folder / name).write_bytes(data)
            if defect is None:
                fresh(folder, files, pairs)
            elif i <= len(DEFECTS):
                challenge(folder, files, defect)
            else:
                challenge_safety(folder, root / "0", files, defect, diagnostics[i - len(DEFECTS) - 1])


if __name__ == "__main__":
    main()
