"""Verify the unabridged RC8 owner and G1 captures before building the public records."""

from __future__ import annotations

import argparse
import json
import lzma
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import study
from study import checks, exact, paired, require

sys.path.insert(0, str(study.OWNER))
import retained


def contents(folder, names):
    require(not folder.is_symlink(), "linked directory")
    found = set()
    for entry in folder.iterdir():
        require(not entry.is_symlink(), "linked input")
        found.add(entry.name)
    require(found == set(names), f"wrong input roster: {found ^ set(names)}")


def owners(root, build):
    plan = checks.decode((root / "plan.json").read_bytes())
    require(plan["revision"] == study.SDK and plan["nest"] == build, "wrong owner pin")
    require(plan["sources"] == paired.inputs() and plan["pilot"] is False, "owner sources or pilot")
    schedule = paired.settings(False)
    require(exact(plan["schedule"]) == exact(schedule), "owner schedule")
    contents(root, {"plan.json"} | {f"{s}-{t}" for s, t in schedule})
    for seed, threads in schedule:
        case = root / f"{seed}-{threads}"
        contents(case, {*paired.MODELS, "result.json", "receipts.json"})
        specs = {model: paired.config(model, seed, threads) for model in paired.MODELS}
        rows = paired.check_trial(case, specs)
        receipts = checks.decode((case / "receipts.json").read_bytes())
        require(exact(rows) == exact(checks.decode((case / "result.json").read_bytes())), "owner totals")
        for row in rows:
            model = row["model"]
            folder, arms = case / model, {}
            contents(folder, {"stepped.bin", "whole.bin", *paired.ARMS})
            for arm in retained.ARMS:
                if arm in paired.ARMS:
                    contents(folder / arm, {"client.ncpt", "history.jsonl"})
                    blob = checks.coupled(folder / arm, specs[model], receipts[arm][model])
                else:
                    blob = (folder / (arm + ".bin")).read_bytes()
                arms[arm] = retained.compact(checks, blob, arm == "whole")
            raw = {p.relative_to(folder).as_posix(): paired.digest(p) for p in folder.rglob("*") if p.is_file()}
            result = dict(nest=build, summary=row, raw=raw, arms=arms)
            retained.check_owner(result, build, seed, threads, model)
            yield result


def gaps(root, build, archive):
    plan = checks.decode((root / "plan.json").read_bytes())
    require(plan["sdk"] == study.SDK and plan["nest"] == build, "wrong G1 pin")
    schedule = study.settings(False)
    require(plan["sources"] == study.sources() and exact(plan["plan"]) == exact(schedule), "G1 plan")
    contents(root, {"plan.json"} | {f"{d}-{t}" for d, _, t in schedule})
    for setting in schedule:
        drive, _, threads = setting
        case = root / f"{drive}-{threads}"
        result = study.evaluate(case, build, setting)
        require(exact(result) == exact(checks.decode((case / "result.json").read_bytes())), "G1 totals")
    for p in sorted(root.rglob("*")):
        require(not p.is_symlink(), "linked file")
        if p.is_dir():
            continue
        data = p.read_bytes()
        require(p.is_file() and len(data) <= 512 * 1024, "unexpected file")
        require(not any(s in data for s in (b"/Users/", b"/home/", b"/private/", b"/tmp/")), "local path")
        entry = zipfile.ZipInfo(f"{build}/{p.relative_to(root).as_posix()}")
        entry.create_system = 3
        entry.external_attr = 0o100644 << 16
        archive.writestr(entry, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("out", "paired_310", "paired_311", "gap_310", "gap_311"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    args.out.mkdir()
    metadata = {}
    with (
        lzma.open(args.out / "owners.jsonl.xz", "xt", encoding="ascii", preset=3) as compact,
        zipfile.ZipFile(args.out / "gaps.zip", "x") as raw,
    ):
        for build, owner, gap in zip(
            study.BUILDS, (args.paired_310, args.paired_311), (args.gap_310, args.gap_311), strict=True
        ):
            for record in owners(owner, build):
                print(exact(record), file=compact)
            gaps(gap, build, raw)
            plan = checks.decode((owner / "plan.json").read_bytes())
            receipt_ids = {p.parent.name: paired.digest(p) for p in owner.glob("*/receipts.json")}
            metadata[build] = {"plan": plan, "sha256": paired.digest(owner / "plan.json"), "receipts": receipt_ids}
    (args.out / "owners.json").write_text(json.dumps(metadata, indent=2, sort_keys=True) + "\n")
    roster = "".join(f"{paired.digest(p)}  {p.name}\n" for p in sorted(args.out.iterdir()))
    (args.out / "SHA256SUMS").write_text(roster, encoding="ascii")
    print(roster, end="")


if __name__ == "__main__":
    main()
