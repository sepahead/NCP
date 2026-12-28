#!/usr/bin/env python3
"""Analyze the comparison benchmark (see PROTOCOL.md, section 9, and PROTOCOL-2.md).

Usage: analyze.py RESULTS_DIR [--figures DIR]

Reads RESULTS_DIR/runs.jsonl, RESULTS_DIR/schedule.json, and RESULTS_DIR/validity.json. Writes
RESULTS_DIR/analysis.json (statistics and hypothesis results), RESULTS_DIR/summary.md (the same
values as tables), and four figures, each in a light and a dark version, into DIR (default
RESULTS_DIR/figures). For protocol 2 it adds R1 to R3, the arms with the integrity check of NCP 2,
and a fifth figure. The output is deterministic: the same input gives the same bytes.
Needs numpy and matplotlib (requirements.txt).
"""

from __future__ import annotations

import argparse
import json
import shutil
import statistics
import subprocess
import textwrap
from pathlib import Path
from xml.sax.saxutils import escape

import matplotlib

matplotlib.use("Agg")
from matplotlib import font_manager  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
import matplotlib.patches as mpatches  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import FuncFormatter, LogLocator, NullFormatter  # noqa: E402

SPIKES = (0, 127, 1788, 87381)
NCP1_SPIKES = (0, 127, 1788)
PAIRS = (("rust", "rust"), ("rust", "python"), ("python", "rust"), ("python", "python"))
SPIKE_LABEL = {0: "N = 0", 127: "N = 127", 1788: "N = 1788", 87381: "N = 87381 (1 MiB)"}
PANEL_SPIKE_LABEL = {
    0: "0 spikes/call\n(~16 B)",
    127: "127 spikes/call\n(1.5 KiB)",
    1788: "1,788 spikes/call\n(21 KiB)",
    87381: "87,381 spikes/call\n(1 MiB)",
}
INLINE_SPIKE_LABEL = {
    0: "0 spikes/call (~16 B)",
    127: "127 spikes/call (1.5 KiB)",
    1788: "1,788 spikes/call (21 KiB)",
    87381: "87,381 spikes/call (1 MiB)",
}
LANGUAGE = {"rust": "Rust", "python": "Python"}

# Arms in drawing order (top to bottom) for each language, with their labels.
TIERS = {
    "rust": [
        ("ncp2-rust-rust-pipe", "NCP 2, pipe"),
        ("ncp2-rust-rust-pipe-nocheck", "NCP 2, pipe, no digest check"),
        ("ncp2-rust-rust-unix", "NCP 2, Unix socket"),
        ("ncp2-rust-rust-tcp", "NCP 2, TCP"),
        ("ncp1-rust-rust-pipe", "NCP 1.0.1, pipe"),
        ("grpc-rust-tcp", "gRPC (tonic), TCP"),
        ("zenoh-rust-tcp", "Zenoh, TCP"),
        ("raw-rust-pipe", "Raw pipe, no protocol"),
    ],
    "python": [
        ("ncp2-python-python-pipe", "NCP 2, pipe"),
        ("ncp2-python-python-pipe-nocheck", "NCP 2, pipe, no digest check"),
        ("ncp2-python-python-unix", "NCP 2, Unix socket"),
        ("ncp2-python-python-tcp", "NCP 2, TCP"),
        ("ncp1-python-python-pipe", "NCP 1.0.1, pipe"),
        ("grpc-python-unix", "gRPC (grpcio), Unix socket"),
        ("grpc-python-tcp", "gRPC (grpcio), TCP"),
        ("zmq-python-ipc", "ZeroMQ, ipc"),
        ("zmq-python-tcp", "ZeroMQ, TCP"),
        ("http-python-tcp", "HTTP/1.1, TCP"),
        ("zenoh-python-tcp", "Zenoh, TCP"),
        ("raw-python-pipe", "Raw pipe, no protocol"),
    ],
}

# Protocol 2: the NCP 2 arms against the other arms with the same integrity check (SHA-256 at both ends).
INTEGRITY_TIERS = {
    "rust": [
        ("ncp2-rust-rust-pipe", "NCP 2, pipe"),
        ("ncp2-rust-rust-unix", "NCP 2, Unix socket"),
        ("ncp2-rust-rust-tcp", "NCP 2, TCP"),
        ("grpc-rust-unix-sha256", "gRPC (tonic), Unix socket + SHA-256"),
        ("grpc-rust-tcp-sha256", "gRPC (tonic), TCP + SHA-256"),
        ("zenoh-rust-tcp-sha256", "Zenoh, TCP + SHA-256"),
        ("raw-rust-pipe-sha256", "Raw pipe + SHA-256"),
    ],
    "python": [
        ("ncp2-python-python-pipe", "NCP 2, pipe"),
        ("ncp2-python-python-unix", "NCP 2, Unix socket"),
        ("ncp2-python-python-tcp", "NCP 2, TCP"),
        ("grpc-python-unix-sha256", "gRPC (grpcio), Unix socket + SHA-256"),
        ("grpc-python-tcp-sha256", "gRPC (grpcio), TCP + SHA-256"),
        ("zmq-python-ipc-sha256", "ZeroMQ, ipc + SHA-256"),
        ("zmq-python-tcp-sha256", "ZeroMQ, TCP + SHA-256"),
        ("http-python-tcp-sha256", "HTTP/1.1, TCP + SHA-256"),
        ("zenoh-python-tcp-sha256", "Zenoh, TCP + SHA-256"),
        ("raw-python-pipe-sha256", "Raw pipe + SHA-256"),
    ],
}
# Protocol 2: arms that protocol 1 did not have, for the tables.
NEW_ARMS = {
    "rust": [("grpc-rust-unix", "gRPC (tonic), Unix socket")] + INTEGRITY_TIERS["rust"][3:],
    "python": INTEGRITY_TIERS["python"][3:],
}

