"""Rebuild the README, design and same-link tables from the retained block statistics."""

from pathlib import Path
from statistics import median
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from check_timings import check, inventory, load
from evidence_rows import require

ARMS = {
    "Rust": [
        ("NCP 2, pipe", "ncp2-rust-rust-pipe"),
        ("NCP 2, Unix socket", "ncp2-rust-rust-unix"),
        ("NCP 2, TCP", "ncp2-rust-rust-tcp"),
        ("gRPC (tonic), Unix socket", "grpc-rust-unix"),
        ("gRPC (tonic), TCP", "grpc-rust-tcp"),
        ("gRPC (tonic), TCP + SHA", "grpc-rust-tcp-sha256"),
        ("Zenoh, TCP", "zenoh-rust-tcp"),
        ("Raw pipe", "raw-rust-pipe"),
        ("Raw pipe + SHA", "raw-rust-pipe-sha256"),
    ],
    "Python": [
        ("NCP 2, pipe", "ncp2-python-python-pipe"),
        ("NCP 2, Unix socket", "ncp2-python-python-unix"),
        ("NCP 2, TCP", "ncp2-python-python-tcp"),
        ("ZeroMQ, ipc", "zmq-python-ipc"),
        ("ZeroMQ, TCP", "zmq-python-tcp"),
        ("ZeroMQ, TCP + SHA", "zmq-python-tcp-sha256"),
        ("Zenoh, TCP", "zenoh-python-tcp"),
        ("HTTP/1.1, TCP", "http-python-tcp"),
        ("gRPC (grpcio), Unix socket", "grpc-python-unix"),
        ("gRPC (grpcio), TCP", "grpc-python-tcp"),
        ("gRPC (grpcio), TCP + SHA", "grpc-python-tcp-sha256"),
        ("Raw pipe", "raw-python-pipe"),
        ("Raw pipe + SHA", "raw-python-pipe-sha256"),
    ],
}


def table(folder):
    plan, rows, report = load(folder)
    check(folder, plan, rows, report)
    if folder.startswith("comparison"):
        lines = []
        for lang, arms in ARMS.items():
            lines.extend([f"| {lang} client and server | 0 spikes | 127 spikes | 1,788 spikes | 87,381 spikes |",
                          "| --- | ---: | ---: | ---: | ---: |"])
            for label, arm in arms:
                cells = [label]
                for n in (0, 127, 1788, 87381):
                    runs = [r for r in rows if r["config"] == f"{arm}-n{n}"]
                    require(len(runs) == 3, "missing call measurement")
                    cells.append(" / ".join(f"{median(r[key] for r in runs):,.1f}" for key in ("median_us", "p99_us")))
                lines.append("| " + " | ".join(cells) + " |")
            lines.append("")
        return "\n".join(lines).strip()
    lines = ["| Coupling | Median (µs) | 99th percentile (µs) |", "| --- | ---: | ---: |"]
    for title, arm in [("NCP 2, Rust host", "ncp2-rs"), ("NCP 2, Python host", "ncp2-py"),
                       ("Raw pipe", "chunked-pipe")]:
        cells = [title]
        for key in ("median_us", "p99_us"):
            values = []
            for n in (1000, 10000):
                for threads in (1, 4, 8):
                    selected = [r["overhead_us"][key] for r in rows
                                if r["config"] == f"D1-brunel-n{n}-t{threads}-d1-{arm}"]
                    require(len(selected) == 3, "missing NEST setting")
                    values.append(median(selected))
            cells.append(f"{min(values):.1f} to {max(values):.1f}")
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def check_table(text, block, slug):
    require(text.count(block) == text.count(f"<!-- timings-{slug}:begin -->") ==
            text.count(f"<!-- timings-{slug}:end -->") == 1, "wrong table of " + slug)


