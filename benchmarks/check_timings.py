"""Independent arithmetic and schedule checks of the local revision 7 timing summaries.

The retained rows contain within-run statistics. They cannot establish an unrecorded
call time, a confidence bound, the source of a performance difference or a speed ranking
on another computer. Keep failed criteria failed.
"""

from collections import Counter, defaultdict
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import random
from statistics import median, quantiles
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from evidence_rows import decode, exact, number, require

EARLY = "c07127c9e5ca0b1f4c1d83125601e4d5f1496c8e"
LATE = "93fa84a1b567617fb18f7ab12901030eadf3da4e"
PLANS = {
    "nest-campaign/results-6": (774, LATE, 20261215),
    "comparison/results-6": (420, EARLY, 20261214),
    "multi-agent/results-2": (390, LATE, 20261215),
    "zenoh-benchmark/results": (120, EARLY, 20261214),
    "equivalent-baseline/results": (192, EARLY, 20261214),
}
SPEED = "comparison/speed-by-revision/results-3"


def same(observed, expected, label):
    require(exact(observed) == exact(expected), label)


def inventory():
    names = [f"{folder}/{name}" for folder in PLANS for name in
             ("schedule.json", "runs.jsonl", "analysis.json")]
    names += [f"{SPEED}/{name}" for name in ("schedule.json", "runs.jsonl", "summary.json", "counts.json")]
    digests = []
    for name in names:
        path = ROOT / name
        require(not path.is_symlink() and path.is_file(), name)
        digests.append(f"{sha256(path.read_bytes()).hexdigest()}  {name}")
    same((ROOT / "timing.sha256").read_text().splitlines(), digests, "timing source files")


def positive(value):
    require(number(value) and value > 0, "positive finite duration")


def load(folder):
    base = ROOT / folder
    plan = decode((base / "schedule.json").read_bytes())
    summary = decode((base / ("summary.json" if folder == SPEED else "analysis.json")).read_bytes())
    runs = [decode(s) for s in (base / "runs.jsonl").read_bytes().splitlines()]
    return plan, runs, summary


def validate(plan, runs, folder):
    validate_schedule(plan, runs, folder, PLANS[folder])


def validate_schedule(plan, runs, folder, design):
    count, commit, seed = design
    require(len(runs) == count, "scheduled size")
    same([plan["blocks"], plan["worktree_clean"], plan["smoke"], plan["commit"]],
         [3, True, False, commit], "experimental scope")
    require(plan["protocol_sha256"] == sha256(((ROOT / folder).parent / plan["protocol"]).read_bytes()).hexdigest(),
            "protocol bytes")
    nest = folder.startswith("nest")
    same(plan["order_seed" if nest else "seed"], seed, "order seed")
    if nest:
        same(plan["seed"], 20261024, "NEST seed")
    configs = {entry["config"] for entry in plan["order"]}
    require(len(configs) * 3 == count, "design size")
    rng = random.Random(seed)
    expected = []
    for block in range(3):
        names = sorted(configs)
        rng.shuffle(names)
        for name in names:
            expected.append({"config": name, "block": block, **({"seed": 20261024 + block} if nest else {})})
    same(plan["order"], expected, "seeded schedule")
    for row, item in zip(runs, expected, strict=True):
        same({k: row[k] for k in item}, item, "run order")
        same([row["returncode"], row["attempt"], row["disturbed"]], [0, 1, False], "run status")


