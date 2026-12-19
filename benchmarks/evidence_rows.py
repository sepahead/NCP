"""Read the NCP 2 fault and NEST content records. No role in runtime admission."""

from __future__ import annotations

from collections import Counter
import hashlib
import json
import math
import random
import re


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def number(value):
    return type(value) is int or (type(value) is float and math.isfinite(value))


def unique_fields(pairs):
    fields = dict(pairs)
    require(len(pairs) == len(fields), "duplicate JSON key")
    return fields


def finite(token):
    result = float(token)
    require(math.isfinite(result), "nonfinite JSON value")
    return result


def decode(text):
    return json.loads(text, object_pairs_hook=unique_fields, parse_float=finite, parse_constant=finite)


def exact(value):
    # JSON serialization distinguishes Boolean, integer and floating-point fields.
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))


def scheduled(results, base, protocols):
    """Check a full published plan, including its seed and every scheduled identity."""
    schedule = decode((results / "schedule.json").read_bytes())
    rows = [decode(s) for s in (results / "trials.jsonl").read_bytes().splitlines() if s.strip()]
    require(schedule["protocol"] in protocols, "wrong protocol")
    protocol = base / schedule["protocol"]
    require(schedule["protocol_sha256"] == hashlib.sha256(protocol.read_bytes()).hexdigest(),
            "protocol digest")
    require(schedule["worktree_clean"] is True and re.fullmatch("[0-9a-f]{40}", schedule["commit"]),
            "unidentified or changed experiment source")
    require(schedule["smoke"] is False, "a smoke run cannot establish the full hypotheses")
    require(rows and schedule["order"], "empty trial inventory")
    for row in rows:
        require(type(row["returncode"]) is int, "invalid exit status")
    return schedule, rows


def match(schedule, rows, expected):
    require(expected and exact(schedule["order"]) == exact(expected), "wrong registered plan")
    names = sorted(expected[0])
    require(all(sorted(item) == names for item in expected), "inconsistent plan")
    count = Counter(exact(item) for item in expected)
    require(len(count) == len(expected), "duplicate planned identity")
    actual = Counter(exact({k: row[k] for k in names}) for row in rows)
    require(count == actual, "missing, repeated or changed trial identity")


def nest_trials(results, source, versions):
    import content_run as runner
    names = {runner.PROTOCOLS[v][0]: v for v in versions}
    schedule, rows = scheduled(results, source, names)
    version = names[schedule["protocol"]]
    configs = {item["name"]: item for item in runner.configurations(version)}
    seed = runner.PROTOCOLS[version][2]
    require(exact([schedule["seed"], schedule["order_seed"]]) == exact([runner.SEED, seed]),
            "NEST seeds")
    rng = random.Random(seed)
    plan = []
    for block in range(3):
        names = sorted(configs)
        rng.shuffle(names)
        plan.extend(dict(config=name, block=block, seed=runner.SEED + block) for name in names)
    require(len(plan) == (96 if version == "2" else 216), "NEST plan size")
    match(schedule, rows, plan)
    for row in rows:
        if row["returncode"] != 0:
            continue
        spec = configs[row["config"]]
        for field in ("network", "n", "threads", "delta_ms"):
            require(exact(row[field]) == exact(spec[field]), f"NEST {field}")
        check_count(row["reference_spikes"])
        if version != "2":
            check_content(row)
    return schedule, rows


def check_count(n):
    require(type(n) is int and n >= 0, "invalid event count")


def check_content(row):
    check_count(row["reference_off_grid"])
    require(row["reference_off_grid"] <= row["reference_spikes"], "offset count exceeds spikes")
    check_count(row["reference_vm"])
    for host in ("ncp2_py", "ncp2_rs"):
        require(type(row[f"{host}_owner_sent_equals_received"]) is bool, "owner count flag")
        require(type(row[f"{host}_child_exit"]) is int, "child exit")
        for kind in ("spikes", "vm"):
            key = f"{host}_{kind}"
            observed, missing, extra = row[key], row[key + "_missing"], row[key + "_extra"]
            for count in (observed, missing, extra):
                check_count(count)
            reference = row[f"reference_{kind}"]
            require(missing <= reference and observed == reference - missing + extra,
                    "inconsistent event counts")
            require(row[key + "_exact"] is (missing == extra == 0), "inconsistent exact flag")


