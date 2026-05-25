import copy
import json
from pathlib import Path
from typing import Any


COMMON_TARGETS = {
    "requirements.outer_size_mm",
    "requirements.wall_thickness_mm",
    "requirements.corner_radius_mm",
    "requirements.mounting_holes.diameter_mm",
    "requirements.mounting_holes.offset_from_edges_mm",
}
ELECTRONICS_TARGETS = {
    "requirements.lid.thickness_mm",
    "requirements.lid.clearance_mm",
    "requirements.screw_bosses.outer_diameter_mm",
    "requirements.screw_bosses.hole_diameter_mm",
    "requirements.screw_bosses.height_mm",
}
CUTOUT_TARGETS = {
    "requirements.cutouts[0].size_mm",
    "requirements.cutouts[0].offset_mm",
}
BRACKET_TARGETS = {
    "requirements.base_size_mm",
    "requirements.vertical_size_mm",
}
PCB_TARGETS = {
    "requirements.board_size_mm",
    "requirements.thickness_mm",
}
ALLOWED_TARGETS = COMMON_TARGETS | ELECTRONICS_TARGETS | CUTOUT_TARGETS | BRACKET_TARGETS | PCB_TARGETS

TARGET_LABELS = {
    "requirements.outer_size_mm": "Outer size",
    "requirements.wall_thickness_mm": "Wall thickness",
    "requirements.corner_radius_mm": "Corner radius",
    "requirements.mounting_holes.diameter_mm": "Mounting hole diameter",
    "requirements.mounting_holes.offset_from_edges_mm": "Mounting hole edge offset",
    "requirements.lid.thickness_mm": "Lid thickness",
    "requirements.lid.clearance_mm": "Lid clearance",
    "requirements.screw_bosses.outer_diameter_mm": "Screw boss outer diameter",
    "requirements.screw_bosses.hole_diameter_mm": "Screw boss hole diameter",
    "requirements.screw_bosses.height_mm": "Screw boss height",
    "requirements.cutouts[0].size_mm": "Cutout size",
    "requirements.cutouts[0].offset_mm": "Cutout offset",
    "requirements.base_size_mm": "Base size",
    "requirements.vertical_size_mm": "Vertical plate size",
    "requirements.board_size_mm": "Board size",
    "requirements.thickness_mm": "Thickness",
}

ARRAY_LENGTHS = {
    "requirements.outer_size_mm": 3,
    "requirements.base_size_mm": 3,
    "requirements.vertical_size_mm": 3,
    "requirements.board_size_mm": 2,
    "requirements.cutouts[0].size_mm": 2,
}


class DimensionConfirmationError(ValueError):
    pass


