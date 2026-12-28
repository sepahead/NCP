"""Verify the R1 evidence with the standard library and this checkout's SDK."""

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import sys
import tempfile
import zipfile
from collections import Counter
from itertools import combinations
from pathlib import Path

HERE = Path(__file__).resolve().parent
RECORD = HERE / "records"
MANIFEST = "42bd0c44be193cc9ff1e1d42cc4d2edf71762549dccf7b6a7c054c8761a315ea"
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "python")]

import capture
import ncp
import study
from wrist import CODES, FOLD, GROUPS, certificate, determines, require, survivors


def same(x, y):
    require(
        json.dumps(x, sort_keys=True, allow_nan=False) == json.dumps(y, sort_keys=True, allow_nan=False),
        "different evidence",
    )


def read(name):
    return json.loads((RECORD / name).read_bytes())


def files():
    path = RECORD / "inputs.sha256"
    require(capture.digest(path) == MANIFEST, "changed R1 input roster")
    for line in path.read_text().splitlines():
        digest, name = line.split("  ")
        require(capture.digest(HERE / name) == digest, f"wrong digest: {name}")


def decisions():
    data = read("decision.json")
    require((data["protocol"], data["pid_rs"], data["support"]) == ("R1", study.PID, 561), "wrong study")
    require(set(data["nats"]) == {c.name for c in CODES}, "missing alternative")
    total = 0
    for code in CODES:
        value = data["nats"][code.name]
        rows = code.table()
        require(set(range(code.symbols)) == {r[-1] for r in rows}, "wrong label alphabet")
        correct = certificate(rows)
        for key in ("clean", "critical"):
            atoms = value[key]
            numbers = [atoms[n] for n in ("informative", "misinformative", "shared", "joint_mi")]
            recomputed = study.shared(rows, key == "clean", numbers)
            # libm can round log() differently across hosts. The integer
            # decisions and support counts below must still agree exactly.
            loss = recomputed.pop("direct_log_loss")
            require(abs(loss - atoms["direct_log_loss"]) <= study.ATOL, "wrong direct log loss")
            same({k: v for k, v in atoms.items() if k != "direct_log_loss"}, recomputed)
        require((value["critical"]["conflicting_rows"] == 0) == correct, "wrong intersection forecast")
        injections = study.faults(code)
        require((sum(item["ambiguous"] for item in injections) == 0) == correct, "wrong recovery result")
        total += sum(item["tried"] for item in injections)
        same(value["replacements"], dict(zip("ABCD", injections, strict=True)))
        same(value["known_erasure"], all(determines(rows, g) for g in survivors(GROUPS)))
        same(value["one_field"], certificate(rows, [(i,) for i in range(5)]))
        same(value["two_fields"], certificate(rows, combinations(range(5), 2)))
        same(value["no_west"], certificate(rows, [(*g, 2) for g in GROUPS]))
        same(value["both_reducers"], certificate(rows, (*GROUPS, (0, 1, 2))))
        same(
            [value["symbols"], value["extra_bits"], value["grouped"]],
            [code.symbols, (code.symbols - 1).bit_length(), correct],
        )
    require(total == 2_788_170, "partial replacement schedule")
    print(f"R1: all six codes and {total:,} replacement assignments agree with the retained decisions")


def costs():
    data = read("cost.json")
    same(
        [data[k] for k in ("pid_rs", "units", "blocks", "repeats", "warmups")],
        [study.PID, "ns per table", 5, 32, 1],
    )
    require(set(data["summary"]) == {c.name for c in CODES}, "missing cost comparison")
    for methods in data["summary"].values():
        require(set(methods) == {"intersections", "pairs", "two_lookups", "pid_core"}, "wrong method")
        for record in methods.values():
            v = record["all"]
            require(len(v) == 5 and all(type(t) is float and 0 < t < 1e12 for t in v), "invalid cost block")
            same(
                [record["minimum"], record["maximum"], record["mean"]], [min(v), max(v), statistics.fmean(v)]
            )
            require(abs(record["sd"] - statistics.stdev(v)) <= 1e-8, "wrong cost dispersion")


def exchanges(path, run, ops):
    report = ncp.verify_transcript(path)
    require(report.ok and report.closed and report.chain_ok, "incomplete transcript")
    (session,) = report.sessions.values()
    require(session.role == "client" and session.complete and not session.repeats, "unexpected session")
    pairs = []
    records = iter(ncp.transcript.read(path).records)
    for op in ops:
        sent, received = next(records), next(records)
        require(
            (sent.kind, received.kind) == (ncp.transcript.SENT, ncp.transcript.RECEIVED), "wrong direction"
        )
        request, reply = (ncp.decode(r.frame, ncp.DEFAULT_BOUND) for r in (sent, received))
        require(
            request.message["op"] == op
            and reply.message["outcome"] == "ok"
            and request.identity == reply.message["request"],
            "wrong exchange",
        )
        pairs.append((request, reply))
    require(next(records, None) is None and pairs[0][0].message["body"]["run"] == run, "wrong run")
    return pairs


