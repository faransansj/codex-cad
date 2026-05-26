import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from cad_templates import get_template, supported_part_types
from dimension_confirmation import DimensionConfirmationManager, read_confirmed_dimensions
from manufacturing_readiness import read_readiness_report
from reference_analyzer import read_analysis as read_reference_analysis
from reference_manager import (
    copy_references,
    create_references_json,
    design_spec_reference_summary,
    read_references,
)
from run_annotations import annotation_search_text, read_annotations
from project_manager import ProjectManager
from renderer import RENDER_FILENAMES, render_run
from reviewer import generate_review, read_review
from run_comparator import list_comparison_reports, read_latest_comparison
from readiness_resolver import read_applied_readiness_fixes, read_readiness_fix_suggestions
from spec_editor import read_manual_override_plan
from schemas import ManufacturingConfig
from spec_builder import ARTIFACTS_KEY, build_design_spec
from spec_suggester import read_applied_spec_suggestions, read_spec_suggestions
from validator import validate_run


PROJECT_ROOT = Path(__file__).resolve().parents[1]
HARNESS_ROOT = PROJECT_ROOT / "cad_harness"
RUNS_ROOT = HARNESS_ROOT / "runs"
CONFIG_PATH = HARNESS_ROOT / "manufacturing_config.json"
RUN_ID_PATTERN = re.compile(r"^run_\d{3,}$")
EXPORT_FILENAMES = {
    "model.stl",
    "model.step",
    "full_model.stl",
    "full_model.step",
    "base.stl",
    "base.step",
    "lid.stl",
    "lid.step",
}


def ensure_storage() -> None:
    RUNS_ROOT.mkdir(parents=True, exist_ok=True)


def default_config() -> ManufacturingConfig:
    return ManufacturingConfig()


def load_config() -> ManufacturingConfig:
    if not CONFIG_PATH.exists():
        config = default_config()
        save_config(config)
        return config
    return ManufacturingConfig.model_validate_json(CONFIG_PATH.read_text(encoding="utf-8"))


def save_config(config: ManufacturingConfig) -> ManufacturingConfig:
    HARNESS_ROOT.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(config.model_dump_json(indent=2), encoding="utf-8")
    return config


def sanitize_run_id(run_id: str) -> str:
    if not RUN_ID_PATTERN.fullmatch(run_id):
        raise ValueError("Invalid run_id.")
    return run_id


def get_run_dir(run_id: str) -> Path:
    safe_run_id = sanitize_run_id(run_id)
    run_dir = (RUNS_ROOT / safe_run_id).resolve()
    if RUNS_ROOT.resolve() not in run_dir.parents:
        raise ValueError("Invalid run path.")
    return run_dir


def _next_run_id() -> str:
    ensure_storage()
    max_number = 0
    for path in RUNS_ROOT.iterdir():
        if path.is_dir() and RUN_ID_PATTERN.fullmatch(path.name):
            max_number = max(max_number, int(path.name.split("_", 1)[1]))
    return f"run_{max_number + 1:03d}"


def _write_json(path: Path, data: dict[str, Any]) -> None:
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _attach_render_report(run_dir: Path, report: dict[str, Any]) -> dict[str, Any]:
    if report.get("status") != "success":
        report.update({"renders": {}, "render_status": "skipped", "render_warnings": []})
        _write_json(run_dir / "validation_report.json", report)
        return report

    render_report = render_run(run_dir)
    report["renders"] = render_report.get("renders", {})
    report["render_status"] = render_report.get("render_status", "failed")
    report["render_warnings"] = render_report.get("render_warnings", [])
    if render_report.get("renderer_message"):
        report["renderer_message"] = render_report["renderer_message"]
    if report["render_status"] != "success":
        report["warnings"].extend(report["render_warnings"])
    _write_json(run_dir / "validation_report.json", report)
    return report


def _available_renders(run_dir: Path) -> dict[str, str]:
    renders: dict[str, str] = {}
    for view, filename in RENDER_FILENAMES.items():
        if (run_dir / "renders" / filename).exists():
            renders[view] = f"renders/{filename}"
    return renders


