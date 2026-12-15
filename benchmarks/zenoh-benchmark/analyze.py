#!/usr/bin/env python3
"""Analyze the NCP 2 Zenoh binding benchmark.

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
    ("ncp2-zenoh-rust-rust", "NCP 2 over Zenoh (Rust -> Rust)"),
    ("raw-zenoh-rust", "Raw Zenoh, TCP (Rust -> Rust)"),
    ("raw-zenoh-rust-sha256", "Raw Zenoh + SHA-256, TCP (Rust -> Rust)"),
    ("ncp2-tcp-rust-rust", "NCP 2 over TCP byte-stream (Rust -> Rust)"),
    ("ncp2-zenoh-python-python", "NCP 2 over Zenoh (Python -> Python)"),
    ("raw-zenoh-python", "Raw Zenoh, TCP (Python -> Python)"),
    ("raw-zenoh-python-sha256", "Raw Zenoh + SHA-256, TCP (Python -> Python)"),
    ("ncp2-tcp-python-python", "NCP 2 over TCP byte-stream (Python -> Python)"),
    ("ncp2-zenoh-python-rust", "NCP 2 over Zenoh (Python -> Rust)"),
    ("ncp2-zenoh-rust-python", "NCP 2 over Zenoh (Rust -> Python)"),
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("results", type=Path)
    args = parser.parse_args()

    schedule = json.loads((args.results / "schedule.json").read_text())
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
            {"arm": row["arm"], "spikes": row["spikes"], "blocks": {}, "failed_blocks": []},
        )
        if row["returncode"] == 0:
            entry["blocks"][str(block)] = {
                k: row[k] for k in ("median_us", "p95_us", "p99_us", "mean_us") if k in row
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

    def med(arm: str, n: int) -> float | None:
        return by_config.get(f"{arm}-n{n}", {}).get("median_us")

    overhead = {}
    for n in SPIKES:
        overhead[str(n)] = {}
        for key, a, b in [
            ("rust_ncp2_over_raw_zenoh_sha256", "ncp2-zenoh-rust-rust", "raw-zenoh-rust-sha256"),
            ("rust_zenoh_over_tcp", "ncp2-zenoh-rust-rust", "ncp2-tcp-rust-rust"),
            ("python_ncp2_over_raw_zenoh_sha256", "ncp2-zenoh-python-python", "raw-zenoh-python-sha256"),
            ("python_zenoh_over_tcp", "ncp2-zenoh-python-python", "ncp2-tcp-python-python"),
        ]:
            va, vb = med(a, n), med(b, n)
            if va is not None and vb is not None and vb > 0:
                overhead[str(n)][key] = {"ratio": round(va / vb, 4), "delta_us": round(va - vb, 2)}

    analysis = {
        "schedule": {k: schedule[k] for k in ("protocol", "protocol_sha256", "commit", "worktree_clean", "python", "rustc", "blocks")},
        "configs": by_config,
        "overhead": overhead,
    }
    (args.results / "analysis.json").write_text(json.dumps(analysis, indent=2) + "\n")

    lines = [
        "# Zenoh binding benchmark summary",
        "",
        f"Commit `{schedule['commit'][:12]}` (clean: `{schedule['worktree_clean']}`), Python `{schedule['python']}`, `{schedule['rustc']}`.",
        "",
        "## Median call latency across blocks (microseconds)",
        "",
        "| Arm | N = 0 | N = 127 | N = 1788 | N = 87381 (1 MiB) |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for arm, label in ARMS:
        vals = [f"{med(arm, n):.2f}" if med(arm, n) is not None else "—" for n in SPIKES]
        lines.append(f"| {label} | " + " | ".join(vals) + " |")
    lines += [
        "",
        "## Overhead ratios (and added latency in microseconds)",
        "",
        "| Comparison | N = 0 | N = 127 | N = 1788 | N = 87381 |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for key, label in [
        ("rust_ncp2_over_raw_zenoh_sha256", "Rust: NCP 2 Zenoh / Raw Zenoh + SHA-256"),
        ("rust_zenoh_over_tcp", "Rust: NCP 2 Zenoh / NCP 2 TCP"),
        ("python_ncp2_over_raw_zenoh_sha256", "Python: NCP 2 Zenoh / Raw Zenoh + SHA-256"),
        ("python_zenoh_over_tcp", "Python: NCP 2 Zenoh / NCP 2 TCP"),
    ]:
        vals = []
        for n in SPIKES:
            item = overhead[str(n)].get(key)
            vals.append(f"{item['ratio']:.2f}x ({item['delta_us']:+.1f} us)" if item else "—")
        lines.append(f"| {label} | " + " | ".join(vals) + " |")
    (args.results / "summary.md").write_text("\n".join(lines) + "\n")
    print(f"wrote {args.results / 'analysis.json'} and {args.results / 'summary.md'}")


if __name__ == "__main__":
    main()
