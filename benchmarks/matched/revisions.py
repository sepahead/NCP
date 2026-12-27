#!/usr/bin/env python3
"""Check the candidate speed bisection. Include second parses in the primary result."""

from __future__ import annotations

import argparse
from collections import defaultdict
from pathlib import Path
import random
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from experiment import HERE, decode, exact, number, require, spread

sys.path.insert(0, str(HERE.parent / "comparison/speed-by-revision"))
from run_bisection import COMMITS  # noqa: E402


def check(directory, candidate):
    plan = decode((directory / "schedule.json").read_bytes())
    runs = iter(decode(line) for line in (directory / "runs.jsonl").read_bytes().splitlines())
    old = candidate is None
    seed = 20261215 if old else 20261227
    runner = "c07127c9e5ca0b1f4c1d83125601e4d5f1496c8e" if old else candidate
    require(re.fullmatch("[a-f0-9]{40}", runner), "full runner revision")
    commits = [c for c, _, _ in COMMITS] + ([] if old else [candidate])
    require([item["commit"] for item in plan["commits"]] == commits, "revision roster")
    ids = [c[:7] for c in commits]
    require(len(set(ids)) == len(ids), "overlapping revision IDs")
    require(
        exact([plan[k] for k in ("runner_commit", "runner_clean", "seed", "rounds")])
        == exact([runner, True, seed, 20]),
        "runner identity",
    )
    sizes = {"rust": (20000, 2000), "python": (3000, 300)}
    for language, (calls, warmup) in sizes.items():
        require((plan[language]["calls"], plan[language]["warmup"]) == (calls, warmup), "calls")
    rng = random.Random(seed)
    groups = defaultdict(list)
    disturbed = 0
    for block in range(20):
        order = [(key, lang) for key in ids for lang in sizes]
        rng.shuffle(order)
        for key, lang in order:
            for attempt in range(1, 4):
                row = next(runs, None)
                require(row is not None, "missing trial")
                observed = [row[k] for k in ("round", "commit", "language", "attempt", "calls", "warmup")]
                require(exact(observed) == exact([block, key, lang, attempt, *sizes[lang]]), "trial identity")
                require(type(row["disturbed"]) is bool, "disturbance flag")
                if lang == "python":
                    require(
                        type(row["second_parse"]) is bool and exact(row["body"]) == '{"count":13}',
                        "Python result",
                    )
                quantiles = [row[k] for k in ("min_us", "p05_us", "median_us", "p95_us", "p99_us")]
                require(
                    all(number(x) and x > 0 for x in quantiles) and sorted(quantiles) == quantiles,
                    "latency order",
                )
                if not row["disturbed"]:
                    groups[key, lang].append(row)
                    break
                disturbed += 1
            else:
                raise ValueError(f"no valid run in block {block}: {key} {lang}")
    require(not list(runs), "extra trials")
    result = dict(runner=runner, disturbed_attempts=disturbed, groups={})
    for lang in sizes:
        for key in ids:
            rows = groups[key, lang]
            group = dict(
                p50_us=spread([r["median_us"] for r in rows]),
                p99_us=spread([r["p99_us"] for r in rows]),
                second_parses=sum(r.get("second_parse", False) for r in rows),
            )
            ref = groups[ids[0], lang]
            group["paired_p50_ratio"] = spread(
                [r["median_us"] / b["median_us"] for r, b in zip(rows, ref, strict=True)]
            )
            group["ratio_of_p50_medians"] = (
                group["p50_us"]["median"] / spread([r["median_us"] for r in ref])["median"]
            )
            result["groups"][f"{key}-{lang}"] = group
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--also", help="full candidate commit, also the runner revision")
    group.add_argument("--historical", action="store_true", help="verify the old ten-revision third run only")
    args = parser.parse_args()
    print(exact(check(args.directory, args.also)))
