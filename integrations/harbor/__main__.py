"""Export portable Harbor tasks. This module only writes local files."""

import argparse
from pathlib import Path
import json
import shutil
import tomllib

from rattlebench.__main__ import prompt
from rattlebench.engine import MARKER, ROOT, SUITES, TEMPLATES, catalog, starter


def write(path: Path, contents: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as out:
        out.write(contents)
    if path.suffix == ".sh":
        path.chmod(0o755)


def configuration(task: str, suite: str) -> str:
    return f'''schema_version = "1.4"
artifacts = ["/app/solution.rt"]

[task]
name = "rattle-stack/{task}"

[metadata]
category = "programming"
suite = "{suite}"

[agent]
timeout_sec = 600.0

[environment]
cpus = 2
memory_mb = 4096
storage_mb = 10240
workdir = "/app"

[verifier]
environment_mode = "separate"
timeout_sec = 1800.0

[verifier.environment]
cpus = 4
memory_mb = 16384
storage_mb = 24576
workdir = "/app"
'''


def export_task(task: str, suite: str, target: Path, image: str) -> None:
    target.mkdir()
    for file in ("LICENSE", "NOTICE"):
        shutil.copyfile(ROOT / file, target / file)
    source = starter(task)
    write(target / "task.toml", configuration(task, suite))
    write(target / "instruction.md", prompt(task))
    write(target / "environment/solution.rt", source)
    write(target / "environment/Dockerfile", f"""FROM {image}
WORKDIR /app
COPY solution.rt /app/solution.rt
""")

    # Harbor keeps the oracle out of both the agent image and the verifier.
    body = (ROOT / "tests/cases" / task / "good.rt").read_text(encoding="utf-8").strip()
    reference = source.replace(MARKER, "    " + body)
    write(target / "solution/solve.sh", f"""#!/usr/bin/env bash
set -euo pipefail
cat > /app/solution.rt <<'RATTLEBENCH_END'
{reference.rstrip()}
RATTLEBENCH_END
""")

    tests = target / "tests"
    write(tests / "Dockerfile", f"""FROM {image}
ENV RATTLE_HOME=/opt/rattle
WORKDIR /app
COPY . /tests/
""")
    write(tests / "test.sh", """#!/usr/bin/env bash
set -euo pipefail
exec python3 -I /tests/grade.py
""")
    write(tests / "task-id", task + "\n")
    write(tests / "tasks/suites.toml", f'{suite} = ["{task}"]\n')
    write(tests / f"tasks/{task}/starter.rt", source)
    write(tests / "rattlebench/__init__.py", "")
    for module in ("engine.py", "diagnostics.py"):
        shutil.copyfile(ROOT / "rattlebench" / module, tests / "rattlebench" / module)
    shutil.copyfile(Path(__file__).with_name("grade.py"), tests / "grade.py")
    for name in ("MODULE.bazel", "BUILD.bazel", "Lib.antt"):
        write(tests / "templates" / name, (TEMPLATES / name).read_text(encoding="utf-8"))


def export(destination: Path, suite: str | None = None, task: str | None = None) -> int:
    names = [task] if task is not None else catalog(suite)
    if not set(names).issubset(catalog(suite)):
        raise ValueError("unknown task or suite")
    image = json.loads((ROOT / ".devcontainer/devcontainer.json").read_text())["image"]
    if "@sha256:" not in image:
        raise ValueError("expected a pinned toolchain image")
    destination.mkdir(parents=True, exist_ok=False)
    for name in names:
        group = next(key for key, ids in SUITES.items() if name in ids)
        export_task(name, group, destination / name, image)
        tomllib.loads((destination / name / "task.toml").read_text())
    return len(names)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="new export directory")
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--task", choices=catalog())
    selection.add_argument("--suite", choices=SUITES)
    args = parser.parse_args()
    try:
        count = export(args.destination, args.suite, args.task)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(f"Exported {count} tasks to {args.destination}")


if __name__ == "__main__":
    main()
