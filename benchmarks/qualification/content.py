"""Q1: replay the actual per-reply NEST experiment on the candidate SDKs."""

from collections import defaultdict
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
import csv
from datetime import datetime
import io
import os
from pathlib import Path
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from candidate import HERE, ROOT, STUDY, command, decode, digest, exact, identity, initialize, load, parse, require, save, unchanged

sys.path.insert(0, str(STUDY))
import analyze
import compare
import run

GIB = 1 << 30
SMOKE = dict(network="alpha", n=1000, threads=1, delta_ms=5, seed=20261219)
WORKERS, THREADS = 4, 12


def roster(smoke):
    cases = run.plan()
    require(exact(cases) == exact(analyze.design()) and len(cases) == 576, "case roster")
    require(sum(2000 // s["delta_ms"] for s in cases) == 691200, "reply roster")
    require(digest(STUDY / "inputs.sha256") == analyze.FILES["inputs.sha256"], "historical input list")
    # Preserve the workload and its archived build inputs. Only the new candidate
    # manifest and SDKs drive the current build.
    for line in (STUDY / "inputs.sha256").read_text().splitlines()[:11]:
        expected, name = line.split("  ")
        require(digest(ROOT / name) == expected, f"changed workload {name}")
    return [SMOKE] if smoke else cases


def probe(threads):
    code = '''import json, nest, sys
nest.ResetKernel()
nest.local_num_threads = int(sys.argv[1])
print(json.dumps([str(nest.__version__), nest.local_num_threads, nest.total_num_virtual_procs]))'''
    proc = subprocess.run([sys.executable, "-IBc", code, str(threads)], check=True, timeout=90,
                          stdout=subprocess.PIPE, env=dict(os.environ, OMP_NUM_THREADS=str(threads), PYNEST_QUIET="1"))
    require(exact(decode(proc.stdout.splitlines()[-1])) == exact(["3.10.0", threads, threads]), "kernel topology")


def build(root):
    host = HERE / "nest-host/Cargo.toml"
    with (root / "build.log").open("xb") as log:
        subprocess.run(["cargo", "build", "--release", "--locked", "--offline", "--manifest-path", host,
                        "--target-dir", root / "build", "--example", "by_reply"], stdout=log,
                       stderr=subprocess.STDOUT, check=True, timeout=900)
        subprocess.run(["rustc", "--edition", "2021", "-D", "warnings", "-O", STUDY / "recount.rs",
                        "-o", root / "recount"], stdout=log, stderr=subprocess.STDOUT, check=True, timeout=120)


def dispatch(cases, action):
    """Preserve block membership and IDs, not the order in which processes finish."""
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        for first in range(0, len(cases), 72):
            queue = list(enumerate(cases[first:first + 72], first))
            active = {}
            while queue or active:
                free = THREADS - sum(active.values())
                item = next((pair for pair in queue if pair[1]["threads"] <= free), None)
                if item is not None and len(active) < WORKERS:
                    queue.remove(item)
                    active[pool.submit(action, *item)] = item[1]["threads"]
                    continue
                require(active, "unschedulable case")
                done, _ = wait(active, return_when=FIRST_COMPLETED)
                for task in done:
                    del active[task]
                    task.result()


def launch(captures, binary, cases, smoke):
    def trial(index, spec):
        require(shutil.disk_usage(captures).free >= (1 if smoke else 12) * GIB, "disk reserve")
        job = captures / f"{index:04}"
        job.mkdir()
        save(job / "case.json", spec)
        record = run.trial(job, binary, spec)
        save(job / "observation.json", record)
        print(index, record.get("error", "match"), flush=True)

    captures.mkdir()
    dispatch(cases, trial)


def replay(job, spec):
    record = load(job / "observation.json")
    require(exact(load(job / "case.json")) == exact(record["spec"]) == exact(spec), "case identity")
    require(set(record) == {"spec", "started", "elapsed_ns", "comparisons"}
            and datetime.fromisoformat(record["started"]).utcoffset() is not None, "incomplete case")
    require(set(record["elapsed_ns"]) == set(run.ARMS), "missing arm")
    raw, hashes = {}, {name: digest(job / name) for name in ("case.json", "observation.json")}
    for name in run.ARMS:
        duration = record["elapsed_ns"][name]
        require(type(duration) is int and duration > 0, "invalid clock")
        require((job / f"{name}.status").read_text().split() == ["0", str(duration), "False"], "arm failure")
        lines = (job / f"{name}.out").read_bytes().splitlines()
        require(lines and [line for line in lines if line.startswith(b"{")] == [lines[-1]], "arm output")
        raw[name] = job / f"{name}.bin", decode(lines[-1])
        for suffix in ("bin", "out", "err", "status"):
            file = job / f"{name}.{suffix}"
            hashes[file.name] = digest(file)
    fresh = compare.evaluate(raw, spec["n"], 2000 // spec["delta_ms"])
    require(exact(fresh) == exact(record["comparisons"]), "readback disagrees")
    counts = {key: (fresh["reference"] if key in fresh["reference"] else fresh["boundaries"])[key]
              for key in analyze.COUNTS}
    return counts, hashes


def verify(root, cases, smoke):
    captures = root / "captures"
    require(sorted(p.name for p in captures.iterdir()) == [f"{i:04}" for i in range(len(cases))], "inventory")
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        rows = list(pool.map(lambda i: replay(captures / f"{i:04}", cases[i]), range(len(cases))))
    if smoke:
        return rows, {}
    output = subprocess.check_output([root / "recount", captures], timeout=3600)
    reader = csv.DictReader(io.StringIO(output.decode("ascii")))
    require(reader.fieldnames == ["case", *analyze.COUNTS], "Rust columns")
    groups = defaultdict(list)
    for i, ((counts, _), row) in enumerate(zip(rows, reader, strict=True)):
        require(row == {"case": str(i), **{k: str(v) for k, v in counts.items()}}, "Rust recount")
        groups[tuple(cases[i][k] for k in analyze.GROUP)].append(counts)
    require(len(groups) == 72 and all(len(v) == 8 for v in groups.values()), "replication")
    return rows, {"recount.csv": output, "settings.csv": analyze.statistics_csv(groups).encode("ascii")}


def main():
    args = parse()
    meta = identity(args)
    require(meta["python"] == "3.11.15" and run.np.__version__ == "1.26.4", "content interpreter")
    smoke, root = args.mode == "smoke", args.output
    cases = roster(smoke)
    initialize(args, dict(meta, cases=cases, controls=compare.controls(), numpy=run.np.__version__, nest="3.10.0",
                          workers=WORKERS, thread_budget=THREADS))
    binary = root / "build/release/examples/by_reply"
    if args.mode != "check":
        if not smoke:
            require(int(command("sysctl", "-n", "hw.physicalcpu")) >= 16
                    and int(command("sysctl", "-n", "hw.memsize")) >= 64 * GIB, "parallel host")
            require(shutil.disk_usage(root).free >= 48 * GIB, "storage budget")
            require("AC Power" in command("pmset", "-g", "batt").splitlines()[0], "AC power")
        for threads in sorted({case["threads"] for case in cases}):
            probe(threads)
        build(root)
        save(root / "binaries.json", {p.name: digest(p) for p in (binary, root / "recount")})
        launch(root / "captures", binary, cases, smoke)
    require(load(root / "binaries.json") == {p.name: digest(p) for p in (binary, root / "recount")}, "binary")
    rows, reports = verify(root, cases, smoke)
    unchanged(args, meta)
    reports["readback.json"] = (exact(rows) + "\n").encode("ascii")
    for name, data in reports.items():
        if args.mode == "check":
            require((root / name).read_bytes() == data, "changed " + name)
        else:
            with (root / name).open("xb") as out:
                out.write(data)
    print(args.mode, len(rows), "matched trials; one shared reference per trial")


if __name__ == "__main__":
    main()
