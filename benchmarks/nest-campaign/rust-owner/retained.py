"""Export private captures without machine paths. Replay the compact records with stdlib Python."""

import argparse
from hashlib import sha256
import json
import lzma
import math
from pathlib import Path
import re
from statistics import mean, stdev
import struct
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import music_link as music
from music_link import exact, read, require

BUILDS = {"3.10.0": ("3.11.15", "1.26.4"), "3.11.0": ("3.11.13", "2.4.6")}
MODELS = ("precise", "brunel_stdp")
ARMS = ("whole", "stepped", "python", "rust")
MUSIC_FILES = ("proxy.exit", "replay.exit", "recorded.json", "connections.json", "proxy.json",
               "sent.json", "replay.json", "comparison.json")


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def compact(checks, blob, whole):
    a, sizes = checks.devices(blob, 1 if whole else 100)
    counts, volts = sizes
    rows, start = [], 0
    for length in counts:
        end = start + length
        rows.append(sorted([int(cell), int(grid), f"{int(bits):016x}"] for cell, grid, bits in
                           zip(a[0][start:end], a[1][start:end], a[2][start:end].view("<u8"), strict=True)))
        start = end
    def voltage(by_read):
        return checks.compare.identity(checks.compare.sort_rows(a[3:], volts, by_read))
    return dict(spikes=rows, voltage_sizes=volts, voltage_total=voltage(False),
                voltage_by_read=None if whole else voltage(True))


def export(root, paths):
    # This operation needs the SDKs and NumPy. Recompare values before reducing the records.
    import run
    import checks

    root.mkdir()
    plans, records = {}, []
    for version, path in zip(BUILDS, paths[:2], strict=True):
        plan = plans[version] = read(path / "plan.json")
        require(plan["sources"] == run.inputs() and plan["nest"] == version, "NCP sources or version")
        for seed, threads in run.settings(False):
            folder = path / f"{seed}-{threads}"
            specs = {m: run.config(m, seed, threads) for m in MODELS}
            summary = run.check_trial(folder, specs)
            require(exact(summary) == exact(read(folder / "result.json")), "NCP result")
            receipts = read(folder / "receipts.json")
            for row in summary:
                model = row["model"]
                case = folder / model
                arms = {}
                for arm in ARMS:
                    if arm in run.ARMS:
                        blob = checks.coupled(case / arm, specs[model], receipts[arm][model])
                    else:
                        blob = (case / (arm + ".bin")).read_bytes()
                    arms[arm] = compact(checks, blob, arm == "whole")
                raw = {str(f.relative_to(case)): digest(f) for f in case.rglob("*") if f.is_file()}
                records.append(dict(nest=version, summary=row, raw=raw, arms=arms))
    path = paths[2]
    plans["music"] = read(path / "plan.json")
    require(plans["music"]["sources"] == music.inputs(), "MUSIC sources")
    cases = []
    for case in plans["music"]["schedule"]:
        folder = path / f"{case['seed']}-{case['threads']}"
        result = music.score(folder, case)
        files = {name: read(folder / name) for name in MUSIC_FILES}
        require(exact(result) == exact(files["comparison.json"]), "MUSIC result")
        cases.append(files)
    hashes = {}
    for name, values in (("owners", records), ("music", cases)):
        file = root / (name + ".jsonl.xz")
        with lzma.open(file, "xt", encoding="ascii", preset=3) as out:
            for value in values:
                print(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False), file=out)
        hashes[file.name] = digest(file)
    plan_ids = {name: digest(path / "plan.json") for name, path in zip(plans, paths, strict=True)}
    manifest = dict(plans=plans, plan_sha256=plan_ids, records=hashes,
                    tools={name: digest(HERE / name) for name in ("controls.py", "retained.py")})
    (root / "manifest.json").write_text(json.dumps(manifest, sort_keys=True, indent=2) + "\n")


def spike_digest(reads):
    # Independent of NumPy and the original event sorter. The column order matches compare.py.
    rows = []
    for tick, events in enumerate(reads):
        for cell, step, word in events:
            music.integer(cell, 1, 128)
            music.integer(step, 1, 1000)
            require(re.fullmatch("[0-9a-f]{16}", word) and math.isfinite(struct.unpack(">d", bytes.fromhex(word))[0]),
                    "offset")
            rows.append((tick, cell, step, int(word, 16)))
    require(rows and rows == sorted(rows), "event order")
    h = sha256()
    for column, fmt in zip(zip(*rows, strict=True), ("I", "I", "q", "Q"), strict=True):
        data = struct.pack(f"<{len(rows)}{fmt}", *column)
        h.update(struct.pack("<Q", len(data)))
        h.update(data)
    return h.hexdigest(), len(rows), sum(r[3] != 0 for r in rows)


def check_owner(record, version, seed, threads, model):
    require(set(record) == {"nest", "arms", "summary", "raw"} and record["nest"] == version, "owner row")
    raw = record["raw"]
    names = {"whole.bin", "stepped.bin"} | {f"{a}/{f}" for a in ("python", "rust")
                                             for f in ("client.ncpt", "history.jsonl")}
    require(set(raw) == names and all(re.fullmatch("[0-9a-f]{64}", h) for h in raw.values()), "capture IDs")
    arms = record["arms"]
    require(set(arms) == set(ARMS), "arm roster")
    reference = arms["stepped"]
    events = reference["spikes"]
    require(len(events) == 100 and [] in events, "quiet replies")
    spike_id, count, offsets = spike_digest(events)
    require(model != "precise" or offsets > 0, "missing offsets")
    require(all(re.fullmatch("[0-9a-f]{64}", reference[k]) for k in ("voltage_total", "voltage_by_read")),
            "voltage IDs")
    require(exact(reference["voltage_sizes"]) == exact([0] + [1280] * 99), "meter counts")
    whole = dict(spikes=[sorted(event for tick in events for event in tick)], voltage_sizes=[126720],
                 voltage_total=reference["voltage_total"], voltage_by_read=None)
    require(exact(arms["whole"]) == exact(whole), "whole-run records")
    require(set(reference) == set(whole), "reference keys")
    for arm in ("python", "rust"):
        require(exact(arms[arm]) == exact(reference), f"{arm} per-reply records")
    row = dict(model=model, cells=128, interval_ms=1, seed=seed, threads=threads, ticks=100,
               spikes=count, quiet=events.count([]), nonzero_offsets=offsets, voltage=126720,
               spike_digest=spike_id, voltage_digest=reference["voltage_by_read"])
    require(exact(record["summary"]) == exact(row), "retained NCP summary")
    return row


