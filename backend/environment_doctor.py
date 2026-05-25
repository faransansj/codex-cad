import importlib
import json
import os
import platform
import shutil
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = Path(__file__).resolve().parent
HARNESS_ROOT = PROJECT_ROOT / "cad_harness"
RUNS_ROOT = HARNESS_ROOT / "runs"
PROJECTS_ROOT = HARNESS_ROOT / "projects"
DOCTOR_REPORT_PATH = HARNESS_ROOT / "doctor_report.json"
os.environ.setdefault("MPLCONFIGDIR", "/tmp/cad-web-harness-matplotlib")

STATUSES = {"pass", "warning", "fail", "skipped", "unknown"}


class EnvironmentDoctor:
    def __init__(
        self,
        app_root: Path | None = None,
        run_storage: Path | None = None,
        project_storage: Path | None = None,
    ) -> None:
        self.app_root = app_root or PROJECT_ROOT
        self.backend_root = self.app_root / "backend"
        self.harness_root = self.app_root / "cad_harness"
        self.run_storage = run_storage or self.harness_root / "runs"
        self.project_storage = project_storage or self.harness_root / "projects"
        self.report_path = self.harness_root / "doctor_report.json"

    def run_all_checks(
        self,
        save: bool = False,
        include_frontend: bool = True,
        include_optional: bool = True,
    ) -> dict[str, Any]:
        checks: list[dict[str, Any]] = []
        checks.extend(self._check_python_runtime())
        checks.extend(self._check_backend_imports())
        checks.extend(self._check_cad_templates())
        if include_optional:
            checks.extend(self._check_renderer())
        else:
            checks.append(
                self._check(
                    "chk_renderer_optional_skipped",
                    "rendering",
                    "Renderer dependency checks",
                    "skipped",
                    "low",
                    "Optional renderer checks were skipped.",
                )
            )
        checks.extend(self._check_storage())
        checks.extend(self._check_existing_data())
        checks.extend(self._check_fastapi_assumptions())
        checks.extend(self._check_llm_provider())
        checks.extend(self._check_frontend() if include_frontend else [self._check(
            "chk_frontend_skipped",
            "frontend",
            "Frontend checks",
            "skipped",
            "low",
            "Frontend checks were skipped.",
        )])

        report = {
            "status": self._overall_status(checks),
            "summary": self._summary(checks),
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "environment": {
                "python_version": platform.python_version(),
                "platform": sys.platform,
                "platform_detail": platform.platform(),
                "executable": sys.executable,
                "cwd": str(Path.cwd()),
                "app_root": str(self.app_root),
                "run_storage": str(self.run_storage.relative_to(self.app_root) if self._is_relative(self.run_storage) else self.run_storage),
                "project_storage": str(self.project_storage.relative_to(self.app_root) if self._is_relative(self.project_storage) else self.project_storage),
            },
            "capabilities": self._capabilities(checks),
            "checks": checks,
            "warnings": [check["message"] for check in checks if check["status"] == "warning"],
            "errors": [check["message"] for check in checks if check["status"] == "fail"],
        }
        if save:
            self.save_report(report)
        return report

    def save_report(self, report: dict[str, Any]) -> None:
        self.harness_root.mkdir(parents=True, exist_ok=True)
        self.report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    def read_saved_report(self) -> dict[str, Any]:
        return json.loads(self.report_path.read_text(encoding="utf-8"))

    def _check_python_runtime(self) -> list[dict[str, Any]]:
        version = sys.version_info
        checks = [
            self._check(
                "chk_python_version",
                "python",
                "Python version is supported",
                "pass" if (3, 10) <= (version.major, version.minor) <= (3, 13) else "fail",
                "high",
                f"Python {version.major}.{version.minor} is supported."
                if (3, 10) <= (version.major, version.minor) <= (3, 13)
                else f"Python {version.major}.{version.minor} is unsupported; use Python 3.10 through 3.13.",
                details={"version": platform.python_version(), "executable": sys.executable},
                suggested_fix=None if (3, 10) <= (version.major, version.minor) <= (3, 13) else "Create a Python 3.12 virtual environment.",
                install_hint=None if (3, 10) <= (version.major, version.minor) <= (3, 13) else "python3.12 -m venv .venv",
            ),
            self._check(
                "chk_virtualenv",
                "python",
                "Virtual environment detected",
                "pass" if self._in_virtualenv() else "warning",
                "medium",
                "Python is running inside a virtual environment."
                if self._in_virtualenv()
                else "Python is not running inside a virtual environment.",
                details={"prefix": sys.prefix, "base_prefix": getattr(sys, "base_prefix", sys.prefix), "virtual_env": os.getenv("VIRTUAL_ENV")},
                suggested_fix=None if self._in_virtualenv() else "Use a dedicated virtual environment for backend dependencies.",
                install_hint=None if self._in_virtualenv() else "python3.12 -m venv .venv && source .venv/bin/activate",
            ),
        ]
        return checks

    def _check_backend_imports(self) -> list[dict[str, Any]]:
        imports = [
            ("fastapi", "FastAPI import", "high", "pip install fastapi"),
            ("pydantic", "Pydantic import", "high", "pip install pydantic"),
            ("uvicorn", "Uvicorn import", "high", "pip install uvicorn"),
            ("starlette", "Starlette import", "high", "pip install starlette"),
            ("multipart", "python-multipart import", "medium", "pip install python-multipart"),
            ("numpy", "NumPy import", "medium", "pip install numpy"),
            ("trimesh", "Trimesh import", "medium", "pip install trimesh"),
            ("build123d", "build123d import", "high", "pip install build123d"),
        ]
        checks = []
        for module_name, label, severity, install_hint in imports:
            required = severity == "high"
            checks.append(self._import_check(f"chk_{module_name.replace('-', '_')}_import", "python", label, module_name, severity, required, install_hint))
        return checks

    def _check_cad_templates(self) -> list[dict[str, Any]]:
        checks = []
        for module_name in [
            "cad_templates.electronics_enclosure",
            "cad_templates.pcb_mounting_plate",
            "cad_templates.simple_bracket",
        ]:
            checks.append(self._template_check(module_name))
        return checks

    def _check_renderer(self) -> list[dict[str, Any]]:
        return [
            self._import_check("chk_renderer_module_import", "rendering", "Renderer module import", "renderer", "medium", False, None),
            self._import_check("chk_matplotlib_import", "rendering", "Matplotlib import", "matplotlib", "medium", False, "pip install matplotlib"),
            self._import_check("chk_pillow_import", "rendering", "Pillow import", "PIL", "low", False, "pip install pillow"),
            self._import_check("chk_renderer_numpy_import", "rendering", "NumPy import for rendering", "numpy", "medium", False, "pip install numpy"),
        ]

    def _check_storage(self) -> list[dict[str, Any]]:
        checks = []
        for check_id, label, path in [
            ("chk_harness_dir", "cad_harness directory exists or can be created", self.harness_root),
            ("chk_runs_dir", "Runs directory exists or can be created", self.run_storage),
            ("chk_projects_dir", "Projects directory exists or can be created", self.project_storage),
        ]:
            try:
                path.mkdir(parents=True, exist_ok=True)
                checks.append(self._check(check_id, "storage", label, "pass", "high", f"{path} is available.", details={"path": str(path)}))
            except Exception as exc:
                checks.append(self._exception_check(check_id, "storage", label, "fail", "high", exc, "Fix directory permissions or choose a writable project location."))
        try:
            self.harness_root.mkdir(parents=True, exist_ok=True)
            test_path = self.harness_root / ".doctor_write_test"
            test_path.write_text("ok", encoding="utf-8")
            test_path.unlink()
            checks.append(self._check("chk_storage_writable", "storage", "Storage directory is writable", "pass", "high", "cad_harness is writable.", details={"path": str(self.harness_root)}))
        except Exception as exc:
            checks.append(self._exception_check("chk_storage_writable", "storage", "Storage directory is writable", "fail", "high", exc, "Fix cad_harness write permissions."))
        return checks

    def _check_existing_data(self) -> list[dict[str, Any]]:
        checks = []
        for check_id, label, path in [
            ("chk_runs_readable", "Runs directory is readable", self.run_storage),
            ("chk_projects_readable", "Projects directory is readable", self.project_storage),
        ]:
            try:
                count = len([item for item in path.iterdir() if item.is_dir()]) if path.exists() else 0
                checks.append(self._check(check_id, "storage", label, "pass", "medium", f"{label}; found {count} directories.", details={"path": str(path), "directory_count": count}))
            except Exception as exc:
                checks.append(self._exception_check(check_id, "storage", label, "warning", "medium", exc, "Check local directory permissions."))

        corrupt = self._find_corrupt_json([self.run_storage, self.project_storage])
        checks.append(
            self._check(
                "chk_existing_json_sanity",
                "storage",
                "Existing run and project JSON is parseable",
                "pass" if not corrupt else "warning",
                "low",
                "Existing JSON files are parseable." if not corrupt else f"Found {len(corrupt)} JSON file(s) that could not be parsed.",
                details={"corrupt_json": corrupt[:20], "truncated": len(corrupt) > 20},
                suggested_fix=None if not corrupt else "Inspect or remove corrupt local JSON files; old runs are otherwise left untouched.",
            )
        )

        latest = self._latest_run_id()
        checks.append(
            self._check(
                "chk_latest_run_id",
                "storage",
                "Latest run id is parseable",
                "pass" if latest is not None else "unknown",
                "low",
                f"Latest run id is {latest}." if latest else "No run directories were found.",
                details={"latest_run_id": latest},
            )
        )
        return checks

    def _check_fastapi_assumptions(self) -> list[dict[str, Any]]:
        checks = [
            self._import_check("chk_schemas_import", "backend", "Schemas import", "schemas", "high", True, None),
            self._import_check("chk_cad_runner_import", "backend", "CAD runner import", "cad_runner", "high", True, None),
            self._import_check("chk_project_manager_import", "backend", "Project manager import", "project_manager", "high", True, None),
        ]
        checks.append(
            self._check(
                "chk_backend_root_on_path",
                "backend",
                "Backend import path is available",
                "pass" if str(self.backend_root) in sys.path or Path.cwd() == self.backend_root else "warning",
                "medium",
                "Backend modules are importable from the current process."
                if str(self.backend_root) in sys.path or Path.cwd() == self.backend_root
                else "Backend root is not explicitly on sys.path; run commands from backend/ or use backend/run_doctor.py.",
                details={"backend_root": str(self.backend_root), "cwd": str(Path.cwd())},
            )
        )
        return checks

    def _check_llm_provider(self) -> list[dict[str, Any]]:
        mode = os.getenv("LLM_PROVIDER", "").strip().lower().replace("-", "_")
        local_command = os.getenv("LLM_LOCAL_COMMAND", "")
        base_url = os.getenv("LLM_BASE_URL", "")
        api_key = os.getenv("LLM_API_KEY", "")
        model = os.getenv("LLM_MODEL", "")
        checks = [self._import_check("chk_llm_provider_module", "llm", "LLM provider module import", "llm_provider", "medium", False, None)]

        if mode in {"none", "null"} or not any([local_command, base_url, api_key, model]):
            checks.append(self._check("chk_llm_config", "llm", "LLM provider configuration", "warning", "low", "No LLM provider is configured; rule-based workflows still work.", suggested_fix="Set LLM_LOCAL_COMMAND or LLM_BASE_URL, LLM_API_KEY, and LLM_MODEL when LLM workflows are needed."))
            return checks

        if local_command or mode in {"local", "local_command"}:
            executable = local_command.split()[0] if local_command else ""
            resolved = shutil.which(executable) if executable else None
            checks.append(
                self._check(
                    "chk_llm_local_command",
                    "llm",
                    "Local command LLM provider",
                    "pass" if executable and resolved else "warning",
                    "medium",
                    f"Local LLM command executable resolves to {resolved}." if resolved else "Local LLM command is configured but the executable could not be resolved.",
                    details={"command": local_command, "executable": executable, "resolved": resolved},
                    suggested_fix=None if resolved else "Use an executable available on PATH, or provide an absolute path.",
                )
            )

        if base_url or api_key or model or mode in {"openai", "openai_compatible", "http"}:
            missing = [name for name, value in [("LLM_BASE_URL", base_url), ("LLM_API_KEY", api_key), ("LLM_MODEL", model)] if not value]
            checks.append(
                self._check(
                    "chk_llm_openai_config",
                    "llm",
                    "OpenAI-compatible LLM configuration",
                    "pass" if not missing else "warning",
                    "medium",
                    "OpenAI-compatible LLM environment variables are present."
                    if not missing
                    else f"OpenAI-compatible LLM configuration is incomplete: missing {', '.join(missing)}.",
                    details={"base_url_configured": bool(base_url), "api_key_configured": bool(api_key), "model_configured": bool(model), "missing": missing},
                    suggested_fix=None if not missing else "Set all required LLM_BASE_URL, LLM_API_KEY, and LLM_MODEL variables.",
                )
            )
        return checks

    def _check_frontend(self) -> list[dict[str, Any]]:
        frontend = self.app_root / "frontend"
        checks = []
        for check_id, label, path, severity in [
            ("chk_frontend_package_json", "frontend/package.json exists", frontend / "package.json", "medium"),
            ("chk_frontend_lockfile", "frontend/package-lock.json exists", frontend / "package-lock.json", "low"),
            ("chk_frontend_app_dir", "frontend/app directory exists", frontend / "app", "medium"),
        ]:
            checks.append(self._path_check(check_id, "frontend", label, path, severity, required=True))
        checks.append(self._path_check("chk_frontend_node_modules", "frontend", "frontend/node_modules exists", frontend / "node_modules", "medium", required=False, suggested_fix="Run npm install in frontend/.", install_hint="cd frontend && npm install"))
        checks.append(self._path_check("chk_frontend_next_build", "frontend", "frontend/.next exists", frontend / ".next", "low", required=False, missing_status="unknown", suggested_fix="Run npm run build in frontend/ to verify production build readiness.", install_hint="cd frontend && npm run build"))
        return checks

    def _import_check(
        self,
        check_id: str,
        category: str,
        label: str,
        module_name: str,
        severity: str,
        required: bool,
        install_hint: str | None,
    ) -> dict[str, Any]:
        self._ensure_backend_path()
        try:
            module = importlib.import_module(module_name)
            version = getattr(module, "__version__", None)
            return self._check(check_id, category, label, "pass", severity, f"{module_name} imports successfully.", details={"module": module_name, "version": version})
        except Exception as exc:
            status = "fail" if required else "warning"
            return self._exception_check(
                check_id,
                category,
                label,
                status,
                severity,
                exc,
                f"Install {'required' if required else 'optional'} dependency {module_name}.",
                install_hint=install_hint,
            )

    def _template_check(self, module_name: str) -> dict[str, Any]:
        self._ensure_backend_path()
        try:
            module = importlib.import_module(module_name)
            has_generator = callable(getattr(module, "generate_model_code", None))
            return self._check(
                f"chk_{module_name.rsplit('.', 1)[-1]}_template",
                "cad",
                f"{module_name} imports and exposes generate_model_code",
                "pass" if has_generator else "fail",
                "high",
                f"{module_name} is ready." if has_generator else f"{module_name} does not expose generate_model_code.",
                details={"module": module_name, "has_generate_model_code": has_generator},
                suggested_fix=None if has_generator else "Restore the template module's generate_model_code function.",
            )
        except Exception as exc:
            return self._exception_check(
                f"chk_{module_name.rsplit('.', 1)[-1]}_template",
                "cad",
                f"{module_name} imports and exposes generate_model_code",
                "fail",
                "high",
                exc,
                "Fix the template import error before running CAD generation.",
            )

    def _path_check(
        self,
        check_id: str,
        category: str,
        label: str,
        path: Path,
        severity: str,
        required: bool,
        missing_status: str | None = None,
        suggested_fix: str | None = None,
        install_hint: str | None = None,
    ) -> dict[str, Any]:
        exists = path.exists()
        status = "pass" if exists else (missing_status or ("fail" if required else "warning"))
        return self._check(
            check_id,
            category,
            label,
            status,
            severity,
            f"{path} exists." if exists else f"{path} is missing.",
            details={"path": str(path), "exists": exists},
            suggested_fix=None if exists else suggested_fix,
            install_hint=None if exists else install_hint,
        )

    def _exception_check(
        self,
        check_id: str,
        category: str,
        label: str,
        status: str,
        severity: str,
        exc: Exception,
        suggested_fix: str | None,
        install_hint: str | None = None,
    ) -> dict[str, Any]:
        return self._check(
            check_id,
            category,
            label,
            status,
            severity,
            f"{label} failed: {exc}",
            details={"error": f"{type(exc).__name__}: {exc}", "traceback": traceback.format_exc(limit=3)},
            suggested_fix=suggested_fix,
            install_hint=install_hint,
        )

    def _check(
        self,
        check_id: str,
        category: str,
        label: str,
        status: str,
        severity: str,
        message: str,
        details: dict[str, Any] | None = None,
        suggested_fix: str | None = None,
        install_hint: str | None = None,
    ) -> dict[str, Any]:
        if status not in STATUSES:
            status = "unknown"
        return {
            "id": check_id,
            "category": category,
            "label": label,
            "status": status,
            "severity": severity,
            "message": message,
            "details": details or {},
            "suggested_fix": suggested_fix,
            "install_hint": install_hint,
        }

    def _capabilities(self, checks: list[dict[str, Any]]) -> dict[str, str]:
        return {
            "backend_api": self._capability_status(checks, ["python", "backend"], high_only=True),
            "cad_generation": self._capability_status(checks, ["cad"], high_only=False, extra_ids={"chk_build123d_import"}),
            "rendering": self._capability_status(checks, ["rendering"], high_only=False),
            "llm_provider": self._capability_status(checks, ["llm"], high_only=False),
            "frontend_build": self._capability_status(checks, ["frontend"], high_only=False),
            "storage": self._capability_status(checks, ["storage"], high_only=False),
        }

    def _capability_status(
        self,
        checks: list[dict[str, Any]],
        categories: list[str],
        high_only: bool = False,
        extra_ids: set[str] | None = None,
    ) -> str:
        relevant = [
            check
            for check in checks
            if check["category"] in categories or (extra_ids and check["id"] in extra_ids)
        ]
        if high_only:
            relevant = [check for check in relevant if check["severity"] == "high"]
        if not relevant:
            return "unknown"
        statuses = {check["status"] for check in relevant}
        if "fail" in statuses:
            return "fail"
        if "warning" in statuses:
            return "warning"
        if "unknown" in statuses:
            return "unknown"
        if statuses == {"skipped"}:
            return "skipped"
        return "pass"

    def _overall_status(self, checks: list[dict[str, Any]]) -> str:
        if any(check["status"] == "fail" and check["severity"] == "high" for check in checks):
            return "fail"
        if any(check["status"] in {"fail", "warning"} for check in checks):
            return "warning"
        if any(check["status"] == "unknown" for check in checks):
            return "warning"
        return "pass"

    def _summary(self, checks: list[dict[str, Any]]) -> str:
        capabilities = self._capabilities(checks)
        if capabilities["cad_generation"] == "fail":
            return "CAD generation is unavailable because required CAD dependencies or templates are failing, but backend APIs may still run."
        if capabilities["backend_api"] == "fail":
            return "Backend API dependencies are missing; install backend requirements before starting FastAPI."
        if any(status == "warning" for status in capabilities.values()):
            return "Environment is usable, but some optional capabilities or local setup checks need attention."
        if any(status == "unknown" for status in capabilities.values()):
            return "Environment checks completed with unknown optional status."
        return "Environment is ready."

    def _find_corrupt_json(self, roots: list[Path]) -> list[str]:
        corrupt = []
        for root in roots:
            if not root.exists():
                continue
            for path in root.rglob("*.json"):
                try:
                    json.loads(path.read_text(encoding="utf-8"))
                except Exception:
                    corrupt.append(str(path.relative_to(self.app_root) if self._is_relative(path) else path))
        return corrupt

    def _latest_run_id(self) -> str | None:
        if not self.run_storage.exists():
            return None
        max_number = -1
        latest = None
        for path in self.run_storage.iterdir():
            if not path.is_dir() or not path.name.startswith("run_"):
                continue
            try:
                number = int(path.name.split("_", 1)[1])
            except (IndexError, ValueError):
                continue
            if number > max_number:
                max_number = number
                latest = path.name
        return latest

    def _ensure_backend_path(self) -> None:
        backend = str(self.backend_root)
        if backend not in sys.path:
            sys.path.insert(0, backend)

    def _in_virtualenv(self) -> bool:
        return sys.prefix != getattr(sys, "base_prefix", sys.prefix) or bool(os.getenv("VIRTUAL_ENV"))

    def _is_relative(self, path: Path) -> bool:
        try:
            path.resolve().relative_to(self.app_root.resolve())
            return True
        except ValueError:
            return False
