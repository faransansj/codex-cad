import argparse
import json
import sys

from qa_runner import QARunner


def main() -> int:
    parser = argparse.ArgumentParser(description="Run local CAD Web Harness QA checks.")
    parser.add_argument("--strict", action="store_true", help="Treat missing optional dependencies as failures where applicable.")
    parser.add_argument("--skip-cad", action="store_true", help="Skip CAD generation smoke tests.")
    parser.add_argument("--skip-frontend", action="store_true", help="Skip frontend typecheck/build checks.")
    parser.add_argument("--keep-test-runs", action="store_true", help="Keep QA-generated runs and projects for inspection.")
    parser.add_argument("--json", action="store_true", help="Print the full qa_report.json payload.")
    args = parser.parse_args()

    report = QARunner().run_all(
        strict=args.strict,
        skip_cad=args.skip_cad,
        skip_frontend=args.skip_frontend,
        keep_test_runs=args.keep_test_runs,
    )
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        totals = report["totals"]
        print(f"QA status: {report['status']}")
        print(report["summary"])
        print(
            f"pass={totals['pass']} warning={totals['warning']} "
            f"fail={totals['fail']} skipped={totals['skipped']}"
        )
        print("Report: cad_harness/qa_report.json")
        for check in report["checks"]:
            if check["status"] in {"fail", "warning", "skipped"}:
                print(f"- {check['status']}: {check['label']} - {check['message']}")

    if report["status"] == "pass":
        return 0
    if report["status"] == "warning":
        return 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
