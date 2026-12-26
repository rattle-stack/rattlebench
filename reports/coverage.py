"""Account for every planned task and round before computing repeat metrics."""
from collections import Counter
from pathlib import Path
import re

from tracks.contracts.cases import PAIRS
from tracks.contracts.repeats import metrics

from .inputs import digest, fields, label, names, read, require
from .scores import SUITE, implementation, review

SCHEMAS = {"implementation": "rattlebench/1", "contract-review": "rattlebench-contract-review/1"}
NO_SCORE = ("unavailable", "interrupted", "infrastructure_error")
OUTCOMES = ("passed", "failed", "missing", "grader_error", *NO_SCORE)
IDENTITY = {"id", "provider", "client", "requested_model", "served_model", "tools", "effort"}


def _budget(value):
    required = {"attempts", "seconds", "feedback"}
    require(isinstance(value, dict) and required <= value.keys() <= required | {"tokens", "turns"},
            "budget needs attempts, seconds, feedback and optionally tokens and turns")
    for key in sorted(value.keys() - {"feedback"}):
        require(type(value[key]) is int and value[key] > 0, f"expected a positive {key} budget")
    require(type(value["feedback"]) is bool, "budget feedback must be a boolean")
    return value


def _validate(plan):
    track = plan.get("track")
    require(isinstance(track, str) and track in SCHEMAS, "unknown score track")
    required = {"schema", "track", "benchmark_sha256", "rounds", "budget", "configurations", "runs"}
    if track == "implementation":
        required.update(("tasks", "compiler_sha256"))
    fields(plan, required, "study")
    digest(plan["benchmark_sha256"], "benchmark_sha256")
    require(type(plan["rounds"]) is int and plan["rounds"] > 0, "expected positive rounds")
    _budget(plan["budget"])
    configs = plan["configurations"]
    require(isinstance(configs, list) and configs, "expected at least one configuration")
    for config in configs:
        fields(config, IDENTITY, "configuration")
        for key in sorted(IDENTITY):
            if key == "served_model" and config[key] is None:
                continue
            label(config[key], key)
    names([c["id"] for c in configs], "configuration ID")
    require(isinstance(plan["runs"], list), "expected a runs list")
    if track == "contract-review":
        return {"contract-review": [pair.name for pair in PAIRS]}
    digest(plan["compiler_sha256"], "compiler_sha256")
    names(plan["tasks"], "task")
    families = {}
    for task in plan["tasks"]:
        require(task in SUITE, f"unknown implementation task {task}")
        families.setdefault(SUITE[task], []).append(task)
    return families


def _check_plan(plan, frozen):
    """A previously unknown served model may be recorded when the run finishes."""
    expected, fingerprint = read(frozen, "rattlebench-study/1")
    _validate(expected)
    require(not expected["runs"], "a frozen plan must have an empty runs list")
    actual = plan | {"runs": [], "configurations": [dict(c) for c in plan["configurations"]]}
    for before, after in zip(expected["configurations"], actual["configurations"]):
        if before["served_model"] is None:
            after["served_model"] = None
    require(expected == actual, "study differs from the frozen plan")
    return fingerprint