def lines(root, hashes, name):
    path = root / name
    require(hashes[name] == digest(path), "record digest")
    with lzma.open(path, "rt", encoding="ascii") as source:
        for line in source:
            record = json.loads(line)
            require(line == json.dumps(record, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n",
                    "noncanonical record or duplicate key")
            yield record


def check(root):
    manifest = read(root / "manifest.json")
    plans, hashes = manifest["plans"], manifest["records"]
    require(set(manifest) == {"plans", "plan_sha256", "records", "tools"} and set(plans) == {*BUILDS, "music"}
            and set(hashes) == {"owners.jsonl.xz", "music.jsonl.xz"}, "manifest")
    require(set(manifest["plan_sha256"]) == set(plans), "plan roster")
    for name, plan in plans.items():
        text = exact(plan) if name == "music" else json.dumps(plan, sort_keys=True, separators=(",", ":"))
        require(sha256((text + "\n").encode()).hexdigest() == manifest["plan_sha256"][name], "plan identity")
        require(re.fullmatch("[0-9a-f]{40}", plan["revision"]) and plan["sources"] and all(
            re.fullmatch("[0-9a-f]{64}", value) for value in plan["sources"].values()), "source IDs")
    require(plans["3.10.0"]["sources"] == plans["3.11.0"]["sources"], "different owner sources")
    require(manifest["tools"] == {name: digest(HERE / name) for name in ("controls.py", "retained.py")}, "tools")
    cases = []
    for version, (python, numpy) in BUILDS.items():
        plan = plans[version]
        schedule = [[s, t] for s in range(20261271, 20261276) for t in (1, 2)]
        require(set(plan) == {"pilot", "nest", "python", "numpy", "schedule", "revision", "sources", "extension_sha256"}
                and plan["pilot"] is False and (plan["nest"], plan["python"], plan["numpy"]) == (version, python, numpy)
                and re.fullmatch("[0-9a-f]{64}", plan["extension_sha256"])
                and exact(plan["schedule"]) == exact(schedule), "NCP plan")
        cases.extend((version, s, t, m) for s, t in schedule for m in MODELS)
    rows = [check_owner(record, *case) for record, case in zip(lines(root, hashes, "owners.jsonl.xz"), cases, strict=True)]
    for version in BUILDS:
        group = [row for row, case in zip(rows, cases, strict=True) if case[0] == version]
        print(version, len(group), "matched trials per owner", {key: sum(r[key] for r in group)
                                                            for key in ("ticks", "quiet", "spikes", "voltage", "nonzero_offsets")})
    plan = plans["music"]
    schedule = [dict(seed=s, threads=t, cells=128, duration_ms=100) for s in range(20261281, 20261286) for t in (1, 2)]
    require(set(plan) == {"schedule", "python", "music", "mpi", "sources", "revision"}
            and exact(plan["schedule"]) == exact(schedule) and plan["music"] == "1.2.1"
            and plan["python"] == "3.11.15" and plan["mpi"] == "mpiexec (Open MPI) 5.0.10", "MUSIC plan")
    comparisons = []
    for files, case in zip(lines(root, hashes, "music.jsonl.xz"), schedule, strict=True):
        require(set(files) == set(MUSIC_FILES), "MUSIC records")
        with tempfile.TemporaryDirectory() as tmp:
            for name in MUSIC_FILES:
                music.save(Path(tmp) / name, files[name])
            row = music.score(Path(tmp), case)
        require(exact(row) == exact(files["comparison.json"]), "MUSIC recount")
        comparisons.append(row)
        if case["seed"] == 20261285 and case["threads"] == 2:
            table = files["connections.json"]["proxy"]
            pairs = sorted(zip(table["receptor"], table["source"], strict=True))
            print("Seed 20261285, two threads, (receptor, source):", pairs[:8])
            print("Recorded", row["recorded"], "proxy", row["proxy"], "replay", row["replay"])
    for threads in (1, 2):
        group = [r for r in comparisons if r["case"]["threads"] == threads]
        for arm in music.ARMS:
            counts = [r[arm] for r in group]
            print(threads, arm, "n=5", {k: sum(c[k] for c in counts) for k in ("exact", "by_table", "missing", "extra")})
            for key in ("missing", "extra"):
                values = [r[key] for r in counts]
                print(key, "mean", mean(values), "sample SD", stdev(values))
    discrepancies = sum(any(r[a]["exact"] != 128 for a in music.ARMS) for r in comparisons)
    print("Replay complete. MUSIC cases with delivery discrepancies:", discrepancies, "of", len(comparisons))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, nargs="?", default=HERE / "records")
    parser.add_argument("--export", nargs=3, type=Path, metavar=("NCP_310", "NCP_311", "MUSIC"))
    args = parser.parse_args()
    if args.export:
        export(args.root, args.export)
    check(args.root)