def fault_trials(results, base, family):
    if family == "socket":
        import run4
        seeds = {row[0]: row[1] for row in run4.PROTOCOLS.values()}
        entries = [dict(scenario=s, owner=o, binding=b, client=c)
                   for s, o, b, c, n in run4.PLAN for _ in range(n)]
    elif family == "pipe":
        import run2
        seeds = {name: seed for name, seed in run2.PROTOCOLS.values()}
        entries = [dict(scenario=s, owner=o) for s, o, n in run2.PLAN for _ in range(n)]
    elif family == "zenoh":
        # Reconstruct the plan without importing the optional Zenoh runtime.
        seeds = {"PROTOCOL-7.md": 20261119, "PROTOCOL-9.md": 20261121, "PROTOCOL-11.md": 20261214}
        scenarios = ("drop-query", "drop-reply", "duplicate-query", "delay-reply",
                     "replay-request", "replay-open", "two-faults", "restart-owner", "kill-owner")
        entries = [dict(scenario=s, owner=o) for s in scenarios for o in ("python", "rust")
                   for _ in range(10 if s.endswith("-owner") else 20)]
    else:
        raise ValueError("unrecognized campaign")
    schedule, rows = scheduled(results, base, seeds)
    seed = seeds[schedule["protocol"]]
    require(exact(schedule["seed"]) == exact(seed), "fault campaign seed")
    require(len(entries) == {"pipe": 1393, "socket": 1520, "zenoh": 320}[family], "fault plan size")
    rng, plan = random.Random(seed), []
    for block in range(3):
        items = entries.copy()
        rng.shuffle(items)
        plan.extend(dict(item, block=block, index=i, seed=rng.randrange(2**31))
                    for i, item in enumerate(items))
    match(schedule, rows, plan)
    if schedule["protocol"] in ("PROTOCOL-10.md", "PROTOCOL-11.md", "PROTOCOL-12.md"):
        for row in rows:
            if row["returncode"] == 0:
                check_fault(row, family)
    return schedule, rows


def check_fault(row, family):
    result = row["result"]
    if row["scenario"] == "soak":
        require(result["kind"] == row["owner"], "wrong soak pair")
        calls = 200000 if row["owner"] == "python-python" else 1000000
        require(exact([result["returncode"], result["calls"], result["result"]["calls"]]) ==
                exact([0, calls, calls]), "incomplete soak")
        require(type(result["result"]["valid"]) is bool, "soak validity")
        for value in (result["seconds"], result["result"]["median_us"]):
            require(number(value) and value > 0, "invalid soak duration")
        times = []
        for sample in result["samples"]:
            t = sample["t"]
            require(number(t) and t >= 0 and (not times or t > times[-1]), "soak sampling time")
            times.append(t)
            for k in ("client_rss_kb", "owner_rss_kb", "client_fds", "owner_fds"):
                if sample[k] is not None:
                    check_count(sample[k])
                    require(sample[k] > 0, "empty soak sample")
        return
    for field in ("scenario", "owner", "seed") + (("binding", "client") if family == "socket" else ()):
        require(exact(result[field]) == exact(row[field]), f"fault result {field}")
    if row["scenario"] == "kill-client":
        key, timing = (("owner_exited", "owner_exit_seconds") if family == "pipe"
                       else ("owner_served_again", "serve_again_seconds"))
        require(type(result[key]) is bool, "invalid owner outcome")
        if family == "socket":
            require(result["victim_opened"] is True, "client never opened a session")
        if result[key]:
            require(number(result[timing]) and result[timing] >= 0, "invalid recovery time")
        return
    require(type(result["completed"]) is bool, "invalid completion flag")
    error = result["error"]
    require(result["completed"] is (error is None), "completion contradicts error")
    if error is not None:
        require(type(error) is str and (error.startswith("undocumented:") or
                re.fullmatch(r"(Declined|Rejected|Ended|UsageError)" +
                             (r":[a-z._]*" if family == "zenoh" else ""), error)),
                "unrecognized error")
    require(number(result["seconds"]) and result["seconds"] >= 0, "invalid duration")
    check_count(result["wrong_accepted"])
    if family == "zenoh":
        check_zenoh(result)
    else:
        check_stream(result)
    corroborate(result)


