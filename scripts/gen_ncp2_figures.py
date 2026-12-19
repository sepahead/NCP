#!/usr/bin/env python3
"""Generate publication-grade light and dark figures for NCP 2.0 release candidate.

Reads the selected measurements and retained event samples under benchmarks/.
Writes deterministic SVGs and optional PNG previews.

Usage:
  python3 scripts/gen_ncp2_figures.py [--out docs/figures/ncp2] [--preview-png DIR]
"""

from __future__ import annotations

import argparse
import collections
import csv
from hashlib import sha256
import json
import lzma
from statistics import mean
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import numpy as np

ROOT = Path(__file__).resolve().parents[1]

THEMES = {
    "light": {
        "surface": "#fcfcfb",
        "card": "#f4f3ee",
        "card_alt": "#eceae2",
        "border": "#d6d4ca",
        "ink": "#111110",
        "ink2": "#454440",
        "muted": "#6e6c66",
        "grid": "#e5e3db",
        "axis": "#bdbbb0",
        "blue": "#1f64bf",
        "blue_soft": "#dce9fb",
        "orange": "#d95724",
        "orange_soft": "#fde4d8",
        "teal": "#0d8574",
        "teal_soft": "#d7f2ed",
        "purple": "#6d48c4",
        "purple_soft": "#ebe3fc",
        "gold": "#a8740e",
        "gold_soft": "#f9edd0",
        "green": "#1b7c4a",
        "green_soft": "#daf3e5",
        "slate": "#5f646d",
        "red": "#c43838",
    },
    "dark": {
        "surface": "#1a1a19",
        "card": "#232321",
        "card_alt": "#2b2b28",
        "border": "#3c3c38",
        "ink": "#f2f1ed",
        "ink2": "#cbc9c0",
        "muted": "#95938b",
        "grid": "#2d2d2a",
        "axis": "#4a4a44",
        "blue": "#549dff",
        "blue_soft": "#1b2e47",
        "orange": "#f47e4e",
        "orange_soft": "#3d2217",
        "teal": "#2ec7b0",
        "teal_soft": "#153631",
        "purple": "#ae8eff",
        "purple_soft": "#2c2247",
        "gold": "#eab848",
        "gold_soft": "#3b2f14",
        "green": "#45c983",
        "green_soft": "#173625",
        "slate": "#9ba1ab",
        "red": "#f26b6b",
    },
}


def load_json(rel: str) -> dict:
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


def apply_theme(theme: dict[str, str]) -> None:
    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "font.size": 9.0,
            "svg.fonttype": "path",
            "svg.hashsalt": "ncp2-figures-v2",
            "figure.facecolor": theme["surface"],
            "axes.facecolor": theme["surface"],
            "savefig.facecolor": theme["surface"],
            "text.color": theme["ink"],
            "axes.labelcolor": theme["ink2"],
            "axes.edgecolor": theme["axis"],
            "xtick.color": theme["ink2"],
            "ytick.color": theme["ink2"],
            "grid.color": theme["grid"],
            "grid.linewidth": 0.75,
            "axes.linewidth": 0.85,
        }
    )


def style_axes(ax: plt.Axes, theme: dict[str, str], grid_axis: str = "y") -> None:
    ax.set_facecolor(theme["surface"])
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color(theme["axis"])
    ax.spines["bottom"].set_color(theme["axis"])
    ax.tick_params(length=3.5, width=0.8, colors=theme["ink2"], labelsize=8.5)
    ax.grid(True, axis=grid_axis, color=theme["grid"], linewidth=0.7, linestyle="-", zorder=0)
    ax.set_axisbelow(True)


def add_header_footer(
    fig: plt.Figure,
    theme: dict[str, str],
    kicker: str,
    title: str,
    subtitle: str,
    footer: str,
) -> None:
    fig.text(
        0.025,
        0.968,
        kicker.upper(),
        fontsize=7.8,
        fontweight="bold",
        color=theme["blue"],
        va="top",
        ha="left",
    )
    fig.text(
        0.025,
        0.942,
        title,
        fontsize=13.5,
        fontweight="bold",
        color=theme["ink"],
        va="top",
        ha="left",
    )
    fig.text(
        0.025,
        0.903,
        subtitle,
        fontsize=8.8,
        color=theme["ink2"],
        va="top",
        ha="left",
    )
    fig.text(
        0.025,
        0.014,
        footer,
        fontsize=7.4,
        color=theme["muted"],
        va="bottom",
        ha="left",
    )


def save_figure(
    fig: plt.Figure,
    out_dir: Path,
    name: str,
    theme_name: str,
    preview_dir: Path | None,
) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    svg_path = out_dir / f"{name}-{theme_name}.svg"
    fig.savefig(
        svg_path,
        format="svg",
        metadata={"Date": None, "Creator": None},
    )
    # Strip line-end padding from path commands. Preserve all separators.
    lines = svg_path.read_text(encoding="utf-8").splitlines()
    svg_path.write_text("".join(line.rstrip() + "\n" for line in lines), encoding="utf-8")
    if preview_dir is not None:
        preview_dir.mkdir(parents=True, exist_ok=True)
        png_path = preview_dir / f"{name}-{theme_name}.png"
        fig.savefig(png_path, format="png", dpi=200)
    plt.close(fig)


