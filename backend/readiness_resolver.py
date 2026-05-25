import copy
import json
import re
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any


SUGGESTIONS_FILENAME = "readiness_fix_suggestions.json"
APPLIED_FILENAME = "applied_readiness_fixes.json"

ALLOWED_TARGETS = {
    "requirements.wall_thickness_mm",
    "requirements.thickness_mm",
    "requirements.corner_radius_mm",
    "requirements.mounting_holes.enabled",
    "requirements.mounting_holes.diameter_mm",
    "requirements.mounting_holes.offset_from_edges_mm",
    "requirements.screw_bosses.enabled",
    "requirements.screw_bosses.outer_diameter_mm",
    "requirements.screw_bosses.hole_diameter_mm",
    "requirements.screw_bosses.height_mm",
    "requirements.lid.enabled",
    "requirements.lid.thickness_mm",
    "requirements.lid.clearance_mm",
    "requirements.cutouts",
    "requirements.cutouts[0].size_mm",
    "requirements.cutouts[0].offset_mm",
    "requirements.cutouts[1].size_mm",
    "requirements.cutouts[1].offset_mm",
}
ALLOWED_OPERATIONS = {
    "set",
    "merge",
    "add",
    "confirm_required",
    "generate_comparison",
    "run_reference_analysis",
    "generate_spec_suggestions",
    "apply_existing_spec_suggestions",
    "no_action",
}
ALLOWED_STATUSES = {"pending", "accepted", "rejected", "applied", "failed", "needs_user_input"}


class ReadinessResolverError(ValueError):
    pass


