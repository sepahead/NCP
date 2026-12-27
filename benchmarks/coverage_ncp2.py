"""Separate experiments, visible step records and failed sessions in the four reports."""

from collections import Counter, defaultdict
from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from check_measurements import pin_inputs
from evidence_rows import decode, require, check_fault, check_content


def rows(folder):
    for line in (ROOT / folder / "trials.jsonl").read_bytes().splitlines():
        row = decode(line)
        require(type(row["returncode"]) is int and row["returncode"] == 0, "missing trial")
        yield row


def review_cost(selected, cuts):
    """Retrospective prioritization of a record review, not permission to repeat a step.

    The keys are block, response code (closed=0, timeout=1), study (socket=0,
    pipe=1). Each value counts reports without and with a matching start.
    """
    require(cuts == {1: ('c2o', 205, 240, [1, 2]), 919: ('o2c', 122, 256, [1, 2, 3])}, "cut controls")
    keys = [(c, b) for c in range(2) for b in range(2)]
    cells = {f"{c}{b}": [[selected[i, c, b, y] for y in (False, True)] for i in range(3)] for c, b in keys}
    require([sum(selected[i, c, b, y] for i in range(3) for c, b in keys) for y in (False, True)] ==
            [593, 982] and sum(selected.values()) == 1575, "selected outcomes")

    def score(train, test, split):
        false_flags = missed = 0
        for code, study in keys:
            # Four units for flagging a record without a start and one for missing a start.
            # With exact integer counts, flag only when the start fraction exceeds 4/5.
            absent, logged = (sum(selected[i, code, b, y] for i in train for b in range(2)
                                  if not split or b == study) for y in (False, True))
            require(absent + logged > 0, "empty review group")
            for block in test:
                if logged > 4 * absent:
                    false_flags += selected[block, code, study, False]
                else:
                    missed += selected[block, code, study, True]
        return [false_flags, missed, 4 * false_flags + missed]

    pooled = [score(range(3), range(3), split) for split in (False, True)]
    later = [score(range(2), [2], split) for split in (False, True)]
    require(pooled == [[22, 822, 910], [9, 856, 892]], "whole-table review cost")
    require(later == [[3, 270, 282], [1, 281, 285]], "later-block review cost")
    return dict(cuts=cuts, by_block=cells, pooled_code_then_pair=pooled, block_2_code_then_pair=later)


def totals():
    pin_inputs()
    selected, cuts = Counter(), {}
    by_scenario = defaultdict(Counter)
    tables = {}
    for number, family in ((10, "socket"), (11, "zenoh"), (12, "pipe")):
        stats = Counter()
        for row in rows(f"fault-campaign/results-{number}"):
            check_fault(row, family)
            r, case = row["result"], row["scenario"]
            if case == "soak":
                stats["soaks"] += 1
                stats["calls"] += r["calls"]
                continue
            stats["trials"] += 1
            if case == "kill-client":
                stats["owner_checks"] += 1
                continue
            label = (("zenoh " if number == 11 else "") + case.removesuffix("-o2c").removesuffix("-c2o"))
            steps = {int(k): v for k, v in r["views"].items() if 1 <= int(k) <= 6}
            missing = not steps and not r["executed"]
            require(bool(steps) or missing, "start without a step record")
            if steps and number in (10, 12):
                last = max(steps)
                verdict = steps[last]
                if verdict in ("ended:local.closed:unknown", "ended:local.timeout:unknown"):
                    code = int(verdict == "ended:local.timeout:unknown")
                    selected[row["block"], code, int(number == 12), last in r["executed"]] += 1
                if number == 10 and row["block"] == 0 and row["index"] in (1, 919):
                    require(steps == {1: "ok", 2: "ok", 3: "ended:local.closed:unknown"}, "cut reports")
                    relay = r["relay"]
                    cuts[row["index"]] = relay["direction"], relay["cut"], relay["frame_bytes"], r["executed"]
            status = "empty" if missing else ("closed" if r["completed"] else "stopped")
            stats[status] += 1
            by_scenario[label][status] += 1
            stats["records"] += len(steps)
            for k, verdict in steps.items():
                if verdict.endswith(":unknown"):
                    stats["possible"] += 1
                    if k in r["executed"]:
                        stats["logged"] += 1
            require(r["wrong_accepted"] == 0 and all(r["invariants"][p] is True for p in
                    ("once", "known", "in_order")), "review contrary result before publishing")
        require(stats["closed"] + stats["stopped"] + stats["empty"] + stats["owner_checks"]
                == stats["trials"], "incomplete trial counts")
        tables[str(number)] = stats

    combined = sum(tables.values(), Counter())
    require(sum(sum(row.values()) for row in by_scenario.values())
            == combined["trials"] - combined["owner_checks"] == 9330, "coverage")
    require((combined["empty"], combined["possible"], combined["logged"]) == (841, 4296, 3611),
            "uncertain step coverage")
    counts = Counter()
    for row in rows("nest-campaign/results-content-5"):
        check_content(row)
        counts["trials"] += 1
        for key in ("reference_spikes", "reference_off_grid", "reference_vm"):
            counts[key] += row[key]
        for host in ("py", "rs"):
            for event in ("spikes", "vm"):
                require(row[f"ncp2_{host}_{event}_exact"] is True, "NEST mismatch")
                counts[event + "_compared"] += row[f"ncp2_{host}_{event}"]
    require(counts["trials"] == 216 and
            counts["spikes_compared"] == 2 * counts["reference_spikes"] and
            counts["vm_compared"] == 2 * counts["reference_vm"], "NEST comparison counts")
    return dict(by_protocol=tables, combined=combined, scenarios=dict(by_scenario), nest=counts,
                retrospective=review_cost(selected, cuts))


if __name__ == "__main__":
    require(len(sys.argv) == 1, "no command-line options")
    print(json.dumps(totals(), indent=2, sort_keys=True))