# Canonical Bāgh-e Sepahr / Haft-Rang Modernism palette (matches scripts/gen_ncp2_figures.py and docs/diagrams/ncp2-*).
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
        "accent2": "#9A4A28",
        "other": "#596A73",
        "floor": "#7C8C94",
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
        "accent2": "#E29268",
        "other": "#94A8B8",
        "floor": "#7C93A6",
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


# --------------------------------------------------------------------------- statistics


def load(results: Path) -> tuple[list[dict], dict, dict]:
    rows = [json.loads(line) for line in (results / "runs.jsonl").read_text().splitlines() if line.strip()]
    schedule = json.loads((results / "schedule.json").read_text())
    validity = json.loads((results / "validity.json").read_text())
    return rows, schedule, validity


def final_rows(rows: list[dict]) -> dict[tuple[int, str], dict]:
    """The row that counts for each (block, configuration): a success, else the last failure. In
    protocol 2, a later attempt replaces a disturbed success (the last attempt counts)."""
    final: dict[tuple[int, str], dict] = {}
    for row in rows:
        key = (row["block"], row["config"])
        earlier = final.get(key)
        if earlier is None or earlier["returncode"] != 0 or (row["returncode"] == 0 and earlier.get("disturbed")):
            final[key] = row  # the first success stays; a later repeat replaces a failure or a disturbed run
    return final


def statistics_by_config(final: dict[tuple[int, str], dict], blocks: int) -> dict[str, dict]:
    by_config: dict[str, dict] = {}
    for (block, config), row in sorted(final.items()):
        entry = by_config.setdefault(
            config,
            {"arm": row["arm"], "spikes": row["spikes"], "family": row["family"], "blocks": {}, "failed_blocks": []},
        )
        if row["returncode"] == 0 and not row.get("disturbed"):
            entry["blocks"][block] = {k: row[k] for k in ("median_us", "p95_us", "p99_us") if k in row}
        elif row["returncode"] == 0:
            entry.setdefault("disturbed_blocks", []).append(block)  # still disturbed after the last attempt
        else:
            entry["failed_blocks"].append(block)
    for entry in by_config.values():
        medians = [b["median_us"] for b in entry["blocks"].values()]
        entry["complete"] = len(medians) == blocks
        if medians:
            entry["statistic_us"] = statistics.median(medians)
            entry["range_us"] = [min(medians), max(medians)]
            for key in ("p95_us", "p99_us"):
                values = [b[key] for b in entry["blocks"].values() if key in b]
                if values:
                    entry[key.replace("_us", "_statistic_us")] = statistics.median(values)
    return by_config


def block_medians(stats: dict, config: str) -> dict[int, float]:
    return {block: b["median_us"] for block, b in stats.get(config, {}).get("blocks", {}).items()}


def lower_in_every_block(stats: dict, faster: str, slower: str, blocks: int) -> dict:
    a, b = block_medians(stats, faster), block_medians(stats, slower)
    shared = sorted(set(a) & set(b))
    holds = len(shared) == blocks and all(a[k] < b[k] for k in shared)
    return {
        "faster": faster,
        "slower": slower,
        "holds": holds,
        "blocks_compared": len(shared),
        "ratio": round(stats[slower]["statistic_us"] / stats[faster]["statistic_us"], 3) if a and b else None,
    }


def hypotheses(stats: dict, blocks: int) -> dict[str, dict]:
    stat = lambda config: stats.get(config, {}).get("statistic_us")  # noqa: E731
    result: dict[str, dict] = {}
    h1 = [
        lower_in_every_block(stats, f"ncp2-{c}-{o}-pipe-n{n}", f"ncp1-{c}-{o}-pipe-n{n}", blocks)
        for c, o in PAIRS
        for n in NCP1_SPIKES
    ]
    result["H1"] = {"comparisons": h1, "supported": all(c["holds"] for c in h1)}
    checks = [
        ("ncp2-rust-rust-pipe-n0", 15.0),
        ("ncp2-python-python-pipe-n0", 150.0),
        ("ncp2-python-python-pipe-n127", 150.0),
    ]
    h2 = [
        {
            "config": config,
            "statistic_us": stat(config),
            "limit_us": limit,
            "holds": stat(config) is not None and stat(config) <= limit,
        }
        for config, limit in checks
    ]
    result["H2"] = {"checks": h2, "supported": all(c["holds"] for c in h2)}
    added = (
        None
        if stat("ncp2-rust-rust-pipe-n0") is None or stat("raw-rust-pipe-n0") is None
        else (stat("ncp2-rust-rust-pipe-n0") - stat("raw-rust-pipe-n0"))
    )
    result["H3"] = {"added_us": added, "limit_us": 10.0, "supported": added is not None and added <= 10.0}
    h4 = [
        lower_in_every_block(stats, f"ncp2-rust-rust-pipe-n{n}", f"{other}-n{n}", blocks)
        for n in NCP1_SPIKES
        for other in ("grpc-rust-tcp", "zenoh-rust-tcp")
    ]
    h4 += [
        lower_in_every_block(stats, f"ncp2-rust-rust-tcp-n{n}", f"{other}-n{n}", blocks)
        for n in (0, 127)
        for other in ("grpc-rust-tcp", "zenoh-rust-tcp")
    ]
    result["H4"] = {"comparisons": h4, "supported": all(c["holds"] for c in h4)}
    h5 = [
        lower_in_every_block(stats, f"ncp2-python-python-pipe-n{n}", f"{other}-n{n}", blocks)
        for n in NCP1_SPIKES
        for other in ("grpc-python-unix", "grpc-python-tcp", "http-python-tcp")
    ]
    result["H5"] = {"comparisons": h5, "supported": all(c["holds"] for c in h5)}
    return result