# ─────────────────────────────────────────────────────────────────────────────
# Figure 1: Modular Architecture & Different kinds of evidence
# ─────────────────────────────────────────────────────────────────────────────
def fig_architecture(theme: dict[str, str], data: dict) -> plt.Figure:
    fig = plt.figure(figsize=(14.4, 7.6))
    add_header_footer(
        fig,
        theme,
        "NCP 2.0 Release Candidate (Rev 7) · System Design & Evidence",
        "What the protocol does and how to check it",
        "A client can stop waiting before a reply arrives. Separate the execution record from the answer that the client can give.",
        "Dec 2026 SDKs (c07127c / 93fa84a) · Lean axioms: {propext, Classical.choice, Quot.sound} only · Explicit SafeRestarts + counterexamples (formal/AUDIT.md) · Single-host benchmarks.",
    )

    # Left panel: Modular Architecture (coordinates 0..100 x 0..100)
    ax_l = fig.add_axes([0.022, 0.055, 0.495, 0.805])
    ax_l.set_xlim(0, 100)
    ax_l.set_ylim(0, 100)
    ax_l.axis("off")

    ax_l.text(
        0.5,
        98.5,
        "A   NCP 2 IN RUST AND PYTHON",
        fontsize=9.1,
        fontweight="bold",
        color=theme["ink"],
        va="top",
    )

    layers = [
        (
            75.5,
            19.5,
            theme["purple_soft"],
            theme["purple"],
            "OPTIONAL RULES FOR SHARED STATE",
            "Lockstep selects the session that can advance a shared clock.",
            "Rounds collects inputs in roster order. Late members can lose their turn.",
        ),
        (
            52.0,
            19.5,
            theme["teal_soft"],
            theme["teal"],
            "HOW THE FRAME TRAVELS",
            "Pipe, Unix socket, TCP or a channel in memory",
            "A tap records frames. A separate package adds Zenoh routing.",
        ),
        (
            28.5,
            19.5,
            theme["orange_soft"],
            theme["orange"],
            "WHAT CROSSES THE LINK",
            "12-byte header  |  JSON  |  binary attachments  |  32-byte digest",
            "After opening, each request identifies the previous reply by its digest.",
        ),
        (
            5.0,
            19.5,
            theme["blue_soft"],
            theme["blue"],
            "HOW A STEP RUNS",
            "The owner keeps the last admitted reply. An exact copy can get it again.",
            "After a fault the client can report ran, did not run, or possibly ran.",
        ),
    ]

    for y, h, fill, edge, heading, line1, line2 in layers:
        rect = mpatches.FancyBboxPatch(
            (1.0, y),
            98.0,
            h,
            boxstyle="round,pad=0.35,rounding_size=1.8",
            facecolor=fill,
            edgecolor=edge,
            linewidth=1.5,
        )
        ax_l.add_patch(rect)
        # Left accent bar
        bar = mpatches.FancyBboxPatch(
            (1.0, y),
            1.6,
            h,
            boxstyle="round,pad=0.0,rounding_size=0.8",
            facecolor=edge,
            edgecolor="none",
        )
        ax_l.add_patch(bar)
        ax_l.text(4.6, y + h - 2.8, heading, fontsize=8.0, fontweight="bold", color=edge, va="top")
        ax_l.text(4.6, y + h - 8.4, line1, fontsize=7.6, fontweight="bold", color=theme["ink"], va="top")
        ax_l.text(4.6, y + h - 13.8, line2, fontsize=7.2, color=theme["ink2"], va="top")

    # Bidirectional connector arrows between layers
    for y_low, y_high in [(24.8, 28.2), (48.3, 51.7), (71.8, 75.2)]:
        for x_pos in (32.0, 68.0):
            ax_l.annotate(
                "",
                xy=(x_pos, y_high),
                xytext=(x_pos, y_low),
                arrowprops=dict(arrowstyle="<->", color=theme["muted"], lw=1.25, shrinkA=0, shrinkB=0),
            )

    # Bottom dependency strip
    ax_l.text(
        1.2,
        1.8,
        "Core deps: Python = stdlib only (0) · Rust = 5 crates (serde, serde_json, sha2, socket2, getrandom)",
        fontsize=7.0,
        color=theme["muted"],
        va="center",
    )

    # Right panel: 5-Tier Verification Ladder
    ax_r = fig.add_axes([0.535, 0.055, 0.445, 0.805])
    ax_r.set_xlim(0, 100)
    ax_r.set_ylim(0, 100)
    ax_r.axis("off")

    ax_r.text(
        0.5,
        98.5,
        "B   WHAT EACH CHECK COVERS",
        fontsize=9.1,
        fontweight="bold",
        color=theme["ink"],
        va="top",
    )

    nest_tot = data["nest"]["totals"]
    fault_total = data["fault10"]["rows"] + data["fault11"]["rows"] + (data["fault12"]["rows"] - len(data["fault12"]["soaks"]))
    soak_calls = sum(s["calls"] for s in data["fault12"]["soaks"])

    tiers = [
        (
            79.0,
            theme["blue"],
            theme["blue_soft"],
            "LEAN 4 MODELS",
            "48 protocol claims and 6 checks on observable state",
            "Each of 51 selected changes to a model disrupts its target proof.",
        ),
        (
            60.5,
            theme["purple"],
            theme["purple_soft"],
            "BOUNDED SEARCHES OF SDK BEHAVIOUR",
            "Core states   /   5.15 million in Python and 35,947 in Rust",
            "Python also covers 13.6 million Lockstep states and 1,862 Rounds states.",
        ),
        (
            42.0,
            theme["teal"],
            theme["teal_soft"],
            "COMPARISON WITH THE MODEL AND BETWEEN DECODERS",
            "20,000 owner traces and 24 client or transcript cases",
            "Both owners match the model. The decoders agree on 200,000 test frames.",
        ),
        (
            23.5,
            theme["orange"],
            theme["orange_soft"],
            "FAULTS IN RUNNING PROCESSES",
            f"{fault_total:,} fault trials (Pipes, Unix, TCP, Zenoh) + {soak_calls/1e6:.1f}M soak calls",
            "9,330 step schedules. Of these, 841 have no step report or start.",
        ),
        (
            5.0,
            theme["green"],
            theme["green_soft"],
            "NETWORK SIMULATION WITH NEST",
            f"Two hosts match {nest_tot['reference_spikes']/1e6:.2f} million reference spikes each",
            f"216 whole runs with 1 to 8 threads. A separate wall time test fails (G3).",
        ),
    ]

    for y, color, bg, heading, metric, detail in tiers:
        box = mpatches.FancyBboxPatch(
            (1.0, y),
            98.0,
            15.6,
            boxstyle="round,pad=0.3,rounding_size=1.6",
            facecolor=theme["card"],
            edgecolor=theme["border"],
            linewidth=1.0,
        )
        ax_r.add_patch(box)
        pill = mpatches.FancyBboxPatch(
            (1.0, y),
            2.2,
            15.6,
            boxstyle="round,pad=0.0,rounding_size=0.8",
            facecolor=color,
            edgecolor="none",
        )
        ax_r.add_patch(pill)
        ax_r.text(5.2, y + 13.6, heading, fontsize=7.6, fontweight="bold", color=color, va="top")
        ax_r.text(5.2, y + 8.7, metric, fontsize=7.8, fontweight="bold", color=theme["ink"], va="top")
        ax_r.text(5.2, y + 4.1, detail, fontsize=6.7, color=theme["ink2"], va="top")

    ax_r.text(
        1.2,
        1.8,
        "Scope: single-host tests; multi-host WAN, external 2nd impl & security audit remain NOT RUN.",
        fontsize=6.7,
        color=theme["muted"],
        va="center",
    )
    return fig


