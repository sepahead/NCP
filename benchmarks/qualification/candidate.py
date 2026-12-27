"""Shared Q1 source, version and output checks. Never update retained campaign files."""

import argparse
import hashlib
import os
from pathlib import Path
import platform
import subprocess
import sys

HERE = Path(__file__).resolve().parent
BENCH = HERE.parent
ROOT = BENCH.parent
FAULT = BENCH / "fault-campaign"
STUDY = BENCH / "nest-campaign" / "step-replay"
sys.path[:0] = [str(BENCH), str(FAULT)]
from evidence_rows import decode, exact, require  # noqa: E402


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def save(path, data):
    with path.open("xb") as stream:
        stream.write((exact(data) + "\n").encode("ascii"))
        stream.flush()
        os.fsync(stream.fileno())


def load(path):
    return decode(path.read_bytes())


def command(*args):
    return subprocess.check_output(args, cwd=ROOT, text=True).strip()


def parse(families=()):
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("smoke", "full", "check"))
    if families:
        parser.add_argument("family", choices=families)
    else:
        parser.set_defaults(family="content")
    parser.add_argument("output", type=Path)
    parser.add_argument("revision")
    args = parser.parse_args()
    args.output = args.output.resolve()
    require(not args.output.is_relative_to(ROOT), "write outside the checkout")
    require(sys.flags.isolated and sys.dont_write_bytecode, "launch with -IB")
    require(args.mode == "check" or not sys.flags.optimize, "use ordinary Python to launch")
    for name in ("PYTHONPATH", "PYTHONHOME", "PYTHONOPTIMIZE", "RUSTFLAGS", "CARGO_ENCODED_RUSTFLAGS"):
        os.environ.pop(name, None)
    os.environ.update(CARGO_NET_OFFLINE="true", CARGO_BUILD_JOBS="1" if args.family == "zenoh" else "2",
                      PYTHONDONTWRITEBYTECODE="1", PYTHONNOUSERSITE="1", OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1")
    return args


def identity(args):
    rev = command("git", "rev-parse", "HEAD")
    require(rev == args.revision and len(rev) == 40, "wrong candidate commit")
    clean = not command("git", "status", "--porcelain", "--untracked-files=all")
    require(clean or args.mode == "smoke", "full run requires a clean checkout")
    rust = command("rustc", "--version")
    require(rust.startswith("rustc 1.99.1 "), "Rust version")
    paths = ["python/ncp", "rust/src", "rust/examples", "rust/Cargo.toml", "rust/Cargo.lock",
             "benchmarks/evidence_rows.py", "benchmarks/qualification"]
    if args.family == "content":
        paths += ["benchmarks/nest-campaign/step-replay", "benchmarks/nest-campaign/harness",
                  "benchmarks/nest-campaign/PROTOCOL-CONTENT-6.md"]
    else:
        paths += ["bindings/zenoh/python", "bindings/zenoh/rust", "benchmarks/fault-campaign"]
    names = command("git", "ls-files", "--", *paths).splitlines()
    files = {ROOT / name for name in names if not any(p.startswith("results") for p in Path(name).parts)}
    files.update((HERE / "nest-host" / name) for name in ("Cargo.toml", "Cargo.lock"))
    files.update(p for p in HERE.iterdir() if p.suffix in (".py", ".md"))
    return dict(plan="Q1", family=args.family, smoke=args.mode == "smoke", commit=rev,
                tree=command("git", "rev-parse", "HEAD^{tree}"), clean=clean, system=platform.platform(),
                python=platform.python_version(), interpreter=digest(Path(sys.executable)), rustc=rust,
                cargo=command("cargo", "--version"), inputs={str(p.relative_to(ROOT)): digest(p) for p in files})


def initialize(args, metadata):
    manifest = args.output / "candidate.json"
    if args.mode == "check":
        require(exact(load(manifest)) == exact(metadata), "candidate identity or schedule changed")
    else:
        args.output.mkdir(parents=True, exist_ok=False)
        save(manifest, metadata)


def unchanged(args, before):
    require(exact(identity(args)) == exact(before), "candidate changed during campaign")
