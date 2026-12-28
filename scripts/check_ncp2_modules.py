"""Check package boundaries and the modules reached by one plain local exchange.

This is not a whole-program dependency proof. The Python trace covers the call on
both threads, after import. The Rust check covers the declared crate and its lock.
"""

from __future__ import annotations

import ast
import sys
import threading
import tomllib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "python/ncp"
CORE = {"frame", "messages", "events", "contract", "owner", "client"}
ALLOWED = {
    "frame": set(),
    "events": set(),
    "messages": {"frame"},
    "contract": {"frame", "messages"},
    "owner": {"frame", "messages", "events", "contract"},
    "client": {"frame", "messages", "events", "contract", "owner"},
    "topology": {"frame", "messages"},
}
RUST = {"getrandom", "serde", "serde_json", "sha2", "socket2"}
OPTIONAL = ("zenoh", "iceoryx2", "pyo3", "pid-core", "crebain", "engram", "nest-simulator")


def require(condition: bool, why: str) -> None:
    if not condition:
        raise ValueError(why)


def imports(name: str, text: str) -> None:
    """Include function-local and conditional imports. Reject new upward edges."""
    tree = ast.parse(text)
    # Only Array.to_numpy() can ask the caller for an installed array library.
    conversions = {
        item
        for cls in tree.body
        if isinstance(cls, ast.ClassDef) and cls.name == "Array"
        for method in cls.body
        if isinstance(method, ast.FunctionDef) and method.name == "to_numpy"
        for item in method.body
        if isinstance(item, ast.Import)
    }
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.level:
            require(node.level == 1, f"{name}: import outside package")
            targets = {node.module} if node.module else {alias.name for alias in node.names}
            require(targets <= ALLOWED[name], f"{name}: unexpected SDK imports {targets - ALLOWED[name]}")
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            paths = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""]
            for path in paths:
                if name == "frame" and node in conversions and path == "numpy":
                    continue
                require(path.split(".")[0] in sys.stdlib_module_names, f"{name}: external import {path}")


def packages(manifest: dict, lock: dict) -> None:
    require(set(manifest["dependencies"]) == RUST, "wrong Rust core dependencies")
    require(not (manifest.keys() & {"build-dependencies", "target"}), "new build or target dependency table")
    names = {p["name"] for p in lock["package"]}
    require(RUST <= names and manifest["package"]["name"] in names, "incomplete Rust core lock")
    for name in names:
        require(not any(name == x or name.startswith(x + "-") for x in OPTIONAL), f"unexpected crate {name}")


def refuse(function, *args) -> None:
    try:
        function(*args)
    except ValueError:
        return
    raise ValueError(f"{function.__name__} accepted a changed boundary")


def trace_local() -> None:
    require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode, "run with -IBS or -OIBS")
    require("ncp" not in sys.modules, "start a new interpreter")
    sys.path.insert(0, str(ROOT / "python"))
    import ncp

    require(Path(ncp.__file__).resolve() == BASE / "__init__.py", "wrong package")
    require(not ({"ncp.calls", "ncp.topology", "ncp.conformance"} & sys.modules.keys()), "eager optional API")
    contract = ncp.Contract.from_bytes(
        b'{"ncp_contract":1,"application":"layers","version":"1","operations":{"read":{}},"streams":{}}'
    )
    reached = set()
    entered = []

    class Read:
        def validate(self, request):
            require(request.op == "read" and request.body == 8, "wrong request")

        def execute(self, request):
            entered.append(request.body)
            return request.body + 1

    def observe(frame, event, arg):
        if event == "call":
            name = frame.f_globals.get("__name__", "")
            if name.startswith("ncp."):
                reached.add(name.removeprefix("ncp."))

    client, service = ncp.channel_pair(capacity=1)
    require(sys.getprofile() is None and threading.getprofile() is None, "run outside a profiler")
    # The trace is restricted to this fresh test process. Never instrument user calls.
    try:
        sys.setprofile(observe)
        threading.setprofile(observe)
        with ThreadPoolExecutor(max_workers=1) as pool:
            worker = pool.submit(ncp.serve_channel, ncp.Owner(contract, Read()), service)
            try:
                with ncp.Client(client, contract, timeout=5, retries=0) as peer:
                    require(peer.call("read", 8).body == 9, "wrong result")
            finally:
                client.close()
            require(worker.result(timeout=5) == "closed", "unclean shutdown")
    finally:
        sys.setprofile(None)
        threading.setprofile(None)
    require(entered == [8], "wrong entry count")
    require({"frame", "messages", "owner", "client", "binding"} <= reached, "incomplete exchange trace")
    require(reached <= CORE | {"binding"}, f"unexpected modules {reached - CORE - {'binding'}}")
    print("One checked request, one start, result 9; reached:", ", ".join(sorted(reached)))


def main() -> None:
    project = tomllib.loads((ROOT / "python/pyproject.toml").read_text())["project"]
    require(not project.get("dependencies"), "Python core needs an installed dependency")
    for name in ALLOWED:
        imports(name, (BASE / f"{name}.py").read_text(encoding="utf-8"))
    refuse(imports, "owner", "def step():\n    from . import topology")
    refuse(imports, "frame", "import numpy")
    refuse(imports, "client", "import ncp_zenoh")
    refuse(imports, "topology", "from .binding import spawn")
    manifest, lock = (tomllib.loads((ROOT / "rust" / f"Cargo.{ext}").read_text()) for ext in ("toml", "lock"))
    packages(manifest, lock)
    refuse(packages, {**manifest, "dependencies": {**manifest["dependencies"], "pid-core": "0.9"}}, lock)
    refuse(packages, manifest, {"package": [*lock["package"], {"name": "zenoh-transport"}]})
    trace_local()
    require("numpy" not in sys.modules, "plain exchange loaded the optional array converter")
    print("SDK boundary checks passed, including six negative controls")


if __name__ == "__main__":
    main()