def replay(folder, run):
    name = run["run"]
    manifest = json.loads((folder / "manifest.json").read_bytes())
    require(manifest["ncp_commit"] == capture.SDK and manifest["run"] == name, "wrong simulator source")
    require(manifest["plan"] == run["plan"] == capture.digest(folder / "plan.json"), "wrong plan")
    same(json.loads((folder / "closed.json").read_bytes()), {"run": name, "sessions": 6})
    long = ["open", "prepare", *(["step"] * 64), "finish", "close"]
    short = ["open", *(["mix"] * 64), "close"]
    pairs = {
        k: exchanges(folder / f"{k}.ncpt", name, short if k.startswith("reducer-") else long)
        for k in manifest["sessions"]
    }
    require(len({p[0][0].message["session"] for p in pairs.values()}) == 6, "repeated session")
    sources = pairs["source-0"], pairs["source-1"]
    drive, brake = [s[1][1].message["body"]["ids"][0] for s in sources]
    for s in sources:
        require(s[1][1].message["body"]["nest"] == run["version"], "wrong NEST installation")
    journal = (folder / "ticks.jsonl").read_bytes().splitlines()
    for tick, (fields, raw) in enumerate(zip(run["ticks"], journal, strict=True), 1):
        a, b = (s[tick + 1][1] for s in sources)
        for response in (a, b):
            obs = response.message["body"]
            end = 20_000 * tick - 1_000
            same([obs[k] for k in ("tick", "start_us", "end_us")], [tick, max(0, end - 20_000), end])
            require(all(obs["start_us"] < t <= end for t, _ in obs["events"]), "late or early event")
        counts = Counter(gid for _, gid in a.message["body"]["events"])
        x, y = (counts[g] for g in drive)
        z = sum(gid in brake for _, gid in b.message["body"]["events"])
        east, proposal = pairs["reducer-0"][tick]
        west, _ = pairs["reducer-1"][tick]
        rows = east.message["body"]["rows"]
        same([rows[0], rows[2], rows[3]], [[b.identity, z], [a.identity, x], [a.identity, y]])
        for row in west.message["body"]["rows"][1:3]:
            same(row, [a.identity, y])
        body, echo = pairs["world-0"][tick + 1]
        sent = body.message["body"]
        require(sent["proposals"][0]["response"] == proposal.identity, "wrong reducer receipt")
        intent = "actuator_intent_acceleration_mps2"
        log = json.loads(raw)
        (entry,) = [o for o in log["owners"] if o["owner"] == "east" and o["status"] == "ok"]
        require(entry["evidence"]["response"] == echo.identity and log["tick"] == tick, "wrong tick")
        milli = 0
        for term in (-1000 * z, -100 * x, 1000 * y):
            milli = min(5000, max(-5000, milli + term))
        requested = milli / 1000
        same(
            [sent[intent][0], echo.message["body"]["frame"][intent][0], entry["evidence"]["intent"][0]],
            [requested] * 3,
        )
        row = FOLD.row(min(50, x + 10 * z), min(10, y))
        require(row[3] == 50 + milli // 100, "ordered clipping disagrees with projection")
        same(fields, [x, y, z, *row])


def archive(root):
    data = read("simulation.json")
    same(capture.report(data), read("observed.json"))
    names = {r["name"] + "/" + name: value for r in data["runs"] for name, value in r["files"].items()}
    with zipfile.ZipFile(RECORD / "exports.zip") as z:
        require(len(names) == len(z.namelist()) == 220 and set(names) == set(z.namelist()), "archive roster")
        for name, digest in names.items():
            path = root / name
            require(
                not Path(name).is_absolute() and len(Path(name).parts) == 2 and ".." not in Path(name).parts,
                "unexpected archive path",
            )
            require(z.getinfo(name).file_size <= 2**20, "oversized record")
            data_bytes = z.read(name)
            require(hashlib.sha256(data_bytes).hexdigest() == digest, "file digest mismatch")
            path.parent.mkdir(exist_ok=True)
            with path.open("xb") as stream:
                stream.write(data_bytes)
    for case in data["runs"]:
        replay(root / case["name"], case)
    print("R1: 20 complete simulations; 120 client recordings; 1,280 checked east wrist requests")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--unpack", type=Path, help="also retain the verified archive in a new directory")
    args = p.parse_args()
    files()
    study.controls()
    decisions()
    costs()
    if args.unpack:
        args.unpack.mkdir()
        archive(args.unpack)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            archive(Path(tmp))
    print("R1 retained evidence passed. This command did not rerun Rust, Lean or NEST.")
