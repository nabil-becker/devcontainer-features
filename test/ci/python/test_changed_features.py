"""Tests of .github/scripts/changed_features.py over example diffs (stdlib only)."""
import importlib.util
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[3] / ".github" / "scripts" / "changed_features.py"
spec = importlib.util.spec_from_file_location("changed_features", SCRIPT)
cf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cf)

REF = "ghcr.io/nabil-becker/devcontainer-features/"


def make_repo(root):
    """alpha, beta (vendors component part), gamma (dependsOn alpha), delta (external dependsOn only)."""
    deps = {"alpha": {}, "beta": {}, "gamma": {REF + "alpha:1": {}}, "delta": {"ghcr.io/devcontainers/features/python:1": {}}}
    for fid, d in deps.items():
        (root / "src" / fid).mkdir(parents=True)
        (root / "src" / fid / "devcontainer-feature.json").write_text(json.dumps({"id": fid, "dependsOn": d}))
    (root / "src" / "beta" / "part").mkdir()
    (root / "src" / "gamma" / "part").mkdir()
    (root / "components" / "part").mkdir(parents=True)
    (root / "test" / "alpha").mkdir(parents=True)


class Affected(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        make_repo(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def run_files(self, *files):
        return cf.affected(self.root, list(files))

    def test_docs_only_is_none(self):
        self.assertEqual(self.run_files("README.md", "docs/adr/0001-x.md", "LEXICON.md", "TODO.md"), [])

    def test_devhost_and_local_features_are_none(self):
        self.assertEqual(self.run_files(".devcontainer/devcontainer.json", "local-features/devhost/install.sh",
                                        ".github/workflows/lint.yaml", "test/devhost/python/test_x.py"), [])

    def test_one_feature(self):
        self.assertEqual(self.run_files("src/delta/install.sh"), ["delta"])
        self.assertEqual(self.run_files("test/delta/test.sh"), ["delta"])

    def test_dependents_one_level(self):
        self.assertEqual(self.run_files("src/alpha/install.sh"), ["alpha", "gamma"])
        self.assertEqual(self.run_files("test/alpha/test.sh"), ["alpha", "gamma"])

    def test_component_to_its_carriers(self):
        self.assertEqual(self.run_files("components/part/agents.sh"), ["beta", "gamma"])

    def test_unknown_component_or_top_level_file_is_none(self):
        self.assertEqual(self.run_files("components/other/x.sh", "src/notes.md"), [])

    def test_shared_plumbing_is_all(self):
        everything = ["alpha", "beta", "delta", "gamma"]
        for f in (".github/workflows/test.yaml", "test/_global/scenarios.json", ".github/scripts/changed_features.py"):
            self.assertEqual(self.run_files(f), everything)

    def test_mixed(self):
        self.assertEqual(self.run_files("docs/x.md", "src/beta/install.sh"), ["beta"])


class Git(unittest.TestCase):
    def test_unknown_or_zero_base_is_all(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            make_repo(root)
            subprocess.run(["git", "init", "-q", d], check=True)
            self.assertIsNone(cf.changed_files(root, ""))
            self.assertIsNone(cf.changed_files(root, cf.ZERO))
            self.assertIsNone(cf.changed_files(root, "deadbeef" * 5))

    def test_real_diff(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            make_repo(root)
            g = lambda *a: subprocess.run(["git", "-C", d, "-c", "user.name=t", "-c", "user.email=t@t", *a],
                                          check=True, capture_output=True, text=True).stdout.strip()
            g("init", "-q")
            g("add", "-A")
            g("commit", "-qm", "base")
            base = g("rev-parse", "HEAD")
            (root / "src" / "delta" / "x").write_text("x")
            (root / "README.md").write_text("x")
            g("add", "-A")
            g("commit", "-qm", "change")
            self.assertEqual(sorted(cf.changed_files(root, base)), ["README.md", "src/delta/x"])
            self.assertEqual(cf.affected(root, cf.changed_files(root, base)), ["delta"])


if __name__ == "__main__":
    unittest.main()