# ─────────────────────────────────────────────────────────────────────────────
# Figure 2: Latency Across Protocols, Equivalent-Semantics Layers, & Zenoh
# ─────────────────────────────────────────────────────────────────────────────
def fig_latency_comparison(theme: dict[str, str], data: dict) -> plt.Figure:
    fig = plt.figure(figsize=(15.4, 5.9))
    add_header_footer(
        fig,
        theme,
        "Latency on one computer   /   c07127c",
        "What does one request cost with different links and checks?",
        "Apple M4 Max · Medians of three blocks · 12 bytes per spike. The programs use different links and provide different services. See protocol 6 for the failed H5 and R1 tests.",
        "Sources: benchmarks/comparison/results-6 (Protocol 6), benchmarks/equivalent-baseline/results, benchmarks/zenoh-benchmark/results. Lower is faster.",
    )

    # Explicit non-overlapping panel boxes with generous gutter for Panel B's y-tick labels
    ax_a = fig.add_axes([0.048, 0.145, 0.265, 0.680])
    ax_b = fig.add_axes([0.440, 0.145, 0.245, 0.680])
    ax_c = fig.add_axes([0.742, 0.145, 0.242, 0.680])

    # ── Panel A: Protocol 6 with matching SHA-256 integrity ──
    c6 = data["comp6"]["configurations"]
    sizes = [0, 127, 1788, 87381]
    x = np.arange(len(sizes))
    size_labels = ["~16 B\n(0/call)", "1.5 KiB\n(127/call)", "21 KiB\n(1,788/call)", "1 MiB\n(87,381/call)"]

    def series6(arm: str) -> list[float]:
        return [c6[f"{arm}-n{n}"]["statistic_us"] for n in sizes]

    style_axes(ax_a, theme, grid_axis="y")
    curves_a = [
        ("NCP 2 Rust (pipe)", series6("ncp2-rust-rust-pipe"), theme["blue"], "o", "-", 2.4, 6.0),
        ("NCP 2 Rust (Unix)", series6("ncp2-rust-rust-unix"), theme["teal"], "s", "--", 1.8, 5.0),
        ("gRPC Rust (Unix+SHA)", series6("grpc-rust-unix-sha256"), theme["purple"], "^", ":", 1.6, 5.0),
        ("Zenoh Rust (TCP+SHA)", series6("zenoh-rust-tcp-sha256"), theme["gold"], "D", ":", 1.6, 4.8),
        ("NCP 2 Python (pipe)", series6("ncp2-python-python-pipe"), theme["orange"], "o", "-", 2.3, 5.8),
        ("ZeroMQ Py (ipc+SHA)", series6("zmq-python-ipc-sha256"), theme["red"], "v", "-.", 1.6, 5.0),
        ("gRPC Py (TCP+SHA)", series6("grpc-python-tcp-sha256"), theme["slate"], "x", ":", 1.5, 5.2),
        ("Raw pipe+SHA (Rust)", series6("raw-rust-pipe-sha256"), theme["muted"], ".", "--", 1.2, 4.5),
    ]
    for label, vals, col, mk, ls, lw, ms in curves_a:
        ax_a.plot(x, vals, color=col, marker=mk, linestyle=ls, linewidth=lw, markersize=ms, label=label, zorder=4)

    ax_a.set_yscale("log")
    ax_a.set_ylim(3.5, 3500)
    ax_a.set_xticks(x)
    ax_a.set_xticklabels(size_labels, fontsize=8.0)
    ax_a.set_ylabel("Median round-trip latency (µs, log scale)", fontsize=8.6)
    ax_a.set_title("A   Calls with SHA-256 checks", fontsize=9.4, fontweight="bold", loc="left", pad=9, color=theme["ink"])
    ax_a.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"{int(v):,}" if v >= 1 else f"{v:g}"))

    # Clean direct endpoint callouts for NCP 2 Rust & Python at N=0
    rs0 = c6["ncp2-rust-rust-pipe-n0"]["statistic_us"]
    py0 = c6["ncp2-python-python-pipe-n0"]["statistic_us"]
    ax_a.annotate(
        f"{rs0:.1f} µs",
        xy=(0, rs0),
        xytext=(0.22, rs0 * 1.48),
        fontsize=7.4,
        fontweight="bold",
        color=theme["blue"],
    )
    ax_a.annotate(
        f"{py0:.1f} µs",
        xy=(0, py0),
        xytext=(0.18, py0 * 0.66),
        fontsize=7.4,
        fontweight="bold",
        color=theme["orange"],
    )
    ax_a.legend(
        loc="upper left",
        fontsize=6.9,
        frameon=True,
        facecolor=theme["card"],
        edgecolor=theme["border"],
        ncol=1,
        handlelength=2.0,
        labelspacing=0.32,
        borderpad=0.45,
    )

    # ── Panel B: Equivalent-Semantics Layered Baseline (N=0 & N=1788) ──
    eq = data["equiv"]["configs"]
    sloc = data["equiv"]["sloc"]
    style_axes(ax_b, theme, grid_axis="x")

    rows_b = [
        ("Rust DIY L0 raw (16 SLOC)", eq["diy-rs-pipe-l0-n0"]["median_us"], eq["diy-rs-pipe-l0-n1788"]["median_us"], theme["muted"]),
        ("Rust DIY L1 +SHA (39 SLOC)", eq["diy-rs-pipe-l1-n0"]["median_us"], eq["diy-rs-pipe-l1-n1788"]["median_us"], theme["slate"]),
        (f"Rust DIY L2 +verdicts ({sloc['rust_diy']['cumulative']['L2']})", eq["diy-rs-pipe-l2-n0"]["median_us"], eq["diy-rs-pipe-l2-n1788"]["median_us"], theme["teal"]),
        (f"Rust DIY L3 +tx ({sloc['rust_diy']['cumulative']['L3']})", eq["diy-rs-pipe-l3-n0"]["median_us"], eq["diy-rs-pipe-l3-n1788"]["median_us"], theme["purple"]),
        ("NCP 2 Rust (core)", eq["ncp2-rs-pipe-n0"]["median_us"], eq["ncp2-rs-pipe-n1788"]["median_us"], theme["blue"]),
        ("NCP 2 Rust + Tap", eq["ncp2-rs-pipe-transcript-n0"]["median_us"], eq["ncp2-rs-pipe-transcript-n1788"]["median_us"], theme["blue"]),
        (f"Py DIY L2 ZMQ ({sloc['python_diy']['cumulative']['L2']})", eq["diy-py-zmq-l2-n0"]["median_us"], eq["diy-py-zmq-l2-n1788"]["median_us"], theme["red"]),
        (f"Py DIY L3 ZMQ ({sloc['python_diy']['cumulative']['L3']})", eq["diy-py-zmq-l3-n0"]["median_us"], eq["diy-py-zmq-l3-n1788"]["median_us"], theme["red"]),
        ("NCP 2 Python (pipe)", eq["ncp2-py-pipe-n0"]["median_us"], eq["ncp2-py-pipe-n1788"]["median_us"], theme["orange"]),
        ("NCP 2 Python + Tap", eq["ncp2-py-pipe-transcript-n0"]["median_us"], eq["ncp2-py-pipe-transcript-n1788"]["median_us"], theme["orange"]),
    ]

    yb = np.arange(len(rows_b))[::-1]
    h = 0.36
    v0 = [r[1] for r in rows_b]
    v17 = [r[2] for r in rows_b]
    cols_b = [r[3] for r in rows_b]

    ax_b.barh(yb + h / 2, v0, height=h, color=cols_b, alpha=0.92, label="0 spikes/call (~16 B)", zorder=3)
    ax_b.barh(yb - h / 2, v17, height=h, color=cols_b, alpha=0.42, edgecolor=cols_b, linewidth=0.9, label="1,788 spikes/call (21 KiB)", zorder=3)

    for yi, a, b, col in zip(yb, v0, v17, cols_b):
        ax_b.text(max(a, b) + 2.2, yi, f"{a:.1f} / {b:.1f}", va="center", ha="left", fontsize=7.1, color=theme["ink2"])

    # Divider between Rust and Python groups
    ax_b.axhline(3.5, color=theme["border"], linestyle="--", linewidth=0.9, zorder=2)
    ax_b.set_yticks(yb)
    ax_b.set_yticklabels([r[0] for r in rows_b], fontsize=7.4)
    ax_b.set_xlim(0, 160)
    ax_b.set_xlabel("Median latency (µs): 0 / 1,788 spikes per call", fontsize=8.3)
    ax_b.set_title("B   Smaller alternatives with selected checks", fontsize=9.4, fontweight="bold", loc="left", pad=9, color=theme["ink"])
    ax_b.legend(
        loc="upper right",
        fontsize=6.9,
        frameon=True,
        facecolor=theme["card"],
        edgecolor=theme["border"],
        borderpad=0.4,
    )

    # ── Panel C: Zenoh Binding & Cross-Language Interop ──
    zc = data["zenoh"]["configs"]
    style_axes(ax_c, theme, grid_axis="y")

    def series_z(arm: str) -> list[float]:
        return [zc[f"{arm}-n{n}"]["median_us"] for n in sizes]

    curves_z = [
        ("NCP 2 TCP (Rs->Rs)", series_z("ncp2-tcp-rust-rust"), theme["teal"], "s", "--", 1.7, 4.8),
        ("Raw Zenoh+SHA (Rs)", series_z("raw-zenoh-rust-sha256"), theme["muted"], "^", ":", 1.6, 4.8),
        ("NCP 2 Zenoh (Rs->Rs)", series_z("ncp2-zenoh-rust-rust"), theme["blue"], "o", "-", 2.4, 5.8),
        ("NCP 2 Zenoh (Rs->Py)", series_z("ncp2-zenoh-rust-python"), theme["purple"], "D", "-", 1.9, 5.0),
        ("NCP 2 Zenoh (Py->Rs)", series_z("ncp2-zenoh-python-rust"), theme["gold"], "v", "-", 1.9, 5.0),
        ("NCP 2 Zenoh (Py->Py)", series_z("ncp2-zenoh-python-python"), theme["orange"], "o", "-", 2.2, 5.4),
        ("NCP 2 TCP (Py->Py)", series_z("ncp2-tcp-python-python"), theme["red"], "x", "--", 1.5, 5.0),
    ]
    for label, vals, col, mk, ls, lw, ms in curves_z:
        ax_c.plot(x, vals, color=col, marker=mk, linestyle=ls, linewidth=lw, markersize=ms, label=label, zorder=4)

    ax_c.set_yscale("log")
    ax_c.set_ylim(18, 2200)
    ax_c.set_xticks(x)
    ax_c.set_xticklabels(size_labels, fontsize=8.0)
    ax_c.set_ylabel("Median latency (µs, log scale)", fontsize=8.5)
    ax_c.set_title("C   Zenoh and direct TCP", fontsize=9.4, fontweight="bold", loc="left", pad=9, color=theme["ink"])
    ax_c.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"{int(v):,}" if v >= 1 else f"{v:g}"))

    ov0 = data["zenoh"]["overhead"]["0"]["rust_ncp2_over_raw_zenoh_sha256"]
    ov1m = data["zenoh"]["overhead"]["87381"]["rust_ncp2_over_raw_zenoh_sha256"]
    ax_c.text(
        0.97,
        0.04,
        f"Rs Zenoh vs Raw+SHA:\n0/call: +{ov0['delta_us']:.1f} µs ({ov0['ratio']:.2f}x)\n1 MiB: +{ov1m['delta_us']:.1f} µs ({ov1m['ratio']:.2f}x)",
        transform=ax_c.transAxes,
        ha="right",
        va="bottom",
        fontsize=7.0,
        color=theme["ink"],
        bbox=dict(boxstyle="round,pad=0.35", facecolor=theme["card"], edgecolor=theme["border"], lw=0.8),
    )
    ax_c.legend(
        loc="upper left",
        fontsize=6.9,
        frameon=True,
        facecolor=theme["card"],
        edgecolor=theme["border"],
        handlelength=1.9,
        labelspacing=0.3,
        borderpad=0.4,
    )
    return fig


