"""Schedule and offline verifier. No Docker or SDK imports."""

import hashlib
import json
import re
import struct
from pathlib import Path

IMAGE = "python@sha256:593bd06efe90efa80dc4eee3948be7c0fde4134606dd40d8dd8dbcade98e669c"
WHEELS = {
    "arm64": "d732e89381c1ad28ee587ad11da4ed2d8b12d985f32d0485658c81b125f4ef9b",
    "amd64": "cd3c922c9f018568f9c7c8747f1aad81b646f5d8e98cc24bfa4aa160f35cdb96",
}
MODES = (0, 1)
ROLES = ("owner", "client")
HERE = Path(__file__).resolve().parent
MODULES = (
    "__init__",
    "binding",
    "calls",
    "client",
    "contract",
    "events",
    "frame",
    "lockstep",
    "messages",
    "owner",
    "receipts",
    "rounds",
    "topology",
    "stream",
    "transcript",
)


def inputs(sdk):
    return {
        **{f"ncp/{name}.py": sdk / f"python/ncp/{name}.py" for name in MODULES},
        "ncp_zenoh/__init__.py": sdk / "bindings/zenoh/python/ncp_zenoh/__init__.py",
        "endpoint.py": HERE / "endpoint.py",
        "study.py": HERE / "study.py",
    }


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def exact(value):
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))


def decode(raw):
    def unique(items):
        data = dict(items)
        require(len(data) == len(items), "duplicate field")
        return data

    item = json.loads(raw, object_pairs_hook=unique)
    exact(item)  # reject nonfinite numbers
    return item


def digest(data):
    return hashlib.sha256(data).hexdigest()


def schedule(pilot):
    jobs = []
    for seed in [73] if pilot else [101, 211, 307, 401, 503]:
        for link in ("zenoh", "tcp"):
            for lost in (False, True):
                jobs.append(
                    dict(
                        name=f"{link}-{seed}-{'lost' if lost else 'long'}",
                        link=link,
                        seed=seed,
                        lost=lost,
                        steps=4 if lost else (17 if pilot else 4096),
                    )
                )
    return jobs


def result_digest(seed, count):
    state = seed
    result = hashlib.sha256()
    for t in range(1, count + 1):
        state += seed + t
        result.update(struct.pack("<QQQ", t, state, state + t))
    return result.hexdigest()


def verify_rows(owner, client, pilot):
    jobs = schedule(pilot)
    require(len(owner) == len(client) == len(jobs), "case count")
    sessions, nonces = set(), set()
    total = [0] * 6
    for left, right, job in zip(owner, client, jobs, strict=True):
        n, loss, zen = job["steps"], job["lost"], job["link"] == "zenoh"
        retry = [4 if loss else 2] if zen else []
        drops = ([4, 4] if zen else [4]) if loss else retry
        done = n - int(loss)
        wire = left["wire"]
        require(exact(wire) == exact(right["wire"]), "peer request or receipt mismatch")
        for key in ("requests", "delivered", "steps"):
            require(re.fullmatch("[a-f0-9]{64}", wire[key]) and wire[key] != digest(b""), "empty trace")
        require(
            type(wire["session"]) is str and wire["session"] and re.fullmatch("[a-f0-9]{32}", wire["nonce"]),
            "opening identity",
        )
        sessions.add(wire["session"])
        nonces.add(wire["nonce"])
        fixed = {k: wire[k] for k in ("session", "nonce", "requests", "delivered", "steps")}
        require(
            exact(wire)
            == exact(
                dict(
                    **fixed,
                    name=job["name"],
                    retries=retry,
                    sends=1 + n + len(retry) + int(not loss),
                    receipts=1 + done + int(not loss),
                )
            ),
            "exchange counts",
        )
        require(
            exact(left)
            == exact(
                dict(
                    wire=wire,
                    drops=drops,
                    entries=list(range(1, n + 1)),
                    entry_digest=wire["steps"],
                    output_digest=result_digest(job["seed"], n),
                )
            ),
            "kernel evidence",
        )
        code = ("local.timeout" if zen else "local.closed") if loss else "closed"
        require(
            exact(right)
            == exact(
                dict(
                    wire=wire,
                    checked=done,
                    unknown=int(loss),
                    terminal=code,
                    unsent=[n + 1] if loss else [],
                    type_refusals=1,
                    full=1,
                    output_digest=result_digest(job["seed"], done),
                )
            ),
            "client evidence",
        )
        total = [
            a + b for a, b in zip(total, (n, done, int(loss), int(loss), len(retry), len(drops)), strict=True)
        ]
    require(len(sessions) == len(nonces) == len(jobs), "reused opening")
    require(total == ([42, 40, 2, 2, 2, 4] if pilot else [41000, 40990, 10, 10, 10, 20]), "frozen totals")
    return sessions, nonces, total


