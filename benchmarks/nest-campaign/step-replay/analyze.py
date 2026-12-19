"""Rebuild 72 descriptive rows from all 576 records and the separate Rust recount."""

from collections import defaultdict
from copy import deepcopy
import csv
from datetime import datetime
from hashlib import sha256
import io
from pathlib import Path
import statistics
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from evidence_rows import decode, exact, require

FILES = {
    "inputs.sha256": "09096c2f7ca369e2a3ef72f8b47598a1a992a71d0926d34b406fe00c56fafebb",
    "results/plan.json": "220e474fcd591858c929dfa43bfcd83e6e036975e7841c540317737dd628ba81",
    "results/observations.jsonl": "77bd459b076a1798208252fd586e1dbc560600ef5d2a137dac4b2f2fafcfc648",
    "results/recount.csv": "4547cb391c46646e9cf5442ec1728a2f0abdd784d99346c62378ae29f8341af8",
    "results/example.jsonl": "bfc12a362a124c18982fb0f9dd755a730607a94eed7dc07c8edfcc57271fa67d",
    "results/captures.sha256": "ea28b5e8f7524b250cb0084a2ed4459739f3136f80165a5fc49899bd4aad237c",
}
NETWORKS = ["alpha", "brunel", "aeif", "hh", "izhikevich", "gif", "precise", "brunel_stdp"]
GROUP = ("network", "n", "threads", "delta_ms")
ARMS = {"whole", "stepped", "python", "rust"}
COUNTS = ("replies", "spikes", "vm", "offset_bits_nonzero", "quiet", "peak")
DIGESTS = {"spike_digest", "voltage_digest"}


def inventory():
    for name, digest in FILES.items():
        require(sha256((HERE / name).read_bytes()).hexdigest() == digest, name)
    sources = (HERE / "inputs.sha256").read_text().splitlines()
    require(len(sources) == 38, "source count")
    for line in sources:
        digest, name = line.split("  ")
        if name.startswith("benchmarks/"):
            require(sha256((HERE.parents[2] / name).read_bytes()).hexdigest() == digest, name)


def design():
    cases = []
    for b in range(8):
        keys = [f"{b}/{name}/{n}/{threads}/{interval}"
                for threads in (1, 2, 4, 8) for name in NETWORKS for interval in (1, 5)
                for n in ((1000, 10000) if name == "brunel" else (1000,))]
        for key in sorted(keys, key=lambda x: sha256(x.encode("ascii")).digest()):
            _, name, n, threads, interval = key.split("/")
            cases.append(dict(network=name, n=int(n), threads=int(threads), delta_ms=int(interval),
                              seed=20261220 + b))
    return cases


def collect(plan, rows, rust):
    require(set(plan) == {"cases", "development", "protocol", "source", "python", "numpy", "binary", "controls"}
            and plan["development"] is False and plan["source"] == FILES["inputs.sha256"]
            and plan["protocol"] == sha256((HERE.parent / "PROTOCOL-CONTENT-6.md").read_bytes()).hexdigest()
            and len(plan["controls"]) == len(set(plan["controls"])) == 21, "study")
    cases = design()
    require(exact(plan["cases"]) == exact(cases) and len(rows) == len(rust) == len(cases) == 576, "roster")
    groups = defaultdict(list)
    previous = None
    for i, (spec, row, counts) in enumerate(zip(cases, rows, rust, strict=True)):
        require(set(row) == {"spec", "started", "elapsed_ns", "comparisons"}
                and exact(spec) == exact(row["spec"]), "setting")
        at = datetime.fromisoformat(row["started"])
        require(at.utcoffset() is not None and (previous is None or previous < at), "chronology")
        previous = at
        require(set(row["elapsed_ns"]) == ARMS and all(type(v) is int and v > 0
                for v in row["elapsed_ns"].values()), "clock")
        info = row["comparisons"]
        require(set(info) == {"reference", "boundaries", "python", "rust"}, "arms")
        mono, direct = info["reference"], info["boundaries"]
        require(set(mono) == DIGESTS | {"spikes", "vm", "offset_bits_nonzero"}
                and set(direct) == DIGESTS | {"replies", "quiet", "peak"}, "columns")
        for arm in info.values():
            for key in DIGESTS:
                d = arm[key]
                require(type(d) is str and len(d) == 64 and bytes.fromhex(d).hex() == d, "digest")
        for arm in ("python", "rust"):
            require(exact(info[arm]) == exact({k: direct[k] for k in DIGESTS | {"replies"}}), "host")
        numbers = {k: (mono if k in mono else direct)[k] for k in COUNTS}
        n = numbers["replies"]
        require(all(type(v) is int for v in numbers.values()) and n == 2000 // spec["delta_ms"]
                and 0 <= numbers["quiet"] < n and numbers["vm"] == 399800
                and 1 <= numbers["peak"] <= numbers["spikes"] <= (n - numbers["quiet"]) * numbers["peak"]
                and 0 <= numbers["offset_bits_nonzero"] <= numbers["spikes"], "numbers")
        require(counts == {"case": str(i), **{k: str(v) for k, v in numbers.items()}}, "recount")
        groups[tuple(spec[k] for k in GROUP)].append(numbers)
    require(len(groups) == 72 and all(len(v) == 8 for v in groups.values()), "replications")
    return groups