# ─────────────────────────────────────────────────────────────────────────────
# Figure 3: Speed Evolution Across 10 Commits & Pipe Latency Decomposition
# ─────────────────────────────────────────────────────────────────────────────
def fig_speed_evolution(theme: dict[str, str], data: dict) -> plt.Figure:
    fig = plt.figure(figsize=(14.8, 6.0))
    add_header_footer(
        fig,
        theme,
        "Performance Engineering & Cost Attribution · Results-3 & Protocol 6",
        "How did latency change across ten revisions?",
        "A uses 200 Rust and 193 of 200 Python runs. Seven Python runs parsed twice. B subtracts medians of separate programs, so its values are estimates.",
        "Sources: benchmarks/comparison/speed-by-revision/results-3/summary.json and benchmarks/comparison/results-6/analysis.json (commit c07127c).",
    )

    gs_left = fig.add_gridspec(2, 1, left=0.055, right=0.565, top=0.825, bottom=0.155, hspace=0.14, height_ratios=[2.3, 1.0])
    ax_top = fig.add_subplot(gs_left[0, 0])
    ax_bot = fig.add_subplot(gs_left[1, 0], sharex=ax_top)
    ax_r = fig.add_axes([0.675, 0.155, 0.305, 0.670])

    s3 = data["speed3"]
    commits = list(s3["rows"].keys())
    short_labels = [
        "Proto 2\n(c701f56)",
        "Rev 1\n(5300f70)",
        "Rev 2\n(8940721)",
        "Rev 3\n(9f58e7a)",
        "Rev 4\n(2e24ef5)",
        "Rev 5\n(7edc3f9)",
        "Rev 6\n(28fb8cc)",
        "Rev 7\n(727289e)",
        "Nov opt\n(9df6b71)",
        "Dec opt\n(3d9e213)",
    ]
    xs = np.arange(len(commits))

    py_med = [s3["rows"][c]["python"]["median_us"] for c in commits]
    py_q1 = [s3["rows"][c]["python"]["q1_us"] for c in commits]
    py_q3 = [s3["rows"][c]["python"]["q3_us"] for c in commits]
    rs_med = [s3["rows"][c]["rust"]["median_us"] for c in commits]
    rs_q1 = [s3["rows"][c]["rust"]["q1_us"] for c in commits]
    rs_q3 = [s3["rows"][c]["rust"]["q3_us"] for c in commits]
    py_calls = [s3["counts"][c]["client_total"] + s3["counts"][c]["owner_total"] for c in commits]

    style_axes(ax_top, theme, grid_axis="y")
    ax_top.fill_between(xs, py_q1, py_q3, color=theme["orange"], alpha=0.18, zorder=2)
    ax_top.plot(xs, py_med, color=theme["orange"], marker="o", lw=2.3, ms=5.8, label="Python median (Q1-Q3 band)", zorder=4)
    ax_top.fill_between(xs, rs_q1, rs_q3, color=theme["blue"], alpha=0.22, zorder=2)
    ax_top.plot(xs, rs_med, color=theme["blue"], marker="s", lw=2.2, ms=5.4, label="Rust median (Q1-Q3 band)", zorder=4)

    # Reference dashed baseline at Proto 2 Python
    ax_top.axhline(py_med[0], color=theme["orange"], linestyle=":", linewidth=1.0, alpha=0.55, zorder=1)

    # Annotate key inflection points (cleanly separated from top-left legend)
    ax_top.annotate(
        f"Rev 3 pure FSM\n+{py_med[3]-py_med[2]:.1f} µs",
        xy=(3, py_med[3]),
        xytext=(3.45, 41.0),
        fontsize=7.4,
        fontweight="bold",
        color=theme["red"],
        arrowprops=dict(arrowstyle="->", color=theme["red"], lw=1.05),
    )
    ax_top.annotate(
        f"Dec 2026: {py_med[-1]:.1f} µs\n({py_med[-1] / py_med[0]:.3f}x of Proto 2)",
        xy=(9, py_med[-1]),
        xytext=(6.25, 22.5),
        fontsize=7.5,
        fontweight="bold",
        color=theme["green"],
        arrowprops=dict(arrowstyle="->", color=theme["green"], lw=1.1),
    )
    ax_top.annotate(
        f"Rust: {rs_med[0]:.1f} -> {rs_med[-1]:.1f} µs",
        xy=(9, rs_med[-1]),
        xytext=(4.9, 13.8),
        fontsize=7.3,
        fontweight="bold",
        color=theme["blue"],
        arrowprops=dict(arrowstyle="->", color=theme["blue"], lw=1.0),
    )

    ax_top.set_ylim(0, 77)
    ax_top.set_ylabel("Small-call median (µs)", fontsize=8.6)
    ax_top.set_title("A.  10-Commit Speed Bisection (Pipe, 0 spikes/call)", fontsize=9.4, fontweight="bold", loc="left", pad=9, color=theme["ink"])
    ax_top.tick_params(labelbottom=False)
    ax_top.legend(loc="upper left", fontsize=7.4, frameon=True, facecolor=theme["card"], edgecolor=theme["border"], borderpad=0.4)

    # Lower panel: Python function calls per exchange
    style_axes(ax_bot, theme, grid_axis="y")
    bar_cols = [theme["slate"] if i < 3 else (theme["red"] if i < 8 else (theme["gold"] if i == 8 else theme["green"])) for i in range(len(commits))]
    ax_bot.bar(xs, py_calls, width=0.58, color=bar_cols, alpha=0.88, zorder=3)
    for xi, val in zip(xs, py_calls):
        ax_bot.text(xi, val + 8, f"{int(round(val))}", ha="center", va="bottom", fontsize=7.2, fontweight="bold", color=theme["ink"])
    ax_bot.set_ylim(0, 355)
    ax_bot.set_ylabel("Py calls/exch", fontsize=8.2)
    ax_bot.set_xticks(xs)
    ax_bot.set_xticklabels(short_labels, fontsize=7.2)

    # ── Panel B: Protocol 6 Pipe Latency Breakdown (Integrity View) ──
    integ = data["comp6"]["integrity"]
    style_axes(ax_r, theme, grid_axis="x")

    # Group rows cleanly: Rust (4 sizes) then Python (4 sizes)
    order = [
        ("rust", 0, "Rust  0/call (~16 B)"),
        ("rust", 127, "Rust  127/call (1.5 KiB)"),
        ("rust", 1788, "Rust  1,788/call (21 KiB)"),
        ("rust", 87381, "Rust  87k/call (1 MiB)"),
        ("python", 0, "Py  0/call (~16 B)"),
        ("python", 127, "Py  127/call (1.5 KiB)"),
        ("python", 1788, "Py  1,788/call (21 KiB)"),
        ("python", 87381, "Py  87k/call (1 MiB)"),
    ]
    lookup = {(r["language"], r["spikes"]): r for r in integ}
    yr = np.arange(len(order))[::-1]

    # Plot as % of total call time so 9.7 µs and 912.5 µs are BOTH crystal-clear side by side!
    floor_pct, check_pct, proto_pct, totals = [], [], [], []
    raw_parts = []
    for lang, sp, _ in order:
        row = lookup[(lang, sp)]
        tot = row["ncp2_us"]
        f_us = row["floor_us"]
        c_us = row["check_us"]
        p_us = row["rest_of_ncp2_us"]
        if min(f_us, c_us, p_us) < 0 or tot <= 0 or abs(f_us + c_us + p_us - tot) > 1e-9:
            raise ValueError("signed differences need an unstacked chart")
        denom = tot
        floor_pct.append(100.0 * f_us / denom)
        check_pct.append(100.0 * c_us / denom)
        proto_pct.append(100.0 * p_us / denom)
        totals.append(tot)
        raw_parts.append((f_us, c_us, p_us))

    floor_arr = np.array(floor_pct)
    check_arr = np.array(check_pct)
    proto_arr = np.array(proto_pct)

    ax_r.barh(yr, floor_arr, height=0.60, color=theme["slate"], alpha=0.85, label="Raw pipe", zorder=3)
    ax_r.barh(yr, check_arr, left=floor_arr, height=0.60, color=theme["teal"], alpha=0.88, label="With SHA minus raw", zorder=3)
    ax_r.barh(yr, proto_arr, left=floor_arr + check_arr, height=0.60, color=theme["blue"], alpha=0.92, label="Remainder", zorder=3)

    for yi, tot, (f_u, c_u, p_u), pp in zip(yr, totals, raw_parts, proto_arr):
        ax_r.text(101.8, yi, f"{tot:.1f} µs  (rest {p_u:.1f})", va="center", ha="left", fontsize=7.1, color=theme["ink2"])
        if pp >= 22:
            ax_r.text(100 - pp / 2, yi, f"{pp:.0f}%", va="center", ha="center", fontsize=6.9, fontweight="bold", color="#ffffff")

    ax_r.axhline(3.5, color=theme["border"], linestyle="--", linewidth=0.9, zorder=2)
    ax_r.set_yticks(yr)
    ax_r.set_yticklabels([o[2] for o in order], fontsize=7.4)
    ax_r.set_xlim(0, 152)
    ax_r.set_xticks([0, 25, 50, 75, 100])
    ax_r.set_xticklabels(["0%", "25%", "50%", "75%", "100%"], fontsize=7.8)
    ax_r.set_xlabel("Share of NCP 2 call time (Protocol 6)", fontsize=8.4)
    ax_r.set_title("B   Differences between pipe measurements", fontsize=9.4, fontweight="bold", loc="left", pad=9, color=theme["ink"])
    ax_r.legend(
        loc="lower center",
        bbox_to_anchor=(0.35, -0.22),
        ncol=3,
        fontsize=7.0,
        frameon=True,
        facecolor=theme["card"],
        edgecolor=theme["border"],
        columnspacing=0.9,
        handlelength=1.2,
    )
    return fig


