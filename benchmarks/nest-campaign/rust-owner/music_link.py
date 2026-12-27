"""Two local MPI jobs per case: NEST output proxy, then a direct MUSIC replay."""

import argparse
from collections import Counter
from hashlib import sha256
from importlib.metadata import version
import json
import math
import os
from pathlib import Path
import shlex
import signal
from statistics import mean, stdev
import subprocess
import sys
import traceback

HERE = Path(__file__).resolve().parent
PREFIX = Path(sys.prefix)
PEER = HERE.parent / "music-threads/music_peer.py"
TEMPLATE = HERE.parent / "harness/music_config.template"
CELLS, DURATION = 128, 100
ARMS = ("proxy", "replay")


def require(value, message):
    if not value:
        raise ValueError(message)


def exact(value):
    return json.dumps(value, sort_keys=True, allow_nan=False)


def save(path, value):
    with path.open("x") as out:
        print(exact(value), file=out)


def read(path):
    def unique(pairs):
        result = dict(pairs)
        require(len(result) == len(pairs), "duplicate key")
        return result
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def integer(n, low, high):
    require(type(n) is int and low <= n <= high, "integer range")
    return n


def events(pairs, first=0, scale=1000):
    counts = Counter()
    for sender, stamp in pairs:
        channel = integer(sender, first, first + CELLS - 1) - first
        require(type(stamp) in (int, float) and math.isfinite(stamp), "time")
        ms = stamp * scale
        step = round(ms * 10)
        require(0 < step <= 10 * DURATION and abs(step / 10 - ms) <= 0.00005, "grid")
        counts[channel, step] += 1
    require(counts, "no events")
    return counts


def trains(counts):
    rows = [[] for _ in range(CELLS)]
    for (channel, step), count in sorted(counts.items()):
        rows[channel].append((step, count))
    return [tuple(row) for row in rows]


def connections(table, target, threads):
    fields = ("source", "receptor", "target", "target_thread")
    require(set(table) == set(fields) and len(table["source"]) == CELLS, "connection columns")
    rows = []
    for source, receptor, dest, thread in zip(*(table[k] for k in fields), strict=True):
        integer(dest, target, target)
        integer(thread, 0, threads - 1)
        rows.append((integer(receptor, 0, CELLS - 1), integer(source, 1, CELLS) - 1))
    return rows