def statistics_csv(groups):
    output = io.StringIO()
    table = csv.writer(output, lineterminator="\n")
    table.writerow((*GROUP, "runs", *[f"{k}_{j}" for k in COUNTS for j in ("mean", "sd", "median", "min", "max")]))
    for key, rows in sorted(groups.items()):
        cells = [*key, len(rows)]
        for name in COUNTS:
            v = [r[name] for r in rows]
            cells.extend((f"{statistics.mean(v):.3f}", f"{statistics.stdev(v):.3f}",
                          f"{statistics.median(v):.1f}", min(v), max(v)))
        table.writerow(cells)
    return output.getvalue()


def retained():
    inventory()
    plan = decode((HERE / "results/plan.json").read_bytes())
    rows = [decode(s) for s in (HERE / "results/observations.jsonl").read_bytes().splitlines()]
    with (HERE / "results/recount.csv").open(newline="", encoding="ascii") as source:
        reader = csv.DictReader(source)
        require(tuple(reader.fieldnames) == ("case", *COUNTS), "CSV columns")
        rust = list(reader)
    return plan, rows, rust


def example():
    inventory()
    cases = design()
    sample = [decode(s) for s in (HERE / "results/example.jsonl").read_bytes().splitlines()]
    require(len(sample) == 8, "eight samples")
    for seed, row in enumerate(sample, 20261220):
        require(type(row["case"]) is int and type(row["seed"]) is int and row["seed"] == seed
                and cases[row["case"]] == dict(network="brunel", n=1000, threads=4, delta_ms=1, seed=seed)
                and len(row["replies"]) == 20, "sample setting")
        for i, reply in enumerate(row["replies"]):
            require(set(reply) == {"spikes", "voltage"} and len(reply["voltage"]) == (200 if i else 0),
                    "meter readout")
            for name, items in reply.items():
                require(items == sorted(items), "sample order")
                for cell, t, bits in items:
                    require(type(cell) is int and 1 <= cell <= (20 if name == "voltage" else 1000)
                            and type(t) is int and 1 <= t <= (i + 1) * 10
                            and len(bits) == 16 and bytes.fromhex(bits).hex() == bits, "sample")
    return sample


def controls(plan, rows, rust):
    for reason in ("study", "roster", "setting", "clock", "arms", "columns", "digest", "host", "numbers", "recount"):
        p, a, r = deepcopy((plan, rows, rust))
        v = a[0]["comparisons"]
        if reason == "study":
            p["development"] = 0
        elif reason == "roster":
            a.pop()
        elif reason == "setting":
            a[0]["spec"]["threads"] = True
        elif reason == "clock":
            a[0]["elapsed_ns"]["rust"] = 0
        elif reason == "arms":
            del v["python"]
        elif reason == "columns":
            v["reference"]["extra"] = 0
        elif reason == "digest":
            v["rust"]["spike_digest"] = ""
        elif reason == "host":
            v["python"]["voltage_digest"] = "0" * 64
        elif reason == "numbers":
            v["reference"]["vm"] = 399800.0
        else:
            r[0]["peak"] = "0"
        try:
            collect(p, a, r)
        except ValueError as exc:
            require(str(exc) == reason, "wrong control")
        else:
            raise RuntimeError(f"accepted {reason}")


def main():
    require(sys.argv[1:] in ([], ["--emit"]), "use --emit or no argument")
    data = retained()
    sample = example()
    require(sample[0]["replies"][11]["spikes"][0] == [32, 114, "0000000000000000"]
            and [len(x["spikes"]) for x in sample[0]["replies"][11:13]] == [7, 31],
            "worked example")
    groups = collect(*data)
    results = statistics_csv(groups)
    controls(*data)
    if len(sys.argv) > 1:
        sys.stdout.write(results)
        return
    require((HERE / "results/settings.csv").read_bytes() == results.encode("ascii"), "settings")
    print("576 observations, 72 settings, ten altered records rejected")
    for key in COUNTS:
        numbers = [r[key] for group in groups.values() for r in group]
        print(key, max(numbers) if key == "peak" else sum(numbers))


if __name__ == "__main__":
    main()
