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


def totals():
    pin_inputs()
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
    return dict(by_protocol=tables, combined=combined, scenarios=dict(by_scenario), nest=counts)


if __name__ == "__main__":
    require(len(sys.argv) == 1, "no command-line options")
    print(json.dumps(totals(), indent=2, sort_keys=True))