def hypotheses_2(stats: dict, blocks: int) -> dict[str, dict]:
    """PROTOCOL-2.md: R1 repeats H1 to H5; R2 and R3 compare NCP 2 with the other arms that make the
    same integrity check, over the same kind of connection."""
    result = hypotheses(stats, blocks)
    result["R1"] = {
        "replicated": [name for name in ("H1", "H2", "H3", "H4", "H5") if result[name]["supported"]],
        "supported": all(result[name]["supported"] for name in ("H1", "H2", "H3", "H4", "H5")),
    }
    r2 = [
        lower_in_every_block(stats, f"ncp2-rust-rust-{kind}-n{n}", f"{other}-n{n}", blocks)
        for n in NCP1_SPIKES
        for kind, other in (("unix", "grpc-rust-unix-sha256"), ("tcp", "grpc-rust-tcp-sha256"), ("tcp", "zenoh-rust-tcp-sha256"))
    ]
    result["R2"] = {"comparisons": r2, "supported": all(c["holds"] for c in r2)}
    r3 = [
        lower_in_every_block(stats, f"ncp2-python-python-{kind}-n{n}", f"grpc-python-{kind}-sha256-n{n}", blocks)
        for n in NCP1_SPIKES
        for kind in ("unix", "tcp")
    ]
    result["R3"] = {"comparisons": r3, "supported": all(c["holds"] for c in r3)}
    return result


def integrity_parts(stats: dict) -> list[dict]:
    """Protocol 2, exploratory: over pipes, the floor, the cost of the integrity check alone (the raw
    pipe with SHA-256 minus the raw pipe), and the rest of NCP 2 (NCP 2 minus the raw pipe with
    SHA-256), which can be negative."""
    parts = []
    for language in ("rust", "python"):
        for n in SPIKES:
            names = (f"raw-{language}-pipe-n{n}", f"raw-{language}-pipe-sha256-n{n}", f"ncp2-{language}-{language}-pipe-n{n}")
            if any("statistic_us" not in stats.get(name, {}) for name in names):
                continue
            floor, sealed, ncp2 = (stats[name]["statistic_us"] for name in names)
            parts.append(
                {
                    "language": language,
                    "spikes": n,
                    "floor_us": floor,
                    "check_us": sealed - floor,
                    "rest_of_ncp2_us": ncp2 - sealed,
                    "ncp2_us": ncp2,
                }
            )
    return parts


def decomposition(stats: dict) -> list[dict]:
    """Where the time of a pipe call goes, for each language and N (figure 3)."""
    parts = []

    def spread(config: str) -> float:
        low, high = stats[config]["range_us"]
        return high - low

    for language in ("rust", "python"):
        for n in SPIKES:
            names = (
                f"raw-{language}-pipe-n{n}",
                f"ncp2-{language}-{language}-pipe-nocheck-n{n}",
                f"ncp2-{language}-{language}-pipe-n{n}",
            )
            if any("statistic_us" not in stats.get(name, {}) for name in names):
                continue
            floor, nocheck, full = (stats[name]["statistic_us"] for name in names)
            protocol, digest = nocheck - floor, full - nocheck
            # A part smaller than the spread of the block medians of its two arms is within the
            # variation between runs, not a measured cost. This flag is descriptive; PROTOCOL.md
            # does not define it.
            within = {
                "protocol": abs(protocol) < max(spread(names[0]), spread(names[1])),
                "digest": abs(digest) < max(spread(names[1]), spread(names[2])),
            }
            parts.append(
                {
                    "language": language,
                    "spikes": n,
                    "floor_us": floor,
                    "protocol_us": max(protocol, 0.0),
                    "digest_us": max(digest, 0.0),
                    "total_us": full,
                    "below_zero": [name for name, value in (("protocol", protocol), ("digest", digest)) if value < 0],
                    "within_variation": sorted(name for name, flag in within.items() if flag),
                }
            )
    return parts


# --------------------------------------------------------------------------- figures

# Every figure is 9.6 inches wide for crisp publication density with generous panel and label margins.
WIDTH = 9.6
KICKER_SIZE, SMALL, BASE, PANEL, TITLE = 8.4, 9.2, 9.8, 10.8, 13.8
# The record that the figures show; main() sets both from the schedule.
SOURCE = ""
KICKER = "NCP 2.0 · COMPARISON BENCHMARK"


def style(theme: dict) -> None:
    plt.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": _configure_fonts(),
            "font.size": BASE,
            "svg.fonttype": "path",
            "svg.hashsalt": "ncp2-comparison-v3",
            "figure.facecolor": theme["surface"],
            "axes.facecolor": theme["plot"],
            "savefig.facecolor": theme["surface"],
            "text.color": theme["ink"],
            "axes.labelcolor": theme["ink2"],
            "axes.labelsize": BASE,
            "axes.edgecolor": theme["axis"],
            "xtick.color": theme["ink2"],
            "xtick.labelsize": SMALL,
            "ytick.color": theme["ink2"],
            "ytick.labelsize": SMALL,
            "axes.titlecolor": theme["ink"],
            "axes.titlesize": PANEL,
            "axes.titleweight": "bold",
            "axes.linewidth": 0.8,
            "legend.fontsize": SMALL,
        }
    )


def color_of(arm: str, theme: dict) -> str:
    if arm.startswith("ncp2-"):
        return theme["blue"]
    if arm.startswith("grpc-"):
        return theme["purple"]
    if arm.startswith("zenoh-"):
        return theme["teal"]
    if arm.startswith("zmq-"):
        return theme["gold"]
    if arm.startswith("http-"):
        return theme["orange"]
    if arm.startswith("ncp1-"):
        return theme["red"]
    if arm.startswith("raw-"):
        return theme["slate"]
    return theme["other"]


def marker_of(arm: str) -> str:
    if arm.startswith("ncp2-"):
        return "o"
    if arm.startswith("grpc-"):
        return "s"
    if arm.startswith("zenoh-"):
        return "D"
    if arm.startswith("zmq-"):
        return "^"
    if arm.startswith("http-"):
        return "v"
    if arm.startswith("ncp1-"):
        return "X"
    return "o"


def short(label: str) -> str:
    """The label of an arm in a figure: the subtitle says once what every baseline adds and which
    gRPC library each language uses. The tables keep the full labels."""
    for part in (" + SHA-256", " (tonic)", " (grpcio)", ", no protocol"):
        label = label.replace(part, "")
    return label


