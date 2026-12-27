"""Run a fresh Q1 fault family, then check its original roster and held-out cases."""

from datetime import datetime, timezone
import hashlib
import importlib.metadata
import os
import random
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib

sys.path.insert(0, str(Path(__file__).resolve().parent))
from candidate import FAULT, HERE, ROOT, command, decode, digest, exact, identity, initialize, load, parse, require, save, unchanged
from evidence_rows import check_fault, match
from analyze2 import soak

# Protocol number, original runner/analyzer suffix, full and smoke row counts, criteria.
ROUTES = {
    "socket": (10, 4, 4560, 88, "E1 E2 E3 E4 E5 E6 E7 E8"),
    "zenoh": (11, 7, 960, 18, "E1 E2 E3 E4 Z1 Z2"),
    "pipe": (12, 2, 4179, 25, "E1 E2 E3 E4 E5 E6 E7 E8 E9"),
}
SOAKS = {"python-python": 200_000, "python-rust": 1_000_000, "rust-rust": 1_000_000}


def holdouts(family):
    settings = []
    for owner in ("python", "rust"):
        if family == "socket":
            settings.extend(("duplicate-c2o", owner, b, c) for b in ("unix", "tcp") for c in ("python", "rust"))
        elif family == "zenoh":
            settings.extend((s, owner, "-", "-") for s in ("two-faults", "restart-owner"))
        else:
            settings.append(("duplicate-c2o", owner, "-", "-"))
    if family == "pipe":
        settings.extend(("soak", pair, "-", "-") for pair in SOAKS)
    cases = []
    for block in range(5):
        ordered = []
        for scenario, owner, binding, client in settings:
            key = f"Q1/{family}/{block}/{scenario}/{owner}/{binding}/{client}"
            token = hashlib.sha256(key.encode("ascii")).digest()
            case = dict(block=block, scenario=scenario, owner=owner, seed=int.from_bytes(token[:4], "big"))
            if family == "socket":
                case.update(binding=binding, client=client)
            ordered.append((token, case))
        cases.extend(dict(case, index=i) for i, (_, case) in enumerate(sorted(ordered)))
    require(len(cases) == len({c["seed"] for c in cases}) == {"pipe": 25, "socket": 40, "zenoh": 20}[family],
            "held-out roster")
    return cases


def tools(root, family):
    work = root / "original/.work"
    examples = work / "target/release/examples"
    if family == "zenoh":
        return {"RUST_ZENOH_OWNER": examples / "zenoh_echo_owner"}
    binaries = {"RUST_OWNER": examples / "echo_owner", "RUST_CLIENT": examples / "bench_client"}
    if family == "socket":
        binaries["RUST_FAULT_CLIENT"] = work / "client-target/release/fault-client"
    return binaries


def zenoh_order(runner, smoke):
    rng = random.Random(runner.PROTOCOLS["11"][1])
    order = []
    for block in range(1 if smoke else runner.BLOCKS):
        items = [dict(scenario=name, owner=owner) for name, count in runner.SCENARIOS
                 for owner in runner.OWNERS for _ in range(1 if smoke else count)]
        rng.shuffle(items)
        order.extend(dict(case, block=block, index=i, seed=rng.randrange(2**31)) for i, case in enumerate(items))
    return order