def check_mode(directory, plan, mode):
    records = []
    for role in ROLES:
        lines = (directory / f"{mode}-{role}.jsonl").read_bytes().splitlines()
        expected = ["ready", "result"] if role == "owner" else ["result"]
        require(len(lines) == len(expected), "worker reports")
        for line, phase in zip(lines, expected, strict=True):
            report = decode(line)
            meta = dict(
                phase=phase,
                role=role,
                optimize=mode,
                python="3.12.12",
                system="Linux",
                kernel=plan["kernel"],
                machine={"arm64": "aarch64", "amd64": "x86_64"}[plan["arch"]],
                source=plan["source"],
                plan_digest=digest(exact(plan).encode()),
                wheel=WHEELS[plan["arch"]],
                zenoh="1.10.2",
                mtls=True,
                compression=False,
                discovery=False,
                acl=True,
                run=plan["run"],
            )
            if phase == "result":
                records.append(report.pop("cases"))
            require(exact(report) == exact(meta), "worker identity or transport settings")
    return verify_rows(*records, plan["pilot"])


def inventory(directory, plan):
    rows = [decode(s) for s in (directory / "objects.jsonl").read_bytes().splitlines()]
    run = plan["run"]
    name = f"ncp-local-{run}"
    require(len(rows) == 14, "object count")
    net = rows[0]["id"]
    ids = {net}
    expected = [dict(action="network", id=net, name=name, run=run)]
    for mode in MODES:
        pair = {}
        for role in ROLES:
            cid = rows[len(expected)]["id"]
            pair[role] = cid
            ids.add(cid)
            expected.append(
                dict(action="created", id=cid, name=f"{name}-{mode}-{role}", mode=mode, role=role, run=run)
            )
        for role in reversed(ROLES):
            cid = pair[role]
            data = (directory / f"{mode}-{role}.jsonl").read_bytes()
            errors = (directory / f"{mode}-{role}.stderr").read_bytes()
            require(data and not errors, "missing output or worker diagnostics")
            expected.append(dict(action="captured", id=cid, mode=mode, role=role, exit=0, sha256=digest(data)))
            expected.append(dict(action="removed", id=cid))
    expected.append(dict(action="removed", id=net))
    require(len(ids) == 5 and all(re.fullmatch("[a-f0-9]{64}", i) for i in ids), "object identities")
    require(exact(rows) == exact(expected), "endpoint exits, captures or cleanup")


def check(directory, pilot, sdk=None):
    plan = decode((directory / "plan.json").read_bytes())
    require(
        set(plan)
        == {
            "run",
            "pilot",
            "order",
            "source",
            "revision",
            "clean",
            "protocol",
            "runner",
            "files",
            "wheel",
            "image",
            "arch",
            "engine",
            "kernel",
        },
        "plan fields",
    )
    require(plan["runner"] == digest((HERE / "run.py").read_bytes()), "runner changed")
    require(
        type(plan["engine"]) is str and int(plan["engine"].split(".")[0]) >= 28 and type(plan["clean"]) is bool,
        "platform metadata",
    )
    if sdk is not None:
        for name, path in inputs(sdk).items():
            require(plan["files"][name] == digest(path.read_bytes()), "changed source: " + name)
    require(
        set(inputs(HERE)) <= set(plan["files"]) and "zenoh/zenoh.abi3.so" in plan["files"], "input inventory"
    )
    require(all(re.fullmatch("[a-f0-9]{64}", h) for h in plan["files"].values()), "input digest")
    inventory(directory, plan)
    require(type(pilot) is bool and plan["pilot"] is pilot, "pilot mismatch")
    require(plan["arch"] in WHEELS and plan["image"] == IMAGE, "platform")
    require(plan["protocol"] == digest((HERE / "PROTOCOL.md").read_bytes()), "protocol")
    require(exact(plan["order"]) == exact(schedule(pilot)), "schedule")
    require(re.fullmatch("[a-f0-9]{40}", plan["revision"]) and (pilot or plan["clean"] is True), "revision")
    require(re.fullmatch("[a-f0-9]{16}", plan["run"]) and len(plan["files"]) > 5, "run identity")
    require(plan["source"] == digest(exact(plan["files"]).encode()), "input list")
    require(plan["wheel"] == WHEELS[plan["arch"]], "wheel identity")
    all_sessions, all_nonces = set(), set()
    for mode in MODES:
        sessions, nonces, totals = check_mode(directory, plan, mode)
        require(not (all_sessions & sessions or all_nonces & nonces), "opening reused across modes")
        all_sessions.update(sessions)
        all_nonces.update(nonces)
    return dict(
        pilot=pilot,
        revision=plan["revision"],
        clean=plan["clean"],
        source=plan["source"],
        openings=len(all_sessions),
        **dict(
            zip(
                ("starts", "checked", "unknown", "unsent", "retries", "drops"),
                [2 * x for x in totals],
                strict=True,
            )
        ),
    )
