"""Extract a small, conservative summary from Rattle's human-readable output."""

import re


# A diagnostic starts with the function and its source location. Only indented
# lines and numbered source excerpts belong to it, never the next Bazel error.
PROOF = re.compile(
    r"^error: `[^`\n]+` has goals that its tactic doesn't prove\n"
    r"[ \t]+--> .+:[0-9]+:[0-9]+\n"
    r"(?:(?:[ \t]|[0-9]+ \|).*\n?)*",
    re.MULTILINE,
)
GOAL = re.compile(
    r"^[ \t]+goal ([^\s,]+), line ([0-9]+)[ \t]*:[ \t]*(?:\n[ \t]+(?=⟦))?(\S.*)$",
    re.MULTILINE,
)
ARGUMENT = re.compile(r"`known\.args\.([a-z][a-z0-9_]*)` = `([0-9]+)`")


def open_goals(log: str) -> list[dict]:
    """Preserve printed argument values. They may be partial, not actual test inputs."""
    return [goal for block in PROOF.finditer(log) for goal in _goals_in(block[0])]


def _goals_in(log: str) -> list[dict]:
    matches = list(GOAL.finditer(log))
    goals = []
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(log)
        # A wrapped statement can end on a later line, but not in another goal.
        if match[3].startswith("⟦") and "⟧" not in log[match.start(3):end]:
            continue
        facts = log[match.end():end]
        values = {}
        for line in facts.splitlines():
            if "hypotheses hold" in line or "goal fails" in line:
                values.update(ARGUMENT.findall(line))
        goals.append({
            "name": match[1],
            "line": int(match[2]),
            "statement": match[3].split(" where ", 1)[0].strip(),
            "reported_arguments": values,
        })
    return goals
