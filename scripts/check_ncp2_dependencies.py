"""Check locked NCP 2 graphs without updating a lockfile or building a benchmark.

Use --zenoh-app with an application's Cargo.toml to check its own resolution too.
This is a source graph check, not a dependency patch or a runtime guarantee.
"""

from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CRATES_IO = "registry+https://github.com/rust-lang/crates.io-index"
# The qualification host reuses NEST sources without changing a historical lock.
CURRENT = (
    "rust",
    "bindings/iceoryx2",
    "benchmarks/equivalent-baseline/harness/rust",
    "benchmarks/fault-campaign/harness/rust-client",
    "benchmarks/multi-agent/harness2/rust",
    "benchmarks/matched/rust",
    "benchmarks/qualification/nest-host",
    "benchmarks/nest-campaign/rust-owner",
)
COMPARISON = "benchmarks/comparison/harness/rust"
ZENOH = ("bindings/zenoh/rust", "benchmarks/zenoh-benchmark/harness/rust", COMPARISON)


def check_resolution(graph: dict[str, Any], manifest: Path, *, zenoh: bool, comparison: bool = False) -> None:
    packages = {package["id"]: package for package in graph["packages"]}
    nodes = {node["id"]: node for node in graph["resolve"]["nodes"]}
    expected = {"transport_tcp"} if comparison else {"transport_tcp", "transport_tls"}
    version = "1.10.1" if comparison else "1.10.2"
    selected: dict[str, str] = {}
    for key, node in nodes.items():
        package = packages[key]
        name = package["name"]
        if name not in {"zenoh", "zenoh-transport"}:
            continue
        features = set(node["features"])
        if not zenoh or features != expected:
            raise SystemExit(f"{manifest}: unexpected {name} features: {sorted(features)}")
        if name in selected or package["version"] != version or package["source"] != CRATES_IO:
            raise SystemExit(f"{manifest}: expected one crates.io {name} {version}")
        selected[name] = key
        print(f"  {name} {version}: {', '.join(sorted(features))}")
    if not zenoh:
        return
    if set(selected) != {"zenoh", "zenoh-transport"}:
        raise SystemExit(f"{manifest}: incomplete Zenoh graph")

    # Unrelated workspace members and dev/build dependencies must not satisfy
    # missing edges. Cargo uses null for an ordinary dependency kind.
    edges = {
        key: {dep["pkg"] for dep in node["deps"] if any(k["kind"] is None for k in dep["dep_kinds"])}
        for key, node in nodes.items()
    }
    root = graph["resolve"]["root"]
    if root not in nodes:
        raise SystemExit(f"{manifest}: select a package manifest, not a virtual workspace")
    reachable = set()
    pending = [root]
    while pending:
        key = pending.pop()
        if key not in reachable:
            if key not in edges:
                raise SystemExit(f"{manifest}: incomplete dependency graph")
            reachable.add(key)
            pending.extend(edges[key])
    binding = [key for key in reachable if packages[key]["name"] == "sepahead-ncp-zenoh"]
    parents = [root] if comparison else binding
    api, transport = selected["zenoh"], selected["zenoh-transport"]
    if len(parents) != 1 or api not in edges[parents[0]] or transport not in edges[api]:
        raise SystemExit(f"{manifest}: missing normal dependency path to zenoh -> zenoh-transport")
    # A second, newer direct dependency does not replace Zenoh 1.10.x's ^0.10.0.
    codecs = [key for key in edges[transport] if packages[key]["name"] == "lz4_flex"]
    if len(codecs) != 1 or packages[codecs[0]]["source"] != CRATES_IO:
        raise SystemExit(f"{manifest}: expected one zenoh-transport -> crates.io lz4_flex edge")
    codec = packages[codecs[0]]
    codec_features = sorted(nodes[codecs[0]]["features"])
    print(f"  zenoh-transport -> lz4_flex {codec['version']}: {', '.join(codec_features)}")


def check_graph(manifest: Path, offline: bool, *, zenoh: bool, comparison: bool = False) -> None:
    print(f"== {manifest}", flush=True)
    # Pick up the application's own Cargo configuration, not the caller's.
    command = ["cargo", "metadata", "--manifest-path", manifest.name, "--format-version", "1", "--locked", "--all-features"]
    if offline:
        command.append("--offline")
    # With no --filter-platform, Cargo resolves the union across targets, including
    # features enabled by other dependencies. A lockfile alone omits these features.
    graph = json.loads(subprocess.check_output(command, cwd=manifest.parent))
    check_resolution(graph, manifest, zenoh=zenoh, comparison=comparison)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--zenoh-app", type=Path, metavar="CARGO_TOML", help="also check a locked downstream application")
    args = parser.parse_args()
    for directory in (*CURRENT, *ZENOH):
        check_graph(
            ROOT / directory / "Cargo.toml", args.offline, zenoh=directory in ZENOH, comparison=directory == COMPARISON
        )
    if args.zenoh_app:
        check_graph(args.zenoh_app, args.offline, zenoh=True)


if __name__ == "__main__":
    main()
