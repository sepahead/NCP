"""Replay four revision 7 reports on disk. Never run or overwrite a measurement."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from evidence_rows import decode, require

NEST = ROOT / "nest-campaign"
FAULT = ROOT / "fault-campaign"
CASES = (
    (NEST, "content-5", "analyze_content3.py", 216, "K1 K2 V1 V2 S1 K3"),
    (FAULT, "10", "analyze4.py", 4560, "E1 E2 E3 E4 E5 E6 E7 E8"),
    (FAULT, "11", "analyze7.py", 960, "E1 E2 E3 E4 Z1 Z2"),
    (FAULT, "12", "analyze2.py", 4179, "E1 E2 E3 E4 E5 E6 E7 E8 E9"),
)
PYTHON = [sys.executable, "-IBS"] + (["-O"] if sys.flags.optimize else [])
FAIL = "one or more hypotheses failed or remain undecided"


def pin_inputs():
    folders = [base / f"results-{protocol}" for base, protocol, *_ in CASES]
    files = [folder / leaf for folder in folders for leaf in ("schedule.json", "trials.jsonl", "analysis.json")]
    files += [NEST / "results-content-2" / leaf for leaf in ("schedule.json", "trials.jsonl")]
    require(len(files) == len(set(files)) == 14, "input inventory")
    for path in files:
        require(not path.is_symlink() and path.is_file(), f"missing regular file {path}")
    lines = [f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(ROOT).as_posix()}" for p in files]
    require(lines == (ROOT / "measurements.sha256").read_text().splitlines(), "changed measurement files")


def controls(protocol):
    yield "original", None
    yield "empty", "empty trial inventory"
    yield "repeated", "missing, repeated or changed trial identity"
    yield "order", "wrong registered plan"
    yield "duplicate_key", "duplicate JSON key"
    yield "nonfinite", "nonfinite JSON value"
    yield "boolean", "invalid exit status"
    yield "missing_trial", "undecided"
    if protocol == "content-5":
        yield "ignored_spike", "inconsistent event counts"
        yield "truthy_string", "inconsistent exact flag"
        yield "actual_loss", "K1"
        return
    yield "missing_start", "verdict contradicts recorded starts"
    yield "false_flag", "execution flags"
    yield "error_missing", "completion contradicts error"
    if protocol == "11":
        yield "no_fault", "scheduled Zenoh disturbance not applied"
        yield "replay", "wrong Zenoh fault plan"
    else:
        yield "wrong_cut", "wrong cut"
        yield "no_fault", "scheduled disturbance not applied"
        yield "slow", "E6"
        if protocol == "12":
            yield "missing_soak", "incomplete soak"
            yield "invalid_soak", "E9"


def change(rows, schedule, case, protocol):
    if case == "original":
        return
    if case == "empty":
        rows.clear()
        schedule["order"] = []
        return
    if case == "repeated":
        rows[0] = rows[1]
        return
    if case == "order":
        schedule["order"].reverse()
        return
    if case == "duplicate_key":
        rows[0] = b'{"block": 0, ' + rows[0][1:]
        return
    if case == "nonfinite":
        rows[0] = b'{"extra": 1e999, ' + rows[0][1:]
        return
    scenario = {
        "slow": "kill-client", "wrong_cut": "truncate-c2o",
        "no_fault": "drop-reply" if protocol == "11" else "flip-o2c",
        "replay": "replay-request", "missing_soak": "soak", "invalid_soak": "soak",
    }.get(case)
    index = 0
    if scenario:
        index = next(i for i, line in enumerate(rows) if decode(line)["scenario"] == scenario)
    elif case in ("missing_start", "false_flag"):
        index = next(i for i, line in enumerate(rows) if decode(line)["result"].get("views", {}).get("1") == "ok")
    elif case == "error_missing":
        index = next(i for i, line in enumerate(rows) if decode(line)["result"].get("error") is not None)
    row = decode(rows[index])
    result = row.get("result")
    if case == "boolean":
        row["returncode"] = False
    elif case == "missing_trial":
        row["returncode"] = 1
    elif case == "ignored_spike":
        row["ncp2_py_spikes_missing"] = 1
    elif case == "actual_loss":
        row["ncp2_py_spikes"] -= 1
        row["ncp2_py_spikes_missing"] = 1
        row["ncp2_py_spikes_exact"] = False
    elif case == "truthy_string":
        row["ncp2_py_vm_exact"] = "false"
    elif case == "missing_start":
        result["executed"] = []
    elif case == "false_flag":
        result["invariants"]["once"] = 1
    elif case == "error_missing":
        result["error"] = None
    elif case == "slow":
        result["serve_again_seconds" if protocol == "10" else "owner_exit_seconds"] = 12
    elif case == "no_fault" and protocol == "11":
        result["applied"] = ["unrelated"]
    elif case == "no_fault":
        result["relay"]["changed"] = False
    elif case == "replay":
        result["plan"]["faults"][0]["replayed"] = -1
    elif case == "wrong_cut":
        result["relay"]["cut"] += 1
    elif case == "missing_soak":
        result["result"]["calls"] -= 1
    elif case == "invalid_soak":
        result["result"]["valid"] = False
    else:
        raise ValueError(f"unregistered change {case}")
    rows[index] = json.dumps(row).encode()


def check_case(base, protocol, script, count, keys, case, expected):
    folder = base / f"results-{protocol}"
    schedule = decode((folder / "schedule.json").read_bytes())
    rows = (folder / "trials.jsonl").read_bytes().splitlines()
    change(rows, schedule, case, protocol)
    with tempfile.TemporaryDirectory() as name:
        target = Path(name)
        (target / "schedule.json").write_text(json.dumps(schedule))
        (target / "trials.jsonl").write_bytes(b"".join(row + b"\n" for row in rows))
        command = [*PYTHON, base / script, target]
        if base == NEST:
            command.append(NEST / "results-content-2")
        run = subprocess.run(command, capture_output=True, text=True, timeout=120)
        output = target / "analysis.json"
        note = f"{protocol} {case}: {run.returncode} {run.stderr[-500:]}"
        if case == "original":
            require(run.returncode == 0 and not run.stderr, note)
            require(output.read_bytes() == (folder / "analysis.json").read_bytes(), "changed report")
        elif expected in ("K1", "E6", "E9", "undecided"):
            require(run.returncode == 1 and run.stderr == FAIL + "\n", note)
        else:
            require(run.returncode == 1 and not output.exists() and
                    run.stderr.splitlines()[-1] == "ValueError: " + expected, note)
            return
        report = decode(output.read_bytes())
        claims = report["hypotheses"]
        require(report["rows"] == report["scheduled"] == count and list(claims) == keys.split(), note)
        if expected == "undecided":
            require(len(report["failed_to_run"]) == 1, note)
        for key, entry in claims.items():
            require(entry["holds"] is (expected not in (key, "undecided")), note)
            if expected == key and key != "E9":
                require(len(entry["violations"]) == 1, note)


def main():
    require(len(sys.argv) == 1, "no command-line options")
    pin_inputs()
    subprocess.run([*PYTHON, NEST / "harness/content3.py", "--self-test"], check=True, timeout=30)
    for args, expected in zip(CASES, (11, 14, 13, 16), strict=True):
        cases = dict(controls(args[1]))
        require(len(cases) == expected, "incomplete controls")
        for cause, reason in cases.items():
            check_case(*args, cause, reason)
        print(f"{args[1]}: {args[3]} scheduled rows reproduced, {expected - 1} adverse controls rejected")


if __name__ == "__main__":
    main()
