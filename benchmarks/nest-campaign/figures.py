#!/usr/bin/env python3
"""Draw the figures of protocol 5 of the NEST campaign from its analysis.

Usage: figures.py RESULTS_DIR

Reads RESULTS_DIR/analysis.json, written by analyze4.py, and writes four SVG files to
RESULTS_DIR/figures: overhead_{light,dark}.svg for part D1 at Δ = 1 ms and spikes_{light,dark}.svg
for part D4. Each point is the median over the three blocks of a run's median overhead per
exchange; each bar spans the smallest and the largest block value. The descriptions in the files
are computed from the same numbers. Needs matplotlib (the versions in
../comparison/requirements.txt). The SVG files are deterministic.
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
from matplotlib.ticker import FuncFormatter, LogLocator, NullFormatter  # noqa: E402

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
        "red": "#743E37",
        "slate": "#596A73",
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
        "red": "#DE787A",
        "slate": "#94A8B8",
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

# Arm, label, colour role, marker, filled. Colour, shape, and fill together identify an arm.
ARMS = [
    ("chunked-pipe", "Raw round trip (no protocol)", "slate", "D", False),
    ("ncp2-rs", "NCP 2 · Rust host", "blue", "o", True),
    ("ncp2-py", "NCP 2 · Python host", "orange", "s", True),
    ("ncp-rs-1.0.1", "NCP 1.0.1 · Rust host", "purple", "o", False),
    ("ncp-py-1.0.1", "NCP 1.0.1 · Python host", "red", "s", False),
]
OFFSETS = [-0.24, -0.12, 0.0, 0.12, 0.24]
X_LIMITS = (5, 3200)
WIDTH = 9.4
KICKER_SIZE, SMALL, BASE, TITLE = 8.4, 9.2, 9.8, 13.8
# The record that the figures show; main() sets both from the schedule.
SOURCE = ""
KICKER = "NCP 2.0 · NEST CAMPAIGN"


def style(theme: dict) -> None:
    plt.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": _configure_fonts(),
            "font.size": BASE,
            "svg.fonttype": "path",
            "svg.hashsalt": "ncp2-nest-campaign-v3",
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
            "ytick.labelsize": BASE,
            "axes.titlecolor": theme["ink"],
            "axes.titlesize": TITLE,
            "axes.titleweight": "bold",
            "axes.linewidth": 0.8,
        }
    )


def marker_style(theme: dict, role: str, marker: str, filled: bool) -> dict:
    colour = theme[role]
    return {
        "marker": marker,
        "markersize": 7.0,
        "markeredgewidth": 1.6,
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


def rows_of(analysis: dict, part: str, delta: float | None) -> list[dict]:
    rows = [
        entry
        for entry in analysis["step_measures"].values()
        if entry["part"] == part and entry["network"] == "brunel" and (delta is None or entry["delta_ms"] == delta)
    ]
    return sorted(rows, key=lambda e: (e["n"], e["delta_ms"], e["threads"]))


def span(rows: list[dict], arm: str) -> str:
    """The smallest and the largest median of an arm over the rows, in whole µs."""
    values = [entry["overhead_median_us"][arm]["median"] for entry in rows if arm in entry["overhead_median_us"]]
    low, high = (int(value + 0.5) for value in (min(values), max(values)))
    return f"{low:,} to {high:,} µs"


def draw(rows: list[dict], suffix: str, theme: dict, path: Path, title: str, description: str, label) -> None:
    style(theme)
    subtitle = (
        "Each marker is the median of three randomized blocks, and its horizontal bar spans the block values. "
        "Lower is faster: the coupling time added per exchange."
    )
    lines, source = textwrap.wrap(subtitle, 106), textwrap.wrap(SOURCE, 112)
    top = 0.68 + 0.19 * len(lines) + 0.14  # inches: kicker, title, and subtitle
    foot = 0.22 + 0.18 * len(source)  # the source
    legend = 0.88  # two rows of card-framed legend
    height = top + 0.64 * len(rows) + 0.80 + legend + foot
    figure, axis = plt.subplots(figsize=(WIDTH, height))
    for position, entry in enumerate(rows):
        y = len(rows) - 1 - position
        if position % 2 == 1:
            axis.axhspan(y - 0.48, y + 0.48, facecolor=theme["card"], edgecolor="none", alpha=0.55, zorder=0)
        for (arm, _, role, marker, filled), offset in zip(ARMS, OFFSETS):
            value = entry["overhead_median_us"].get(arm + suffix)
            if value is None:
                continue
            axis.errorbar(
                value["median"],
                y + offset,
                xerr=[[value["median"] - value["min"]], [value["max"] - value["median"]]],
                fmt="none",
                ecolor=theme[role],
                elinewidth=1.8,
                capsize=0,
                zorder=3,
            )
            axis.plot(value["median"], y + offset, linestyle="none", zorder=4,
                      **marker_style(theme, role, marker, filled))
        if any(entry["overhead_median_us"].get(arm + suffix) is None for arm, *_ in ARMS):
            # Placed where the NCP 1.0.1 points of the other rows are, so it overlaps no point.
            axis.text(
                1050,
                y + 0.04,
                "NCP 1.0.1 not run:\nsome steps exceed 64 KiB frame limit",
                ha="center",
                va="center",
                fontsize=SMALL - 0.6,
                linespacing=1.2,
                color=theme["red"],
                bbox=dict(boxstyle="round,pad=0.35", facecolor=theme["card"], edgecolor=theme["red"], lw=0.9),
                zorder=5,
            )
    axis.set_yticks(range(len(rows)))
    axis.set_yticklabels([label(entry) for entry in reversed(rows)])
    axis.set_ylim(-0.55, len(rows) - 0.45)
    axis.set_xscale("log")
    axis.set_xlim(*X_LIMITS)
    axis.xaxis.set_major_locator(LogLocator(base=10, subs=(1.0, 2.0, 5.0)))
    axis.xaxis.set_minor_formatter(NullFormatter())
    axis.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:,.0f}"))
    axis.set_xlabel("Time added by coupling per exchange (µs, log scale)")
    axis.grid(axis="x", which="major", color=theme["grid"], linewidth=0.75)
    axis.set_axisbelow(True)
    for side in ("top", "right", "left"):
        axis.spines[side].set_visible(False)
    axis.tick_params(axis="y", length=0)
    handles = [
        Line2D([], [], linestyle="none", label=name, **marker_style(theme, role, marker, filled))
        for _, name, role, marker, filled in ARMS
    ]
    # Three columns, filled column by column: the raw round trip, then NCP 2, then NCP 1.0.1.
    handles.insert(1, Line2D([], [], linestyle="none", marker="none", label=" "))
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
    figure.legend(
        handles=handles,
        loc="lower left",
        bbox_to_anchor=(x0, (foot + 0.06) / height),
        ncol=3,
        frameon=True,
        facecolor=theme["card"],
        edgecolor=theme["border"],
        fontsize=SMALL - 0.2,
        handletextpad=0.4,
        columnspacing=1.5,
        borderpad=0.45,
    )
    figure.tight_layout(rect=(0, (foot + legend) / height, 1, 1 - top / height))
    save(figure, path, title, description)


def main() -> None:
    results = Path(sys.argv[1])
    analysis = json.loads((results / "analysis.json").read_text())
    if analysis["protocol"] not in ("PROTOCOL-5.md", "PROTOCOL-6.md"):
        sys.exit(f"figures.py draws protocol 5 or 6, not {analysis['protocol']}")
    schedule = json.loads((results / "schedule.json").read_text())
    global SOURCE, KICKER
    is_p6 = schedule.get("protocol") == "PROTOCOL-6.md"
    if is_p6:
        KICKER = f"NCP 2.0 · NEST Campaign · Protocol 6 (Dec 2026 SDKs, {schedule['commit'][:7]})"
        SOURCE = (
            f"NEST campaign, protocol 6, {schedule['created_utc'][:10]}, one laptop (Apple M4 Max). "
            f"December 2026 hardened and optimized rev-7 SDKs (commit {schedule['commit'][:7]}). Values: {results.name}/summary.md."
        )
    else:
        KICKER = f"NCP 2.0 · NEST Campaign · Protocol 5 (Pre-Rev-3, {schedule['commit'][:7]})"
        SOURCE = (
            f"NEST campaign, protocol 5, {schedule['created_utc'][:10]}, one laptop (Apple M4 Max). NCP 2 SDKs of commit "
            f"{schedule['commit'][:7]}, before revision 3. Values: {results.name}/summary.md."
        )
    out = results / "figures"
    out.mkdir(exist_ok=True)
    d1 = rows_of(analysis, "D1", 1.0)
    d4 = rows_of(analysis, "D4", None)
    note = "Each point is the median of three blocks; its bar spans the block values."
    d1_text = (
        "Brunel network with 1,000 and 10,000 neurons on 1, 4, and 8 NEST threads, one exchange after every "
        f"1 ms of simulated time. NCP 2 adds {span(d1, 'ncp2-rs')} with a Rust host and {span(d1, 'ncp2-py')} "
        f"with a Python host. NCP 1.0.1 adds {span(d1, 'ncp-rs-1.0.1')} and {span(d1, 'ncp-py-1.0.1')}. "
        f"A raw round trip without a protocol takes {span(d1, 'chunked-pipe')}. {note}"
    )
    d4_text = (
        "Brunel network on 4 NEST threads; each exchange returns the spikes of its step. "
        f"NCP 2 adds {span(d4, 'ncp2-rs-spikes')} with a Rust host and {span(d4, 'ncp2-py-spikes')} with a "
        f"Python host. NCP 1.0.1 adds {span(d4, 'ncp-rs-1.0.1-spikes')} and {span(d4, 'ncp-py-1.0.1-spikes')}; "
        "with 10,000 neurons at 5 ms it was not run, because some steps exceed its 64 KiB frame. "
        f"A raw round trip without a protocol takes {span(d4, 'chunked-pipe-spikes')}. {note}"
    )
    for name, theme in THEMES.items():
        draw(
            d1,
            "",
            theme,
            out / f"overhead_{name}.svg",
            "Time that the coupling adds to each 1 ms step of a NEST network",
            d1_text,
            lambda e: f"{e['n']:,} neurons, {e['threads']} thread{'s' if e['threads'] > 1 else ''}",
        )
        draw(
            d4,
            "-spikes",
            theme,
            out / f"spikes_{name}.svg",
            "Time that the coupling adds when each step returns its spikes",
            d4_text,
            lambda e: f"{e['n']:,} neurons, {e['delta_ms']:g} ms steps",
        )
    print(d1_text)
    print(d4_text)


if __name__ == "__main__":
    main()
