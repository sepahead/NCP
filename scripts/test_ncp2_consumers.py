"""Offline parity checks. Run with python3 -B scripts/test_ncp2_consumers.py."""

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
import venv
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_ncp2_consumers as audit  # noqa: E402


class CargoSelection(unittest.TestCase):
    def setUp(self) -> None:
        self.app = Path.cwd() / "Cargo.toml"
        self.source = f"git+{audit.URL}?rev={'1' * 40}#{'1' * 40}"
        self.sdk: dict[str, Any] = {
            "id": "sdk",
            "name": audit.CORE,
            "source": self.source,
            "version": "2.0.0",
            "manifest_path": "rust/Cargo.toml",
        }
        self.node: dict[str, Any] = {
            "id": "app",
            "features": ["custom"],
            "deps": [{"pkg": "sdk", "dep_kinds": [{"kind": None, "target": None}]}],
        }
        self.graph: dict[str, Any] = {
            "workspace_root": str(self.app.parent),
            "workspace_members": ["app"],
            "resolve": {"root": "app", "nodes": [self.node, {"id": "sdk"}]},
            "packages": [{"id": "app", "manifest_path": str(self.app)}, self.sdk],
        }

    def selected(self) -> tuple[Path, list[str]]:
        return audit.rust_graph(self.graph, self.app, self.source, "2.0.0")

    def test_only_one_direct_normal_edge(self) -> None:
        self.assertEqual(self.selected(), (Path("rust/Cargo.toml"), ["custom"]))
        for kind in ("dev", "build"):
            self.node["deps"][0]["dep_kinds"][0]["kind"] = kind
            with self.assertRaisesRegex(ValueError, "direct normal"):
                self.selected()
        self.node["deps"] = []
        with self.assertRaisesRegex(ValueError, "direct normal"):
            self.selected()

    def test_path_override_wrong_pin_and_wrong_version(self) -> None:
        for source in (None, self.source[:-1] + "2", self.source.replace("https:", "file:")):
            self.sdk["source"] = source
            with self.assertRaisesRegex(ValueError, "wrong resolved"):
                self.selected()
        self.sdk.update(source=self.source, version="1.0.1")
        with self.assertRaisesRegex(ValueError, "wrong resolved"):
            self.selected()

    def test_mixed_or_missing_sdk(self) -> None:
        for name in ("ncp-local", "ncp-core", "ncp-zenoh", audit.CORE, "unrelated-name"):
            rival = {"id": "other", "name": name, "targets": [{"name": "ncp", "kind": ["lib"]}]}
            self.graph["packages"].append(rival)
            with self.assertRaisesRegex(ValueError, "exactly one"):
                self.selected()
            self.graph["packages"].pop()
        self.graph["packages"].pop()
        with self.assertRaisesRegex(ValueError, "exactly one"):
            self.selected()