def zenoh_run(root, meta, log):
    """Protocol 11's order and row format, with the Q1 local-peer adapter."""
    import run7

    source = root / "original"
    source.mkdir()
    protocol, seed = run7.PROTOCOLS["11"]
    order = zenoh_order(run7, meta["smoke"])
    if not meta["smoke"]:
        require(exact(order) == exact(load(FAULT / "results-11/schedule.json")["order"]), "Zenoh roster")
    save(source / "schedule.json", dict(protocol=protocol, protocol_sha256=digest(FAULT / protocol),
         seed=seed, smoke=meta["smoke"], commit=meta["commit"], worktree_clean=meta["clean"],
         python=meta["python"], rustc=meta["rustc"], power=command("pmset", "-g", "batt").splitlines()[0],
         created_utc=run7.now(), order=order, adapter="Q1 loopback"))
    subprocess.run(["cargo", "build", "--offline", "--locked", "--release", "--example", "zenoh_echo_owner",
                    "--manifest-path", ROOT / "bindings/zenoh/rust/Cargo.toml", "--target-dir", source / ".work/target"],
                   stdout=log, stderr=subprocess.STDOUT, check=True, timeout=3600)
    env = dict(os.environ, RUST_ZENOH_OWNER=str(tools(root, "zenoh")["RUST_ZENOH_OWNER"]))
    with (source / "trials.jsonl").open("xb") as stream:
        for case in order:
            row = dict(case, started_utc=run7.now(), load1_before=round(os.getloadavg()[0], 2))
            cmd = [sys.executable, "-IB", HERE / "zenoh_trial.py", case["scenario"], str(case["seed"]), case["owner"]]
            try:
                trial = subprocess.run(cmd, env=env, timeout=run7.TRIAL_LIMIT_S, stdin=subprocess.DEVNULL,
                                       stdout=subprocess.PIPE, stderr=log)
                log.write(trial.stdout)
                row["returncode"] = trial.returncode
                if not trial.returncode:
                    row["result"] = decode(trial.stdout.splitlines()[-1])
            except subprocess.TimeoutExpired:
                row["returncode"] = "timeout"
            row["finished_utc"] = run7.now()
            stream.write((exact(row) + "\n").encode("ascii"))
            stream.flush()
            os.fsync(stream.fileno())


def extra(root, family, cases):
    env = dict(os.environ, **{k: str(p) for k, p in tools(root, family).items()})
    held = root / "held"
    held.mkdir()
    for i, case in enumerate(cases):
        scenario, owner = case["scenario"], case["owner"]
        script = "fault_client6.py" if family == "socket" else "fault_client12.py"
        args = [scenario, str(case["seed"]), owner]
        if family == "socket":
            args.extend([case["binding"], case["client"]])
        if scenario == "soak":
            script, args = "soak12.py", [owner, str(SOAKS[owner])]
        if family == "zenoh":
            cmd = [sys.executable, "-IB", HERE / "zenoh_trial.py", *args]
        else:
            cmd = [sys.executable, "-s", FAULT / "harness" / script, *args]
        path = held / f"{i:03}"
        path.mkdir()
        save(path / "case.json", case)
        started = datetime.now(timezone.utc).isoformat()
        with (path / "out").open("xb") as out, (path / "err").open("xb") as err:
            try:
                result = subprocess.run(cmd, env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=err,
                                        timeout=1800 if scenario == "soak" else 120)
                code = result.returncode
            except subprocess.TimeoutExpired:
                code = "timeout"
        save(path / "status.json", dict(exit=code, started=started, finished=datetime.now(timezone.utc).isoformat()))
        print("held", i, scenario, owner, code, flush=True)


def invariant(row, family):
    check_fault(row, family)
    result = row["result"]
    if row["scenario"] == "soak":
        report = soak(row, drop_last=True)
        require(report["valid"] and all(report["rss_growth_after_first_tenth"][side] < 0.1
                and len(report["descriptors"][side]) == 1 for side in ("client", "owner")), "E9")
    elif row["scenario"] != "kill-client":
        require(result["wrong_accepted"] == 0 and not (result["error"] or "").startswith("undocumented")
                and all(result["invariants"][k] is True for k in ("known", "in_order", "once")), "E1 to E4")
        if row["scenario"] == "two-faults":
            require(result["completed"], "Z1")


def held_rows(root, family, cases):
    directory = root / "held"
    require(sorted(p.name for p in directory.iterdir()) == [f"{i:03}" for i in range(len(cases))], "held inventory")
    for i, case in enumerate(cases):
        path = directory / f"{i:03}"
        require(exact(load(path / "case.json")) == exact(case), "held identity")
        status = load(path / "status.json")
        begin, end = (datetime.fromisoformat(status[k]) for k in ("started", "finished"))
        require(exact(status["exit"]) == "0" and begin.utcoffset() is not None and end > begin, "held exit")
        lines = (path / "out").read_bytes().splitlines()
        require(len(lines) == 1 and (path / "err").is_file(), "held output")
        invariant(dict(case, result=decode(lines[0]), returncode=0), family)