def _available_export_files(run_dir: Path) -> dict[str, bool | str | None]:
    exports_dir = run_dir / "exports"
    files: dict[str, bool | str | None] = {
        "step": (exports_dir / "model.step").exists(),
        "stl": (exports_dir / "model.stl").exists(),
        "model_py": (run_dir / "model.py").exists(),
        "model_py_path": "model.py" if (run_dir / "model.py").exists() else None,
    }
    for filename in sorted(EXPORT_FILENAMES):
        key = filename.replace(".", "_")
        files[key] = (exports_dir / filename).exists()
    return files


def _available_file_names(run_dir: Path) -> dict[str, bool]:
    exports_dir = run_dir / "exports"
    return {filename: (exports_dir / filename).exists() for filename in sorted(EXPORT_FILENAMES)}


def create_run(
    prompt: str,
    manufacturing_config: ManufacturingConfig | None = None,
    part_type_hint: str | None = None,
    auto_review: bool = False,
    review_mode: str = "rule_based",
    timeout_seconds: int = 60,
    references: list[dict[str, Any]] | None = None,
    reference_files: list[tuple[str, bytes]] | None = None,
    spec_builder_mode: str = "rule_based",
    reference_analysis: dict[str, Any] | None = None,
) -> dict[str, Any]:
    ensure_storage()
    config = manufacturing_config or load_config()
    config_dict = config.model_dump()
    design_spec = build_design_spec(
        prompt,
        config,
        part_type_hint,
        references={"references": references} if references else None,
        reference_analysis=reference_analysis,
        mode=spec_builder_mode,
    )
    return create_run_from_spec(
        design_spec,
        config_dict,
        prompt,
        metadata={"creation_mode": "new"},
        auto_review=auto_review,
        review_mode=review_mode,
        timeout_seconds=timeout_seconds,
        references=references,
        reference_files=reference_files,
    )


