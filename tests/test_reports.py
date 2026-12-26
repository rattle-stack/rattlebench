"""Synthetic release data and existing score formats. No compiler, model or credentials."""
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from reports.__main__ import main
from reports.coverage import coverage
from reports.roster import preflight
from tracks.contracts.__main__ import prepare, score
from tracks.contracts.cases import CASES, PAIRS

EXAMPLES = Path(__file__).resolve().parents[1] / "reports/examples"


def example(name):
    return json.loads((EXAMPLES / name).read_bytes())


class Records(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())

    def write(self, data, name=None):
        path = self.root / (name or f"record-{len(list(self.root.iterdir()))}.json")
        with path.open("x", encoding="utf-8") as out:
            out.write(data if isinstance(data, str) else json.dumps(data))
        return path

    def invoke(self, *arguments):
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(list(map(str, arguments)))
        return code, out.getvalue()


class RosterTests(Records):
    def setUp(self):
        super().setUp()
        self.manifest = EXAMPLES / "roster.json"
        self.good = EXAMPLES / "checked.json"
        self.bad = EXAMPLES / "observed.json"

    def test_duplicate_versions_block_scores_even_when_an_expected_version_exists(self):
        report = preflight(self.manifest, self.bad)
        self.assertFalse(report["complete"])
        self.assertEqual((report["planned_tasks"], report["observed_rows"]), (2, 3))
        self.assertEqual({item["kind"] for item in report["issues"]}, {
            "duplicate_task", "conflicting_outcomes", "version_mismatch", "missing_configuration",
            "unscored_task", "unscored_outcome",
        })
        self.assertNotIn("scores", report)
        code, text = self.invoke("roster", self.manifest, self.bad)
        self.assertEqual(code, 1)
        self.assertIn("windows", text)
        self.assertNotIn("%", text)

    def test_valid_roster_has_one_denominator_per_configuration(self):
        report = preflight(self.manifest, self.good)
        self.assertTrue(report["complete"])
        self.assertEqual(report["scores"], dict.fromkeys(
            ["north", "south"], {"passed": 1, "total": 2, "percent": 50.0}))
        self.assertEqual(report["record"], "original")
        self.assertEqual(report["manifest_sha256"], sha256(self.manifest.read_bytes()).hexdigest())

    def test_many_kinds_of_drift_are_reported_at_once(self):
        data = example("checked.json")
        data["revision"] = "changed"
        data["rows"][0]["slug"] = "unknown"
        data["rows"][1]["outcomes"] = {"unexpected": True}
        data["rows"].append(data["rows"][1])
        report = preflight(self.manifest, self.write(data))
        self.assertEqual({item["kind"] for item in report["issues"]}, {
            "missing_task", "extra_task", "duplicate_task", "extra_configuration",
            "missing_configuration", "revision_mismatch",
        })
        self.assertNotIn("scores", report)

    def test_empty_observations_cannot_make_an_empty_roster_pass(self):
        data = example("checked.json") | {"rows": []}
        report = preflight(self.manifest, self.write(data))
        self.assertEqual([i["slug"] for i in report["issues"]], ["frame", "windows"])
        self.assertNotIn("scores", report)

    def test_regrade_is_labeled_and_never_overwrites_or_chooses_a_duplicate(self):
        original = self.good.read_bytes()
        changed = example("checked.json")
        changed["rows"][0]["outcomes"]["north"] = True
        record = self.write(changed)
        before = record.read_bytes()
        code, text = self.invoke("roster", self.manifest, record, "--regrade-of", self.good, "--json")
        report = json.loads(text)
        self.assertEqual((code, report["record"]), (0, "retrospective_regrade"))
        self.assertEqual(report["changed_outcomes"], [
            {"slug": "windows", "version": "2", "configuration": "north",
             "before": False, "after": True}])
        self.assertEqual(report["original_sha256"], sha256(original).hexdigest())
        self.assertEqual(report["record_sha256"], sha256(before).hexdigest())
        self.assertEqual((self.good.read_bytes(), record.read_bytes()), (original, before))
        ambiguous = preflight(self.manifest, record, self.bad)
        self.assertNotIn("windows", {r["slug"] for r in ambiguous["changed_outcomes"]})
        self.assertEqual(ambiguous["uncompared_tasks"], ["windows"])
        with self.assertRaisesRegex(ValueError, "separate"):
            preflight(self.manifest, record, record)
        with self.assertRaisesRegex(ValueError, "revisions"):
            preflight(self.manifest, record, self.write(changed | {"revision": "elsewhere"}))

    def test_manifest_rejects_empty_or_duplicated_names(self):
        manifest = example("roster.json")
        for patch_data in ({"tasks": []}, {"tasks": manifest["tasks"] * 2},
                           {"configurations": []}, {"configurations": ["north", "north"]}):
            with self.subTest(patch_data=patch_data), self.assertRaises(ValueError):
                preflight(self.write(manifest | patch_data), self.good)

    def test_unknown_json_cannot_be_silently_coerced(self):
        for value in (0, 1, "true", {}, []):
            data = example("checked.json")
            data["rows"][0]["outcomes"]["north"] = value
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "true, false or null"):
                preflight(self.manifest, self.write(data))
        for invalid in ('{"x":{"a":1,"a":2}}', '{"abc":NaN}', '{"abc":Infinity}', "[]", "{"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                preflight(self.manifest, self.write(invalid))


class CoverageTests(Records):
    def setUp(self):
        super().setUp()
        self.study = example("repeats.json")
        self.first = example("north-1.json")
        self.second = example("north-2.json")

    def run_study(self, plan, reports):
        # Score paths are relative to the study, never the process working directory.
        self.root = Path(tempfile.mkdtemp())
        for name, data in reports.items():
            self.write(data, name)
        return coverage(self.write(plan, "study.json"))

    def test_same_requested_name_different_providers_keep_independent_denominators(self):
        report = coverage(EXAMPLES / "study.json")
        self.assertFalse(report["complete"])
        north, south, east = report["configurations"]
        self.assertEqual(north["requested_model"], south["requested_model"])
        self.assertNotEqual(north["provider"], south["provider"])
        self.assertIsNone(north["served_model"])
        self.assertEqual(south["served_model"], "example-2")
        self.assertEqual(east["runs"], [])
        self.assertEqual(east["families"]["basics"]["missing"], 4)
        self.assertEqual(south["families"]["basics"], {
            "total": 4, "completed": 0, "passed": 0, "failed": 0, "missing": 1,
            "grader_error": 1, "interrupted": 2, "unavailable": 0, "infrastructure_error": 0,
        })
        self.assertEqual(south["families"]["buffers"]["failed"], 1)
        self.assertNotIn("metrics", north["families"]["basics"])
        self.assertNotIn("percent", json.dumps(report))
        code, text = self.invoke("coverage", EXAMPLES / "study.json")
        self.assertEqual(code, 1)
        self.assertIn("served unknown", text)
        self.assertIn("0/4 completed", text)

    def test_complete_rounds_follow_their_explicit_number(self):
        self.study["runs"].reverse()
        self.second["results"][0]["status"] = "verified"
        self.second["verified"] += 1
        report = self.run_study(self.study, {"north-1.json": self.first, "north-2.json": self.second})
        self.assertTrue(report["complete"])
        config = report["configurations"][0]
        self.assertEqual([r["round"] for r in config["runs"]], [1, 2])
        measures = config["families"]["basics"]["metrics"]
        self.assertEqual(measures["successes_by_task"], {"headroom": 2, "distance": 1})
        self.assertEqual(measures["first_round"]["passed"], 1)
        self.assertEqual(measures["pass@1"], {"passed": 3, "total": 4, "percent": 75.0})
        self.assertEqual(measures["pass@2"]["passed"], 2)
        self.assertEqual(measures["pass^2"]["passed"], 1)

    def test_split_successes_are_not_consistent_successes(self):
        code, text = self.invoke("coverage", EXAMPLES / "repeats.json", "--json")
        self.assertEqual(code, 0)
        report = json.loads(text)
        self.assertEqual(report["warnings"], [])
        scores = report["configurations"][0]["families"]["basics"]["metrics"]
        self.assertEqual(scores["pass@2"]["passed"], 2)
        self.assertEqual(scores["pass^2"]["passed"], 0)

    def test_copied_scores_warn_without_changing_repeat_metrics(self):
        study = self.root / "study.json"
        study.write_bytes((EXAMPLES / "repeats.json").read_bytes())
        first = self.root / "north-1.json"
        second = self.root / "north-2.json"
        raw = (EXAMPLES / "north-1.json").read_bytes()
        first.write_bytes(raw)
        # Different bytes, identical parsed scores: the control has no repeated hash.
        second.write_bytes(raw + b"\n")
        control = coverage(study)
        second.write_bytes(raw)
        self.assertFalse(os.path.samefile(first, second))
        report = coverage(study)
        fingerprint = sha256(raw).hexdigest()
        warning = report["warnings"][0]
        self.assertEqual(len(report["warnings"]), 1)
        self.assertEqual(warning["kind"], "repeated_score_sha256")
        self.assertEqual(warning["score_sha256"], fingerprint)
        self.assertEqual(warning["occurrences"], [
            {"configuration": "north", "round": 1},
            {"configuration": "north", "round": 2},
        ])
        self.assertIn("review", warning["message"])
        self.assertEqual(control["warnings"], [])
        self.assertTrue(report["complete"])
        expected = control["configurations"][0]
        observed = report["configurations"][0]
        self.assertEqual(observed["families"], expected["families"])
        self.assertEqual(observed["unreported_rounds"], 0)
        self.assertEqual([row["round"] for row in observed["runs"]], [1, 2])
        self.assertEqual([row["outcomes"] for row in observed["runs"]],
                         [row["outcomes"] for row in expected["runs"]])
        self.assertEqual([row["score_sha256"] for row in observed["runs"]], [fingerprint] * 2)
        code, output = self.invoke("coverage", study)
        self.assertEqual(code, 0)
        for fragment in ("Warning", fingerprint, "north round 1", "north round 2", "review"):
            self.assertIn(fragment, output)
        code, output = self.invoke("coverage", study, "--json")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(output), report)
        self.assertEqual((first.read_bytes(), second.read_bytes()), (raw, raw))

    def test_repeated_hashes_group_across_configurations_and_ignore_unscored_rounds(self):
        self.study["configurations"].append(self.study["configurations"][0] | {"id": "south"})
        self.study["runs"].extend([
            {"configuration": "south", "round": 1, "file": "south-1.json", "budget": self.study["budget"]},
            {"configuration": "south", "round": 2, "status": "unavailable"},
        ])
        self.study["runs"].reverse()
        report = self.run_study(self.study, {
            "north-1.json": self.first, "north-2.json": self.first, "south-1.json": self.first,
        })
        self.assertFalse(report["complete"])
        self.assertEqual(len(report["warnings"]), 1)
        self.assertEqual(report["warnings"][0]["occurrences"], [
            {"configuration": "north", "round": 1},
            {"configuration": "north", "round": 2},
            {"configuration": "south", "round": 1},
        ])
        for config in report["configurations"]:
            self.assertNotIn("metrics", config["families"]["basics"])
        code, output = self.invoke("coverage", self.root / "study.json", "--json")
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(output), report)

    def test_omitted_tasks_rounds_and_entire_configurations_are_retained(self):
        study = example("study.json")
        study["runs"] = study["runs"][:1]
        self.first["results"].pop()
        self.first.update(total=2, verified=1)
        report = self.run_study(study, {"north-1.json": self.first})
        self.assertFalse(report["complete"])
        north, south, _ = report["configurations"]
        self.assertEqual(north["families"]["buffers"]["missing"], 2)
        self.assertEqual(south["unreported_rounds"], 2)
        self.assertEqual(south["families"]["basics"]["missing"], 4)
        self.assertEqual(south["families"]["basics"]["failed"], 0)

    def test_infrastructure_and_unavailable_are_not_wrong_answers(self):
        self.study["runs"] = [{"configuration": "north", "round": i, "status": status}
                              for i, status in enumerate(("infrastructure_error", "unavailable"), 1)]
        report = self.run_study(self.study, {})
        row = report["configurations"][0]["families"]["basics"]
        self.assertEqual((row["completed"], row["failed"], row["infrastructure_error"],
                          row["unavailable"], row["total"]), (0, 0, 2, 2, 4))

    def test_frozen_plan_blocks_dropped_setups_and_changed_budgets(self):
        plan, study = EXAMPLES / "plan.json", EXAMPLES / "study.json"
        report = coverage(study, plan)
        self.assertEqual(report["plan_sha256"], sha256(plan.read_bytes()).hexdigest())
        self.assertEqual(report["configurations"][1]["served_model"], "example-2")
        self.assertIsNone(coverage(study)["plan_sha256"])
        with self.assertRaisesRegex(ValueError, "empty runs"):
            coverage(study, study)
        for change in ("dropped", "provider", "tools", "budget", "rounds", "known_model"):
            altered = example("plan.json")
            if change == "dropped":
                altered["configurations"].pop()
            elif change in ("provider", "tools"):
                altered["configurations"][0][change] = "different"
            elif change == "budget":
                altered["budget"]["seconds"] += 1
            elif change == "rounds":
                altered["rounds"] += 1
            else:
                altered["configurations"][1]["served_model"] = "previously-known"
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "differs from the frozen plan"):
                coverage(study, self.write(altered))

    def test_optional_token_and_turn_budgets_must_match_each_run(self):
        for budget in [self.study["budget"], *(r["budget"] for r in self.study["runs"])]:
            budget.update(tokens=5000, turns=9)
        scores = {"north-1.json": self.first, "north-2.json": self.second}
        self.assertTrue(self.run_study(self.study, scores)["complete"])
        for key, value in (("tokens", 5001), ("turns", 0), ("turns", 4.5)):
            self.study["runs"][1]["budget"] = self.study["budget"] | {key: value}
            with self.subTest(key=key, value=value), self.assertRaisesRegex(ValueError, "budget"):
                self.run_study(self.study, scores)

    def test_score_diagnostics_are_not_in_the_summary(self):
        self.first["results"][0]["diagnostic"] = "synthetic-private-note"
        report = self.run_study(self.study, {"north-1.json": self.first, "north-2.json": self.second})
        self.assertNotIn("synthetic-private-note", json.dumps(report))
        original = (self.root / "north-1.json").read_bytes()
        self.assertEqual(report["configurations"][0]["runs"][0]["score_sha256"],
                         sha256(original).hexdigest())

    def test_unavailable_compiler_only_accounts_for_ungraded_tasks(self):
        self.first["compiler_sha256"] = None
        self.first["verified"] = 0
        for row, status in zip(self.first["results"], ("error", "missing", "error")):
            row["status"] = status
        score_files = {"north-1.json": self.first, "north-2.json": self.second}
        report = self.run_study(self.study, score_files)
        self.assertFalse(report["complete"])
        self.assertIsNone(report["configurations"][0]["runs"][0]["compiler_sha256"])
        self.first["results"][0]["status"] = "unproved"
        with self.assertRaisesRegex(ValueError, "compiler fingerprints"):
            self.run_study(self.study, score_files)

    def test_invalid_reports_and_incompatible_revisions_stop_before_metrics(self):
        for changed in ({"schema": "unknown"}, {"benchmark_sha256": "f" * 64},
                        {"compiler_sha256": None}, {"compiler_sha256": "a" * 64}, {"verified": 3},
                        {"total": True}, {"suites": {}}, {"results": []},
                        {"results": [{"task": "unknown", "status": "verified"}]},
                        {"results": [{"task": "headroom", "status": "true"}]},
                        {"results": [self.first["results"][0]] * 2}):
            with self.subTest(changed=changed), self.assertRaises(ValueError), \
                    patch("reports.coverage.metrics", side_effect=AssertionError):
                self.run_study(self.study, {"north-1.json": self.first, "north-2.json": self.second | changed})

    def test_invalid_budgets_and_ambiguous_run_metadata_are_rejected(self):
        for changed in ({"seconds": 99}, {"feedback": True}, {"attempts": 2}, {"attempts": True}):
            study = example("repeats.json")
            study["runs"][0]["budget"].update(changed)
            with self.subTest(changed=changed), self.assertRaisesRegex(ValueError, "budget"):
                self.run_study(study, {})
        for changed in ({"round": 1}, {"round": 3}, {"round": True}, {"configuration": "omitted"},
                        {"file": "../north-2.json"}, {"file": "north-1.json"}):
            study = example("repeats.json")
            study["runs"][1].update(changed)
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                self.run_study(study, {"north-1.json": self.first})

    def test_bad_plan_has_user_facing_error_without_partial_output(self):
        for changed in ({"configurations": self.study["configurations"] * 2}, {"tasks": []},
                        {"tasks": ["headroom", "headroom"]}, {"rounds": False}, {"track": []}):
            path = self.write(self.study | changed)
            with self.subTest(changed=changed), redirect_stdout(io.StringIO()) as out, \
                    redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as stop:
                main(["coverage", str(path), "--json"])
            self.assertEqual(stop.exception.code, 2)
            self.assertEqual(out.getvalue(), "")

    def test_hardlinks_and_symlinks_cannot_duplicate_a_trial(self):
        source = self.write(self.first, "north-1.json")
        os.link(source, self.root / "north-2.json")
        with self.assertRaisesRegex(ValueError, "reused"):
            coverage(self.write(self.study))
        (self.root / "alias.json").symlink_to(source)
        self.study["runs"][1]["file"] = "alias.json"
        with self.assertRaisesRegex(ValueError, "regular JSON"):
            coverage(self.write(self.study))

    def test_native_contract_scores_require_both_siblings_in_one_round(self):
        # Build real score documents with opposite correct halves, using only public data.
        folder = self.root / "review"
        prepare(folder)
        with patch("tracks.contracts.__main__.read_answer", return_value={"decision": "reuse"}):
            first = score(folder)

        def block(path):
            case = CASES[path.parent.name]
            if case.decision == "reuse":
                return {"decision": "input_gap", "x": 0, "y": 0}
            return {"decision": case.decision, **dict(zip(("x", "y", "result"), case.pair.witness))}

        with patch("tracks.contracts.__main__.read_answer", side_effect=block):
            second = score(folder)
        self.assertEqual([first["cases_passed"], second["cases_passed"]], [len(PAIRS)] * 2)
        study = {key: value for key, value in self.study.items() if key not in {"compiler_sha256", "tasks"}}
        study.update(track="contract-review", benchmark_sha256=first["benchmark_sha256"])
        report = self.run_study(study, {"north-1.json": first, "north-2.json": second})
        family = report["configurations"][0]["families"]["contract-review"]
        self.assertEqual(family["completed"], 2 * len(PAIRS))
        self.assertEqual(family["metrics"]["pass@2"]["passed"], 0)
        for changed in ({"assignment_check": "unbound"}, {"pairs_total": 0}, {"pairs": {}},
                        {"outcomes": {}}, {"pairs": dict.fromkeys(second["pairs"], True)}):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                self.run_study(study, {"north-1.json": first, "north-2.json": second | changed})
