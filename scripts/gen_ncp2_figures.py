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
import shutil
from statistics import mean, median
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.sax.saxutils import escape

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gen_diagrams import NOT_CERTIFICATION, accessibility_problems

import matplotlib

matplotlib.use("Agg")
from matplotlib import font_manager
from matplotlib.lines import Line2D
import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import numpy as np

ROOT = Path(__file__).resolve().parents[1]

# Canonical Bāgh-e Sepahr / Haft-Rang Modernism palette (matching private_CV & phd_thesis).
THEMES = {
    "light": {
        "surface": "#F7F3E9",
        "plot": "#FCFBF7",
        "card": "#EFE9DB",
        "card_alt": "#E6DEC9",
        "border": "#C8D5D8",
        "ink": "#2C3E50",
        "ink2": "#3E5263",
        "muted": "#596A73",
        "title": "#1F3F60",
        "kicker": "#916400",
        "kicker_bar": "#B28218",
        "grid": "#E4E8E9",
        "axis": "#9BAEB5",
        "blue": "#1F3F60",
        "blue_soft": "#DCE6F0",
        "orange": "#9A4A28",
        "orange_soft": "#F3E1DD",
        "teal": "#1F6968",
        "teal_soft": "#D7ECEB",
        "purple": "#58488A",
        "purple_soft": "#E6E2F2",
        "gold": "#916400",
        "gold_soft": "#F5EBD0",
        "saffron": "#B28218",
        "green": "#187052",
        "green_soft": "#D8ECE3",
        "slate": "#596A73",
        "red": "#743E37",
    },
    "dark": {
        "surface": "#0D1826",
        "plot": "#111E2F",
        "card": "#142336",
        "card_alt": "#1B2E43",
        "border": "#2C435D",
        "ink": "#FAF8F2",
        "ink2": "#D2DEE6",
        "muted": "#94A8B8",
        "title": "#FAF8F2",
        "kicker": "#E5BA48",
        "kicker_bar": "#E5BA48",
        "grid": "#1D3047",
        "axis": "#48637F",
        "blue": "#6FA8DC",
        "blue_soft": "#172B42",
        "orange": "#E29268",
        "orange_soft": "#2F1D21",
        "teal": "#4EC6C2",
        "teal_soft": "#122F33",
        "purple": "#A99BE0",
        "purple_soft": "#231F36",
        "gold": "#E5BA48",
        "gold_soft": "#2C2617",
        "saffron": "#E5BA48",
        "green": "#4BD19E",
        "green_soft": "#132E27",
        "slate": "#94A8B8",
        "red": "#DE787A",
    },
}

_FONT_STACK: list[str] | None = None


def _configure_fonts() -> list[str]:
    """Register TeX Live Source Sans Pro when available, falling back to DejaVu Sans."""
    global _FONT_STACK
    if _FONT_STACK is not None:
        return _FONT_STACK
    families: list[str] = []
    if shutil.which("kpsewhich"):
        for fname in (
            "SourceSansPro-Regular.otf",
            "SourceSansPro-Semibold.otf",
            "SourceSansPro-Bold.otf",
            "SourceSansPro-RegularIt.otf",
            "SourceSansPro-SemiboldIt.otf",
            "SourceSansPro-BoldIt.otf",
        ):
            found = subprocess.run(["kpsewhich", fname], capture_output=True, text=True, check=False)
            path = Path(found.stdout.strip())
            if found.returncode == 0 and path.is_file():
                font_manager.fontManager.addfont(path)
                name = font_manager.FontProperties(fname=path).get_name()
                if name not in families:
                    families.append(name)
    if "Source Sans Pro" not in families:
        available = {f.name for f in font_manager.fontManager.ttflist}
        if "Source Sans Pro" in available:
            families.append("Source Sans Pro")
    families.append("DejaVu Sans")
    _FONT_STACK = families
    return families


def load_json(rel: str) -> dict:
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


def apply_theme(theme: dict[str, str]) -> None:
    plt.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": _configure_fonts(),
            "font.size": 9.0,
            "svg.fonttype": "path",
            "svg.hashsalt": "ncp2-figures-v3",
            "figure.facecolor": theme["surface"],
            "axes.facecolor": theme["plot"],
            "savefig.facecolor": theme["surface"],
            "text.color": theme["ink"],
            "axes.labelcolor": theme["ink2"],
            "axes.edgecolor": theme["axis"],
            "xtick.color": theme["ink2"],
            "ytick.color": theme["ink2"],
            "grid.color": theme["grid"],
            "grid.linewidth": 0.7,
            "axes.linewidth": 0.8,
        }
    )


