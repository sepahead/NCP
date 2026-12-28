#!/usr/bin/env python3
"""Draw the figures of the multi-agent benchmark from analysis.json.

Usage: figures.py RESULTS_DIR

Writes RESULTS_DIR/figures/{fanout,rounds,mpi}_{light,dark}.svg. Each point is the median of the
block medians of one configuration; its bar spans the smallest and the largest block median.
Needs matplotlib (../comparison/requirements.txt).
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import textwrap
from html import escape
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
from matplotlib import font_manager  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
import matplotlib.patches as mpatches  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import FixedLocator, FuncFormatter, LogLocator, NullFormatter  # noqa: E402

# Canonical Bāgh-e Sepahr / Haft-Rang Modernism palette (matches scripts/gen_ncp2_figures.py and benchmarks/comparison/analyze.py).
THEMES = {
    "light": {
        "surface": "#F7F3E9",
        "plot": "#FCFBF7",
        "card": "#EFE9DB",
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
        "orange": "#9A4A28",
        "teal": "#1F6968",
        "purple": "#58488A",
        "gold": "#916400",
        "green": "#187052",
        "slate": "#596A73",
        "red": "#743E37",
        "accent": "#1F3F60",
        "other": "#596A73",
        "floor": "#596A73",
    },
    "dark": {
        "surface": "#0D1826",
        "plot": "#111E2F",
        "card": "#142336",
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
        "orange": "#E29268",
        "teal": "#4EC6C2",
        "purple": "#A99BE0",
        "gold": "#E5BA48",
        "green": "#4BD19E",
        "slate": "#94A8B8",
        "red": "#DE787A",
        "accent": "#6FA8DC",
        "other": "#94A8B8",
        "floor": "#94A8B8",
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
SESSIONS = (1, 4, 16, 64, 256)
# Mode, label, colour role, marker, filled, line style. Colour, shape, fill, and line together
# identify a mode, so the figure does not depend on colour alone.
MODES = [
    ("all", "call_all (one thread)", "blue", "o", True, "-"),
    ("split", "8 threads, each with call_all", "teal", "^", False, "--"),
    ("pool", "one thread per session", "purple", "s", True, "-"),
    ("sequential", "sequential (one call after another)", "red", "v", False, ":"),
    ("raw", "raw pipes (no protocol floor)", "slate", "D", False, "-."),
]


WIDTH = 9.4
KICKER_SIZE, SMALL, BASE, PANEL, TITLE = 8.4, 9.2, 9.8, 10.8, 13.8
# The record that the figures show; main() sets both from the schedule.
SOURCE = ""
KICKER = "NCP 2.0 · MULTI-AGENT BENCHMARK"


def framed(subtitle: str, panels: float, legend_rows: int, *args, **kwargs):
    """A figure with room for kicker, title, and subtitle at top, and legend and source at bottom."""
    lines, source = textwrap.wrap(subtitle, 106), textwrap.wrap(SOURCE, 112)
    top = 0.68 + 0.19 * len(lines) + 0.14
    foot = 0.22 + 0.18 * len(source)
    legend = (0.38 * legend_rows + 0.14) if legend_rows else 0.0
    figure, axes = plt.subplots(*args, figsize=(WIDTH, top + panels + legend + foot), **kwargs)
    return figure, axes, (top, foot, legend, lines, source)


def finish(figure, theme: dict, title: str, geometry: tuple, handles=None, ncol: int = 3) -> None:
    top, foot, legend, lines, source = geometry
    height = figure.get_figheight()
    x0 = 0.16 / WIDTH
    w_pt = WIDTH * 72.0
    h_pt = height * 72.0
    figure.add_artist(
        mpatches.Rectangle(
            (x0, 1 - 0.12 / height - 9.0 / h_pt),
            2.4 / w_pt,
            9.0 / h_pt,
            transform=figure.transFigure,
            facecolor=theme["kicker_bar"],
            edgecolor="none",
        )
    )
    figure.text(x0 + 6.5 / w_pt, 1 - 0.12 / height, KICKER.upper(), ha="left", va="top", fontsize=KICKER_SIZE,
                fontweight="bold", color=theme["kicker"])
    figure.text(x0, 1 - 0.34 / height, title, ha="left", va="top", fontsize=TITLE, fontweight="bold",
                color=theme["title"])
    figure.text(x0, 1 - 0.68 / height, "\n".join(lines), ha="left", va="top", fontsize=BASE,
                color=theme["ink2"], linespacing=1.35)
    rule_y = (0.18 + 0.18 * len(source)) / height
    figure.add_artist(
        Line2D((x0, 1 - x0), (rule_y, rule_y), transform=figure.transFigure, color=theme["border"], linewidth=0.7)
    )
    figure.text(x0, 0.10 / height, "\n".join(source), ha="left", va="bottom", fontsize=SMALL - 0.6,
                color=theme["muted"], linespacing=1.3)
    if handles:
        figure.legend(
            handles=handles,
            loc="lower left",
            bbox_to_anchor=(x0, (foot + 0.06) / height),
            ncol=ncol,
            frameon=True,
            facecolor=theme["card"],
            edgecolor=theme["border"],
            fontsize=SMALL - 0.2,
            columnspacing=1.3,
            borderpad=0.45,
        )
    figure.tight_layout(rect=(0, (foot + legend) / height, 1, 1 - top / height), h_pad=1.4, w_pad=1.6)


def style(theme: dict) -> None:
    plt.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": _configure_fonts(),
            "font.size": BASE,
            "svg.fonttype": "path",
            "svg.hashsalt": "ncp2-multi-agent-v3",
            "figure.facecolor": theme["surface"],
            "axes.facecolor": theme["plot"],
            "savefig.facecolor": theme["surface"],
            "text.color": theme["ink"],
            "axes.labelcolor": theme["ink2"],
            "axes.edgecolor": theme["axis"],
            "axes.labelsize": BASE,
            "xtick.color": theme["ink2"],
            "xtick.labelsize": SMALL,
            "ytick.color": theme["ink2"],
            "ytick.labelsize": SMALL,
            "axes.titlecolor": theme["ink"],
            "axes.titlesize": PANEL,
            "axes.titleweight": "bold",
            "axes.linewidth": 0.8,
        }
    )


def marker_style(theme: dict, role: str, marker: str, filled: bool) -> dict:
    colour = theme[role]
    return {
        "marker": marker,
        "markersize": 6.8,
        "markeredgewidth": 1.5,
        "color": colour,
        "markerfacecolor": colour if filled else theme["plot"],
        "markeredgecolor": colour,
    }


def save(figure, path: Path, title: str, description: str) -> None:
    figure.savefig(path, format="svg", metadata={"Date": None, "Creator": None})
    plt.close(figure)
    text = path.read_text()
    start = text.index("<svg")
    end = text.index(">", start)
    head = text[start:end].replace("<svg", '<svg role="img" aria-labelledby="title desc"', 1)
    text = (
        text[:start] + head + ">\n" + f'<title id="title">{escape(title)}</title>\n'
        f'<desc id="desc">{escape(description)}</desc>' + text[end + 1 :]
    )
    path.write_text(text)


def log_axes(axis, theme: dict, xlabel: str | None, ylabel: str | None) -> None:
    axis.set_xscale("log", base=2)
    axis.xaxis.set_major_locator(FixedLocator(SESSIONS))
    axis.xaxis.set_minor_formatter(NullFormatter())
    axis.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:,.0f}"))
    axis.set_yscale("log")
    axis.yaxis.set_major_locator(LogLocator(base=10, subs=(1.0, 3.0)))
    axis.yaxis.set_minor_formatter(NullFormatter())
    axis.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:,.0f}"))
    axis.grid(which="major", color=theme["grid"], linewidth=0.6)
    axis.set_axisbelow(True)
    for side in ("top", "right"):
        axis.spines[side].set_visible(False)
    if xlabel:
        axis.set_xlabel(xlabel)
    if ylabel:
        axis.set_ylabel(ylabel)


def series(
    axis, theme: dict, points: list[tuple[float, dict]], role: str, marker: str, filled: bool, line: str
) -> None:
    """Points (x, configuration), with their block ranges, joined by a line."""
    points = [(x, entry) for x, entry in points if entry and "statistic_us" in entry]
    if not points:
        return
    xs = [x for x, _ in points]
    ys = [entry["statistic_us"] for _, entry in points]
    colour = theme[role]
    axis.plot(xs, ys, linestyle=line, linewidth=2.3 if role == "blue" and line == "-" else 1.7, color=colour, zorder=3)
    for x, entry in points:
        low, high = entry["range_us"]
        axis.plot([x, x], [low, high], color=colour, linewidth=1.5, zorder=3)
    axis.plot(xs, ys, linestyle="none", zorder=4, **marker_style(theme, role, marker, filled))


def fanout(configs: dict, theme: dict, path: Path) -> None:
    style(theme)
    figure, axes, geometry = framed(
        "A round sends one request to each of N owners and waits for every response. Each point is the "
        "median of three block medians, and its bar spans them; both axes are logarithmic.",
        5.6, 2, 2, 2, sharex=True,
    )
    for row, wait_us in enumerate((0, 1000)):
        for column, host in enumerate(("rust", "python")):
            axis = axes[row][column]
            for mode, _, role, marker, filled, line in MODES:
                points = [(n, configs.get(f"F-{host}-{mode}-n{n}-w{wait_us}")) for n in SESSIONS]
                series(axis, theme, points, role, marker, filled, line)
            log_axes(
                axis,
                theme,
                "owners (N)" if row == 1 else None,
                "time of one round (µs)" if column == 0 else None,
            )
            wait = "answer at once" if wait_us == 0 else "wait 1 ms first"
            axis.set_title(f"{host.capitalize()} host, owners {wait}", loc="left")
    handles = [
        Line2D(
            [],
            [],
            linestyle=line,
            color=theme[role],
            linewidth=2.2 if role == "blue" and line == "-" else 1.7,
            label=label,
            **{k: v for k, v in marker_style(theme, role, marker, filled).items() if k != "color"},
        )
        for _, label, role, marker, filled, line in MODES
    ]
    finish(figure, theme, "One Host and N Owners: Fan-Out Round Latency", geometry, handles, ncol=3)
    save(
        figure,
        path,
        "One host and N owners: the time of one round",
        "Four panels: a Rust host and a Python host, with owners that answer at once or wait 1 ms. Each shows "
        "the median time of one round, one request to each of 1 to 256 owners, for call_all, eight threads "
        "that each use call_all, one thread for each session, one call after another, and plain pipes "
        "without a protocol. Bars span the three block medians.",
    )


def rounds(configs: dict, hypotheses: dict, theme: dict, path: Path) -> None:
    style(theme)
    has_rust = any(f"R-rust-rounds-n{n}" in configs for n in SESSIONS)
    figure, axis, geometry = framed(
        "N agents share one owner; in each round, every agent sends one request. Each point is the "
        "median of three block medians, and its bar spans them; both axes are logarithmic.",
        3.8 if has_rust else 3.4,
        3 if has_rust else 2,
    )
    same = "the same final state in every run" if hypotheses["R2"]["holds"] else "final states as analyzed"
    differ = "final states that differ between runs" if hypotheses["R3"]["holds"] else "final states as analyzed"
    arms = [
        ("rounds", f"Python Rounds (fixed order): {same}", "blue", "o", True, "-"),
    ]
    if has_rust:
        rs_same = (
            "identical final state to Python, 2.1-4.0x faster"
            if hypotheses.get("R6", {}).get("holds")
            else "fixed order"
        )
        arms.append(("rust-rounds", f"Rust Rounds (fixed order): {rs_same}", "teal", "^", True, "-"))
    arms.append(("arrival", f"Python order of arrival: {differ}", "orange", "s", False, "--"))
    for mode, _, role, marker, filled, line in arms:
        series(axis, theme, [(n, configs.get(f"R-{mode}-n{n}")) for n in SESSIONS], role, marker, filled, line)
    log_axes(axis, theme, "agents (N)", "time of one round (µs)")
    handles = [
        Line2D(
            [],
            [],
            linestyle=line,
            color=theme[role],
            linewidth=2.2 if role in ("blue", "teal") else 1.8,
            label=label,
            **{k: v for k, v in marker_style(theme, role, marker, filled).items() if k != "color"},
        )
        for _, label, role, marker, filled, line in arms
    ]
    finish(figure, theme, "N Agents Sharing One Owner: Rounds vs Order of Arrival", geometry, handles, ncol=1)
    save(
        figure,
        path,
        "N agents and one owner: rounds and the order of arrival",
        "The median time of one round with 1 to 256 agents that share one Python owner, which applies "
        "their requests in rounds, in a fixed order, or each request when it arrives. Bars span the three "
        "block medians.",
    )


def mpi(configs: dict, theme: dict, path: Path) -> None:
    style(theme)
    figure, axes, geometry = framed(
        "An owner made of 1, 2, 4, or 8 MPI ranks serves the session from rank 0; no MPI is the same owner "
        "without MPI. Each point is the median of three block medians, and its bar spans them.",
        3.0, 0, 1, 3,
    )
    labels = ["no MPI", "1", "2", "4", "8"]
    for axis, (spikes, name) in zip(
        axes,
        (
            (0, "0 spikes/call (~16 B)"),
            (1788, "1,788 spikes/call (21 KiB)"),
            (87381, "87,381 spikes/call (1 MiB)"),
        ),
        strict=True,
    ):
        for x, ranks in enumerate((0, 1, 2, 4, 8)):
            entry = configs.get(f"M-ranks{ranks}-spikes{spikes}")
            if not entry or "statistic_us" not in entry:
                continue
            role = "slate" if ranks == 0 else "blue"
            colour = theme[role]
            low, high = entry["range_us"]
            axis.plot([x, x], [low, high], color=colour, linewidth=1.8, zorder=3)
            axis.plot([x], [entry["statistic_us"]], linestyle="none", zorder=4,
                      **marker_style(theme, role, "o", filled=(ranks != 0)))
        axis.set_xticks(range(5))
        axis.set_xticklabels(labels)
        axis.set_xlim(-0.6, 4.6)
        tops = [
            configs[f"M-ranks{r}-spikes{spikes}"]["range_us"][1]
            for r in (0, 1, 2, 4, 8)
            if f"M-ranks{r}-spikes{spikes}" in configs
        ]
        axis.set_ylim(0, 1.15 * max(tops) if tops else 1)  # room above the highest bar
        axis.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:,.0f}"))
        axis.grid(axis="y", color=theme["grid"], linewidth=0.7)
        axis.set_axisbelow(True)
        for side in ("top", "right"):
            axis.spines[side].set_visible(False)
        axis.set_title(name, loc="left", fontsize=PANEL - 0.5)
        axis.set_xlabel("MPI ranks")
    axes[0].set_ylabel("Median call time (µs)")
    finish(figure, theme, "Rank-0 Owner of an MPI Program: Call Latency by Payload Size", geometry)
    save(
        figure,
        path,
        "The rank-0 owner of an MPI program: the time of one call",
        "Three panels, for 0, 1788, and 87381 spikes per call. Each shows the median time of one call to "
        "an owner without MPI and to an owner made of 1, 2, 4, or 8 MPI ranks that serves the session "
        "from rank 0. Bars span the three block medians.",
    )


def main() -> None:
    results = Path(sys.argv[1])
    analysis = json.loads((results / "analysis.json").read_text())
    configs, hypotheses = analysis["configurations"], analysis["hypotheses"]
    schedule = json.loads((results / "schedule.json").read_text())
    global SOURCE, KICKER
    is_p2 = schedule.get("protocol") == "PROTOCOL-2.md"
    if is_p2:
        KICKER = f"NCP 2.0 · Multi-Agent Benchmark · Protocol 2 (Dec 2026 SDKs, {schedule['commit'][:7]})"
        SOURCE = (
            f"Multi-agent benchmark, protocol 2, {schedule['created_utc'][:10]}, one laptop (Apple M4 Max). "
            f"December 2026 hardened and optimized rev-7 SDKs (commit {schedule['commit'][:7]}). Values: {results.name}/summary.md."
        )
    else:
        KICKER = f"NCP 2.0 · Multi-Agent Benchmark · Pre-Rev-3 ({schedule['commit'][:7]})"
        SOURCE = (
            f"Multi-agent benchmark, {schedule['created_utc'][:10]}, one laptop (Apple M4 Max). NCP 2 SDKs of commit "
            f"{schedule['commit'][:7]}, before revision 3. Values: {results.name}/summary.md."
        )
    out = results / "figures"
    out.mkdir(exist_ok=True)
    for name, theme in THEMES.items():
        fanout(configs, theme, out / f"fanout_{name}.svg")
        rounds(configs, hypotheses, theme, out / f"rounds_{name}.svg")
        mpi(configs, theme, out / f"mpi_{name}.svg")
    print(f"figures written to {out}")


if __name__ == "__main__":
    main()
