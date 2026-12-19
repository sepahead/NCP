"""Compare the exact earlier README with all three blocks, at its own precision."""

from hashlib import sha256
from pathlib import Path
from statistics import median
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from check_timings import check, inventory, load
from evidence_rows import require

GUIDE = "212beeab9dd4fd3bd21b7fb49d9e75bf8fa7419c5367b0a5fc8fc7a68502ec40"


def arm(name, language):
    if name.startswith("NCP 2"):
        return f"ncp2-{language}-{language}-" + name.split()[2].lower()
    if name.startswith("NCP 1"):
        return f"ncp1-{language}-{language}-pipe"
    if name.startswith("Raw"):
        return f"raw-{language}-pipe"
    product, channel = name.split(", ")
    key = "grpc" if product.startswith("gRPC") else {
        "Zenoh": "zenoh", "ZeroMQ": "zmq", "HTTP/1.1": "http"
    }[product]
    return f"{key}-{language}-" + channel.split()[0].lower()


def main():
    if len(sys.argv) != 2:
        raise SystemExit("Pass the README.md from 4dc4746 as the only argument")
    raw = Path(sys.argv[1]).read_bytes()
    require(sha256(raw).hexdigest() == GUIDE, "expected the unedited guide at 4dc4746")
    inventory()
    folder = "comparison/results-6"
    plan, rows, report = load(folder)
    check(folder, plan, rows, report)
    section = raw.decode("utf-8").split("### Time of one call\n")[1].split("In Rust, NCP 2")[0]
    observed = set()
    errors = [0, 0]
    for line in section.splitlines():
        if "client and server" in line:
            language = line.split()[1].lower()
        if not line.startswith("|") or " / " not in line:
            continue
        name, *cells = (item.strip() for item in line.strip("|").split("|"))
        for cell, n in zip(cells, (0, 127, 1788, 87381), strict=True):
            if cell == "not measured":
                continue
            key = f"{arm(name, language)}-n{n}"
            require(key not in observed, "duplicate row")
            observed.add(key)
            runs = [r for r in rows if r["config"] == key]
            require(len(runs) == 3, "missing run")
            for j, (field, old) in enumerate(zip(("median_us", "p99_us"), cell.split(" / "), strict=True)):
                val = median(r[field] for r in runs)
                rebuilt = format(val, ",.1f" if "." in old else ",.0f")
                if old != rebuilt:
                    errors[j] += 1
                    print(key, field, old, "->", rebuilt)
    print(f"{len(observed)} measurements, median differences {errors[0]}, p99 differences {errors[1]}")
    require(len(observed) == 70 and errors == [0, 67], "earlier discrepancies changed")


if __name__ == "__main__":
    main()
