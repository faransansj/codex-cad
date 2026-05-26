import json
import re
import shutil
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from manufacturing_readiness import ManufacturingReadinessChecker, read_readiness_report
from readiness_resolver import read_applied_readiness_fixes, read_readiness_fix_suggestions
from run_annotations import read_annotations
from spec_editor import read_manual_override_plan


PROJECT_ROOT = Path(__file__).resolve().parents[1]
HARNESS_ROOT = PROJECT_ROOT / "cad_harness"
RUNS_ROOT = HARNESS_ROOT / "runs"
PROJECTS_ROOT = HARNESS_ROOT / "projects"
RUN_ID_PATTERN = re.compile(r"^run_\d{3,}$")
PROJECT_ID_PATTERN = re.compile(r"^project_\d{3,}$")
EXPORT_ID_PATTERN = re.compile(r"^export_\d{3,}$")
EXPORT_FILENAMES = [
    "model.step",
    "model.stl",
    "full_model.step",
    "full_model.stl",
    "base.step",
    "base.stl",
    "lid.step",
    "lid.stl",
]
REPORT_FILENAMES = [
    "design_spec.json",
    "manufacturing_config.json",
    "validation_report.json",
    "manufacturing_readiness_report.json",
    "review_report.json",
    "latest_comparison_report.json",
    "confirmed_dimensions.json",
    "reference_analysis.json",
    "spec_suggestions.json",
    "applied_spec_suggestions.json",
    "manual_override_plan.json",
    "run_annotations.json",
]


class ProjectError(ValueError):
    pass