class DimensionConfirmationManager:
    def __init__(self, run_id: str, run_dir: Path) -> None:
        self.run_id = run_id
        self.run_dir = run_dir

    def extract_uncertainties(self) -> dict[str, Any]:
        uncertainties: list[dict[str, Any]] = []
        seen: set[tuple[str, str | None]] = set()
        seen_targets: set[str] = set()

        analysis = _read_json(self.run_dir / "reference_analysis.json")
        for entry in analysis.get("references_analyzed", []) or []:
            source_reference = entry.get("reference_id")
            for hint in entry.get("dimension_hints", []) or []:
                if hint.get("status") != "requires_user_confirmation":
                    continue
                item = self._uncertainty_from_hint(hint, source_reference)
                key = (item["target"], item.get("source_reference"))
                if key not in seen:
                    seen.add(key)
                    seen_targets.add(item["target"])
                    uncertainties.append(item)

        design_spec = _read_json(self.run_dir / "design_spec.json")
        reference_hints = design_spec.get("reference_hints", {}) if isinstance(design_spec, dict) else {}
        for hint in reference_hints.get("dimension_uncertainties", []) or []:
            item = self._uncertainty_from_hint(hint, hint.get("source_reference"))
            if item["target"] in seen_targets:
                continue
            key = (item["target"], item.get("source_reference"))
            if key not in seen:
                seen.add(key)
                seen_targets.add(item["target"])
                uncertainties.append(item)

        for index, item in enumerate(uncertainties, start=1):
            item["id"] = f"unc_{index:03d}"
        return {"run_id": self.run_id, "uncertainties": uncertainties}

    def confirm_dimensions(
        self,
        dimensions: list[dict[str, Any]],
        apply_to_current_design_spec: bool = False,
    ) -> tuple[dict[str, Any], dict[str, Any] | None]:
        design_spec = _read_json(self.run_dir / "design_spec.json")
        report, updated_spec = self.build_confirmed_report(dimensions, design_spec)
        self.write_confirmed_dimensions(report)
        if apply_to_current_design_spec:
            (self.run_dir / "design_spec.json").write_text(
                json.dumps(updated_spec, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            return report, updated_spec
        return report, None

    def build_confirmed_report(
        self,
        dimensions: list[dict[str, Any]],
        design_spec: dict[str, Any],
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        if not isinstance(dimensions, list) or not dimensions:
            raise DimensionConfirmationError("At least one dimension confirmation is required.")

        updated_spec = copy.deepcopy(design_spec)
        report_dimensions: list[dict[str, Any]] = []
        errors: list[str] = []

        for index, raw in enumerate(dimensions, start=1):
            try:
                normalized = self._validate_dimension(raw, updated_spec)
                old_value = _get_path(updated_spec, normalized["target"])
                _set_path(updated_spec, normalized["target"], normalized["value"])
                normalized["id"] = f"dim_{index:03d}"
                normalized["applied"] = True
                normalized["old_value"] = old_value
                report_dimensions.append(normalized)
            except DimensionConfirmationError as exc:
                errors.append(str(exc))

        if errors:
            raise DimensionConfirmationError("; ".join(errors))

        updated_spec["confirmed_dimensions"] = [
            {
                "id": dim["id"],
                "target": dim["target"],
                "label": dim["label"],
                "value": dim["value"],
                "unit": dim["unit"],
                "source_reference": dim.get("source_reference"),
                "reason": dim.get("reason", ""),
            }
            for dim in report_dimensions
        ]
        report = {
            "run_id": self.run_id,
            "source": "user_confirmation",
            "status": "confirmed",
            "dimensions": report_dimensions,
            "warnings": [],
            "errors": [],
        }
        return report, updated_spec

    def write_confirmed_dimensions(self, report: dict[str, Any]) -> Path:
        path = self.run_dir / "confirmed_dimensions.json"
        path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        return path

    def read_confirmed_dimensions(self) -> dict[str, Any] | None:
        return read_confirmed_dimensions(self.run_dir)

    def _uncertainty_from_hint(self, hint: dict[str, Any], source_reference: str | None) -> dict[str, Any]:
        target = normalize_target(hint.get("target"))
        return {
            "target": target,
            "label": TARGET_LABELS.get(target, _label_from_target(target)),
            "suggested_value": hint.get("value"),
            "unit": hint.get("unit") or "mm",
            "source_reference": source_reference,
            "reason": hint.get("reason") or "Dimension requires user confirmation.",
        }

    def _validate_dimension(self, raw: dict[str, Any], design_spec: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(raw, dict):
            raise DimensionConfirmationError("Each dimension confirmation must be an object.")
        target = normalize_target(raw.get("target"))
        if target not in ALLOWED_TARGETS:
            raise DimensionConfirmationError(f"Unsupported dimension target: {target}")
        unit = str(raw.get("unit") or "mm").strip()
        if unit != "mm":
            raise DimensionConfirmationError(f"{target}: unit must be 'mm'.")

        value = raw.get("value")
        value_type, normalized_value = _coerce_value(value, target)
        _validate_target_value(target, normalized_value, design_spec)

        label = str(raw.get("label") or TARGET_LABELS.get(target) or _label_from_target(target)).strip()
        return {
            "target": target,
            "label": label,
            "value": normalized_value,
            "unit": unit,
            "value_type": value_type,
            "source_reference": str(raw.get("source_reference") or "").strip() or None,
            "reason": str(raw.get("reason") or "User confirmed dimension.").strip(),
        }


def read_confirmed_dimensions(run_dir: Path) -> dict[str, Any] | None:
    return _read_json_or_none(run_dir / "confirmed_dimensions.json")


def normalize_target(target: Any) -> str:
    raw = str(target or "").strip()
    if raw in {"outer_size_mm", "wall_thickness_mm", "corner_radius_mm", "base_size_mm", "vertical_size_mm"}:
        return f"requirements.{raw}"
    if raw in {"board_size_mm", "thickness_mm"}:
        return f"requirements.{raw}"
    if raw.startswith("mounting_holes."):
        return f"requirements.{raw}"
    if raw.startswith("lid.") or raw.startswith("screw_bosses.") or raw.startswith("cutouts[0]."):
        return f"requirements.{raw}"
    return raw


def _coerce_value(value: Any, target: str) -> tuple[str, float | list[float]]:
    if isinstance(value, list):
        if not value:
            raise DimensionConfirmationError(f"{target}: array value cannot be empty.")
        try:
            numbers = [float(item) for item in value]
        except (TypeError, ValueError) as exc:
            raise DimensionConfirmationError(f"{target}: array value must contain only numbers.") from exc
        return "number_array", numbers
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise DimensionConfirmationError(f"{target}: value must be a number or number array.") from exc
    return "number", number


def _validate_target_value(target: str, value: float | list[float], design_spec: dict[str, Any]) -> None:
    if isinstance(value, list):
        required_length = ARRAY_LENGTHS.get(target)
        if required_length is not None and len(value) != required_length:
            raise DimensionConfirmationError(f"{target}: value must contain exactly {required_length} numbers.")
        if target == "requirements.cutouts[0].offset_mm" and len(value) not in {2, 3}:
            raise DimensionConfirmationError("requirements.cutouts[0].offset_mm: value must contain 2 or 3 numbers.")
        if any(number <= 0 for number in value):
            raise DimensionConfirmationError(f"{target}: all numeric values must be positive.")
    else:
        if target == "requirements.corner_radius_mm":
            if value < 0:
                raise DimensionConfirmationError("requirements.corner_radius_mm: value must be >= 0.")
        elif value <= 0:
            raise DimensionConfirmationError(f"{target}: numeric value must be positive.")

    if target in ARRAY_LENGTHS and not isinstance(value, list):
        raise DimensionConfirmationError(f"{target}: value must be a number array.")
    if target not in ARRAY_LENGTHS and target != "requirements.cutouts[0].offset_mm" and isinstance(value, list):
        raise DimensionConfirmationError(f"{target}: value must be a single number.")

    if target == "requirements.wall_thickness_mm":
        outer_size = _get_path(design_spec, "requirements.outer_size_mm")
        if isinstance(outer_size, list) and outer_size and isinstance(value, (int, float)):
            smallest_outer = min(float(item) for item in outer_size)
            if float(value) >= smallest_outer / 2:
                raise DimensionConfirmationError(
                    "requirements.wall_thickness_mm: wall thickness must be less than half the smallest outer dimension."
                )

    if target in {"requirements.mounting_holes.diameter_mm", "requirements.screw_bosses.hole_diameter_mm"}:
        if isinstance(value, list) or float(value) >= 20:
            raise DimensionConfirmationError(f"{target}: hole diameter must be greater than 0 and less than 20 mm.")


def _get_path(root: dict[str, Any], target: str) -> Any:
    current: Any = root
    for token in _target_tokens(target):
        if isinstance(token, int):
            if not isinstance(current, list) or token >= len(current):
                return None
            current = current[token]
        else:
            if not isinstance(current, dict):
                return None
            current = current.get(token)
    return current


def _set_path(root: dict[str, Any], target: str, value: Any) -> None:
    current: Any = root
    tokens = _target_tokens(target)
    for index, token in enumerate(tokens[:-1]):
        next_token = tokens[index + 1]
        if isinstance(token, int):
            if not isinstance(current, list):
                raise DimensionConfirmationError(f"{target}: invalid list target.")
            while len(current) <= token:
                current.append({} if not isinstance(next_token, int) else [])
            current = current[token]
        else:
            if not isinstance(current, dict):
                raise DimensionConfirmationError(f"{target}: invalid object target.")
            if token not in current or current[token] is None:
                current[token] = [] if isinstance(next_token, int) else {}
            current = current[token]

    final = tokens[-1]
    if isinstance(final, int):
        if not isinstance(current, list):
            raise DimensionConfirmationError(f"{target}: invalid list target.")
        while len(current) <= final:
            current.append(None)
        current[final] = value
    else:
        if not isinstance(current, dict):
            raise DimensionConfirmationError(f"{target}: invalid object target.")
        current[final] = value


def _target_tokens(target: str) -> list[str | int]:
    tokens: list[str | int] = []
    for segment in target.split("."):
        if "[" in segment and segment.endswith("]"):
            name, index_raw = segment[:-1].split("[", 1)
            tokens.append(name)
            tokens.append(int(index_raw))
        else:
            tokens.append(segment)
    return tokens


def _label_from_target(target: str) -> str:
    return target.rsplit(".", 1)[-1].replace("_", " ").replace("mm", "").strip().title()


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def _read_json_or_none(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    data = _read_json(path)
    return data if data else None
