#!/usr/bin/env python3
"""Offline source parity for ONE explicit, trusted standalone consumer and NCP Git commit.

    python3 -B scripts/check_ncp2_consumers.py --commit SHA rust APP/Cargo.toml --features FEATURE
    python3 -B scripts/check_ncp2_consumers.py --commit SHA python APP/pyproject.toml --checkout SDK_ROOT
    python3 -B scripts/check_ncp2_consumers.py --commit SHA python APP/pyproject.toml --interpreter VENV/bin/python

Python 3.11+ and Git with --no-lazy-fetch. Have the Git objects and Cargo cache ready.
No builds or consumer entry points. Use a disposable CARGO_HOME for cache isolation.
The Python probe uses an isolated interpreter, without the caller's import path. This checks
that selection, not launcher enforcement, a running binary, observed traffic or compatibility.
"""

from __future__ import annotations

import argparse
import importlib.metadata as metadata
import importlib.util
import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
URL = "https://github.com/sepahead/NCP"
CORE = "sepahead-ncp-core"
LEGACY = {"ncp", "ncp-core", "ncp-local", "ncp-zenoh", "ncp-python", "ncp-gateway", "ncp-cpp"}


def require(condition: bool, reason: str) -> None:
    if not condition:
        raise ValueError(reason)


def git(*args: str, cwd: Path = ROOT) -> bytes:
    return subprocess.check_output(
        ["git", "--no-lazy-fetch", "--no-optional-locks", "--no-replace-objects", *args],
        cwd=cwd,
        stderr=subprocess.DEVNULL,
    )


def compare_tree(commit: str, subtree: str, selected: Path) -> None:
    """Compare exact tracked blobs and roster. Do not trust a revision string in a manifest."""
    expected = {}
    for row in git("ls-tree", "-rz", f"{commit}:{subtree}").split(b"\0"):
        if row:
            entry, name = row.decode().split("\t", 1)
            mode, kind, oid = entry.split()
            require(kind == "blob" and mode in {"100644", "100755"}, "expected regular SDK files")
            expected[name] = oid
    require(bool(expected) and not selected.is_symlink(), "missing or linked SDK directory")
    seen = set()
    for path in selected.rglob("*"):
        rel = path.relative_to(selected)
        if (subtree == "rust" and rel.parts[0] == "target") or (
            subtree == "python/ncp" and "__pycache__" in rel.parts and path.suffix == ".pyc"
        ):
            continue
        require(not path.is_symlink(), f"link in selected {subtree} package")
        if path.is_dir():
            continue
        name = rel.as_posix()
        require(path.is_file() and name in expected, f"unexpected file in {subtree}")
        require(path.read_bytes() == git("cat-file", "blob", expected[name]), f"changed {subtree}/{name}")
        seen.add(name)
    require(seen == expected.keys(), f"incomplete {subtree} file roster")


def is_sdk(name: str) -> bool:
    name = re.sub(r"[-_.]+", "-", name.lower())
    return name in LEGACY or name == "sepahead-ncp" or name.startswith("sepahead-ncp-")


def rust_graph(graph: dict[str, Any], manifest: Path, source: str, version: str) -> tuple[Path, list[str]]:
    root = graph["resolve"]["root"]
    require(
        graph["workspace_members"] == [root] and Path(graph["workspace_root"]).resolve() == manifest.parent,
        "expected a standalone Cargo application",
    )
    app = next(p for p in graph["packages"] if p["id"] == root)
    require(Path(app["manifest_path"]).resolve() == manifest, "metadata selected a different application")
    candidates = [
        p
        for p in graph["packages"]
        if p["id"] != root
        and (is_sdk(p["name"]) or any(t["name"] == "ncp" and "lib" in t["kind"] for t in p["targets"]))
    ]
    require(len(candidates) == 1, "expected exactly one active NCP SDK, no legacy or competing packages")
    sdk = candidates[0]
    require(
        (sdk["name"], sdk["version"], sdk["source"]) == (CORE, version, source), "wrong resolved SDK source or version"
    )
    node = next(n for n in graph["resolve"]["nodes"] if n["id"] == root)
    edges = [e for e in node["deps"] if e["pkg"] == sdk["id"]]
    require(
        len(edges) == 1 and any(k["kind"] is None and k["target"] is None for k in edges[0]["dep_kinds"]),
        "missing direct normal SDK edge",
    )
    return Path(sdk["manifest_path"]), sorted(node["features"])


def rust(args: argparse.Namespace) -> str:
    manifest = args.manifest.resolve(strict=True)
    package = tomllib.loads(git("show", f"{args.commit}:rust/Cargo.toml").decode())["package"]
    version = package["version"]
    require(package["name"] == CORE and version.startswith("2."), "not an NCP 2 Rust source")
    app = tomllib.loads(manifest.read_text(encoding="utf-8"))
    deps = [v for k, v in app.get("dependencies", {}).items() if isinstance(v, dict) and v.get("package", k) == CORE]
    require(len(deps) == 1, "expected one explicit normal core dependency")
    dep = deps[0]
    pin = (dep.get("git"), dep.get("rev"), dep.get("version"))
    require(
        pin == (URL, args.commit, f"={version}") and "path" not in dep, "wrong manifest Git URL, rev or exact version"
    )
    source = f"git+{URL}?rev={args.commit}#{args.commit}"
    lock = tomllib.loads(manifest.with_name("Cargo.lock").read_text(encoding="utf-8"))
    locked = [(p["version"], p.get("source")) for p in lock["package"] if p["name"] == CORE]
    require(locked == [(version, source)], "wrong or duplicate locked SDK")
    command = ["cargo", "metadata", "--manifest-path", str(manifest), "--format-version=1", "--locked", "--offline"]
    if args.no_default_features:
        command.append("--no-default-features")
    if args.all_features:
        command.append("--all-features")
    for features in args.features:
        command.extend(["--features", features])
    result = subprocess.run(command, cwd=manifest.parent, capture_output=True, check=False)
    require(result.returncode == 0, "locked offline cargo metadata failed: check features, lock and local cache")
    selected, enabled = rust_graph(json.loads(result.stdout), manifest, source, version)
    repo = selected.parent.parent
    require(selected == repo / "rust/Cargo.toml" and (repo / ".git").exists(), "expected the selected Git checkout")
    require(git("rev-parse", "HEAD", cwd=repo).decode().strip() == args.commit, "wrong Cargo checkout revision")
    compare_tree(args.commit, "rust", selected.parent)
    return f"{CORE} {version} (locked Cargo graph and package files, application features {enabled})"