def _fmt_us(v: float, _pos=None) -> str:
    if v >= 1000:
        k = v / 1000.0
        return f"{int(k)}k" if abs(k - round(k)) < 1e-6 else f"{k:g}k"
    return f"{int(v)}" if v >= 1 else f"{v:g}"


def log_axis(axis, theme: dict, compact_k: bool = False) -> None:
    axis.set_xscale("log")
    axis.xaxis.set_minor_formatter(NullFormatter())
    axis.xaxis.set_major_formatter(FuncFormatter(_fmt_us if compact_k else (lambda v, _: f"{int(v):,}" if v >= 1 else f"{v:g}")))
    axis.grid(axis="x", which="major", color=theme["grid"], linewidth=0.75)
    axis.set_axisbelow(True)
    for side in ("top", "right", "left"):
        axis.spines[side].set_visible(False)
    axis.tick_params(axis="y", length=0)
    axis.tick_params(axis="x", length=3.5, width=0.8, colors=theme["ink2"])


def log_ticks(axis) -> None:
    """Always place 2 to 4 readable, non-overlapping major tick labels inside the visible log span."""
    from matplotlib.ticker import FixedLocator

    low, high = axis.get_xlim()
    pows = [10**e for e in range(-1, 6) if low * 0.999 <= 10**e <= high * 1.001]
    if len(pows) >= 3:
        ticks = pows
    else:
        ratio = high / max(low, 1e-9)
        subs = (1.0, 2.0, 5.0) if ratio < 20 else (1.0, 3.0)
        cand = [s * (10**e) for e in range(-1, 6) for s in subs if low * 0.999 <= s * (10**e) <= high * 1.001]
        ticks = cand if len(cand) >= 2 else pows
    if ticks:
        axis.xaxis.set_major_locator(FixedLocator(ticks))
    else:
        axis.xaxis.set_major_locator(LogLocator(base=10, subs=(1.0,)))


def frame(figure, theme: dict, title: str, subtitle: str, legend_rows: int = 0) -> tuple:
    """Draw kicker, title, and subtitle at the top and source at the bottom, at fixed inches,
    and return the rectangle left for the panels plus the legend y anchor."""
    height = figure.get_figheight()
    lines = textwrap.wrap(subtitle, 108)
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
    figure.text(x0, 1 - 0.34 / height, title, ha="left", va="top", fontsize=TITLE,
                fontweight="bold", color=theme["title"])
    figure.text(x0, 1 - 0.68 / height, "\n".join(lines), ha="left", va="top", fontsize=BASE,
                color=theme["ink2"], linespacing=1.35)
    source = textwrap.wrap(SOURCE, 114)
    rule_y = (0.18 + 0.18 * len(source)) / height
    figure.add_artist(
        Line2D((x0, 1 - x0), (rule_y, rule_y), transform=figure.transFigure, color=theme["border"], linewidth=0.7)
    )
    figure.text(x0, 0.10 / height, "\n".join(source), ha="left", va="bottom", fontsize=SMALL - 0.6,
                color=theme["muted"], linespacing=1.3)
    top = 0.68 + 0.19 * len(lines) + 0.18 + 0.36 * legend_rows
    bottom = 0.24 + 0.18 * len(source)
    return (0, bottom / height, 1, 1 - top / height), 1 - (0.68 + 0.19 * len(lines) + 0.14) / height


def header_height(subtitle: str, legend_rows: int = 0) -> float:
    """The height of the kicker, title, subtitle, legend, and source, in inches."""
    return 0.68 + 0.19 * len(textwrap.wrap(subtitle, 108)) + 0.18 + 0.36 * legend_rows + 0.24 + 0.18 * len(
        textwrap.wrap(SOURCE, 114)
    )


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


CALLS_TEXT = (
    "Time of One Call: Small Request and N Spikes Returned per Call",
    "Payload size per call = N spikes x 12 bytes (~16 B at N = 0 up to 1 MiB at N = 87,381). Marker: median of "
    "three block medians; horizontal bar: block range. Hollow ring: raw pipe without a protocol (OS floor). "
    "gRPC is tonic in Rust and grpcio in Python.",
    "Time of one call for NCP 2 and other systems",
    "Small multiples: rows for Rust and Python, columns for 0, 127, 1,788, and 87,381 spikes returned per call "
    "(~16 B to 1 MiB). Each panel shows the median call time on a log scale with block range bars. Values are in summary.md.",
)
INTEGRITY_TEXT = (
    "Time of One Call with Matching SHA-256 Integrity on Every System",
    "Payload size per call = N spikes x 12 bytes (~16 B to 1 MiB). Every baseline adds a SHA-256 digest checked "
    "at both ends, matching NCP 2; hollow ring is the raw pipe with SHA-256. Marker: median of three block medians; "
    "bar: block range. gRPC is tonic in Rust and grpcio in Python.",
    "Time of one call with the same integrity check",
    "Small multiples: rows for Rust and Python, columns for 0, 127, 1,788, and 87,381 spikes returned per call "
    "(~16 B to 1 MiB). NCP 2 against gRPC, ZeroMQ, HTTP/1.1, Zenoh, and a raw pipe, all performing SHA-256 checks. "
    "Values are in summary.md.",
)
ROW = 0.32  # inches for each arm


def _protocol_legend_handles(tiers: dict, theme: dict) -> list:
    present = {arm.split("-")[0] for arms in tiers.values() for arm, _ in arms}
    specs = [
        ("ncp2", "NCP 2", "blue", "o", True),
        ("grpc", "gRPC", "purple", "s", True),
        ("zenoh", "Zenoh", "teal", "D", True),
        ("zmq", "ZeroMQ", "gold", "^", True),
        ("http", "HTTP/1.1", "orange", "v", True),
        ("ncp1", "NCP 1.0.1", "red", "X", True),
        ("raw", "Raw pipe (floor)", "slate", "o", False),
    ]
    handles = []
    for key, label, col_key, mk, filled in specs:
        if key not in present:
            continue
        col = theme[col_key]
        handles.append(
            plt.Line2D(
                [],
                [],
                linestyle="none",
                marker=mk,
                markersize=6.8,
                markerfacecolor=col if filled else theme["surface"],
                markeredgecolor=col,
                markeredgewidth=1.5,
                label=label,
            )
        )
    return handles


