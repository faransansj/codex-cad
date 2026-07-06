from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from freeform_runner import FreeformSafetyError, _execute, _executable_code, validate_freeform_code
from validator import _read_stl_bbox, validate_run


RepairFn = Callable[[str, str, dict[str, Any], int], str]


def execute_with_repair(
    run_id: str,
    run_dir: Path,
    initial_code: str,
    decomposition: dict[str, Any],
    design_spec: dict[str, Any],
    config: dict[str, Any],
    repair_fn: RepairFn,
    timeout_seconds: int = 60,
    max_attempts: int = 4,
    bbox_tolerance: float = 0.10,
) -> tuple[dict[str, Any], list[dict[str, Any]], str]:
    attempts: list[dict[str, Any]] = []
    code = initial_code
    report: dict[str, Any] = {}
    bbox_repair_used = False
    for attempt in range(1, max_attempts + 1):
        run_dir.joinpath(f"attempt_{attempt}.py").write_text(code, encoding="utf-8")
        run_dir.joinpath(f"freeform_attempt_{attempt}.py").write_text(code, encoding="utf-8")
        try:
            validate_freeform_code(code)
            run_dir.joinpath("model.py").write_text(_executable_code(code), encoding="utf-8")
            execution = _execute(run_dir, timeout_seconds)
        except FreeformSafetyError as exc:
            execution = _failed(str(exc), timeout_seconds, skipped=True)
        run_dir.joinpath(f"attempt_{attempt}.log").write_text(_json(execution), encoding="utf-8")
        report = validate_run(run_id, run_dir, design_spec, config, execution, "freeform")
        sanity_feedback = _sanity_feedback(run_dir, decomposition, bbox_tolerance) if report["status"] == "success" else ""
        if sanity_feedback:
            report.setdefault("errors", []).append(sanity_feedback)
            report["status"] = "failed"
            run_dir.joinpath("validation_report.json").write_text(_json(report), encoding="utf-8")
        attempts.append(
            {
                "attempt": attempt,
                "status": "success" if report["status"] == "success" else "failed",
                "stderr": execution.get("stderr", ""),
                "code_file": f"attempt_{attempt}.py",
                "legacy_code_file": f"freeform_attempt_{attempt}.py",
                "log_file": f"attempt_{attempt}.log",
                "sanity_feedback": sanity_feedback,
            }
        )
        if report["status"] == "success":
            break
        if attempt >= max_attempts:
            break
        if sanity_feedback and bbox_repair_used:
            break
        bbox_repair_used = bbox_repair_used or bool(sanity_feedback)
        feedback = sanity_feedback or execution.get("stderr", "Generated script failed.")
        code = repair_fn(code, feedback, decomposition, attempt)
    return report, attempts, code


def _sanity_feedback(run_dir: Path, decomposition: dict[str, Any], tolerance: float) -> str:
    stl_path = run_dir / "exports" / "model.stl"
    bbox = _read_stl_bbox(stl_path)
    if not bbox:
        return "Sanity check failed: STL is not readable or model is empty."
    expected = decomposition.get("overall_bbox_mm") or []
    if len(expected) != 3:
        return ""
    mismatches: list[str] = []
    for axis, measured, target in zip("XYZ", bbox, expected, strict=False):
        if target <= 0:
            continue
        if abs(measured - target) > target * tolerance:
            mismatches.append(f"{axis}: measured {measured:.3f}mm, expected {target:.3f}mm")
    if mismatches:
        return "Bounding box mismatch beyond tolerance: " + "; ".join(mismatches)
    return ""


def _failed(message: str, timeout_seconds: int, skipped: bool) -> dict[str, Any]:
    return {
        "returncode": -1,
        "stdout": "",
        "stderr": message,
        "timeout_seconds": timeout_seconds,
        "timed_out": False,
        "skipped": skipped,
    }


def _json(value: Any) -> str:
    import json

    return json.dumps(value, indent=2)
