"""Replay local captures and keep early device reads from all eight seeds."""

from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import analyze
import compare
from analyze import ARMS, decode, exact, require


def read(captures):
    plan, rows, rust = analyze.retained()
    analyze.collect(plan, rows, rust)
    require((captures / "plan.json").read_bytes() == (HERE / "results/plan.json").read_bytes(), "plan")
    require(len([p for p in captures.iterdir() if p.is_dir()]) == len(rows), "directories")
    samples, raw = [], []
    for i, record in enumerate(rows):
        root = captures / f"{i:04}"
        require(exact(decode((root / "observation.json").read_bytes())) == exact(record), "observation")
        spec, arms = record["spec"], {}
        for name in sorted(ARMS):
            status = (root / f"{name}.status").read_text().split()
            require(status == ["0", str(record["elapsed_ns"][name]), "False"], "exit")
            out = (root / f"{name}.out").read_bytes().splitlines()
            require(sum(s.startswith(b"{") for s in out) == 1, "output")
            path = root / f"{name}.bin"
            raw.append(f"{sha256(path.read_bytes()).hexdigest()}  {root.name}/{name}.bin\n")
            arms[name] = path, decode(out[-1])
        fresh = compare.evaluate(arms, spec["n"], 2000 // spec["delta_ms"])
        require(exact(fresh) == exact(record["comparisons"]), f"record {i}")
        if (spec["network"], spec["n"], spec["threads"], spec["delta_ms"]) == ("brunel", 1000, 4, 1):
            # Sorted triples have the one-based cell, grid index and hexadecimal binary64 bytes.
            arrays, sizes = compare.unpack(arms["stepped"][0].read_bytes(), 2000)
            sample = dict(case=i, seed=spec["seed"], replies=[])
            offsets = [0, 0]
            for j in range(20):
                entry = {}
                for k, kind in enumerate(("spikes", "voltage")):
                    start = offsets[k]
                    end = start + sizes[k][j]
                    ids, grid, values = (v[start:end] for v in arrays[k*3:k*3+3])
                    entry[kind] = sorted([int(cell), int(t), v.tobytes().hex()]
                                         for cell, t, v in zip(ids, grid, values, strict=True))
                    offsets[k] = end
                sample["replies"].append(entry)
            samples.append(sample)
        if i % 16 == 0:
            print(i, "replayed", flush=True)
    require(len(raw) == 2304 and len(samples) == 8, "capture count")
    return {"captures.sha256": "".join(raw), "example.jsonl": "".join(exact(row) + "\n" for row in samples)}


def main():
    if len(sys.argv) != 3:
        raise SystemExit("Pass the full run directory and an empty output directory")
    print(compare.controls())
    contents = read(Path(sys.argv[1]))
    for name, text in contents.items():
        with (Path(sys.argv[2]) / name).open("xb") as target:
            target.write(text.encode("ascii"))
    print("All 576 trial observations agree on readback.")


if __name__ == "__main__":
    main()
