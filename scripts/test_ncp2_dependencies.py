"""Offline controls for the lock and feature policy. No Cargo invocation is needed."""

from __future__ import annotations

import io
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_ncp2_dependencies import CRATES_IO, check_resolution


class ResolutionTests(unittest.TestCase):
    def setUp(self) -> None:
        names = ("app", "sepahead-ncp-zenoh", "zenoh", "zenoh-transport", "lz4_flex")
        self.packages: list[dict[str, Any]] = [
            {"id": name, "name": name, "version": version, "source": CRATES_IO}
            for name, version in zip(names, ("0.1.0", "2.0.0", "1.10.2", "1.10.2", "0.10.0"), strict=True)
        ]
        self.nodes: list[dict[str, Any]] = [
            {"id": name, "features": ["transport_tcp", "transport_tls"] if name.startswith("zenoh") else [], "deps": []}
            for name in names
        ]
        for node, dep in zip(self.nodes[:-1], names[1:], strict=True):
            node["deps"] = [{"pkg": dep, "dep_kinds": [{"kind": None}]}]

    def check(self, *, comparison: bool = False) -> str:
        graph = {"packages": self.packages, "resolve": {"root": "app", "nodes": self.nodes}}
        with redirect_stdout(io.StringIO()) as output:
            check_resolution(graph, Path("app/Cargo.toml"), zenoh=True, comparison=comparison)
        return output.getvalue()

    def test_current_and_historical_graphs_have_separate_policies(self) -> None:
        self.assertIn("zenoh-transport -> lz4_flex 0.10.0", self.check())
        self.nodes[0]["deps"] = self.nodes[1]["deps"]
        for i in (2, 3):
            self.packages[i]["version"] = "1.10.1"
            self.nodes[i]["features"] = ["transport_tcp"]
        self.assertIn("zenoh-transport 1.10.1", self.check(comparison=True))
        with self.assertRaisesRegex(SystemExit, "unexpected zenoh features"):
            self.check()

    def test_unrelated_or_build_only_nodes_do_not_establish_a_runtime_path(self) -> None:
        for node in self.nodes[:-1]:
            with self.subTest(node=node["id"]):
                edge = node["deps"][0]
                edge["dep_kinds"][0]["kind"] = "build"
                with self.assertRaisesRegex(SystemExit, "dependency path|lz4_flex edge"):
                    self.check()
                edge["dep_kinds"][0]["kind"] = None

    def test_no_transport_no_pass(self) -> None:
        self.nodes.clear()
        with self.assertRaisesRegex(SystemExit, "incomplete Zenoh graph"):
            self.check()

    def test_duplicate_transport_is_not_one_supported_graph(self) -> None:
        self.packages.append({**self.packages[3], "id": "other"})
        self.nodes.append({**self.nodes[3], "id": "other"})
        with self.assertRaisesRegex(SystemExit, "expected one crates.io zenoh-transport"):
            self.check()

    def test_reject_a_different_version_or_source(self) -> None:
        self.packages[3]["version"] = "1.9.0"
        with self.assertRaisesRegex(SystemExit, "expected one crates.io zenoh-transport"):
            self.check()
        self.packages[3]["version"] = "1.10.2"
        self.packages[4]["source"] = None
        with self.assertRaisesRegex(SystemExit, "crates.io lz4_flex edge"):
            self.check()

    def test_other_workspace_features_cannot_turn_on_compression(self) -> None:
        self.nodes[3]["features"].append("transport_compression")
        with self.assertRaisesRegex(SystemExit, "transport_compression"):
            self.check()


if __name__ == "__main__":
    unittest.main()
