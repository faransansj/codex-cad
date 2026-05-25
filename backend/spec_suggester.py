import copy
import json
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from llm_provider import ProviderNotConfigured


ALLOWED_TARGETS = {
    "part_type",
    "requirements.outer_size_mm",
    "requirements.wall_thickness_mm",
    "requirements.corner_radius_mm",
    "requirements.mounting_holes.enabled",
    "requirements.mounting_holes.diameter_mm",
    "requirements.mounting_holes.offset_from_edges_mm",
    "requirements.lid.enabled",
    "requirements.lid.thickness_mm",
    "requirements.lid.clearance_mm",
    "requirements.screw_bosses.enabled",
    "requirements.screw_bosses.outer_diameter_mm",
    "requirements.screw_bosses.hole_diameter_mm",
    "requirements.screw_bosses.height_mm",
    "requirements.cutouts",
    "requirements.board_size_mm",
    "requirements.thickness_mm",
    "requirements.base_size_mm",
    "requirements.vertical_size_mm",
}
ALLOWED_OPERATIONS = {"set", "add", "merge"}
ALLOWED_SUGGESTION_STATUSES = {"pending", "accepted", "rejected", "applied", "failed"}


class SpecSuggestionError(ValueError):
    pass


class BaseSpecSuggester(ABC):
    suggestion_mode = "base"

    @abstractmethod
    def generate_suggestions(self, run_id: str, run_dir: Path) -> dict[str, Any]:
        raise NotImplementedError


