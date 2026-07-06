import ast
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from cad_runner import RUNS_ROOT, _attach_render_report, _next_run_id, _write_json, ensure_storage, load_config
from validator import validate_run


ALLOWED_IMPORTS = {"build123d", "math"}
FORBIDDEN_IMPORT_ROOTS = {"os", "sys", "subprocess", "socket", "requests", "urllib", "pathlib", "shutil", "tempfile"}
FORBIDDEN_CALLS = {
    "eval",
    "exec",
    "open",
    "compile",
    "__import__",
    "input",
    "getattr",
    "setattr",
    "delattr",
    "globals",
    "locals",
    "vars",
}
FORBIDDEN_NAMES = {"__builtins__", "__loader__", "__spec__", "__import__"}
FORBIDDEN_ATTRIBUTES = {
    "read_text",
    "write_text",
    "read_bytes",
    "write_bytes",
    "open",
    "system",
    "popen",
    "run",
    "call",
    "check_call",
    "check_output",
    "urlopen",
    "connect",
    "request",
    "remove",
    "unlink",
    "rmdir",
    "mkdir",
}


class FreeformSafetyError(ValueError):
    pass


def validate_freeform_code(code: str) -> None:
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        raise FreeformSafetyError(f"Generated code is not valid Python: {exc}") from exc
    assigned_result = False
    errors: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".", 1)[0]
                if root in FORBIDDEN_IMPORT_ROOTS or root not in ALLOWED_IMPORTS:
                    errors.append(f"Import is not allowed: {alias.name}")
        elif isinstance(node, ast.ImportFrom):
            root = node.module.split(".", 1)[0] if node.module else ""
            if not node.module or root in FORBIDDEN_IMPORT_ROOTS or root not in ALLOWED_IMPORTS:
                errors.append(f"Import is not allowed: {node.module or '(relative)'}")
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            errors.append("global and nonlocal statements are not allowed.")
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_CALLS:
                errors.append(f"Call is not allowed: {node.func.id}")
            if isinstance(node.func, ast.Attribute) and node.func.attr in FORBIDDEN_ATTRIBUTES:
                errors.append(f"Call is not allowed: {node.func.attr}")
        elif isinstance(node, ast.Name) and node.id in FORBIDDEN_NAMES:
            errors.append(f"Name is not allowed: {node.id}")
        elif isinstance(node, ast.Attribute) and node.attr.startswith("__"):
            errors.append(f"Dunder attribute access is not allowed: {node.attr}")
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            assigned_result = assigned_result or any(
                isinstance(target, ast.Name) and target.id == "result" for target in targets
            )
    if not assigned_result:
        errors.append("Generated code must assign the final solid to result.")
    if errors:
        raise FreeformSafetyError("; ".join(dict.fromkeys(errors)))