class ProjectManager:
    def __init__(self) -> None:
        PROJECTS_ROOT.mkdir(parents=True, exist_ok=True)
        RUNS_ROOT.mkdir(parents=True, exist_ok=True)

    def create_project(
        self,
        name: str,
        description: str = "",
        run_ids: list[str] | None = None,
        tags: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        run_ids = self._valid_existing_runs(run_ids or [])
        project_id = self._next_project_id()
        now = _now()
        project = {
            "project_id": project_id,
            "name": name.strip() or project_id,
            "description": description.strip(),
            "created_at": now,
            "updated_at": now,
            "run_ids": run_ids,
            "selected_run_id": None,
            "selected_reason": "",
            "tags": tags or [],
            "metadata": metadata or {"status": "active"},
        }
        self._project_dir(project_id).mkdir(parents=True, exist_ok=False)
        self._write_project(project)
        return project

    def list_projects(self) -> list[dict[str, Any]]:
        projects: list[dict[str, Any]] = []
        for path in sorted(PROJECTS_ROOT.iterdir()) if PROJECTS_ROOT.exists() else []:
            if not path.is_dir() or not PROJECT_ID_PATTERN.fullmatch(path.name):
                continue
            project = self._read_project(path.name)
            projects.append(
                {
                    "project_id": project.get("project_id"),
                    "name": project.get("name"),
                    "description": project.get("description"),
                    "run_count": len(project.get("run_ids", [])),
                    "selected_run_id": project.get("selected_run_id"),
                    **self._selected_readiness_summary(project),
                    "updated_at": project.get("updated_at"),
                    "tags": project.get("tags", []),
                }
            )
        return projects

    def read_project(self, project_id: str, include_runs: bool = True) -> dict[str, Any]:
        project = self._read_project(project_id)
        project = {
            **project,
            **self._selected_readiness_summary(project),
            "latest_readiness_report": self._selected_readiness_report(project),
        }
        if include_runs:
            project = {**project, "runs": [run_summary(run_id) for run_id in project.get("run_ids", [])]}
        return project

    def update_project(self, project_id: str, patch: dict[str, Any]) -> dict[str, Any]:
        project = self._read_project(project_id)
        for key in ["name", "description", "selected_reason"]:
            if key in patch and patch[key] is not None:
                project[key] = str(patch[key])
        if "tags" in patch and patch["tags"] is not None:
            project["tags"] = [str(item).strip() for item in patch["tags"] if str(item).strip()]
        if "metadata" in patch and patch["metadata"] is not None:
            if not isinstance(patch["metadata"], dict):
                raise ProjectError("metadata must be an object.")
            project["metadata"] = patch["metadata"]
        if "selected_run_id" in patch and patch["selected_run_id"] is not None:
            selected = self._valid_run_id(str(patch["selected_run_id"]))
            if selected not in project.get("run_ids", []):
                raise ProjectError("selected_run_id must belong to the project.")
            project["selected_run_id"] = selected
        self._touch(project)
        self._write_project(project)
        return project

    def add_runs(self, project_id: str, run_ids: list[str]) -> dict[str, Any]:
        project = self._read_project(project_id)
        existing = list(project.get("run_ids", []))
        for run_id in self._valid_existing_runs(run_ids):
            if run_id not in existing:
                existing.append(run_id)
        project["run_ids"] = existing
        self._touch(project)
        self._write_project(project)
        return self.read_project(project_id)

    def remove_run(self, project_id: str, run_id: str) -> dict[str, Any]:
        project = self._read_project(project_id)
        run_id = self._valid_run_id(run_id)
        project["run_ids"] = [item for item in project.get("run_ids", []) if item != run_id]
        if project.get("selected_run_id") == run_id:
            project["selected_run_id"] = None
            project["selected_reason"] = ""
        self._touch(project)
        self._write_project(project)
        return self.read_project(project_id)

    def set_selected_run(self, project_id: str, run_id: str, reason: str = "") -> dict[str, Any]:
        project = self._read_project(project_id)
        run_id = self._valid_run_id(run_id)
        if run_id not in project.get("run_ids", []):
            raise ProjectError("Selected run must belong to the project.")
        project["selected_run_id"] = run_id
        project["selected_reason"] = reason
        self._touch(project)
        self._write_project(project)
        return project

    def readiness_check(self, project_id: str, run_id: str | None = None, save: bool = True) -> dict[str, Any]:
        project = self._read_project(project_id)
        target_run_id = run_id or project.get("selected_run_id")
        if not target_run_id:
            raise ProjectError("run_id is required because this project has no selected_run_id.")
        target_run_id = self._valid_run_id(target_run_id)
        if target_run_id not in project.get("run_ids", []):
            raise ProjectError("Readiness run_id must belong to the project.")
        run_dir = run_dir_for(target_run_id)
        if not run_dir.exists():
            raise ProjectError("Run folder does not exist.")
        checker = ManufacturingReadinessChecker(
            target_run_id,
            run_dir,
            project_id=project_id,
            project_dir=self._project_dir(project_id),
            project=project,
        )
        return checker.run(save=save)

    def project_ids_for_run(self, run_id: str) -> list[str]:
        run_id = self._valid_run_id(run_id)
        ids: list[str] = []
        for project in self.list_projects():
            full = self._read_project(project["project_id"])
            if run_id in full.get("run_ids", []):
                ids.append(project["project_id"])
        return ids

    def lineage(self, project_id: str) -> dict[str, Any]:
        project = self._read_project(project_id)
        run_ids = set(project.get("run_ids", []))
        children: dict[str, list[str]] = {run_id: [] for run_id in run_ids}
        nodes: list[dict[str, Any]] = []
        edges: list[dict[str, Any]] = []
        warnings: list[str] = []
        for run_id in sorted(run_ids):
            summary = run_summary(run_id)
            created_from = summary.get("created_from")
            if created_from in run_ids:
                children.setdefault(created_from, []).append(run_id)
                edges.append({"source": created_from, "target": run_id, "relationship": summary.get("creation_mode")})
        for run_id in sorted(run_ids):
            summary = run_summary(run_id)
            node = {
                "run_id": run_id,
                "created_from": summary.get("created_from"),
                "creation_mode": summary.get("creation_mode"),
                "review_status": summary.get("review_status"),
                "validation_status": summary.get("status"),
                "has_references": summary.get("has_references", False),
                "has_reference_analysis": summary.get("has_reference_analysis", False),
                "has_confirmed_dimensions": summary.get("has_confirmed_dimensions", False),
                "has_spec_suggestions": summary.get("has_spec_suggestions", False),
                "has_applied_spec_suggestions": summary.get("has_applied_spec_suggestions", False),
                "has_manual_override_plan": summary.get("has_manual_override_plan", False),
                "comparison_count": summary.get("comparison_count", 0),
                "children": sorted(children.get(run_id, [])),
            }
            if node["created_from"] and node["created_from"] not in run_ids:
                warnings.append(f"{run_id} was created from {node['created_from']}, which is not in this project.")
            nodes.append(node)
        root_runs = [node["run_id"] for node in nodes if not node["created_from"] or node["created_from"] not in run_ids]
        report = {
            "project_id": project_id,
            "root_runs": root_runs,
            "nodes": nodes,
            "edges": edges,
            "warnings": warnings,
            "errors": [],
        }
        (self._project_dir(project_id) / "lineage.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        return report

    def create_export(self, project_id: str, request: dict[str, Any]) -> dict[str, Any]:
        project = self._read_project(project_id)
        run_id = request.get("run_id") or project.get("selected_run_id")
        if not run_id:
            raise ProjectError("run_id is required because this project has no selected_run_id.")
        run_id = self._valid_run_id(run_id)
        if run_id not in project.get("run_ids", []):
            raise ProjectError("Export run_id must belong to the project.")
        run_dir = run_dir_for(run_id)
        if not run_dir.exists():
            raise ProjectError("Run folder does not exist.")

        readiness = read_readiness_report(run_dir)
        if not readiness:
            readiness = self.readiness_check(project_id, run_id, save=True)

        export_id = self._next_export_id(project_id)
        exports_dir = self._project_dir(project_id) / "exports"
        export_dir = exports_dir / export_id
        export_dir.mkdir(parents=True, exist_ok=False)
        package_name = sanitize_package_name(request.get("package_name") or f"{project_id}_{run_id}_{export_id}")
        included: list[str] = []
        missing: list[str] = []

        def copy_file(src: Path, rel: str, optional: bool = True) -> None:
            if src.exists() and src.is_file():
                dst = export_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
                included.append(rel)
            elif optional:
                missing.append(rel)

        if request.get("include_reports", True):
            for filename in REPORT_FILENAMES:
                name = "comparison_report.json" if filename == "latest_comparison_report.json" else filename
                copy_file(run_dir / filename, name)
            if "run_annotations.json" not in included:
                annotation_path = export_dir / "run_annotations.json"
                annotation_path.write_text(json.dumps(read_annotations(run_dir, run_id), indent=2), encoding="utf-8")
                included.append("run_annotations.json")
                missing = [item for item in missing if item != "run_annotations.json"]
        else:
            for filename in ["design_spec.json", "manufacturing_config.json", "validation_report.json"]:
                copy_file(run_dir / filename, filename, optional=False)
        if request.get("include_source_code", True):
            copy_file(run_dir / "model.py", "model.py")
        if request.get("include_step", True) or request.get("include_stl", True):
            for filename in EXPORT_FILENAMES:
                if filename.endswith(".step") and not request.get("include_step", True):
                    continue
                if filename.endswith(".stl") and not request.get("include_stl", True):
                    continue
                copy_file(run_dir / "exports" / filename, filename)
        if request.get("include_renders", True):
            for path in sorted((run_dir / "renders").glob("*.png")) if (run_dir / "renders").exists() else []:
                copy_file(path, f"renders/{path.name}")
        if request.get("include_references", True):
            refs_dir = run_dir / "references"
            for path in sorted(refs_dir.iterdir()) if refs_dir.exists() else []:
                if path.is_file():
                    copy_file(path, f"references/{path.name}")
            copy_file(run_dir / "references.json", "references.json")

        summary = run_summary(run_id)
        annotations = read_annotations(run_dir, run_id)
        manifest = {
            "project_id": project_id,
            "project_name": project.get("name"),
            "run_id": run_id,
            "export_id": export_id,
            "created_at": _now(),
            "package_name": package_name,
            "included_files": sorted(included),
            "missing_optional_files": sorted(missing),
            "summary": {
                "part_type": summary.get("part_type"),
                "validation_status": summary.get("status"),
                "review_status": summary.get("review_status"),
                "annotations": annotations,
                "selected_template": summary.get("selected_template"),
                "manufacturing_readiness": {
                    "status": readiness.get("status"),
                    "score": readiness.get("score"),
                    "report_file": "manufacturing_readiness_report.json",
                },
            },
        }
        if readiness.get("status") == "fail":
            manifest.setdefault("warnings", []).append("Exported run has failing manufacturing readiness checks.")
        (export_dir / "export_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        (export_dir / "README_export.md").write_text(_export_readme(project, manifest), encoding="utf-8")
        manifest["included_files"] = sorted(set(manifest["included_files"] + ["export_manifest.json", "README_export.md"]))
        (export_dir / "export_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        zip_path = exports_dir / f"{export_id}.zip"
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as archive:
            for path in sorted(export_dir.rglob("*")):
                if path.is_file():
                    archive.write(path, path.relative_to(export_dir))
        return manifest

    def list_exports(self, project_id: str) -> list[dict[str, Any]]:
        exports_dir = self._project_dir(project_id) / "exports"
        out: list[dict[str, Any]] = []
        if not exports_dir.exists():
            return out
        for path in sorted(exports_dir.iterdir()):
            if not path.is_dir() or not EXPORT_ID_PATTERN.fullmatch(path.name):
                continue
            manifest = read_json(path / "export_manifest.json")
            if manifest:
                out.append(
                    {
                        "export_id": path.name,
                        "run_id": manifest.get("run_id"),
                        "created_at": manifest.get("created_at"),
                        "package_name": manifest.get("package_name"),
                        "zip_exists": (exports_dir / f"{path.name}.zip").exists(),
                    }
                )
        return out

    def read_export(self, project_id: str, export_id: str) -> dict[str, Any]:
        export_id = self._valid_export_id(export_id)
        manifest = read_json(self._project_dir(project_id) / "exports" / export_id / "export_manifest.json")
        if not manifest:
            raise ProjectError("Export manifest not found.")
        return manifest

    def export_zip_path(self, project_id: str, export_id: str) -> Path:
        export_id = self._valid_export_id(export_id)
        path = (self._project_dir(project_id) / "exports" / f"{export_id}.zip").resolve()
        exports_dir = (self._project_dir(project_id) / "exports").resolve()
        if exports_dir not in path.parents or not path.exists():
            raise ProjectError("Export ZIP not found.")
        return path

    def _selected_readiness_report(self, project: dict[str, Any]) -> dict[str, Any] | None:
        selected = project.get("selected_run_id")
        if not selected:
            return None
        return read_readiness_report(run_dir_for(selected))

    def _selected_readiness_summary(self, project: dict[str, Any]) -> dict[str, Any]:
        selected = project.get("selected_run_id")
        report = self._selected_readiness_report(project)
        return {
            "selected_run_readiness_status": report.get("status") if report else None,
            "selected_run_readiness_score": report.get("score") if report else None,
            "selected_run_has_readiness_fix_suggestions": bool(
                selected and read_readiness_fix_suggestions(run_dir_for(selected))
            ),
            "selected_run_has_applied_readiness_fixes": bool(selected and read_applied_readiness_fixes(run_dir_for(selected))),
        }

    def _next_project_id(self) -> str:
        max_number = 0
        for path in PROJECTS_ROOT.iterdir() if PROJECTS_ROOT.exists() else []:
            if path.is_dir() and PROJECT_ID_PATTERN.fullmatch(path.name):
                max_number = max(max_number, int(path.name.split("_", 1)[1]))
        return f"project_{max_number + 1:03d}"

    def _next_export_id(self, project_id: str) -> str:
        exports_dir = self._project_dir(project_id) / "exports"
        exports_dir.mkdir(parents=True, exist_ok=True)
        max_number = 0
        for path in exports_dir.iterdir():
            name = path.stem if path.is_file() and path.suffix == ".zip" else path.name
            if EXPORT_ID_PATTERN.fullmatch(name):
                max_number = max(max_number, int(name.split("_", 1)[1]))
        return f"export_{max_number + 1:03d}"

    def _project_dir(self, project_id: str) -> Path:
        project_id = self._valid_project_id(project_id)
        path = (PROJECTS_ROOT / project_id).resolve()
        if PROJECTS_ROOT.resolve() not in path.parents:
            raise ProjectError("Invalid project path.")
        return path

    def _read_project(self, project_id: str) -> dict[str, Any]:
        path = self._project_dir(project_id) / "project.json"
        if not path.exists():
            raise FileNotFoundError(project_id)
        return read_json(path)

    def _write_project(self, project: dict[str, Any]) -> None:
        (self._project_dir(project["project_id"]) / "project.json").write_text(
            json.dumps(project, indent=2, ensure_ascii=False), encoding="utf-8"
        )

    def _touch(self, project: dict[str, Any]) -> None:
        project["updated_at"] = _now()

    def _valid_project_id(self, project_id: str) -> str:
        if not PROJECT_ID_PATTERN.fullmatch(project_id):
            raise ProjectError("Invalid project_id.")
        return project_id

    def _valid_export_id(self, export_id: str) -> str:
        if not EXPORT_ID_PATTERN.fullmatch(export_id):
            raise ProjectError("Invalid export_id.")
        return export_id

    def _valid_run_id(self, run_id: str) -> str:
        if not RUN_ID_PATTERN.fullmatch(run_id):
            raise ProjectError("Invalid run_id.")
        return run_id

    def _valid_existing_runs(self, run_ids: list[str]) -> list[str]:
        out: list[str] = []
        for run_id in run_ids:
            safe = self._valid_run_id(str(run_id).strip())
            if not run_dir_for(safe).exists():
                raise ProjectError(f"Run does not exist: {safe}")
            if safe not in out:
                out.append(safe)
        return out


def run_dir_for(run_id: str) -> Path:
    return RUNS_ROOT / run_id


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def run_summary(run_id: str) -> dict[str, Any]:
    run_dir = run_dir_for(run_id)
    validation = read_json(run_dir / "validation_report.json")
    metadata = read_json(run_dir / "run_metadata.json")
    review = read_json(run_dir / "review_report.json")
    references = read_json(run_dir / "references.json").get("references", [])
    readiness = read_readiness_report(run_dir)
    readiness_fix_suggestions = read_readiness_fix_suggestions(run_dir)
    applied_readiness_fixes = read_applied_readiness_fixes(run_dir)
    manual_override_plan = read_manual_override_plan(run_dir)
    annotations = read_annotations(run_dir, run_id)
    template_usage = read_json(run_dir / "template_usage.json")
    return {
        "run_id": run_id,
        "status": validation.get("status", "unknown"),
        "part_type": validation.get("part_type"),
        "selected_template": validation.get("selected_template"),
        "review_status": review.get("status", "not_reviewed"),
        "creation_mode": metadata.get("creation_mode"),
        "created_from": metadata.get("created_from"),
        "has_references": bool(references),
        "has_reference_analysis": (run_dir / "reference_analysis.json").exists(),
        "has_confirmed_dimensions": (run_dir / "confirmed_dimensions.json").exists(),
        "has_spec_suggestions": (run_dir / "spec_suggestions.json").exists(),
        "has_applied_spec_suggestions": (run_dir / "applied_spec_suggestions.json").exists(),
        "comparison_count": len(list((run_dir / "comparisons").glob("*.json"))) if (run_dir / "comparisons").exists() else 0,
        "manufacturing_readiness_status": readiness.get("status") if readiness else None,
        "manufacturing_readiness_score": readiness.get("score") if readiness else None,
        "has_readiness_fix_suggestions": readiness_fix_suggestions is not None,
        "has_applied_readiness_fixes": applied_readiness_fixes is not None,
        "has_manual_override_plan": manual_override_plan is not None,
        "annotations": annotations,
        "display_name": annotations.get("display_name", ""),
        "tags": annotations.get("tags", []),
        "favorite": annotations.get("favorite", False),
        "archived": annotations.get("archived", False),
        "candidate_status": annotations.get("candidate_status", "none"),
        "template_usage": template_usage or None,
        "template_id": template_usage.get("template_id") if template_usage else None,
        "template_name": template_usage.get("template_name") if template_usage else None,
    }


def sanitize_package_name(value: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", value).strip("._-")
    return safe or "cad_export"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _export_readme(project: dict[str, Any], manifest: dict[str, Any]) -> str:
    summary = manifest.get("summary", {})
    readiness = summary.get("manufacturing_readiness") or {}
    files = "\n".join(f"- {item}" for item in manifest.get("included_files", []))
    missing = "\n".join(f"- {item}" for item in manifest.get("missing_optional_files", [])) or "- none"
    notes = []
    if "confirmed_dimensions.json" in manifest.get("included_files", []):
        notes.append("Confirmed dimensions are included.")
    if "references.json" in manifest.get("included_files", []):
        notes.append("Reference metadata/files are included.")
    return (
        f"# {project.get('name')} Export\n\n"
        f"- Project ID: {manifest.get('project_id')}\n"
        f"- Run ID: {manifest.get('run_id')}\n"
        f"- Part type: {summary.get('part_type')}\n"
        f"- Validation status: {summary.get('validation_status')}\n"
        f"- Review status: {summary.get('review_status')}\n\n"
        f"- Manufacturing readiness: {readiness.get('status', 'missing')} ({readiness.get('score', 'n/a')})\n\n"
        "## Included Files\n\n"
        f"{files}\n\n"
        "## Missing Optional Files\n\n"
        f"{missing}\n\n"
        "## Notes\n\n"
        f"{' '.join(notes) if notes else 'No additional reference or confirmed-dimension notes.'}\n\n"
        "Exported CAD should be checked before manufacturing.\n"
    )
