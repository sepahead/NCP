"""Adverse readback cases. No Docker: read a recorded pilot and change copies only."""

import argparse
from copy import deepcopy
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from study import check, decode, require, verify_rows


def controls(directory, sdk):
    check(directory, True, sdk)
    records = []
    for role in ("owner", "client"):
        report = decode((directory / f"0-{role}.jsonl").read_bytes().splitlines()[-1])
        records.append(report["cases"])
    cases = [
        ("case count", lambda a, b: a.clear()),
        ("case count", lambda a, b: b.pop()),
        ("case count", lambda a, b: a.append(a[0])),
        ("peer request or receipt mismatch", lambda a, b: b.reverse()),
        ("peer request or receipt mismatch", lambda a, b: a[0]["wire"].update(retries=[])),
        ("kernel evidence", lambda a, b: a[0]["entries"].append(2)),
        ("kernel evidence", lambda a, b: a[1]["entries"].pop()),
        ("kernel evidence", lambda a, b: a[1].update(drops=[4])),
        ("kernel evidence", lambda a, b: a[2].update(output_digest="0" * 64)),
        ("client evidence", lambda a, b: b[0].update(full=True)),
        ("client evidence", lambda a, b: b[1].update(unknown=0)),
        ("client evidence", lambda a, b: b[3].update(unsent=[])),
        ("client evidence", lambda a, b: b[3].update(terminal="closed")),
        ("client evidence", lambda a, b: b[0].update(output_digest="0" * 64)),
        ("exchange counts", lambda a, b: [rows[0]["wire"].update(sends=19) for rows in (a, b)]),
        (
            "reused opening",
            lambda a, b: [rows[1]["wire"].update(nonce=rows[0]["wire"]["nonce"]) for rows in (a, b)],
        ),
    ]
    for reason, mutate in cases:
        left, right = deepcopy(records)
        mutate(left, right)
        try:
            verify_rows(left, right, True)
        except ValueError as exc:
            require(str(exc) == reason, f"wrong rejection for {reason}: {exc}")
        else:
            raise ValueError(f"missed control: {reason}")
    print(f"verified pilot; rejected {len(cases)} altered record sets")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pilot", type=Path)
    parser.add_argument("--sdk", type=Path, default=Path(__file__).resolve().parents[2])
    args = parser.parse_args()
    controls(args.pilot, args.sdk)