class RuleBasedSpecSuggester(BaseSpecSuggester):
    suggestion_mode = "rule_based"

    def generate_suggestions(self, run_id: str, run_dir: Path) -> dict[str, Any]:
        design_spec = _read_json(run_dir / "design_spec.json")
        reference_analysis = _read_json(run_dir / "reference_analysis.json")
        confirmed_dimensions = read_spec_json(run_dir / "confirmed_dimensions.json")
        manufacturing_config = _read_json(run_dir / "manufacturing_config.json")
        review_report = read_spec_json(run_dir / "review_report.json")
        suggestions: list[dict[str, Any]] = []
        warnings: list[str] = []

        if not reference_analysis:
            warnings.append("Reference analysis is missing. Generate reference_analysis.json before spec suggestions.")

        for feature in _detected_features(reference_analysis):
            name = feature["feature"]
            confidence = min(0.8, float(feature.get("confidence", 0.0)))
            if confidence < 0.5:
                continue
            source = {
                "type": "reference_analysis",
                "reference_id": feature.get("reference_id"),
                "feature": name,
            }
            if name == "lid_reference":
                _suggest_if_needed(
                    suggestions,
                    design_spec,
                    "requirements.lid.enabled",
                    "set",
                    True,
                    confidence,
                    True,
                    "Reference analysis detected a lid/cover reference.",
                    source,
                )
                if _get_path(design_spec, "requirements.lid.thickness_mm") is None:
                    _add_suggestion(
                        suggestions,
                        design_spec,
                        "requirements.lid.thickness_mm",
                        "set",
                        2.0,
                        confidence,
                        True,
                        "Reference analysis detected a lid/cover reference; lid thickness needs confirmation.",
                        source,
                    )
            elif name == "enclosure_reference":
                if design_spec.get("part_type") in {None, "", "unknown"}:
                    _add_suggestion(
                        suggestions,
                        design_spec,
                        "part_type",
                        "set",
                        "electronics_enclosure",
                        confidence,
                        True,
                        "Reference analysis detected an enclosure/case reference.",
                        source,
                    )
                if _get_path(design_spec, "requirements.wall_thickness_mm") is None:
                    recommended = float(
                        manufacturing_config.get("manufacturing_rules", {}).get("recommended_wall_thickness_mm", 2.0)
                    )
                    _add_suggestion(
                        suggestions,
                        design_spec,
                        "requirements.wall_thickness_mm",
                        "set",
                        recommended,
                        confidence,
                        False,
                        "Reference analysis detected an enclosure and wall thickness is missing.",
                        source,
                    )
            elif name == "possible_mounting_holes":
                _suggest_if_needed(
                    suggestions,
                    design_spec,
                    "requirements.mounting_holes.enabled",
                    "set",
                    True,
                    confidence,
                    True,
                    "Reference analysis detected possible screw or mounting holes.",
                    source,
                )
                if _get_path(design_spec, "requirements.mounting_holes.diameter_mm") is None:
                    diameter = float(
                        manufacturing_config.get("hardware_defaults", {}).get("m3_clearance_hole_mm", 3.2)
                    )
                    _add_suggestion(
                        suggestions,
                        design_spec,
                        "requirements.mounting_holes.diameter_mm",
                        "set",
                        diameter,
                        confidence,
                        True,
                        "Reference analysis detected possible mounting holes; M3 clearance is the default.",
                        source,
                    )
                if design_spec.get("part_type") == "electronics_enclosure":
                    _suggest_if_needed(
                        suggestions,
                        design_spec,
                        "requirements.screw_bosses.enabled",
                        "set",
                        True,
                        confidence,
                        True,
                        "Electronics enclosure mounting holes usually need screw bosses.",
                        source,
                    )
            elif name == "possible_usb_cutout":
                cutouts = _get_path(design_spec, "requirements.cutouts")
                if not cutouts:
                    _add_suggestion(
                        suggestions,
                        design_spec,
                        "requirements.cutouts",
                        "add",
                        {
                            "type": "usb_c",
                            "face": "front",
                            "size_mm": [12.0, 6.0],
                            "offset_mm": [0.0, 8.0],
                        },
                        confidence,
                        True,
                        "Reference analysis detected a possible USB-C cutout. Default size and offset must be verified.",
                        source,
                    )
            elif name == "possible_dimension_reference":
                if confirmed_dimensions:
                    _suggest_confirmed_dimension_values(suggestions, design_spec, confirmed_dimensions, confidence, source)
                else:
                    warnings.append("Dimension reference exists, but dimensions have not been confirmed.")
            elif name in {"possible_pcb_reference", "pcb_reference"}:
                if design_spec.get("part_type") in {None, "", "unknown"}:
                    _add_suggestion(
                        suggestions,
                        design_spec,
                        "part_type",
                        "set",
                        "pcb_mounting_plate",
                        confidence,
                        True,
                        "Reference analysis detected a PCB/board reference.",
                        source,
                    )
                _suggest_board_size_from_confirmed(suggestions, design_spec, confirmed_dimensions, confidence, source)
            elif name in {"possible_bracket_reference", "bracket_reference"}:
                if design_spec.get("part_type") in {None, "", "unknown"}:
                    _add_suggestion(
                        suggestions,
                        design_spec,
                        "part_type",
                        "set",
                        "simple_bracket",
                        confidence,
                        True,
                        "Reference analysis detected a bracket reference.",
                        source,
                    )

        suggestions = _dedupe_suggestions(suggestions)
        for index, suggestion in enumerate(suggestions, start=1):
            suggestion["id"] = f"sug_{index:03d}"
        summary = "Generated safe design spec suggestions from reference analysis."
        if review_report and review_report.get("status") == "failed":
            warnings.append("Current review status is failed; inspect validation and review reports before applying suggestions.")
        report = {
            "run_id": run_id,
            "suggestion_mode": self.suggestion_mode,
            "status": "ready",
            "summary": summary,
            "suggestions": suggestions,
            "warnings": _unique(warnings),
            "errors": [],
        }
        write_spec_suggestions(run_dir, report)
        return report