def create_run_from_spec(
    design_spec: dict[str, Any],
    manufacturing_config: ManufacturingConfig | dict[str, Any],
    prompt: str,
    metadata: dict[str, Any] | None = None,
    auto_review: bool = False,
    review_mode: str = "rule_based",
    timeout_seconds: int = 60,
    references: list[dict[str, Any]] | None = None,
    reference_files: list[tuple[str, bytes]] | None = None,
    copy_assets_from_run_dir: Path | None = None,
) -> dict[str, Any]:
    ensure_storage()
    run_id = _next_run_id()
    run_dir = RUNS_ROOT / run_id
    run_dir.mkdir(parents=False, exist_ok=False)

    spec_builder_artifacts = design_spec.pop(ARTIFACTS_KEY, None) if isinstance(design_spec, dict) else None
    if isinstance(manufacturing_config, ManufacturingConfig):
        config_dict = manufacturing_config.model_dump()
    else:
        config_dict = manufacturing_config

    part_type = design_spec.get("part_type", "")
    template = get_template(part_type)
    selected_template = part_type if template else None

    persisted_references: list[dict[str, Any]] = []
    if reference_files:
        from reference_manager import save_reference_files

        try:
            persisted_references = save_reference_files(run_dir, reference_files, references)
        except Exception:
            import shutil

            shutil.rmtree(run_dir, ignore_errors=True)
            raise
        create_references_json(run_dir, persisted_references)
    elif references:
        refs_dir = run_dir / "references"
        refs_dir.mkdir(parents=True, exist_ok=True)
        create_references_json(run_dir, references)
        persisted_references = references
    elif copy_assets_from_run_dir:
        persisted_references = copy_references(copy_assets_from_run_dir, run_dir)

    if persisted_references:
        design_spec = {**design_spec, "references": design_spec_reference_summary(persisted_references)}

    if copy_assets_from_run_dir:
        _copy_reference_analysis(copy_assets_from_run_dir, run_dir, run_id)
        _copy_confirmed_dimensions(copy_assets_from_run_dir, run_dir, run_id)
        _copy_spec_suggestion_files(copy_assets_from_run_dir, run_dir, run_id)

    (run_dir / "prompt.txt").write_text(prompt, encoding="utf-8")
    _write_json(run_dir / "manufacturing_config.json", config_dict)
    _write_json(run_dir / "design_spec.json", design_spec)
    if spec_builder_artifacts:
        _write_spec_builder_report(run_dir, run_id, spec_builder_artifacts)
    _write_json(
        run_dir / "run_metadata.json",
        {
            "run_id": run_id,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "creation_mode": "new",
            **(metadata or {}),
        },
    )
    _write_json(run_dir / "metadata.json", json.loads((run_dir / "run_metadata.json").read_text(encoding="utf-8")))

    if not template:
        supported = ", ".join(supported_part_types())
        error = f"Unsupported part_type '{part_type}'. Supported part types: {supported}."
        execution = {
            "returncode": -1,
            "stdout": "",
            "stderr": error,
            "timeout_seconds": timeout_seconds,
            "timed_out": False,
            "skipped": True,
        }
        report = validate_run(
            run_id,
            run_dir,
            design_spec,
            config_dict,
            execution,
            selected_template,
            pre_errors=[error],
        )
        report = _attach_render_report(run_dir, report)
        review_report = generate_review(run_id, run_dir, mode=review_mode) if auto_review else None
        return {
            "run_id": run_id,
            "run_dir": run_dir,
            "design_spec": design_spec,
            "validation_report": report,
            "review_report": review_report,
        }

    model_code = template(design_spec, config_dict)
    (run_dir / "model.py").write_text(model_code, encoding="utf-8")

    try:
        completed = subprocess.run(
            [sys.executable, "model.py"],
            cwd=run_dir,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
        execution = {
            "returncode": completed.returncode,
            "stdout": completed.stdout,
            "stderr": completed.stderr,
            "timeout_seconds": timeout_seconds,
            "timed_out": False,
        }
    except subprocess.TimeoutExpired as exc:
        execution = {
            "returncode": -1,
            "stdout": exc.stdout or "",
            "stderr": exc.stderr or "Generated model.py timed out.",
            "timeout_seconds": timeout_seconds,
            "timed_out": True,
        }

    report = validate_run(run_id, run_dir, design_spec, config_dict, execution, selected_template)
    report = _attach_render_report(run_dir, report)
    review_report = generate_review(run_id, run_dir, mode=review_mode) if auto_review else None
    return {
        "run_id": run_id,
        "run_dir": run_dir,
        "design_spec": design_spec,
        "validation_report": report,
        "review_report": review_report,
    }


def list_runs(filters: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    filters = filters or {}
    ensure_storage()
    runs: list[dict[str, Any]] = []
    for path in sorted(RUNS_ROOT.iterdir(), reverse=True):
        if not path.is_dir() or not RUN_ID_PATTERN.fullmatch(path.name):
            continue
        report_path = path / "validation_report.json"
        metadata_path = path / "run_metadata.json"
        prompt_path = path / "prompt.txt"
        status = "unknown"
        part_type = None
        selected_template = None
        renders: dict[str, str] = {}
        review_status = "not_reviewed"
        if report_path.exists():
            report = json.loads(report_path.read_text(encoding="utf-8"))
            status = report.get("status", "unknown")
            part_type = report.get("part_type")
            selected_template = report.get("selected_template")
            renders = report.get("renders") or _available_renders(path)
            if renders.get("exploded_iso"):
                renders = {"thumbnail": renders["exploded_iso"], **renders}
            elif renders.get("iso"):
                renders = {"thumbnail": renders["iso"], **renders}
        review = read_review(path)
        if review:
            review_status = review.get("status", "not_reviewed")
        created_at = None
        creation_mode = None
        created_from = None
        if metadata_path.exists():
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
            created_at = metadata.get("created_at")
            creation_mode = metadata.get("creation_mode")
            created_from = metadata.get("created_from")
        prompt = prompt_path.read_text(encoding="utf-8") if prompt_path.exists() else None
        references = read_references(path)
        first_reference_thumb: str | None = None
        if references:
            for ref in references:
                if (ref.get("type") or "") in {"image", "drawing", "sketch"}:
                    stored = (ref.get("stored_path") or "").split("/")[-1]
                    if stored and (path / "references" / stored).exists():
                        first_reference_thumb = f"references/{stored}"
                        break
        analysis_exists = (path / "reference_analysis.json").exists()
        confirmed_exists = (path / "confirmed_dimensions.json").exists()
        spec_suggestions_exists = (path / "spec_suggestions.json").exists()
        applied_spec_suggestions_exists = (path / "applied_spec_suggestions.json").exists()
        comparison_count = len(list_comparison_reports(path))
        project_ids = ProjectManager().project_ids_for_run(path.name)
        readiness = read_readiness_report(path)
        readiness_fix_suggestions = read_readiness_fix_suggestions(path)
        applied_readiness_fixes = read_applied_readiness_fixes(path)
        manual_override_plan = read_manual_override_plan(path)
        spec_builder_report = _read_json_or_none(path / "spec_builder_report.json")
        annotations = read_annotations(path, path.name)
        template_usage = _read_json_or_none(path / "template_usage.json")
        run = {
            "run_id": path.name,
            "status": status,
            "created_at": created_at,
            "prompt": prompt,
            "part_type": part_type,
            "selected_template": selected_template,
            "renders": renders,
            "review_status": review_status,
            "creation_mode": creation_mode,
            "created_from": created_from,
            "has_references": bool(references),
            "reference_count": len(references),
            "first_reference_thumb": first_reference_thumb,
            "has_reference_analysis": analysis_exists,
            "has_confirmed_dimensions": confirmed_exists,
            "has_spec_suggestions": spec_suggestions_exists,
            "has_applied_spec_suggestions": applied_spec_suggestions_exists,
            "comparison_count": comparison_count,
            "project_ids": project_ids,
            "manufacturing_readiness_status": readiness.get("status") if readiness else None,
            "manufacturing_readiness_score": readiness.get("score") if readiness else None,
            "has_readiness_fix_suggestions": readiness_fix_suggestions is not None,
            "has_applied_readiness_fixes": applied_readiness_fixes is not None,
            "has_manual_override_plan": manual_override_plan is not None,
            "spec_builder_mode": spec_builder_report.get("mode") if spec_builder_report else None,
            "spec_builder_fallback_used": spec_builder_report.get("fallback_used") if spec_builder_report else None,
            "annotations": annotations,
            "display_name": annotations.get("display_name", ""),
            "tags": annotations.get("tags", []),
            "favorite": annotations.get("favorite", False),
            "archived": annotations.get("archived", False),
            "candidate_status": annotations.get("candidate_status", "none"),
            "template_usage": template_usage,
            "template_id": template_usage.get("template_id") if template_usage else None,
            "template_name": template_usage.get("template_name") if template_usage else None,
        }
        if _run_matches_filters(run, filters):
            runs.append(run)
    return runs


def read_run(run_id: str) -> dict[str, Any]:
    run_dir = get_run_dir(run_id)
    if not run_dir.exists():
        raise FileNotFoundError(run_id)
    result: dict[str, Any] = {"run_id": run_id}
    for name in ["manufacturing_config", "design_spec", "validation_report", "run_metadata"]:
        path = run_dir / f"{name}.json"
        result[name] = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    prompt_path = run_dir / "prompt.txt"
    result["prompt"] = prompt_path.read_text(encoding="utf-8") if prompt_path.exists() else None
    result["files"] = _available_export_files(run_dir)
    result["available_files"] = _available_file_names(run_dir)
    result["renders"] = _available_renders(run_dir)
    result["model_py_path"] = result["files"]["model_py_path"]
    annotations = read_annotations(run_dir, run_id)
    result["annotations"] = annotations
    result["display_name"] = annotations.get("display_name", "")
    result["tags"] = annotations.get("tags", [])
    result["favorite"] = annotations.get("favorite", False)
    result["archived"] = annotations.get("archived", False)
    result["candidate_status"] = annotations.get("candidate_status", "none")
    template_usage = _read_json_or_none(run_dir / "template_usage.json")
    result["template_usage"] = template_usage
    result["template_id"] = template_usage.get("template_id") if template_usage else None
    result["template_name"] = template_usage.get("template_name") if template_usage else None
    report = result.get("validation_report") or {}
    result["parts"] = report.get("parts", [])
    result["review_report"] = read_review(run_dir)
    result["review_status"] = result["review_report"].get("status") if result["review_report"] else "not_reviewed"
    revision_path = run_dir / "revision_plan.json"
    result["revision_plan"] = json.loads(revision_path.read_text(encoding="utf-8")) if revision_path.exists() else None
    metadata = result.get("run_metadata") or {}
    result["creation_mode"] = metadata.get("creation_mode")
    result["created_from"] = metadata.get("created_from")
    result["child_revisions"] = _child_revisions(run_id)
    references = read_references(run_dir)
    result["references"] = references
    result["has_references"] = bool(references)
    refs_dir = run_dir / "references"
    if references and refs_dir.exists():
        available: dict[str, bool] = {}
        for ref in references:
            stored = (ref.get("stored_path") or "").split("/")[-1]
            if stored:
                available[stored] = (refs_dir / stored).exists()
        result["reference_files"] = available
    else:
        result["reference_files"] = {}
    analysis = read_reference_analysis(run_dir)
    result["reference_analysis"] = analysis
    result["has_reference_analysis"] = analysis is not None
    confirmed = read_confirmed_dimensions(run_dir)
    result["confirmed_dimensions"] = confirmed
    result["has_confirmed_dimensions"] = confirmed is not None
    result["dimension_uncertainties"] = DimensionConfirmationManager(run_id, run_dir).extract_uncertainties()[
        "uncertainties"
    ]
    spec_suggestions = read_spec_suggestions(run_dir)
    result["spec_suggestions"] = spec_suggestions
    result["has_spec_suggestions"] = spec_suggestions is not None
    applied_spec_suggestions = read_applied_spec_suggestions(run_dir)
    result["applied_spec_suggestions"] = applied_spec_suggestions
    result["has_applied_spec_suggestions"] = applied_spec_suggestions is not None
    result["available_comparisons"] = list_comparison_reports(run_dir)
    result["latest_comparison_report"] = read_latest_comparison(run_dir)
    result["project_ids"] = ProjectManager().project_ids_for_run(run_id)
    readiness = read_readiness_report(run_dir)
    result["manufacturing_readiness_report"] = readiness
    result["has_manufacturing_readiness"] = readiness is not None
    result["manufacturing_readiness_status"] = readiness.get("status") if readiness else None
    result["manufacturing_readiness_score"] = readiness.get("score") if readiness else None
    readiness_fix_suggestions = read_readiness_fix_suggestions(run_dir)
    result["readiness_fix_suggestions"] = readiness_fix_suggestions
    result["has_readiness_fix_suggestions"] = readiness_fix_suggestions is not None
    applied_readiness_fixes = read_applied_readiness_fixes(run_dir)
    result["applied_readiness_fixes"] = applied_readiness_fixes
    result["has_applied_readiness_fixes"] = applied_readiness_fixes is not None
    manual_override_plan = read_manual_override_plan(run_dir)
    result["manual_override_plan"] = manual_override_plan
    result["has_manual_override_plan"] = manual_override_plan is not None
    spec_builder_report = _read_json_or_none(run_dir / "spec_builder_report.json")
    result["spec_builder_report"] = spec_builder_report
    result["has_spec_builder_report"] = spec_builder_report is not None
    result["spec_builder_mode"] = spec_builder_report.get("mode") if spec_builder_report else None
    result["spec_builder_fallback_used"] = spec_builder_report.get("fallback_used") if spec_builder_report else None
    return result


def _run_matches_filters(run: dict[str, Any], filters: dict[str, Any]) -> bool:
    include_archived = _bool_filter(filters.get("archived"))
    if include_archived is not True and run.get("archived"):
        return False
    if _bool_filter(filters.get("favorite")) is True and not run.get("favorite"):
        return False
    for filter_key, run_key in [
        ("tag", "tags"),
        ("part_type", "part_type"),
        ("template", "selected_template"),
        ("validation_status", "status"),
        ("review_status", "review_status"),
        ("readiness_status", "manufacturing_readiness_status"),
        ("creation_mode", "creation_mode"),
        ("candidate_status", "candidate_status"),
        ("project_id", "project_ids"),
    ]:
        expected = filters.get(filter_key)
        if expected in {None, ""}:
            continue
        expected = str(expected).lower()
        value = run.get(run_key)
        if isinstance(value, list):
            if expected not in {str(item).lower() for item in value}:
                return False
        elif str(value or "").lower() != expected:
            return False
    query = str(filters.get("q") or "").strip().lower()
    if query:
        haystack = " ".join(
            [
                str(run.get("run_id") or ""),
                str(run.get("prompt") or ""),
                str(run.get("part_type") or ""),
                str(run.get("selected_template") or ""),
                annotation_search_text(run.get("annotations") or {}),
            ]
        ).lower()
        if query not in haystack:
            return False
    return True


def _bool_filter(value: Any) -> bool | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return value
    return str(value).lower() in {"1", "true", "yes", "on"}


def _write_spec_builder_report(run_dir: Path, run_id: str, artifacts: dict[str, Any]) -> None:
    raw = artifacts.pop("raw_llm_output", None)
    report = {"run_id": run_id, **artifacts}
    _write_json(run_dir / "spec_builder_report.json", report)
    if raw:
        (run_dir / "raw_llm_spec_output.txt").write_text(str(raw), encoding="utf-8")


def _read_json_or_none(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def _child_revisions(run_id: str) -> list[str]:
    children: list[str] = []
    if not RUNS_ROOT.exists():
        return children
    for path in sorted(RUNS_ROOT.iterdir()):
        if not path.is_dir() or not RUN_ID_PATTERN.fullmatch(path.name):
            continue
        metadata_path = path / "run_metadata.json"
        if not metadata_path.exists():
            continue
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        if metadata.get("created_from") == run_id:
            children.append(path.name)
    return children


def _copy_reference_analysis(source_run_dir: Path, target_run_dir: Path, target_run_id: str) -> None:
    source_path = source_run_dir / "reference_analysis.json"
    if not source_path.exists():
        return
    try:
        analysis = json.loads(source_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return
    if isinstance(analysis, dict):
        analysis["run_id"] = target_run_id
        analysis.setdefault("notes", []).append(f"Copied from run {source_run_dir.name}.")
        _write_json(target_run_dir / "reference_analysis.json", analysis)


def _copy_confirmed_dimensions(source_run_dir: Path, target_run_dir: Path, target_run_id: str) -> None:
    source_path = source_run_dir / "confirmed_dimensions.json"
    if not source_path.exists():
        return
    try:
        confirmed = json.loads(source_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return
    if isinstance(confirmed, dict):
        confirmed["run_id"] = target_run_id
        confirmed.setdefault("warnings", []).append(f"Copied from run {source_run_dir.name}.")
        _write_json(target_run_dir / "confirmed_dimensions.json", confirmed)


def _copy_spec_suggestion_files(source_run_dir: Path, target_run_dir: Path, target_run_id: str) -> None:
    for filename in ["spec_suggestions.json", "applied_spec_suggestions.json"]:
        source_path = source_run_dir / filename
        if not source_path.exists():
            continue
        try:
            payload = json.loads(source_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict):
            if filename == "spec_suggestions.json":
                payload["run_id"] = target_run_id
                payload.setdefault("warnings", []).append(f"Copied from run {source_run_dir.name}.")
            elif filename == "applied_spec_suggestions.json":
                payload["new_run_id"] = target_run_id
                payload.setdefault("application_report", {}).setdefault("skipped", []).append(
                    {"reason": f"Copied from run {source_run_dir.name}."}
                )
            _write_json(target_run_dir / filename, payload)
