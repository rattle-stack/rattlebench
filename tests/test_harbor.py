"""Check export isolation and reward handling without a service account."""

import tempfile
from pathlib import Path
import tomllib
import unittest
from unittest.mock import patch

from integrations.harbor.__main__ import export
from integrations.harbor.grade import grade
from rattlebench.engine import ROOT, SUITES, Verdict, catalog, starter


class HarborTests(unittest.TestCase):
    def test_all_bundles_isolate_reference_answers(self):
        out = Path(tempfile.mkdtemp()) / "export"
        self.assertEqual(export(out), len(catalog()))
        for name in catalog():
            with self.subTest(task=name):
                task = out / name
                for file in ("LICENSE", "NOTICE"):
                    self.assertEqual((task / file).read_bytes(), (ROOT / file).read_bytes())
                config = tomllib.loads((task / "task.toml").read_text())
                self.assertEqual(config["artifacts"], ["/app/solution.rt"])
                self.assertEqual(config["verifier"]["environment_mode"], "separate")
                self.assertIn(name, SUITES[config["metadata"]["suite"]])
                environment = task / "environment"
                self.assertEqual({f.name for f in environment.iterdir()}, {"Dockerfile", "solution.rt"})
                self.assertEqual((environment / "solution.rt").read_text(), starter(name))
                self.assertIn("@sha256:", (environment / "Dockerfile").read_text())
                self.assertEqual((task / "tests/task-id").read_text().strip(), name)
                for module in ("engine.py", "diagnostics.py"):
                    self.assertEqual((task / "tests/rattlebench" / module).read_bytes(),
                                     (ROOT / "rattlebench" / module).read_bytes())
                self.assertFalse(list((task / "tests").rglob("good.rt")))
                self.assertTrue((task / "solution/solve.sh").stat().st_mode & 0o111)
        with self.assertRaises(FileExistsError):
            export(out)

    def test_only_selected_tasks_are_emitted(self):
        parent = Path(tempfile.mkdtemp())
        self.assertEqual(export(parent / "ranges", "ranges"), 5)
        self.assertEqual(export(parent / "single", task="clamp"), 1)
        with self.assertRaises(ValueError):
            export(parent / "invalid", task="../../bad")

    @patch("rattlebench.engine.verify")
    def test_no_reward_for_broken_grader(self, verify):
        parent = Path(tempfile.mkdtemp())
        solution = parent / "solution.rt"
        self.assertEqual(grade(solution, "headroom", parent), 0)
        solution.write_text("test")
        for status, expected in (("verified", 1), ("unproved", 0)):
            verify.return_value = Verdict(status, "")
            self.assertEqual(grade(solution, "headroom", parent), expected)
        verify.return_value = Verdict("error", "")
        with self.assertRaises(RuntimeError):
            grade(solution, "headroom", parent)