def create_freeform_run(
    code: str,
    prompt: str,
    assumptions: list[str],
    uncertainties: list[str],
    repair: Callable[[str, str, int], str] | None = None,
    timeout_seconds: int = 60,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    ensure_storage()
    run_id = _next_run_id()
    run_dir = RUNS_ROOT / run_id
    run_dir.mkdir(parents=False, exist_ok=False)
    config = load_config().model_dump()
    design_spec = {
        "project_name": "freeform_model",
        "unit": "mm",
        "part_type": "freeform",
        "requirements": {},
        "assumptions": assumptions,
        "uncertainties": uncertainties,
    }
    (run_dir / "prompt.txt").write_text(prompt, encoding="utf-8")
    _write_json(run_dir / "manufacturing_config.json", config)
    _write_json(run_dir / "design_spec.json", design_spec)
    _write_json(
        run_dir / "run_metadata.json",
        {
            "run_id": run_id,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "creation_mode": "freeform",
            **(metadata or {}),
        },
    )
    if metadata and isinstance(metadata.get("chat_decision"), dict):
        _write_json(run_dir / "chat_decision.json", metadata["chat_decision"])
    _write_json(run_dir / "metadata.json", json.loads((run_dir / "run_metadata.json").read_text()))

    attempts: list[dict[str, Any]] = []
    current_code = code
    execution: dict[str, Any] = {}
    max_attempts = 4
    for attempt in range(max_attempts):
        try:
            validate_freeform_code(current_code)
        except FreeformSafetyError as exc:
            execution = _failed_execution(str(exc), timeout_seconds, skipped=True)
        else:
            (run_dir / f"attempt_{attempt + 1}.py").write_text(current_code, encoding="utf-8")
            (run_dir / f"freeform_attempt_{attempt + 1}.py").write_text(current_code, encoding="utf-8")
            (run_dir / "model.py").write_text(_executable_code(current_code), encoding="utf-8")
            execution = _execute(run_dir, timeout_seconds)
        (run_dir / f"attempt_{attempt + 1}.log").write_text(
            json.dumps(execution, indent=2),
            encoding="utf-8",
        )
        attempts.append(
            {
                "attempt": attempt + 1,
                "status": "success" if execution["returncode"] == 0 else "failed",
                "stderr": execution.get("stderr", ""),
                "code_file": f"attempt_{attempt + 1}.py",
                "legacy_code_file": f"freeform_attempt_{attempt + 1}.py",
                "log_file": f"attempt_{attempt + 1}.log",
            }
        )
        if execution["returncode"] == 0:
            break
        if attempt >= max_attempts - 1 or repair is None:
            break
        current_code = repair(current_code, execution.get("stderr", ""), attempt + 1)

    (run_dir / "freeform_source.py").write_text(current_code, encoding="utf-8")
    _write_json(run_dir / "freeform_attempts.json", {"run_id": run_id, "attempts": attempts})
    pre_errors = [execution.get("stderr", "Freeform generation failed.")] if execution.get("skipped") else None
    report = validate_run(
        run_id,
        run_dir,
        design_spec,
        config,
        execution,
        "freeform",
        pre_errors=pre_errors,
    )
    _write_json(
        run_dir / "freeform_repair_report.json",
        {
            "run_id": run_id,
            "attempt_count": len(attempts),
            "max_attempts": max_attempts,
            "success": report["status"] == "success",
            "attempts": attempts,
            "final_errors": report.get("errors", []),
            "final_warnings": report.get("warnings", []),
        },
    )
    report = _attach_render_report(run_dir, report)
    return {
        "run_id": run_id,
        "run_dir": run_dir,
        "design_spec": design_spec,
        "validation_report": report,
        "attempts": attempts,
    }


def _executable_code(code: str) -> str:
    return (
        f"{code.rstrip()}\n\n"
        "import os as _HarnessOs\n"
        "from pathlib import Path as _HarnessPath\n"
        "_exports = _HarnessPath('exports')\n"
        "_exports.mkdir(parents=True, exist_ok=True)\n"
        "_stl_path = _HarnessPath(_HarnessOs.getenv('CODEX_CAD_STL_PATH', _exports / 'model.stl'))\n"
        "_step_path = _HarnessPath(_HarnessOs.getenv('CODEX_CAD_STEP_PATH', _exports / 'model.step'))\n"
        "_stl_path.parent.mkdir(parents=True, exist_ok=True)\n"
        "_step_path.parent.mkdir(parents=True, exist_ok=True)\n"
        "export_stl(result, _stl_path)\n"
        "export_step(result, _step_path)\n"
    )


def _execute(run_dir: Path, timeout_seconds: int) -> dict[str, Any]:
    try:
        completed = subprocess.run(
            [sys.executable, "model.py"],
            cwd=run_dir,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
        return {
            "returncode": completed.returncode,
            "stdout": completed.stdout,
            "stderr": completed.stderr,
            "timeout_seconds": timeout_seconds,
            "timed_out": False,
        }
    except subprocess.TimeoutExpired as exc:
        return {
            "returncode": -1,
            "stdout": exc.stdout or "",
            "stderr": exc.stderr or "Generated freeform model timed out.",
            "timeout_seconds": timeout_seconds,
            "timed_out": True,
        }


def _failed_execution(message: str, timeout_seconds: int, skipped: bool) -> dict[str, Any]:
    return {
        "returncode": -1,
        "stdout": "",
        "stderr": message,
        "timeout_seconds": timeout_seconds,
        "timed_out": False,
        "skipped": skipped,
    }
