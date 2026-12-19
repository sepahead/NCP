#!/usr/bin/env python3
"""Measure proof sensitivity to isolated core and profile model changes.

Each mutation edits a definitions-only module in a separate temporary copy. It must compile
without warnings. The build of Audit.lean must then fail in a proof.

A failed build does not say which claims lost their proofs: once a module fails, Lake does not
build the modules that import it. In a disposable copy remove only declarations with proof
errors and their own print commands. A dependent proof can then fail because a lemma is
absent. Repeat until the remaining proofs build and report the permitted axioms. The targeted
proof must be among those lost. Never insert an axiom or a proof placeholder.

The all-declines control must break exactly NEEDS_EXECUTION. Even a failed proof need not
mean that the statement is false. A shared lemma may have failed.

`--table` prints, after the run, a Markdown table of which claims each defect breaks.
`--check README.md` also requires that table to appear in the README between the markers
`<!-- mutant-table:begin -->` and `<!-- mutant-table:end -->`, so the published table cannot drift.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

FORMAL = Path(__file__).resolve().parent

# (name, model file in NCP2/, text, replacement, claim whose proof must fail)
MUTANTS = (
    ("skips_ack_check", "Model",
     "      if keptId ≠ some ack then (o, reject H r .ackMismatch)",
     "      if keptId.isSome ≠ (some ack).isSome then (o, reject H r .ackMismatch)",
     "Acknowledged"),
    ("accepts_gaps", "Model",
     "  else if r.seq > o.high + 1 then (o, reject H r .seqGap)",
     "  else if False then (o, reject H r .seqGap)",
     "InOrder"),
    ("executes_after_end", "Model",
     "  else if o.ended then (o, reject H r .sessionEnded)",
     "  else if False then (o, reject H r .sessionEnded)",
     "NothingAfterEnd"),
    ("reexecutes_retransmission", "Model",
     "        if H (.req r) = H (.req k.request) then (o, k.response)",
     "        if H (.req r) = H (.req k.request) then admit o r (answer H app o.bound r b)",
     "AtMostOnce"),
    ("rejection_changes_state", "Model",
     "    | none => (o, reject H r .ackMissing)",
     "    | none => ({ o with high := r.seq }, reject H r .ackMissing)",
     "RejectedChangesNothing"),
    ("declined_not_kept", "Model",
     "      else admit o r (answer H app o.bound r b)",
     "      else if (answer H app o.bound r b).outcome = .declined then (o, answer H app o.bound r b)\n"
     "      else admit o r (answer H app o.bound r b)",
     "DeclinedIsFinal"),
    ("ignores_stop", "Model",
     "      else if o.stopped then (o, reply H r .ended (some .shutdown) .empty)",
     "      else if False then (o, reply H r .ended (some .shutdown) .empty)",
     "NothingAfterStop"),
    ("constant_nonce", "Model",
     "        let p := reply H r .ok none (.opened bd b.nonce)",
     "        let _ := b.nonce\n        let p := reply H r .ok none (.opened bd 0)",
     "OpeningsDisjoint"),
    ("declines_every_call", "Model",
     "    else if b.valid = false then\n",
     "    else if True then\n",
     "FaultFreeProgress"),
    ("rejected_call_continues", "ClientModel",
     "          if r.op = .openSession then",
     "          if True then",
     "RejectedOnlyForOpen"),
    ("timeout_continues", "ClientModel",
     "        { c with sends := c.sends + 1 }\n      else { c with pending := none, ended := true,",
     "        { c with sends := c.sends + 1 }\n      else { c with pending := none, ended := false,",
     "UnknownIsLast"),
    ("rejected_call_not_run", "ClientModel",
     "            { c with pending := none, ended := true, verdicts := c.verdicts ++ [⟨r, .unknown, some p⟩] }",
     "            { c with pending := none, ended := true, verdicts := c.verdicts ++ [⟨r, .notRun, some p⟩] }",
     "ClientTruthfulAcrossRestarts"),
    ("stopped_opens", "Model",
     "if o.stopped then (o, reject H r .refused)",
     "if False then (o, reject H r .refused)",
     "StoppedBeforeOpen"),
    ("stale_erases_log", "Model",
     "(o, reject H r .seqStale)",
     "({ o with log := [] }, reject H r .seqStale)",
     "HistoryPrefix"),
    ("wrong_call_value", "Model",
     "reply H r .ok none (.result v)",
     "reply H r .ok none (.result (v + 1))",
     "ClosedLoopProgress"),
    ("wrong_rejection_id", "Model",
     "| .refused => (o, reject H r .refused)",
     "| .refused => (o, { reject H r .refused with request := 0 })",
     "RejectedOpenEvidence"),
    ("overwrites_pending", "ClientModel",
     "if c.ended ∨ c.pending.isSome then c",
     "if c.ended then c",
     "ClientGuards"),
    ("ignores_request_id", "ClientModel",
     "p.seq = r.seq ∧ p.request = H (.req r) then",
     "p.seq = r.seq then",
     "ClientGuards"),
    ("malformed_open_ok", "ClientModel",
     "| .opened _ _ => true",
     "| .opened _ _ | .empty => true",
     "ClientReplies"),
    ("changes_client_body", "ClientModel",
     "[⟨r, .ran, some p⟩]",
     "[⟨r, .ran, some { p with body := .empty }⟩]",
     "ClientReceipts"),
    ("decline_keeps_old_ack", "ClientModel",
     "| .declined => { c with pending := none, seq := r.seq, ack := some (H (.resp p)),",
     "| .declined => { c with pending := none, seq := r.seq, ack := c.ack,",
     "ClosedLoopProgress"),
    ("close_continues", "ClientModel",
     "ended := decide (r.op = .close)",
     "ended := false",
     "ClosedLoopProgress"),
    ("failure_as_ran", "ClientModel",
     "| .ended, some .resultTooLarge => .ran",
     "| .ended, some .resultTooLarge | .ended, some .ownerFailure => .ran",
     "TerminalCalls"),
    ("oversize_as_unknown", "ClientModel",
     "| .ended, some .resultTooLarge => .ran",
     "| .ended, some .resultTooLarge => .unknown",
     "TerminalCalls"),
    ("scan_skips_ack", "Transcript",
     "r.ack = some (H (.resp y.response)) ∧ ",
     "",
     "TranscriptCommitment"),
    ("scan_skips_request", "Transcript",
     " ∧ p.request = H (.req r)",
     "",
     "TranscriptSound"),
    ("scan_splices_sessions", "Transcript",
     "r.session = y.request.session ∧ ",
     "",
     "TranscriptSound"),
    ("scan_after_end", "Transcript",
     "¬ Ends y ∧ ",
     "",
     "TranscriptSound"),
    ("scan_bad_open", "Transcript",
     "r.seq = 0 ∧ admittedBody bd x",
     "r.seq = 0",
     "TranscriptSound"),
    ("scan_bad_outcome", "Transcript",
     "¬ Ends y ∧ admittedBody bd x",
     "¬ Ends y",
     "TranscriptSound"),
    ("scan_loses_declines", "Transcript",
     "¬ Ends y ∧ admittedBody bd x",
     "¬ Ends y ∧ p.outcome ≠ .declined ∧ admittedBody bd x",
     "TranscriptComplete"),
    ("failure_not_started", "Model",
     "def Executed (x : Exchange) : Prop := x.response.outcome ≠ .declined",
     "def Executed (x : Exchange) : Prop := x.response.outcome ≠ .declined ∧ "
     "x.response.code ≠ some .ownerFailure",
     "ExecutionOutcomes"),
    ("notice_skips_kept", "ClientModel",
     "n.kept.isSome ∧ n.kept = r.ack",
     "n.kept.isSome",
     "NamelessReplaySafe"),
    ("notice_skips_session", "ClientModel",
     "n.session = some r.session",
     "n.session.isSome",
     "NamelessReplaySafe"),
    ("notice_on_lossy", "ClientModel",
     "if c.binding.lossy then c -- nameless on Zenoh",
     "if False then c -- nameless on Zenoh",
     "NamelessReplaySafe"),
    ("retry_changes_frame", "ClientModel",
     "{ c with sends := c.sends + 1 }",
     "{ c with sends := c.sends + 1, pending := some { r with body := r.body + 1 } }",
     "RetryIdentical"),
    ("retry_off_by_one", "ClientModel",
     "c.sends ≤ c.binding.retries",
     "c.sends < c.binding.retries",
     "RetryIdentical"),
    ("open_takes_holder", "Lockstep",
     "live := o :: w.live, nextNonce",
     "holder := some o.nonce, live := o :: w.live, nextNonce",
     "LockstepOpenReadOnly"),
    ("judge_ignores_history", "Lockstep",
     "taken.history = known.history ∧ ",
     "",
     "LockstepJudgeTruthful"),
    ("restore_reuses_history", "Lockstep",
     "p.count = w.starts.length",
     "p.count ≤ w.starts.length",
     "LockstepJudgeTruthful"),
    ("restore_keeps_holder", "Lockstep",
     "live := [], holder := none,",
     "live := [], holder := w.holder,",
     "LockstepFence"),
    ("reader_takes_holder", "Lockstep",
     "o.reader = false ∧ term = w.term",
     "term = w.term",
     "LockstepOpenReadOnly"),
    ("take_ignores_term", "Lockstep",
     "term = w.term ∧ room",
     "(let _ := term; True) ∧ room",
     "LockstepTermMonotonic"),
    ("step_ignores_holder", "Lockstep",
     "w.holder = some o.nonce ∧ room",
     "room",
     "LockstepStepGuard"),
    ("rounds_ignore_exclusion", "Rounds",
     "q.agent ∈ s.active ∧ compatible",
     "compatible",
     "RoundsExclusionPermanent"),
    ("rounds_arrival_order", "Rounds",
     "s.active.filter fun m => (s.slots m).isSome",
     "s.arrivals",
     "RoundsDeterministicOrder"),
    ("rounds_after_failure", "Rounds",
     "!s.expired ∧ !s.failed ∧",
     "!s.expired ∧",
     "RoundsFailureFinal"),
    ("rounds_skip_barrier", "Rounds",
     "s.waiting.isEmpty &&",
     "true &&",
     "RoundsBarrier"),
    ("rounds_keep_expired", "Rounds",
     "failed := failure, bound := s.bound",
     "failed := failure, bound := s.bound, expired := s.expired",
     "RoundsBarrier"),
    ("rounds_rebind_session", "Rounds",
     "q.agent ∈ s.active ∧ compatible s q ∧",
     "q.agent ∈ s.active ∧",
     "RoundsBarrier"),
    ("rounds_drop_ids", "Rounds",
     "(inputs s).map Prod.snd, missing s",
     "[], missing s",
     "RoundsRecordAgreement"),
)
# Column headings of the published table, in the order of MUTANTS.
LABELS = {
    "skips_ack_check": "no ack check",
    "accepts_gaps": "gaps accepted",
    "executes_after_end": "runs after end",
    "reexecutes_retransmission": "re-executes copy",
    "rejection_changes_state": "rejection changes state",
    "declined_not_kept": "decline not kept",
    "ignores_stop": "stop ignored",
    "constant_nonce": "constant nonce",
    "declines_every_call": "declines every call",
    "rejected_call_continues": "client goes on after rejection",
    "timeout_continues": "client goes on after time limit",
    "rejected_call_not_run": "client trusts rejected call",
    "stopped_opens": "opens after stop",
    "stale_erases_log": "stale clears log",
    "wrong_call_value": "wrong value",
    "wrong_rejection_id": "wrong rejection ID",
    "overwrites_pending": "overwrites pending",
    "ignores_request_id": "ignores request ID",
    "malformed_open_ok": "empty open accepted",
    "changes_client_body": "client drops body",
    "decline_keeps_old_ack": "old ack after decline",
    "close_continues": "continues after close",
    "failure_as_ran": "failure means ran",
    "oversize_as_unknown": "oversize unknown",
    "scan_skips_ack": "scan skips ack",
    "scan_skips_request": "scan skips request ID",
    "scan_splices_sessions": "scan mixes sessions",
    "scan_after_end": "scan after end",
    "scan_bad_open": "scan accepts failed open",
    "scan_bad_outcome": "scan accepts rejection",
    "scan_loses_declines": "scan drops decline",
    "failure_not_started": "failure excluded",
    "notice_skips_kept": "trusts wrong kept",
    "notice_skips_session": "trusts wrong session",
    "notice_on_lossy": "trusts lossy notice",
    "retry_changes_frame": "retry changes body",
    "retry_off_by_one": "retry off by one",
    "open_takes_holder": "open takes holder",
    "judge_ignores_history": "judge skips history",
    "restore_reuses_history": "permit stale history",
    "restore_keeps_holder": "restore keeps holder",
    "reader_takes_holder": "reader takes holder",
    "take_ignores_term": "take skips term",
    "step_ignores_holder": "step skips holder",
    "rounds_ignore_exclusion": "excluded member enters",
    "rounds_arrival_order": "arrival order",
    "rounds_after_failure": "reserve after failure",
    "rounds_skip_barrier": "skips reservations",
    "rounds_keep_expired": "expiry survives close",
    "rounds_rebind_session": "reuse bound session",
    "rounds_drop_ids": "drops identities",
}
TABLE_BEGIN = "<!-- mutant-table:begin -->"
TABLE_END = "<!-- mutant-table:end -->"
DECLINES_ALL = "declines_every_call"
# Calls that should succeed or end, and the explicit stale example, require more than admission.
NEEDS_EXECUTION = {"FaultFreeProgress", "ClosedLoopProgress", "TerminalCalls", "StaleMayHaveExecuted"}
EXTRA_TARGETS = {
    "changes_client_body": {"ClientTruthful", "ClientTruthfulAcrossRestarts"},
    "wrong_call_value": {"FaultFreeProgress"},
    "scan_skips_ack": {"TranscriptSound"},
    "decline_keeps_old_ack": {"ClientReplies"},
    "close_continues": {"ClientReplies"},
    "failure_as_ran": {"ClientReplies", "ExecutionOutcomes"},
    "stopped_opens": {"NothingAfterStop"},
    "rounds_keep_expired": {"RoundsReachable"},
}
STANDARD_AXIOMS = {"propext", "Classical.choice", "Quot.sound"}

ERROR_LINE = re.compile(r"^error: ((?:NCP2/[A-Za-z0-9_]+|Audit)\.lean):(\d+):\d+:", re.MULTILINE)
DECLARATION = re.compile(r"^(?:private )?theorem ([A-Za-z0-9_.']+)")
CLAIM = re.compile(r"^def ([A-Z][A-Za-z]*) : Prop :=$", re.MULTILINE)
AXIOMS = re.compile(
    r"'NCP2\.Audit\.([A-Za-z0-9_]+)' (?:depends on axioms: \[([^\]]+)\]|does not depend on any axioms)")


def failed_proofs(work: Path, output: str) -> list[tuple[str, str, int, int]]:
    """Accept only errors in theorem declarations in this source layout."""
    found = set()
    errors = ERROR_LINE.findall(output)
    if len(errors) != len(re.findall(r"^error: .+\.lean:\d+:\d+:", output, re.MULTILINE)):
        return []
    for path, line in errors:
        lines = (work / path).read_text(encoding="utf-8").splitlines()
        start = int(line) - 1
        if not 0 <= start < len(lines):
            return []
        while start and (lines[start].startswith(" ") or not lines[start]):
            start -= 1
        match = DECLARATION.match(lines[start])
        if not match:
            return []
        end = start + 1
        while end < len(lines) and (lines[end].startswith(" ") or not lines[end]):
            end += 1
        found.add((path, match.group(1), start, end))
    return sorted(found)


def remove_proof(work: Path, path: str, name: str, start: int, end: int) -> None:
    """Remove a failed declaration only in the mutant copy. Keep line numbers stable."""
    file = work / path
    lines = file.read_text(encoding="utf-8").splitlines()
    match = DECLARATION.match(lines[start])
    if file.resolve().is_relative_to(FORMAL / "NCP2") or file.resolve() == FORMAL / "Audit.lean":
        raise ValueError("the real proof library is read only")
    if not match or match.group(1) != name or not file.resolve().is_relative_to(work.resolve()):
        raise ValueError(f"unrecognized proof location for {path}:{name}")
    if start and lines[start-1].endswith("-/"):
        # A doc comment must not attach to an unrelated following declaration.
        index = start - 1
        while index and not lines[index].startswith("/-"):
            index -= 1
        if lines[index].startswith("/--"):
            lines[index] = "/-" + lines[index][3:]
    lines[start:end] = [""] * (end - start)
    if path == "Audit.lean":
        report = f"#print axioms NCP2.Audit.{name}"
        if lines.count(report) != 1:
            raise ValueError(f"missing or duplicate report for {name}")
        lines[lines.index(report)] = ""
    file.write_text("\n".join(lines) + "\n", encoding="utf-8")


def run(command: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, cwd=cwd, capture_output=True, text=True, check=False, timeout=300)


def claim_axioms(work: Path) -> dict[str, set[str]] | None:
    """Read the actual compiled claims. Never filter diagnostic lines out of a report."""
    commands = [s for s in (work / "Audit.lean").read_text(encoding="utf-8").splitlines()
                if s.startswith("#print axioms ")]
    with tempfile.NamedTemporaryFile(mode="w", dir=work, prefix="Inspect", suffix=".lean",
                                     encoding="utf-8") as source:
        source.write("import Audit\n" + "\n".join(commands) + "\n")
        source.flush()
        audit = run(["lake", "env", "lean", "-DwarningAsError=true", Path(source.name).name], work)
    if audit.returncode != 0 or audit.stderr or not audit.stdout:
        return None
    reports = {}
    for line in audit.stdout.splitlines():
        match = AXIOMS.fullmatch(line)
        if not match or match[1] in reports:
            return None
        items = match[2].split(", ") if match[2] else []
        if len(set(items)) != len(items) or not set(items) <= STANDARD_AXIOMS:
            return None
        reports[match[1]] = set(items)
    return reports


def table(claims: list[str], lost_by_mutant: dict[str, list[str]]) -> str:
    """Rows are claims, columns are defects; x marks a claim whose proof the defect breaks."""
    names = [name for name, *_ in MUTANTS]
    lines = ["| Claim | " + " | ".join(LABELS[name] for name in names) + " |",
             "| --- |" + " :---: |" * len(names)]
    for claim in claims:
        marks = ["x" if claim in lost_by_mutant[name] else "" for name in names]
        lines.append(f"| `{claim}` | " + " | ".join(marks) + " |")
    return "\n".join(lines) + "\n"


def experiment(temporary: str, claims: list[str], mutant: tuple[str, ...]) -> list[str] | None:
    name, module, old, new, target = mutant
    model = (FORMAL / "NCP2" / f"{module}.lean").read_text(encoding="utf-8")
    if model.count(old) != 1:
        print(f"mutant {name:28} anchor not found exactly once", file=sys.stderr)
        return None
    work = Path(temporary) / name
    shutil.copytree(FORMAL, work, ignore=shutil.ignore_patterns("mutants.py", "__pycache__", "ncp2-mutants-*"))
    (work / "NCP2" / f"{module}.lean").write_text(model.replace(old, new, 1), encoding="utf-8")
    compiled = run(["lake", "build", "--wfail", f"NCP2.{module}"], work)
    if compiled.returncode != 0:
        print(f"mutant {name:28} model build failed\n{compiled.stdout}{compiled.stderr}", file=sys.stderr)
        return None
    audit = run(["lake", "build", "Audit"], work)
    if audit.returncode == 0:
        print(f"mutant {name:28} SURVIVED: every claim still proves", file=sys.stderr)
        return None
    # Lake stops at the first failing module, so the failing proofs appear a layer at a time.
    broken: list[tuple[str, str]] = []
    while audit.returncode != 0:
        fresh = failed_proofs(work, audit.stdout + audit.stderr)
        if not fresh:
            print(f"mutant {name:28} failed outside a proof\n{audit.stdout[-2400:]}{audit.stderr[-400:]}",
                  file=sys.stderr)
            return None
        for item in fresh:
            remove_proof(work, *item)
            broken.append(item[:2])
        audit = run(["lake", "build", "Audit"], work)
    names = ", ".join(f"{path}:{theorem}" for path, theorem in broken)
    lost = [claim for claim in claims if ("Audit.lean", claim[0].lower() + claim[1:]) in broken]
    kept = [claim for claim in claims if claim not in lost]
    axioms = claim_axioms(work)
    if not kept or axioms is None or set(axioms) != {claim[0].lower() + claim[1:] for claim in kept}:
        print(f"mutant {name:28} did not verify every remaining claim",
              file=sys.stderr)
        return None
    required = {target} | EXTRA_TARGETS.get(name, set())
    if not required.issubset(lost):
        print(f"mutant {name:28} missed {sorted(required.difference(lost))} ({names})", file=sys.stderr)
        return None
    if name == DECLINES_ALL and set(lost) != NEEDS_EXECUTION:
        print(f"mutant {name:28} unexpected losses: {lost}", file=sys.stderr)
        return None
    return lost


def main() -> int:
    arguments = sys.argv[1:]
    readme = None
    if arguments == ["--table"]:
        pass
    elif len(arguments) == 2 and arguments[0] == "--check":
        readme = FORMAL / arguments[1]
    elif arguments:
        print("usage: mutants.py [--table | --check README.md]", file=sys.stderr)
        return 2
    claims = CLAIM.findall((FORMAL / "Statements.lean").read_text(encoding="utf-8"))
    names = {mutant[0] for mutant in MUTANTS}
    if (len(claims) != 48 or len(set(claims)) != 48 or len(MUTANTS) != 51 or
            len(names) != 51 or names != set(LABELS) or not set(EXTRA_TARGETS) <= names):
        raise ValueError("the reviewed claim or defect inventory changed")
    positive = run(["lake", "build", "--wfail", "Audit"], FORMAL)
    reports = claim_axioms(FORMAL)
    if positive.returncode or reports is None or set(reports) != {
            claim[0].lower() + claim[1:] for claim in claims}:
        raise ValueError("the unmodified proof suite must pass before any mutation")
    lost_by_mutant: dict[str, list[str]] = {}
    failures = 0
    with tempfile.TemporaryDirectory(prefix="ncp2-mutants-", dir=FORMAL) as temporary:
        # Distinct directories isolate the Lake builds. Report results in declaration order.
        with ThreadPoolExecutor(max_workers=4) as pool:
            jobs = [pool.submit(experiment, temporary, claims, mutant) for mutant in MUTANTS]
            for (name, _, _, _, target), job in zip(MUTANTS, jobs, strict=True):
                lost = job.result()
                if lost is None:
                    failures += 1
                    continue
                lost_by_mutant[name] = lost
                print(f"mutant {name:28} affected: {target} ({len(lost)} proofs affected)", flush=True)
    if failures:
        print(f"{failures} mutant(s) were not caught", file=sys.stderr)
        return 1
    print(f"all {len(MUTANTS)} model changes affect their targeted proofs")
    generated = table(claims, lost_by_mutant)
    if arguments == ["--table"]:
        print(generated, end="")
    if readme is not None:
        text = readme.read_text(encoding="utf-8")
        if text.count(TABLE_BEGIN) != 1 or text.count(TABLE_END) != 1:
            print(f"{readme.name}: the mutant-table markers must appear exactly once", file=sys.stderr)
            return 1
        published = text.split(TABLE_BEGIN, 1)[1].split(TABLE_END, 1)[0].strip("\n") + "\n"
        if published != generated:
            print(f"{readme.name}: the published mutant table differs from the run:\n{generated}",
                  file=sys.stderr)
            return 1
        print(f"{readme.name}: the published mutant table matches the run")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