# ─────────────────────────────────────────────────────────────────────────────
# Figure 4: Fault scenarios and uncertain step reports
# ─────────────────────────────────────────────────────────────────────────────
def fig_reliability(theme: dict[str, str], data: dict) -> plt.Figure:
    counts = data["coverage"]["combined"]
    scenario = data["coverage"]["scenarios"]
    by_protocol = data["coverage"]["by_protocol"]
    scheduled = counts["trials"] - counts["owner_checks"]
    fig = plt.figure(figsize=(14.5, 6.35))
    add_header_footer(
        fig, theme,
        "Fault campaigns 10 to 12   /   Recorded outcomes on one host",
        "What can a client learn after a connection fails?",
        f"{scheduled:,} sessions tested steps. Another {counts['owner_checks']} tested the owner after the client died. "
        f"Only {counts['closed'] + counts['stopped']:,} sessions have a step report.",
        "NCP 2 revision 7 · c07127c and 93fa84a · benchmarks/coverage_ncp2.py · "
        "The tests select the faults. Counts describe the records and give no failure probability.",
    )
    ax_l = fig.add_axes([0.153, 0.18, 0.365, 0.64])
    ax_r = fig.add_axes([0.660, 0.37, 0.307, 0.435])
    groups = [
        ("Bit changed", ["flip"]), ("Short frame", ["truncate"]),
        ("Repeated frame", ["duplicate"]), ("Owner killed", ["kill-owner"]),
        ("Large request", ["oversize-request"]), ("Large reply", ["oversize-response"]),
        ("Application error", ["backend-raise"]), ("Owner stalled", ["stall"]),
        ("Zenoh · link faults", [k for k in scenario if k.startswith("zenoh ") and not k.endswith("-owner")]),
        ("Zenoh · owner killed", ["zenoh kill-owner"]), ("Zenoh · restart", ["zenoh restart-owner"]),
    ]
    if collections.Counter(k for _, keys in groups for k in keys) != collections.Counter(scenario.keys()):
        raise ValueError("unclassified or repeated fault condition")
    styles = [("closed", "Closed normally", "teal"), ("stopped", "Stopped after a report", "blue"),
              ("empty", "No step report", "orange")]
    style_axes(ax_l, theme, grid_axis="x")
    y = np.arange(len(groups))[::-1]
    left = np.zeros(len(y), dtype=int)
    for name, legend, color in styles:
        size = np.array([sum(scenario[key][name] for key in keys) for _, keys in groups])
        ax_l.barh(y, size, left=left, height=0.61, color=theme[color], label=legend)
        left += size
    if sum(left) != scheduled:
        raise ValueError("missing trials in bars")
    for pos, total in zip(y, left, strict=True):
        ax_l.text(total + 48, pos, f"{total:,}", color=theme["ink"], va="center", fontsize=8)
    ax_l.axhline(2.5, linestyle="--", color=theme["border"])
    ax_l.set_xlim(0, max(left) * 1.15)
    ax_l.set_yticks(y, [label for label, _ in groups])
    ax_l.set_title("A   Sessions by disturbance", loc="left", fontweight="bold", pad=10)
    ax_l.set_xlabel("Number of scheduled sessions")
    ax_l.legend(loc="lower center", bbox_to_anchor=(0.50, -0.215), ncol=3, fontsize=8,
                columnspacing=1.1, handlelength=1, frameon=False)
    style_axes(ax_r, theme, grid_axis="x")
    labels = [("10", "Unix and TCP"), ("11", "Zenoh"), ("12", "Pipes")]
    yr = np.arange(len(labels))[::-1]
    recorded = np.array([by_protocol[k]["logged"] for k, _ in labels])
    possible = np.array([by_protocol[k]["possible"] for k, _ in labels])
    ax_r.barh(yr, recorded, height=0.45, color=theme["purple"], label="Start in log")
    ax_r.barh(yr, possible - recorded, left=recorded, height=0.45,
              color=theme["orange"], label="No start in log")
    for pos, value, total in zip(yr, recorded, possible, strict=True):
        ax_r.text(0, pos + .36, f"{value:,} starts recorded in {total:,} uncertain steps",
                  fontsize=8.5, va="center", color=theme["ink"])
    ax_r.set_ylim(-.48, 2.61)
    ax_r.set_yticks(yr, [label for _, label in labels])
    ax_r.set_xlabel("Steps reported as possibly executed")
    ax_r.set_title("B   What the owner recorded", loc="left", fontweight="bold", pad=10)
    ax_r.legend(loc="lower center", bbox_to_anchor=(0.5, -0.34), ncol=2, frameon=False, fontsize=8.5)
    fig.text(.588, .136, f"{counts['logged']:,} of {counts['possible']:,} uncertain steps appear in the owner log.",
             fontsize=10, color=theme["purple"], weight="bold")
    fig.text(.588, .095, "A start can precede a failure. The log cannot prove completion.",
             fontsize=9, color=theme["ink"])
    return fig


