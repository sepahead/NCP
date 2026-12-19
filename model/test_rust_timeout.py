"""Make one wrong SDK verdict in a temporary Rust build. Require the exact failure."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile


def run() -> None:
    rust = Path(__file__).resolve().parents[1] / "rust"
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        for directory in ("examples", "src"):
            shutil.copytree(rust / directory, root / directory)
        for file in ("Cargo.toml", "Cargo.lock", "README.md"):
            shutil.copyfile(rust / file, root / file)
        client = root / "src/client.rs"
        original = client.read_text(encoding="utf-8")
        call = 'Error::ended("local.timeout", Executed::Unknown, "")'
        if original.count(call) != 1:
            raise RuntimeError("expected exactly one terminal timeout")
        env = dict(os.environ, CARGO_TARGET_DIR=str(root / "target"), RUST_BACKTRACE="0")
        for changed in (False, True):
            if changed:
                client.write_text(
                    original.replace(call, call.replace("::Unknown", "::No")), encoding="utf-8"
                )
            subprocess.run(
                ["cargo", "build", "--locked", "--release", "--example", "rust_model_check"],
                cwd=root, env=env, check=True,
            )
            result = subprocess.run(
                [str(root / "target/release/examples/rust_model_check"), "1"],
                cwd=root, env=env, text=True, capture_output=True, timeout=60,
            )
            if changed:
                error = 'Rust core invariant violated: "P7 VIOLATED: wrong timeout outcome"'
                if result.returncode != 101 or result.stderr.splitlines().count(error) != 1:
                    raise RuntimeError(f"expected only the timeout violation, observed {result}")
            elif (result.returncode != 0 or result.stderr or
                  not result.stdout.startswith(
                      "rust model check (faults=1): core=827 reachable worlds (1503 transitions), "
                      "lockstep=8 invariant checks, rounds=8 scenario checks in "
                  )):
                raise RuntimeError(f"unmodified client failed: {result}")
    print("Rust timeout control: 827 worlds, then P7 rejected the incorrect SDK verdict")


if __name__ == "__main__":
    run()
