"""Run content protocol 6 from an export. Keep the four binary observations locally."""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import compare
from compare import require

ROOT = HERE.parents[2]
HARNESS = HERE.parent / "harness"
PLAN = HERE.parent / "PROTOCOL-CONTENT-6.md"
PLAN_SHA = "b72f78f3c9ccb482cbe97462a7eb83c24f05c052d82b43466f7ffd9ddad35917"
NETWORKS = ("alpha", "brunel", "aeif", "hh", "izhikevich", "gif", "precise", "brunel_stdp")
ARMS = ("whole", "stepped", "python", "rust")


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "duplicate key")
    return result


def code(value):
    return json.dumps(value, separators=(",", ":"), sort_keys=True, allow_nan=False)


def plan():
    rows = []
    for block in range(8):
        items = []
        for name, cells in [(key, 1000) for key in NETWORKS] + [("brunel", 10000)]:
            for threads in (1, 2, 4, 8):
                for interval in (1, 5):
                    key = f"{block}/{name}/{cells}/{threads}/{interval}"
                    spec = dict(network=name, n=cells, threads=threads, delta_ms=interval, seed=20261220 + block)
                    items.append((sha256(key.encode("ascii")).hexdigest(), spec))
        rows.extend(s for _, s in sorted(items))
    require(len(rows) == len(set(map(code, rows))) == 576, "plan")
    return rows


def sources():
    files = [PLAN, HERE / "compare.py", HERE / "observe.py", Path(__file__).resolve()]
    files += [HARNESS / path for path in ("networks.py", "networks7.py", "ncp2_contract.json", "ncp2_owner7.py",
                                         "ncp2-rust7/examples/by_reply.rs", "ncp2-rust7/Cargo.toml",
                                         "ncp2-rust7/Cargo.lock")]
    files += [ROOT / "rust/Cargo.toml", *sorted((ROOT / "rust/src").rglob("*.rs")),
              *sorted((ROOT / "python/ncp").rglob("*.py"))]
    require(len(files) >= 30 and sha256(PLAN.read_bytes()).hexdigest() == PLAN_SHA, "sources")
    return "".join(f"{sha256(path.read_bytes()).hexdigest()}  {path.relative_to(ROOT)}\n" for path in files)


def same_or_write(path, data):
    if path.exists():
        require(path.read_bytes() == data, f"changed {path.name}")
    else:
        with path.open("xb") as file:
            file.write(data)


def run_arm(root, binary, arm, spec):
    target = root / (arm + ".bin")
    command = [sys.executable, "-s", str(HERE / "observe.py"), arm, code(spec), str(target)]
    if arm == "rust":
        command = [str(binary), code(spec), str(target), str(HARNESS / "ncp2_contract.json"),
                   sys.executable, "-s", str(HARNESS / "ncp2_owner7.py")]
    env = dict(os.environ, OMP_NUM_THREADS=str(spec["threads"]), OPENBLAS_NUM_THREADS="1",
               PYTHONDONTWRITEBYTECODE="1", PYNEST_QUIET="1", PYTHONNOUSERSITE="1",
               PYTHONPATH=os.pathsep.join(map(str, (ROOT / "python", HARNESS))))
    start = time.monotonic_ns()
    proc = subprocess.Popen(command, cwd=root, env=env, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, start_new_session=True)
    timeout = False
    try:
        output, error = proc.communicate(timeout=900)
    except subprocess.TimeoutExpired:
        timeout = True
        os.killpg(proc.pid, signal.SIGKILL)
        output, error = proc.communicate()
    wall = time.monotonic_ns() - start
    (root / f"{arm}.err").write_bytes(error)
    (root / f"{arm}.out").write_bytes(output)
    (root / f"{arm}.status").write_text(f"{proc.returncode} {wall} {timeout}\n")
    require(not timeout and proc.returncode == 0, f"{arm} exit {proc.returncode} timeout={timeout}")
    # C library start-up messages can precede the single report.
    lines = [line for line in output.splitlines() if line.startswith(b"{")]
    require(len(lines) == 1 and output.splitlines()[-1] == lines[0], f"{arm} summary")
    return target, json.loads(lines[0], object_pairs_hook=unique), wall


def trial(root, binary, spec):
    raw = {}
    observation = dict(spec=spec, started=datetime.now(timezone.utc).isoformat(), elapsed_ns={})
    try:
        for arm in ARMS:
            path, data, wall = run_arm(root, binary, arm, spec)
            raw[arm] = path, data
            observation["elapsed_ns"][arm] = wall
        observation["comparisons"] = compare.evaluate(raw, spec["n"], 2000 // spec["delta_ms"])
    except Exception as failure:
        import traceback
        (root / "failure.log").write_text(traceback.format_exc())
        observation["error"] = f"{type(failure).__name__} {failure}"
    return observation


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--development", action="store_true")
    args = parser.parse_args()
    require(sys.version_info[:2] == (3, 11) and np.__version__ == "1.26.4", "versions")
    require(sources().encode("ascii") == (HERE / "inputs.sha256").read_bytes(), "changed source")
    checks = compare.controls()
    root = args.work.resolve()
    root.mkdir(exist_ok=True)
    binary = args.binary.resolve(strict=True)
    cases = plan()
    if args.development:
        cases = [dict(network=name, n=cells, threads=t, delta_ms=d, seed=20261219)
                 for name, cells, t, d in (("precise", 1000, 4, 1), ("brunel_stdp", 1000, 8, 5),
                                           ("brunel", 10000, 1, 5))]
    design = dict(protocol=PLAN_SHA, source=sha256(sources().encode("ascii")).hexdigest(),
                  binary=sha256(binary.read_bytes()).hexdigest(), python=sys.version.split()[0],
                  numpy=np.__version__, controls=checks, cases=cases, development=args.development)
    same_or_write(root / "plan.json", (code(design) + "\n").encode("ascii"))
    failed = 0
    for i, spec in enumerate(cases):
        job = root / f"{i:04}"
        done = job / "observation.json"
        if done.exists():
            record = json.loads(done.read_bytes(), object_pairs_hook=unique)
            require(code(record["spec"]) == code(spec) and (("error" in record) != ("comparisons" in record)),
                    "recovery")
        else:
            if job.exists():
                record = dict(spec=spec, error="interrupted, do not overwrite")
            else:
                job.mkdir()
                record = trial(job, binary, spec)
            same_or_write(done, (code(record) + "\n").encode("ascii"))
        failed += "error" in record
        print(i, code(spec), record.get("error", "match"), flush=True)
    print(f"{len(cases)} complete records, {failed} failed")
    return int(failed != 0)


if __name__ == "__main__":
    sys.exit(main())
