import copy
import json
import math
import re
from pathlib import Path
from typing import Any


PLAN_FILENAME = "manual_override_plan.json"

COMMON_FIELDS = {
    "requirements.outer_size_mm": {
        "label": "Outer Size",
        "type": "number_array",
        "unit": "mm",
        "length": 3,
        "min": 1,
        "required": True,
        "description": "Overall enclosure size.",
    },
    "requirements.wall_thickness_mm": {
        "label": "Wall Thickness",
        "type": "number",
        "unit": "mm",
        "min": 0.4,
        "required": True,
        "description": "Wall thickness for enclosure-style parts.",
    },
    "requirements.corner_radius_mm": {
        "label": "Corner Radius",
        "type": "number",
        "unit": "mm",
        "min": 0,
        "required": False,
        "description": "Corner fillet radius.",
    },
}

PART_FIELDS = {
    "freeform_decomposition": {
        "requirements.anchor_length_mm": {
            "label": "전체 길이",
            "type": "number",
            "unit": "mm",
            "min": 1,
            "required": True,
            "description": "Image-only model anchor length. Rescales the whole generated model proportionally.",
        },
    },
    "electronics_enclosure": {
        **COMMON_FIELDS,
        "requirements.lid.enabled": {"label": "Lid Enabled", "type": "boolean", "required": False},
        "requirements.lid.thickness_mm": {"label": "Lid Thickness", "type": "number", "unit": "mm", "min": 0.4},
        "requirements.lid.clearance_mm": {"label": "Lid Clearance", "type": "number", "unit": "mm", "min": 0},
        "requirements.screw_bosses.enabled": {"label": "Screw Bosses Enabled", "type": "boolean"},
        "requirements.screw_bosses.outer_diameter_mm": {
            "label": "Boss Outer Diameter",
            "type": "number",
            "unit": "mm",
            "min": 0.4,
        },
        "requirements.screw_bosses.hole_diameter_mm": {
            "label": "Boss Hole Diameter",
            "type": "number",
            "unit": "mm",
            "min": 0.4,
        },
        "requirements.screw_bosses.height_mm": {"label": "Boss Height", "type": "number", "unit": "mm", "min": 0.4},
        "requirements.mounting_holes.enabled": {"label": "Mounting Holes Enabled", "type": "boolean"},
        "requirements.mounting_holes.diameter_mm": {
            "label": "Mounting Hole Diameter",
            "type": "number",
            "unit": "mm",
            "min": 0.4,
        },
        "requirements.mounting_holes.offset_from_edges_mm": {
            "label": "Mounting Hole Offset",
            "type": "number",
            "unit": "mm",
            "min": 0,
        },
        "requirements.cutouts": {
            "label": "Cutouts",
            "type": "array",
            "unit": "mm",
            "required": False,
            "description": "Array of cutout objects. Each cutout should include type, face, and size_mm.",
        },
    },
    "pcb_mounting_plate": {
        "requirements.board_size_mm": {
            "label": "Board Size",
            "type": "number_array",
            "unit": "mm",
            "length": 2,
            "min": 1,
            "required": True,
            "description": "PCB or plate footprint.",
        },
        "requirements.thickness_mm": {
            "label": "Plate Thickness",
            "type": "number",
            "unit": "mm",
            "min": 0.4,
            "required": True,
        },
        "requirements.mounting_holes.enabled": {"label": "Mounting Holes Enabled", "type": "boolean"},
        "requirements.mounting_holes.diameter_mm": {
            "label": "Mounting Hole Diameter",
            "type": "number",
            "unit": "mm",
            "min": 0.4,
        },
        "requirements.mounting_holes.offset_from_edges_mm": {
            "label": "Mounting Hole Offset",
            "type": "number",
            "unit": "mm",
            "min": 0,
        },
    },
    "simple_bracket": {
        "requirements.base_size_mm": {
            "label": "Base Size",
            "type": "number_array",
            "unit": "mm",
            "length": 3,
            "min": 1,
            "required": True,
        },
        "requirements.vertical_size_mm": {
            "label": "Vertical Size",
            "type": "number_array",
            "unit": "mm",
            "length": 3,
            "min": 1,
            "required": True,
        },
        "requirements.thickness_mm": {"label": "Thickness", "type": "number", "unit": "mm", "min": 0.4},
        "requirements.mounting_holes.enabled": {"label": "Mounting Holes Enabled", "type": "boolean"},
        "requirements.mounting_holes.diameter_mm": {
            "label": "Mounting Hole Diameter",
            "type": "number",
            "unit": "mm",
            "min": 0.4,
        },
    },
}


