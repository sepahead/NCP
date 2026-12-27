"""Check the Go exchange witness against the shared corpus and real SDK pipes.

Run with Python 3.11+, a 64-bit Go 1.26+ toolchain with race support, and Rust.
The independent inputs of the Go source are the specification and vectors. This
local check does not count as an implementation by an outside author.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GO = ROOT / "conformance" / "go"
EXPECTED = """Partial check. Owner scenarios that need a stop interface: 1.
frames (decoder program): pass
owner program (9 of 10 scenarios run): pass
"""


def exchange(owner: Path, client: Path) -> None:
    """Pass just the two ends each program needs. There is no timeout retry."""
    with subprocess.Popen([owner], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as server:
        try:
            if server.stdin is None or server.stdout is None:
                raise RuntimeError("missing pipes")
            with subprocess.Popen([client], stdin=server.stdout, stdout=server.stdin) as peer:
                server.stdin.close()
                server.stdout.close()
                try:
                    if peer.wait(timeout=40) or server.wait(timeout=10):
                        raise SystemExit(f"exchange failed: {owner.name} and {client.name}")
                finally:
                    if peer.poll() is None:
                        peer.kill()
        finally:
            if server.poll() is None:
                server.kill()
    print(f"Go client → {owner.name}: open, typed result, decline, step, ping and close passed")


def main() -> None:
    env = dict(os.environ, GOWORK="off", GOPROXY="off", GOTOOLCHAIN="local", GOFLAGS="")
    env["NCP_VECTORS"] = str(ROOT / "conformance" / "vectors.json")
    subprocess.run(["go", "version"], cwd=GO, env=env, check=True)
    unformatted = subprocess.check_output(["gofmt", "-l", "."], cwd=GO, env=env, text=True)
    if unformatted:
        raise SystemExit("gofmt required:\n" + unformatted)
    subprocess.run(["go", "vet", "./..."], cwd=GO, env=env, check=True)
    for options in ([], ["-race"]):
        rows = subprocess.check_output(["go", "test", "-count=1", "-json", *options, "./..."], cwd=GO, env=env)
        reports = [json.loads(line) for line in rows.splitlines()]
        passed = {r["Test"] for r in reports if r["Action"] == "pass" and "Test" in r and "/" not in r["Test"]}
        skipped = [r["Test"] for r in reports if r["Action"] == "skip" and "Test" in r]
        required = {
            "TestClientVectors", "TestFramesAndMessages", "TestOwnerScenarios", "TestUnkeyedExchangeTranscripts",
            "TestMatchingCopies", "TestOpeningInterleavings", "TestResultEncodingFailure", "TestNamedReplyVersion",
        }
        if skipped or required - passed or len(passed) < 12:
            raise SystemExit(f"incomplete Go run: passed={sorted(passed)}, skipped={skipped}")
        print(f"Go ({'race' if options else 'ordinary'}): {len(passed)} test groups, including all 10 owner scenarios")
    with tempfile.TemporaryDirectory() as temporary:
        out = Path(temporary)
        subprocess.run(["go", "build", "-o", str(out) + os.sep, "./cmd/..."], cwd=GO, env=env, check=True)
        check = subprocess.run(
            [sys.executable, "-E", "-s", "-B", "-m", "ncp", "conformance", "--decoder", str(out / "decoder"),
             "--owner", str(out / "owner")],
            cwd=ROOT / "python", stdout=subprocess.PIPE, text=True, check=False, timeout=60,
        )
        if check.returncode != 3 or check.stdout != EXPECTED:
            raise SystemExit(f"expected the partial stdio check, got {check.returncode}: {check.stdout!r}")
        print(check.stdout, end="")
        exchange(out / "owner", out / "client")
        cargo = ["cargo", "build", "--locked", "--release", "--example", "conformance_owner", "--message-format=json"]
        artifacts = subprocess.check_output(cargo, cwd=ROOT / "rust")
        peers = [
            Path(row["executable"]) for row in map(json.loads, artifacts.splitlines())
            if row.get("executable") and row.get("target", {}).get("name") == "conformance_owner"
        ]
        if len(peers) != 1:
            raise SystemExit("Cargo did not emit one conformance_owner")
        exchange(peers[0], out / "client")


if __name__ == "__main__":
    main()
