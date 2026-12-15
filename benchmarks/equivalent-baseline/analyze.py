#!/usr/bin/env python3
"""Analyze the equivalent-semantics layered baseline benchmark.

Usage:
  analyze.py RESULTS_DIR
"""

from __future__ import annotations

import argparse
import json
import statistics
from pathlib import Path

SPIKES = (0, 127, 1788, 87381)
ARMS = (
    ("diy-rs-pipe-l0", "Rust", "pipe", "L0 raw"),
    ("diy-rs-pipe-l1", "Rust", "pipe", "L1 +SHA-256"),
    ("diy-rs-pipe-l2", "Rust", "pipe", "L2 +at-most-once/verdicts"),
    ("diy-rs-pipe-l3", "Rust", "pipe", "L3 +hash-chained transcript"),
    ("ncp2-rs-pipe", "Rust", "pipe", "NCP 2 (core)"),
    ("ncp2-rs-pipe-transcript", "Rust", "pipe", "NCP 2 + transcript"),
    ("diy-py-pipe-l0", "Python", "pipe", "L0 raw"),
    ("diy-py-pipe-l1", "Python", "pipe", "L1 +SHA-256"),
    ("diy-py-pipe-l2", "Python", "pipe", "L2 +at-most-once/verdicts"),
    ("diy-py-pipe-l3", "Python", "pipe", "L3 +hash-chained transcript"),
    ("ncp2-py-pipe", "Python", "pipe", "NCP 2 (core)"),
    ("ncp2-py-pipe-transcript", "Python", "pipe", "NCP 2 + transcript"),
    ("diy-py-zmq-l0", "Python", "zmq-ipc", "L0 raw"),
    ("diy-py-zmq-l1", "Python", "zmq-ipc", "L1 +SHA-256"),
    ("diy-py-zmq-l2", "Python", "zmq-ipc", "L2 +at-most-once/verdicts"),
    ("diy-py-zmq-l3", "Python", "zmq-ipc", "L3 +hash-chained transcript"),
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("results", type=Path)
    args = parser.parse_args()

    schedule = json.loads((args.results / "schedule.json").read_text())
    sloc = json.loads((args.results / "sloc.json").read_text())
    rows = [json.loads(line) for line in (args.results / "runs.jsonl").read_text().splitlines() if line.strip()]

    final: dict[tuple[int, str], dict] = {}
    for row in rows:
        key = (row["block"], row["config"])
        prev = final.get(key)
        if prev is None or prev["returncode"] != 0 or (row["returncode"] == 0 and prev.get("disturbed")):
            final[key] = row

    by_config: dict[str, dict] = {}
    blocks = schedule.get("blocks", 3)
    for (block, config), row in sorted(final.items()):
        entry = by_config.setdefault(
            config,
            {
                "arm": row["arm"],
                "language": row["language"],
                "transport": row["transport"],
                "layer": row["layer"],
                "spikes": row["spikes"],
                "blocks": {},
                "failed_blocks": [],
            },
        )
        if row["returncode"] == 0:
            entry["blocks"][str(block)] = {
                k: row[k] for k in ("median_us", "p95_us", "p99_us", "mean_us", "verify_ms") if k in row
            }
        else:
            entry["failed_blocks"].append(block)

    for entry in by_config.values():
        medians = [b["median_us"] for b in entry["blocks"].values()]
        p95s = [b["p95_us"] for b in entry["blocks"].values()]
        p99s = [b["p99_us"] for b in entry["blocks"].values()]
        entry["complete"] = len(medians) == blocks
        if medians:
            entry["median_us"] = statistics.median(medians)
            entry["min_block_median_us"] = min(medians)
            entry["max_block_median_us"] = max(medians)
            entry["p95_us"] = statistics.median(p95s)
            entry["p99_us"] = statistics.median(p99s)
        verifies = [b["verify_ms"] for b in entry["blocks"].values() if "verify_ms" in b]
        if verifies:
            entry["verify_ms"] = statistics.median(verifies)

    def med(arm: str, n: int) -> float | None:
        return by_config.get(f"{arm}-n{n}", {}).get("median_us")

    ratios = {}
    for n in SPIKES:
        comparisons = [
            ("rs_ncp2_vs_diy_l2", "ncp2-rs-pipe", "diy-rs-pipe-l2"),
            ("rs_ncp2_tr_vs_diy_l3", "ncp2-rs-pipe-transcript", "diy-rs-pipe-l3"),
            ("py_ncp2_vs_diy_pipe_l2", "ncp2-py-pipe", "diy-py-pipe-l2"),
            ("py_ncp2_tr_vs_diy_pipe_l3", "ncp2-py-pipe-transcript", "diy-py-pipe-l3"),
            ("py_ncp2_vs_diy_zmq_l2", "ncp2-py-pipe", "diy-py-zmq-l2"),
            ("py_ncp2_tr_vs_diy_zmq_l3", "ncp2-py-pipe-transcript", "diy-py-zmq-l3"),
        ]
        ratios[str(n)] = {}
        for label, num_arm, den_arm in comparisons:
            a, b = med(num_arm, n), med(den_arm, n)
            if a is not None and b is not None and b > 0:
                ratios[str(n)][label] = round(a / b, 4)

    analysis = {
        "schedule": {k: schedule[k] for k in ("protocol", "protocol_sha256", "commit", "worktree_clean", "python", "rustc", "blocks")},
        "sloc": sloc,
        "configs": by_config,
        "ratios": ratios,
    }
    (args.results / "analysis.json").write_text(json.dumps(analysis, indent=2) + "\n")

    lines = [
        "# Equivalent-semantics baseline summary",
        "",
        f"Commit `{schedule['commit'][:12]}` (clean: `{schedule['worktree_clean']}`), Python `{schedule['python']}`, `{schedule['rustc']}`.",
        "",
        "## Implementation code size (SLOC, excluding blanks and comments)",
        "",
        "| Stack | L0 raw | L1 +SHA-256 | L2 +at-most-once/verdicts | L3 +transcript & verify |",
        "| --- | ---: | ---: | ---: | ---: |",
        f"| Python DIY (cumulative SLOC) | {sloc['python_diy']['cumulative']['L0']} | {sloc['python_diy']['cumulative']['L1']} | {sloc['python_diy']['cumulative']['L2']} | {sloc['python_diy']['cumulative']['L3']} |",
        f"| Rust DIY (cumulative SLOC) | {sloc['rust_diy']['cumulative']['L0']} | {sloc['rust_diy']['cumulative']['L1']} | {sloc['rust_diy']['cumulative']['L2']} | {sloc['rust_diy']['cumulative']['L3']} |",
        "",
        "## Median call latency across blocks (microseconds)",
        "",
        "| Language | Transport | Layer | N = 0 | N = 127 | N = 1788 | N = 87381 (1 MiB) |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: |",
    ]
    for arm, lang, transport, label in ARMS:
        vals = [f"{med(arm, n):.2f}" if med(arm, n) is not None else "—" for n in SPIKES]
        lines.append(f"| {lang} | {transport} | {label} | " + " | ".join(vals) + " |")
    lines += [
        "",
        "## NCP 2 / DIY equivalent-semantics latency ratios (< 1.00 means NCP 2 is faster)",
        "",
        "| Comparison | N = 0 | N = 127 | N = 1788 | N = 87381 |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for label, pretty in [
        ("rs_ncp2_vs_diy_l2", "Rust NCP 2 / Rust DIY L2 (pipe)"),
        ("rs_ncp2_tr_vs_diy_l3", "Rust NCP 2+Tap / Rust DIY L3 (pipe)"),
        ("py_ncp2_vs_diy_pipe_l2", "Python NCP 2 / Python DIY L2 (pipe)"),
        ("py_ncp2_tr_vs_diy_pipe_l3", "Python NCP 2+Tap / Python DIY L3 (pipe)"),
        ("py_ncp2_vs_diy_zmq_l2", "Python NCP 2 (pipe) / Python DIY L2 (ZeroMQ IPC)"),
        ("py_ncp2_tr_vs_diy_zmq_l3", "Python NCP 2+Tap (pipe) / Python DIY L3 (ZeroMQ IPC)"),
    ]:
        vals = [f"{ratios[str(n)].get(label, 0):.3f}x" if label in ratios[str(n)] else "—" for n in SPIKES]
        lines.append(f"| {pretty} | " + " | ".join(vals) + " |")
    (args.results / "summary.md").write_text("\n".join(lines) + "\n")
    print(f"wrote {args.results / 'analysis.json'} and {args.results / 'summary.md'}")


if __name__ == "__main__":
    main()