def fig_nest(theme: dict[str, str], data: dict) -> plt.Figure:
    fig = plt.figure(figsize=(14.8, 5.7))
    add_header_footer(
        fig,
        theme,
        "Network simulations   /   NEST 3.10.0   /   Content study 5 and timing study 6",
        "Do the records agree, and how long does a step take?",
        "Each host matched the complete event counts and values in all 216 trials. Order within a run can differ. The timing study measured a separate set of 774 runs.",
        "A   c07127c · One reference per trial.    B   93fa84a · Direct 1 ms measurements. The separate 10,000-neuron, 5 ms wall time comparison missed its 150 µs target (G3).",
    )

    gs = fig.add_gridspec(1, 2, left=0.145, right=0.980, top=0.825, bottom=0.208, wspace=0.38, width_ratios=[1.35, 1.0])
    ax_l = fig.add_subplot(gs[0, 0])
    ax_r = fig.add_subplot(gs[0, 1])

    by_net = data["nest"]["by_network"]
    order = [
        ("brunel, 10000 neurons", "Brunel (10,000 n, LIF)"),
        ("precise, 1000 neurons", "Precise (1,000 n, off-grid)"),
        ("brunel_stdp, 1000 neurons", "Brunel + STDP (1,000 n)"),
        ("brunel, 1000 neurons", "Brunel (1,000 n, LIF)"),
        ("gif, 1000 neurons", "GIF (1,000 n)"),
        ("izhikevich, 1000 neurons", "Izhikevich (1,000 n)"),
        ("alpha, 1000 neurons", "Alpha (1,000 n, psc)"),
        ("aeif, 1000 neurons", "AdEx / AEIF (1,000 n)"),
        ("hh, 1000 neurons", "Hodgkin-Huxley (1,000 n)"),
    ]

    style_axes(ax_l, theme, grid_axis="x")
    yl = np.arange(len(order))[::-1]
    sp_max = [by_net[k]["spikes_max"] for k, _ in order]
    colors_l = [theme["purple"] if "precise" in k else (theme["orange"] if "10000" in k else theme["teal"]) for k, _ in order]

    ax_l.scatter(sp_max, yl, s=48, c=colors_l, zorder=3)
    ax_l.set_xscale("log")
    ax_l.set_xlim(min(sp_max) * .75, max(sp_max) * 12)

    for yi, (k, _), mx in zip(yl, order, sp_max):
        rec = by_net[k]
        extra = f" · {rec['off_grid']/1e6:.2f}M offsets*" if rec["off_grid"] > 0 else ""
        ax_l.text(
            mx * 1.15,
            yi,
            f"{mx:,}  ·  {rec['exact_trials']}/{rec['trials']} match{extra}",
            va="center",
            ha="left",
            fontsize=7.3,
            color=theme["ink2"],
        )

    ax_l.set_yticks(yl)
    ax_l.set_yticklabels([lbl for _, lbl in order], fontsize=8.0)
    ax_l.set_xlabel("Largest spike count in one run (log scale)\n* Across 24 references, offset bits differ from positive zero.", fontsize=8.1)
    ax_l.set_title(f"A   {data['coverage']['nest']['reference_spikes']:,} reference spikes and {data['coverage']['nest']['reference_vm']:,} voltage samples", fontsize=9.3, fontweight="bold", loc="left", pad=9, color=theme["ink"])
    ax_l.xaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"{v/1000:g}k" if v < 1e6 else f"{v/1e6:g}M"))

    # Each point summarizes the three block medians for that configuration.
    style_axes(ax_r, theme, grid_axis="x")
    items = sorted((v for v in data["nest6"]["step_measures"].values()
                    if v["part"] == "D1" and v["delta_ms"] == 1.0), key=lambda v: (v["n"], v["threads"]))
    if [(v["n"], v["threads"]) for v in items] != [(n, t) for n in (1000, 10000) for t in (1, 4, 8)]:
        raise ValueError("missing or repeated 1 ms setting")
    y = np.arange(len(items))[::-1]
    for dy, arm, title, marker, color in [
        (0.25, "chunked-pipe", "Raw pipe", "o", "muted"),
        (0, "ncp2-rs", "Rust", "s", "blue"),
        (-0.25, "ncp2-py", "Python", "^", "orange"),
    ]:
        for i, (pos, v) in enumerate(zip(y, items, strict=True)):
            values = list(v["overhead_median_us"][arm]["by_block"].values())
            if len(values) != 3:
                raise ValueError("missing blocks")
            lo, med, hi = sorted(values)
            ax_r.plot([lo, hi], [pos+dy]*2, color=theme[color], lw=1.35)
            ax_r.scatter(med, pos+dy, color=theme[color], marker=marker, s=22, zorder=5,
                         label=title if i == 0 else None)
            ax_r.text(hi + 1.35, pos+dy, f"{med:.1f}", va="center", fontsize=7.6, color=theme["ink"])
    ax_r.axhline(2.5, color=theme["border"], linestyle="--", linewidth=1)
    ax_r.set_xlim(0, 85)
    ax_r.set_yticks(y, [f"{v['n']:,}  /  {v['threads']}" for v in items])
    ax_r.set_xlabel("Call time minus owner work per 1 ms step (µs)")
    ax_r.set_ylabel("Neurons  /  NEST threads")
    ax_r.set_title("B   Brunel model · median and range of three block medians",
                   fontsize=9.3, fontweight="bold", loc="left", pad=9, color=theme["ink"])
    ax_r.legend(loc="lower left", bbox_to_anchor=(0.05, -.25), ncol=3, frameon=False, fontsize=8.3)
    return fig


