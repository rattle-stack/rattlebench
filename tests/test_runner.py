"""Fast tests. These never need a compiler, network connection or model account."""

import contextlib
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from rattlebench.__main__ import main, start
from rattlebench.engine import (
    InvalidAnswer, MARKER, MAX_BYTES, ROOT, Verdict, catalog, stage, starter, validate, verify,
)


def answer(expression: str) -> str:
    return starter("headroom").replace(MARKER, "    " + expression)


GOOD = answer("limit - used")


class SuiteTests(unittest.TestCase):
    def test_every_challenge_has_two_distinct_controls(self):
        self.assertGreaterEqual(len(catalog()), 5)
        for task in catalog():
            with self.subTest(task=task):
                directory = ROOT / "tests" / "cases" / task
                bodies = [(directory / f"{name}.rt").read_text() for name in ("good", "bad")]
                self.assertNotEqual(*bodies)
                for body in bodies:
                    validate(task, starter(task).replace(MARKER, body))

    def test_reject_modified_header_or_footer(self):
        for changed in (
            GOOD.replace("#[total]", ""),
            GOOD.replace("≤", "<"),
            GOOD.replace("used + result ≡ limit", "result ≡ result"),
            GOOD + "pub fn other() {}\n",
            GOOD.replace("u8", "u16"),
        ):
            with self.subTest(source=changed), self.assertRaises(InvalidAnswer):
                validate("headroom", changed)

    def test_body_cannot_escape_template(self):
        for text in ("// TODO", "}", "} {", "unsafe { 0 }", "0; loop {}", "ghost { }",
                     "return 0", "/*", "0\n#[unproved]", "0" * MAX_BYTES, "{" * 33):
            with self.subTest(body=text), self.assertRaises(InvalidAnswer):
                validate("headroom", answer(text))

    def test_comments_and_nested_conditions(self):
        validate("headroom", answer("// } ignored\nif used == limit { 0 } else { limit - used }"))

    def test_only_catalog_names_are_valid(self):
        with self.assertRaises(ValueError):
            starter("../headroom")

    def test_attempt_cannot_overwrite_user_work(self):
        path = Path(tempfile.mkdtemp()) / "agent"
        start("headroom", path)
        self.assertEqual({p.name for p in path.iterdir()}, {"instruction.md", "solution.rt"})
        (path / "solution.rt").write_text(GOOD)
        with self.assertRaises(FileExistsError):
            start("headroom", path)
        self.assertEqual((path / "solution.rt").read_text(), GOOD)

    def test_reuse_identical_target_but_reject_changed_proof(self):
        work = Path(tempfile.mkdtemp())
        label = stage(work, "headroom", GOOD)
        self.assertEqual(stage(work, "headroom", GOOD), label)
        self.assertNotEqual(stage(work, "headroom", answer("0")), label)
        proof = work / label[2:].split(":")[0] / "proofs/Lib.antt"
        proof.write_text("changed")
        with self.assertRaises(RuntimeError):
            stage(work, "headroom", GOOD)


class GradingTests(unittest.TestCase):
    @patch.dict("os.environ", {"RATTLE_HOME": str(ROOT)})
    @patch("rattlebench.engine.subprocess.run")
    def test_build_status_and_timeout(self, run):
        work = Path(tempfile.mkdtemp())
        (work / "rattle").mkdir()
        (work / "rattle/MODULE.bazel").touch()
        with patch.dict("os.environ", {"RATTLE_HOME": str(work)}):
            logs = ROOT / "tests/logs"
            proof = (logs / "distance.log").read_text()
            dependency = (logs / "dependency.log").read_text()
            header, location, *_, goal = proof.splitlines(keepends=True)
            for code, output, expected in (
                (0, "Build completed successfully", "verified"),
                (1, proof, "unproved"),
                (1, dependency, "error"),
                (1, "    goal returns\n", "error"),
                (1, location + goal, "error"),
                (1, header + goal, "error"),
                (1, header + location, "error"),
                (1, header + location + "    goal returns, line 6 :", "error"),
                (1, header + location + "    goal returns, line 6 : ⟦", "error"),
                (1, header + location + "    goal returns, line 6 : ⟦b +\n      result ≡ a⟧", "unproved"),
                (1, header + location + "    goal returns, line 6 :\n      -- note", "error"),
                (1, header + location + dependency + goal, "error"),
                (1, proof.replace(": b + result = a", ":\n      ⟦b + result ≡ a⟧"), "unproved"),
                (1, "failed to download module", "error"),
                (1, "syntax error", "error"),
                (37, proof, "error"),
                (-9, proof, "error"),
            ):
                with self.subTest(code=code, output=output):
                    run.return_value = subprocess.CompletedProcess([], code, output)
                    self.assertEqual(verify("headroom", GOOD, work).status, expected)
            run.side_effect = subprocess.TimeoutExpired("bazel", 1, output=proof)
            self.assertEqual(verify("headroom", GOOD, work).status, "error")
            command = run.call_args.args[0]
            self.assertIn("--ignore_all_rc_files", command)
            self.assertIn("build", command)
            self.assertNotIn("--unproved", command)

    @patch("rattlebench.__main__.verify", return_value=Verdict("verified", ""))
    def test_partial_suite_counts_missing_attempts(self, check):
        work = Path(tempfile.mkdtemp())
        path = work / "headroom"
        start("headroom", path)
        (path / "solution.rt").write_text(GOOD)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main(["score", str(work), "--json"]), 1)
        report = json.loads(out.getvalue())
        self.assertEqual(report["total"], len(catalog()))
        self.assertEqual(report["verified"], 1)
        check.assert_called_once()

    def test_cli_invalid_vs_toolchain_error(self):
        work = Path(tempfile.mkdtemp())
        path = work / "solution.rt"
        with patch.dict("os.environ", {"RATTLE_HOME": "", "RATTLEBENCH_WORK": str(work)}):
            for contents, status, code in (
                (b"\xff", "invalid", 1),
                (starter("headroom").encode(), "invalid", 1),
                (GOOD.encode(), "error", 2),
            ):
                path.write_bytes(contents)
                with contextlib.redirect_stdout(io.StringIO()) as out:
                    self.assertEqual(main(["verify", "headroom", str(path), "--json"]), code)
                self.assertEqual(json.loads(out.getvalue())["results"][0]["status"], status)
