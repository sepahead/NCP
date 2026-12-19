"""Rebuild the NCP 2 proof sources in isolation. Reject an incomplete replay."""

from hashlib import sha256
import os
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
REVIEW = "b297ca389bfc6e0fa0ca42c5ec1521122ef4f0dae349dbb1dcc3793d37282997"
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
    # Check type correspondence again in an importer. Include every projection and
    # positive control in the same stock-kernel replay as the 48 main claims.
    checker = "import Audit\nimport Projection\nimport ProjectionControls\n"
    for name, claim in pairs.items():
        checker += f"example : NCP2.Statements.{claim} := NCP2.Audit.{name}\n"
    (folder / "AllProofs.lean").write_text(checker, encoding="utf-8")
    compile_module(folder, "AllProofs")
    run(folder, ["leanchecker", "--fresh", "--verbose", "AllProofs"],
        output=b"replaying AllProofs with --fresh\n")
    print("Fresh replay completed for Audit, Projection and three concrete controls.")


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


def main():
    files = inputs()
    pairs = roster(files)
    require(len(DEFECTS) == 3, "missing controls")
    with tempfile.TemporaryDirectory() as work:
        for i, defect in enumerate((None, *DEFECTS)):
            folder = Path(work).resolve() / str(i)
            (folder / "NCP2").mkdir(parents=True)
            for name, data in files.items():
                if name.endswith(".lean") or name == "lean-toolchain":
                    (folder / name).write_bytes(data)
            if defect is None:
                fresh(folder, files, pairs)
            else:
                challenge(folder, files, defect)


if __name__ == "__main__":
    main()
