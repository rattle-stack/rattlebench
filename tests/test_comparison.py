import json
from pathlib import Path
import tempfile
import unittest

from rattlebench.comparison import compare


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        folder = Path(tempfile.mkdtemp())
        self.left = folder / "A.json"
        self.right = folder / "B.json"
        self.base = {
            "schema": "rattlebench/1", "total": 4, "verified": 2,
            "benchmark_sha256": "0" * 64, "compiler_sha256": "1" * 64,
            "results": [
                {"task": "headroom", "status": "verified"},
                {"task": "distance", "status": "verified"},
                {"task": "median", "status": "missing"},
                {"task": "clamp", "status": "unproved"},
            ],
        }
        self.left.write_text(json.dumps(self.base))

    def test_equal_scores_can_hide_different_strengths(self):
        self.base["results"][0]["status"] = "invalid"
        self.base["results"][2]["status"] = "verified"
        self.base["results"].reverse()
        self.right.write_text(json.dumps(self.base))
        report = compare(self.left, self.right)
        self.assertEqual(report["tasks"], {
            "both": ["distance"], "left_only": ["headroom"],
            "right_only": ["median"], "neither": ["clamp"],
        })
        self.assertEqual(report["left"]["verified"], report["right"]["verified"])

    def test_suite_counts_must_match_even_when_the_total_is_right(self):
        self.base["results"][2]["task"] = "advance"
        self.left.write_text(json.dumps(self.base))
        suites = {"basics": {"total": 3, "verified": 1}, "buffers": {"total": 1, "verified": 1}}
        self.right.write_text(json.dumps(self.base | {"suites": suites}))
        with self.assertRaisesRegex(ValueError, "summary"):
            compare(self.left, self.right)

        suites["basics"]["verified"], suites["buffers"]["verified"] = 2, 0
        self.right.write_text(json.dumps(self.base | {"suites": suites}))
        self.assertEqual(compare(self.left, self.right)["right"]["verified"], 2)

    def test_reject_mismatched_or_incomplete_metadata(self):
        for change in ({"benchmark_sha256": "f" * 64}, {"compiler_sha256": "a" * 64},
                       {"compiler_sha256": None}, {"schema": "v0"}, {"verified": 4},
                       {"total": 1}, {"results": []}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.right.write_text(json.dumps(self.base | change))
                compare(self.left, self.right)

    def test_reject_boolean_counts_and_duplicate_json_keys(self):
        valid = self.base | {"total": 1, "verified": 1, "results": self.base["results"][:1]}
        self.left.write_text(json.dumps(valid), encoding="utf-8")
        for report, message in (
            (json.dumps(valid | {"verified": True}), "summary does not match"),
            (json.dumps(valid | {"total": 1.0}), "summary does not match"),
            (json.dumps(valid | {"suites": {"basics": {"total": 2, "verified": 1}}}), "summary does not match"),
            (json.dumps(valid | {"suites": {"basics": {"total": 1, "verified": True}}}), "summary does not match"),
            ('{"total": 2, ' + json.dumps(valid)[1:], "duplicate JSON key"),
        ):
            with self.subTest(report=report), self.assertRaisesRegex(ValueError, message):
                self.right.write_text(report, encoding="utf-8")
                compare(self.left, self.right)

    def test_reject_incompatible_rows(self):
        for change in ({"task": "headroom"}, {"task": "advance"}, {"status": "error"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                rows = self.base["results"].copy()
                rows[3] = rows[3] | change
                self.right.write_text(json.dumps(self.base | {"results": rows}))
                compare(self.left, self.right)
