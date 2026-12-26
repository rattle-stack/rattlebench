"""Check local task rosters and report trial coverage without running a grader or model."""
import argparse
import json
from pathlib import Path

from .coverage import coverage
from .roster import preflight


def display_roster(report):
    state = "Complete" if report["complete"] else "Incomplete"
    print(f"{state} {report['record'].replace('_', ' ')} · {report['revision']} · "
          f"{report['planned_tasks']} planned tasks · {report['observed_rows']} rows")
    for issue in report["issues"]:
        details = " ".join(f"{k}={v}" for k, v in issue.items() if k != "kind")
        print(f"  {issue['kind']}: {details}")
    for edit in report.get("changed_outcomes", []):
        print(f"  {edit['slug']} {edit['version']} · {edit['configuration']} "
              f"changed from {edit['before']} to {edit['after']}")
    for slug in report.get("uncompared_tasks", []):
        print(f"  {slug} · no unique matching version in both records")
    for name, score in report.get("scores", {}).items():
        print(f"  {name}  {score['passed']}/{score['total']} ({score['percent']}%)")
    if not report["complete"]:
        print("Scores withheld until every task has one complete result per configuration.")


def display_coverage(report):
    state = "Complete" if report["complete"] else "Incomplete"
    print(f"{state} · {report['track']} · {report['rounds']} planned rounds")
    print(f"Benchmark  {report['benchmark_sha256']}")
    print(f"Plan  {report['plan_sha256'] or 'no separate frozen plan supplied'}")
    print("Budget  " + "  ".join(f"{key}={value}" for key, value in report["budget"].items()))
    for setup in report["configurations"]:
        print(f"\n{setup['id']} · {setup['client']} · {setup['provider']} · "
              f"requested {setup['requested_model']} · served {setup['served_model'] or 'unknown'}")
        print(f"Tools  {setup['tools']} · effort {setup['effort']} · "
              f"{setup['unreported_rounds']} unreported rounds")
        for name, row in setup["families"].items():
            print(f"  {name}  {row['completed']}/{row['total']} completed · {row['passed']} passed · "
                  f"{row['failed']} failed · {row['missing']} missing")
            print(f"    {row['grader_error']} grader errors · {row['infrastructure_error']} infrastructure "
                  f"errors · {row['interrupted']} interrupted · {row['unavailable']} unavailable")
            if "metrics" in row:
                print("    " + " · ".join(
                    f"{key} {value['passed']}/{value['total']}"
                    for key, value in row["metrics"].items()
                    if key == "first_round" or key.startswith(("pass@", "pass^"))))
    if not report["complete"]:
        print("\nRepeat metrics withheld until all planned trials have a verdict.")
    for warning in report["warnings"]:
        print(f"\nWarning: repeated score SHA-256 {warning['score_sha256']}")
        for occurrence in warning["occurrences"]:
            print(f"  {occurrence['configuration']} round {occurrence['round']}")
        print(f"  {warning['message']}")
    print(report["scope"])


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python3 -m reports", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    roster = sub.add_parser("roster", help="check sanitized observations against a frozen task roster")
    roster.add_argument("manifest", type=Path)
    roster.add_argument("observations", type=Path)
    roster.add_argument("--regrade-of", type=Path, help="original record for a separate retrospective regrade")
    study = sub.add_parser("coverage", help="summarize planned rounds and existing local score reports")
    study.add_argument("study", type=Path)
    study.add_argument("--plan", type=Path, help="check against a separate frozen study with an empty runs list")
    for command in (roster, study):
        command.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command == "roster":
            report = preflight(args.manifest, args.observations, args.regrade_of)
            display = display_roster
        else:
            report = coverage(args.study, args.plan)
            display = display_coverage
    except (ValueError, OSError, RecursionError) as exc:
        parser.error(str(exc))
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        display(report)
    return 0 if report["complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