def _collect(plan, directory, tasks):
    runs = {config["id"]: {} for config in plan["configurations"]}
    files = set()
    for row in plan["runs"]:
        require(isinstance(row, dict), "expected an object for each run")
        fields(row, {"configuration", "round"} | ({"file", "budget"} if "file" in row else {"status"}),
               "run")
        key, index = label(row["configuration"], "configuration"), row["round"]
        require(key in runs, f"unplanned configuration {key}")
        require(type(index) is int and 1 <= index <= plan["rounds"], "round outside plan")
        require(index not in runs[key], f"duplicate round {index} for {key}")
        if "status" in row:
            status = row["status"]
            require(status in NO_SCORE, "expected an unavailable, interrupted or infrastructure_error run")
            runs[key][index] = {"round": index, "status": status, "outcomes": dict.fromkeys(tasks, status)}
            continue

        require(_budget(row["budget"]) == plan["budget"], f"{key} round {index}: budgets differ")
        name = label(row["file"], "score filename")
        require(re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*\.json", name),
                "score must be an adjacent JSON filename")
        path = directory / name
        data, fingerprint = read(path, SCHEMAS[plan["track"]])
        stat = path.stat()
        identity = stat.st_dev, stat.st_ino
        require(identity not in files, f"score file reused: {name}")
        files.add(identity)
        require(data.get("benchmark_sha256") == plan["benchmark_sha256"],
                f"{name}: benchmark revisions differ")
        if plan["track"] == "implementation":
            outcomes = implementation(data, tasks, plan["compiler_sha256"])
        else:
            outcomes = review(data)
        runs[key][index] = {"round": index, "status": "reported",
                            "score_sha256": fingerprint, "outcomes": outcomes}
        if plan["track"] == "implementation":
            runs[key][index]["compiler_sha256"] = data.get("compiler_sha256")
    return runs


def _summary(rows, tasks, rounds):
    counts = Counter(row["outcomes"][task] for row in rows for task in tasks)
    counts["missing"] += (rounds - len(rows)) * len(tasks)
    return {"total": len(tasks) * rounds, "completed": counts["passed"] + counts["failed"],
            **{outcome: counts[outcome] for outcome in OUTCOMES}}


def _repeated_score_warnings(configurations):
    by_hash = {}
    for config in configurations:
        for row in config["runs"]:
            if "score_sha256" in row:
                by_hash.setdefault(row["score_sha256"], []).append(
                    {"configuration": config["id"], "round": row["round"]})
    return [
        {"kind": "repeated_score_sha256", "score_sha256": fingerprint, "occurrences": occurrences,
         "message": "Identical bytes can be legitimate repeats; review trial independence manually."}
        for fingerprint, occurrences in by_hash.items() if len(occurrences) > 1
    ]


def coverage(path: Path, frozen: Path | None = None) -> dict:
    plan, fingerprint = read(path, "rattlebench-study/1")
    families = _validate(plan)
    planned_hash = _check_plan(plan, frozen) if frozen is not None else None
    tasks = [task for names in families.values() for task in names]
    runs = _collect(plan, path.parent, tasks)
    report = {
        "schema": "rattlebench-coverage/1", "study_sha256": fingerprint, "plan_sha256": planned_hash,
        "track": plan["track"], "benchmark_sha256": plan["benchmark_sha256"],
        "budget": plan["budget"], "rounds": plan["rounds"], "configurations": [],
        "scope": "Self-reported configuration and budget. Trial independence is not authenticated.",
    }
    if plan["track"] == "implementation":
        report["compiler_sha256"] = plan["compiler_sha256"]
    complete = True
    for config in plan["configurations"]:
        by_round = runs[config["id"]]
        rows = [by_round[i] for i in sorted(by_round)]
        summaries = {family: _summary(rows, names, plan["rounds"]) for family, names in families.items()}
        complete &= all(s["completed"] == s["total"] for s in summaries.values())
        report["configurations"].append({
            **config, "runs": rows, "unreported_rounds": plan["rounds"] - len(rows),
            "families": summaries,
        })
    report["complete"] = complete
    report["warnings"] = _repeated_score_warnings(report["configurations"])
    # One gap blocks all percentages. Never drop a missing round or mix sibling cases across rounds.
    if complete:
        for config in report["configurations"]:
            for family, names in families.items():
                scores = metrics([{task: row["outcomes"][task] == "passed" for task in names}
                                  for row in config["runs"]])
                if plan["track"] == "implementation":
                    scores["tasks"] = scores.pop("pairs")
                    scores["successes_by_task"] = scores.pop("successes_by_pair")
                config["families"][family]["metrics"] = scores
    return report