class SourceParity(unittest.TestCase):
    commit: str
    project: bytes
    version: str
    files: dict[str, bytes]

    @classmethod
    def setUpClass(cls) -> None:
        # Use committed SDK blobs, not the state or version of a local editable installation.
        cls.commit = audit.git("rev-parse", "HEAD").decode().strip()
        cls.project = audit.git("show", f"{cls.commit}:python/pyproject.toml")
        cls.version = tomllib.loads(cls.project.decode())["project"]["version"]
        cls.files = {
            path: audit.git("show", f"{cls.commit}:{path}")
            for path in audit.git("ls-tree", "-r", "--name-only", cls.commit, "python/ncp").decode().splitlines()
        }

    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.module = self.root / "python/ncp"
        for name, data in self.files.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        (self.root / "python/pyproject.toml").write_bytes(self.project)
        self.app = self.root / "pyproject.toml"
        self.requirement = f"sepahead-ncp @ git+{audit.URL}.git@{self.commit}#subdirectory=python"
        self.pin(self.requirement)

    def pin(self, requirement: str) -> None:
        self.app.write_text(f'[project]\ndependencies = ["{requirement}"]\n# {self.requirement}\n', encoding="utf-8")

    def probe(self, expected: int, *options: str | Path) -> str:
        result = subprocess.run(
            [
                sys.executable,
                "-I",
                "-B",
                *(["-O"] * sys.flags.optimize),
                audit.__file__,
                "--commit",
                self.commit,
                "python",
                self.app,
                *(options or ("--checkout", self.root)),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, expected, result.stderr)
        return result.stdout + result.stderr

    def test_wrong_manifest_or_lock_fails_before_cargo(self) -> None:
        version = tomllib.loads(audit.git("show", f"{self.commit}:rust/Cargo.toml").decode())["package"]["version"]
        app = self.root / "Cargo.toml"
        dep = f'package="{audit.CORE}", git="{audit.URL}", rev="{self.commit}", version="={version}"'
        lock = (
            f'[[package]]\nname="{audit.CORE}"\nversion="{version}"\n'
            f'source="git+{audit.URL}?rev={self.commit}#{self.commit}"'
        )
        for declared, locked, message in [
            (dep.replace("git=", "path="), lock, "wrong manifest"),
            (dep.replace(self.commit, "main"), lock, "wrong manifest"),
            (dep.replace(f"={version}", version), lock, "wrong manifest"),
            (dep, lock.replace(f"#{self.commit}", "#old"), "wrong or duplicate locked"),
            (dep, lock.replace(version, "1.0.1"), "wrong or duplicate locked"),
        ]:
            app.write_text(f"[dependencies]\nncp={{{declared}}}\n", encoding="utf-8")
            (self.root / "Cargo.lock").write_text(locked, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, message):
                audit.rust(argparse.Namespace(commit=self.commit, manifest=app))

    def test_exact_archive_resources_and_ignored_generated_cache(self) -> None:
        cache = self.module / "__pycache__"
        cache.mkdir()
        (cache / "old.pyc").write_bytes(b"not an SDK file")
        (self.root / ".ncp-consumer").write_text("legacy v1\n", encoding="utf-8")
        self.assertIn("wire 2", self.probe(0))
        (self.module / "vectors.json").write_bytes(b"{}")
        self.assertIn("changed python/ncp/vectors.json", self.probe(1))

    def test_roster_and_rejection_before_import(self) -> None:
        extra = self.module / "extra.py"
        extra.write_text("# local replacement\n", encoding="utf-8")
        self.assertIn("unexpected file", self.probe(1))
        extra.unlink()
        (self.module / "__init__.py").write_text("raise RuntimeError('should not import')\n", encoding="utf-8")
        self.assertIn("changed python/ncp/__init__.py", self.probe(1))

    def test_pin_not_a_comment_or_mutable_reference(self) -> None:
        for wrong in (
            self.requirement.replace(self.commit, "main"),
            self.requirement.replace("=python", "=other"),
            "sepahead-ncp==1.0.1",
            "ncp-local",
            "unrelated",
        ):
            self.pin(wrong)
            self.assertIn("one pinned", self.probe(1))

    def test_installed_import_metadata_and_vcs_origin(self) -> None:
        # Simulate an installed wheel without a build, pip or access to the network.
        env = self.root / "env"
        venv.EnvBuilder(with_pip=False).create(env)
        exe = env / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
        site = Path(
            subprocess.check_output(
                [exe, "-I", "-B", "-c", "import sysconfig; print(sysconfig.get_path('purelib'))"], text=True
            ).strip()
        )
        shutil.copytree(self.module, site / "ncp")
        info = site / f"sepahead_ncp-{self.version}.dist-info"
        info.mkdir()
        (info / "METADATA").write_text(f"Name: sepahead-ncp\nVersion: {self.version}\n", encoding="utf-8")
        (info / "RECORD").write_text("ncp/__init__.py,,\n", encoding="utf-8")
        self.assertIn(str(site), self.probe(0, "--interpreter", exe))
        vcs = {"url": audit.URL, "subdirectory": "python", "vcs_info": {"vcs": "git", "commit_id": "0" * 40}}
        (info / "direct_url.json").write_text(json.dumps(vcs), encoding="utf-8")
        self.assertIn("VCS provenance", self.probe(1, "--interpreter", exe))
        (info / "METADATA").write_text("Name: sepahead-ncp\nVersion: 1.0.1\n", encoding="utf-8")
        self.assertIn("wrong installed", self.probe(1, "--interpreter", exe))


if __name__ == "__main__":
    unittest.main()
