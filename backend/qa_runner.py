import importlib
import json
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from environment_doctor import EnvironmentDoctor
from run_annotations import read_annotations, write_annotations
from schemas import ManufacturingConfig
from spec_builder import build_design_spec
from spec_editor import DesignSpecEditor


PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_ROOT = PROJECT_ROOT / "backend"
FRONTEND_ROOT = PROJECT_ROOT / "frontend"
HARNESS_ROOT = PROJECT_ROOT / "cad_harness"
RUNS_ROOT = HARNESS_ROOT / "runs"
PROJECTS_ROOT = HARNESS_ROOT / "projects"
QA_REPORT_PATH = HARNESS_ROOT / "qa_report.json"

QA_IMPORTS = [
    "cad_runner",
    "spec_builder",
    "reviewer",
    "reviser",
    "reference_analyzer",
    "dimension_confirmation",
    "spec_suggester",
    "run_comparator",
    "project_manager",
    "manufacturing_readiness",
    "readiness_resolver",
    "spec_editor",
    "environment_doctor",
    "run_annotations",
    "setup_manager",
    "template_library",
]


class QARunner:
    def __init__(self, project_root: Path | None = None) -> None:
        self.project_root = project_root or PROJECT_ROOT
        self.harness_root = self.project_root / "cad_harness"
        self.runs_root = self.harness_root / "runs"
        self.projects_root = self.harness_root / "projects"
        self.report_path = self.harness_root / "qa_report.json"
        self.created_test_runs: list[str] = []
        self.created_test_projects: list[str] = []

    def run_all(
        self,
        strict: bool = False,
        skip_cad: bool = False,
        skip_frontend: bool = False,
        keep_test_runs: bool = False,
    ) -> dict[str, Any]:
        self.harness_root.mkdir(parents=True, exist_ok=True)
        checks: list[dict[str, Any]] = []
        artifacts = {
            "doctor_report": "cad_harness/doctor_report.json",
            "qa_report": "cad_harness/qa_report.json",
            "test_runs": self.created_test_runs,
        }

        doctor_report = EnvironmentDoctor(self.project_root).run_all_checks(
            save=True,
            include_frontend=not skip_frontend,
            include_optional=True,
        )
        checks.append(
            self._check(
                "qa_environment_doctor",
                "environment",
                "Environment Doctor",
                self._doctor_status(doctor_report.get("status"), strict),
                f"Environment Doctor completed with status {doctor_report.get('status')}.",
                {"doctor_status": doctor_report.get("status")},
            )
        )
        checks.extend(self._import_checks())
        checks.extend(self._json_schema_checks())
        checks.extend(self._annotation_smoke())
        checks.extend(self._template_library_smoke())
        checks.extend(self._spec_builder_smoke())
        checks.extend(self._manual_spec_edit_smoke())
        checks.extend(self._api_smoke(strict))
        checks.extend(self._cad_smoke(strict, skip_cad, keep_test_runs))
        checks.extend(self._frontend_checks(strict, skip_frontend))

        if not keep_test_runs:
            self._cleanup_test_artifacts()
        totals = self._totals(checks)
        status = self._overall_status(checks)
        report = {
            "status": status,
            "summary": self._summary(status, totals),
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "strict": strict,
            "environment_status": doctor_report.get("status", "unknown"),
            "totals": totals,
            "checks": checks,
            "artifacts": artifacts,
        }
        self.report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        return report

    def _import_checks(self) -> list[dict[str, Any]]:
        checks = []
        for module_name in QA_IMPORTS:
            try:
                importlib.import_module(module_name)
                checks.append(
                    self._check(
                        f"qa_import_{module_name}",
                        "backend",
                        f"{module_name} import",
                        "pass",
                        f"{module_name} imported successfully.",
                    )
                )
            except Exception as exc:
                checks.append(
                    self._check(
                        f"qa_import_{module_name}",
                        "backend",
                        f"{module_name} import",
                        "fail",
                        f"{module_name} could not be imported: {exc}",
                        {"exception": repr(exc)},
                    )
                )
        return checks

    def _json_schema_checks(self) -> list[dict[str, Any]]:
        checks = []
        try:
            from cad_runner import list_runs
            from project_manager import ProjectManager

            runs = list_runs({"archived": True})
            projects = ProjectManager().list_projects()
            checks.append(
                self._check(
                    "qa_existing_runs_list",
                    "storage",
                    "Existing runs can be listed",
                    "pass",
                    f"Listed {len(runs)} run(s) without crashing.",
                    {"run_count": len(runs)},
                )
            )
            checks.append(
                self._check(
                    "qa_existing_projects_list",
                    "storage",
                    "Existing projects can be listed",
                    "pass",
                    f"Listed {len(projects)} project(s) without crashing.",
                    {"project_count": len(projects)},
                )
            )
        except Exception as exc:
            checks.append(self._check("qa_existing_data_list", "storage", "Existing data can be listed", "fail", str(exc), {"exception": repr(exc)}))
        return checks

    def _annotation_smoke(self) -> list[dict[str, Any]]:
        run_dir = self.runs_root / "qa_tmp_annotations"
        checks = []
        try:
            run_dir.mkdir(parents=True, exist_ok=True)
            default = read_annotations(run_dir, "qa_tmp_annotations")
            saved = write_annotations(
                run_dir,
                {
                    "display_name": "QA annotation run",
                    "tags": [" ESP32 ", "usb c", "esp32"],
                    "notes": "QA smoke test.",
                    "favorite": True,
                    "archived": False,
                    "candidate_status": "candidate",
                },
                "qa_tmp_annotations",
            )
            archived = write_annotations(run_dir, {"archived": True}, "qa_tmp_annotations")
            unarchived = write_annotations(run_dir, {"archived": False}, "qa_tmp_annotations")
            ok = (
                default["candidate_status"] == "none"
                and saved["tags"] == ["esp32", "usb-c"]
                and saved["favorite"] is True
                and archived["archived"] is True
                and unarchived["archived"] is False
            )
            checks.append(
                self._check(
                    "qa_annotation_workflow",
                    "annotations",
                    "Annotation workflow",
                    "pass" if ok else "fail",
                    "Annotation defaults, normalization, favorite, archive, and unarchive work." if ok else "Annotation workflow returned unexpected data.",
                    {"saved": saved},
                )
            )
        except Exception as exc:
            checks.append(self._check("qa_annotation_workflow", "annotations", "Annotation workflow", "fail", str(exc), {"exception": repr(exc)}))
        finally:
            shutil.rmtree(run_dir, ignore_errors=True)
        return checks

    def _spec_builder_smoke(self) -> list[dict[str, Any]]:
        checks = []
        prompt = "Create an ESP32 enclosure 80 x 50 x 25 mm with 2 mm wall thickness and four M3 mounting holes."
        config = ManufacturingConfig()
        try:
            spec = build_design_spec(prompt, config, "electronics_enclosure", mode="rule_based")
            checks.append(
                self._check(
                    "qa_spec_builder_rule_based",
                    "spec",
                    "Rule-based spec builder",
                    "pass" if spec.get("part_type") == "electronics_enclosure" else "fail",
                    "Rule-based spec builder produced an electronics enclosure spec.",
                    {"part_type": spec.get("part_type")},
                )
            )
        except Exception as exc:
            checks.append(self._check("qa_spec_builder_rule_based", "spec", "Rule-based spec builder", "fail", str(exc), {"exception": repr(exc)}))
        try:
            spec = build_design_spec(prompt, config, "electronics_enclosure", mode="llm_with_fallback")
            artifacts = spec.get("_spec_builder_artifacts", {})
            checks.append(
                self._check(
                    "qa_spec_builder_llm_fallback",
                    "spec",
                    "LLM fallback spec builder",
                    "pass" if artifacts.get("fallback_used") else "warning",
                    "LLM fallback path returned a rule-based spec." if artifacts.get("fallback_used") else "LLM fallback path did not report fallback.",
                    {"fallback_used": artifacts.get("fallback_used"), "provider": artifacts.get("provider")},
                )
            )
        except Exception as exc:
            checks.append(self._check("qa_spec_builder_llm_fallback", "spec", "LLM fallback spec builder", "warning", str(exc), {"exception": repr(exc)}))
        return checks

    def _template_library_smoke(self) -> list[dict[str, Any]]:
        checks = []
        try:
            from template_library import TemplateLibrary, TemplateLibraryError

            library = TemplateLibrary()
            templates = library.list_templates({})
            preview = library.instantiate("builtin_esp32_enclosure", {"outer_x": 90})
            try:
                library.instantiate("builtin_esp32_enclosure", {"outer_x": 1})
                invalid_rejected = False
            except TemplateLibraryError:
                invalid_rejected = True
            ok = len(templates) >= 4 and "90" in preview["prompt"] and invalid_rejected
            checks.append(
                self._check(
                    "qa_template_library",
                    "templates",
                    "Prompt template library",
                    "pass" if ok else "fail",
                    "Built-in templates list, preview, and validation work." if ok else "Template library smoke test returned unexpected data.",
                    {"template_count": len(templates), "preview_prompt": preview.get("prompt")},
                )
            )
        except Exception as exc:
            checks.append(self._check("qa_template_library", "templates", "Prompt template library", "fail", str(exc), {"exception": repr(exc)}))
        return checks

    def _manual_spec_edit_smoke(self) -> list[dict[str, Any]]:
        run_dir = self.runs_root / "qa_tmp_spec_editor"
        checks = []
        try:
            run_dir.mkdir(parents=True, exist_ok=True)
            spec = build_design_spec(
                "Create an enclosure 80 x 50 x 25 mm with 2 mm wall thickness.",
                ManufacturingConfig(),
                "electronics_enclosure",
                mode="rule_based",
            )
            spec.pop("_spec_builder_artifacts", None)
            (run_dir / "design_spec.json").write_text(json.dumps(spec, indent=2), encoding="utf-8")
            editor = DesignSpecEditor("qa_tmp_spec_editor", run_dir)
            valid = editor.validate_edits([{"path": "requirements.wall_thickness_mm", "value": 2.4}])
            invalid_path = editor.validate_edits([{"path": "requirements.nope", "value": 2.4}])
            negative = editor.validate_edits([{"path": "requirements.wall_thickness_mm", "value": -1}])
            ok = valid["status"] == "valid" and invalid_path["status"] == "invalid" and negative["status"] == "invalid"
            checks.append(
                self._check(
                    "qa_manual_spec_edit_validation",
                    "spec",
                    "Manual spec edit validation",
                    "pass" if ok else "fail",
                    "Manual spec editor accepts safe edits and rejects invalid paths/values." if ok else "Manual spec editor validation returned unexpected results.",
                    {"valid_status": valid["status"], "invalid_path_status": invalid_path["status"], "negative_status": negative["status"]},
                )
            )
        except Exception as exc:
            checks.append(self._check("qa_manual_spec_edit_validation", "spec", "Manual spec edit validation", "fail", str(exc), {"exception": repr(exc)}))
        finally:
            shutil.rmtree(run_dir, ignore_errors=True)
        return checks

    def _api_smoke(self, strict: bool) -> list[dict[str, Any]]:
        try:
            from fastapi.testclient import TestClient
            from main import app
        except Exception as exc:
            return [
                self._check(
                    "qa_api_smoke",
                    "api",
                    "FastAPI TestClient smoke tests",
                    "fail" if strict else "skipped",
                    "FastAPI TestClient is unavailable.",
                    {"exception": repr(exc), "hint": "pip install -r backend/requirements.txt"},
                )
            ]
        client = TestClient(app)
        checks = []
        endpoints = [
            ("GET", "/health", None),
            ("GET", "/api/runs", None),
            ("GET", "/api/doctor", None),
            ("GET", "/api/runs/tags", None),
            ("GET", "/api/setup/status", None),
            ("POST", "/api/spec/preview", {"prompt": "Create an enclosure 80 x 50 x 25 mm.", "part_type_hint": "electronics_enclosure"}),
        ]
        failures = []
        for method, path, payload in endpoints:
            response = client.request(method, path, json=payload)
            if response.status_code >= 400:
                failures.append({"method": method, "path": path, "status_code": response.status_code})
        checks.append(
            self._check(
                "qa_api_smoke",
                "api",
                "FastAPI TestClient smoke tests",
                "pass" if not failures else "fail",
                "FastAPI smoke endpoints responded successfully." if not failures else f"{len(failures)} API smoke endpoint(s) failed.",
                {"failures": failures},
            )
        )
        return checks

    def _cad_smoke(self, strict: bool, skip_cad: bool, keep_test_runs: bool) -> list[dict[str, Any]]:
        if skip_cad:
            return [self._check("qa_cad_generation_sample", "cad", "Sample CAD generation", "skipped", "CAD smoke test was skipped by option.")]
        try:
            importlib.import_module("build123d")
        except Exception as exc:
            return [
                self._check(
                    "qa_cad_generation_sample",
                    "cad",
                    "Sample CAD generation",
                    "fail" if strict else "skipped",
                    "build123d is not installed.",
                    {"exception": repr(exc), "hint": "pip install build123d"},
                )
            ]
        checks = []
        try:
            from cad_runner import create_run_from_spec, read_run
            from manufacturing_readiness import ManufacturingReadinessChecker
            from project_manager import ProjectManager
            from reviewer import generate_review

            spec = build_design_spec(
                "Create an ESP32 enclosure 80 x 50 x 25 mm. Wall thickness 2 mm. Add four M3 mounting holes.",
                ManufacturingConfig(),
                "electronics_enclosure",
                mode="rule_based",
            )
            spec.pop("_spec_builder_artifacts", None)
            result = create_run_from_spec(
                spec,
                ManufacturingConfig().model_dump(),
                "QA smoke test electronics enclosure",
                metadata={"creation_mode": "qa_smoke_test", "qa_test": True},
                auto_review=False,
            )
            run_id = result["run_id"]
            self.created_test_runs.append(run_id)
            run_dir = self.runs_root / run_id
            write_annotations(run_dir, {"tags": ["qa", "smoke-test"], "notes": "Generated by backend/run_qa.py."}, run_id)
            run = read_run(run_id)
            files_ok = all(run.get("available_files", {}).get(name) for name in ["model.stl", "model.step"])
            checks.append(
                self._check(
                    "qa_cad_generation_sample",
                    "cad",
                    "Sample CAD generation",
                    "pass" if files_ok and result["validation_report"].get("status") == "success" else "fail",
                    "Sample CAD run generated STEP/STL and validation report." if files_ok else "Sample CAD run did not produce expected STEP/STL files.",
                    {"run_id": run_id, "available_files": run.get("available_files", {})},
                )
            )
            review = generate_review(run_id, run_dir, mode="rule_based")
            readiness = ManufacturingReadinessChecker(run_id, run_dir).run(save=False)
            checks.append(self._check("qa_review_sample", "review", "Rule-based review on sample", "pass" if review.get("status") else "fail", "Rule-based review completed.", {"status": review.get("status")}))
            checks.append(self._check("qa_readiness_sample", "readiness", "Readiness on sample", "pass" if readiness.get("status") and "score" in readiness else "fail", "Readiness check returned status and score.", {"status": readiness.get("status"), "score": readiness.get("score")}))
            project = ProjectManager().create_project("QA smoke project", "Temporary QA project.", [run_id], tags=["qa"])
            self.created_test_projects.append(project["project_id"])
            manifest = ProjectManager().create_export(project["project_id"], {"run_id": run_id, "package_name": "qa_smoke_export"})
            checks.append(self._check("qa_project_export_sample", "project", "Project export on sample", "pass" if manifest.get("included_files") else "fail", "Project export manifest was created.", {"project_id": project["project_id"], "export_id": manifest.get("export_id")}))
        except Exception as exc:
            checks.append(self._check("qa_cad_generation_sample", "cad", "Sample CAD generation", "fail", str(exc), {"exception": repr(exc)}))
        return checks

    def _frontend_checks(self, strict: bool, skip_frontend: bool) -> list[dict[str, Any]]:
        if skip_frontend:
            return [self._check("qa_frontend_checks", "frontend", "Frontend checks", "skipped", "Frontend checks were skipped by option.")]
        package_json = self.project_root / "frontend" / "package.json"
        node_modules = self.project_root / "frontend" / "node_modules"
        if not package_json.exists():
            return [self._check("qa_frontend_package", "frontend", "Frontend package", "fail", "frontend/package.json is missing.")]
        if not node_modules.exists():
            return [
                self._check(
                    "qa_frontend_dependencies",
                    "frontend",
                    "Frontend dependencies",
                    "fail" if strict else "skipped",
                    "frontend/node_modules is missing.",
                    {"hint": "cd frontend && npm install"},
                )
            ]
        checks = []
        checks.append(self._subprocess_check("qa_frontend_typecheck", "frontend", "Frontend TypeScript", ["npx", "tsc", "--noEmit"], FRONTEND_ROOT))
        checks.append(self._subprocess_check("qa_frontend_build", "frontend", "Frontend production build", ["npm", "run", "build"], FRONTEND_ROOT))
        return checks

    def _subprocess_check(self, check_id: str, category: str, label: str, command: list[str], cwd: Path) -> dict[str, Any]:
        try:
            completed = subprocess.run(command, cwd=cwd, capture_output=True, text=True, timeout=180, check=False)
            return self._check(
                check_id,
                category,
                label,
                "pass" if completed.returncode == 0 else "fail",
                f"{' '.join(command)} exited with {completed.returncode}.",
                {"stdout_tail": completed.stdout[-2000:], "stderr_tail": completed.stderr[-2000:]},
            )
        except Exception as exc:
            return self._check(check_id, category, label, "fail", str(exc), {"exception": repr(exc)})

    def _cleanup_test_artifacts(self) -> None:
        for run_id in self.created_test_runs:
            shutil.rmtree(self.runs_root / run_id, ignore_errors=True)
        for project_id in self.created_test_projects:
            project_dir = self.projects_root / project_id
            shutil.rmtree(project_dir, ignore_errors=True)
            zip_path = self.projects_root / f"{project_id}.zip"
            if zip_path.exists():
                zip_path.unlink()

    def _check(
        self,
        check_id: str,
        category: str,
        label: str,
        status: str,
        message: str,
        details: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return {
            "id": check_id,
            "category": category,
            "label": label,
            "status": status,
            "message": message,
            "details": details or {},
        }

    def _doctor_status(self, status: Any, strict: bool) -> str:
        if status == "pass":
            return "pass"
        if strict and status == "fail":
            return "fail"
        return "warning"

    def _totals(self, checks: list[dict[str, Any]]) -> dict[str, int]:
        return {status: len([check for check in checks if check["status"] == status]) for status in ["pass", "warning", "fail", "skipped"]}

    def _overall_status(self, checks: list[dict[str, Any]]) -> str:
        if any(check["status"] == "fail" for check in checks):
            return "fail"
        if any(check["status"] in {"warning", "skipped"} for check in checks):
            return "warning"
        return "pass"

    def _summary(self, status: str, totals: dict[str, int]) -> str:
        if status == "pass":
            return "All QA checks passed."
        if status == "fail":
            return f"{totals['fail']} QA check(s) failed."
        return f"Core QA completed with {totals['warning']} warning(s) and {totals['skipped']} skipped check(s)."