def python_sdk(args: argparse.Namespace) -> str:
    app = tomllib.loads(args.manifest.read_text(encoding="utf-8"))["project"]
    requirements = [r for r in app.get("dependencies", []) if is_sdk(re.split(r"[^A-Za-z0-9._-]", r.strip())[0])]
    pin = rf"(?i:sepahead[-_.]ncp)\s*@\s*git\+{re.escape(URL)}(?:\.git)?@{args.commit}#subdirectory=python"
    require(
        len(requirements) == 1 and bool(re.fullmatch(pin, requirements[0].strip())),
        "expected one pinned Python SDK requirement",
    )
    project = git("show", f"{args.commit}:python/pyproject.toml")
    package = tomllib.loads(project.decode())["project"]
    version = package["version"]
    require(package["name"] == "sepahead-ncp" and version.startswith("2."), "not an NCP 2 Python source")
    if args.checkout:
        root = args.checkout.resolve(strict=True)
        if (root / ".git").exists():
            require(
                git("rev-parse", "HEAD", cwd=root).decode().strip() == args.commit, "wrong Python checkout revision"
            )
        base = root / "python"
        require((base / "pyproject.toml").read_bytes() == project, "changed Python package metadata")
        sys.path.insert(0, str(base))
    else:
        matches = list(metadata.distributions(name="sepahead-ncp"))
        require(
            len(matches) == 1 and matches[0].version == version, "missing, duplicate or wrong installed SDK metadata"
        )
        dist = matches[0]
        require(re.sub(r"[-_.]+", "-", str(dist.name).lower()) == package["name"], "wrong distribution name")
        require(any(f.as_posix() == "ncp/__init__.py" for f in dist.files or ()), "distribution does not own ncp")
        base = Path(str(dist.locate_file("")))
        direct = json.loads(dist.read_text("direct_url.json") or "{}")
        if "vcs_info" in direct:
            vcs = direct["vcs_info"]
            require(
                direct.get("url") in {URL, URL + ".git"}
                and direct.get("subdirectory") == "python"
                and vcs.get("vcs") == "git"
                and vcs.get("commit_id") == args.commit
                and vcs.get("requested_revision", args.commit) == args.commit,
                "wrong installed VCS provenance",
            )
    selected = base / "ncp"
    compare_tree(args.commit, "python/ncp", selected)
    spec = importlib.util.find_spec("ncp")
    expected = str(selected / "__init__.py")
    require(spec is not None and spec.origin == expected, "interpreter selects a different ncp")
    # Ignore generated bytecode, including stale caches. -B prevents cache writes.
    sys.pycache_prefix = str(selected / ".unused-bytecode")
    ncp = importlib.import_module("ncp")
    require(
        ncp.__file__ == expected
        and ncp.PROTOCOL == 2
        and ncp.IMPLEMENTATION == f"ncp-python/{version}"
        and ncp.owner.IMPLEMENTATION == ncp.IMPLEMENTATION,
        "imported Python wire or owner identity mismatch",
    )
    return f"sepahead-ncp {version} (isolated import {ncp.__file__}, wire 2)"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--commit", required=True, help="trusted full NCP commit in this repository")
    modes = parser.add_subparsers(dest="mode", required=True)
    cargo = modes.add_parser("rust")
    cargo.add_argument("manifest", type=Path)
    cargo.add_argument("--features", action="append", default=[])
    cargo.add_argument("--no-default-features", action="store_true")
    cargo.add_argument("--all-features", action="store_true")
    py = modes.add_parser("python")
    py.add_argument("manifest", type=Path)
    py.add_argument("--checkout", type=Path, help="NCP root, including python/pyproject.toml")
    py.add_argument("--interpreter", help="isolated Python 3.11+ interpreter to probe")
    args = parser.parse_args()
    try:
        require(bool(re.fullmatch("[0-9a-f]{40}", args.commit)), "supply a full lowercase commit SHA")
        require(git("cat-file", "-t", args.commit).strip() == b"commit", "expected a commit object")
        if args.mode == "python" and (args.interpreter or not sys.flags.isolated or not sys.dont_write_bytecode):
            cmd = [
                args.interpreter or sys.executable,
                "-I",
                "-B",
                *(["-O"] * sys.flags.optimize),
                __file__,
                "--commit",
                args.commit,
                "python",
                args.manifest,
            ]
            if args.checkout:
                cmd.extend(["--checkout", args.checkout])
            return subprocess.call(cmd)
        summary = rust(args) if args.mode == "rust" else python_sdk(args)
        print(f"OK {args.manifest}: {args.commit} {summary}")
        return 0
    except (
        ValueError,
        OSError,
        KeyError,
        StopIteration,
        TypeError,
        ImportError,
        subprocess.CalledProcessError,
    ) as error:
        print(f"FAIL {args.manifest}: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
