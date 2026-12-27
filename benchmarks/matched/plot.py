#!/usr/bin/env python3
"""Plot only complete measured schedules that pass an independent readback."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from experiment import ROOT, config, decode, designs, exact, read, require, sha256

sys.path.insert(0, str(ROOT / "scripts"))
from gen_ncp2_figures import THEMES, apply_theme, plt, save_figure, style_axes  # noqa: E402


CARRIERS = {
    "tcp": "TCP",
    "local": "in process",
    "grpc": "gRPC",
    "zmq": "ZeroMQ",
    "zenoh": "Zenoh",
    "iceoryx2": "iceoryx2",
    "pipe": "pipe",
    "unix": "Unix",
}
LAYERS = {
    "direct": "direct",
    "sha": "SHA only",
    "diy": "DIY",
    "sdk": "NCP",
    "checked": "NCP + queue",
    "grpc": "gRPC",
    "grpc-sha": "gRPC + SHA",
    "http": "HTTP",
    "http-sha": "HTTP + SHA",
    "1": "1 worker",
    "4": "4 workers",
}


def panel(study, inputs, outputs, summary, revision, calls, theme):
    arms = [a for a in designs(study, "measure") if (a["inputs"], a["outputs"]) == (inputs, outputs)]
    unit = "ticks" if study == "graph" else "calls"
    title, foot = {
        "world": (
            f"One world · {inputs} input and {outputs} output channels",
            "Identical application work. Only NCP rows compare the full exchange across carriers. DIY = hand-built subset. SHA only = integrity without exchange state.",
        ),
        "spikes": (
            f"Python echo · {outputs:,} spikes per reply",
            "The H5 ordering compares the NCP pipe to plain gRPC and HTTP. It requires a win in every block. The digest controls do not test H5.",
        ),
        "graph": (
            f"Local scheduler · {inputs} kernels × {outputs} worlds",
            "Each kernel routes one count to every world. Direct runs use arithmetic without receipts or worker threads. No simulator or network is timed.",
        ),
    }[study]
    height = 3.4 + 0.34 * len(arms)
    fig = plt.figure(figsize=(14, height))
    fig.text(
        0.035,
        1 - 0.21 / height,
        f"NCP 2    /    SINGLE HOST    /    {revision}",
        fontsize=9,
        color=theme["blue"],
        weight="bold",
        va="top",
    )
    fig.text(0.035, 1 - 0.47 / height, title, fontsize=16, weight="bold", va="top")
    fig.text(
        0.035,
        1 - 0.86 / height,
        f"Six fresh trials per row, {calls:,} checked {unit} per trial. Points show medians across trials; lines show the full range. No pooling or exclusions.",
        fontsize=10,
        va="top",
    )
    fig.text(0.035, 0.18 / height, foot, color=theme["ink2"], fontsize=9)
    names = [f"{a['language'].title()} · {CARRIERS[a['carrier']]} · {LAYERS[a['layer']]}" for a in arms]
    cols = [
        (
            0.245,
            0.30,
            "Latency (µs, log scale)",
            [("p50_us", "p50", "blue", "o"), ("p99_us", "p99", "orange", "D")],
        ),
        (0.59, 0.15, f"{unit.title()} per second (log scale)", [("calls_s", "Completed", "teal", "o")]),
        (
            0.79,
            0.18,
            "Peak resident memory (MiB)",
            [("client_rss_bytes", "Client", "purple", "o"), ("server_rss_bytes", "Server", "gold", "s")],
        ),
    ]
    for col, (left, width, axis_title, series) in enumerate(cols):
        ax = fig.add_axes((left, 0.96 / height, width, 1 - 2.75 / height))
        style_axes(ax, theme, "x")
        ax.set_title(axis_title, fontsize=10, weight="bold", loc="left", pad=10)
        if col < 2:
            ax.set_xscale("log")
        for i, arm in enumerate(arms):
            if i % 2 == 0:
                ax.axhspan(i - 0.5, i + 0.5, color=theme["card"], zorder=-2)
            row = summary[config(arm)]
            for k, (key, label, color, marker) in enumerate(series):
                if key not in row:
                    continue
                scale = 2**20 if col == 2 else 1
                y = i + (k - (len(series) - 1) / 2) * 0.34
                low, med, high = (row[key][x] / scale for x in ("low", "median", "high"))
                ax.plot([low, high], [y, y], lw=1.2, color=theme[color])
                ax.plot(med, y, marker, color=theme[color], markersize=4.5, label=label)
        if col == 2:
            ax.set_xlim(left=0)
        else:
            # Auto minor tick labels on a narrow logarithmic panel can overlap.
            # Use a fixed number of evenly spaced positions on the log scale.
            low, high = ax.get_xlim()
            steps = 4 if col == 0 else 2
            ticks = [low * (high / low) ** (i / steps) for i in range(steps + 1)]
            ax.set_xticks(ticks, [f"{t:.3g}" if t < 1000 else f"{t / 1000:.3g}k" for t in ticks])
            ax.minorticks_off()
        ax.set_ylim(len(arms) - 0.5, -0.5)
        ax.set_yticks(range(len(arms)), names if col == 0 else [""] * len(arms))
        ax.tick_params(axis="y", length=0, labelsize=9.5)
        handles, labels = ax.get_legend_handles_labels()
        tags = dict(zip(labels, handles, strict=True))
        ax.legend(
            tags.values(),
            tags.keys(),
            loc="upper left",
            bbox_to_anchor=(0, -0.41 / (height - 2.75)),
            frameon=False,
            fontsize=9,
            ncol=2,
            handlelength=1,
            columnspacing=1,
        )
    return fig, (
        title,
        f"Single-host {study} study at {revision}. Six trials per row. Median and range of within-trial p50, p99, throughput and peak resident memory. Carriers and services can differ.",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", choices=("world", "graph", "spikes"))
    parser.add_argument("directory", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    result = read(args.directory, "measure", args.study)
    require(not result["failed"] and not result["missing"], "incomplete campaigns have no timing figure")
    require((args.directory / "summary.json").read_text() == exact(result) + "\n", "changed summary")
    plan = decode((args.directory / "schedule.json").read_bytes())
    args.out.mkdir()
    for n, m in sorted({(job["inputs"], job["outputs"]) for job in plan["order"]}):
        for name, theme in THEMES.items():
            apply_theme(theme)
            fig, labels = panel(
                args.study,
                n,
                m,
                result["arms"],
                plan["source"]["revision"][:12],
                plan["order"][0]["calls"],
                theme,
            )
            save_figure(fig, args.out, f"matched-{args.study}-{n}-{m}", name, None, labels)
    files = sorted(args.out.glob("*.svg"))
    (args.out / "figures.sha256").write_text(
        "".join(f"{sha256(f.read_bytes()).hexdigest()}  {f.name}\n" for f in files)
    )


if __name__ == "__main__":
    main()