def analyze(source, family):
    """Do not let a check overwrite the original analysis or raw observations."""
    protocol, suffix, count, _, expected = ROUTES[family]
    with tempfile.TemporaryDirectory() as tmp:
        for name in ("schedule.json", "trials.jsonl"):
            shutil.copyfile(source / name, Path(tmp) / name)
        options = ["-O"] if sys.flags.optimize else []
        process = subprocess.run([sys.executable, "-IBS", *options, FAULT / f"analyze{suffix}.py", tmp],
                                 stdout=subprocess.DEVNULL, timeout=120)
        report = load(Path(tmp) / "analysis.json")
        tests = report["hypotheses"]
        require(process.returncode == 0 and report["protocol"] == f"PROTOCOL-{protocol}.md"
                and report["rows"] == report["scheduled"] == count and not report["failed_to_run"]
                and set(tests) == set(expected.split()) and all(v["holds"] is True for v in tests.values()),
                "published criteria failed or incomplete")
        return report


def verify(args, cases):
    source = args.output / "original"
    schedule = load(source / "schedule.json")
    protocol, _, full, small, _ = ROUTES[args.family]
    smoke = args.mode == "smoke"
    require(schedule["protocol"] == f"PROTOCOL-{protocol}.md" and schedule["smoke"] is smoke
            and schedule["commit"] == args.revision and schedule["python"] == "3.14.0"
            and schedule["rustc"] == command("rustc", "--version"), "runner provenance")
    rows = [decode(line) for line in (source / "trials.jsonl").read_bytes().splitlines()]
    require(len(rows) == (small if smoke else full), "roster length")
    match(schedule, rows, schedule["order"])
    for row in rows:
        require(exact(row["returncode"]) == "0", "trial exit")
        if smoke and row["scenario"] == "soak":
            data = row["result"]
            require(exact([data["returncode"], data["calls"], data["result"]["calls"], data["result"]["valid"]])
                    == "[0,20000,20000,true]", "short soak")
        else:
            invariant(row, args.family)
    if args.family == "zenoh":
        require(schedule["adapter"] == "Q1 loopback", "Zenoh launch configuration")
    if smoke:
        return {"smoke_only": True, "cases": small}
    require({r["seed"] for r in rows}.isdisjoint(c["seed"] for c in cases), "held-out seed reused")
    held_rows(args.output, args.family, cases)
    report = analyze(source, args.family)
    report["candidate_held_out"] = {"blocks": 5, "sessions": len(cases), "checks_passed": True}
    return report


def main():
    args = parse(ROUTES)
    meta = identity(args)
    version = importlib.metadata.version("eclipse-zenoh")
    graph = tomllib.loads((ROOT / "bindings/zenoh/rust/Cargo.lock").read_text())
    zenoh = [p["version"] for p in graph["package"] if p["name"] == "zenoh"]
    require(meta["python"] == "3.14.0" and version == "1.10.2" and zenoh == [version], "fault interpreter or binding")
    protocol, suffix, *_ = ROUTES[args.family]
    smoke = args.mode == "smoke"
    cases = [] if smoke else holdouts(args.family)
    initialize(args, dict(meta, zenoh=version, protocol=protocol, held=cases))
    root = args.output
    if args.mode != "check":
        require("AC Power" in command("pmset", "-g", "batt").splitlines()[0] or smoke, "AC power")
        cmd = [sys.executable, "-s", FAULT / f"run{suffix}.py", root / "original", "--protocol", str(protocol)]
        with (root / "runner.log").open("xb") as log:
            if args.family == "zenoh":
                zenoh_run(root, meta, log)
            else:
                subprocess.run(cmd + (["--smoke"] if smoke else []), cwd=ROOT, stdout=log,
                               stderr=subprocess.STDOUT, check=True)
        save(root / "binaries.json", {k: digest(p) for k, p in tools(root, args.family).items()})
        if cases:
            extra(root, args.family, cases)
    require(load(root / "binaries.json") == {k: digest(p) for k, p in tools(root, args.family).items()}, "binary")
    report = verify(args, cases)
    raw = [root / "original" / name for name in ("schedule.json", "trials.jsonl")]
    if cases:
        raw.extend((root / "held").glob("*/*"))
    report["candidate_files"] = {str(p.relative_to(root)): digest(p) for p in raw}
    unchanged(args, meta)
    if args.mode == "check":
        require(exact(load(root / "analysis.json")) == exact(report), "different analysis")
    else:
        save(root / "analysis.json", report)
    print(args.mode, args.family, "original", report.get("rows", report.get("cases")), "held", len(cases))


if __name__ == "__main__":
    main()
