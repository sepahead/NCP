"""A1: use the original RC8 example and retain its real client-side recordings."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import subprocess
import sys
import tarfile
import tempfile
from itertools import product
from pathlib import Path

SDK = "52716db0f7448b1caf7ddc1bb9ddd788d34f69a0"
BODY = "89ef72fe93ef155a39794dee6f580e0a23848308"
CONTRACTS = {
    "3.10.0": ("1.0.0", "1fcb67c30a0ebc0337aff4babecae4653794bdec524924969def7e7000671f8b"),
    "3.11.0": ("1.1.0", "44c0c325532b50efc1bb95a3b27d89c361bc9c5f971a9b63223ec45b7a2960dc"),
}
PYTHON, RUST = "ncp-python/2.0.0rc8", "ncp-rust/2.0.0-rc.8"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git(repo, *args):
    return subprocess.check_output(["git", "--no-replace-objects", *args], cwd=repo, timeout=120)


def sources(args):
    require(re.fullmatch(r"836a6239[0-9a-f]{32}", args.engram_sha), "wrong application revision")
    for repo, sha in ((args.sdk, SDK), (args.crebain, BODY), (args.engram, args.engram_sha)):
        require(git(repo, "rev-parse", "HEAD").decode().strip() == sha, "wrong checkout")
        require(not git(repo, "status", "--porcelain", "--untracked-files=all"), "changed checkout")
    return {"sdk": SDK, "crebain": BODY, "engram": args.engram_sha, "executable": digest(args.body)}


def export(repo, tree, dest):
    # Use only tracked files. -B alone would not prevent a stale .pyc from being read.
    data = git(repo, "archive", "--format=tar", "HEAD", "--", *tree)
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        for member in archive:
            require(member.isdir() or member.isfile(), "non-regular source")
            require(not member.name.endswith(".pyc"), "bytecode in source")
        archive.extractall(dest, filter="data")


def check_open(name, sent, received, expected, run):
    app, identity, sdk = expected
    for row in (sent, received):
        require(row["application"] == app and row["contract"] == identity, f"wrong role for {name}")
    require(sent["run"] == run, "wrong run")
    require(received["implementation"] == sdk, f"wrong SDK for {name}")


def controls():
    sent = {"application": "lab.reducer", "contract": "test", "run": "a"}
    received = {**sent, "implementation": PYTHON}
    expected = ("lab.reducer", "test", PYTHON)
    check_open("m0", sent, received, expected, "a")
    for request, reply in (
        ({**sent, "run": "b"}, received),
        (sent, {**received, "implementation": "ncp-python/2.0.0rc7"}),
        (sent, {**received, "application": "crebain.body"}),
        ({**sent, "contract": "other"}, received),
    ):
        try:
            check_open("m0", request, reply, expected, "a")
        except ValueError:
            continue
        raise ValueError("opening control accepted")


def replay(lab, args, folder, failed, sessions, runs):
    ncp = lab.ncp
    names = [f"k{i}" for i in range(args.kernels)] + [f"{p}{i}" for p in "mw" for i in range(args.worlds)]
    files = sorted(folder.glob("*.ncpt"))
    require(len(files) == len(names), "incomplete file roster")
    run = files[0].stem.rsplit("-", 1)[0]
    require(run not in runs, "reused run")
    runs.add(run)
    paths = {key: folder / f"{run}-{key}.ncpt" for key in names}
    require(set(paths.values()) == set(files), "spliced run")
    lab.verify_links(args, run, paths, failed)
    roles = {
        "k": ("engram.nest", CONTRACTS[args.version][1], PYTHON),
        "m": ("lab.reducer", lab.MIX.identity, PYTHON),
        "w": ("crebain.body", digest(args.crate / "contracts/crebain.body.v1.json"), RUST),
    }
    responses = {}
    for name, path in paths.items():
        records = ncp.transcript.read(path).records
        frames = [ncp.decode(r.frame, ncp.DEFAULT_BOUND).message for r in records]
        check_open(name, frames[0]["body"], frames[1]["body"], roles[name[0]], run)
        session = frames[0]["session"]
        require(session not in sessions, "reused client session")
        sessions.add(session)
        # Compare application replies across fresh openings, never the chain identities.
        responses[name] = [
            (q["op"], a["body"])
            for q, a in zip(frames[::2], frames[1::2], strict=True)
            if q["op"] not in ("open", "close")
        ]
        if name.startswith("k"):
            prepared = lab.decode_prepared(responses[name][0][1], contract_version=args.engram_contract)
            require(prepared.native_version == args.version, "wrong native version")
            if not failed:
                end = lab.decode_terminal(responses[name][-1][1])
                require(
                    (end.steps, end.executed_end_us, end.completed_end_us, end.unread_tail_us)
                    == (8, 160000, 159000, 1000),
                    "wrong final window",
                )
    return responses, {p.name: digest(p) for p in files}


def suite(args, temp):
    export(args.sdk, ["python/ncp", "python/examples/topology_lab.py"], temp)
    export(args.engram, ["packages/ncp2-nest/src"], temp)
    sys.path[:0] = [str(temp / d) for d in ("python", "python/examples", "packages/ncp2-nest/src")]
    import topology_lab as lab

    require(lab.ncp.IMPLEMENTATION == PYTHON, "wrong host SDK")
    require(
        all(Path(m.__file__).resolve().is_relative_to(temp) for m in (lab, lab.ncp, lab.engram)),
        "unexpected import",
    )
    args.crate = args.crebain / "src-tauri/crates/ncp-simulation"
    args.steps = 8
    args.engram_contract = CONTRACTS[args.version][0]
    live = args.action == "run"
    sessions, runs, records = set(), set(), {}
    if live:
        args.out.mkdir()
    for args.kernels, args.worlds in product((1, 2), repeat=2):
        for mode in ("serial", "scheduled", "loss") if args.worlds == 2 else ("serial", "scheduled"):
            name = f"{args.kernels}x{args.worlds}-{mode}"
            folder = args.out / name
            if live:
                folder.mkdir()
                simulation = lab.simulate(args, mode != "serial", folder, dropped=mode == "loss")
                if mode == "serial":
                    direct = simulation
                elif mode == "scheduled":
                    require(direct == simulation, "step or terminal mismatch")
                else:
                    require(simulation == (direct[0], None), "wrong loss case")
            replies, records[name] = replay(lab, args, folder, mode == "loss", sessions, runs)
            if mode == "serial":
                reference = replies
            elif mode == "scheduled":
                require(replies == reference, "different application replies")
    require(len(runs) == 10 and len(sessions) == 47, "wrong trial count")
    require({p.name for p in args.out.iterdir()} == set(records), "extra or missing run")
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("run", "read"))
    parser.add_argument("version", choices=CONTRACTS)
    parser.add_argument("out", type=Path)
    for name in ("sdk", "crebain", "engram", "body"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--engram-sha", required=True)
    args = parser.parse_args()
    require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode, "use -IBS or -OIBS")
    args.body = args.body.resolve(strict=True)
    args.out = args.out.resolve()
    inputs = sources(args)
    controls()
    with tempfile.TemporaryDirectory() as temp:
        files = suite(args, Path(temp).resolve())
    require(sources(args) == inputs, "changed inputs")
    print(
        json.dumps(
            {"check": "A1", "sources": inputs, "version": args.version, "records": files}, sort_keys=True
        )
    )


if __name__ == "__main__":
    main()
