"""Interface tests for complete trials and compiler feedback."""

import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from rattlebench.__main__ import benchmark_digest, main, prepare
from rattlebench.diagnostics import open_goals
from rattlebench.engine import (
    InvalidAnswer, MARKER, ROOT, SUITES, TASKS, Verdict, catalog, starter, validate,
)

LOG = """
error: `distance` has goals that its tactic doesn't prove
 --> cases/distance/src/lib.rt:2:1
    goal returns-clause-case2, line 6 : ⟦b ≤ a → b + result ≡ a⟧ where a = args.a, b = args.b
      -- The hypotheses hold, and the goal fails, at `known.args.a` = `1`, `known.args.b` = `0`
    goal overflow_add-result, line 8 : ⟦x + y < 256⟧
      -- The hypotheses hold, and the goal fails, at `known.args.x` = `255`, `other` = `2`
"""


class TrialTests(unittest.TestCase):
    def test_registry_matches_disk(self):
        self.assertEqual(len(catalog()), 25)
        self.assertEqual(len(SUITES), 5)
        self.assertEqual(set(catalog()), {f.parent.name for f in TASKS.glob("*/starter.rt")})
        self.assertEqual(set(catalog()), {f.name for f in (ROOT / "tests/cases").iterdir() if f.is_dir()})
        self.assertEqual(len(catalog()), len(set(catalog())))
        for group, names in SUITES.items():
            self.assertEqual(len(names), 5, group)
            for name in names:
                with self.subTest(task=name):
                    self.assertEqual(starter(name).count(MARKER), 1)
                    self.assertIn("#[total]", starter(name))
                    self.assertIn("ensures ", starter(name))
                    self.assertTrue((TASKS / name / "instruction.md").read_text().startswith("# "))

    def test_prepare_isolated_suite(self):
        parent = Path(tempfile.mkdtemp()) / "trial"
        prepare(parent, "buffers")
        self.assertEqual({p.name for p in parent.iterdir()}, set(SUITES["buffers"]))
        for path in parent.iterdir():
            self.assertEqual({p.name for p in path.iterdir()}, {"solution.rt", "instruction.md"})
            self.assertEqual((path / "solution.rt").read_text(), starter(path.name))
        with self.assertRaises(FileExistsError):
            prepare(parent, "buffers")

    def test_suite_does_not_change_denominator(self):
        trial = Path(tempfile.mkdtemp())
        with contextlib.redirect_stdout(io.StringIO()) as output:
            code = main(["score", str(trial), "--suite", "ordering", "--json"])
        self.assertEqual(code, 1)
        report = json.loads(output.getvalue())
        self.assertEqual(report["suites"], {"ordering": {"total": 5, "verified": 0}})
        self.assertEqual(report["benchmark_sha256"], benchmark_digest())
        self.assertEqual({r["status"] for r in report["results"]}, {"missing"})

    def test_policy_rejects_brace_escapes_and_keywords_as_locals(self):
        for body in ("let ghost = 1; ghost", "let unsafe = 2; unsafe", "0 /* } */",
                     "let loop = 0; loop {}", "let helper = 1; other()", "９"):
            with self.subTest(body=body), self.assertRaises(InvalidAnswer):
                validate("distance", starter("distance").replace(MARKER, body))

    def test_goal_summaries_keep_partial_values_separate(self):
        first, second = open_goals(LOG)
        self.assertEqual(first["statement"], "⟦b ≤ a → b + result ≡ a⟧")
        self.assertEqual(first["reported_arguments"], {"a": "1", "b": "0"})
        self.assertEqual(second["line"], 8)
        self.assertEqual(second["reported_arguments"], {"x": "255"})
        self.assertEqual(open_goals("ERROR: package not found"), [])

    @patch("rattlebench.__main__.verify", return_value=Verdict("unproved", LOG))
    def test_feedback_and_verbose_log(self, verify):
        path = Path(tempfile.mkdtemp()) / "answer.rt"
        path.write_text(starter("distance").replace(MARKER, "0"))
        for flags in ([], ["--verbose"]):
            with contextlib.redirect_stdout(io.StringIO()) as output:
                code = main(["verify", "distance", str(path), "--json", *flags])
            self.assertEqual(code, 1)
            row = json.loads(output.getvalue())["results"][0]
            self.assertEqual(len(row["goals"]), 2)
            self.assertEqual("diagnostic" in row, bool(flags))

    @patch("rattlebench.__main__.verify")
    def test_symlink_does_not_count_as_answer(self, verify):
        path = Path(tempfile.mkdtemp()) / "answer.rt"
        path.symlink_to(TASKS / "distance/starter.rt")
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(main(["verify", "distance", str(path), "--json"]), 1)
        self.assertEqual(json.loads(output.getvalue())["results"][0]["status"], "invalid")
        verify.assert_not_called()
