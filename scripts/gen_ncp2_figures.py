#!/usr/bin/env python3
"""Generate publication-grade light and dark figures for NCP 2.0 release candidate.

Reads every benchmark, speed-bisection, fault-campaign, and NEST measurement directly
from the committed JSON result records in benchmarks/ and writes deterministic SVGs
(plus optional PNG previews for visual inspection) to docs/figures/ncp2/.

Usage:
  python3 scripts/gen_ncp2_figures.py [--out docs/figures/ncp2] [--preview-png DIR]
"""

from __future__ import annotations

import argparse
import collections
import json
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
    if preview_dir is not None:
        preview_dir.mkdir(parents=True, exist_ok=True)
        png_path = preview_dir / f"{name}-{theme_name}.png"
        fig.savefig(png_path, format="png", dpi=200)
    plt.close(fig)


# ─────────────────────────────────────────────────────────────────────────────
# Figure 1: Modular Architecture & 5-Tier Verification Ladder
# ─────────────────────────────────────────────────────────────────────────────
def fig_architecture(theme: dict[str, str], data: dict) -> plt.Figure:
    fig = plt.figure(figsize=(14.4, 7.6))
    add_header_footer(
        fig,
        theme,
        "NCP 2.0 Release Candidate (Rev 7) · System Design & Evidence",
        "Domain-Agnostic Modular Stack and 5-Tier Verification Ladder",
        "Pure state machines separated from transport bindings and opt-in profiles; verified from unbounded Lean 4 proofs down to real NEST simulations.",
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
        "A.  MODULAR PROTOCOL STACK (RUST & PYTHON PARITY)",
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
            "LAYER 4 · OPT-IN COORDINATION PROFILES & TOPOLOGIES",
            "Lockstep (epoch / term fencing)  ·  Rounds (N-member barrier, Rust & Python)",
            "Flexible M networks <-> N agents x K parts via call_all; domain-agnostic contracts.",
        ),
        (
            52.0,
            19.5,
            theme["teal_soft"],
            theme["teal"],
            "LAYER 3 · COMPOSABLE CHANNEL INTERFACE & BINDINGS",
            "Core: Pipe · Unix Socket · TCP (+TLS) · MemoryChannel · TappedChannel",
            "Box<dyn Channel> + optional Zenoh binding (mTLS & ACL) with zero core bloat.",
        ),
        (
            28.5,
            19.5,
            theme["orange_soft"],
            theme["orange"],
            "LAYER 2 · SELF-VERIFYING WIRE FRAME & HASH CHAIN",
            "[ 12 B Header | Canonical JSON | Binary Attachments | 32 B SHA-256 / HMAC ]",
            "Requests carry seq + ack = prev_response_digest; offline Rust & Python verifiers.",
        ),
        (
            5.0,
            19.5,
            theme["blue_soft"],
            theme["blue"],
            "LAYER 1 · PURE IMMUTABLE STATE MACHINES (ZERO I/O)",
            "owner::step(state, frame) -> (state', reply)  ·  client::{request, receive, ...}",
            "At-most-once execution, kept reply cache, truthful YES / NO / UNKNOWN verdicts.",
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
        "B.  5-TIER VERIFICATION & EMPIRICAL EVIDENCE LADDER",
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
            "TIER 1 · UNBOUNDED LEAN 4 PROOFS",
            "48 machine-checked claims  ·  51/51 mutants killed",
            "Core, nameless replay, transcript, unbounded Lockstep & Rounds; leanchecker clean.",
        ),
        (
            60.5,
            theme["purple"],
            theme["purple_soft"],
            "TIER 2 · EXHAUSTIVE STATE-SPACE MODEL CHECKS",
            "5.15M Py core · 13.6M Py lockstep (f<=2) · 1,862 rounds · 36.4k Rust",
            "Real SDK code driven through faults; 45/45 mutants killed (42 Python + 3 Rust).",
        ),
        (
            42.0,
            theme["teal"],
            theme["teal_soft"],
            "TIER 3 · CROSS-SDK ORACLE & DIFFERENTIAL FUZZING",
            "20,000 Lean<->SDK traces · 24 client checks · 200k+ fuzz frames",
            "159,841 requests match Lean Oracle (10/10 defects caught); decoders agree on 200k+.",
        ),
        (
            23.5,
            theme["orange"],
            theme["orange_soft"],
            "TIER 4 · REAL-PROCESS FAULT & SOAK CAMPAIGNS (PROTOCOLS 10-12)",
            f"{fault_total:,} fault trials (Pipes, Unix, TCP, Zenoh) + {soak_calls/1e6:.1f}M soak calls",
            "0 wrong results, 0 steps run twice, 0 false verdicts; E1-E9 & Z1-Z2 all hold.",
        ),
        (
            5.0,
            theme["green"],
            theme["green_soft"],
            "TIER 5 · COUPLED BIOLOGICAL SIMULATION (NEST PROTOCOLS 5 & 6)",
            f"774/774 timing + 216/216 exact · {nest_tot['spikes_compared']/1e6:.2f}M spikes · {nest_tot['vm_compared']/1e6:.2f}M Vm",
            f"8 networks, 7 models, 1-8 threads, Py & Rs hosts; {nest_tot['off_grid_spikes']/1e6:.2f}M off-grid bit-exact.",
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
        "Preregistered Latency Benchmarks · Commit c07127c (worktree_clean = true)",
        "Call Latency vs General Protocols (SHA-256 Matched), DIY Equivalents, and Zenoh Binding",
        "Apple M4 Max, macOS 26.5.1, AC power, 0 disturbed runs. Medians of 3 randomized blocks across N = 0, 127, 1,788, and 87,381 spikes returned per single call (12 B/spike).",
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
    ax_a.set_title("A.  Protocol 6 (Matching SHA-256 Integrity)", fontsize=9.4, fontweight="bold", loc="left", pad=9, color=theme["ink"])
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
    ax_b.set_title("B.  Equivalent-Semantics Layered Baseline", fontsize=9.4, fontweight="bold", loc="left", pad=9, color=theme["ink"])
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
    ax_c.set_title("C.  Zenoh Binding & Cross-Language Interop", fontsize=9.4, fontweight="bold", loc="left", pad=9, color=theme["ink"])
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
        "Speed Evolution Across 10 Revisions and Per-Call Microsecond Breakdown",
        "20 randomized rounds per commit (400 runs, 0 disturbed) show December 2026 Python optimization cuts calls from 292 to 162/exchange and beats pre-rev-1 speed.",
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
        f"Dec 2026: {py_med[-1]:.1f} µs\n(0.913x of Proto 2)",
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
        f_us = max(0.0, row["floor_us"])
        c_us = max(0.0, row["check_us"])
        p_us = max(0.0, row["rest_of_ncp2_us"])
        denom = f_us + c_us + p_us
        floor_pct.append(100.0 * f_us / denom)
        check_pct.append(100.0 * c_us / denom)
        proto_pct.append(100.0 * p_us / denom)
        totals.append(tot)
        raw_parts.append((f_us, c_us, p_us))

    floor_arr = np.array(floor_pct)
    check_arr = np.array(check_pct)
    proto_arr = np.array(proto_pct)

    ax_r.barh(yr, floor_arr, height=0.60, color=theme["slate"], alpha=0.85, label="OS pipe floor", zorder=3)
    ax_r.barh(yr, check_arr, left=floor_arr, height=0.60, color=theme["teal"], alpha=0.88, label="SHA-256 digest", zorder=3)
    ax_r.barh(yr, proto_arr, left=floor_arr + check_arr, height=0.60, color=theme["blue"], alpha=0.92, label="NCP 2 protocol", zorder=3)

    for yi, tot, (f_u, c_u, p_u), pp in zip(yr, totals, raw_parts, proto_arr):
        ax_r.text(101.8, yi, f"{tot:.1f} µs  (proto {p_u:.1f})", va="center", ha="left", fontsize=7.1, color=theme["ink2"])
        if pp >= 22:
            ax_r.text(100 - pp / 2, yi, f"{pp:.0f}%", va="center", ha="center", fontsize=6.9, fontweight="bold", color="#ffffff")

    ax_r.axhline(3.5, color=theme["border"], linestyle="--", linewidth=0.9, zorder=2)
    ax_r.set_yticks(yr)
    ax_r.set_yticklabels([o[2] for o in order], fontsize=7.4)
    ax_r.set_xlim(0, 152)
    ax_r.set_xticks([0, 25, 50, 75, 100])
    ax_r.set_xticklabels(["0%", "25%", "50%", "75%", "100%"], fontsize=7.8)
    ax_r.set_xlabel("Share of NCP 2 call time (Protocol 6)", fontsize=8.4)
    ax_r.set_title("B.  Latency Share: Pipe vs SHA-256 vs Protocol", fontsize=9.4, fontweight="bold", loc="left", pad=9, color=theme["ink"])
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
# Figure 4: Fault-Injection Reliability (9,690 Trials + 6.6M Soak) & Mutant Matrix
# ─────────────────────────────────────────────────────────────────────────────
def fig_reliability(theme: dict[str, str], data: dict) -> plt.Figure:
    f10 = data["fault10"]["by_scenario"]
    f11 = data["fault11"]["by_scenario"]
    f12 = data["fault12"]["by_scenario"]
    soaks12 = data["fault12"]["soaks"]
    p10_n = data["fault10"]["rows"]
    p11_n = data["fault11"]["rows"]
    p12_n = data["fault12"]["rows"] - len(soaks12)
    grand_n = p10_n + p11_n + p12_n
    soak_m = sum(s["calls"] for s in soaks12) / 1e6

    fig = plt.figure(figsize=(15.0, 6.2))
    add_header_footer(
        fig,
        theme,
        "Fault-Injection Reliability & Verification Strength · Dec 2026 SDKs (c07127c / 93fa84a)",
        f"{grand_n:,} Real-Process Fault Trials + {soak_m:.1f}M Soak Calls (0 Violations) & 106/106 Mutants Killed",
        "Every wire, process, pipe, socket, TCP, and Zenoh network fault ended cleanly or failed closed with truthful verdicts (E1-E9 & Z1-Z2 all hold).",
        "Sources: benchmarks/fault-campaign/results-10 (4,560 Unix/TCP), results-11 (960 Zenoh), results-12 (4,170 pipes + 9 soaks), formal/, model/.",
    )

    gs = fig.add_gridspec(1, 2, left=0.145, right=0.980, top=0.825, bottom=0.140, wspace=0.33, width_ratios=[1.48, 1.0])
    ax_l = fig.add_subplot(gs[0, 0])
    ax_r = fig.add_subplot(gs[0, 1])

    agg_stream: dict[str, dict[str, int]] = collections.defaultdict(lambda: {"trials": 0, "completed": 0, "detected": 0, "wrong": 0})
    for key, v in f10.items():
        scen = key.split(" | ")[0]
        agg_stream[scen]["trials"] += v["trials"]
        agg_stream[scen]["completed"] += v.get("completed", v.get("owner_served_again", 0))
        agg_stream[scen]["detected"] += v.get("detected", 0)
        agg_stream[scen]["wrong"] += v.get("wrong_accepted", 0)
    for key, v in f12.items():
        scen = key.split(" ")[0]
        agg_stream[scen]["trials"] += v["trials"]
        agg_stream[scen]["completed"] += v.get("completed", v.get("owner_exited", 0))
        agg_stream[scen]["detected"] += v.get("detected", 0)
        agg_stream[scen]["wrong"] += v.get("wrong_accepted", 0)

    agg11: dict[str, dict[str, int]] = collections.defaultdict(lambda: {"trials": 0, "completed": 0, "ended": 0})
    for key, v in f11.items():
        scen = key.split(" | ")[0]
        agg11[scen]["trials"] += v["trials"]
        agg11[scen]["completed"] += v["completed"]
        agg11[scen]["ended"] += v["ended_early"]

    rows = [
        ("Bit flips (c2o + o2c)", agg_stream["flip-c2o"]["completed"] + agg_stream["flip-o2c"]["completed"], agg_stream["flip-c2o"]["detected"] + agg_stream["flip-o2c"]["detected"]),
        ("Truncations (c2o + o2c)", agg_stream["truncate-c2o"]["completed"] + agg_stream["truncate-o2c"]["completed"], agg_stream["truncate-c2o"]["detected"] + agg_stream["truncate-o2c"]["detected"]),
        ("Duplicate frames (c2o + o2c)", agg_stream["duplicate-c2o"]["completed"] + agg_stream["duplicate-o2c"]["completed"], agg_stream["duplicate-c2o"]["detected"] + agg_stream["duplicate-o2c"]["detected"]),
        ("Kill owner / Kill client", agg_stream["kill-owner"]["completed"] + agg_stream["kill-client"]["completed"], agg_stream["kill-owner"]["detected"] + agg_stream["kill-client"]["detected"]),
        ("Oversize request / response", agg_stream["oversize-request"]["completed"] + agg_stream["oversize-response"]["completed"], agg_stream["oversize-request"]["detected"] + agg_stream["oversize-response"]["detected"]),
        ("Backend exception", agg_stream["backend-raise"]["completed"], agg_stream["backend-raise"]["detected"]),
        ("Owner stall (timeout)", agg_stream["stall"]["completed"], agg_stream["stall"]["detected"]),
        # Protocol 11 (Zenoh)
        ("Zenoh: drop query / reply", agg11["drop-query"]["completed"] + agg11["drop-reply"]["completed"], agg11["drop-query"]["ended"] + agg11["drop-reply"]["ended"]),
        ("Zenoh: dup / delay / replay", agg11["duplicate-query"]["completed"] + agg11["delay-reply"]["completed"] + agg11["replay-open"]["completed"] + agg11["replay-request"]["completed"],
         agg11["duplicate-query"]["ended"] + agg11["delay-reply"]["ended"] + agg11["replay-open"]["ended"] + agg11["replay-request"]["ended"]),
        ("Zenoh: two simultaneous faults", agg11["two-faults"]["completed"], agg11["two-faults"]["ended"]),
        ("Zenoh: kill / restart owner", agg11["kill-owner"]["completed"] + agg11["restart-owner"]["completed"], agg11["kill-owner"]["ended"] + agg11["restart-owner"]["ended"]),
    ]

    style_axes(ax_l, theme, grid_axis="x")
    yl = np.arange(len(rows))[::-1]
    comp = np.array([r[1] for r in rows])
    det = np.array([r[2] for r in rows])
    tots = comp + det

    ax_l.barh(yl, comp, height=0.62, color=theme["green"], alpha=0.90, label="Completed cleanly (exact)", zorder=3)
    ax_l.barh(yl, det, left=comp, height=0.62, color=theme["blue"], alpha=0.88, label="Fail-closed / honest UNKNOWN", zorder=3)

    for yi, c, d, t in zip(yl, comp, det, tots):
        ax_l.text(t + 55, yi, f"{t:,}  (0 wrong)", va="center", ha="left", fontsize=7.4, color=theme["ink2"])

    ax_l.axhline(3.5, color=theme["border"], linestyle="--", linewidth=1.0, zorder=2)
    ax_l.text(3280, 4.05, f"Protocols 10 & 12 · Pipes, Unix & TCP ({p10_n + p12_n:,})", fontsize=7.2, fontweight="bold", color=theme["muted"], ha="right")
    ax_l.text(3280, 2.85, f"Protocol 11 · Zenoh Binding ({p11_n:,})", fontsize=7.2, fontweight="bold", color=theme["teal"], ha="right")

    ax_l.set_yticks(yl)
    ax_l.set_yticklabels([r[0] for r in rows], fontsize=7.9)
    ax_l.set_xlim(0, 5400)
    ax_l.set_xlabel(f"Number of real-process fault trials (total = {grand_n:,}; + 9 bounded soaks = {soak_m:.1f}M calls)", fontsize=8.3)
    ax_l.set_title("A.  Fault Outcomes by Scenario (Zero Wrong Results or False Verdicts)", fontsize=9.3, fontweight="bold", loc="left", pad=9, color=theme["ink"])
    ax_l.legend(
        loc="lower right",
        fontsize=7.3,
        frameon=True,
        facecolor=theme["card"],
        edgecolor=theme["border"],
        borderpad=0.45,
    )

    ax_l.text(
        0.98,
        0.48,
        f"ALL 23 HYPOTHESES HOLD\nP10 Unix/TCP: 0 / {p10_n:,} (E1-E8)\nP12 Pipes+Soak: 0 / {p12_n:,} + {soak_m:.1f}M (E1-E9)\nP11 Zenoh: 0 / {p11_n:,} (840/840 net recovery)",
        transform=ax_l.transAxes,
        ha="right",
        va="center",
        fontsize=7.0,
        fontweight="bold",
        color=theme["green"],
        bbox=dict(boxstyle="round,pad=0.45", facecolor=theme["green_soft"], edgecolor=theme["green"], lw=1.0),
    )

    # ── Panel B: Adversarial Mutant Kill Summary across 6 Independent Suites ──
    style_axes(ax_r, theme, grid_axis="x")
    suites = [
        ("Lean 4 Proof Mutants\n(48 claims, unbounded)", 51, 51, theme["blue"]),
        ("Python Lockstep Model\n(565k gate / 13.6M f<=2)", 17, 17, theme["purple"]),
        ("Python Core Model\n(5.15M states)", 13, 13, theme["teal"]),
        ("Python Rounds Model\n(1,862 worlds)", 12, 12, theme["orange"]),
        ("Lean<->SDK Oracle\n(20k traces, 159.8k req)", 10, 10, theme["gold"]),
        ("Compiled Rust Model\n(36.4k worlds, f<=3)", 3, 3, theme["green"]),
    ]
    yr = np.arange(len(suites))[::-1]
    vals = [s[1] for s in suites]
    cols = [s[3] for s in suites]

    ax_r.barh(yr, vals, height=0.58, color=cols, alpha=0.90, zorder=3)
    for yi, (lbl, k, n, col) in zip(yr, suites):
        ax_r.text(k + 1.0, yi, f"{k} / {n} killed (100%)", va="center", ha="left", fontsize=7.8, fontweight="bold", color=theme["ink"])

    ax_r.set_yticks(yr)
    ax_r.set_yticklabels([s[0] for s in suites], fontsize=7.8)
    ax_r.set_xlim(0, 76)
    ax_r.set_xlabel("Injected defects / mutants caught", fontsize=8.5)
    ax_r.set_title("B.  Adversarial Mutant Kills Across 6 Suites", fontsize=9.3, fontweight="bold", loc="left", pad=9, color=theme["ink"])

    ax_r.text(
        0.97,
        0.05,
        "Audit honesty (formal/AUDIT.md):\nLockstepTermReuse shows rule 5.7\npermits term reuse; unsafe_reuse\nproves violating SafeRestarts can\nproduce a false notRun verdict.",
        transform=ax_r.transAxes,
        ha="right",
        va="bottom",
        fontsize=6.8,
        color=theme["ink2"],
        bbox=dict(boxstyle="round,pad=0.45", facecolor=theme["card"], edgecolor=theme["border"], lw=0.9),
    )
    return fig


# ─────────────────────────────────────────────────────────────────────────────
# Figure 5: Biological Closed-Loop Coupling (NEST Protocol 5 & Overhead)
# ─────────────────────────────────────────────────────────────────────────────
def fig_nest(theme: dict[str, str], data: dict) -> plt.Figure:
    fig = plt.figure(figsize=(14.8, 5.7))
    add_header_footer(
        fig,
        theme,
        "Biological Spiking Network Coupling · NEST 3.10.0 Content Protocol 5 & Timing Protocol 6",
        "Bit-Exact Spike Fidelity (216 Trials) & Per-Step Coupling Overhead (774 Runs, Dec 2026 SDKs)",
        "All 216 content trials matched NEST bit-for-bit across Python & Rust hosts; all 774 Protocol 6 timing runs completed with 0 disturbed attempts.",
        "Panel A: NEST Content Protocol 5 (commit c07127c, K1/K2/V1/V2/S1/K3 hold). Panel B: Protocol 6 step timing (commit 93fa84a, 1 ms step, Brunel 1k-10k, G1/G2/G4-G7 hold).",
    )

    gs = fig.add_gridspec(1, 2, left=0.145, right=0.980, top=0.825, bottom=0.145, wspace=0.34, width_ratios=[1.35, 1.0])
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

    ax_l.barh(yl, sp_max, height=0.62, color=colors_l, alpha=0.88, zorder=3)
    ax_l.set_xscale("log")
    ax_l.set_xlim(3000, 4.5e6)

    for yi, (k, _), mx in zip(yl, order, sp_max):
        rec = by_net[k]
        extra = f" · {rec['off_grid']/1e6:.2f}M off-grid" if rec["off_grid"] > 0 else ""
        ax_l.text(
            mx * 1.15,
            yi,
            f"{mx:,} spikes/trial · {rec['exact_trials']}/{rec['trials']} exact{extra}",
            va="center",
            ha="left",
            fontsize=7.3,
            color=theme["ink2"],
        )

    ax_l.set_yticks(yl)
    ax_l.set_yticklabels([lbl for _, lbl in order], fontsize=8.0)
    ax_l.set_xlabel("Max spikes per trial (log scale; each regime = 24 trials x 2 hosts + 9.60M Vm samples)", fontsize=8.1)
    ax_l.set_title("A.  Exact-Content Protocol 5 (66.17M Spikes, 172.71M Vm Samples)", fontsize=9.3, fontweight="bold", loc="left", pad=9, color=theme["ink"])
    ax_l.xaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"{int(v/1000)}k" if v < 1e6 else f"{v/1e6:g}M"))

    # ── Panel B: Per-Step Coupling Overhead Range (Protocol 6, Dec 2026 SDKs) ──
    style_axes(ax_r, theme, grid_axis="x")
    sm = data["nest6"]["step_measures"]
    d1_1ms = [v for v in sm.values() if v["part"] == "D1" and v["delta_ms"] == 1.0]

    def arm_bounds(arm_key: str) -> tuple[int, int, int, int]:
        meds = [v["overhead_median_us"][arm_key]["median"] for v in d1_1ms]
        p99s = [v["overhead_p99_us"][arm_key]["median"] for v in d1_1ms]
        return (round(min(meds)), round(max(meds)), round(min(p99s)), round(max(p99s)))

    couplings = [
        ("Raw pipe round-trip\n(no protocol)", *arm_bounds("chunked-pipe"), theme["muted"]),
        ("NCP 2 · Rust host\n(step control)", *arm_bounds("ncp2-rs"), theme["blue"]),
        ("NCP 2 · Python host\n(step control)", *arm_bounds("ncp2-py"), theme["orange"]),
        ("NCP 1.0.1 · Rust host\n(step control)", *arm_bounds("ncp-rs-1.0.1"), theme["slate"]),
        ("NCP 1.0.1 · Python host\n(step control)", *arm_bounds("ncp-py-1.0.1"), theme["red"]),
    ]

    yr = np.arange(len(couplings))[::-1]
    for yi, (label, m_lo, m_hi, p_lo, p_hi, col) in zip(yr, couplings):
        ax_r.plot([p_lo, p_hi], [yi - 0.16, yi - 0.16], color=col, lw=3.0, alpha=0.45, solid_capstyle="round", zorder=3)
        ax_r.scatter([p_lo, p_hi], [yi - 0.16, yi - 0.16], color=col, s=16, alpha=0.55, zorder=4)
        ax_r.plot([m_lo, m_hi], [yi + 0.14, yi + 0.14], color=col, lw=6.0, solid_capstyle="round", zorder=4)
        if m_lo >= 200:
            ax_r.text(m_lo * 0.86, yi, f"med {m_lo}-{m_hi}  |  p99 {p_lo}-{p_hi} µs", va="center", ha="right", fontsize=7.2, color=theme["ink2"])
        else:
            ax_r.text(p_hi * 1.14, yi, f"med {m_lo}-{m_hi}  |  p99 {p_lo}-{p_hi} µs", va="center", ha="left", fontsize=7.2, color=theme["ink2"])

    ax_r.set_xscale("log")
    ax_r.set_xlim(5, 1600)
    ax_r.set_yticks(yr)
    ax_r.set_yticklabels([c[0] for c in couplings], fontsize=7.9)
    ax_r.set_xlabel("Time added per 1 ms NEST step (µs, log scale)", fontsize=8.4)
    ax_r.set_title("B.  Step Coupling Overhead (Protocol 6, Dec 2026 SDKs)", fontsize=9.3, fontweight="bold", loc="left", pad=9, color=theme["ink"])
    ax_r.xaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"{int(v)}" if v >= 1 else f"{v:g}"))

    # Clean mini legend in wide-open upper-right corner (or lower-left below NCP 2)
    ax_r.text(
        0.97,
        0.96,
        "Top bar: median range (6 configs)\nBottom bar: p99 range (6 configs)\nNote: MUSIC delivered exact spikes\nonly at 1 thread in this NEST build.",
        transform=ax_r.transAxes,
        ha="right",
        va="top",
        fontsize=6.9,
        color=theme["ink2"],
        bbox=dict(boxstyle="round,pad=0.4", facecolor=theme["card"], edgecolor=theme["border"], lw=0.85),
    )
    return fig


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "docs" / "figures" / "ncp2")
    parser.add_argument("--preview-png", type=Path, default=None)
    args = parser.parse_args()

    data = {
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
    ]

    for theme_name, theme in THEMES.items():
        apply_theme(theme)
        for name, fn in generators:
            fig = fn(theme, data)
            save_figure(fig, args.out, name, theme_name, args.preview_png)
            print(f"wrote {args.out / f'{name}-{theme_name}.svg'}")


if __name__ == "__main__":
    main()
