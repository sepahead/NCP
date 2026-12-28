"""R1 finite support, direct counting, checked pid-rs results and optional cost study."""

from __future__ import annotations

import argparse
import json
import math
import platform
import statistics
import subprocess
import sys
from collections import Counter
from itertools import combinations, product
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from wrist import (
    CODES,
    FOLD,
    GROUPS,
    Code,
    Reader,
    certificate,
    determines,
    require,
    survivors,
)

PID = "ffb2168bca9fc6683349d9621639403dee51800f"
ATOL = 1e-10


def run(*args, cwd=None, text=None, timeout=90):
    return subprocess.run(
        args, cwd=cwd, input=text, check=True, text=True, timeout=timeout, stdout=subprocess.PIPE
    ).stdout.strip()


def exact_checkout(root, sha):
    require(run("git", "rev-parse", "HEAD", cwd=root) == sha, "unexpected checkout")
    require(not run("git", "status", "--porcelain", "--untracked-files=all", cwd=root), "dirty checkout")


def build(root, binary):
    """Use only the locked public pid-rs workspace. No SDK dependency change."""
    exact_checkout(root, PID)
    require(not binary.exists(), "use a fresh binary path")
    output = run(
        "cargo",
        "build",
        "--release",
        "--locked",
        "--no-default-features",
        "--lib",
        "-p",
        "pid-core",
        "--message-format=json-render-diagnostics",
        cwd=root,
        timeout=600,
    )
    artifacts = [a for a in map(json.loads, output.splitlines()) if a["reason"] == "compiler-artifact"]
    (lib,) = [
        p
        for a in artifacts
        if a["target"]["name"] == "pid_core"
        for p in a["filenames"]
        if p.endswith(".rlib")
    ]
    dirs = {
        Path(p).parent
        for a in artifacts
        for p in a["filenames"]
        if p.endswith((".rlib", ".rmeta", ".so", ".dylib", ".dll"))
    }
    run(
        "rustc",
        "--edition=2021",
        "-Copt-level=3",
        # Match the pinned release profile. Rust, not an older system linker,
        # must read the thin-LTO bitcode in the dependency archives.
        "-Clto=thin",
        "-Ccodegen-units=1",
        "-Dwarnings",
        HERE / "measure.rs",
        "--extern",
        f"pid_core={lib}",
        *(f"-Ldependency={d}" for d in sorted(dirs)),
        "-o",
        binary,
        cwd=root,
        timeout=180,
    )
    exact_checkout(root, PID)
    print(PID, run("rustc", "-V", cwd=root), run("cargo", "-V", cwd=root))


def measurements(binary, timing=False, shift=0):
    order = CODES[shift:] + CODES[:shift]
    data = "".join(c.name + " " + " ".join(str(r[-1]) for r in c.table()) + "\n" for c in order)
    lines = run(binary, "time" if timing else "read", text=data).splitlines()
    require([line.split()[0] for line in lines] == [c.name for c in order], "reader table identity")
    result = {}
    for line in lines:
        name, *values = line.split()
        require(len(values) == (5 if timing else 9), "wrong reader output shape")
        if timing:
            repeats, *cost = map(int, values)
            require(repeats == 32 and min(cost) > 0, "empty timing block")
            result[name] = [x / repeats for x in cost]
        else:
            success = int(values[0])
            require(success in (0, 1), "invalid support decision")
            result[name] = (bool(success), list(map(float, values[1:])))
    return result


def shared(rows, clean, numbers):
    # Independent literal union count for each row, without a PID formula library.
    pairs = [(q, (u, v), q) if clean else ((u, c), (w, c), q) for u, v, w, q, c in rows]
    totals = Counter(t for _, _, t in pairs)
    plus, minus, loss, entropy = [], [], [], []
    for a, b, t in pairs:
        union = [z for x, y, z in pairs if x == a or y == b]
        good = union.count(t)
        plus.append(math.log(len(pairs) / len(union)))
        minus.append(math.log(totals[t] / good))
        loss.append(math.log(len(union) / good))
        entropy.append(math.log(len(pairs) / totals[t]))
    p, m, gap, h = map(statistics.fmean, (plus, minus, loss, entropy))
    for expected, actual in zip((p, m, p - m, h), numbers, strict=True):
        require(math.isfinite(actual) and abs(expected - actual) <= ATOL, "pid-rs or counting mismatch")
    require(abs(h - numbers[2] - gap) <= ATOL, "wrong shared-information gap")
    return dict(
        zip(("informative", "misinformative", "shared", "joint_mi"), numbers, strict=True),
        direct_log_loss=gap,
        conflicting_rows=sum(x > 0 for x in loss),
    )


def faults(code: Code):
    """Enumerate assignments including unchanged values. Preserve multiplicity by group."""
    reader = Reader(code)
    total = []
    for group in GROUPS:
        tried = ambiguous = vulnerable = 0
        changes = tuple(product(*(range(code.dimensions()[i]) for i in group)))
        for source in code.table():
            fields = list(source)
            before = ambiguous
            for values in changes:
                for index, value in zip(group, values, strict=True):
                    fields[index] = value
                options = reader.candidates(tuple(fields))
                require(source[3] in options, "a supported command disappeared")
                ambiguous += len(options) > 1
                tried += 1
            vulnerable += before != ambiguous
        require(tried == 561 * len(changes), "replacement schedule changed")
        total.append({"tried": tried, "ambiguous": ambiguous, "affected_clean_rows": vulnerable})
    return total