def style_axes(ax: plt.Axes, theme: dict[str, str], grid_axis: str = "y") -> None:
    ax.set_facecolor(theme["plot"])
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
    w_pt = fig.get_figwidth() * 72.0
    h_pt = fig.get_figheight() * 72.0
    fig.add_artist(
        mpatches.Rectangle(
            (0.025, 0.968 - 8.6 / h_pt),
            2.4 / w_pt,
            8.6 / h_pt,
            transform=fig.transFigure,
            facecolor=theme["kicker_bar"],
            edgecolor="none",
        )
    )
    fig.text(
        0.025 + 6.5 / w_pt,
        0.968,
        kicker.upper(),
        fontsize=7.8,
        fontweight="bold",
        color=theme["kicker"],
        va="top",
        ha="left",
    )
    fig.text(
        0.025,
        0.942,
        title,
        fontsize=13.5,
        fontweight="bold",
        color=theme["title"],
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
    fig.add_artist(
        Line2D(
            (0.025, 0.975),
            (0.014 + 12.2 / h_pt, 0.014 + 12.2 / h_pt),
            transform=fig.transFigure,
            color=theme["border"],
            linewidth=0.7,
        )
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


DESCRIPTIONS = {
    "ncp2-architecture": (
        "NCP 2 exchanges and evidence boundaries",
        "One live owner retains its last admitted reply. A new request can repeat an action. Model proofs, bounded tests, fault logs and simulation records answer different questions.",
    ),
    "ncp2-latency-comparison": (
        "Small and large calls on one computer",
        "Three studies show median round trips by payload and carrier. The services differ. The Python pipe failed the every-block comparison against HTTP at 1,788 spikes.",
    ),
    "ncp2-speed-evolution": (
        "Pipe latency across ten builds",
        "The historical curve excludes seven Python runs. With all runs, the last Python median is 0.909 times the first. Stacked differences between programs are estimates, not timed components.",
    ),
    "ncp2-reliability-faults": (
        "Session outcomes and uncertain starts",
        "Fault campaigns 10 through 12 recorded starts for 3,611 of 4,296 uncertain steps. A recorded start does not show that the application completed the step.",
    ),
    "ncp2-nest-coupling": (
        "NEST records and step costs on one computer",
        "Both clients matched all 216 whole-run references. A separate timing study subtracts owner work. Its result cannot reverse the failed wall-time target.",
    ),
    "ncp2-music-trains": (
        "Spike trains recorded by NEST and received through MUSIC",
        "One build repeated entire spike trains with multiple threads. At four threads only 250 of 1,000 channels matched the recorder. This link did not use NCP.",
    ),
    "ncp2-gap-voltage": (
        "A gap junction shifted spikes without changing their count",
        "With 230 pA into cell 1 the last spike moved from 92.3 to 95.8 ms. Cell 2 did not spike. Its maximum voltage change was 1.606 mV at 96.5 ms. NEST 3.11.0 ran both cells in one kernel with two threads.",
    ),
    "ncp2-reply-boundaries": (
        "Why a spike must arrive in the correct reply",
        "Both clients matched the observed device reads. Moving one spike from reply 12 to 13 in a constructed example changes the decision but not the total.",
    ),
}


def save_figure(
    fig: plt.Figure,
    out_dir: Path,
    name: str,
    theme_name: str,
    preview_dir: Path | None,
    labels: tuple[str, str] | None = None,
) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    svg_path = out_dir / f"{name}-{theme_name}.svg"
    from io import StringIO

    output = StringIO()
    fig.savefig(output, format="svg", metadata={"Date": None, "Creator": None})
    # Keep paths and their separators intact. Drop the external DTD and add
    # direct-view labels, independent of the Markdown image alternative.
    _, root, document = output.getvalue().partition("<svg ")
    if not root:
        raise ValueError("missing SVG root")
    attrs, _, body = document.partition(">")
    title, description = labels or DESCRIPTIONS[name]
    svg = (
        f'<svg xml:lang="en" role="img" aria-labelledby="title desc" {attrs}>\n'
        f' <title id="title">{escape(title)}</title>\n'
        f' <desc id="desc">{escape(description)} NCP 2 is UNRELEASED. {NOT_CERTIFICATION}</desc>{body}'
    )
    svg = "".join(line.rstrip() + "\n" for line in svg.splitlines())
    problems = accessibility_problems(svg_path.name, svg)
    if problems:
        raise ValueError(problems)
    svg_path.write_text(svg, encoding="utf-8")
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
        "NCP 2   /   Revision 7   /   Evidence snapshot, December 2026",
        "What the protocol does and how to check it",
        "A client can stop waiting before a reply arrives. Separate the execution record from the answer that the client can give.",
        "Sources: docs/NCP-2-EVIDENCE.md and formal/README.md · Timings and fault trials: c07127c and 93fa84a · A model proof does not verify deployed code.",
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
            "A start does not prove completion. A new request can repeat the action.",
        ),
    ]

    for y, h, fill, edge, heading, line1, line2 in layers:
        rect = mpatches.FancyBboxPatch(
            (1.0, y),
            98.0,
            h,
            boxstyle="round,pad=0.35,rounding_size=1.5",
            facecolor=fill,
            edgecolor=edge,
            linewidth=1.1,
        )
        ax_l.add_patch(rect)
        # Subtle top horizontal crown accent + geometric registration diamond (no thick left bar)
        ax_l.plot(
            [3.2, 22.0],
            [y + h + 0.34, y + h + 0.34],
            color=edge,
            lw=2.1,
            solid_capstyle="round",
            zorder=4,
        )
        ax_l.scatter([3.9], [y + h - 4.0], marker="D", s=16, color=edge, zorder=4)
        ax_l.text(6.0, y + h - 2.8, heading, fontsize=8.0, fontweight="bold", color=edge, va="top")
        ax_l.text(3.6, y + h - 8.4, line1, fontsize=7.6, fontweight="bold", color=theme["ink"], va="top")
        ax_l.text(3.6, y + h - 13.8, line2, fontsize=7.2, color=theme["ink2"], va="top")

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
        "One authority for each mutable world. A new opening requires a fresh nonce.",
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
            "A restart with the same history needs evidence.",
            "SafeRestarts excludes unaccounted starts after the saved state.",
        ),
        (
            60.5,
            theme["purple"],
            theme["purple_soft"],
            "BOUNDED STATE SEARCHES",
            "Core states   /   5.15 million in Python and 35,947 in Rust",
            "Python also covers 13.6 million Lockstep states and 1,862 Rounds states.",
        ),
        (
            42.0,
            theme["teal"],
            theme["teal_soft"],
            "COMPARISON WITH THE MODEL AND BETWEEN DECODERS",
            "20,000 owner traces and 24 client or transcript cases",
            "Agreement in these cases does not establish general equivalence.",
        ),
        (
            23.5,
            theme["orange"],
            theme["orange_soft"],
            "FAULTS IN RUNNING PROCESSES",
            f"{fault_total:,} fault trials (Pipes, Unix, TCP, Zenoh) + {soak_calls/1e6:.1f}M soak calls",
            f"{data['coverage']['combined']['empty']:,} step schedules lack both a step report and a logged start.",
        ),
        (
            5.0,
            theme["green"],
            theme["green_soft"],
            "NETWORK SIMULATION WITH NEST",
            f"Two clients match {nest_tot['reference_spikes']/1e6:.2f} million reference spikes each",
            "216 whole-run references. The separate wall time target failed (G3).",
        ),
    ]

    for y, color, bg, heading, metric, detail in tiers:
        box = mpatches.FancyBboxPatch(
            (1.0, y),
            98.0,
            15.6,
            boxstyle="round,pad=0.3,rounding_size=1.4",
            facecolor=theme["card"],
            edgecolor=theme["border"],
            linewidth=1.0,
        )
        ax_r.add_patch(box)
        # Subtle top horizontal crown accent + geometric registration diamond (no thick left bar)
        ax_r.plot(
            [3.2, 24.0],
            [y + 15.6 + 0.29, y + 15.6 + 0.29],
            color=color,
            lw=2.1,
            solid_capstyle="round",
            zorder=4,
        )
        ax_r.scatter([4.1], [y + 12.4], marker="D", s=16, color=color, zorder=4)
        ax_r.text(6.4, y + 13.6, heading, fontsize=7.6, fontweight="bold", color=color, va="top")
        ax_r.text(3.8, y + 8.7, metric, fontsize=7.8, fontweight="bold", color=theme["ink"], va="top")
        ax_r.text(3.8, y + 4.1, detail, fontsize=7.7, color=theme["ink2"], va="top")

    ax_r.text(
        1.2,
        1.8,
        "Not tested here: multiple hosts, independent implementation or external review.",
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
        "Apple M4 Max · Median of three run medians · Different services. H5 and R1 failed: plain HTTP beat the Python pipe in two of three blocks at 1,788 spikes.",
        "Sources: comparison 6, layered baseline 1 and Zenoh 1 · A and C: spike array sizes, 12 bytes per spike, excluding envelopes. B: DIY line counts in parentheses.",
    )

    # Explicit non-overlapping panel boxes with generous gutter for Panel B's y-tick labels
    ax_a = fig.add_axes([0.048, 0.145, 0.265, 0.680])
    ax_b = fig.add_axes([0.440, 0.145, 0.245, 0.680])
    ax_c = fig.add_axes([0.742, 0.145, 0.242, 0.680])

    # ── Panel A: Protocol 6 with matching SHA-256 integrity ──
    c6 = data["comp6"]["configurations"]
    sizes = [0, 127, 1788, 87381]
    x = np.arange(len(sizes))
    size_labels = ["0 spikes\n(no array)", "1.5 KiB\n(127/call)", "21 KiB\n(1,788/call)", "1 MiB\n(87,381/call)"]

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
        ("Rust DIY L0 raw (16)", eq["diy-rs-pipe-l0-n0"]["median_us"], eq["diy-rs-pipe-l0-n1788"]["median_us"], theme["muted"]),
        ("Rust DIY L1 +SHA (39)", eq["diy-rs-pipe-l1-n0"]["median_us"], eq["diy-rs-pipe-l1-n1788"]["median_us"], theme["slate"]),
        (f"Rust DIY L2 +verdicts ({sloc['rust_diy']['cumulative']['L2']})", eq["diy-rs-pipe-l2-n0"]["median_us"], eq["diy-rs-pipe-l2-n1788"]["median_us"], theme["teal"]),
        (f"Rust DIY L3 +log ({sloc['rust_diy']['cumulative']['L3']})", eq["diy-rs-pipe-l3-n0"]["median_us"], eq["diy-rs-pipe-l3-n1788"]["median_us"], theme["purple"]),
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

    ax_b.barh(yb + h / 2, v0, height=h, color=cols_b, alpha=0.92, label="0 spikes/call", zorder=3)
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
        f"Rs Zenoh vs raw + SHA:\n0/call: +{ov0['delta_us']:.1f} µs ({ov0['ratio']:.2f}x)\n1 MiB: +{ov1m['delta_us']:.1f} µs ({ov1m['ratio']:.2f}x)",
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
        "Pipe calls on one computer   /   Revision study 3 and comparison 6",
        "How did latency change across ten revisions?",
        "A: 20 runs per build and language. The original curve excludes seven Python runs with a second parse. B: differences of three-block medians, not timed components.",
        "Sources: benchmarks/comparison/speed-by-revision/results-3/summary.json and benchmarks/comparison/results-6/analysis.json (commit c07127c).",
    )

    gs_left = fig.add_gridspec(2, 1, left=0.055, right=0.565, top=0.825, bottom=0.155, hspace=0.14, height_ratios=[2.3, 1.0])
    ax_top = fig.add_subplot(gs_left[0, 0])
    ax_bot = fig.add_subplot(gs_left[1, 0], sharex=ax_top)
    ax_r = fig.add_axes([0.675, 0.175, 0.305, 0.650])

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
        f"Rev 3 vs Rev 2\n+{py_med[3]-py_med[2]:.1f} µs",
        xy=(3, py_med[3]),
        xytext=(3.45, 41.0),
        fontsize=7.4,
        fontweight="bold",
        color=theme["red"],
        arrowprops=dict(arrowstyle="->", color=theme["red"], lw=1.05),
    )
    ax_top.annotate(
        f"Final / first Python median\n{py_med[-1] / py_med[0]:.3f}× selected · {data['controls']['full_python_ratio']:.3f}× all runs",
        xy=(9, py_med[-1]),
        xytext=(5.9, 22.5),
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
    ax_top.set_title("A   Median round trip with no spikes in the reply", fontsize=9.4, fontweight="bold", loc="left", pad=9, color=theme["ink"])
    ax_top.tick_params(labelbottom=False)
    ax_top.legend(loc="upper left", fontsize=7.4, frameon=True, facecolor=theme["card"], edgecolor=theme["border"], borderpad=0.4)

    # Lower panel: Python function calls per exchange
    style_axes(ax_bot, theme, grid_axis="y")
    bar_cols = [theme["slate"] if i < 3 else (theme["red"] if i < 8 else (theme["gold"] if i == 8 else theme["green"])) for i in range(len(commits))]
    ax_bot.bar(xs, py_calls, width=0.58, color=bar_cols, alpha=0.88, zorder=3)
    for xi, val in zip(xs, py_calls):
        ax_bot.text(xi, val + 8, f"{int(round(val))}", ha="center", va="bottom", fontsize=7.2, fontweight="bold", color=theme["ink"])
    ax_bot.set_ylim(0, 355)
    ax_bot.set_ylabel("Python calls\nper exchange", fontsize=8.2)
    ax_bot.set_xticks(xs)
    ax_bot.set_xticklabels(short_labels, fontsize=7.2)

    # ── Panel B: Protocol 6 Pipe Latency Breakdown (Integrity View) ──
    integ = data["comp6"]["integrity"]
    style_axes(ax_r, theme, grid_axis="x")

    # Group rows cleanly: Rust (4 sizes) then Python (4 sizes)
    order = [
        ("rust", 0, "Rust  0 spikes"),
        ("rust", 127, "Rust  127/call (1.5 KiB)"),
        ("rust", 1788, "Rust  1,788/call (21 KiB)"),
        ("rust", 87381, "Rust  87,381/call (1 MiB)"),
        ("python", 0, "Python  0 spikes"),
        ("python", 127, "Python  127/call (1.5 KiB)"),
        ("python", 1788, "Python  1,788/call (21 KiB)"),
        ("python", 87381, "Python  87,381/call (1 MiB)"),
    ]
    lookup = {(r["language"], r["spikes"]): r for r in integ}
    yr = np.arange(len(order))[::-1]

    # Rescale separately at each payload size.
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
            ax_r.text(100 - pp / 2, yi, f"{pp:.0f}%", va="center", ha="center", fontsize=6.9, fontweight="bold", color=theme["surface"])

    ax_r.axhline(3.5, color=theme["border"], linestyle="--", linewidth=0.9, zorder=2)
    ax_r.set_yticks(yr)
    ax_r.set_yticklabels([o[2] for o in order], fontsize=7.4)
    ax_r.set_xlim(0, 152)
    ax_r.set_xticks([0, 25, 50, 75, 100])
    ax_r.set_xticklabels(["0%", "25%", "50%", "75%", "100%"], fontsize=7.8)
    ax_r.set_xlabel("Share of NCP 2 call time (Protocol 6)", fontsize=8.4)
    ax_r.set_title("B   Differences between pipe measurements", fontsize=9.4, fontweight="bold", loc="left", pad=9, color=theme["ink"])
    ax_r.legend(
        loc="upper center",
        bbox_to_anchor=(0.38, -0.115),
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
    fig.text(.588, .136, f"{counts['logged']:,} of {counts['possible']:,} uncertain steps have logged starts.",
             fontsize=10, color=theme["purple"], weight="bold")
    starts = data["controls"]["starts"]
    fig.text(.588, .096, f"Last uncertain step, closure or timeout only (10, 12): {starts[True]:,} of {sum(starts.values()):,}.",
             fontsize=9, color=theme["ink"])
    fig.text(.588, .058, "A start can precede a failure. The log cannot prove completion.",
             fontsize=9, color=theme["ink"])
    return fig


def fig_nest(theme: dict[str, str], data: dict) -> plt.Figure:
    fig = plt.figure(figsize=(14.8, 5.7))
    add_header_footer(
        fig,
        theme,
        "Network simulations   /   NEST 3.10.0   /   Content study 5 and timing study 6",
        "Do the records agree, and how long does a step take?",
        "Both clients matched 216 whole-run references. This test could miss a spike in the wrong reply. The timing study used 774 separate runs.",
        "A   c07127c · One reference per trial.    B   93fa84a · Separately, 10,000 cells at 5 ms cost 264 µs extra per step by wall time. The 150 µs target failed (G3).",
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
        (0, "ncp2-rs", "NCP Rust", "s", "blue"),
        (-0.25, "ncp2-py", "NCP Python", "^", "orange"),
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
    missing = sum(sum((collections.Counter(a) - collections.Counter(b)).values())
                  for a, b in zip(recorded, delivered, strict=True))
    difference = sum(map(len, delivered)) - sum(map(len, recorded))
    return dict(local=recorded, peer=delivered, matches=matches, count=count, summary=summary, seed=seed,
                missing=missing, difference=difference)


def fig_music(theme: dict[str, str], data: dict) -> plt.Figure:
    sample = data["music"]
    fig = plt.figure(figsize=(14.8, 6.7))
    add_header_footer(
        fig, theme, "NEST 3.10.0 and MUSIC 1.2.1    /    spike trains    /    64 runs, 32 pairs of connection forms",
        "A similar spike count can hide the loss of entire channels",
        "Four NEST threads, channels 0 to 7 of 1,000. Each mark is one spike. "
        f"Over 2 s, totals differed by {abs(sample['difference'])} spikes, yet {sample['missing']:,} channel-time pairs were missing.",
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
            color = theme["teal"] if key == 3 else theme["orange"] if key == 7 else theme["muted"]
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
        fig, theme, "NEST 3.10.0    /    content protocol 6    /    NCP 4dc4746",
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
                                    "C   Sample time and read time"), strict=True):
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
    c.plot([0.10, 0.58], [6.94, 6.94], lw=5.5, solid_capstyle="butt", color=theme["blue"])
    c.text(0.76, 6.94, "Sample times", color=theme["ink"], fontsize=8.5, va="center")
    c.scatter(3.38, 6.94, marker="D", s=28, color=theme["orange"])
    c.text(3.64, 6.94, "Read time", color=theme["ink"], fontsize=8.5, va="center")
    c.text(.12, 1, "No voltage yet", color=theme["ink2"], fontsize=8.5, va="center")
    for ax, note in zip((a, b, c), (
        f"Reply 12 had {counts[:, 11].mean():.1f} spikes on average.\nThe spread is between seeds.",
        f"Both pairs total {observed.sum()}. The decision\nchanges only at reply 12.",
        "The meter first reports in reply 2.\nIt gives 200 samples from 0.1 to 1 ms.",
    ), strict=True):
        ax.text(0, -.26, note, ha="left", va="top", fontsize=9, transform=ax.transAxes,
                color=theme["ink2"], linespacing=1.4)
    return fig


def historical_controls() -> dict:
    """Rebuild the plotted medians and adverse comparisons from the pinned rows."""
    import check_timings as times
    from evidence_rows import decode, require

    times.inventory()
    for folder in times.PLANS:
        times.check(folder, *times.load(folder))
    times.revisions()
    _, runs, _ = times.load(times.SPEED)
    python = [r for r in runs if r["language"] == "python"]
    all_medians = {
        commit: median(r["median_us"] for r in python if r["commit"] == commit)
        for commit in ("c701f56", "3d9e213")
    }
    require(sum(bool(r.get("second_parse")) for r in python) == 7, "revision selection")
    ratio = all_medians["3d9e213"] / all_medians["c701f56"]
    require(round(ratio, 3) == .909, "all-run comparison")

    # H5 is about the plain Python controls, not the SHA arms in panel A.
    _, _, comparison = times.load("comparison/results-6")
    tested = {(c["faster"], c["slower"]) for c in comparison["hypotheses"]["H5"]["comparisons"]}
    require(tested == {
        (f"ncp2-python-python-pipe-n{n}", f"{control}-n{n}")
        for control in ("grpc-python-unix", "grpc-python-tcp", "http-python-tcp")
        for n in (0, 127, 1788)
    }, "H5 scope")

    # A retrospective subset of uncertain steps, not an extra experiment.
    # Use the final uncertain step only. Never include open, close or Zenoh.
    starts = collections.Counter()
    for number in (10, 12):
        for line in (ROOT / f"benchmarks/fault-campaign/results-{number}/trials.jsonl").read_bytes().splitlines():
            result = decode(line)["result"]
            steps = [(int(k), v) for k, v in result.get("views", {}).items()
                     if 1 <= int(k) <= 6 and v.endswith(":unknown")]
            if steps:
                k, verdict = max(steps)
                if verdict in ("ended:local.closed:unknown", "ended:local.timeout:unknown"):
                    starts[k in result["executed"]] += 1
    require(starts == {True: 982, False: 593}, "closure and timeout subset")
    return dict(full_python_ratio=ratio, starts=starts)


def electrical_data() -> dict:
    """Plot a held-out input and the registered sensitivity endpoint, not a synthetic trace."""
    study = ROOT / "benchmarks" / "nest-campaign" / "gap-owner"
    sys.path.insert(0, str(study))
    import replay

    if Path(replay.__file__).resolve() != study / "replay.py":
        raise RuntimeError("incorrect G1 reader")
    replay.hashes()
    sessions = set()
    with replay.gap_archive() as archive, TemporaryDirectory() as directory:
        cases = [replay.electrical(archive, "3.11.0", spec, sessions, Path(directory))
                 for spec in replay.settings()]
    replay.comparison(cases)
    selected = [(row, arms) for row, arms in cases if row["threads"] == 2]
    result, arms = selected[-1]
    if result["drive_pA"] != 230 or result["seed"] != 20261295:
        raise ValueError("expected the last reserved current")
    sample = {"summary": [row for row, _ in selected], "result": result}
    for name in ("disconnected", "stepped"):
        spikes = [s / 10 - replay.f64(b) for _, _, s, b in arms[name][0]]
        sample[name] = spikes, replay.values(arms[name], 2)
        if len(spikes) != 6 or len(sample[name][1]) != 990:
            raise ValueError("incorrect meter coverage or spike count")
    return sample


def fig_electrical(theme: dict[str, str], data: dict) -> plt.Figure:
    g = data["electrical"]
    fig = plt.figure(figsize=(12.8, 7.1))
    add_header_footer(
        fig, theme, "NCP 2 RC8   /   electrical coupling   /   NEST 3.11.0   /   two threads in one kernel",
        "Six spikes in each run, at different times",
        "At 230 pA, the last spike shifted from 92.3 to 95.8 ms. Both NCP owners matched direct NEST at every read.",
        "G1   ·   A–C: held-out input, seed 20261295   ·   A: follow-up observation   ·   D: five paired inputs   ·   No speed or solver accuracy claim.",
    )
    gs = fig.add_gridspec(2, 2, top=.803, bottom=.161, left=.105, right=.966,
                          width_ratios=[1.98, 1], height_ratios=[.75, 1.25], hspace=.58, wspace=.235)
    ax = fig.add_subplot(gs[0, 0])
    voltage = fig.add_subplot(gs[1, 0])
    for plot in (ax, voltage):
        style_axes(plot, theme, "x")
        plot.set_xlim(0, 100)
        plot.set_xticks(np.arange(0, 101, 10))
    ax.set_title("A    Cell 1 spike times (ms)", fontsize=11, loc="left", weight="bold", pad=9)
    ax.set(yticks=[1, 0], yticklabels=["No junction", "Connected"], ylim=(-.65, 1.65))
    ax.set_xticklabels([])
    voltage.set_title("B    Cell 2 never spiked, but its voltage changed", fontsize=11, loc="left", weight="bold", pad=9)
    voltage.set(xlabel="Simulated time (ms)", ylabel="Membrane voltage (mV)", ylim=(-69.86, -67.55))
    voltage.set_yticks([-69.6, -69.2, -68.8, -68.4, -68.0])
    direct, coupled = g["disconnected"][0], g["stepped"][0]
    for first, last in zip(direct, coupled, strict=True):
        ax.plot([first, last], [.80, .20], color=theme["axis"], lw=1.2)
    for arm, y, color, style, label in (("disconnected", 1, theme["blue"], "--", "No junction"),
                                       ("stepped", 0, theme["teal"], "-", "Connected")):
        times, values = g[arm]
        ax.vlines(times, y - .20, y + .20, color=color, linewidth=3)
        for time in times:
            ax.text(time, y + (.30 if y else -.30), f"{time:.1f}", ha="center",
                    va="bottom" if y else "top", color=color, fontsize=9, weight="bold")
        voltage.plot(np.arange(1, len(values) + 1) / 10, values, style, color=color, lw=1.8, label=label)
    voltage.legend(loc="upper left", ncols=2, frameon=False, fontsize=9)
    peak = g["result"]["peak_step"]
    voltage.annotate(f"Peak at {peak / 10:.1f} ms", xy=(peak / 10, g["stepped"][1][peak - 1]),
                     xytext=(70, -67.76), arrowprops=dict(arrowstyle="->", color=theme["ink2"]),
                     fontsize=9, color=theme["ink2"], ha="left")
    diagram = fig.add_subplot(gs[0, 1])
    diagram.set_title("C    NEST solves the coupling", fontsize=11, loc="left", weight="bold", pad=9)
    diagram.set(xlim=(0, 10), ylim=(0, 5))
    diagram.axis("off")
    for x, cell, drive in ((1.6, "Cell 1", "230 pA"), (8.4, "Cell 2", "0 pA")):
        diagram.add_patch(mpatches.FancyBboxPatch((x - 1.5, 1.75), 3, 2.63, boxstyle="round,pad=.05,rounding_size=.18",
                                                 facecolor=theme["teal_soft"], edgecolor=theme["teal"], lw=1.15))
        diagram.text(x, 3.54, cell, ha="center", va="center", fontsize=11, weight="bold", color=theme["teal"])
        diagram.text(x, 2.5, drive, ha="center", va="center", fontsize=9)
    for x, end, y in ((3.25, 6.75, 3.37), (6.75, 3.25, 2.72)):
        diagram.annotate("", (end, y), (x, y), arrowprops=dict(arrowstyle="-|>", lw=1.4, color=theme["ink2"]))
    diagram.text(5, .61, "Both directions · weight 0.5 each", color=theme["ink2"], ha="center", fontsize=9.6)
    table = fig.add_subplot(gs[1, 1])
    table.set_title("D    Peak voltage change in cell 2", fontsize=11, loc="left", weight="bold", pad=9)
    table.set(xlim=(0, 1), ylim=(-.15, 6.6))
    table.axis("off")
    for x, label in ((.015, "Cell 1 (pA)"), (.565, "Peak (mV)"), (.975, "At (ms)")):
        table.text(x, 5.97, label, ha="left" if x < .1 else "right", weight="bold", color=theme["ink2"], fontsize=9.3)
    for i, row in enumerate(g["summary"]):
        y = 5.11 - i * .9
        table.axhline(y + .49, lw=.7, color=theme["border"])
        if i == 4:
            table.axhspan(y - .43, y + .43, color=theme["teal_soft"], zorder=-1)
        labels = [str(row["drive_pA"]), f"{row['max_change_mV']:.3f}", f"{row['peak_step'] / 10:.1f}"]
        for x, text in zip((.015, .565, .975), labels, strict=True):
            table.text(x, y, text, va="center", ha="left" if x < .1 else "right", fontsize=10.5,
                       color=theme["teal"] if i == 4 else theme["ink"], weight="bold" if i == 4 else "normal")
    table.text(.015, .12, "Absolute difference from the no-junction run.", fontsize=8.6, color=theme["ink2"])
    fig.text(.105, .069, "The meter reported through 99 ms of the 100 ms run.",
             fontsize=9.0, color=theme["ink2"])
    return fig


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "docs" / "figures" / "ncp2")
    parser.add_argument("--preview-png", type=Path, default=None)
    parser.add_argument("--check", action="store_true", help="regenerate in a temporary directory and compare")
    args = parser.parse_args()

    sys.path.insert(0, str(ROOT / "benchmarks"))
    sys.path.insert(0, str(ROOT / "benchmarks/nest-campaign/step-replay"))
    from analyze import example
    from coverage_ncp2 import totals
    data = {
        "reply_sample": example(),
        "electrical": electrical_data(),
        "coverage": totals(),
        "controls": historical_controls(),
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
        ("ncp2-gap-voltage", fig_electrical),
    ]

    if set(DESCRIPTIONS) != {name for name, _ in generators}:
        raise ValueError("figure description inventory")
    with TemporaryDirectory() as tmp:
        target = Path(tmp) if args.check else args.out
        for theme_name, theme in THEMES.items():
            apply_theme(theme)
            for name, fn in generators:
                save_figure(fn(theme, data), target, name, theme_name, args.preview_png)
        if args.check:
            def images(directory):
                return {f.name: f.read_bytes() for f in directory.glob("ncp2-*.svg")}

            if images(target) != images(args.out):
                raise SystemExit("figure inventory or SVG bytes differ; check inputs and plotting packages")
        print(f"{'verified' if args.check else 'wrote'} {len(generators) * len(THEMES)} figures in {args.out}")


if __name__ == "__main__":
    main()
