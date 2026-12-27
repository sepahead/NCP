"""Run the NCP part of PROTOCOL.md, or check the saved observations again."""

import argparse
from contextlib import ExitStack
from hashlib import sha256
import os
from pathlib import Path
import platform
import signal
from statistics import mean, stdev
import subprocess
import sys
import traceback

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from worker import CONTRACT, MODELS, config, exact, ncp, np, require
from checks import compare, decode, evaluate, requests, serialize

ROOT = HERE.parents[2]
ARMS = ("python", "rust")


def save(path, value):
    with path.open("x") as out:
        print(exact(value), file=out)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def sources(paths):
    return {str(path.relative_to(ROOT)): digest(path) for path in sorted(paths)}


def inputs():
    paths = [HERE / name for name in ("Cargo.lock", "Cargo.toml", "build.rs", "contract.json", "src/lib.rs", "run.py",
                                      "checks.py", "worker.py", "PROTOCOL.md")]
    paths += [HERE.parent / name for name in ("harness/networks.py", "harness/networks7.py", "step-replay/compare.py")]
    paths += [ROOT / "rust/Cargo.toml", *ROOT.glob("rust/src/**/*.rs"), *ROOT.glob("python/ncp/**/*.py")]
    return sources(paths)


def settings(pilot):
    if pilot:
        return [(101, 2)]
    return [(seed, t) for seed in range(20261271, 20261276) for t in (1, 2)]


def environment(threads, version):
    return dict(os.environ, EXPECTED_NEST=version, PYNEST_QUIET="1", OMP_NUM_THREADS=str(threads),
                OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1", VECLIB_MAXIMUM_THREADS="1")


def command(spec, arm, path, lib):
    return [sys.executable, "-IB", str(HERE / "worker.py"), arm, spec["model"], str(spec["seed"]),
            str(spec["threads"]), str(path), str(lib)]


def pair(folder, specs, arm, lib, env):
    owners, hashes, result = {}, {}, {}
    with ExitStack() as stack:
        for model, spec in specs.items():
            path = folder / model / arm
            path.mkdir()
            tap = stack.enter_context(ncp.Tap(path / "client.ncpt", recorder=arm))
            channel = ncp.spawn(command(spec, arm, path / "history.jsonl", lib), tap=tap, env=env)
            stack.callback(channel.close)
            owners[model] = stack.enter_context(ncp.Client(channel, CONTRACT, timeout=120, retries=0))
            hashes[model] = sha256()
        schedules = [requests(specs[m], c.nonce) for m, c in owners.items()]
        for group in zip(*schedules, strict=True):
            # Send to both processes before waiting for either. One pending request per session.
            pending = [c.start(op, body) for c, (op, body, _) in zip(owners.values(), group, strict=True)]
            for (model, client), p, (op, body, decline) in zip(owners.items(), pending, group, strict=True):
                try:
                    reply = client.finish(p)
                except ncp.Declined as refusal:
                    require(refusal.code == decline, f"unexpected refusal: {refusal}")
                    continue
                require(decline is None and reply.request == p.identity, "unexpected success")
                if op == "step":
                    hashes[model].update(serialize(reply.body, body))
                else:
                    require(exact(reply.body) == exact(body), "control receipt")
    for model, client in owners.items():
        require(client.channel.returncode == 0, f"{arm} owner exit: {client.channel.returncode}")
        result[model] = dict(pid=client.channel.process.pid, session=client.session, opening=client.nonce,
                             payload=hashes[model].hexdigest(), exit=client.channel.returncode)
    return result


def timeout(*_):
    raise TimeoutError("owner pair exceeded 120 s")


def trial(folder, specs, lib, env):
    folder.mkdir()
    for model in MODELS:
        (folder / model).mkdir()
    for arm in ("whole", "stepped"):
        for model, spec in specs.items():
            path = folder / model / (arm + ".bin")
            subprocess.run(command(spec, arm, path, lib), env=env, timeout=120, check=True)
    receipts = {}
    for arm in ARMS:
        signal.alarm(120)
        try:
            receipts[arm] = pair(folder, specs, arm, lib, env)
        finally:
            signal.alarm(0)
    save(folder / "receipts.json", receipts)


def check_trial(folder, specs):
    require(not (folder / "failure.json").exists(), "recorded failure")
    receipts = decode((folder / "receipts.json").read_bytes())
    require(set(receipts) == set(ARMS), "owner roster")
    for arm in ARMS:
        pair = receipts[arm]
        require(set(pair) == set(MODELS), "network roster")
        for key in ("pid", "session", "opening"):
            require(len({r[key] for r in pair.values()}) == 2, "shared kernel or opening")
    return [evaluate(folder / model, spec, receipts) for model, spec in specs.items()]


def report(rows, pilot):
    require(len(rows) == 2 * len(settings(pilot)), "incomplete schedule")
    for model in MODELS:
        for threads in ([2] if pilot else [1, 2]):
            group = [x for x in rows if x["model"] == model and x["threads"] == threads]
            print(model, threads, "threads", len(group), "pairs matched per owner")
            for field in ("spikes", "voltage", "quiet", "nonzero_offsets"):
                values = [row[field] for row in group]
                print(field, sum(values), "mean", mean(values), "sample SD", None if pilot else stdev(values))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("pilot", "run", "check-pilot", "check"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--lib", type=Path, required=True)
    parser.add_argument("--nest-version", choices=("3.10.0", "3.11.0"), default="3.10.0")
    args = parser.parse_args()
    pilot = args.action.endswith("pilot")
    launch = not args.action.startswith("check")
    root, lib = args.output.resolve(), args.lib.resolve(strict=True)
    if args.nest_version == "3.10.0":
        require(platform.python_version() == "3.11.15" and np.__version__ == "1.26.4", "reference environment")
    else:
        require(platform.python_version() == "3.11.13" and np.__version__ == "2.4.6", "wheel environment")
    require(len(compare.controls()) == 21, "comparison controls")
    manifest = dict(pilot=pilot, nest=args.nest_version, python=platform.python_version(), numpy=np.__version__,
                    revision=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
                    sources=inputs(), extension_sha256=digest(lib), schedule=settings(pilot))
    if launch:
        root.mkdir()
        save(root / "plan.json", manifest)
        signal.signal(signal.SIGALRM, timeout)
    require(exact(decode((root / "plan.json").read_bytes())) == exact(manifest), "plan or inputs changed")
    rows = []
    for seed, threads in settings(pilot):
        folder = root / f"{seed}-{threads}"
        specs = {model: config(model, seed, threads) for model in MODELS}
        try:
            if launch:
                trial(folder, specs, lib, environment(threads, args.nest_version))
            observed = check_trial(folder, specs)
            if launch:
                save(folder / "result.json", observed)
            require(exact(decode((folder / "result.json").read_bytes())) == exact(observed), "result changed")
            print(folder.name, "matched", flush=True)
            rows.extend(observed)
        except Exception:
            traceback.print_exc()
            if launch:
                save(folder / "failure.json", {"error": traceback.format_exc()})
    require(manifest["sources"] == inputs() and manifest["extension_sha256"] == digest(lib), "source drift")
    require({path.name for path in root.iterdir()} == {"plan.json"} | {f"{seed}-{t}" for seed, t in settings(pilot)},
            "unexpected or missing trial")
    report(rows, pilot)


if __name__ == "__main__":
    main()
