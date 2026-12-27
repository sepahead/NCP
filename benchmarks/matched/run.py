#!/usr/bin/env python3
"""Run or verify one matched schedule. Never append to a previous attempt."""

from __future__ import annotations

import argparse
import contextlib
import datetime
import importlib.metadata
import os
from pathlib import Path
import platform
import select
from secrets import token_hex
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from experiment import (
    HERE,
    ROOT,
    config,
    decode,
    exact,
    input_hashes,
    pairs,
    read,
    require,
    schedule,
    sha256,
    trial_metrics,
)

RUST = HERE / "rust"
BINARY = RUST / "target/release/matched-worker"


def source():
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()

    return dict(
        revision=git("rev-parse", "HEAD"),
        clean=not git("status", "--porcelain"),
        inputs=input_hashes(),
        binary=sha256(BINARY.read_bytes()).hexdigest(),
    )


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def finish(proc, phase):
    # wait4 reports this worker's own maximum RSS. RUSAGE_CHILDREN would leak the
    # peak of every previous arm into all subsequent measurements.
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        pid, status, usage = os.wait4(proc.pid, os.WNOHANG)
        if pid:
            proc.returncode = os.waitstatus_to_exitcode(status)
            require(proc.returncode == 0, f"{phase}: exit {proc.returncode}")
            return usage.ru_maxrss * (1 if sys.platform == "darwin" else 1024)
        time.sleep(0.005)
    raise TimeoutError(f"{phase}: timeout")


@contextlib.contextmanager
def child(argv, stdin, stdout, err, job, fds=()):
    env = dict(os.environ, BENCH_SHA256="1" if job["layer"].endswith("-sha") else "0")
    with subprocess.Popen(argv, stdin=stdin, stdout=stdout, stderr=err, env=env, pass_fds=fds) as proc:
        try:
            yield proc
        finally:
            if proc.returncode is None:
                proc.kill()


def trial(job, err):
    argv = [str(BINARY)] if job["language"] == "rust" else [sys.executable, "-IB", str(HERE / "worker.py")]
    spec = exact(job)
    with contextlib.ExitStack() as stack:
        data = stack.enter_context(tempfile.TemporaryFile())
        reply = stack.enter_context(tempfile.TemporaryFile())
        data.write(exact(list(pairs(job))).encode())
        data.seek(0)
        endpoint = "-"
        server = None
        fds = ()
        if job["carrier"] != "local":
            server = stack.enter_context(
                child(
                    [*argv, "server", spec, f"matched-{token_hex(12)}"],
                    subprocess.PIPE,
                    subprocess.PIPE,
                    err,
                    job,
                )
            )
            if job["carrier"] == "pipe":
                fds = (server.stdout.fileno(), server.stdin.fileno())
                endpoint = ":".join(map(str, fds))
            else:
                require(select.select([server.stdout], [], [], 30)[0], "startup timeout")
                endpoint = server.stdout.readline(128).decode().strip()
                require(endpoint, "startup failed")
        with child([*argv, "client", spec, endpoint], data, reply, err, job, fds) as client:
            rss = finish(client, "client")
        if server:
            server.stdin.close()
            server_rss = finish(server, "server")
        else:
            server_rss = None
        reply.seek(0)
        result = dict(decode(reply.read()), client_rss_bytes=rss, server_rss_bytes=server_rss)
        trial_metrics(job, result)
        return result


def run(directory, mode, study, pilot):
    require(sys.platform in ("darwin", "linux"), "RSS units supported on Darwin and Linux")
    require(not directory.exists(), "output path must not exist")
    require(not directory.is_relative_to(ROOT), "write outside checkout")
    subprocess.run(
        ["cargo", "build", "--release", "--locked", "--target-dir", str(RUST / "target"), "-j2"],
        cwd=RUST,
        check=True,
    )
    before = source()
    require(mode != "measure" or before["clean"], "dirty measurement")
    packages = {p: importlib.metadata.version(p) for p in ("grpcio", "pyzmq", "eclipse-zenoh")}
    if mode == "measure":
        require(pilot is not None, "give --pilot with a full matching smoke directory")
        smoke = read(pilot, "smoke", study)
        require(not smoke["failed"] and not smoke["missing"], "failed smoke run")
        metadata = decode((pilot / "schedule.json").read_bytes())
        require(
            metadata["source"] == before
            and packages == metadata["packages"]
            and sys.version == metadata["python"],
            "smoke sources or interpreter changed",
        )
    plan = dict(
        mode=mode,
        source=before,
        order=schedule(mode, study),
        started=now(),
        extensions_sha256=sha256((HERE / "EXTENSIONS.md").read_bytes()).hexdigest(),
        pilot_sha256=sha256((pilot / "end.json").read_bytes()).hexdigest() if mode == "measure" else None,
        host=platform.platform(),
        cpu_count=os.cpu_count(),
        python=sys.version,
        rust=subprocess.check_output(["rustc", "-V"], text=True).strip(),
        packages=packages,
        protocol_sha256=sha256((HERE / "PROTOCOL.md").read_bytes()).hexdigest(),
    )
    directory.mkdir()
    (directory / "schedule.json").write_text(exact(plan) + "\n")
    failures = 0
    with (directory / "runs.jsonl").open("x") as rows, (directory / "worker.log").open("xb") as err:
        for i, job in enumerate(plan["order"]):
            row = dict(job=job, load_before=os.getloadavg()[0], result=None, failure=None)
            err.write(f"{i} {config(job)} block={job['block']}\n".encode())
            err.flush()
            try:
                row["result"] = trial(job, err)
            except (ValueError, TimeoutError, OSError, KeyError, TypeError) as error:
                failures += 1
                row["failure"] = f"{type(error).__name__}: {error}"
            row["load_after"] = os.getloadavg()[0]
            print(exact(row), file=rows, flush=True)
            print(i + 1, config(job), row["failure"] or "ok", flush=True)
            if failures == 3:
                break
    end = dict(finished=now(), source=source())
    for name in ("schedule.json", "runs.jsonl"):
        end[name] = sha256((directory / name).read_bytes()).hexdigest()
    (directory / "end.json").write_text(exact(end) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("setup", "smoke", "measure"))
    parser.add_argument("directory", type=Path)
    parser.add_argument("--study", choices=("world", "graph", "spikes"), default="world")
    parser.add_argument("--pilot", type=Path, help="matching smoke directory, required for measurement")
    parser.add_argument("--check", action="store_true", help="only read and verify retained data")
    args = parser.parse_args()
    directory = args.directory.resolve()
    if not args.check:
        run(directory, args.mode, args.study, args.pilot)
    result = read(directory, args.mode, args.study)
    text = exact(result) + "\n"
    summary = directory / "summary.json"
    if args.check:
        require(summary.read_text() == text, "summary changed")
    else:
        summary.write_text(text)
    print(exact({k: v for k, v in result.items() if k != "arms"}))
    if result["missing"] or result["failed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
