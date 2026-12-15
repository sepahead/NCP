#!/usr/bin/env python3
"""Analyze protocol 4 of the comparison benchmark (see PROTOCOL-4.md): NCP 2 in Rust against
iceoryx2 over shared memory.

Usage: analyze_shm.py RESULTS_DIR
Writes RESULTS_DIR/analysis.json, RESULTS_DIR/summary.md, and RESULTS_DIR/figures/shm_{light,dark}.svg.
It uses the statistics of analyze.py: per configuration, the median of the block medians, and the
range of the block medians.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import analyze as A
import matplotlib.pyplot as plt

NCP2 = (("ncp2-rust-rust-pipe", "NCP 2, pipe"), ("ncp2-rust-rust-unix", "NCP 2, Unix socket"),
        ("ncp2-rust-rust-tcp", "NCP 2, TCP"))
PANELS = (
    ("Without an added check", (("iox2-rust-shm", "iceoryx2, shared memory"),) + NCP2 + (("raw-rust-pipe", "Raw pipe"),)),
    ("With SHA-256 at both ends", (("iox2-rust-shm-sha256", "iceoryx2, shared memory"),) + NCP2
     + (("raw-rust-pipe-sha256", "Raw pipe"),)),
)
SMALL = (0, 127, 1788)


def decide(stats: dict, blocks: int) -> dict:
    """Q1: without an added check, iceoryx2 is faster than NCP 2 over every link, at N of 0, 127,
    and 1788, in every block. Q2: with the same check at both ends, iceoryx2 is faster than NCP 2
    over a pipe at N of 0, 127, and 1788, in every block."""
    q1 = [A.lower_in_every_block(stats, f"iox2-rust-shm-n{n}", f"{arm}-n{n}", blocks) for n in SMALL for arm, _ in NCP2]
    q2 = [A.lower_in_every_block(stats, f"iox2-rust-shm-sha256-n{n}", f"ncp2-rust-rust-pipe-n{n}", blocks) for n in SMALL]
    return {"Q1": {"comparisons": q1, "supported": all(c["holds"] for c in q1)},
            "Q2": {"comparisons": q2, "supported": all(c["holds"] for c in q2)}}


def figure(stats: dict, theme: dict, path: Path) -> None:
    subtitle = ("One Rust client and one Rust server on one laptop; latency per call returning N spikes (12 bytes/spike: "
                "~16 B to 1 MiB). Marker: median of three block medians; bar: block range. iceoryx2 polls without sleeping.")
    figure, axes = plt.subplots(1, 2, figsize=(A.WIDTH, 4.4 + A.header_height(subtitle, 1)), sharey=True)
    arm_styles = {
        "iceoryx2, shared memory": (theme["orange"], "D", "-", 2.3),
        "NCP 2, pipe": (theme["blue"], "o", "-", 2.3),
        "NCP 2, Unix socket": (theme["teal"], "s", "--", 1.9),
        "NCP 2, TCP": (theme["purple"], "^", ":", 1.9),
        "Raw pipe": (theme["slate"], "o", "-.", 1.7),
    }
    x_labels = ["~16 B\n(0/call)", "1.5 KiB\n(127/call)", "21 KiB\n(1,788/call)", "1 MiB\n(87,381/call)"]
    handles = {}
    for axis, (title, arms) in zip(axes, PANELS, strict=True):
        for arm, label in arms:
            xs, ys, lows, highs = [], [], [], []
            for index, n in enumerate(A.SPIKES):
                entry = stats.get(f"{arm}-n{n}", {})
                if "statistic_us" in entry:
                    xs.append(index)
                    ys.append(entry["statistic_us"])
                    lows.append(entry["statistic_us"] - entry["range_us"][0])
                    highs.append(entry["range_us"][1] - entry["statistic_us"])
            colour, mk, ls, lw = arm_styles[label]
            is_raw = arm.startswith("raw-")
            line = axis.errorbar(
                xs,
                ys,
                yerr=[lows, highs],
                color=colour,
                linestyle=ls,
                linewidth=lw,
                marker=mk,
                markersize=6.2,
                markerfacecolor=theme["surface"] if is_raw else colour,
                markeredgecolor=colour,
                markeredgewidth=1.4,
                capsize=0,
                zorder=4 if arm.startswith(("ncp2-rust-rust-pipe", "iox2-")) else 3,
            )
            handles.setdefault(label, line)
            if label == "iceoryx2, shared memory" and ys:
                axis.annotate(f"{ys[0]:.2f} µs", xy=(0, ys[0]), xytext=(0.08, ys[0] * 0.66),
                              fontsize=A.SMALL - 0.8, fontweight="bold", color=colour)
            elif label == "NCP 2, pipe" and ys:
                axis.annotate(f"{ys[0]:.1f} µs", xy=(0, ys[0]), xytext=(0.04, ys[0] * 1.58),
                              fontsize=A.SMALL - 0.8, fontweight="bold", color=colour)
        axis.set_yscale("log")
        axis.yaxis.set_major_formatter(A.FuncFormatter(lambda v, _: f"{int(v):,}" if v >= 1 else f"{v:g}"))
        axis.yaxis.set_minor_formatter(A.NullFormatter())
        axis.set_xticks(range(len(A.SPIKES)))
        axis.set_xticklabels(x_labels, fontsize=A.SMALL - 0.4)
        axis.set_xlabel("Payload size (spikes returned per call)")
        axis.grid(axis="y", which="major", color=theme["grid"], linewidth=0.75)
        axis.set_axisbelow(True)
        for side in ("top", "right"):
            axis.spines[side].set_visible(False)
        axis.set_title(title, loc="left", pad=8)
    axes[0].set_ylabel("Median call latency (µs, log scale)")
    rect, legend_y = A.frame(figure, theme, "NCP 2 vs iceoryx2 Shared Memory (Rust to Rust)", subtitle, legend_rows=1)
    figure.legend(
        list(handles.values()),
        list(handles),
        loc="upper left",
        bbox_to_anchor=(0.16 / A.WIDTH, legend_y),
        ncol=5,
        frameon=True,
        facecolor=theme["card"],
        edgecolor=theme["border"],
        fontsize=A.SMALL - 0.5,
        columnspacing=1.0,
        borderpad=0.4,
    )
    figure.tight_layout(rect=rect, w_pad=1.6)
    A.save(figure, path, "NCP 2 and iceoryx2 between two Rust processes",
           "Two panels, without and with a SHA-256 check at both ends: median latency per call with 0, 127, 1,788, and "
           "87,381 spikes returned per call (~16 B to 1 MiB), on a log scale, for iceoryx2 over shared memory, NCP 2 "
           "over a pipe, a Unix socket, and TCP, and a raw pipe. Values are in summary.md.")


def main() -> None:
    results = Path(sys.argv[1])
    rows, schedule, validity = A.load(results)
    final = A.final_rows(rows)
    stats = A.statistics_by_config(final, schedule["blocks"])
    decisions = decide(stats, schedule["blocks"])
    started = min(row["started_utc"] for row in rows)
    analysis = {
        "context": {"protocol": schedule["protocol"], "protocol_sha256": schedule["protocol_sha256"],
                    "commit": schedule["commit"], "worktree_clean": schedule["worktree_clean"], "runs": len(rows),
                    "started": started, "finished": max(row["finished_utc"] for row in rows),
                    "disturbed_attempts": sum(1 for row in rows if row.get("disturbed")),
                    "power": sorted({row.get("power", "not recorded") for row in rows})},
        "environment": validity.get("environment", {}),
        "configurations": stats,
        "hypotheses": decisions,
    }
    (results / "analysis.json").write_text(json.dumps(analysis, indent=1, sort_keys=True) + "\n")
    lines = ["# Comparison benchmark: results of protocol 4", "",
             f"Runs: {len(rows)}; commit `{schedule['commit'][:7]}`; from {started}.", "",
             "| Arm | " + " | ".join(f"N = {n}" for n in A.SPIKES) + " |", "| --- |" + " ---: |" * len(A.SPIKES)]
    seen = set()
    for _, arms in PANELS:
        for arm, label in arms:
            if arm in seen:  # the NCP 2 arms belong to both panels
                continue
            seen.add(arm)
            cells = []
            for n in A.SPIKES:
                entry = stats.get(f"{arm}-n{n}", {})
                cells.append(f"{entry['statistic_us']:.3g} ({entry['range_us'][0]:.3g} to {entry['range_us'][1]:.3g})"
                             if "statistic_us" in entry else "not measured")
            lines.append(f"| `{arm}` | " + " | ".join(cells) + " |")
    lines += ["", "Statistic in µs: the median of the three block medians, with their range.", ""]
    for name, entry in decisions.items():
        lines.append(f"- {name}: {'supported' if entry['supported'] else 'not supported'}")
    (results / "summary.md").write_text("\n".join(lines) + "\n")
    A.KICKER = f"NCP 2.0 · Comparison Benchmark · Protocol 4 ({schedule['commit'][:7]})"
    A.SOURCE = (f"Comparison benchmark, protocol 4, {started[:10]}, one laptop (Apple M4 Max). NCP 2 SDKs of commit "
                f"{schedule['commit'][:7]}, revision 7; iceoryx2 0.10.0. Values: {results.name}/summary.md.")
    figures = results / "figures"
    figures.mkdir(exist_ok=True)
    for mode, theme in A.THEMES.items():
        A.style(theme)
        figure(stats, theme, figures / f"shm_{mode}.svg")
    for name, entry in decisions.items():
        print(f"{name}: {'supported' if entry['supported'] else 'not supported'}")


if __name__ == "__main__":
    main()