def study(binary):
    rust = measurements(binary)
    result = {}
    for code in CODES:
        rows = code.table()
        require(len(rows) == len(set(rows)) == 561 and len({r[3] for r in rows}) == 101, "incomplete support")
        require({r[4] for r in rows} == set(range(code.symbols)), "incomplete alphabet")
        exact = certificate(rows)
        require(exact == rust[code.name][0], "Python and Rust disagree")
        erased = all(determines(rows, group) for group in survivors(GROUPS))
        values = rust[code.name][1]
        clean = shared(rows, True, values[:4])
        critical = shared(rows, False, values[4:])
        require(erased and clean["conflicting_rows"] == 0, "even a known erasure lost the command")
        require((critical["conflicting_rows"] == 0) == exact, "intersection classification differs")
        replacements = faults(code)
        require((not any(r["ambiguous"] for r in replacements)) == exact, "injections disagree")
        # Two independent baselines that ignore export grouping.
        one = certificate(rows, ((i,) for i in range(5)))
        two = certificate(rows, combinations(range(5), 2))
        no_west = certificate(rows, (tuple(set(g) | {2}) for g in GROUPS))
        larger = certificate(rows, (*GROUPS, (0, 1, 2)))
        require(no_west == larger == (code.symbols == 101), "lost side information control")
        result[code.name] = {
            "symbols": code.symbols,
            "extra_bits": (code.symbols - 1).bit_length(),
            "known_erasure": erased,
            "one_field": one,
            "two_fields": two,
            "grouped": exact,
            "no_west": no_west,
            "both_reducers": larger,
            "clean": clean,
            "critical": critical,
            "replacements": dict(zip("ABCD", replacements, strict=True)),
        }
    require({n for n, r in result.items() if r["grouped"]} == {"cap52", "full"}, "unexpected robust codes")
    return {"protocol": "R1", "pid_rs": PID, "support": 561, "nats": result}


def timings(binary):
    blocks = [measurements(binary, timing=True, shift=i) for i in range(5)]
    methods = ["intersections", "pairs", "two_lookups", "pid_core"]
    summary = {}
    for c in CODES:
        summary[c.name] = {}
        for j, method in enumerate(methods):
            v = [b[c.name][j] for b in blocks]
            summary[c.name][method] = {
                "mean": statistics.fmean(v),
                "sd": statistics.stdev(v),
                "minimum": min(v),
                "maximum": max(v),
                "all": v,
            }
    return {
        "protocol": "R1",
        "clock": "Rust Instant",
        "units": "ns per table",
        "blocks": 5,
        "repeats": 32,
        "warmups": 1,
        "pid_rs": PID,
        "system": platform.system(),
        "machine": platform.machine(),
        "summary": summary,
    }


def controls():
    reader = Reader()
    for i, limit in enumerate(FOLD.dimensions()):
        for invalid in (-1, limit, True, 0.0, None):
            fields = list(FOLD.row(14, 7))
            fields[i] = invalid
            try:
                reader.recover(tuple(fields))
            except ValueError:
                pass
            else:
                raise ValueError("accepted bad field")
    for data in [(), (14, 7, 7, 100), (14, 7, 7, 100, 51, 9), (50, 1, 2, 100, 35)]:
        try:
            reader.recover(data)
        except ValueError:
            pass
        else:
            raise ValueError("accepted unsupported row")
    low = Reader(next(c for c in CODES if c.name == "low6"))
    witness = (14, 0, 0, 100, 36)
    require(low.candidates(witness) == {36, 100}, "lost ambiguous witness")
    try:
        low.recover(witness)
    except ValueError:
        pass
    else:
        raise ValueError("guessed a command")
    require(reader.recover(witness) == 36, "wrong cap-aware decision")
    require(reader.recover((14, 0, 0, 100, 51)) == 100, "missing saturation label")
    for data, groups in [((), GROUPS), (FOLD.table(), ())]:
        try:
            certificate(data, groups)
        except ValueError:
            pass
        else:
            raise ValueError("vacuous decision")
    print("R1: invalid, absent, incompatible, ambiguous and capped controls passed")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="op", required=True)
    sub.add_parser("controls")
    make = sub.add_parser("build")
    make.add_argument("pid_rs", type=Path)
    make.add_argument("binary", type=Path)
    for op in ("study", "time"):
        sub.add_parser(op).add_argument("binary", type=Path)
    args = p.parse_args()
    if args.op == "build":
        build(args.pid_rs.resolve(strict=True), args.binary.resolve())
    elif args.op == "controls":
        controls()
    else:
        emit = study if args.op == "study" else timings
        print(json.dumps(emit(args.binary.resolve(strict=True)), allow_nan=False, sort_keys=True, indent=2))