def music_data() -> dict:
    directory = ROOT / "benchmarks/nest-campaign/music-threads"
    csv_file = directory / "replay.csv"
    trains = directory / "trains.jsonl.xz"
    for path, digest in (
        (csv_file, "3800af403c1ed707604b54393fc17b3577bcd6a186412c064242607f1a425cb5"),
        (trains, "b9228b8e50d2776788a640e0a8812957620c1a3b534617f7bafa9afc80b9483a"),
    ):
        if sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"review the new MUSIC records in {path.name}")
    with csv_file.open(encoding="ascii", newline="") as source:
        rows = list(csv.DictReader(source))
    sample = (20261025, 4, "each")
    with lzma.open(trains) as source:
        for line in source:
            seed, threads, form, recorded, delivered = json.loads(line)
            if (seed, threads, form) == sample:
                break
        else:
            raise ValueError("missing MUSIC example")
    count = len(recorded)
    if count != len(delivered) or len({tuple(seq) for seq in recorded}) != count:
        raise ValueError("ambiguous channel in example")
    matches = [recorded.index(seq) for seq in delivered[:8]]
    summary = []
    for threads in (1, 2, 4, 8):
        selected = [r for r in rows if int(r["threads"]) == threads]
        pairs = [(r["equal_channels"], r["missing"], r["extra"]) for r in selected]
        if len(pairs) != 16 or pairs[::2] != pairs[1::2]:
            raise ValueError("forms differ")
        summary.append((threads, *(mean(int(v) for v in group) for group in zip(*pairs[::2], strict=True))))
    return dict(local=recorded, peer=delivered, matches=matches, count=count, summary=summary, seed=seed)


def fig_music(theme: dict[str, str], data: dict) -> plt.Figure:
    sample = data["music"]
    fig = plt.figure(figsize=(14.8, 6.7))
    add_header_footer(
        fig, theme, "NEST 3.10.0 and MUSIC 1.2.1    /    spike trains    /    64 paired comparisons",
        "A similar spike count can hide the loss of entire channels",
        "The recorder and the receiver observed the same run. Each mark is one spike. The four-thread example shows the first eight of 1,000 channels.",
        "Source    benchmarks/nest-campaign/music-threads   ·   Brunel network, 2 s per run, 0.1 ms grid. The pattern was found after inspection. No NCP code runs on this link.",
    )
    gs = fig.add_gridspec(2, 2, top=.818, bottom=.185, left=.075, right=.95, wspace=.34, hspace=.55,
                          width_ratios=[1.29, 1])
    for row, name, title in ((0, "local", "A   NEST recorder"), (1, "peer", "B   MUSIC receiver")):
        ax = fig.add_subplot(gs[row, 0])
        style_axes(ax, theme, "x")
        ax.set_title(title, fontsize=11, loc="left", fontweight="bold", pad=8)
        ax.set(yticks=range(8), ylim=(7.65, -.65), xlim=(0, 120), ylabel="Channel")
        for i, series in enumerate(sample[name][:8]):
            key = i if not row else sample["matches"][i]
            color = theme["blue"] if key == 3 else theme["orange"] if key == 7 else theme["ink2"]
            points = [k / 10 for k in series if k <= 1200]
            ax.vlines(points, i - .35, i + .35, color=color, linewidth=1.65)
            ax.text(1.02, i, f"cell {key}", transform=ax.get_yaxis_transform(), color=color,
                    va="center", ha="left", fontsize=8.5, weight="bold" if key in (3, 7) else "normal")
        ax.axhline(3.5, linestyle="--", color=theme["axis"], lw=1)
        if row:
            ax.set_xlabel("Simulated time (ms)")
    ax = fig.add_subplot(gs[:, 1])
    style_axes(ax, theme, "x")
    ax.set_title("C   Complete trains at the correct channel", fontsize=11, loc="left",
                 fontweight="bold", pad=8)
    ax.set_xlim(0, sample["count"])
    ax.set_ylim(-.86, 3.80)
    ax.set_yticks(range(4), [f"{v[0]} thread" + ("s" if v[0] > 1 else "") for v in sample["summary"][::-1]])
    ax.set_xlabel("Mean number of matching channels per run")
    for i, (_, equal, missing, extra) in enumerate(sample["summary"][::-1]):
        ax.barh(i, sample["count"], height=.34, color=theme["card_alt"])
        ax.barh(i, equal, height=.34, color=theme["blue"])
        ax.text(equal - 15, i, f"{equal:,}", ha="right", va="center", fontsize=9.5,
                color=theme["surface"], weight="bold")
        ax.text(0, i - .37, f"{missing:,.1f} missing  ·  {extra:,.1f} extra spikes per run",
                va="center", fontsize=9, color=theme["ink2"])
    fig.text(.075, .063, f"Seed {sample['seed']}   ·   Cell numbers start at zero. Labels use all 2 s.",
             color=theme["ink2"], fontsize=8.8)
    fig.text(.575, .063, "Eight seeds per setting. Both connection forms gave the same result.",
             color=theme["ink2"], fontsize=8.8)
    return fig


