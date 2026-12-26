# Check a benchmark report before sharing it

A table can show two task names while its score counts three rows. A model
can also look perfect if only one of its ten planned attempts was graded.
Use these checks to see **which tasks and configurations actually have a
verdict** before interpreting a score.

Run from the repository root with Python 3.11 or newer. All examples are
synthetic. These commands read local JSON, write only to standard output
and never call a model, run an answer or connect to a service.

## Try two rounds

```sh
python3 -m reports coverage reports/examples/repeats.json
```

In the `basics` family, one task passes in round one and the other in
round two.

| Question | Result |
| --- | --- |
| How many attempts passed? | 2 of 4 (`pass@1`) |
| How many tasks passed at least once? | 2 of 2 (`pass@2`) |
| How many tasks passed both times? | 0 of 2 (`pass^2`) |

Now try the [incomplete study](../reports/examples/study.json).

```sh
python3 -m reports coverage reports/examples/study.json --plan reports/examples/plan.json
```

Two providers were asked for the same model name. The second provider
has one failed answer, one missing answer, one grader error and an
interrupted three-task round. Only one of its six planned results has a
verdict. A third configuration, `east`, never ran. All six missing results
remain visible. The check returns **1** and withholds repeat metrics for
the whole study. There is no ranking.

## Import existing scores

Start with an [empty plan](../reports/examples/plan.json). Keep its
`runs` list empty and save the file with the grader before the first trial.
In a separate [working copy](../reports/examples/study.json), record the
runs. Put each original JSON score in its own file beside the working copy.
Use `--plan` to reject changed settings, dropped configurations and altered
budgets. A previously unknown served model may be filled in. Without
`--plan`, only the study's own declarations are checked.

| Field | What to record |
| --- | --- |
| `track` | `implementation` for `python3 -m rattlebench score DIR --json` or `contract-review` for `python3 -m tracks.contracts score DIR --json` |
| `benchmark_sha256` | The benchmark fingerprint from the intended revision |
| `compiler_sha256`, `tasks` | Implementation only. Pin the compiler and list each planned task once. Contract review uses all eight public pairs and omits these two fields. |
| `rounds` | Number of independent rounds for each configuration, starting at 1 |
| `budget` | Maximum attempts and seconds per task within one round, plus whether feedback is allowed. Add positive integer `tokens` or `turns` limits when applicable. |
| `configurations` | Distinct IDs with provider, client and version, requested model, served model, tools and effort. Use JSON `null` for an unknown served model. |
| `runs` | One record per configuration and round. Include the score filename and the actual budget limits used, or declare why the run produced no score. |

For example, a completed run and an unavailable one can be recorded together.

```json
[
  {
    "configuration": "north",
    "round": 1,
    "file": "north-1.json",
    "budget": {"attempts": 1, "seconds": 120, "feedback": false}
  },
  {"configuration": "north", "round": 2, "status": "unavailable"}
]
```

* A planned round with no entry counts as missing for every task.
  `interrupted`, `unavailable` and `infrastructure_error` count separately.
  A named file that cannot be read is an input error. Check its path.
* Each family keeps its planned number of tasks times rounds. Completed
  means passed plus failed. Invalid answers and unproved implementations
  are failed verdicts. A missing answer or an omitted implementation
  result counts as missing. The grader's `error` is a separate unresolved
  verdict, since a log may need investigation to establish the cause.
* Contract review needs a matched assignment manifest. The importer
  checks the pair verdict against both sibling outcomes in **that round**.
  Two correct siblings in different rounds earn no pair credit. A missing
  sibling marks the pair incomplete for this coverage check. The original
  grader's score stays intact.
* On complete data the [repeat calculator](../tracks/contracts/repeats.py)
  uses the stated round order. One attempt in the table means one planned
  trial under the recorded budget, which may itself allow repairs. A
  best-of-several result assumes a way to identify a successful attempt.

Give each provider, client, tool setup and served model its own configuration.
Use separate studies for different revisions, tracks or budgets. An
implementation report with no compiler fingerprint can account for
missing answers and grading errors only. The tool rejects duplicate
rounds, reuse of one score file, inconsistent totals and mismatched pins.

## Check one version per task

This separate check accepts a sanitized local table. The
[frozen roster](../reports/examples/roster.json) sets one version per slug
and the expected configurations. The [observations](../reports/examples/observed.json)
keep each row, even when two rows have the same slug. Versions are strings.
Each configuration has a boolean outcome or `null` for unscored.

```sh
python3 -m reports roster reports/examples/roster.json reports/examples/observed.json
```

This intentionally returns **1**. The `windows` results disagree across
versions, one configuration is absent and a `frame` result is pending.
The check lists the problems together. No row wins a tie and no
percentage is computed. Only rows marked `scored` with every expected
outcome can pass.

Keep the original file unchanged. To report a separately prepared
retrospective regrade, supply both files.

```sh
python3 -m reports roster reports/examples/roster.json reports/examples/checked.json \
  --regrade-of reports/examples/observed.json --json
```

The report labels the regrade and identifies both input files by SHA-256.
It compares outcomes only for shared configurations on unambiguous,
matching task versions. It does not recover a missing answer or select
which duplicate to retain. Document the source of any corrected records.

## Read the exit status

Both commands accept `--json`. Exit **0** means the table is complete,
even if some answers failed. Exit **1** means some planned results are
missing, ungraded or inconsistent with the roster. Exit **2** means the
inputs are malformed, unreadable or incompatible.

These are self-reported development results. The tool cannot authenticate
the client, model, declared limits or independence of repeated trials.
A file hash identifies bytes. When separate score files have identical
contents, coverage warns with the shared SHA-256 and each configuration
and round (in text and the JSON `warnings` list). Legitimate repeats can
produce identical bytes, so review trial independence manually. Warnings
do not discard rounds or change scores, completeness or exit status.
Reuse of the same physical score file, including through hardlinks, is
still an input error. Retain the original scores privately. The coverage
report omits raw compiler diagnostics but includes your labels and task
outcomes. Review it before sharing.

### Troubleshoot verification, coverage and missing rewards

Try these separately from the repository root using Python 3.11 or newer.
They use a fresh temporary directory, do not start Bazel and do not contact
a service. Run from a shell without `set -e` so you can record each
expected nonzero status.

```sh
scratch=$(mktemp -d)
python3 -m rattlebench prepare "$scratch/trial" --suite basics
python3 -m rattlebench verify headroom "$scratch/trial/headroom/solution.rt" --json
echo "$?"  # 1

python3 -m reports coverage reports/examples/study.json --plan reports/examples/plan.json
echo "$?"  # 1

printf '{\n' > "$scratch/malformed.json"
python3 -m reports coverage "$scratch/malformed.json"
echo "$?"  # 2
```

- **Verification 1:** The untouched `headroom` starter still contains its
  placeholder. Read the verification message and inspect the named solution
  before retrying.
- **Coverage 1:** The report can be read, but coverage is unresolved.
  Inspect the listed missing or ungraded slots and match them to the
  planned rounds and their original scores.
- **Coverage 2:** The coverage input could not be interpreted. Read the
  error and fix the input path, JSON syntax or schema before checking
  coverage again.
- **Missing Harbor reward:** Investigate the container and verifier logs
  before scoring the trial. Keep a missing reward unresolved. A recorded
  reward of zero represents a completed verifier outcome. See the
  [Harbor adapter guide](../integrations/harbor/README.md).