def figure_calls(stats: dict, theme: dict, path: Path, tiers: dict = TIERS, text: tuple = CALLS_TEXT) -> None:
    rows = {language: len(arms) for language, arms in tiers.items()}
    height = ROW * (rows["rust"] + rows["python"]) + 1.55 + header_height(text[1], legend_rows=1)
    figure, axes = plt.subplots(
        2, 4, figsize=(WIDTH, height), gridspec_kw={"height_ratios": [rows["rust"], rows["python"]]}, sharex="col"
    )
    for column, n in enumerate(SPIKES):
        for row, language in enumerate(("rust", "python")):
            axis = axes[row][column]
            arms = tiers[language]
            for position, (arm, _) in enumerate(arms):
                entry = stats.get(f"{arm}-n{n}")
                y = len(arms) - 1 - position
                if entry is None or "statistic_us" not in entry:
                    axis.text(0.98, y, "not measured", transform=axis.get_yaxis_transform(), ha="right",
                              va="center", fontsize=SMALL - 0.6, color=theme["muted"])
                    continue
                low, high = entry["range_us"]
                value = entry["statistic_us"]
                color = color_of(arm, theme)
                mk = marker_of(arm)
                axis.plot([low, high], [y, y], color=color, linewidth=2.3, solid_capstyle="round", zorder=2)
                if arm.startswith("raw-"):
                    axis.scatter([value], [y], s=50, marker="o", facecolors=theme["plot"],
                                 edgecolors=color, linewidths=1.6, zorder=3)
                else:
                    axis.scatter([value], [y], s=54 if arm.startswith("ncp2-") else 46, marker=mk,
                                 color=color, zorder=4 if arm.startswith("ncp2-") else 3,
                                 linewidths=1.0, edgecolors=theme["plot"])
                if arm.endswith(f"-{language}-pipe") and arm.startswith("ncp2-"):
                    axis.text(high * 1.38, y, f"{value:.3g} µs", va="center", fontsize=SMALL - 0.4,
                              fontweight="bold", color=theme["blue"])
            axis.set_yticks(range(len(arms)))
            axis.set_yticklabels([short(label) for _, label in reversed(arms)] if column == 0 else [])
            axis.set_ylim(-0.6, len(arms) - 0.4)
            log_axis(axis, theme, compact_k=True)
            axis.grid(axis="y", color=theme["grid"], linewidth=0.7)
            if row == 0:
                axis.set_title(PANEL_SPIKE_LABEL[n], loc="left", fontsize=PANEL - 0.6, pad=7)
            if row == 1:
                axis.set_xlabel("µs (log scale)", fontsize=SMALL)
    axes[0][0].set_ylabel("Rust client & server", fontsize=PANEL - 0.4, fontweight="bold", color=theme["ink"], labelpad=10)
    axes[1][0].set_ylabel("Python client & server", fontsize=PANEL - 0.4, fontweight="bold", color=theme["ink"], labelpad=10)
    for column in range(4):
        low = min(axes[r][column].get_xlim()[0] for r in range(2))
        high = max(axes[r][column].get_xlim()[1] for r in range(2))
        axes[0][column].set_xlim(low / 1.25, high * 3.8)
        log_ticks(axes[0][column])
    handles = _protocol_legend_handles(tiers, theme)
    rect, legend_y = frame(figure, theme, text[0], text[1], legend_rows=1)
    figure.legend(
        handles=handles,
        loc="upper left",
        bbox_to_anchor=(0.16 / WIDTH, legend_y),
        ncol=len(handles),
        frameon=True,
        facecolor=theme["card"],
        edgecolor=theme["border"],
        columnspacing=1.1,
        handletextpad=0.35,
        borderpad=0.4,
        fontsize=SMALL - 0.3,
    )
    figure.tight_layout(rect=rect, h_pad=1.2, w_pad=0.85)
    save(figure, path, text[2], text[3])


def figure_versions(stats: dict, theme: dict, path: Path) -> None:
    rows = []  # (y, label, NCP 1.0.1, NCP 2); a gap separates the language pairs
    y = 0.0
    for c, o in reversed(PAIRS):
        for n in reversed(NCP1_SPIKES):
            a = stats.get(f"ncp1-{c}-{o}-pipe-n{n}", {}).get("statistic_us")
            b = stats.get(f"ncp2-{c}-{o}-pipe-n{n}", {}).get("statistic_us")
            if a is not None and b is not None:
                rows.append((y, f"{LANGUAGE[c]} -> {LANGUAGE[o]}  ·  {INLINE_SPIKE_LABEL[n]}", a, b))
                y += 1
        y += 0.65
    subtitle = ("Median call time over pipes across language pairs and spike counts per call (median of three block medians). "
                "Each dumbbell spans NCP 2 (blue) to NCP 1.0.1 (red), labeled with the speedup ratio.")
    figure, axis = plt.subplots(figsize=(WIDTH, 0.36 * y + header_height(subtitle, 1) + 0.65))
    for y, _, a, b in rows:
        axis.plot([b, a], [y, y], color=theme["axis"], linewidth=2.4, solid_capstyle="round", zorder=1)
        axis.scatter([a], [y], s=58, marker="X", color=theme["red"], zorder=2, linewidths=0)
        axis.scatter([b], [y], s=58, marker="o", color=theme["blue"], zorder=3, linewidths=0)
        axis.text(a * 1.24, y, f"{a / b:.3g}x faster", va="center", fontsize=SMALL, fontweight="bold", color=theme["green"])
    axis.set_yticks([row[0] for row in rows])
    axis.set_yticklabels([row[1] for row in rows])
    log_axis(axis, theme)
    axis.set_xlim(min(row[3] for row in rows) / 1.7, max(row[2] for row in rows) * 5.8)
    log_ticks(axis)
    axis.set_xlabel("Median call time (µs, log scale)")
    axis.scatter([], [], s=58, marker="o", color=theme["blue"], label="NCP 2 (pipe)")
    axis.scatter([], [], s=58, marker="X", color=theme["red"], label="NCP 1.0.1 (pipe)")
    rect, legend_y = frame(figure, theme, "NCP 2 vs NCP 1.0.1 Call Latency Over Pipes", subtitle, legend_rows=1)
    figure.legend(
        loc="upper left",
        bbox_to_anchor=(0.16 / WIDTH, legend_y),
        ncol=2,
        frameon=True,
        facecolor=theme["card"],
        edgecolor=theme["border"],
        borderpad=0.4,
    )
    figure.tight_layout(rect=rect)
    save(
        figure,
        path,
        "NCP 2 against NCP 1.0.1",
        "Dumbbell chart: for each language pair and spikes per call, the call time of NCP 1.0.1 and of NCP 2 on a "
        "log scale, joined by a line, with the speedup ratio. Values are in summary.md.",
    )


