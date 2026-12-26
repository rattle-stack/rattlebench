# Running a comparable trial

RattleBench currently evaluates the combination of an agent, its instructions and a fixed automatic prover. A verified implementation satisfies the written contracts under the toolchain's assumptions. It says nothing about requirements the contracts omit.

## Before a run

1. Record the commit with `git rev-parse HEAD`. Use one pinned toolchain and a consistent host class for all runs.
2. Pick an agent and record its displayed model, client version, effort setting and date. Mark unknown values explicitly.
3. Decide in advance how many attempts each task gets, how long each attempt may take and whether the agent sees compiler diagnostics. Give every participant the same rules.
4. Use a separate trusted grader checkout. Start each task with an empty agent workspace. Do not grant the agent access to this repository or the public reference answers.

## Two useful comparisons

**Single attempt.** Give the agent the two generated files. Grade its first completed answer without returning feedback. Count a timeout as a missing answer. Do not silently replace an unsuccessful trial with a retry.

**Repair with feedback.** Return the grader's diagnostic after each reviewed attempt. Set a fixed round limit. Record the first successful round or the final failure. Keep this comparison separate from single attempts.

The following commands prepare a full workspace away from the grader. Choose a fresh path for each agent and trial.

```sh
python3 -m rattlebench prepare ../trial-01
```

Give the agent one task folder at a time. After reviewing all 25 answers, run:

```sh
python3 -m rattlebench score ../trial-01 --json
```

The report goes to standard output. Capture it in a new file if you want to keep it. Review diagnostics for local paths before sharing.

## Reporting

Freeze the list of task versions, expected configurations and trial budget before collecting results. Use the [local reporting checks](results.md) to find duplicate versions, absent rounds and ungraded trials. Keep the original report and label any retrospective regrade separately.

Report the number verified out of 25 (or five for a named suite) and the per-task statuses. Include all attempts and mark results as self-reported. Disclose whether the model could have seen the public examples. If a task returns `error`, inspect the log and report any infrastructure retry. A missing dependency must never become evidence that a model failed a proof.

Separate agent work time from grader time. A cold build may verify the core library, while a repeat can reuse a previous build. The hashes identify files, not authors or models.

### Grader revision for open goals

An exit code of 1 counts as `unproved` only when a Rattle proof diagnostic
names a function, gives its source location and includes a named goal with
a line and statement. A dependency failure followed by `goal pending` now
counts as `error`. Earlier graders accepted a line starting with `goal`
and another word. Keep those reports as recorded. The benchmark fingerprint
includes the grader, so regrade both runs together for a new comparison.

## Adding a task

For paired contract changes, use the [library upgrade checklist](paired-upgrades.md) to review both releases and their controls.

- Create `tasks/<slug>/instruction.md` with one clear behavior and boundary cases.
- Write `tasks/<slug>/starter.rt` with a total function over unsigned integer inputs, explicit postconditions and exactly one indented `// TODO` line.
- Register the slug in `tasks/suites.toml` and update the suite sizes and task count in CI and tests.
- Review whether the postconditions cover the full domain admitted by the precondition, especially equality and overflow boundaries.
- Add body-only `good.rt` and `bad.rt` fixtures under `tests/cases/<slug>/`. Choose a plausible mistake that still parses and type checks.
- Run the Python tests and compiler controls. Document any new language features before widening the expression policy.

Treat changes to a prompt, contract, automatic tactic or input policy as changes to the benchmark. Compare results only at matching revisions.