class SpecEditorError(ValueError):
    pass


class DesignSpecEditor:
    def __init__(self, run_id: str, run_dir: Path) -> None:
        self.run_id = run_id
        self.run_dir = run_dir
        self.design_spec = _read_json(run_dir / "design_spec.json")

    def editable_schema(self) -> dict[str, Any]:
        part_type = self.design_spec.get("part_type")
        fields = []
        warnings: list[str] = []
        definitions = PART_FIELDS.get(part_type)
        if not definitions:
            warnings.append(f"No editable field schema is available for part_type '{part_type}'.")
            definitions = {}
        for path, definition in definitions.items():
            fields.append({**definition, "path": path, "current_value": _get_path(self.design_spec, path)})
        return {"run_id": self.run_id, "part_type": part_type, "fields": fields, "warnings": warnings}

    def validate_edits(self, edits: list[dict[str, Any]]) -> dict[str, Any]:
        updated = copy.deepcopy(self.design_spec)
        warnings: list[str] = []
        errors: list[str] = []
        normalized: list[dict[str, Any]] = []
        fields = PART_FIELDS.get(self.design_spec.get("part_type"), {})

        if not edits:
            errors.append("At least one edit is required.")

        for edit in edits:
            path = edit.get("path")
            if path not in fields:
                errors.append(f"Unsupported editable path: {path}")
                continue
            value = edit.get("value")
            definition = fields[path]
            coerced = _coerce_value(value, definition, path, errors)
            if errors and coerced is None:
                continue
            old_value = copy.deepcopy(_get_path(updated, path))
            _set_path(updated, path, coerced)
            if old_value != coerced:
                normalized.append({"path": path, "old_value": old_value, "new_value": copy.deepcopy(coerced)})

        _validate_cross_field_rules(updated, warnings, errors)
        diff = [
            {
                "path": item["path"],
                "old_value": item["old_value"],
                "new_value": item["new_value"],
                "change_type": "changed" if item["old_value"] is not None else "added",
                "importance": _importance(item["path"]),
            }
            for item in normalized
        ]
        return {
            "run_id": self.run_id,
            "status": "valid" if not errors else "invalid",
            "diff": diff,
            "warnings": _unique(warnings),
            "errors": _unique(errors),
            "updated_design_spec": updated if not errors else None,
        }

    def apply_edits_to_copy(self, edits: list[dict[str, Any]]) -> tuple[dict[str, Any], dict[str, Any]]:
        validation = self.validate_edits(edits)
        if validation["status"] != "valid":
            raise SpecEditorError("; ".join(validation["errors"]))
        return validation["updated_design_spec"], validation


def read_manual_override_plan(run_dir: Path) -> dict[str, Any] | None:
    data = _read_json_or_none(run_dir / PLAN_FILENAME)
    return data if isinstance(data, dict) else None


def write_manual_override_plan(
    run_dir: Path,
    source_run_id: str,
    new_run_id: str,
    project_id: str | None,
    note: str,
    validation: dict[str, Any],
    post_apply: dict[str, Any],
) -> Path:
    payload = {
        "source_run_id": source_run_id,
        "new_run_id": new_run_id,
        "project_id": project_id,
        "note": note,
        "edits": [
            {"path": item["path"], "old_value": item["old_value"], "new_value": item["new_value"]}
            for item in validation.get("diff", [])
        ],
        "validation": {
            "status": validation.get("status"),
            "warnings": validation.get("warnings", []),
            "errors": validation.get("errors", []),
        },
        "post_apply": post_apply,
    }
    path = run_dir / PLAN_FILENAME
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def _coerce_value(value: Any, definition: dict[str, Any], path: str, errors: list[str]) -> Any:
    field_type = definition.get("type")
    if field_type == "boolean":
        if not isinstance(value, bool):
            errors.append(f"{path}: value must be boolean.")
            return None
        return value
    if field_type == "number":
        if not _is_number(value):
            errors.append(f"{path}: value must be a finite number.")
            return None
        number = float(value)
        min_value = definition.get("min")
        if min_value is not None and number < float(min_value):
            errors.append(f"{path}: value must be at least {min_value}.")
        return number
    if field_type == "number_array":
        if not isinstance(value, list):
            errors.append(f"{path}: value must be an array.")
            return None
        expected = definition.get("length")
        if expected and len(value) != int(expected):
            errors.append(f"{path}: value must contain {expected} numbers.")
            return None
        out = []
        for item in value:
            if not _is_number(item):
                errors.append(f"{path}: all values must be finite numbers.")
                return None
            out.append(float(item))
        min_value = definition.get("min")
        if min_value is not None and any(item < float(min_value) for item in out):
            errors.append(f"{path}: all values must be at least {min_value}.")
        return out
    if field_type == "array":
        if not isinstance(value, list):
            errors.append(f"{path}: value must be an array.")
            return None
        return copy.deepcopy(value)
    if field_type == "object":
        if not isinstance(value, dict):
            errors.append(f"{path}: value must be an object.")
            return None
        return copy.deepcopy(value)
    if field_type == "string":
        if not isinstance(value, str):
            errors.append(f"{path}: value must be a string.")
            return None
        return value
    errors.append(f"{path}: unsupported field type {field_type}.")
    return None