def figure_decomposition(parts: list[dict], theme: dict, path: Path) -> None:
    subtitle = ("For each payload size per call, the median call time of NCP 2 over a pipe split into the raw pipe floor, "
                "NCP 2 protocol work, and SHA-256 verification; each panel has its own linear scale. Translucent segments "
                "lie within run-to-run block variation rather than a resolved cost.")
    figure, axes = plt.subplots(2, 2, figsize=(WIDTH, 3.6 + header_height(subtitle, 1)))
    for index_n, n in enumerate(SPIKES):
        axis = axes[index_n // 2][index_n % 2]
        selected = [p for p in parts if p["spikes"] == n]
        for index, part in enumerate(selected):
            y = len(selected) - 1 - index
            left = 0.0
            for key, color in (
                ("floor_us", theme["slate"]),
                ("protocol_us", theme["blue"]),
                ("digest_us", theme["orange"]),
            ):
                faint = key.removesuffix("_us") in part["within_variation"]
                axis.barh(y, part[key], left=left, height=0.58, color=color, linewidth=0, alpha=0.35 if faint else 0.92, zorder=3)
                left += part[key]
            suffix = " *" if part["below_zero"] else ""
            axis.text(max(left, part["total_us"]) * 1.03, y, f"{part['total_us']:.3g} µs{suffix}", va="center",
                      fontsize=SMALL, fontweight="bold", color=theme["ink"])
        axis.set_yticks(range(len(selected)))
        axis.set_yticklabels([LANGUAGE[p["language"]] for p in reversed(selected)])
        max_bar = max((max(p["floor_us"] + p["protocol_us"] + p["digest_us"], p["total_us"]) for p in selected), default=1)
        axis.set_xlim(0, max_bar * 1.42)
        axis.grid(axis="x", color=theme["grid"], linewidth=0.75)
        axis.set_axisbelow(True)
        for side in ("top", "right", "left"):
            axis.spines[side].set_visible(False)
        axis.tick_params(axis="y", length=0)
        axis.set_title(INLINE_SPIKE_LABEL[n], loc="left", fontsize=PANEL - 0.3)
        axis.set_xlabel("µs")
    handles = [plt.Rectangle((0, 0), 1, 1, color=theme[key]) for key in ("slate", "blue", "orange")]
    rect, legend_y = frame(figure, theme, "Where the Time of an NCP 2 Pipe Call Goes", subtitle, legend_rows=1)
    figure.legend(
        handles,
        ["OS raw pipe (floor)", "NCP 2 protocol & framing", "SHA-256 verification (* clamped from run noise)"],
        loc="upper left",
        bbox_to_anchor=(0.16 / WIDTH, legend_y),
        ncol=3,
        frameon=True,
        facecolor=theme["card"],
        edgecolor=theme["border"],
        borderpad=0.4,
        fontsize=SMALL - 0.4,
    )
    figure.tight_layout(rect=rect, h_pad=1.4, w_pad=2.0)
    save(
        figure,
        path,
        "Where the time of an NCP 2 call goes",
        "Stacked horizontal bars for Rust and Python at 0, 127, 1,788, and 87,381 spikes per call: raw pipe floor, "
        "NCP 2 protocol work, and SHA-256 verification on per-panel linear scales. Values are in summary.md.",
    )


def figure_tails(stats: dict, theme: dict, path: Path) -> None:
    markers = (
        ("statistic_us", "o", "Median (p50)"),
        ("p95_statistic_us", "^", "95th percentile (p95)"),
        ("p99_statistic_us", "s", "99th percentile (p99)"),
    )
    subtitle = ("Median, 95th, and 99th percentile call times at 127 spikes per call (1.5 KiB payload), each the median "
                "of three block values, on a log scale. Colored by protocol family matching the main comparison figures.")
    rows = {language: len(TIERS[language]) for language in ("rust", "python")}
    figure, axes = plt.subplots(
        2, 1, figsize=(WIDTH, ROW * (rows["rust"] + rows["python"]) + 1.55 + header_height(subtitle, 1)),
        gridspec_kw={"height_ratios": [rows["rust"], rows["python"]]}, sharex=True,
    )
    for axis, language in zip(axes, ("rust", "python"), strict=True):
        arms = TIERS[language]
        for position, (arm, _) in enumerate(arms):
            entry = stats.get(f"{arm}-n127", {})
            y = len(arms) - 1 - position
            values = [entry.get(key) for key, _, _ in markers]
            if None in values:
                continue
            color = color_of(arm, theme)
            axis.plot([values[0], values[2]], [y, y], color=color, alpha=0.45, linewidth=2.0, zorder=1)
            for value, (_, marker, _) in zip(values, markers, strict=True):
                if arm.startswith("raw-"):
                    axis.scatter([value], [y], marker=marker, s=48, facecolors=theme["plot"],
                                 edgecolors=color, linewidths=1.5, zorder=2)
                else:
                    axis.scatter([value], [y], marker=marker, s=50, color=color, zorder=3,
                                 linewidths=0.9, edgecolors=theme["plot"])
        axis.set_yticks(range(len(arms)))
        axis.set_yticklabels([short(label) for _, label in reversed(arms)])
        axis.set_ylim(-0.6, len(arms) - 0.4)
        log_axis(axis, theme)
        axis.grid(axis="y", color=theme["grid"], linewidth=0.7)
        axis.set_title(f"{LANGUAGE[language]} client & server", loc="left")
    log_ticks(axes[0])
    axes[1].set_xlabel("Call time (µs, log scale)")
    handles = [
        plt.Line2D([], [], marker=marker, linestyle="none", color=theme["ink2"], markersize=7.5)
        for _, marker, _ in markers
    ]
    rect, legend_y = frame(figure, theme, "Tail Latency at 127 Spikes per Call (1.5 KiB): p50, p95, and p99", subtitle, legend_rows=1)
    figure.legend(
        handles,
        [label for _, _, label in markers],
        loc="upper left",
        bbox_to_anchor=(0.16 / WIDTH, legend_y),
        ncol=3,
        frameon=True,
        facecolor=theme["card"],
        edgecolor=theme["border"],
        borderpad=0.4,
    )
    figure.tight_layout(rect=rect, h_pad=1.4)
    save(
        figure,
        path,
        "Tail call times at 127 spikes per call",
        "For each arm at 127 spikes per call (1.5 KiB), median, 95th, and 99th percentile call times on a log scale "
        "as circle, triangle, and square. Values are in summary.md.",
    )


# --------------------------------------------------------------------------- tables


def summary(stats: dict, result: dict, parts: list[dict], context: dict, integrity: list[dict] | None = None) -> str:
    two = integrity is not None
    lines = [
        "# Comparison benchmark: results"
        + (f" of protocol {context['protocol'].removeprefix('PROTOCOL-').removesuffix('.md')}" if two else ""),
        "",
        f"Protocol SHA-256 `{context['protocol_sha256']}`; {context['runs']} runs in {context['blocks']} blocks, "
        f"{context['started']} to {context['finished']} UTC; failed runs that counted: {context['failed']}.",
        f"One-minute load average before the runs: {context['load_min']} to {context['load_max']}. "
        f"Power source: {', '.join(context['power'])}.",
    ]
    if two:
        lines += [
            f"Disturbed attempts: {context['disturbed_attempts']}; runs still disturbed after the last attempt: "
            f"{len(context['still_disturbed'])}{' (' + ', '.join(context['still_disturbed']) + ')' if context['still_disturbed'] else ''}. "
            f"Clock of a core before each run: {context['clock_before'][0]} to {context['clock_before'][1]} GHz; "
            f"after it: {context['clock_after'][0]} to {context['clock_after'][1]} GHz. "
            f"Waiting for the conditions: {context['waited_minutes']} minute{'' if context['waited_minutes'] == 1 else 's'} in all.",
        ]
    lines += [
        "",
        "Statistic: the median of three block medians, in µs. Range: the smallest and largest block median.",
        "",
    ]
    tables = [(f"{LANGUAGE[language]} client and server", TIERS[language], language) for language in ("rust", "python")]
    if two:
        tables += [
            (f"{LANGUAGE[language]}: arms of protocol 2", NEW_ARMS[language], language) for language in ("rust", "python")
        ]
    for heading, arms, language in tables:
        lines += [
            f"## {heading}",
            "",
            "| Arm | " + " | ".join(SPIKE_LABEL[n] for n in SPIKES) + " |",
            "| --- |" + " ---: |" * len(SPIKES),
        ]
        for arm, label in arms:
            cells = []
            for n in SPIKES:
                entry = stats.get(f"{arm}-n{n}")
                if entry is None or "statistic_us" not in entry:
                    cells.append("not measured")
                else:
                    low, high = entry["range_us"]
                    cells.append(f"{entry['statistic_us']:.1f} ({low:.1f}–{high:.1f})")
            lines.append(f"| {label} | " + " | ".join(cells) + " |")
        lines.append("")
    lines += [
        "## Mixed languages over pipes",
        "",
        "| Client, owner | N | NCP 2 | NCP 1.0.1 | Ratio |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for c, o in PAIRS:
        for n in NCP1_SPIKES:
            a = stats.get(f"ncp2-{c}-{o}-pipe-n{n}", {}).get("statistic_us")
            b = stats.get(f"ncp1-{c}-{o}-pipe-n{n}", {}).get("statistic_us")
            if a is not None and b is not None:
                lines.append(f"| {LANGUAGE[c]}, {LANGUAGE[o]} | {n} | {a:.1f} | {b:.1f} | {b / a:.3g} |")
    lines += ["", "## Hypotheses", "", "| # | Supported | Detail |", "| --- | --- | --- |"]
    for name, entry in result.items():
        if "comparisons" in entry:
            failed = [f"{c['faster']} not below {c['slower']}" for c in entry["comparisons"] if not c["holds"]]
            detail = f"{len(entry['comparisons']) - len(failed)} of {len(entry['comparisons'])} comparisons hold"
            detail += ("; " + "; ".join(failed)) if failed else ""
        elif "replicated" in entry:
            detail = f"{len(entry['replicated'])} of H1 to H5 hold again" + (
                f": {', '.join(entry['replicated'])}" if entry["replicated"] else ""
            )
        elif "checks" in entry:
            detail = "; ".join(
                f"{c['config']}: {c['statistic_us']:.1f} µs (limit {c['limit_us']:g})"
                for c in entry["checks"]
                if c["statistic_us"] is not None
            )
        else:
            detail = f"{entry['added_us']:.1f} µs added (limit {entry['limit_us']:g})"
        lines.append(f"| {name} | {'yes' if entry['supported'] else 'no'} | {detail} |")
    lines += [
        "",
        "## Where the time of an NCP 2 call goes, over pipes",
        "",
        "| Language | N | Floor | Rest of NCP 2 | Digest comparison | Total |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for part in parts:
        note = f" (below zero: {', '.join(part['below_zero'])}, drawn as zero)" if part["below_zero"] else ""
        mark = {name: "†" if name in part["within_variation"] else "" for name in ("protocol", "digest")}
        lines.append(
            f"| {LANGUAGE[part['language']]} | {part['spikes']} | {part['floor_us']:.1f} | "
            f"{part['protocol_us']:.1f}{mark['protocol']} | {part['digest_us']:.1f}{mark['digest']}{note} | "
            f"{part['total_us']:.1f} |"
        )
    lines += [
        "",
        "† Smaller than the spread of the block medians of the two arms that give the part: variation between runs, "
        "not a measured cost.",
    ]
    if two:
        lines += [
            "",
            "## The integrity check alone, over pipes (exploratory)",
            "",
            "Check: the raw pipe with SHA-256 at both ends minus the raw pipe. Rest of NCP 2: NCP 2 minus the raw pipe "
            "with SHA-256; below zero when NCP 2 is faster than the raw pipe with the same check.",
            "",
            "| Language | N | Raw pipe | Check | Rest of NCP 2 | NCP 2 |",
            "| --- | ---: | ---: | ---: | ---: | ---: |",
        ]
        for part in integrity:
            lines.append(
                f"| {LANGUAGE[part['language']]} | {part['spikes']} | {part['floor_us']:.1f} | {part['check_us']:.1f} | "
                f"{part['rest_of_ncp2_us']:.1f} | {part['ncp2_us']:.1f} |"
            )
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("results", type=Path)
    parser.add_argument("--figures", type=Path)
    args = parser.parse_args()
    rows, schedule, validity = load(args.results)
    protocol = schedule.get("protocol", "PROTOCOL.md")
    # Protocols 3 and 5 run the arms of protocol 2 with revision 7 of the SDKs, without and with the speed
    # changes, and are analysed in the same way.
    two = protocol in ("PROTOCOL-2.md", "PROTOCOL-3.md", "PROTOCOL-5.md", "PROTOCOL-6.md")
    final = final_rows(rows)
    stats = statistics_by_config(final, schedule["blocks"])
    result = (hypotheses_2 if two else hypotheses)(stats, schedule["blocks"])
    parts = decomposition(stats)
    integrity = integrity_parts(stats) if two else None
    counted = list(final.values())
    context = {
        "protocol_sha256": schedule["protocol_sha256"],
        "runs": len(rows),
        "blocks": schedule["blocks"],
        "failed": sum(1 for row in counted if row["returncode"] != 0),
        "started": min(row["started_utc"] for row in rows),
        "finished": max(row["finished_utc"] for row in rows),
        "load_min": min(row["load1_before"] for row in rows),
        "load_max": max(row["load1_before"] for row in rows),
        "power": sorted({row.get("power", "not recorded") for row in rows}),
    }
    if two:
        measured = [row for row in rows if row.get("before") and row.get("after")]
        context.update(
            {
                "protocol": schedule["protocol"],
                "disturbed_attempts": sum(1 for row in rows if row.get("disturbed")),
                "still_disturbed": sorted(f"{config} block {block}" for (block, config), row in final.items() if row.get("disturbed")),
                "clock_before": [min(r["before"]["clock_ghz"] for r in measured), max(r["before"]["clock_ghz"] for r in measured)],
                "clock_after": [min(r["after"]["clock_ghz"] for r in measured), max(r["after"]["clock_ghz"] for r in measured)],
                "waited_minutes": round(sum(r.get("waited_s", 0.0) for r in rows) / 60),
            }
        )
    analysis = {
        "context": context,
        "environment": validity.get("environment", {}),
        "configurations": stats,
        "hypotheses": result,
        "decomposition": parts,
    }
    if two:
        analysis["integrity"] = integrity
    (args.results / "analysis.json").write_text(json.dumps(analysis, indent=1, sort_keys=True) + "\n")
    (args.results / "summary.md").write_text(summary(stats, result, parts, context, integrity))
    global SOURCE, KICKER
    code = f"commit {schedule['commit'][:7]}" if "commit" in schedule else context["started"][:10]
    number = {"PROTOCOL.md": 1, "PROTOCOL-2.md": 2, "PROTOCOL-3.md": 3, "PROTOCOL-5.md": 5, "PROTOCOL-6.md": 6}[protocol]
    revision = {
        3: "revision 7",
        5: "revision 7 with the speed changes",
        6: "revision 7 with December hardening and Python optimizations",
    }.get(number, "before revision 3")
    KICKER = f"NCP 2.0 · Comparison Benchmark · Protocol {number} ({code})"
    SOURCE = (
        f"Comparison benchmark, protocol {number}, {context['started'][:10]}, one laptop (Apple M4 Max). NCP 2 SDKs of "
        f"{code}, {revision}. Values: {args.results.name}/summary.md."
    )
    figures = args.figures or args.results / "figures"
    figures.mkdir(parents=True, exist_ok=True)
    for mode, theme in THEMES.items():
        style(theme)
        figure_calls(stats, theme, figures / f"calls_{mode}.svg")
        figure_versions(stats, theme, figures / f"versions_{mode}.svg")
        figure_decomposition(parts, theme, figures / f"decomposition_{mode}.svg")
        figure_tails(stats, theme, figures / f"tails_{mode}.svg")
        if two:
            figure_calls(stats, theme, figures / f"integrity_{mode}.svg", INTEGRITY_TIERS, INTEGRITY_TEXT)
    for name, entry in result.items():
        print(f"{name}: {'supported' if entry['supported'] else 'not supported'}")


if __name__ == "__main__":
    main()