class BaseReadinessResolver(ABC):
    resolver_mode = "base"

    @abstractmethod
    def generate_fix_suggestions(
        self,
        run_id: str,
        run_dir: Path,
        project_id: str | None = None,
        context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        raise NotImplementedError


class RuleBasedReadinessResolver(BaseReadinessResolver):
    resolver_mode = "rule_based"

    def generate_fix_suggestions(
        self,
        run_id: str,
        run_dir: Path,
        project_id: str | None = None,
        context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        data = _load_context(run_dir)
        if context:
            data.update({key: value for key, value in context.items() if value is not None})
        readiness = data["manufacturing_readiness_report"]
        design_spec = data["design_spec"]
        suggestions: list[dict[str, Any]] = []
        warnings: list[str] = []
        errors: list[str] = []

        if not readiness:
            errors.append("manufacturing_readiness_report.json is missing.")
        if not design_spec:
            errors.append("design_spec.json is missing.")

        for check in readiness.get("checks", []) if isinstance(readiness, dict) else []:
            if check.get("status") not in {"warning", "fail"}:
                continue
            text = _check_text(check)
            _wall_thickness_suggestion(suggestions, check, design_spec, data["manufacturing_config"], text)
            _dimension_confirmation_suggestions(suggestions, check, design_spec, text)
            _usb_cutout_suggestions(suggestions, check, design_spec, text)
            _comparison_suggestion(suggestions, check, data["metadata"], run_id, text)
            _reference_action_suggestions(suggestions, check, data, text)
            _screw_boss_suggestions(suggestions, check, design_spec, text)
            _mounting_hole_suggestions(suggestions, check, design_spec, text)
            _missing_render_suggestion(suggestions, check, text)

        _pending_spec_suggestion_action(suggestions, data["spec_suggestions"])
        suggestions = _dedupe_suggestions(suggestions)
        for index, suggestion in enumerate(suggestions, start=1):
            suggestion["id"] = f"fix_{index:03d}"
            try:
                _validate_suggestion(suggestion)
            except ReadinessResolverError as exc:
                suggestion["status"] = "failed"
                errors.append(f"{suggestion['id']}: {exc}")

        report = {
            "run_id": run_id,
            "project_id": project_id,
            "resolver_mode": self.resolver_mode,
            "status": "ready" if not errors else "partial",
            "summary": "Generated fix suggestions from manufacturing readiness warnings.",
            "source_readiness": {
                "status": readiness.get("status") if isinstance(readiness, dict) else None,
                "score": readiness.get("score") if isinstance(readiness, dict) else None,
            },
            "fix_suggestions": suggestions,
            "warnings": _unique(warnings),
            "errors": errors,
        }
        write_readiness_fix_suggestions(run_dir, report)
        return report


class LLMReadinessResolver(BaseReadinessResolver):
    resolver_mode = "llm"

    def generate_fix_suggestions(
        self,
        run_id: str,
        run_dir: Path,
        project_id: str | None = None,
        context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        message = "LLM readiness resolution is not enabled yet. Use rule_based mode."
        report = {
            "run_id": run_id,
            "project_id": project_id,
            "resolver_mode": self.resolver_mode,
            "status": "failed",
            "summary": message,
            "source_readiness": {},
            "fix_suggestions": [],
            "warnings": [],
            "errors": [message],
        }
        write_readiness_fix_suggestions(run_dir, report)
        return report


def generate_readiness_fix_suggestions(
    run_id: str,
    run_dir: Path,
    project_id: str | None = None,
    mode: str = "rule_based",
) -> dict[str, Any]:
    normalized = mode.strip().lower().replace("-", "_")
    resolver: BaseReadinessResolver = LLMReadinessResolver() if normalized == "llm" else RuleBasedReadinessResolver()
    return resolver.generate_fix_suggestions(run_id, run_dir, project_id=project_id)


def read_readiness_fix_suggestions(run_dir: Path) -> dict[str, Any] | None:
    return _read_json_or_none(run_dir / SUGGESTIONS_FILENAME)


def write_readiness_fix_suggestions(run_dir: Path, report: dict[str, Any]) -> Path:
    path = run_dir / SUGGESTIONS_FILENAME
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def read_applied_readiness_fixes(run_dir: Path) -> dict[str, Any] | None:
    return _read_json_or_none(run_dir / APPLIED_FILENAME)


def write_applied_readiness_fixes(
    run_dir: Path,
    source_run_id: str,
    new_run_id: str | None,
    project_id: str | None,
    accepted_fix_ids: list[str],
    application_report: dict[str, Any],
    suggestions_snapshot: dict[str, Any],
    post_apply: dict[str, Any] | None = None,
) -> Path:
    payload = {
        "source_run_id": source_run_id,
        "new_run_id": new_run_id,
        "project_id": project_id,
        "accepted_fix_ids": accepted_fix_ids,
        "application_report": application_report,
        "readiness_fix_suggestions_snapshot": suggestions_snapshot,
        "post_apply": post_apply or {},
    }
    path = run_dir / APPLIED_FILENAME
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def apply_readiness_fixes(
    source_design_spec: dict[str, Any],
    readiness_fix_suggestions: dict[str, Any],
    accepted_fix_ids: list[str],
    context: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    if not accepted_fix_ids:
        raise ReadinessResolverError("At least one accepted_fix_id is required.")
    updated = copy.deepcopy(source_design_spec)
    accepted = set(accepted_fix_ids)
    by_id = {item.get("id"): item for item in readiness_fix_suggestions.get("fix_suggestions", [])}
    applied: list[dict[str, Any]] = []
    actions: list[dict[str, Any]] = []
    confirmations: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    errors: list[str] = []

    for fix_id in accepted_fix_ids:
        suggestion = by_id.get(fix_id)
        if not suggestion:
            errors.append(f"Unknown fix id: {fix_id}")
            continue
        category = suggestion.get("category")
        operation = suggestion.get("operation")
        try:
            _validate_suggestion(suggestion)
            if operation == "confirm_required" or suggestion.get("requires_user_confirmation"):
                suggestion["status"] = "needs_user_input"
                confirmations.append(
                    {
                        "id": fix_id,
                        "target": suggestion.get("target"),
                        "current_value": suggestion.get("current_value"),
                        "reason": suggestion.get("reason"),
                    }
                )
                continue
            if category == "design_spec":
                target = suggestion.get("target")
                old_value = copy.deepcopy(_get_path(updated, target))
                new_value = _apply_one(updated, target, operation, suggestion.get("suggested_value"))
                suggestion["status"] = "applied"
                applied.append(
                    {
                        "id": fix_id,
                        "target": target,
                        "operation": operation,
                        "old_value": old_value,
                        "new_value": new_value,
                    }
                )
            elif category in {"action", "spec_suggestion"}:
                suggestion["status"] = "accepted"
                actions.append(
                    {
                        "id": fix_id,
                        "operation": operation,
                        "payload": suggestion.get("suggested_value"),
                    }
                )
            else:
                suggestion["status"] = "failed"
                errors.append(f"{fix_id}: Unsupported fix category: {category}")
        except ReadinessResolverError as exc:
            suggestion["status"] = "failed"
            errors.append(f"{fix_id}: {exc}")

    for suggestion in readiness_fix_suggestions.get("fix_suggestions", []):
        if suggestion.get("id") not in accepted and suggestion.get("status") == "pending":
            skipped.append({"id": suggestion.get("id"), "target": suggestion.get("target"), "reason": "Not accepted."})

    report = {
        "accepted_fix_ids": accepted_fix_ids,
        "applied_design_fixes": applied,
        "action_requests": actions,
        "required_confirmations": confirmations,
        "skipped": skipped,
        "errors": errors,
    }
    if errors and not applied and not actions and not confirmations:
        raise ReadinessResolverError("; ".join(errors))
    return updated, report


def _load_context(run_dir: Path) -> dict[str, Any]:
    return {
        "manufacturing_readiness_report": _read_json(run_dir / "manufacturing_readiness_report.json"),
        "design_spec": _read_json(run_dir / "design_spec.json"),
        "manufacturing_config": _read_json(run_dir / "manufacturing_config.json"),
        "validation_report": _read_json(run_dir / "validation_report.json"),
        "review_report": _read_json(run_dir / "review_report.json"),
        "confirmed_dimensions": _read_json(run_dir / "confirmed_dimensions.json"),
        "spec_suggestions": _read_json(run_dir / "spec_suggestions.json"),
        "reference_analysis": _read_json(run_dir / "reference_analysis.json"),
        "references": _read_json(run_dir / "references.json"),
        "metadata": _read_json(run_dir / "run_metadata.json") or _read_json(run_dir / "metadata.json"),
    }


def _base_suggestion(
    check: dict[str, Any],
    category: str,
    target: str,
    operation: str,
    current_value: Any,
    suggested_value: Any,
    confidence: float,
    requires_confirmation: bool,
    reason: str,
    expected_effect: str,
    unit: str | None = "mm",
    severity: str | None = None,
) -> dict[str, Any]:
    return {
        "id": "",
        "source_check_id": check.get("id", ""),
        "category": category,
        "target": target,
        "operation": operation,
        "current_value": current_value,
        "suggested_value": suggested_value,
        "unit": unit,
        "confidence": round(float(confidence), 2),
        "severity": severity or check.get("severity", "medium"),
        "requires_user_confirmation": requires_confirmation,
        "reason": reason,
        "expected_effect": expected_effect,
        "status": "pending",
    }


def _wall_thickness_suggestion(
    suggestions: list[dict[str, Any]],
    check: dict[str, Any],
    spec: dict[str, Any],
    config: dict[str, Any],
    text: str,
) -> None:
    if not any(key in text for key in ["wall_thickness", "min_wall_thickness", "wall thickness", "thickness"]):
        return
    if "minimum" not in text and "below" not in text:
        return
    part_type = spec.get("part_type")
    requirements = spec.get("requirements", {}) if isinstance(spec, dict) else {}
    if part_type == "pcb_mounting_plate":
        target = "requirements.thickness_mm"
    elif part_type == "electronics_enclosure":
        target = "requirements.wall_thickness_mm"
    else:
        return
    current = _get_path(spec, target)
    configured = _get_path(config, "manufacturing_rules.min_wall_thickness_mm")
    suggested = float(configured) if _is_number(configured) else max(float(current) if _is_number(current) else 0, 1.6)
    outer = requirements.get("outer_size_mm") or requirements.get("board_size_mm")
    requires_confirmation = not _positive_number_array(outer)
    if _positive_number_array(outer):
        smallest = min(float(v) for v in outer if _is_number(v))
        if suggested > smallest / 2:
            suggested = round(smallest / 2, 3)
            requires_confirmation = True
    suggestions.append(
        _base_suggestion(
            check,
            "design_spec",
            target,
            "set",
            current,
            suggested,
            0.9,
            requires_confirmation,
            "Wall thickness is below the configured minimum wall thickness.",
            "Improves printability and reduces readiness warning.",
        )
    )


def _dimension_confirmation_suggestions(
    suggestions: list[dict[str, Any]], check: dict[str, Any], spec: dict[str, Any], text: str
) -> None:
    if not any(key in text for key in ["dimension uncertainties", "confirmed_dimensions", "critical dimensions"]):
        return
    for target in ["requirements.outer_size_mm", "requirements.wall_thickness_mm"]:
        current = _get_path(spec, target)
        if current is not None:
            suggestions.append(
                _base_suggestion(
                    check,
                    "dimension_confirmation",
                    target,
                    "confirm_required",
                    current,
                    None,
                    0.8,
                    True,
                    "Critical dimensions should be confirmed before manufacturing.",
                    "Confirmed dimensions reduce manufacturing uncertainty.",
                )
            )


def _usb_cutout_suggestions(suggestions: list[dict[str, Any]], check: dict[str, Any], spec: dict[str, Any], text: str) -> None:
    if "usb" not in text and "cutout" not in text:
        return
    cutouts = _get_path(spec, "requirements.cutouts")
    if not isinstance(cutouts, list):
        return
    for index, cutout in enumerate(cutouts[:2]):
        size = cutout.get("size_mm") if isinstance(cutout, dict) else None
        name = str(cutout.get("name", "") if isinstance(cutout, dict) else "").lower()
        ctype = cutout.get("type") if isinstance(cutout, dict) else None
        if size == [12.0, 6.0] and (ctype in {"usb_c", "rectangular"} or "usb" in name or "usb" in text):
            suggestions.append(
                _base_suggestion(
                    check,
                    "dimension_confirmation",
                    f"requirements.cutouts[{index}].size_mm",
                    "confirm_required",
                    size,
                    None,
                    0.7,
                    True,
                    "USB-C cutout dimensions should be confirmed against the connector and board.",
                    "User-confirmed cutout dimensions reduce manufacturing uncertainty.",
                )
            )


def _comparison_suggestion(
    suggestions: list[dict[str, Any]], check: dict[str, Any], metadata: dict[str, Any], run_id: str, text: str
) -> None:
    created_from = metadata.get("created_from")
    if created_from and ("comparison" in text or "created from" in text):
        suggestions.append(
            _base_suggestion(
                check,
                "action",
                "comparison_report",
                "generate_comparison",
                None,
                {"source_run_id": created_from, "target_run_id": run_id},
                1.0,
                False,
                "Run was created from another run, but no comparison report exists.",
                "Creates a traceable comparison with the source run.",
                unit=None,
            )
        )


def _reference_action_suggestions(suggestions: list[dict[str, Any]], check: dict[str, Any], data: dict[str, Any], text: str) -> None:
    refs = data["references"].get("references", []) if isinstance(data["references"], dict) else []
    if refs and not data["reference_analysis"] and "reference_analysis" in text:
        suggestions.append(
            _base_suggestion(
                check,
                "action",
                "reference_analysis",
                "run_reference_analysis",
                None,
                {"mode": "rule_based", "apply_hints": True},
                0.9,
                False,
                "References exist but reference_analysis.json is missing.",
                "Generates local reference analysis before final review.",
                unit=None,
            )
        )
    if data["reference_analysis"] and not data["spec_suggestions"] and "spec_suggestions" in text:
        suggestions.append(
            _base_suggestion(
                check,
                "action",
                "spec_suggestions",
                "generate_spec_suggestions",
                None,
                {"mode": "rule_based"},
                0.9,
                False,
                "Reference analysis exists but spec_suggestions.json is missing.",
                "Generates deterministic spec suggestions from reference analysis.",
                unit=None,
            )
        )


def _pending_spec_suggestion_action(suggestions: list[dict[str, Any]], spec_suggestions: dict[str, Any]) -> None:
    pending = [
        item.get("id")
        for item in spec_suggestions.get("suggestions", [])
        if item.get("status", "pending") == "pending" and float(item.get("confidence") or 0) >= 0.7 and item.get("id")
    ]
    if not pending:
        return
    suggestions.append(
        {
            "id": "",
            "source_check_id": "chk_pending_spec_suggestions",
            "category": "spec_suggestion",
            "target": "spec_suggestions",
            "operation": "apply_existing_spec_suggestions",
            "current_value": pending,
            "suggested_value": {"suggestion_ids": pending},
            "unit": None,
            "confidence": 0.75,
            "severity": "medium",
            "requires_user_confirmation": True,
            "reason": "Pending high-confidence spec suggestions are available.",
            "expected_effect": "Applies existing reviewed spec suggestions through the spec suggestion workflow.",
            "status": "pending",
        }
    )


def _screw_boss_suggestions(suggestions: list[dict[str, Any]], check: dict[str, Any], spec: dict[str, Any], text: str) -> None:
    if "screw boss" not in text and "screw_boss" not in text:
        return
    bosses = _get_path(spec, "requirements.screw_bosses")
    if not isinstance(bosses, dict) or not bosses.get("enabled"):
        return
    outer = bosses.get("outer_diameter_mm")
    hole = bosses.get("hole_diameter_mm")
    if _is_number(hole) and (not _is_number(outer) or float(outer) <= float(hole)):
        suggestions.append(
            _base_suggestion(
                check,
                "design_spec",
                "requirements.screw_bosses.outer_diameter_mm",
                "set",
                outer,
                round(float(hole) + 2.0, 3),
                0.9,
                False,
                "Screw boss outer diameter must exceed hole diameter.",
                "Improves screw boss manufacturability.",
            )
        )
    elif not _is_number(hole):
        suggestions.append(
            _base_suggestion(
                check,
                "dimension_confirmation",
                "requirements.screw_bosses.hole_diameter_mm",
                "confirm_required",
                hole,
                None,
                0.75,
                True,
                "Screw boss hole diameter is missing.",
                "Confirmed fastener dimensions are needed before changing boss geometry.",
            )
        )
    if not _is_number(bosses.get("height_mm")):
        wall = _get_path(spec, "requirements.wall_thickness_mm")
        suggested = round(float(wall) * 2, 3) if _is_number(wall) else 4.0
        suggestions.append(
            _base_suggestion(
                check,
                "design_spec",
                "requirements.screw_bosses.height_mm",
                "set",
                bosses.get("height_mm"),
                suggested,
                0.75,
                not _is_number(wall),
                "Screw boss height_mm is missing.",
                "Adds a plausible boss height for enclosure support.",
            )
        )


def _mounting_hole_suggestions(suggestions: list[dict[str, Any]], check: dict[str, Any], spec: dict[str, Any], text: str) -> None:
    if "mounting hole" not in text and "mounting_holes" not in text:
        return
    holes = _get_path(spec, "requirements.mounting_holes")
    if isinstance(holes, dict) and holes.get("enabled") and not _is_number(holes.get("diameter_mm")):
        suggestions.append(
            _base_suggestion(
                check,
                "design_spec",
                "requirements.mounting_holes.diameter_mm",
                "set",
                holes.get("diameter_mm"),
                3.2,
                0.75,
                True,
                "Default M3 clearance diameter; verify fastener standard.",
                "Adds a mounting hole diameter after user confirmation.",
            )
        )


def _missing_render_suggestion(suggestions: list[dict[str, Any]], check: dict[str, Any], text: str) -> None:
    if "render" not in text:
        return
    suggestions.append(
        _base_suggestion(
            check,
            "action",
            "renders",
            "no_action",
            None,
            None,
            1.0,
            False,
            "Regenerate run or rerun renderer manually.",
            "No design_spec change is needed for missing render files.",
            unit=None,
            severity="low",
        )
    )


def _validate_suggestion(suggestion: dict[str, Any]) -> None:
    operation = suggestion.get("operation")
    target = suggestion.get("target")
    category = suggestion.get("category")
    if operation not in ALLOWED_OPERATIONS:
        raise ReadinessResolverError(f"Unsupported operation: {operation}")
    if suggestion.get("status", "pending") not in ALLOWED_STATUSES:
        raise ReadinessResolverError(f"Unsupported status: {suggestion.get('status')}")
    if category == "design_spec":
        if target not in ALLOWED_TARGETS:
            raise ReadinessResolverError(f"Unsupported design_spec target: {target}")
        if operation not in {"set", "merge", "add"}:
            raise ReadinessResolverError(f"Unsupported design_spec operation: {operation}")
        _validate_value(target, suggestion.get("suggested_value"), operation)


def _validate_value(target: str, value: Any, operation: str) -> None:
    if target.endswith(".enabled"):
        if not isinstance(value, bool):
            raise ReadinessResolverError(f"{target}: value must be boolean.")
        return
    if target == "requirements.cutouts":
        if operation not in {"add", "merge"}:
            raise ReadinessResolverError("requirements.cutouts supports add or merge.")
        if operation == "add" and not isinstance(value, dict):
            raise ReadinessResolverError("requirements.cutouts add value must be an object.")
        return
    if "offset_mm" in target:
        if not _number_array(value):
            raise ReadinessResolverError(f"{target}: value must be a number array.")
        return
    if "size_mm" in target:
        if not _positive_number_array(value):
            raise ReadinessResolverError(f"{target}: value must be a positive number array.")
        return
    if not _is_number(value) or float(value) < 0:
        raise ReadinessResolverError(f"{target}: value must be a non-negative number.")


def _apply_one(spec: dict[str, Any], target: str, operation: str, value: Any) -> Any:
    if target not in ALLOWED_TARGETS:
        raise ReadinessResolverError(f"Unsupported target: {target}")
    if operation == "set":
        _set_path(spec, target, copy.deepcopy(value))
        return copy.deepcopy(value)
    if operation == "merge":
        current = _get_path(spec, target)
        if not isinstance(current, dict) or not isinstance(value, dict):
            raise ReadinessResolverError("merge requires object current_value and suggested_value.")
        current.update(copy.deepcopy(value))
        return copy.deepcopy(current)
    if operation == "add":
        current = _get_path(spec, target)
        if not isinstance(current, list):
            _set_path(spec, target, [])
            current = _get_path(spec, target)
        current.append(copy.deepcopy(value))
        return copy.deepcopy(current)
    raise ReadinessResolverError(f"Unsupported design_spec operation: {operation}")


def _get_path(data: dict[str, Any], target: str) -> Any:
    current: Any = data
    for part in _parse_target(target):
        if isinstance(part, int):
            if not isinstance(current, list) or part >= len(current):
                return None
            current = current[part]
        else:
            if not isinstance(current, dict):
                return None
            current = current.get(part)
    return current


def _set_path(data: dict[str, Any], target: str, value: Any) -> None:
    parts = _parse_target(target)
    current: Any = data
    for index, part in enumerate(parts[:-1]):
        next_part = parts[index + 1]
        if isinstance(part, int):
            if not isinstance(current, list):
                raise ReadinessResolverError(f"Cannot index non-list target segment: {part}")
            while len(current) <= part:
                current.append({} if not isinstance(next_part, int) else [])
            current = current[part]
        else:
            if not isinstance(current, dict):
                raise ReadinessResolverError(f"Cannot set path through non-object segment: {part}")
            current = current.setdefault(part, [] if isinstance(next_part, int) else {})
    final = parts[-1]
    if isinstance(final, int):
        if not isinstance(current, list):
            raise ReadinessResolverError("Cannot index non-list final target.")
        while len(current) <= final:
            current.append(None)
        current[final] = value
    else:
        if not isinstance(current, dict):
            raise ReadinessResolverError("Cannot set non-object final target.")
        current[final] = value


def _parse_target(target: str) -> list[str | int]:
    parts: list[str | int] = []
    for chunk in target.split("."):
        match = re.fullmatch(r"([A-Za-z0-9_]+)(?:\[(\d+)])?", chunk)
        if not match:
            raise ReadinessResolverError(f"Invalid target path: {target}")
        parts.append(match.group(1))
        if match.group(2) is not None:
            parts.append(int(match.group(2)))
    return parts


def _check_text(check: dict[str, Any]) -> str:
    values = [check.get("id"), check.get("label"), check.get("message"), check.get("suggested_fix")]
    evidence = check.get("evidence")
    if isinstance(evidence, dict):
        values.extend(str(value) for value in evidence.values())
    return " ".join(str(value or "") for value in values).lower()


def _dedupe_suggestions(suggestions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[str, str, str]] = set()
    out: list[dict[str, Any]] = []
    for suggestion in suggestions:
        key = (suggestion.get("source_check_id", ""), suggestion.get("operation", ""), suggestion.get("target", ""))
        if key in seen:
            continue
        seen.add(key)
        out.append(suggestion)
    return out


def _read_json(path: Path) -> dict[str, Any]:
    return _read_json_or_none(path) or {}


def _read_json_or_none(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _number_array(value: Any) -> bool:
    return isinstance(value, list) and bool(value) and all(_is_number(item) for item in value)


def _positive_number_array(value: Any) -> bool:
    return _number_array(value) and all(float(item) > 0 for item in value)


def _unique(items: list[str]) -> list[str]:
    return list(dict.fromkeys(items))
