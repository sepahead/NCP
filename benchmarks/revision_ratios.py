"""Recount comparison protocols 2 and 3. These were different days and power sources.

This checks the arithmetic of the retained run summaries, not individual calls.
The per-configuration contrast was exploratory. The grouped summaries are descriptive.
"""

from copy import deepcopy
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_timings import ROOT, latency_table, load, require, same, validate_schedule
from readme_times import check_table

STUDIES = {
    2: (
        (420, "c701f568cdaf5fd9f97d36bd13108eb9f0e573d2", 20261102), "AC Power",
        "b790ea4389e79c93c38ad3720641538919382b6b37a9d63e9beb502f86eabbc6",
        "c46d03300b35e848c212188346bb13a0a51e226256c627770f03eeb2a68f1476",
        "67df210fde27a710e7e03b833d9d33547bcfed18e38a60b69ee63d31918c7909",
    ),
    3: (
        (420, "36ddbd2fbad61f24767e1d6a67ace746f569fc21", 20261118), "Battery Power",
        "aede01b7118fe4caaf71ddd3fcc7f9734ebe9b6892790d981a480d2b858d7b52",
        "4e904cf3c0aa01bd9cb0f9a1a6965dc4c57031ac20138b32092c13066b8ce2ba",
        "ba907686c4a387d1dffc776e1ace895d6129163ccd39d4a41da9b67882bdad05",
    ),
}


def read(study):
    folder = f"comparison/results-{study}"
    design, power, *pins = STUDIES[study]
    files = ("schedule.json", "runs.jsonl", "analysis.json")
    same([sha256((ROOT / folder / name).read_bytes()).hexdigest() for name in files], pins, "inputs")
    return check(study, folder, design, power, *load(folder))


def check(study, folder, design, power, plan, runs, analysis):
    same(plan["protocol"], f"PROTOCOL-{study}.md", "study")
    validate_schedule(plan, runs, folder, design)
    table = latency_table(runs, analysis, "comparison")
    for row in runs:
        name = row["config"]
        spec = analysis["configurations"][name]
        same([row["power"], row["retry"], spec["complete"], spec["failed_blocks"]],
             [power, False, True, []], "conditions")
        same(name, f"{row['arm']}-n{row['spikes']}", "configuration")
        for key in ("family", "arm", "spikes"):
            same(spec[key], row[key], key)
        same(spec["blocks"][str(row["block"])],
             {k: row[k] for k in ("median_us", "p95_us", "p99_us")}, "block record")
    return {key: [values[0] for values in items] for key, items in table.items()}


def contrast(before, after):
    require(len(before) == 140 and before.keys() == after.keys(), "unpaired configurations")
    ratios = {k: Decimal(str(median(after[k]))) / Decimal(str(median(before[k]))) for k in before}
    lines = [
        "<!-- timings-ratios:begin -->",
        "| Client and owner | Protocol 2 (µs) | Protocol 3 (µs) | Pipe ratio | Median of 12 ratios | Range of 12 ratios |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for language in ("rust", "python"):
        prefix = f"ncp2-{language}-{language}"
        pipe = prefix + "-pipe-n0"
        group = [ratios[f"{prefix}-{link}-n{n}"] for link in ("pipe", "pipe-nocheck", "tcp", "unix")
                 for n in (0, 127, 1788)]
        lines.append(f"| {language.title()} | {median(before[pipe]):.3f} | {median(after[pipe]):.3f} | "
                     f"{ratios[pipe]:.2f} | {median(group):.2f} | {min(group):.2f} to {max(group):.2f} |")
    lines.append("")
    for language in ("rust", "python"):
        pipe = f"ncp2-{language}-{language}-pipe-n0"
        left, right = (", ".join(f"{v:.3f}" for v in runs[pipe]) for runs in (before, after))
        lines.append(f"- {language.title()} pipe block medians (µs): {left} vs. {right}.")
    other = [v for k, v in ratios.items() if not k.startswith("ncp2-")]
    require(len(other) == 100, "comparison group")
    changed = sum(abs(v - 1) > Decimal("0.03") for v in other)
    lines.append(f"- Outside NCP 2, {changed} of {len(other)} configurations changed by more than 3% in either direction.")
    lines.append("<!-- timings-ratios:end -->")
    return "\n".join(lines)


def controls():
    for study, (design, power, *_) in STUDIES.items():
        folder = f"comparison/results-{study}"
        plan, rows, report = load(folder)
        for reason in ("run order", "run status", "conditions", "block record"):
            changed = deepcopy(rows)
            if reason == "run order":
                changed[0] = changed[1]
            elif reason == "run status":
                changed[0]["returncode"] = False
            elif reason == "conditions":
                changed[0]["power"] = "unknown"
            else:
                first, second = [r for r in changed if r["config"] == "ncp2-python-python-pipe-n0"][:2]
                for field in ("median_us", "p95_us", "p99_us"):
                    first[field], second[field] = second[field], first[field]
            try:
                check(study, folder, design, power, plan, changed, report)
            except ValueError as error:
                require(str(error) == reason, "wrong control failure")
            else:
                raise RuntimeError(f"ignored {reason}")


def main():
    require(sys.argv[1:] in ([], ["--emit"]), "expected --emit or no arguments")
    block = contrast(read(2), read(3))
    if sys.argv[1:]:
        print(block)
        return
    controls()
    text = (ROOT.parent / "docs/NCP-2-EVIDENCE.md").read_text(encoding="utf-8")
    check_table(text, block, "ratios")
    for altered in (text.replace(block, ""), text + block, text.replace("| 1.69 | 1.50 |", "| 1.50 | 1.69 |")):
        try:
            check_table(altered, block, "ratios")
        except ValueError as exc:
            require(str(exc) == "wrong table of ratios", "unrelated table failure")
        else:
            raise RuntimeError("incorrect ratio table passed")
    print("840 historical runs, eight input controls and three table controls checked. Not RC8 measurements.")


if __name__ == "__main__":
    main()
