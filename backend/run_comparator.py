import json
from pathlib import Path
from typing import Any

from renderer import RENDER_FILENAMES


class RunComparator:
    def __init__(self, source_run_id: str, source_run_dir: Path, target_run_id: str, target_run_dir: Path) -> None:
        self.source_run_id = source_run_id
        self.source_run_dir = source_run_dir
        self.target_run_id = target_run_id
        self.target_run_dir = target_run_dir
        self.warnings: list[str] = []
        self.errors: list[str] = []

    def compare(self) -> dict[str, Any]:
        source = self._load_run(self.source_run_dir)
        target = self._load_run(self.target_run_dir)
        design_changes = diff_json(source["design_spec"], target["design_spec"])
        geometry_changes = self._geometry_changes(source["validation_report"], target["validation_report"])
        validation_changes = self._validation_changes(source["validation_report"], target["validation_report"])
        review_changes = self._review_changes(source["review_report"], target["review_report"])
        reference_changes = self._reference_changes(source, target)
        applied_changes = self._applied_changes(target)
        render_comparison = {
            "source_renders": available_renders(self.source_run_dir),
            "target_renders": available_renders(self.target_run_dir),
        }

        report = {
            "source_run_id": self.source_run_id,
            "target_run_id": self.target_run_id,
            "status": "ready" if not self.errors else "partial",
            "summary": _summary(design_changes, validation_changes, review_changes, applied_changes),
            "relationship": {
                "target_created_from_source": target["metadata"].get("created_from") == self.source_run_id,
                "source_creation_mode": source["metadata"].get("creation_mode"),
                "target_creation_mode": target["metadata"].get("creation_mode"),
                "target_created_from": target["metadata"].get("created_from"),
            },
            "design_changes": design_changes,
            "geometry_changes": geometry_changes,
            "validation_changes": validation_changes,
            "review_changes": review_changes,
            "reference_changes": reference_changes,
            "applied_changes": applied_changes,
            "render_comparison": render_comparison,
            "warnings": self.warnings,
            "errors": self.errors,
        }
        return report

    def save_to_target(self, report: dict[str, Any]) -> Path:
        comparisons_dir = self.target_run_dir / "comparisons"
        comparisons_dir.mkdir(parents=True, exist_ok=True)
        filename = comparison_filename(self.source_run_id, self.target_run_id)
        path = comparisons_dir / filename
        path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        (self.target_run_dir / "latest_comparison_report.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        return path

    def _load_run(self, run_dir: Path) -> dict[str, Any]:
        return {
            "design_spec": read_json(run_dir / "design_spec.json"),
            "validation_report": read_json(run_dir / "validation_report.json"),
            "review_report": read_json(run_dir / "review_report.json"),
            "confirmed_dimensions": read_json(run_dir / "confirmed_dimensions.json"),
            "spec_suggestions": read_json(run_dir / "spec_suggestions.json"),
            "applied_spec_suggestions": read_json(run_dir / "applied_spec_suggestions.json"),
            "revision_plan": read_json(run_dir / "revision_plan.json"),
            "metadata": read_json(run_dir / "run_metadata.json") or read_json(run_dir / "metadata.json"),
            "references": read_json(run_dir / "references.json"),
            "reference_analysis": read_json(run_dir / "reference_analysis.json"),
        }

    def _geometry_changes(self, source_validation: dict[str, Any], target_validation: dict[str, Any]) -> dict[str, Any]:
        source_bbox = _extract_bbox(source_validation)
        target_bbox = _extract_bbox(target_validation)
        if source_bbox is None:
            self.warnings.append(f"Source run {self.source_run_id} has no validation bounding box.")
        if target_bbox is None:
            self.warnings.append(f"Target run {self.target_run_id} has no validation bounding box.")
        delta = None
        changed = False
        if source_bbox is not None and target_bbox is not None:
            delta = [round(float(t) - float(s), 4) for s, t in zip(source_bbox, target_bbox, strict=False)]
            changed = any(abs(item) > 0.01 for item in delta)
        return {
            "source_bbox_mm": source_bbox,
            "target_bbox_mm": target_bbox,
            "bbox_delta_mm": delta,
            "bbox_changed": changed,
        }

    def _validation_changes(self, source: dict[str, Any], target: dict[str, Any]) -> dict[str, Any]:
        generated_files_changed = {
            key: {"source": source.get("generated_files", {}).get(key), "target": target.get("generated_files", {}).get(key)}
            for key in sorted(set(source.get("generated_files", {})) | set(target.get("generated_files", {})))
            if source.get("generated_files", {}).get(key) != target.get("generated_files", {}).get(key)
        }
        return {
            "source_status": source.get("status"),
            "target_status": target.get("status"),
            "source_selected_template": source.get("selected_template"),
            "target_selected_template": target.get("selected_template"),
            "source_part_type": source.get("part_type"),
            "target_part_type": target.get("part_type"),
            "warnings_added": _list_added(source.get("warnings", []), target.get("warnings", [])),
            "warnings_removed": _list_removed(source.get("warnings", []), target.get("warnings", [])),
            "errors_added": _list_added(source.get("errors", []), target.get("errors", [])),
            "errors_removed": _list_removed(source.get("errors", []), target.get("errors", [])),
            "generated_files_changed": generated_files_changed,
        }

    def _review_changes(self, source: dict[str, Any], target: dict[str, Any]) -> dict[str, Any]:
        source_issues = [_issue_key(issue) for issue in source.get("issues", [])]
        target_issues = [_issue_key(issue) for issue in target.get("issues", [])]
        source_set = set(source_issues)
        target_set = set(target_issues)
        source_by_key = dict(zip(source_issues, source.get("issues", []), strict=False))
        target_by_key = dict(zip(target_issues, target.get("issues", []), strict=False))
        checks_changed = {
            key: {"source": source.get("checks", {}).get(key), "target": target.get("checks", {}).get(key)}
            for key in sorted(set(source.get("checks", {})) | set(target.get("checks", {})))
            if source.get("checks", {}).get(key) != target.get("checks", {}).get(key)
        }
        return {
            "source_status": source.get("status", "missing"),
            "target_status": target.get("status", "missing"),
            "source_summary": source.get("summary"),
            "target_summary": target.get("summary"),
            "issues_added": [target_by_key[key] for key in sorted(target_set - source_set)],
            "issues_removed": [source_by_key[key] for key in sorted(source_set - target_set)],
            "issues_persisting": [target_by_key[key] for key in sorted(source_set & target_set)],
            "checks_changed": checks_changed,
        }

    def _reference_changes(self, source: dict[str, Any], target: dict[str, Any]) -> dict[str, Any]:
        source_refs = source["references"].get("references", []) if isinstance(source["references"], dict) else []
        target_refs = target["references"].get("references", []) if isinstance(target["references"], dict) else []
        return {
            "source_has_references": bool(source_refs),
            "target_has_references": bool(target_refs),
            "reference_count_delta": len(target_refs) - len(source_refs),
            "reference_analysis_preserved": bool(source["reference_analysis"]) and bool(target["reference_analysis"]),
            "confirmed_dimensions_preserved": bool(source["confirmed_dimensions"]) and bool(target["confirmed_dimensions"]),
        }

    def _applied_changes(self, target: dict[str, Any]) -> dict[str, Any]:
        metadata = target["metadata"]
        applied_suggestions = target["applied_spec_suggestions"]
        confirmed = target["confirmed_dimensions"]
        revision_plan = target["revision_plan"]
        return {
            "dimension_confirmation_applied": metadata.get("creation_mode") == "dimension_confirmation"
            or bool(metadata.get("confirmed_dimensions_from")),
            "spec_suggestions_applied": metadata.get("creation_mode") == "spec_suggestion_application"
            or bool(applied_suggestions),
            "revision_applied": metadata.get("creation_mode") == "revision" or bool(revision_plan),
            "applied_suggestion_ids": applied_suggestions.get("accepted_suggestion_ids", [])
            if isinstance(applied_suggestions, dict)
            else [],
            "confirmed_dimension_targets": [
                item.get("target") for item in confirmed.get("dimensions", []) if isinstance(item, dict)
            ]
            if isinstance(confirmed, dict)
            else [],
            "revision_summary": revision_plan.get("summary") if isinstance(revision_plan, dict) else None,
        }


def compare_runs(source_run_id: str, source_run_dir: Path, target_run_id: str, target_run_dir: Path) -> dict[str, Any]:
    return RunComparator(source_run_id, source_run_dir, target_run_id, target_run_dir).compare()


def comparison_filename(source_run_id: str, target_run_id: str) -> str:
    return f"{source_run_id}_to_{target_run_id}.json"


def list_comparison_reports(run_dir: Path) -> list[dict[str, Any]]:
    comparisons_dir = run_dir / "comparisons"
    if not comparisons_dir.exists():
        return []
    reports: list[dict[str, Any]] = []
    for path in sorted(comparisons_dir.glob("*.json")):
        data = read_json(path)
        reports.append(
            {
                "filename": path.name,
                "source_run_id": data.get("source_run_id"),
                "target_run_id": data.get("target_run_id"),
                "status": data.get("status"),
                "summary": data.get("summary"),
            }
        )
    return reports


def read_comparison_report(run_dir: Path, filename: str) -> dict[str, Any] | None:
    if not filename or "/" in filename or "\\" in filename or not filename.endswith(".json"):
        return None
    comparisons_dir = (run_dir / "comparisons").resolve()
    path = (comparisons_dir / filename).resolve()
    if comparisons_dir not in path.parents or not path.exists():
        return None
    return read_json(path)


def read_latest_comparison(run_dir: Path) -> dict[str, Any] | None:
    path = run_dir / "latest_comparison_report.json"
    if not path.exists():
        return None
    return read_json(path)


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def diff_json(old: Any, new: Any, path: str = "") -> list[dict[str, Any]]:
    changes: list[dict[str, Any]] = []
    if isinstance(old, dict) and isinstance(new, dict):
        for key in sorted(set(old) | set(new)):
            child_path = f"{path}.{key}" if path else key
            if key not in old:
                changes.append(_change(child_path, "added", None, new[key]))
            elif key not in new:
                changes.append(_change(child_path, "removed", old[key], None))
            else:
                changes.extend(diff_json(old[key], new[key], child_path))
        return changes
    if isinstance(old, list) and isinstance(new, list):
        if old == new:
            return []
        if _is_scalar_list(old) and _is_scalar_list(new):
            return [_change(path, "changed", old, new)]
        max_len = max(len(old), len(new))
        for index in range(max_len):
            child_path = f"{path}[{index}]"
            if index >= len(old):
                changes.append(_change(child_path, "added", None, new[index]))
            elif index >= len(new):
                changes.append(_change(child_path, "removed", old[index], None))
            else:
                changes.extend(diff_json(old[index], new[index], child_path))
        return changes
    if old != new:
        return [_change(path, "changed", old, new)]
    return []


def available_renders(run_dir: Path) -> dict[str, bool]:
    return {view: (run_dir / "renders" / filename).exists() for view, filename in RENDER_FILENAMES.items()}


def _change(path: str, change_type: str, old_value: Any, new_value: Any) -> dict[str, Any]:
    return {
        "path": path,
        "change_type": change_type,
        "old_value": old_value,
        "new_value": new_value,
        "importance": _importance(path),
    }


def _importance(path: str) -> str:
    high = [
        "part_type",
        "requirements.outer_size_mm",
        "requirements.cutouts",
        "requirements.mounting_holes",
        "requirements.screw_bosses",
        "requirements.board_size_mm",
        "requirements.base_size_mm",
        "requirements.vertical_size_mm",
    ]
    medium = ["wall_thickness", "corner_radius", "lid.thickness", "clearance"]
    low = ["references", "reference_hints", "confirmed_dimensions"]
    if any(path == item or path.startswith(f"{item}.") or path.startswith(f"{item}[") for item in high):
        return "high"
    if any(item in path for item in medium):
        return "medium"
    if any(path == item or path.startswith(f"{item}.") or path.startswith(f"{item}[") for item in low):
        return "low"
    return "medium"


def _extract_bbox(validation: dict[str, Any]) -> list[float] | None:
    candidates = [
        validation.get("geometry", {}).get("stl_bounding_box_mm"),
        validation.get("stl_bbox_mm"),
        validation.get("bounding_box_mm"),
        validation.get("bbox_mm"),
    ]
    for candidate in candidates:
        if isinstance(candidate, list) and len(candidate) == 3:
            try:
                return [float(item) for item in candidate]
            except (TypeError, ValueError):
                continue
    return None


def _list_added(source: list[Any], target: list[Any]) -> list[Any]:
    source_set = {_stable(item) for item in source}
    return [item for item in target if _stable(item) not in source_set]


def _list_removed(source: list[Any], target: list[Any]) -> list[Any]:
    target_set = {_stable(item) for item in target}
    return [item for item in source if _stable(item) not in target_set]


def _issue_key(issue: dict[str, Any]) -> str:
    return json.dumps(
        {
            "severity": issue.get("severity"),
            "type": issue.get("type"),
            "description": issue.get("description"),
        },
        sort_keys=True,
    )


def _stable(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def _is_scalar_list(value: list[Any]) -> bool:
    return all(not isinstance(item, (dict, list)) for item in value)


def _summary(
    design_changes: list[dict[str, Any]],
    validation_changes: dict[str, Any],
    review_changes: dict[str, Any],
    applied_changes: dict[str, Any],
) -> str:
    parts: list[str] = []
    high_changes = [change for change in design_changes if change["importance"] == "high"]
    if high_changes:
        labels = ", ".join(change["path"] for change in high_changes[:3])
        parts.append(f"Target changed high-impact design fields: {labels}.")
    elif design_changes:
        parts.append(f"Target changed {len(design_changes)} design field(s).")
    else:
        parts.append("No design_spec changes detected.")
    if validation_changes.get("source_status") != validation_changes.get("target_status"):
        parts.append(
            f"Validation changed from {validation_changes.get('source_status')} to {validation_changes.get('target_status')}."
        )
    if review_changes.get("source_status") != review_changes.get("target_status"):
        parts.append(f"Review changed from {review_changes.get('source_status')} to {review_changes.get('target_status')}.")
    if applied_changes.get("spec_suggestions_applied"):
        ids = ", ".join(applied_changes.get("applied_suggestion_ids") or [])
        parts.append(f"Spec suggestions applied: {ids or 'yes'}.")
    if applied_changes.get("dimension_confirmation_applied"):
        parts.append("Confirmed dimensions were applied.")
    if applied_changes.get("revision_applied"):
        parts.append("Target was created by revision.")
    return " ".join(parts)