def comparisons():
    folder = "comparison/results-6"
    plan, runs, report = load(folder)
    check(folder, plan, runs, report)

    def statistic(arm, count, key="median_us"):
        rows = [r for r in runs if r["config"] == f"{arm}-n{count}"]
        require(sorted(r["block"] for r in rows) == [0, 1, 2], "missing comparison block")
        return median(r[key] for r in rows)

    tcp = ["| Language and program | No spikes | 87,381 spikes (about 1 MiB) |", "| --- | ---: | ---: |"]
    for label, arm in (
        ("Rust NCP 2", "ncp2-rust-rust-tcp"),
        ("Rust gRPC", "grpc-rust-tcp-sha256"),
        ("Rust Zenoh", "zenoh-rust-tcp-sha256"),
        ("Python NCP 2", "ncp2-python-python-tcp"),
        ("Python gRPC", "grpc-python-tcp-sha256"),
        ("Python ZeroMQ", "zmq-python-tcp-sha256"),
        ("Python HTTP/1.1", "http-python-tcp-sha256"),
        ("Python Zenoh", "zenoh-python-tcp-sha256"),
    ):
        tcp.append(f"| {label} | {statistic(arm, 0):,.1f} | {statistic(arm, 87381):,.1f} |")
    echo = ["| Checked pipe, no spikes | Median target | Median | Median of block 99th percentiles |",
            "| --- | ---: | ---: | ---: |"]
    for language, arm, target in (("Rust", "ncp2-rust-rust-pipe", 15), ("Python", "ncp2-python-python-pipe", 150)):
        echo.append(f"| {language} | ≤{target} µs | {statistic(arm, 0):.1f} µs | {statistic(arm, 0, 'p99_us'):.3f} µs |")
    return {"tcp": "\n".join(tcp), "echo": "\n".join(echo)}


def check_design_tables(emit):
    docs = ROOT.parent / "docs/design"
    for slug, rows in comparisons().items():
        block = f"<!-- timings-{slug}:begin -->\n{rows}\n<!-- timings-{slug}:end -->"
        if emit:
            print(block)
            continue
        if slug == "echo":
            text = (docs / "NCP-2-DESIGN.md").read_text(encoding="utf-8")
            edits = (("16.250", "13.800"), ("64.084", "45.800"))
        else:
            text = (docs / "NCP-2-COMPARISON.md").read_text(encoding="utf-8")
            edits = (("898.6", "763.2"), ("929.2", "181.9"))  # different link or integrity setting
        check_table(text, block, slug)
        wrong = [text.replace(block, ""), text + block]
        for before, after in edits:
            require(block.count(before) == 1, "wrong comparison control")
            wrong.append(text.replace(block, block.replace(before, after)))
        for altered in wrong:
            try:
                check_table(altered, block, slug)
            except ValueError as exc:
                require(str(exc) == "wrong table of " + slug, "unrelated error")
            else:
                raise RuntimeError("incorrect design table passed")


def main():
    inventory()
    require(sys.argv[1:] in ([], ["--emit"], ["--emit-design"]), "expected --emit, --emit-design or no arguments")
    if sys.argv[1:] != ["--emit"]:
        check_design_tables(bool(sys.argv[1:]))
        if sys.argv[1:]:
            return
    readme = (ROOT.parent / "README.md").read_text(encoding="utf-8")
    for folder, slug in [("comparison/results-6", "calls"), ("nest-campaign/results-6", "steps")]:
        block = f"<!-- timings-{slug}:begin -->\n{table(folder)}\n<!-- timings-{slug}:end -->"
        if len(sys.argv) > 1:
            print(block)
        else:
            check_table(readme, block, slug)
            for changed in (readme.replace(block, ""), readme + block,
                            readme.replace("76.3 / 107.3", "76.3 / 93.7") if slug == "calls"
                            else readme.replace("31.8 to 74.3", "31.8 to 74.2")):
                try:
                    check_table(changed, block, slug)
                except ValueError as exc:
                    require(str(exc) == "wrong table of " + slug, "unrelated error")
                else:
                    raise RuntimeError("incorrect table passed")


if __name__ == "__main__":
    main()
