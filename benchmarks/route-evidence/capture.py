"""R1 simulation and readback. Only import trusted, pinned source checkouts."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from itertools import product
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from study import exact_checkout
from wrist import CODES, FOLD, Reader, certificate, command, require

SDK = "52716db0f7448b1caf7ddc1bb9ddd788d34f69a0"
APP = "89ef72fe93ef155a39794dee6f580e0a23848308"
EXAMPLE = "5d356990456a05b81ec61397e178a31018b8f9cbf4ffe8bbc0603a00150dbfff"
REDUCER = "a6c9fbfc2f04b559c00fadc4ff58deae1124b1db0a6b786ad064deef96c8e8ee"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def schedules(template):
    inputs = [
        (0, 1200, 900, 600, 1100),
        (2000, 0, 0, 0, 0),
        (0, 2000, 0, 0, 2000),
        (2000, 0, 2000, 2000, 1200),
        (1200, 1600, 0, 900, 600),
    ]
    for seed in range(20261228, 20261233):
        rng = random.Random(seed)
        inputs.append(tuple(rng.randrange(0, 2001, 100) for _ in range(5)))
    for currents in inputs:
        d = deepcopy(template)
        d["steps"] = 64
        a, b = d["kernels"]
        a["populations"][0]["currents_pa"] = list(currents[:2])
        b["populations"][0]["currents_pa"] = list(currents[2:4])
        b["populations"][1]["currents_pa"] = [currents[-1]]
        yield d, currents


def grid(api, plan):
    """Count-level controls only. No claim that the cells fire at every possible rate."""
    ncp = api.ncp
    r = api.routes
    checks = 0
    points = [(u, v, 0) for u in range(51) for v in range(11)]
    points += list(product((0, 1, 14, 49, 50, 51, 200), (0, 1, 7, 9, 10, 11, 200), (0, 1, 4, 5, 6, 400)))
    with ThreadPoolExecutor(max_workers=1) as pool:
        link, server = ncp.channel_pair(capacity=1)
        worker = pool.submit(ncp.serve_channel, ncp.Owner(r.REDUCER, r.Reducer(plan, "east")), server)
        try:
            with ncp.Client(link, r.REDUCER, retries=0, timeout=10) as client:
                for x, y, z in points:
                    u, v = min(50, x + 10 * z), min(10, y)
                    request = {
                        "plan": plan.identity,
                        "world": "east",
                        "tick": 1,
                        "previous": "1" * 64,
                        "state": "2" * 64,
                        "rows": [
                            ["a" * 64, z],
                            ["a" * 64, min(200, z)],
                            ["b" * 64, x],
                            ["b" * 64, y],
                            ["b" * 64, x + y],
                        ],
                    }
                    answer = client.call("mix", request)
                    require(answer.body == api.mix(plan, "east", request), "direct reducer mismatch")
                    require(
                        answer.body["acceleration_mps2"][0] == (command(u, v) - 50) / 10,
                        "projection differs from ordered reduction",
                    )
                    checks += 1
        finally:
            link.close()
        require(worker.result(timeout=10) == "closed", "reducer did not close normally")
    require(checks == 855, "partial reducer controls")
    return checks


def extract(api, plan, out, version):
    summary = api.routes.verify(out)
    require(
        (summary["ticks"], summary["nest"], summary["completed_us"], summary["unread_us"])
        == (64, version, 1_279_000, 1000),
        "wrong run or time bounds",
    )
    require(plan.identity == api.Plan(api.load(out / "plan.json")).identity, "plan substitution")
    # Reuse CREBAIN's independent scalar oracle: rederive every input from sender events,
    # apply the gains in order and compare all requested and echoed axes on both worlds.
    api.Simulations().check_reference(plan.data, out)
    east, west = (api.decoded(out / f"reducer-{n}.ncpt") for n in (0, 1))
    body = api.decoded(out / "world-0.ncpt")
    reader = Reader()
    points = []
    for tick, entry in enumerate(api.ticks(out), 1):
        require(entry["tick"] == tick, "nonconsecutive journal")
        rows = east[2 * tick].message["body"]["rows"]
        west_rows = west[2 * tick].message["body"]["rows"]
        z, _, x, y, drive = [r[1] for r in rows]
        require(x + y == drive, "drive count mismatch")
        require(west_rows[1] == west_rows[2] == rows[3], "different drive source or observation")
        u, v, w = min(50, x + 10 * z), min(y, 10), min(west_rows[1][1], 10)
        requested = body[2 + 2 * tick].message["body"]["actuator_intent_acceleration_mps2"][0]
        (journal,) = [r["evidence"]["intent"][0] for r in entry["owners"] if r["owner"] == "east"]
        q = command(u, v)
        require(requested == journal == (q - 50) / 10, "wrong or off-grid intent")
        row = (u, v, w, 50 + round(10 * requested), FOLD.encode(50 + round(10 * journal)))
        require(row == FOLD.row(u, v) and reader.recover(row) == q, "wrong projected row")
        points.append([x, y, z, *row])
    require(len(points) == 64, "missing ticks")
    return summary, points


def capture(api, root, interpreters):
    template = api.example("many-to-many")
    body = None
    if interpreters:
        root.mkdir()
        body = api.build() / "crebain-ncp-simulation"
    else:
        require(root.is_dir(), "missing archive")
    checks = grid(api, api.Plan(template))
    runs = []
    for version in ("3.10.0", "3.11.0"):
        for i, (data, currents) in enumerate(schedules(template)):
            name = f"{version}-{i:02d}"
            print(name, file=sys.stderr, flush=True)
            folder = root / name
            plan = api.Plan(data)
            if interpreters:
                live = api.routes.run(plan, folder, body, interpreters[version])
                (folder / "live.json").write_text(api.routes.encode(live))
            summary, points = extract(api, plan, folder, version)
            require((folder / "live.json").read_text() == api.routes.encode(summary), "live/replay mismatch")
            files = {p.name: digest(p) for p in sorted(folder.iterdir())}
            require(len(files) == 11 and len(list(folder.glob("*.ncpt"))) == 6, "unexpected archive")
            runs.append(
                {
                    "name": name,
                    "run": summary["run"],
                    "version": version,
                    "plan": plan.identity,
                    "currents_pa": currents,
                    "ticks": points,
                    "files": files,
                }
            )
    require(len({r["run"] for r in runs}) == len(runs) == 20, "missing or duplicate run")
    require({p.name for p in root.iterdir()} == {r["name"] for r in runs}, "unexpected run")
    return {
        "protocol": "R1",
        "sdk": SDK,
        "crebain": APP,
        "reducer_controls": checks,
        "columns": ["x", "y", "z", "u", "v", "west", "q", "cap52"],
        "runs": runs,
    }


def report(data):
    require(
        (data["protocol"], data["crebain"], data["sdk"], data["reducer_controls"]) == ("R1", APP, SDK, 855),
        "wrong inputs",
    )
    runs = data["runs"]
    require(len(runs) == 20 and len({r["run"] for r in runs}) == 20, "incomplete run set")
    require(data["columns"] == ["x", "y", "z", "u", "v", "west", "q", "cap52"], "changed labels")
    output = {}
    for j, version in enumerate(("3.10.0", "3.11.0")):
        cases = []
        for i, entry in enumerate(runs[10 * j : 10 * j + 10]):
            require(entry["name"] == f"{version}-{i:02d}" and entry["version"] == version, "run order")
            require(len(entry["ticks"]) == 64 and len(entry["files"]) == 11, "partial run")
            for fields in entry["ticks"]:
                require(len(fields) == 8 and all(type(n) is int and n >= 0 for n in fields), "invalid row")
                x, y, z, *row = fields
                require(x <= 200 and y <= 200 and z <= 400, "outside observation window")
                require(tuple(row) == FOLD.row(min(50, x + 10 * z), min(y, 10)), "inconsistent projection")
                cases.append(tuple(row))
        q = Counter(r[3] for r in cases)
        output[version] = {
            "ticks": len(cases),
            "distinct_inputs": len({r[:2] for r in cases}),
            "distinct_requests": len(q),
            "at_upper_limit": q[100],
            "at_lower_limit": q[0],
            "by_run": [len({r[6] for r in e["ticks"]}) for e in runs[10 * j : 10 * j + 10]],
            "observed_only": {c.name: certificate(tuple(c.row(*r[:2]) for r in cases)) for c in CODES},
        }
    output["identical_paired_projections"] = sum(
        a["ticks"] == b["ticks"] for a, b in zip(runs[:10], runs[10:], strict=True)
    )
    return output


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cmd = cli.add_subparsers(dest="op", required=True)
    for op in ("run", "read"):
        sub = cmd.add_parser(op)
        sub.add_argument("crebain", type=Path)
        sub.add_argument("out", type=Path)
        if op == "run":
            sub.add_argument("nest310", type=Path)
            sub.add_argument("nest311", type=Path)
    cmd.add_parser("report").add_argument("record", type=Path)
    a = cli.parse_args()
    if a.op == "report":
        return report(json.loads(a.record.read_bytes()))
    app = a.crebain.resolve(strict=True)
    sdk = Path(os.environ["CREBAIN_NCP_PYTHON"]).resolve(strict=True).parent
    exact_checkout(app, APP)
    exact_checkout(sdk, SDK)
    directory = app / "integrations/ncp2-routes"
    require(digest(directory / "examples/many-to-many.json") == EXAMPLE, "unexpected plan bytes")
    require(digest(directory / "exchange.py") == REDUCER, "unexpected reducer bytes")
    sys.path.insert(0, str(directory))
    import test_routes as api

    interpreters = {"3.10.0": a.nest310, "3.11.0": a.nest311} if a.op == "run" else None
    data = capture(api, a.out, interpreters)
    exact_checkout(app, APP)
    exact_checkout(sdk, SDK)
    report(data)
    return data


if __name__ == "__main__":
    print(json.dumps(main(), allow_nan=False, separators=(",", ":"), sort_keys=True))