def fig_replies(theme: dict[str, str], data: dict) -> plt.Figure:
    sample = data["reply_sample"]
    counts = np.asarray([[len(r["spikes"]) for r in row["replies"]] for row in sample])
    fig = plt.figure(figsize=(14.8, 6.1))
    add_header_footer(
        fig, theme, "NEST 3.10.0    /    content protocol 6    /    device reads and decisions",
        "A spike in the next reply can change a decision without changing the total",
        "Brunel network, 1,000 cells, four threads, 1 ms steps. Both clients matched the recorder. Panel B introduces one deliberate error.",
        "Source    benchmarks/nest-campaign/step-replay   ·   A and C use eight seeds. B uses the first seed, 20261220. The example rule is illustrative.",
    )
    gs = fig.add_gridspec(1, 3, left=.064, right=.973, bottom=.26, top=.80, wspace=.34,
                          width_ratios=[1.29, .96, .95])
    a, b, c = [fig.add_subplot(gs[0, i]) for i in range(3)]
    for ax in (a, b, c):
        style_axes(ax, theme, "y")
    for ax, title in zip((a, b, c), ("A   When did the recorder report spikes?",
                                    "B   Move one spike to the next reply",
                                    "C   A different clock for voltage"), strict=True):
        ax.set_title(title, fontsize=10, fontweight="bold", loc="left", pad=12)
    x = np.arange(1, counts.shape[1] + 1)
    a.fill_between(x, counts.min(axis=0), counts.max(axis=0), color=theme["blue"], alpha=.19,
                   label="Range of eight runs")
    a.plot(x, counts.mean(axis=0), "o-", color=theme["blue"], lw=2, ms=4, label="Mean")
    a.set(xlim=(.5, 20.5), xticks=[1, 4, 8, 12, 16, 20], xlabel="Reply number", ylabel="Spikes per reply")
    a.legend(loc="upper left", frameon=False, fontsize=8.7)
    observed = counts[0, 11:13]
    changed = observed + [-1, 1]
    for move, values, label, colour in ((-.18, observed, "Observed", "blue"),
                                        (.18, changed, "Example error", "orange")):
        rects = b.bar(np.arange(2) + move, values, width=.33, label=label, color=theme[colour])
        for rect, value in zip(rects, values, strict=True):
            b.text(rect.get_x() + .165, max(value, 7) + .75, str(value), fontsize=10, color=theme["ink"],
                   fontweight="bold", ha="center")
    b.axhline(7, lw=1.1, color=theme["ink2"], ls="--", label="Act at 7 or more")
    b.set(ylim=(0, 41), ylabel="Spikes per reply", xticks=[0, 1], xticklabels=["Reply 12", "Reply 13"])
    b.legend(loc="upper left", frameon=False, fontsize=8.5)
    # Compare the time stamp in each sample with the read in which it was observed.
    times = np.array([[[event[1] / 10 for event in reply["voltage"]] for reply in row["replies"][1:6]]
                      for row in sample])
    if times.shape != (8, 5, 200):
        raise ValueError("voltage example")
    for j in range(5):
        low, high = times[:, j, :].min(), times[:, j, :].max()
        c.plot([low, high], [j+2, j+2], lw=6, solid_capstyle="butt", color=theme["blue"])
        c.plot([high, j+2], [j+2, j+2], lw=1, ls=":", color=theme["ink2"])
        c.scatter(j+2, j+2, marker="D", s=28, color=theme["orange"])
    c.set(xlim=(-.2, 6.4), ylim=(.5, 7.5), yticks=range(1, 7), xlabel="Simulated time (ms)", ylabel="Reply number")
    c.text(.1, 6.94, "━  Sample times     ◆  Read time", color=theme["ink"], fontsize=8.5)
    c.text(.12, 1, "No voltage yet", color=theme["ink2"], fontsize=8.5, va="center")
    for ax, note in zip((a, b, c), (
        f"Reply 12 had {counts[:, 11].mean():.1f} spikes on average.\nThe spread is between seeds.",
        f"Both totals are {observed.sum()}. The decision\nchanges only at reply 12.",
        "The meter first reports in reply 2.\nIt gives 200 samples from 0.1 to 1 ms.",
    ), strict=True):
        ax.text(0, -.26, note, ha="left", va="top", fontsize=9, transform=ax.transAxes,
                color=theme["ink2"], linespacing=1.4)
    return fig


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "docs" / "figures" / "ncp2")
    parser.add_argument("--preview-png", type=Path, default=None)
    args = parser.parse_args()

    sys.path.insert(0, str(ROOT / "benchmarks"))
    sys.path.insert(0, str(ROOT / "benchmarks/nest-campaign/step-replay"))
    from analyze import example
    from coverage_ncp2 import totals
    data = {
        "reply_sample": example(),
        "coverage": totals(),
        "music": music_data(),
        "comp6": load_json("benchmarks/comparison/results-6/analysis.json"),
        "speed3": load_json("benchmarks/comparison/speed-by-revision/results-3/summary.json"),
        "equiv": load_json("benchmarks/equivalent-baseline/results/analysis.json"),
        "zenoh": load_json("benchmarks/zenoh-benchmark/results/analysis.json"),
        "fault10": load_json("benchmarks/fault-campaign/results-10/analysis.json"),
        "fault11": load_json("benchmarks/fault-campaign/results-11/analysis.json"),
        "fault12": load_json("benchmarks/fault-campaign/results-12/analysis.json"),
        "nest": load_json("benchmarks/nest-campaign/results-content-5/analysis.json"),
        "nest6": load_json("benchmarks/nest-campaign/results-6/analysis.json"),
    }

    generators = [
        ("ncp2-architecture", fig_architecture),
        ("ncp2-latency-comparison", fig_latency_comparison),
        ("ncp2-speed-evolution", fig_speed_evolution),
        ("ncp2-reliability-faults", fig_reliability),
        ("ncp2-nest-coupling", fig_nest),
        ("ncp2-music-trains", fig_music),
        ("ncp2-reply-boundaries", fig_replies),
    ]

    for theme_name, theme in THEMES.items():
        apply_theme(theme)
        for name, fn in generators:
            fig = fn(theme, data)
            save_figure(fig, args.out, name, theme_name, args.preview_png)
            print(f"wrote {args.out / f'{name}-{theme_name}.svg'}")


if __name__ == "__main__":
    main()
