#!/usr/bin/env python3
"""Run the equivalent-semantics layered baseline benchmark (see PROTOCOL.md). Resumable.

Usage:
  run.py RESULTS_DIR --python PYTHON [--smoke]

Compares incremental semantic layers of a clean hand-rolled DIY protocol (L0 raw,
L1 +SHA-256, L2 +at-most-once/ack/verdicts, L3 +hash-chained transcript) against
the NCP 2 SDK (standard and with buffered Tap transcript recording) across both
Python (pipe and ZeroMQ IPC) and Rust (pipe) on the exact comparison spike workload.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import platform
import random
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "benchmarks"))
import conditions  # noqa: E402

PROTOCOL = "PROTOCOL.md"
SEED = 20261214
BLOCKS = 3
SPIKES = (0, 127, 1788, 87381)
CALLS = {0: (5000, 500), 127: (5000, 500), 1788: (5000, 500), 87381: (300, 30)}
SMOKE_CALLS = (100, 10)


def now() -> str:
    return dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def out(command: list[str], **kwargs) -> str:
    return subprocess.run(command, capture_output=True, text=True, check=True, **kwargs).stdout.strip()


def cargo_build(manifest: Path, target: Path, examples: bool = False, locked: bool = True) -> None:
    cmd = ["cargo", "build", "--release", "--quiet", "--manifest-path", str(manifest)]
    if locked:
        cmd.append("--locked")
    if examples:
        cmd.append("--examples")
    subprocess.run(cmd, check=True, env=dict(os.environ, CARGO_TARGET_DIR=str(target)))


def build(work: Path) -> dict[str, Path]:
    cargo_build(ROOT / "rust" / "Cargo.toml", work / "ncp2-target", examples=True, locked=True)
    cargo_build(
        HERE / "harness" / "rust" / "Cargo.toml",
        work / "eq-target",
        examples=False,
        locked=(HERE / "harness" / "rust" / "Cargo.lock").exists(),
    )
    cargo_build(
        ROOT / "benchmarks" / "nest-campaign" / "harness" / "ncp2-rust7" / "Cargo.toml",
        work / "probe-target",
        examples=False,
        locked=True,
    )
    return {
        "echo_owner": work / "ncp2-target" / "release" / "examples" / "echo_owner",
        "eq_rust": work / "eq-target" / "release" / "ncp-equivalent-baseline",
        "clock_probe": work / "probe-target" / "release" / "clock-probe",
    }


def configurations(python: str, binaries: dict[str, Path]) -> dict[str, dict]:
    py = [python, "-s"]
    diy_py = str(HERE / "harness" / "python" / "diy_protocol.py")
    ncp2_py = str(HERE / "harness" / "python" / "ncp2_bench.py")
    py_owner = py + [str(ROOT / "python" / "tests" / "echo_owner.py")]
    rust_owner = [str(binaries["echo_owner"])]
    eq_rust = str(binaries["eq_rust"])
    configs: dict[str, dict] = {}

    def add(name: str, lang: str, transport: str, layer: str, spikes: int, cmd: list[str]) -> None:
        configs[f"{name}-n{spikes}"] = {
            "arm": name,
            "language": lang,
            "transport": transport,
            "layer": layer,
            "spikes": spikes,
            "command": cmd,
        }

    for n in SPIKES:
        args = ["{calls}", "{warmup}", str(n)]
        # Python DIY over pipe
        for layer in ("l0", "l1", "l2", "l3"):
            add(f"diy-py-pipe-{layer}", "python", "pipe", layer, n, py + [diy_py, "client", "pipe", layer] + args)
        # Python DIY over ZeroMQ IPC
        for layer in ("l0", "l1", "l2", "l3"):
            add(f"diy-py-zmq-{layer}", "python", "zmq-ipc", layer, n, py + [diy_py, "client", "zmq", layer] + args)
        # Python NCP 2 over pipe (standard & buffered transcript)
        add("ncp2-py-pipe", "python", "pipe", "ncp2", n, py + [ncp2_py] + args + ["--"] + py_owner)
        add(
            "ncp2-py-pipe-transcript",
            "python",
            "pipe",
            "ncp2-transcript",
            n,
            py + [ncp2_py, "--transcript"] + args + ["--"] + py_owner,
        )
        # Rust DIY over pipe
        for layer in ("l0", "l1", "l2", "l3"):
            add(
                f"diy-rs-pipe-{layer}",
                "rust",
                "pipe",
                layer,
                n,
                [eq_rust, "diy-client", layer] + args + ["--", eq_rust, "diy-server", layer],
            )
        # Rust NCP 2 over pipe (standard & buffered transcript)
        add("ncp2-rs-pipe", "rust", "pipe", "ncp2", n, [eq_rust, "ncp2-client"] + args + ["--"] + rust_owner)
        add(
            "ncp2-rs-pipe-transcript",
            "rust",
            "pipe",
            "ncp2-transcript",
            n,
            [eq_rust, "ncp2-client", "--transcript"] + args + ["--"] + rust_owner,
        )
    return configs


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("results", type=Path)
    parser.add_argument("--python", default=sys.executable)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()

    args.results.mkdir(parents=True, exist_ok=True)
    work = args.results / ".work"
    binaries = build(work)

    # Functional self-tests + SLOC inventory before any timed run
    env = dict(os.environ, PYTHONPATH=str(ROOT / "python"), PYTHONDONTWRITEBYTECODE="1")
    py_selftest = out([args.python, "-s", str(HERE / "harness" / "python" / "diy_protocol.py"), "self-test"], env=env)
    rs_selftest = out([str(binaries["eq_rust"]), "self-test"])
    py_sloc = json.loads(out([args.python, "-s", str(HERE / "harness" / "python" / "diy_protocol.py"), "sloc"], env=env))
    rs_sloc = json.loads(out([str(binaries["eq_rust"]), "sloc"]))
    (args.results / "sloc.json").write_text(
        json.dumps(
            {
                "python_diy": py_sloc,
                "rust_diy": rs_sloc,
                "python_selftest": py_selftest,
                "rust_selftest": rs_selftest,
            },
            indent=2,
        )
        + "\n"
    )

    configs = configurations(args.python, binaries)
    schedule_path = args.results / "schedule.json"
    if not schedule_path.exists():
        rng = random.Random(SEED)
        order = []
        blocks = 1 if args.smoke else BLOCKS
        for block in range(blocks):
            names = sorted(configs)
            rng.shuffle(names)
            order.extend({"block": block, "config": name} for name in names)
        schedule_path.write_text(
            json.dumps(
                {
                    "protocol": PROTOCOL,
                    "protocol_sha256": hashlib.sha256((HERE / PROTOCOL).read_bytes()).hexdigest(),
                    "seed": SEED,
                    "smoke": args.smoke,
                    "blocks": blocks,
                    "commit": out(["git", "-C", str(ROOT), "rev-parse", "HEAD"]),
                    "worktree_clean": out(["git", "-C", str(ROOT), "status", "--porcelain"]) == "",
                    "python": out([args.python, "-c", "import sys; print(sys.version.split()[0])"]),
                    "rustc": out(["rustc", "--version"]),
                    "platform": platform.platform(),
                    "power": out(["pmset", "-g", "batt"]).splitlines()[0],
                    "created_utc": now(),
                    "order": order,
                },
                indent=1,
            )
            + "\n"
        )

    schedule = json.loads(schedule_path.read_text())
    runs_path = args.results / "runs.jsonl"
    done: set[tuple[int, str]] = set()
    if runs_path.exists():
        for line in runs_path.read_text().splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get("returncode") == 0 and not row.get("disturbed"):
                done.add((row["block"], row["config"]))

    total = len(schedule["order"])
    probe = binaries["clock_probe"]
    for idx, entry in enumerate(schedule["order"], 1):
        key = (entry["block"], entry["config"])
        if key in done:
            continue
        cfg = configs[entry["config"]]
        calls, warmup = SMOKE_CALLS if args.smoke else CALLS[cfg["spikes"]]
        cmd = [part.format(calls=calls, warmup=warmup) for part in cfg["command"]]
        for attempt in range(1, 4):
            before, waited_s = conditions.wait(probe, require_ac=False) if not args.smoke else (None, 0.0)
            c0 = conditions.clocks()
            started = now()
            res = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=300)
            c1 = conditions.clocks()
            after = conditions.read(probe) if not args.smoke else None
            disturbed, slept_s = (
                conditions.disturbed(c0, c1, after, require_ac=False) if after is not None else (False, 0.0)
            )
            row = {
                "block": entry["block"],
                "config": entry["config"],
                "arm": cfg["arm"],
                "language": cfg["language"],
                "transport": cfg["transport"],
                "layer": cfg["layer"],
                "spikes": cfg["spikes"],
                "attempt": attempt,
                "started_utc": started,
                "finished_utc": now(),
                "returncode": res.returncode,
                "disturbed": disturbed,
                "waited_s": round(waited_s, 2),
                "slept_s": round(slept_s, 3),
                "conditions_before": before,
                "conditions_after": after,
            }
            if res.returncode == 0:
                data = json.loads(res.stdout.strip().splitlines()[-1])
                row.update(data)
            else:
                row["stderr"] = res.stderr[-1500:]
            with open(runs_path, "a", encoding="utf-8") as fp:
                fp.write(json.dumps(row) + "\n")
                fp.flush()
                os.fsync(fp.fileno())
            status = f"{row.get('median_us', -1):.2f} us" if res.returncode == 0 else f"FAIL rc={res.returncode}"
            flag = " [disturbed]" if disturbed else ""
            print(f"[{idx}/{total}] b{entry['block']} {entry['config']} (try {attempt}): {status}{flag}", flush=True)
            if res.returncode == 0 and not disturbed:
                break


if __name__ == "__main__":
    main()
