"""Preserve event multiplicities. Test a pattern noticed after the first seed."""

import argparse
from collections import Counter
import csv
from hashlib import sha256
import io
import json
import lzma
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import replay

ARCHIVE = HERE / "trains.jsonl.xz"
RESULTS = HERE / "replay.csv"
CSV_SHA256 = "3800af403c1ed707604b54393fc17b3577bcd6a186412c064242607f1a425cb5"


def capture(base):
    local = json.loads((base / "nest-events.json").read_bytes(), object_pairs_hook=replay.typed)
    peer = json.loads((base / "peer-events.json").read_bytes(), object_pairs_hook=replay.typed)
    first = local["first"]
    if type(first) is not int or first != 1:
        raise ValueError("unexpected first cell")
    trains = [[], []]
    for side in trains:
        side.extend([] for _ in range(1000))
    for sender, when in zip(local["senders"], local["times"], strict=True):
        if type(sender) is not int:
            raise ValueError("sender")
        trains[0][replay.channel(sender - first)].append(replay.grid(when, 1))
    for index, when in peer:
        trains[1][replay.channel(index)].append(replay.grid(when, 1000))
    for side in trains:
        for train in side:
            train.sort()
    return trains


def pack(root, output):
    with lzma.open(output, "xb", preset=4) as handle:
        for seed, threads, form in replay.CASES:
            base = root / f"{seed}-{threads}-{form}"
            replay.check(base.with_suffix(".exit").read_bytes() == b"0\n", "launch")
            case = [seed, threads, form, *capture(base)]
            handle.write(json.dumps(case, separators=(",", ":")).encode("ascii") + b"\n")


def validate(t):
    if (type(t) is not list or len(t) != 1000 or
            any(type(v) is not list or v != sorted(v) or
                any(type(k) is not int or not 0 <= k <= 20000 for k in v) for v in t)):
        raise ValueError("expected 1000 sorted lists of grid indices")


def summary(a, b):
    # Per-channel subtraction, independent of the global pair counts in replay.compare.
    validate(a)
    validate(b)
    missing = extra = equal = 0
    sums, digests = [], []
    for side in (a, b):
        aggregate = Counter()
        h = sha256(b"[")
        first = True
        for i, times in enumerate(side):
            aggregate.update(times)
            for k, count in Counter(times).items():
                if not first:
                    h.update(b",")
                h.update(f"[{i},{k},{count}]".encode("ascii"))
                first = False
        h.update(b"]")
        digests.append(h.hexdigest())
        sums.append(aggregate)
    for left, right in zip(a, b, strict=True):
        equal += left == right
        local, peer = Counter(left), Counter(right)
        missing += sum((local - peer).values())
        extra += sum((peer - local).values())
    x, y = sums
    return (sum(x.values()), sum(y.values()), missing, extra, sum((x - y).values()),
            sum((y - x).values()), equal, *digests)


def pattern(a, b, threads):
    # An exploratory hypothesis, never a substitute for checking each proper channel.
    return sum(series == a[(i // threads + 1) * threads - 1] for i, series in enumerate(b))


def verify(path):
    archive = io.StringIO()
    table = csv.writer(archive, lineterminator="\n")
    table.writerow(replay.FIELDS)
    agreement = Counter()
    unique = Counter()
    with lzma.open(path, "rb") as source:
        for (seed, t, form), line in zip(replay.CASES, source, strict=True):
            s, n, f, local, peer = json.loads(line)
            replay.check(type(s) is int and type(n) is int and (s, n, f) == (seed, t, form), "case")
            table.writerow((s, n, f, *summary(local, peer)))
            agreement[t] += pattern(local, peer, t)
            unique[t] += len({tuple(train) for train in local})
    text = archive.getvalue().encode("ascii")
    replay.check(text == RESULTS.read_bytes() and sha256(text).hexdigest() == CSV_SHA256, "summary")
    for t in replay.THREADS:
        print(f"{t} thread(s), distinct recorded trains {unique[t]}/16000, last of group {agreement[t]}/16000")
        replay.check(agreement[t] == unique[t] == 16000, "recorded train pattern changed")
    print("All 64 archived event comparisons reproduce replay.csv, including discrepancies.")
    return agreement


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pack", nargs=2, type=Path, metavar=("EVENT_DIR", "NEW_XZ"))
    args = parser.parse_args()
    replay.verify_inputs()
    replay.controls()
    a = [[i, i] for i in range(1000)]
    b = [[i | 3, i | 3] for i in range(1000)]
    replay.check(pattern(a, b, 4) == 1000 and pattern(a, a, 4) == 250, "pattern control")
    replay.check(summary(a, b)[:7] == (2000, 2000, 1500, 1500, 1500, 1500, 250), "count control")
    if args.pack:
        pack(*args.pack)
    verify(args.pack[1] if args.pack else ARCHIVE)


if __name__ == "__main__":
    main()