def score(folder, case):
    require(not (folder / "failure.json").exists(), "recorded setup failure")
    for arm in ARMS:
        require(exact(read(folder / (arm + ".exit"))) == "0", "launcher exit")
    data = read(folder / "recorded.json")
    require(set(data) == {"case", "first", "proxy", "recorder", "senders", "times"}
            and exact(data["case"]) == exact(case), "reference")
    first = integer(data["first"], 1, 1)
    local = events(zip(data["senders"], data["times"], strict=True), first, 1)
    require(events(read(folder / "sent.json")) == local, "replay injection")
    tables = read(folder / "connections.json")
    require(set(tables) == {"recorder", "proxy"}, "connection tables")
    t = case["threads"]
    rec = connections(tables["recorder"], integer(data["recorder"], CELLS + 1, 2**31), t)
    require(data["recorder"] != data["proxy"], "one target for both devices")
    rows = connections(tables["proxy"], integer(data["proxy"], CELLS + 1, 2**31), t)
    source = dict(rows)
    require(len(source) == CELLS, "missing receptor")
    expected = trains(local)
    result = dict(case=case, recorded=local.total(), distinct=len(set(expected)),
                  recorder_sources=len({s for _, s in rec}),
                  intended=sum(i == s for i, s in rows),
                  predicted=sum(s == t * (i // t + 1) - 1 for i, s in rows))
    for arm in ARMS:
        remote = events(read(folder / (arm + ".json")))
        actual = trains(remote)
        result[arm] = dict(received=remote.total(), missing=(local - remote).total(), extra=(remote - local).total(),
                           distinct=len(set(actual)), exact=sum(a == b for a, b in zip(expected, actual, strict=True)),
                           by_table=sum(actual[i] == expected[source[i]] for i in range(CELLS)),
                           by_formula=sum(actual[i] == expected[t * (i // t + 1) - 1] for i in range(CELLS)))
    return result


def launch(folder, case):
    folder.mkdir()
    text = TEMPLATE.read_text().replace("STOPTIME", "0.100000").replace("TIMESTEP", "0.001000")
    for name, path in (("NEST", HERE / "music_source.py"), ("PEER", PEER)):
        script = folder / (name + ".sh")
        script.write_text("#!/bin/sh\nexec " + shlex.join([sys.executable, "-IB", str(path)]) + ' "$@"\n')
        script.chmod(0o700)
        text = text.replace(name + "_LAUNCHER", str(script))
    cfg = folder / "case.music"
    cfg.write_text(text.replace("WIDTH", str(CELLS)))
    cmd = [str(PREFIX / "bin/mpiexec"), "--oversubscribe", "-n", "2", str(PREFIX / "bin/music"), str(cfg)]
    for arm in ARMS:
        env = dict(os.environ, PATH=f"{PREFIX}/bin:/usr/bin:/bin", PYNEST_QUIET="1", OPENBLAS_NUM_THREADS="1",
                   OMP_NUM_THREADS=str(case["threads"]), MUSIC_CASE=exact(case), MUSIC_ARM=arm,
                   BENCH_PEER_EVENTS=str(folder / (arm + ".json")))
        with (folder / (arm + ".log")).open("xb") as log:
            with subprocess.Popen(cmd, cwd=folder, env=env, stdout=log, stderr=subprocess.STDOUT,
                                  start_new_session=True) as proc:
                try:
                    rc = proc.wait(120)
                except BaseException:
                    os.killpg(proc.pid, signal.SIGKILL)
                    raise
        save(folder / (arm + ".exit"), rc)
        require(rc == 0, f"{arm} launcher returned {rc}")


def inputs():
    paths = [TEMPLATE, PEER, HERE.parent / "harness/networks.py", HERE / "music_source.py",
             HERE / "music_link.py", HERE / "PROTOCOL.md", HERE / "MUSIC-PROTOCOL.md"]
    return {str(p.relative_to(HERE.parent)): sha256(p.read_bytes()).hexdigest() for p in paths}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("pilot", "run", "check-pilot", "check"))
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    root = args.output.resolve()
    require(not any(c.isspace() for c in str(root)), "use a path without spaces for MUSIC")
    pilot, run = args.action.endswith("pilot"), not args.action.startswith("check")
    seeds = [101] if pilot else range(20261281, 20261286)
    schedule = [dict(seed=s, threads=t, cells=CELLS, duration_ms=DURATION) for s in seeds for t in (1, 2)]
    mpi = subprocess.check_output([PREFIX / "bin/mpiexec", "--version"], text=True).splitlines()[0]
    require(version("music") == "1.2.1" and version("numpy") == "1.26.4" and mpi.endswith(" 5.0.10"), "versions")
    manifest = dict(schedule=schedule, sources=inputs(), python=sys.version.split()[0], music=version("music"), mpi=mpi,
                    revision=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=HERE, text=True).strip())
    if run:
        root.mkdir()
        save(root / "plan.json", manifest)
    require(exact(read(root / "plan.json")) == exact(manifest), "plan or inputs changed")
    results = []
    for case in schedule:
        folder = root / f"{case['seed']}-{case['threads']}"
        try:
            if run:
                launch(folder, case)
            row = score(folder, case)
            if run:
                save(folder / "comparison.json", row)
            require(exact(read(folder / "comparison.json")) == exact(row), "comparison changed")
            print(exact(row), flush=True)
            results.append(row)
        except Exception:
            traceback.print_exc()
            if run:
                save(folder / "failure.json", {"error": traceback.format_exc()})
    expected = {"plan.json"} | {f"{c['seed']}-{c['threads']}" for c in schedule}
    if (len(results) != len(schedule) or inputs() != manifest["sources"]
            or {p.name for p in root.iterdir()} != expected):
        return 2
    for t in (1, 2):
        for arm in ARMS:
            group = [row[arm] for row in results if row["case"]["threads"] == t]
            for key in ("missing", "extra", "exact", "by_table", "by_formula"):
                values = [r[key] for r in group]
                print(t, arm, key, "n", len(values), "mean", mean(values), "sample SD", None if pilot else stdev(values))
    return int(any(row["recorder_sources"] != CELLS or row["intended"] != CELLS
                   or any(row[arm]["exact"] != CELLS for arm in ARMS) for row in results))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        sys.exit(2)