def _validate_cross_field_rules(spec: dict[str, Any], warnings: list[str], errors: list[str]) -> None:
    requirements = spec.get("requirements", {}) if isinstance(spec, dict) else {}
    part_type = spec.get("part_type")
    outer = requirements.get("outer_size_mm") or requirements.get("board_size_mm")
    thickness = requirements.get("wall_thickness_mm") if part_type == "electronics_enclosure" else requirements.get("thickness_mm")
    if _positive_number_array(outer) and _is_number(thickness):
        smallest = min(float(item) for item in outer)
        if float(thickness) >= smallest / 2:
            errors.append("Thickness must be smaller than half of the smallest relevant outer dimension.")
    if part_type == "simple_bracket":
        for key in ["base_size_mm", "vertical_size_mm"]:
            if not _positive_number_array(requirements.get(key)):
                errors.append(f"requirements.{key}: values must be positive.")

    bosses = requirements.get("screw_bosses") if isinstance(requirements.get("screw_bosses"), dict) else {}
    if bosses:
        outer_diameter = bosses.get("outer_diameter_mm")
        hole_diameter = bosses.get("hole_diameter_mm")
        if _is_number(outer_diameter) and _is_number(hole_diameter) and float(outer_diameter) <= float(hole_diameter):
            errors.append("Screw boss outer_diameter_mm must be larger than hole_diameter_mm.")

    holes = requirements.get("mounting_holes") if isinstance(requirements.get("mounting_holes"), dict) else {}
    if holes and holes.get("enabled") and not _positive_number(holes.get("diameter_mm")):
        errors.append("Mounting hole diameter must be positive when mounting holes are enabled.")

    lid = requirements.get("lid") if isinstance(requirements.get("lid"), dict) else {}
    if lid and lid.get("enabled") and not _positive_number(lid.get("thickness_mm")):
        errors.append("Lid thickness must be positive when lid is enabled.")

    cutouts = requirements.get("cutouts")
    if cutouts is not None:
        if not isinstance(cutouts, list):
            errors.append("requirements.cutouts must be an array of objects.")
        else:
            for index, cutout in enumerate(cutouts):
                if not isinstance(cutout, dict):
                    errors.append(f"requirements.cutouts[{index}] must be an object.")
                    continue
                for key in ["type", "face", "size_mm"]:
                    if not cutout.get(key):
                        errors.append(f"requirements.cutouts[{index}] must include {key}.")
                size = cutout.get("size_mm")
                if not _positive_number_array(size) or len(size) != 2:
                    errors.append(f"requirements.cutouts[{index}].size_mm must contain 2 positive numbers.")
                if size == [12.0, 6.0] or size == [12, 6]:
                    warnings.append("USB-C cutout still uses placeholder [12, 6] dimensions.")


def _importance(path: str) -> str:
    if path in {"requirements.outer_size_mm", "requirements.board_size_mm", "requirements.base_size_mm", "requirements.vertical_size_mm"}:
        return "high"
    if "thickness" in path or "cutouts" in path or "screw_bosses" in path:
        return "medium"
    return "low"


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


def _get_path(data: dict[str, Any], target: str) -> Any:
    current: Any = data
    for part in target.split("."):
        if not isinstance(current, dict):
            return None
        current = current.get(part)
    return current


def _set_path(data: dict[str, Any], target: str, value: Any) -> None:
    parts = target.split(".")
    current: Any = data
    for part in parts[:-1]:
        if not isinstance(current, dict):
            raise SpecEditorError(f"Cannot set path through non-object segment: {part}")
        current = current.setdefault(part, {})
    current[parts[-1]] = value


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def _positive_number(value: Any) -> bool:
    return _is_number(value) and float(value) > 0


def _positive_number_array(value: Any) -> bool:
    return isinstance(value, list) and bool(value) and all(_positive_number(item) for item in value)


def _unique(items: list[str]) -> list[str]:
    return list(dict.fromkeys(items))