def latency_table(runs, summary, family):
    """Check the recorded statistics before applying study-specific decision rules."""
    multi = family == "multi-agent"
    comp = family == "comparison"
    field = "statistic_us" if comp or multi else "median_us"
    target = summary["configurations" if comp or multi else "configs"]
    table = defaultdict(list)
    final = defaultdict(dict)
    for row in runs:
        record = row
        if multi:
            info = row["result"]
            record = info["round" if row["part"] != "M" else "call"]
            if row["part"] == "R" and row["mode"] in ("rust-rounds", "rounds"):
                owner = info["owner"]
                same([info["states_agree"], owner["excluded"], info["records_checked"], owner["rounds_closed"]],
                     [True, [], 220 * row["n"], 220], "incomplete rounds")
                same(owner["final_state"], info["last_state_agent_0"], "round state")
                final[row["n"], row["block"]][row["mode"]] = owner["final_state"]
        else:
            calls = 300 if row["spikes"] == 87381 else (3000 if family == "zenoh-benchmark" else 5000)
            same(record["calls"], calls, "calls per block")
            if row["arm"].startswith("ncp1-"):
                # These 36 retained comparison rows give no warmup count.
                require(comp and "warmup" not in record and record["valid"] is True, "legacy control")
            else:
                same(record["warmup"], calls // 10, "warmup")
        values = [record[k] for k in ("median_us", "p95_us", "p99_us")]
        for value in values:
            positive(value)
        require(values == sorted(values), "quantile order")
        table[row["config"]].append(values)
    require(table.keys() == target.keys(), "reported configurations")
    for name, entries in table.items():
        require(len(entries) == 3, "missing block")
        for column, key in enumerate([field, "p95_statistic_us" if comp or multi else "p95_us",
                                      "p99_statistic_us" if comp else "p99_us"]):
            if key not in target[name] and (multi and column == 2 or family not in ("comparison", "multi-agent") and column):
                continue
            same(target[name][key], median(row[column] for row in entries), f"{name} {key}")
    if multi:
        require(len(final) == 15, "missing round sizes or blocks")
        for states in final.values():
            same(states["rust-rounds"], states["rounds"], "cross-host state")
        print("Rounds: 15 paired final digests match")
    return table


def latency(runs, summary, family):
    table = latency_table(runs, summary, family)
    if family != "comparison":
        return
    target, field = summary["configurations"], "statistic_us"
    tests = summary["hypotheses"]
    for key, size in {"H1": 12, "H4": 10, "H5": 9, "R2": 9, "R3": 6}.items():
        pairs = tests[key]["comparisons"]
        require(size == len(pairs) == len({(p["faster"], p["slower"]) for p in pairs}), key)
        for p in pairs:
            win = all(a[0] < b[0] for a, b in zip(table[p["faster"]], table[p["slower"]], strict=True))
            same([p["blocks_compared"], p["holds"]], [3, win], f"{key} paired blocks")
        same(tests[key]["supported"], all(p["holds"] for p in pairs), key)
    same([x["slower"] for x in tests["H5"]["comparisons"] if not x["holds"]],
         ["http-python-tcp-n1788"], "H5 exceptions")
    same([a[0] < b[0] for a, b in zip(table["ncp2-python-python-pipe-n1788"],
                                      table["http-python-tcp-n1788"], strict=True)],
         [False, False, True], "H5 block order")
    require(len(tests["H2"]["checks"]) == 3, "H2 roster")
    for check in tests["H2"]["checks"]:
        stat = target[check["config"]][field]
        same([check["statistic_us"], check["holds"]], [stat, stat <= check["limit_us"]], "H2")
    extra = target["ncp2-rust-rust-pipe-n0"][field] - target["raw-rust-pipe-n0"][field]
    same([tests["H3"]["added_us"], tests["H3"]["supported"]], [extra, extra <= 10], "H3")
    same({k: v["supported"] for k, v in tests.items()},
         {k: k not in ("H5", "R1") for k in ("H1", "H2", "H3", "H4", "H5", "R1", "R2", "R3")},
         "comparison decisions")
    for parts in summary["integrity"]:
        lang, n = parts["language"], parts["spikes"]
        raw = target[f"raw-{lang}-pipe-n{n}"][field]
        checked = target[f"raw-{lang}-pipe-sha256-n{n}"][field]
        ncp = target[f"ncp2-{lang}-{lang}-pipe-n{n}"][field]
        same([parts[k] for k in ("floor_us", "check_us", "rest_of_ncp2_us", "ncp2_us")],
             [raw, checked - raw, ncp - checked, ncp], "differences of medians")
    print("Comparison: H5 and R1 unsupported, including two HTTP reversals")


def nest_times(runs, summary):
    music, costs, series = Counter(), defaultdict(dict), defaultdict(list)
    for row in runs:
        n, t, step, b = [row[k] for k in ("n", "threads", "delta_ms", "block")]
        arm = row["arm"]
        same(row["config"], f"{row['part']}-{row['network']}-n{n}-t{t}-d{step:g}-{arm}", "NEST condition")
        positive(row["wall_s"])
        same(row["exchanges"], int(2000 / step), "step count")
        if arm == "music":
            music[t, row["recorded"] == row["spikes"]] += 1
        if row["part"] == "D4":
            costs[n, step, b][arm] = row["wall_s"]
        if row.get("overhead_us") is not None:
            ref = f"{row['part']}/{row['network']}/{n}/{t}/{step:g}"
            measured = row["overhead_us"]
            same(measured["n"], row["exchanges"], "overhead observations")
            for column in ("median_us", "p99_us"):
                value = measured[column]
                require(number(value), "invalid duration")
                series[ref, arm, column].append(value)
    for (ref, arm, column), values in series.items():
        section = summary["step_measures"][ref]["overhead_" + column][arm]
        if column == "median_us":
            same(section["by_block"], {str(b): v for b, v in enumerate(values)}, "step blocks")
        same([section["blocks"], section["min"], section["median"], section["max"]],
             [3, *sorted(values)], "step statistics")
    require(len(series) == 326, "NEST measure count")
    require(dict(music) == {(1, True): 30, (4, False): 42, (8, False): 27}, "MUSIC counter totals")
    wall, direct = {}, {}
    for n in (1000, 10000):
        for step in (1, 5):
            arm = "ncp2-rs-spikes"
            elapsed = []
            for block in range(3):
                w = costs[n, step, block]
                elapsed.append((w[arm] - w["chunked-spikes"]) / (2000 // step) * 1000)
            wall[f"{n}/{step}"] = median(elapsed)
            direct[f"{n}/{step}"] = median(series[f"D4/brunel/{n}/4/{step}", arm, "median_us"])
    tests = summary["hypotheses"]
    same(tests["G3"]["values"], wall, "wall differences")
    same(tests["G7"]["values_us"], direct, "direct differences")
    same([tests["G3"]["holds"], tests["G7"]["holds"]], [max(wall.values()) <= 0.15,
                                                         max(direct.values()) <= 150], "G3 and G7")
    require(max(wall.values()) > 0.15 and max(direct.values()) <= 150, "G3 failure and G7 pass")
    print(f"NEST: peak block median {1000 * max(wall.values()):.3f} us wall, {max(direct.values()):.3f} us direct")


def revisions():
    plan, runs, report = load(SPEED)
    same([plan["runner_commit"], plan["runner_clean"], plan["seed"], plan["rounds"]],
         [EARLY, True, 20261215, 20], "speed run identity")
    rng = random.Random(plan["seed"])
    commits = [c["commit"][:7] for c in plan["commits"]]
    require(len(set(commits)) == len(commits) == 10, "revision count")
    expected = []
    for i in range(20):
        jobs = [(i, c, lang) for c in commits for lang in ("rust", "python")]
        rng.shuffle(jobs)
        expected.extend(jobs)
    same([(r["round"], r["commit"], r["language"]) for r in runs], expected, "speed order")
    groups = defaultdict(list)
    for row in runs:
        same([row["attempt"], row["disturbed"]], [1, False], "speed status")
        positive(row["median_us"])
        groups[row["commit"], row["language"]].append(row)
    for (commit, lang), records in groups.items():
        selected = [r["median_us"] for r in records if not r.get("second_parse")]
        q = quantiles(selected, n=4)
        same([report["rows"][commit][lang][k] for k in ("runs", "second_parse_runs", "q1_us", "median_us", "q3_us")],
             [20, 20 - len(selected), *(round(v, 2) for v in q)], "conditional timing")
        if len(selected) != 20:
            full = median(row["median_us"] for row in records)
            print(f"{commit} {lang}: {len(selected)} ordinary runs, {q[1]:.3f} us, all 20 median {full:.3f} us")


def check(folder, plan, runs, report):
    validate(plan, runs, folder)
    if folder.startswith("nest"):
        nest_times(runs, report)
    else:
        latency(runs, report, folder.split("/")[0])


def main():
    require(len(sys.argv) == 1, "no command-line options")
    inventory()
    for folder, (size, _, _) in PLANS.items():
        plan, runs, report = load(folder)
        check(folder, plan, runs, report)
        print(f"{folder}: {size} scheduled runs")
        for reason in ("scheduled size", "order seed", "run order", "run status"):
            p, r = deepcopy(plan), deepcopy(runs)
            if reason == "scheduled size":
                r.clear()
            elif reason == "order seed":
                p["order_seed" if folder.startswith("nest") else "seed"] += 1
            elif reason == "run order":
                r[0] = r[1]
            else:
                r[0]["returncode"] = False
            try:
                check(folder, p, r, report)
            except ValueError as exc:
                require(str(exc) == reason, "wrong control failure")
            else:
                raise RuntimeError(f"ignored {reason}")
        if folder.startswith("nest"):
            report["hypotheses"]["G3"]["holds"] = True
            try:
                check(folder, plan, runs, report)
            except ValueError as exc:
                require(str(exc) == "G3 and G7", "unrelated G3 error")
            else:
                raise RuntimeError("accepted wrong G3")
    revisions()
    print("All six timing schedules and 21 adverse controls checked")


if __name__ == "__main__":
    main()
