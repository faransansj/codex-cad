import sys

from environment_doctor import EnvironmentDoctor


def main() -> int:
    report = EnvironmentDoctor().run_all_checks(save=True)
    print(f"{report['status']}: {report['summary']}")
    print("report: cad_harness/doctor_report.json")
    if report["status"] == "pass":
        return 0
    if report["status"] == "warning":
        return 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