class LLMSpecSuggester(BaseSpecSuggester):
    suggestion_mode = "llm"

    def generate_suggestions(self, run_id: str, run_dir: Path) -> dict[str, Any]:
        message = "LLM spec suggestion generation is not enabled yet. Use rule_based mode."
        report = {
            "run_id": run_id,
            "suggestion_mode": self.suggestion_mode,
            "status": "failed",
            "summary": message,
            "suggestions": [],
            "warnings": [],
            "errors": [message],
        }
        write_spec_suggestions(run_dir, report)
        raise ProviderNotConfigured(message)


def generate_spec_suggestions(run_id: str, run_dir: Path, mode: str = "rule_based") -> dict[str, Any]:
    normalized = mode.strip().lower().replace("-", "_")
    if normalized == "llm":
        return LLMSpecSuggester().generate_suggestions(run_id, run_dir)
    return RuleBasedSpecSuggester().generate_suggestions(run_id, run_dir)


def read_spec_suggestions(run_dir: Path) -> dict[str, Any] | None:
    return read_spec_json(run_dir / "spec_suggestions.json")


def write_spec_suggestions(run_dir: Path, report: dict[str, Any]) -> Path:
    path = run_dir / "spec_suggestions.json"
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def read_applied_spec_suggestions(run_dir: Path) -> dict[str, Any] | None:
    return read_spec_json(run_dir / "applied_spec_suggestions.json")


def apply_spec_suggestions(
    source_design_spec: dict[str, Any],
    spec_suggestions: dict[str, Any],
    accepted_suggestion_ids: list[str],
) -> tuple[dict[str, Any], dict[str, Any]]:
    if not accepted_suggestion_ids:
        raise SpecSuggestionError("At least one accepted_suggestion_id is required.")
    accepted = set(accepted_suggestion_ids)
    updated = copy.deepcopy(source_design_spec)
    applied: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    errors: list[str] = []

    by_id = {suggestion.get("id"): suggestion for suggestion in spec_suggestions.get("suggestions", [])}
    for suggestion_id in accepted_suggestion_ids:
        suggestion = by_id.get(suggestion_id)
        if not suggestion:
            errors.append(f"Unknown suggestion id: {suggestion_id}")
            continue
        target = suggestion.get("target")
        operation = suggestion.get("operation")
        try:
            _validate_suggestion(suggestion)
            old_value = copy.deepcopy(_get_path(updated, target))
            new_value = _apply_one(updated, target, operation, suggestion.get("suggested_value"))
            suggestion["status"] = "applied"
            applied.append(
                {
                    "id": suggestion_id,
                    "target": target,
                    "operation": operation,
                    "old_value": old_value,
                    "new_value": new_value,
                }
            )
        except SpecSuggestionError as exc:
            suggestion["status"] = "failed"
            errors.append(f"{suggestion_id}: {exc}")

    for suggestion in spec_suggestions.get("suggestions", []):
        if suggestion.get("id") not in accepted and suggestion.get("status") == "pending":
            skipped.append({"id": suggestion.get("id"), "target": suggestion.get("target"), "reason": "Not accepted."})

    report = {
        "accepted_suggestion_ids": accepted_suggestion_ids,
        "applied": applied,
        "skipped": skipped,
        "errors": errors,
    }
    if errors and not applied:
        raise SpecSuggestionError("; ".join(errors))
    return updated, report


