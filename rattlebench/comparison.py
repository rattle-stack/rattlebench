"""Pairwise comparison of two local, self-reported trials."""

import json
from pathlib import Path
import re

from reports.inputs import reject_constant, unique
from reports.scores import check_summary

from .engine import catalog


def read_trial(path: Path) -> tuple[str, str, dict[str, str]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"),
                          object_pairs_hook=unique, parse_constant=reject_constant)
    except (ValueError, RecursionError) as exc:
        raise ValueError(f"{path}: invalid JSON ({exc})") from exc
    if not isinstance(data, dict) or data.get("schema") != "rattlebench/1":
        raise ValueError(f"{path}: expected a RattleBench v1 report")
    for key in ("benchmark_sha256", "compiler_sha256"):
        digest = data.get(key)
        if not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest):
            raise ValueError(f"{path}: missing or invalid {key}")
    results = data.get("results")
    if not isinstance(results, list) or not results:
        raise ValueError(f"{path}: no task results")
    rows = {}
    for row in results:
        if not isinstance(row, dict) or row.get("task") not in catalog():
            raise ValueError(f"{path}: unknown task")
        task = row["task"]
        if task in rows:
            raise ValueError(f"{path}: duplicate result for {task}")
        if row.get("status") not in ("verified", "missing", "invalid", "unproved"):
            raise ValueError(f"{path}: resolve the grading error on {task} before comparing")
        rows[task] = row["status"]

    try:
        check_summary(data, rows, "verified")
    except ValueError as exc:
        raise ValueError(f"{path}: summary does not match task results ({exc})") from exc
    return data["benchmark_sha256"], data["compiler_sha256"], rows


def compare(left: Path, right: Path) -> dict:
    suite_a, tool_a, a = read_trial(left)
    suite_b, tool_b, b = read_trial(right)
    if suite_a != suite_b:
        raise ValueError("benchmark fingerprints differ")
    if tool_a != tool_b:
        raise ValueError("compiler fingerprints differ")
    if a.keys() != b.keys():
        raise ValueError("the two runs cover different tasks")

    groups = {"both": [], "left_only": [], "right_only": [], "neither": []}
    for task in sorted(a):
        passed_a, passed_b = a[task] == "verified", b[task] == "verified"
        if passed_a and passed_b:
            groups["both"].append(task)
        elif passed_a:
            groups["left_only"].append(task)
        elif passed_b:
            groups["right_only"].append(task)
        else:
            groups["neither"].append(task)
    return {
        "total": len(a),
        "left": {"file": left.name, "verified": len(groups["both"]) + len(groups["left_only"])},
        "right": {"file": right.name, "verified": len(groups["both"]) + len(groups["right_only"])},
        "tasks": groups,
    }


def display(report: dict) -> None:
    for side in ("left", "right"):
        row = report[side]
        print(f"{side.title():6} {row['file']}  {row['verified']}/{report['total']} verified")
    for name, tasks in report["tasks"].items():
        print(f"{name.replace('_', ' ').title():12} {', '.join(tasks) or '—'}")
