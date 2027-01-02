"""Reduce existing grader reports to one outcome per planned task or whole pair."""
from collections import Counter

from rattlebench.engine import SUITES
from tracks.contracts.cases import PAIRS

from .inputs import require

IMPLEMENTATION = {
    "verified": "passed", "unproved": "failed", "invalid": "failed",
    "missing": "missing", "error": "grader_error",
}
REVIEW = {"correct", "invalid", "missing", "false_clearance", "unnecessary_block", "wrong_gap_or_witness"}
SUITE = {task: suite for suite, tasks in SUITES.items() for task in tasks}


def _check_counts(data, **expected):
    for key, count in expected.items():
        require(type(data.get(key)) is int and data[key] == count, f"score summary mismatch for {key}")


def implementation(data, planned, compiler):
    rows = data.get("results")
    require(isinstance(rows, list) and rows, "expected implementation results")
    scores = {}
    for row in rows:
        require(isinstance(row, dict) and isinstance(row.get("task"), str), "invalid result row")
        task, status = row["task"], row.get("status")
        require(task in planned, f"unplanned task {task}")
        require(task not in scores, f"duplicate result for {task}")
        require(isinstance(status, str) and status in IMPLEMENTATION, f"unknown status for {task}")
        scores[task] = IMPLEMENTATION[status]
    # A failed toolchain setup may leave the compiler unspecified. No verdict can rely on it.
    if data.get("compiler_sha256") is not None or any(v in ("passed", "failed") for v in scores.values()):
        require(data.get("compiler_sha256") == compiler, "compiler fingerprints differ")
    check_summary(data, scores, "passed")
    return {task: scores.get(task, "missing") for task in planned}


def check_summary(data, scores, success):
    _check_counts(data, total=len(scores), verified=list(scores.values()).count(success))
    if "suites" in data:
        suites = data["suites"]
        require(isinstance(suites, dict) and suites.keys() == {SUITE[t] for t in scores},
                "score suite inventory mismatch")
        for suite, summary in suites.items():
            values = [v for t, v in scores.items() if SUITE[t] == suite]
            require(isinstance(summary, dict), "invalid suite summary")
            _check_counts(summary, total=len(values), verified=values.count(success))


def review(data):
    require(data.get("assignment_check") == "matched", "expected a manifest-bound review")
    results, claims = data.get("outcomes"), data.get("pairs")
    cases = {case for p in PAIRS for case in (p.good_id, p.bad_id)}
    require(isinstance(results, dict) and results.keys() == cases, "review case inventory mismatch")
    require(isinstance(claims, dict) and claims.keys() == {p.name for p in PAIRS},
            "review pair inventory mismatch")
    require(all(isinstance(v, str) and v in REVIEW for v in results.values()), "unknown review status")
    scores = {}
    for pair in PAIRS:
        both = results[pair.good_id], results[pair.bad_id]
        passed = both == ("correct", "correct")
        require(claims[pair.name] is passed, f"inconsistent pair verdict for {pair.name}")
        scores[pair.name] = "missing" if "missing" in both else ("passed" if passed else "failed")
    counts = Counter(results.values())
    _check_counts(data, pairs_total=len(PAIRS), pairs_passed=sum(claims.values()),
                  cases_total=len(cases), cases_passed=counts["correct"],
                  missing=counts["missing"], invalid=counts["invalid"],
                  valid_decisions=len(cases) - counts["missing"] - counts["invalid"],
                  false_clearances=counts["false_clearance"], unnecessary_blocks=counts["unnecessary_block"])
    return scores