def write_applied_spec_suggestions(
    run_dir: Path,
    source_run_id: str,
    new_run_id: str,
    accepted_suggestion_ids: list[str],
    application_report: dict[str, Any],
    spec_suggestions: dict[str, Any],
) -> Path:
    payload = {
        "source_run_id": source_run_id,
        "new_run_id": new_run_id,
        "accepted_suggestion_ids": accepted_suggestion_ids,
        "application_report": application_report,
        "spec_suggestions_snapshot": spec_suggestions,
    }
    path = run_dir / "applied_spec_suggestions.json"
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def read_spec_json(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def _read_json(path: Path) -> dict[str, Any]:
    data = read_spec_json(path)
    return data or {}


def _detected_features(reference_analysis: dict[str, Any]) -> list[dict[str, Any]]:
    features: list[dict[str, Any]] = []
    for entry in reference_analysis.get("references_analyzed", []) or []:
        reference_id = entry.get("reference_id")
        for feature in entry.get("detected_features", []) or []:
            if not isinstance(feature, dict):
                continue
            item = {**feature, "reference_id": reference_id}
            features.append(item)
    return features


def _suggest_if_needed(
    suggestions: list[dict[str, Any]],
    design_spec: dict[str, Any],
    target: str,
    operation: str,
    suggested_value: Any,
    confidence: float,
    requires_user_confirmation: bool,
    reason: str,
    source: dict[str, Any],
) -> None:
    if _get_path(design_spec, target) == suggested_value:
        return
    _add_suggestion(
        suggestions,
        design_spec,
        target,
        operation,
        suggested_value,
        confidence,
        requires_user_confirmation,
        reason,
        source,
    )


def _add_suggestion(
    suggestions: list[dict[str, Any]],
    design_spec: dict[str, Any],
    target: str,
    operation: str,
    suggested_value: Any,
    confidence: float,
    requires_user_confirmation: bool,
    reason: str,
    source: dict[str, Any],
) -> None:
    suggestion = {
        "id": "",
        "target": target,
        "operation": operation,
        "current_value": _get_path(design_spec, target),
        "suggested_value": suggested_value,
        "confidence": round(min(0.8, float(confidence)), 2),
        "requires_user_confirmation": requires_user_confirmation,
        "reason": reason,
        "source": source,
        "status": "pending",
    }
    _validate_suggestion(suggestion)
    suggestions.append(suggestion)


def _suggest_confirmed_dimension_values(
    suggestions: list[dict[str, Any]],
    design_spec: dict[str, Any],
    confirmed_dimensions: dict[str, Any] | None,
    confidence: float,
    source: dict[str, Any],
) -> None:
    if not confirmed_dimensions:
        return
    for item in confirmed_dimensions.get("dimensions", []) or []:
        target = item.get("target")
        value = item.get("value")
        if target not in ALLOWED_TARGETS:
            continue
        if _get_path(design_spec, target) == value:
            continue
        _add_suggestion(
            suggestions,
            design_spec,
            target,
            "set",
            value,
            confidence,
            False,
            f"Confirmed dimension is available for {target}.",
            source,
        )


def _suggest_board_size_from_confirmed(
    suggestions: list[dict[str, Any]],
    design_spec: dict[str, Any],
    confirmed_dimensions: dict[str, Any] | None,
    confidence: float,
    source: dict[str, Any],
) -> None:
    if not confirmed_dimensions:
        return
    for item in confirmed_dimensions.get("dimensions", []) or []:
        if item.get("target") != "requirements.board_size_mm":
            continue
        if _get_path(design_spec, "requirements.board_size_mm") is None:
            _add_suggestion(
                suggestions,
                design_spec,
                "requirements.board_size_mm",
                "set",
                item.get("value"),
                confidence,
                False,
                "Confirmed board size is available from dimension confirmation.",
                source,
            )


def _validate_suggestion(suggestion: dict[str, Any]) -> None:
    target = suggestion.get("target")
    operation = suggestion.get("operation")
    if target not in ALLOWED_TARGETS:
        raise SpecSuggestionError(f"Unsupported suggestion target: {target}")
    if operation not in ALLOWED_OPERATIONS:
        raise SpecSuggestionError(f"Unsupported suggestion operation: {operation}")
    status = suggestion.get("status", "pending")
    if status not in ALLOWED_SUGGESTION_STATUSES:
        raise SpecSuggestionError(f"Unsupported suggestion status: {status}")
    _validate_value(target, suggestion.get("suggested_value"), operation)


def _validate_value(target: str, value: Any, operation: str) -> None:
    if target == "part_type":
        if value not in {"electronics_enclosure", "pcb_mounting_plate", "simple_bracket"}:
            raise SpecSuggestionError("part_type suggestion must be a supported template.")
        return
    if target.endswith(".enabled"):
        if not isinstance(value, bool):
            raise SpecSuggestionError(f"{target}: suggested_value must be boolean.")
        return
    if target == "requirements.cutouts":
        if operation != "add":
            raise SpecSuggestionError("requirements.cutouts only supports add suggestions.")
        if not isinstance(value, dict):
            raise SpecSuggestionError("requirements.cutouts add value must be an object.")
        size = value.get("size_mm")
        offset = value.get("offset_mm")
        if not _is_positive_number_array(size, 2):
            raise SpecSuggestionError("requirements.cutouts size_mm must contain 2 positive numbers.")
        if offset is not None and not _is_number_array(offset, {2, 3}):
            raise SpecSuggestionError("requirements.cutouts offset_mm must contain 2 or 3 numbers.")
        return
    array_lengths = {
        "requirements.outer_size_mm": 3,
        "requirements.board_size_mm": 2,
        "requirements.base_size_mm": 3,
        "requirements.vertical_size_mm": 3,
    }
    if target in array_lengths:
        if not _is_positive_number_array(value, array_lengths[target]):
            raise SpecSuggestionError(f"{target}: suggested_value must contain {array_lengths[target]} positive numbers.")
        return
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise SpecSuggestionError(f"{target}: suggested_value must be numeric.")
    number = float(value)
    if target == "requirements.corner_radius_mm":
        if number < 0:
            raise SpecSuggestionError("requirements.corner_radius_mm must be >= 0.")
    elif number <= 0:
        raise SpecSuggestionError(f"{target}: suggested_value must be positive.")
    if target.endswith("diameter_mm") and number >= 20:
        raise SpecSuggestionError(f"{target}: diameter must be less than 20 mm.")


def _apply_one(root: dict[str, Any], target: str, operation: str, value: Any) -> Any:
    if operation == "set":
        _set_path(root, target, value)
        return value
    if operation == "merge":
        existing = _get_path(root, target)
        if not isinstance(existing, dict) or not isinstance(value, dict):
            raise SpecSuggestionError(f"{target}: merge requires object current and suggested values.")
        merged = {**existing, **value}
        _set_path(root, target, merged)
        return merged
    if operation == "add":
        existing = _get_path(root, target)
        if existing is None:
            existing = []
            _set_path(root, target, existing)
        if not isinstance(existing, list):
            raise SpecSuggestionError(f"{target}: add requires a list target.")
        existing.append(value)
        return existing
    raise SpecSuggestionError(f"Unsupported operation: {operation}")


def _get_path(root: dict[str, Any], target: str) -> Any:
    current: Any = root
    for token in target.split("."):
        if not isinstance(current, dict):
            return None
        current = current.get(token)
    return current


def _set_path(root: dict[str, Any], target: str, value: Any) -> None:
    current: Any = root
    tokens = target.split(".")
    for token in tokens[:-1]:
        if not isinstance(current, dict):
            raise SpecSuggestionError(f"{target}: invalid object path.")
        if token not in current or current[token] is None:
            current[token] = {}
        current = current[token]
    current[tokens[-1]] = value


def _is_positive_number_array(value: Any, length: int) -> bool:
    return _is_number_array(value, {length}) and all(float(item) > 0 for item in value)


def _is_number_array(value: Any, lengths: set[int]) -> bool:
    if not isinstance(value, list) or len(value) not in lengths:
        return False
    return all(isinstance(item, (int, float)) and not isinstance(item, bool) for item in value)


def _dedupe_suggestions(suggestions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[str, str, str]] = set()
    out: list[dict[str, Any]] = []
    for suggestion in suggestions:
        key = (
            suggestion["target"],
            suggestion["operation"],
            json.dumps(suggestion["suggested_value"], sort_keys=True),
        )
        if key in seen:
            continue
        seen.add(key)
        out.append(suggestion)
    return out


def _unique(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item in seen:
            continue
        seen.add(item)
        out.append(item)
    return out
