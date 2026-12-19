"""Run or compare 64 local MUSIC cases. Exit 1 for any content mismatch."""

import argparse
from collections import Counter
import csv
from hashlib import sha256
import io
import json
import math
import os
from pathlib import Path
from statistics import mean, median, stdev
import subprocess
import sys

HERE = Path(__file__).resolve().parent
SEEDS = range(20261025, 20261033)
THREADS = (1, 2, 4, 8)
FORMS = ("each", "list")
CASES = [(s, t, f) for s in SEEDS for t in THREADS for f in FORMS]
FIELDS = ("seed", "threads", "form", "recorded", "received", "missing", "extra",
          "missing_times", "extra_times", "equal_channels", "recorder_digest", "peer_digest")


def check(ok, message):
    if not ok:
        raise ValueError(message)


def verify_inputs():
    lines = (HERE / "replay.sha256").read_text().splitlines()
    check(len(set(lines)) == len(lines) == 6, "source list")
    for line in lines:
        digest, name = line.split("  ")
        check(sha256((HERE.parent / name).read_bytes()).hexdigest() == digest, name)


def launch(root):
    root.mkdir(exist_ok=False)
    for seed, threads, form in CASES:
        case = root / f"{seed}-{threads}-{form}"
        command = [sys.executable, "-s", str(HERE / "compare.py"), "brunel", "1000",
                   str(threads), "1", str(seed), str(case)]
        with case.with_suffix(".log").open("xb") as log:
            result = subprocess.run(command, env=dict(os.environ, CONNECT_FORM=form,
                                    PYTHONDONTWRITEBYTECODE="1", PYTHONNOUSERSITE="1"),
                                    stdout=log, stderr=subprocess.STDOUT, timeout=660)
        case.with_suffix(".exit").write_text(f"{result.returncode}\n")


def grid(t, factor):
    check(type(t) in (float, int) and math.isfinite(t) and t >= 0, "time")
    value = factor * t
    index = round(value * 10)
    check(abs(index / 10 - value) <= 0.00005 and index <= 20000, "off grid")
    return index


def channel(index):
    check(type(index) is int and 0 <= index < 1000, "channel")
    return index


def digest(counts):
    # The order in which the simulator writes concurrent events is immaterial.
    triples = [[i, t, count] for (i, t), count in sorted(counts.items())]
    return sha256(json.dumps(triples, separators=(",", ":")).encode("ascii")).hexdigest()


def compare(nest, peer):
    first = nest["first"]
    check(type(first) is int and first > 0, "first cell")
    check(all(type(x) is int for x in nest["senders"]), "cell")
    local = Counter((channel(n - first), grid(t, 1))
                    for n, t in zip(nest["senders"], nest["times"], strict=True))
    remote = Counter((channel(i), grid(t, 1000)) for i, t in peer)
    check(local and remote, "empty run")
    missing, extra = local - remote, remote - local
    changed = {i for i, _ in missing} | {i for i, _ in extra}
    def times(events):
        result = Counter()
        for (_, k), count in events.items():
            result[k] += count
        return result
    a, b = times(local), times(remote)
    return (local.total(), remote.total(), missing.total(), extra.total(),
            (a - b).total(), (b - a).total(), 1000 - len(changed), digest(local), digest(remote))


def typed(pairs):
    values = dict(pairs)
    check(len(values) == len(pairs), "duplicate key")
    return values


def collect(root):
    output = io.StringIO()
    table = csv.writer(output, lineterminator="\n")
    table.writerow(FIELDS)
    for seed, threads, form in CASES:
        base = root / f"{seed}-{threads}-{form}"
        check(base.with_suffix(".exit").read_text() == "0\n", f"launch failed at {base.name}")
        nest = json.loads((base / "nest-events.json").read_bytes(), object_pairs_hook=typed)
        peer = json.loads((base / "peer-events.json").read_bytes(), object_pairs_hook=typed)
        table.writerow((seed, threads, form, *compare(nest, peer)))
    return output.getvalue()


def report(text):
    reader = csv.DictReader(io.StringIO(text))
    check(tuple(reader.fieldnames) == FIELDS, "columns")
    table = list(reader)
    check([(int(r["seed"]), int(r["threads"]), r["form"]) for r in table] == CASES, "design")
    failures = 0
    for row in table:
        check(len(row) == len(FIELDS), "extra columns")
        a, b, m, e, mt, et, equal = (int(row[k]) for k in FIELDS[3:10])
        check(0 <= mt <= m <= a and 0 <= et <= e <= b and a > 0 and b > 0 and
              a - m == b - e and a - mt == b - et and 0 <= equal <= 1000, "counts")
        for key in FIELDS[-2:]:
            check(len(row[key]) == 64 and bytes.fromhex(row[key]).hex() == row[key], "digest")
        check((equal == 1000) == (m == e == 0) == (row["recorder_digest"] == row["peer_digest"]),
              "equality")
        failures += m + e > 0
    for threads in THREADS:
        for form in FORMS:
            records = [r for r in table if int(r["threads"]) == threads and r["form"] == form]
            print(threads, form, "complete", sum(r["equal_channels"] == "1000" for r in records), "of", len(records))
            for key in ("missing", "extra", "equal_channels"):
                v = [int(x[key]) for x in records]
                print(key, f"mean {mean(v):.3f} sd {stdev(v):.3f} median {median(v):.1f} range {min(v)}..{max(v)}")
    pairs = sum(all(a[k] == b[k] for k in FIELDS[3:])
                for a, b in zip(table[::2], table[1::2], strict=True))
    print(f"{pairs}/32 pairs have equal counts and digests for both connection forms")
    print(f"{failures}/64 runs failed the channel and time comparison")
    return int(failures != 0)


def controls():
    a = dict(first=4, senders=[4, 5, 5], times=[1.0, 1.1, 1.1])
    b = [[1, .0011], [1, .0011], [0, .001]]
    check(compare(a, b)[2:7] == (0, 0, 0, 0, 1000), "reordered control")
    check(compare(a, [[0, .0011], *b[1:]])[2:7] == (1, 1, 0, 0, 998), "wrong channel")
    check(compare(a, b[1:])[2:7] == (1, 0, 1, 0, 999), "missing copy")
    for bad in ([], [[0, .001001]], [[-1, .001]], [[True, .001]], [[0, float("nan")]]):
        try:
            compare(a, bad)
        except ValueError:
            continue
        raise RuntimeError(f"accepted invalid event list {bad}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path, nargs="?", help="capture directory, omit to read the retained table")
    parser.add_argument("--launch", action="store_true", help="create a fresh capture with 64 runs")
    parser.add_argument("--output", type=Path, help="save a new table without replacing an earlier one")
    args = parser.parse_args()
    verify_inputs()
    controls()
    if args.launch:
        check(args.work is not None, "launch needs a new directory")
        launch(args.work.resolve())
    saved = HERE / "replay.csv"
    if args.work is not None:
        text = collect(args.work)
        if args.output:
            with args.output.open("x", encoding="ascii", newline="") as out:
                out.write(text)
        if saved.exists():
            print("Identical to retained table:", saved.read_bytes() == text.encode("ascii"))
    else:
        check(not args.output, "output needs event files")
        text = saved.read_text(encoding="ascii")
    return report(text)


if __name__ == "__main__":
    sys.exit(main())
