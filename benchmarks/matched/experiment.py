"""Fixed schedule, direct reference and independent reader for matched calls."""

from __future__ import annotations

from collections import defaultdict
from hashlib import sha256
from pathlib import Path
import random
import re
import statistics as stats
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from evidence_rows import decode, exact, number, require

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


# Independent of the workers: emit the full sequence from a closed form.
def pairs(job):
    n, m, seed = job["inputs"], job["outputs"], job["seed"]
    for t in range(job["calls"] + job["warmup"]):
        if job["study"] == "spikes":
            yield [t, m], [t, m]
            continue
        if job["study"] == "graph":
            tick = t + 1
            total = (seed + tick) * n * (n + 1) // 2 + (n - 1) * n * (n + 1) // 3
            yield [tick], [tick, *(seed + tick + i for i in range(n)), *(total + j for j in range(m))]
            continue
        x = seed + (t + 1) * (n * seed + n * (n - 1) // 2) + n * t * (t + 1) // 2
        yield [t, *(seed + t + i for i in range(n))], [t, *(x + (t + 1) * j for j in range(1, m + 1))]


def expected_digest(job):
    # Recalculate the committed answers by accumulation, not the fixture formula.
    digest = sha256()
    x = job["seed"]
    for t in range(job["calls"] + job["warmup"]):
        if job["study"] == "spikes":
            digest.update(struct.pack("<QQ", t, job["outputs"]))
            continue
        if job["study"] == "graph":
            counts = [x + t + 1 + i for i in range(job["inputs"])]
            total = sum((i + 1) * c for i, c in enumerate(counts))
            out = [t + 1, *counts, *range(total, total + job["outputs"])]
            digest.update(struct.pack(f"<{len(out)}Q", *out))
            continue
        x += sum(range(job["seed"] + t, job["seed"] + t + job["inputs"]))
        out = [t]
        value = x
        for _ in range(job["outputs"]):
            value += t + 1
            out.append(value)
        digest.update(struct.pack(f"<{len(out)}Q", *out))
    return digest.hexdigest()


def config(job):
    return "-".join(str(job[k]) for k in ("language", "carrier", "layer", "inputs", "outputs"))


def designs(study, mode):
    pilot = mode != "measure"
    if study == "graph":
        return [
            dict(language=lang, carrier="local", layer=layer, inputs=n, outputs=m)
            for lang in ("python", "rust")
            for layer in ("direct", "1", "4")
            for n, m in ([(2, 3)] if pilot else [(1, 8), (8, 1), (8, 8)])
        ]
    if study == "spikes":
        return [
            dict(language="python", carrier=link, layer=layer, inputs=1, outputs=m)
            for link, layers in (
                ("pipe", ("sdk",)),
                ("unix", ("sdk", "grpc", "grpc-sha")),
                ("tcp", ("sdk", "grpc", "grpc-sha", "http", "http-sha")),
            )
            for layer in layers
            for m in ([13] if pilot else [0, 127, 1788])
        ]
    require(study == "world", "study")
    arms = []
    for lang, carriers in (
        ("python", ("local", "tcp", "grpc", "zmq", "zenoh")),
        ("rust", ("local", "tcp", "iceoryx2")),
    ):
        for carrier in carriers:
            if mode == "setup" and carrier == "iceoryx2":
                continue
            layers = ["sha", "sdk"]
            if lang == "python":
                layers.append("diy")
            if carrier == "local":
                layers.append("direct")
                if mode != "setup":
                    layers.append("checked")
            for layer in layers:
                for n, m in [(3, 5)] if pilot else [(1, 1), (1, 64), (64, 1), (64, 64)]:
                    arms.append(dict(language=lang, carrier=carrier, layer=layer, inputs=n, outputs=m))
    return arms


def schedule(mode, study):
    require(mode in ("setup", "smoke", "measure"), "study mode")
    require(mode != "setup" or study == "world", "setup is a world subset")
    pilot = mode != "measure"
    arms = designs(study, mode)
    calls = {"world": 1200, "graph": 1000, "spikes": 5000}[study]
    rng = random.Random(20261227)
    result = []
    for block in range(1 if pilot else 6):
        order = sorted(arms, key=config)
        rng.shuffle(order)
        for arm in order:
            result.append(
                dict(
                    **arm,
                    study=study,
                    block=block,
                    seed=73 if pilot else 1009 + 97 * block,
                    warmup=2 if pilot else calls // 10,
                    calls=7 if pilot else calls,
                )
            )
    return result


def trial_metrics(job, result):
    require(
        set(result)
        == {"checked", "digest", "samples_ns", "elapsed_ns", "client_rss_bytes", "server_rss_bytes"},
        "result fields",
    )
    require(
        type(result["checked"]) is int and result["checked"] == job["calls"] + job["warmup"], "checked count"
    )
    require(result["digest"] == expected_digest(job), "reply sequence digest")
    samples = result["samples_ns"]
    require(type(samples) is list and len(samples) == job["calls"], "sample count")
    elapsed = result["elapsed_ns"]
    require(
        all(type(x) is int and x > 0 for x in [*samples, elapsed, result["client_rss_bytes"]]),
        "timing or memory",
    )
    require(sum(samples) <= elapsed, "elapsed below sample sum")
    ordered = sorted(samples)
    rate = len(samples) * 1e9 / elapsed
    out = dict(
        mean_us=stats.mean(samples) / 1000,
        sd_us=stats.stdev(samples) / 1000,
        p50_us=ordered[(len(samples) * 50 - 1) // 100] / 1000,
        p99_us=ordered[(len(samples) * 99 - 1) // 100] / 1000,
        calls_s=rate,
        outputs_s=rate * job["outputs"],
        client_rss_bytes=result["client_rss_bytes"],
    )
    if job["study"] == "spikes":
        for q in (50, 99):
            out[f"p{q}_us"] = ordered[round((len(samples) - 1) * (q / 100))] / 1000
    server = result["server_rss_bytes"]
    if job["carrier"] == "local":
        require(server is None, "unexpected server")
    else:
        require(type(server) is int and server > 0, "server memory")
        out["server_rss_bytes"] = server
    return out


def spread(xs):
    return dict(
        n=len(xs), mean=stats.mean(xs), sd=stats.stdev(xs), median=stats.median(xs), low=min(xs), high=max(xs)
    )


def summarize(rows):
    by_arm = defaultdict(list)
    pairs_by_arm = defaultdict(list)
    for row in rows:
        job = row["job"]
        name = config(job)
        metrics = trial_metrics(job, row["result"])
        by_arm[name].append(metrics)
        pairs_by_arm[name].append(job)
    summary = {}
    for name, records in by_arm.items():
        arm = {key: spread([r[key] for r in records]) for key in records[0]}
        job = pairs_by_arm[name][0]
        base = dict(job, carrier="local", layer="direct")
        controls = [base]
        if job["study"] == "spikes":
            controls = [dict(job, layer="sdk", carrier="pipe")]
            if job["layer"] != "sdk":
                controls.append(dict(job, layer="sdk"))
        elif job["study"] == "graph" and job["layer"] == "4":
            controls.append(dict(job, layer="1"))
        elif job["layer"] == "sdk":
            controls.append(dict(job, layer="sha"))
            if job["language"] == "python":
                controls.append(dict(job, layer="diy"))
            if job["carrier"] not in ("tcp", "local"):
                controls.append(dict(job, carrier="tcp"))
        if job["layer"] == "checked":
            controls.append(dict(job, layer="sdk"))
        arm["vs"] = {}
        for control in controls:
            other = config(control)
            if name == other:
                continue
            matched = list(zip(records, by_arm[other], strict=True))  # validated order is block-major
            arm["vs"][other] = dict(
                p50_delta_us=spread([r["p50_us"] - b["p50_us"] for r, b in matched]),
                p50_ratio=spread([r["p50_us"] / b["p50_us"] for r, b in matched]),
            )
        arm["blocks"] = records
        summary[name] = arm
    return summary


def h5(arms):
    decisions = {}
    for n in (0, 127, 1788):
        sdk = arms[f"python-pipe-sdk-1-{n}"]["blocks"]
        for control in ("unix-grpc", "tcp-grpc", "tcp-http"):
            key = f"python-{control}-1-{n}"
            other = arms[key]["blocks"]
            require(len(sdk) == len(other) == 6, "H5 requires six blocks")
            decisions[key] = [a["p50_us"] < b["p50_us"] for a, b in zip(sdk, other, strict=True)]
    return dict(holds=all(all(wins) for wins in decisions.values()), pipe_faster=decisions)


def input_hashes():
    inputs = [
        HERE / name
        for name in (
            "worker.py",
            "world.json",
            "experiment.py",
            "run.py",
            "graph.py",
            "spikes.py",
            "rust/Cargo.toml",
            "rust/Cargo.lock",
        )
    ]
    inputs.extend(
        HERE.parent / "comparison/harness/python" / f for f in ("common.py", "grpc_echo.py", "http_echo.py")
    )
    inputs.extend(sorted((HERE / "rust/src").glob("*.rs")))
    inputs.append(HERE.parent / "equivalent-baseline/harness/python/diy_protocol.py")
    inputs.append(ROOT / "python/tests/echo_owner.py")
    for tree, ext in (("python/ncp", "py"), ("rust/src", "rs"), ("bindings/iceoryx2/src", "rs")):
        inputs.extend(sorted((ROOT / tree).rglob(f"*.{ext}")))
    return {str(p.relative_to(ROOT)): sha256(p.read_bytes()).hexdigest() for p in inputs}


def read(directory, mode, study):
    plan = decode((directory / "schedule.json").read_bytes())
    rows = [decode(line) for line in (directory / "runs.jsonl").read_bytes().splitlines()]
    end = decode((directory / "end.json").read_bytes())
    require(
        set(plan)
        == {
            "mode",
            "source",
            "order",
            "started",
            "extensions_sha256",
            "pilot_sha256",
            "host",
            "cpu_count",
            "python",
            "rust",
            "packages",
            "protocol_sha256",
        },
        "plan fields",
    )
    require(set(plan["source"]) == {"revision", "clean", "inputs", "binary"}, "source fields")
    require(set(end) == {"source", "finished", "schedule.json", "runs.jsonl"}, "end fields")
    require(exact(plan["order"]) == exact(schedule(mode, study)) and plan["mode"] == mode, "wrong schedule")
    require(plan["source"]["inputs"] == input_hashes(), "run on the recorded sources")
    require(
        all(type(plan[k]) is str and plan[k] for k in ("host", "started", "python", "rust")),
        "environment record",
    )
    if mode == "measure":
        require(re.fullmatch("[a-f0-9]{64}", plan["pilot_sha256"]), "pilot digest")
    else:
        require(plan["pilot_sha256"] is None, "pilot metadata")
    require(
        plan["extensions_sha256"] == sha256((HERE / "EXTENSIONS.md").read_bytes()).hexdigest(),
        "extension digest",
    )
    require(
        type(plan["source"]["clean"]) is bool and type(plan["cpu_count"]) is int and plan["cpu_count"] > 0,
        "host record",
    )
    require(
        all(
            re.fullmatch("[a-f0-9]{64}", h)
            for h in [plan["source"]["binary"], *plan["source"]["inputs"].values()]
        ),
        "source digest",
    )
    require(
        set(plan["packages"]) == {"grpcio", "pyzmq", "eclipse-zenoh"}
        and all(type(p) is str and p for p in plan["packages"].values()),
        "package record",
    )
    require(
        plan["protocol_sha256"] == sha256((HERE / "PROTOCOL.md").read_bytes()).hexdigest(), "protocol digest"
    )
    require(re.fullmatch("[a-f0-9]{40}", plan["source"]["revision"]), "revision")
    require(mode != "measure" or plan["source"]["clean"] is True, "dirty measurement")
    require(exact(plan["source"]) == exact(end["source"]), "source changed")
    for name in ("schedule.json", "runs.jsonl"):
        require(end[name] == sha256((directory / name).read_bytes()).hexdigest(), f"{name} digest")
    require(len(rows) <= len(plan["order"]), "unexpected trial")
    failed = []
    for row, expected in zip(rows, plan["order"]):
        require(exact(row["job"]) == exact(expected), "trial order or type mismatch")
        require(set(row) == {"job", "load_before", "load_after", "result", "failure"}, "record fields")
        require(all(number(row[k]) and row[k] >= 0 for k in ["load_before", "load_after"]), "load")
        if row["failure"] is not None:
            require(type(row["failure"]) is str and row["failure"] and row["result"] is None, "bad failure")
            failed.append(dict(job=expected, failure=row["failure"]))
    outcome = dict(
        mode=mode, study=study, attempted=len(rows), missing=len(plan["order"]) - len(rows), failed=failed
    )
    if mode == "measure" and not failed and not outcome["missing"]:
        outcome["arms"] = summarize(rows)
        if study == "spikes":
            outcome["H5_ordering"] = h5(outcome["arms"])
    else:
        for row in rows:
            if row["failure"] is None:
                trial_metrics(row["job"], row["result"])
    return outcome