def check_stream(result):
    """Reconstruct the scheduled fault from the seed in fault_client6/12."""
    scenario = result["scenario"]
    rng = random.Random(result["seed"])
    if scenario.startswith(("flip-", "truncate-", "duplicate-")):
        mode, direction = scenario.split("-")
        index = rng.randrange(8)
        plan = {"relay_seed": rng.randrange(2**31)}
        change = result["relay"]
        require(exact([change[k] for k in ("mode", "direction", "index", "changed")]) ==
                exact([mode, direction, index, True]), "scheduled disturbance not applied")
        size = change["frame_bytes"]
        require(type(size) is int and size >= 44, "invalid frame size")
        local = random.Random(plan["relay_seed"])
        if mode == "flip":
            require(exact(change["bit"]) == exact(local.randrange(8 * size)) and
                    change["region"] in ("header", "json", "attachments", "digest"),
                    "wrong flip")
        if mode == "truncate":
            require(exact(change["cut"]) == exact(local.randrange(1, size)), "wrong cut")
    elif scenario == "kill-owner":
        window = 0.2 if result["owner"] == "python" else 0.005
        plan = {"kill_after_s": round(rng.uniform(0.0, window), 5)}
    else:
        key = {"stall": "stall_k", "oversize-response": "oversize_k",
               "oversize-request": "oversize_request_k", "backend-raise": "fail_k"}[scenario]
        plan = {key: rng.randrange(1, 7)}
    require(exact(result["plan"]) == exact(plan), "wrong fault plan")


def check_zenoh(result):
    """Repeat the eight-request plan without requiring the transport library."""
    scenario = result["scenario"]
    rng = random.Random(result["seed"])
    network = ("drop-query", "drop-reply", "duplicate-query", "delay-reply",
               "replay-request", "replay-open")
    require(result["restarted"] is (scenario == "restart-owner"), "invalid restart flag")
    if scenario.endswith("-owner"):
        seq, when = rng.randrange(8), rng.choice(("before", "after"))
        plan = {"kill": {"seq": seq, "when": when}}
        applied = [f"kill-{when}@{seq}"]
    else:
        kinds = rng.sample(network, 2) if scenario == "two-faults" else [scenario]
        faults, seen = [], set()
        for kind in kinds:
            while True:
                seq = rng.randrange(int(kind.startswith("replay-")), 8)
                previous = {"replay-open": 0}.get(kind, -1)
                if kind == "replay-request":
                    previous = rng.randrange(seq)
                if seq not in seen:
                    break
            seen.add(seq)
            faults.append(dict(kind=kind, seq=seq, replayed=previous))
        plan = {"faults": faults}
        applied = [f"{f['kind']}@{f['seq']}" for f in sorted(faults, key=lambda x: x["seq"])]
    require(exact(result["plan"]) == exact(plan), "wrong Zenoh fault plan")
    require(result["applied"] == applied and result["unapplied"] == [],
            "scheduled Zenoh disturbance not applied")


def corroborate(result):
    """Recompute what the retained steps can show. No unrecorded last-send evidence."""
    log, views = result["executed"], result["views"]
    require(type(log) is list and all(type(k) is int and 1 <= k <= 6 for k in log),
            "invalid execution log")
    require(type(views) is dict, "invalid views")
    yes, no, unknown = set(), set(), set()
    for key, view in views.items():
        k = int(key)
        require(key == str(k) and type(view) is str, "invalid step identifier")
        if view == "closed":
            require(k == 7, "unexpected close")
        elif view == "refused_before_sending":
            require(-6 <= k < 0, "unexpected refused request")
        else:
            require(1 <= k <= 6, "step out of range")
            if view in ("ok", "wrong") or re.fullmatch(r"ended:[a-z._]+:yes", view):
                yes.add(k)
            elif view.startswith(("declined:", "rejected:")) or re.fullmatch(r"ended:[a-z._]+:no", view):
                no.add(k)
            elif re.fullmatch(r"ended:[a-z._]+:unknown", view):
                unknown.add(k)
            else:
                raise ValueError("unrecognized step verdict")
    require(result["completed"] is (views.get("7") == "closed"), "completion contradicts views")
    require(result["wrong_accepted"] == list(views.values()).count("wrong"), "wrong-result count")
    observed = yes | no | unknown
    require(observed == set(range(1, len(observed) + 1)), "gap in reported steps")
    if result["completed"]:
        require(observed == set(range(1, 7)), "incomplete closed session")
    for k in observed:
        if views[str(k)].startswith("ended:"):
            require(k == max(observed) and not result["completed"], "step after terminal verdict")
    facts = result["invariants"]
    require(facts["once"] is (len(log) == len(set(log))) and
            facts["in_order"] is (log == list(range(1, len(log) + 1))), "execution flags")
    done = set(log)
    possible = (yes <= done and not no & done and done <= yes | unknown and
                len(unknown) <= 1 and (not unknown or max(observed) in unknown))
    require(type(facts["known"]) is bool and (not facts["known"] or possible),
            "verdict contradicts recorded starts")
