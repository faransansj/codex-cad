import json
import re
import string
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from project_manager import ProjectManager
from run_annotations import write_annotations


PROJECT_ROOT = Path(__file__).resolve().parents[1]
HARNESS_ROOT = PROJECT_ROOT / "cad_harness"
TEMPLATES_ROOT = HARNESS_ROOT / "templates"
USER_TEMPLATES_ROOT = TEMPLATES_ROOT / "user"
BUILTIN_TEMPLATES_ROOT = TEMPLATES_ROOT / "builtin"
VALID_PARAMETER_TYPES = {"string", "number", "integer", "boolean", "select"}


class TemplateLibraryError(ValueError):
    pass


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def slugify(value: str) -> str:
    safe = re.sub(r"[^a-z0-9_]+", "_", value.lower()).strip("_")
    return safe or "template"


class TemplateLibrary:
    def __init__(self) -> None:
        USER_TEMPLATES_ROOT.mkdir(parents=True, exist_ok=True)
        BUILTIN_TEMPLATES_ROOT.mkdir(parents=True, exist_ok=True)

    def list_templates(self, filters: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        filters = filters or {}
        templates = [self._summary(item) for item in self._all_templates()]
        return [item for item in templates if self._matches(item, filters)]

    def get_template(self, template_id: str) -> dict[str, Any]:
        template = self._template_by_id(template_id)
        if not template:
            raise FileNotFoundError(template_id)
        return template

    def create_template(self, payload: dict[str, Any]) -> dict[str, Any]:
        template_id = payload.get("template_id") or f"user_{slugify(str(payload.get('name') or 'template'))}"
        template_id = self._unique_user_id(template_id)
        template = self._validate({**payload, "template_id": template_id, "source": "user"})
        self._write_user(template)
        return template

    def update_template(self, template_id: str, patch: dict[str, Any]) -> dict[str, Any]:
        existing = self.get_template(template_id)
        if existing.get("source") != "user":
            raise TemplateLibraryError("Built-in templates cannot be edited. Duplicate it first.")
        template = self._validate({**existing, **patch, "template_id": template_id, "source": "user"})
        self._write_user(template)
        return template

    def delete_template(self, template_id: str) -> dict[str, Any]:
        existing = self.get_template(template_id)
        if existing.get("source") != "user":
            raise TemplateLibraryError("Built-in templates cannot be deleted.")
        path = USER_TEMPLATES_ROOT / f"{template_id}.json"
        path.unlink(missing_ok=True)
        return {"deleted": True, "template_id": template_id}

    def duplicate_template(self, template_id: str) -> dict[str, Any]:
        existing = self.get_template(template_id)
        copy = {
            **existing,
            "template_id": self._unique_user_id(f"user_{slugify(existing.get('name', template_id))}"),
            "source": "user",
            "name": f"{existing.get('name', template_id)} Copy",
        }
        template = self._validate(copy)
        self._write_user(template)
        return template

    def instantiate(self, template_id: str, values: dict[str, Any] | None = None) -> dict[str, Any]:
        return instantiate_template(self.get_template(template_id), values or {})

    def generate_from_template(
        self,
        template_id: str,
        values: dict[str, Any] | None = None,
        project_id: str | None = None,
        auto_review: bool = True,
        review_mode: str = "rule_based",
        auto_readiness_check: bool = True,
    ) -> dict[str, Any]:
        from cad_runner import create_run, get_run_dir
        from manufacturing_readiness import ManufacturingReadinessChecker

        template = self.get_template(template_id)
        instance = instantiate_template(template, values or {})
        result = create_run(
            instance["prompt"],
            part_type_hint=instance["part_type_hint"],
            auto_review=auto_review,
            review_mode=review_mode,
            spec_builder_mode=instance["spec_builder_mode"],
        )
        run_id = result["run_id"]
        run_dir = get_run_dir(run_id)
        usage = {
            "template_id": template["template_id"],
            "template_name": template["name"],
            "source": template["source"],
            "values": instance["values"],
            "prompt": instance["prompt"],
            "created_at": now(),
        }
        (run_dir / "template_usage.json").write_text(json.dumps(usage, indent=2), encoding="utf-8")
        tags = ["template", template.get("category", "template"), *template.get("tags", [])]
        write_annotations(
            run_dir,
            {
                "display_name": template["name"],
                "tags": tags,
                "notes": f"Generated from prompt template {template['template_id']}. {template.get('notes', '')}".strip(),
            },
            run_id,
        )
        if project_id:
            ProjectManager().add_runs(project_id, [run_id])
        readiness_report = None
        if auto_readiness_check:
            readiness_report = ManufacturingReadinessChecker(run_id, run_dir, project_id=project_id).run(save=True)
        return {**result, "template_usage": usage, "readiness_report": readiness_report}

    def _all_templates(self) -> list[dict[str, Any]]:
        user_templates = []
        for path in sorted(USER_TEMPLATES_ROOT.glob("*.json")):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                user_templates.append(self._validate(data, touch=False))
            except Exception:
                continue
        return [*builtin_templates(), *user_templates]

    def _template_by_id(self, template_id: str) -> dict[str, Any] | None:
        for template in self._all_templates():
            if template["template_id"] == template_id:
                return template
        return None

    def _write_user(self, template: dict[str, Any]) -> None:
        (USER_TEMPLATES_ROOT / f"{template['template_id']}.json").write_text(
            json.dumps(template, indent=2), encoding="utf-8"
        )

    def _unique_user_id(self, template_id: str) -> str:
        base = slugify(template_id)
        if not base.startswith("user_"):
            base = f"user_{base}"
        candidate = base
        index = 2
        while (USER_TEMPLATES_ROOT / f"{candidate}.json").exists() or self._builtin_ids().__contains__(candidate):
            candidate = f"{base}_{index}"
            index += 1
        return candidate

    def _builtin_ids(self) -> set[str]:
        return {item["template_id"] for item in builtin_templates()}

    def _summary(self, template: dict[str, Any]) -> dict[str, Any]:
        return {
            key: template.get(key)
            for key in [
                "template_id",
                "source",
                "name",
                "description",
                "category",
                "part_type_hint",
                "spec_builder_mode",
                "tags",
                "notes",
                "recommended_profile",
                "created_at",
                "updated_at",
            ]
        }

    def _matches(self, template: dict[str, Any], filters: dict[str, Any]) -> bool:
        q = str(filters.get("q") or "").strip().lower()
        if q:
            haystack = " ".join(
                str(template.get(key) or "") for key in ["template_id", "name", "description", "category", "notes"]
            ).lower()
            haystack = f"{haystack} {' '.join(template.get('tags') or [])}"
            if q not in haystack:
                return False
        for key in ["category", "source"]:
            value = filters.get(key)
            if value and str(template.get(key)) != str(value):
                return False
        tag = filters.get("tag")
        if tag and str(tag).lower() not in {str(item).lower() for item in template.get("tags", [])}:
            return False
        return True

    def _validate(self, data: dict[str, Any], touch: bool = True) -> dict[str, Any]:
        required = ["template_id", "source", "name", "prompt_template", "part_type_hint"]
        missing = [key for key in required if not str(data.get(key) or "").strip()]
        if missing:
            raise TemplateLibraryError(f"Missing required template fields: {', '.join(missing)}.")
        source = str(data.get("source"))
        if source not in {"builtin", "user"}:
            raise TemplateLibraryError("source must be builtin or user.")
        parameters = data.get("parameters") or []
        if not isinstance(parameters, list):
            raise TemplateLibraryError("parameters must be a list.")
        names = set()
        for parameter in parameters:
            if not isinstance(parameter, dict):
                raise TemplateLibraryError("Each parameter must be an object.")
            name = str(parameter.get("name") or "").strip()
            if not name:
                raise TemplateLibraryError("Each parameter requires a name.")
            if name in names:
                raise TemplateLibraryError(f"Duplicate parameter: {name}.")
            names.add(name)
            if parameter.get("type") not in VALID_PARAMETER_TYPES:
                raise TemplateLibraryError(f"Invalid parameter type for {name}.")
            if parameter.get("type") == "select" and not parameter.get("options"):
                raise TemplateLibraryError(f"Select parameter {name} requires options.")
        default_values = data.get("default_values") or {}
        if not isinstance(default_values, dict):
            raise TemplateLibraryError("default_values must be an object.")
        created_at = data.get("created_at") or now()
        updated_at = now() if touch else data.get("updated_at") or created_at
        return {
            "template_id": str(data["template_id"]).strip(),
            "source": source,
            "name": str(data["name"]).strip(),
            "description": str(data.get("description") or ""),
            "category": str(data.get("category") or data.get("part_type_hint") or "general"),
            "part_type_hint": str(data["part_type_hint"]).strip(),
            "spec_builder_mode": str(data.get("spec_builder_mode") or "rule_based"),
            "prompt_template": str(data["prompt_template"]),
            "parameters": parameters,
            "default_values": default_values,
            "design_spec_seed": data.get("design_spec_seed"),
            "tags": normalize_tags(data.get("tags") or []),
            "notes": str(data.get("notes") or ""),
            "recommended_profile": str(data.get("recommended_profile") or "Default FDM"),
            "created_at": created_at,
            "updated_at": updated_at,
        }


def instantiate_template(template: dict[str, Any], values: dict[str, Any] | None = None) -> dict[str, Any]:
    values = values or {}
    merged = {**(template.get("default_values") or {}), **values}
    warnings: list[str] = []
    errors: list[str] = []
    for parameter in template.get("parameters", []):
        name = parameter["name"]
        value = merged.get(name)
        if parameter.get("required") and value in {None, ""}:
            errors.append(f"{name} is required.")
            continue
        if value in {None, ""}:
            continue
        parameter_type = parameter.get("type")
        if parameter_type in {"number", "integer"}:
            try:
                number = float(value)
            except (TypeError, ValueError):
                errors.append(f"{name} must be a number.")
                continue
            if parameter_type == "integer":
                number = int(number)
            if parameter.get("min") is not None and number < float(parameter["min"]):
                errors.append(f"{name} must be at least {parameter['min']}.")
            if parameter.get("max") is not None and number > float(parameter["max"]):
                errors.append(f"{name} must be at most {parameter['max']}.")
            merged[name] = number
        elif parameter_type == "boolean":
            merged[name] = bool(value) if not isinstance(value, str) else value.lower() in {"1", "true", "yes", "on"}
        elif parameter_type == "select" and value not in parameter.get("options", []):
            errors.append(f"{name} must be one of: {', '.join(parameter.get('options', []))}.")
        else:
            merged[name] = str(value)
    placeholders = {field_name for _, field_name, _, _ in string.Formatter().parse(template["prompt_template"]) if field_name}
    missing_placeholders = sorted(placeholders - set(merged))
    if missing_placeholders:
        errors.append(f"Missing values for placeholders: {', '.join(missing_placeholders)}.")
    if errors:
        raise TemplateLibraryError("; ".join(errors))
    prompt = template["prompt_template"].format(**merged)
    unused_values = sorted(set(merged) - placeholders)
    if unused_values:
        warnings.append(f"Unused values: {', '.join(unused_values)}.")
    return {
        "prompt": prompt,
        "part_type_hint": template.get("part_type_hint"),
        "spec_builder_mode": template.get("spec_builder_mode", "rule_based"),
        "design_spec_seed": template.get("design_spec_seed"),
        "values": merged,
        "warnings": warnings,
    }


def normalize_tags(tags: list[Any]) -> list[str]:
    out: list[str] = []
    for tag in tags:
        value = re.sub(r"[^a-z0-9._-]+", "-", str(tag).strip().lower()).strip("-")
        if value and value not in out:
            out.append(value)
    return out[:20]


def builtin_templates() -> list[dict[str, Any]]:
    created = "2026-05-26T00:00:00+00:00"
    return [
        _builtin(
            "builtin_esp32_enclosure",
            "ESP32 USB-C Enclosure",
            "Small electronics enclosure with lid, screw bosses, mounting holes, and USB-C cutout.",
            "electronics_enclosure",
            "Create a {board_name} electronics enclosure with outer size {outer_x} x {outer_y} x {outer_z} mm, wall thickness {wall_thickness} mm, USB-C cutout on the front, lid, screw bosses, four M3 mounting holes near the corners, and small outside fillets.",
            [
                _param("board_name", "Board name", "string", "ESP32-S3"),
                _param("outer_x", "Outer X mm", "number", 80, 10, 300),
                _param("outer_y", "Outer Y mm", "number", 50, 10, 300),
                _param("outer_z", "Outer Z mm", "number", 25, 5, 150),
                _param("wall_thickness", "Wall thickness mm", "number", 2.0, 0.8, 8),
            ],
            ["esp32", "enclosure", "usb-c"],
            "Dimensions are defaults and should be confirmed before manufacturing.",
            created,
        ),
        _builtin(
            "builtin_generic_enclosure",
            "Generic Electronics Enclosure",
            "Rectangular electronics enclosure with configurable size, lid, and optional front cutout.",
            "electronics_enclosure",
            "Create a rectangular electronics enclosure with outer size {outer_x} x {outer_y} x {outer_z} mm, wall thickness {wall_thickness} mm, {cutout_text}, removable lid, screw bosses, and mounting holes.",
            [
                _param("outer_x", "Outer X mm", "number", 100, 10, 400),
                _param("outer_y", "Outer Y mm", "number", 70, 10, 400),
                _param("outer_z", "Outer Z mm", "number", 35, 5, 200),
                _param("wall_thickness", "Wall thickness mm", "number", 2.0, 0.8, 8),
                {"name": "cutout_text", "label": "Cutout description", "type": "string", "default": "with a rectangular front cable cutout", "required": True},
            ],
            ["enclosure", "electronics"],
            "Uses the electronics enclosure CAD generator.",
            created,
        ),
        _builtin(
            "builtin_pcb_mounting_plate",
            "PCB Mounting Plate",
            "Flat plate with configurable board footprint and mounting holes.",
            "pcb_mounting_plate",
            "Create a PCB mounting plate. Board size is {board_x} x {board_y} mm. Thickness {thickness} mm. Add {screw_size} mounting holes {offset} mm from each corner.",
            [
                _param("board_x", "Board X mm", "number", 60, 10, 300),
                _param("board_y", "Board Y mm", "number", 40, 10, 300),
                _param("thickness", "Thickness mm", "number", 3, 0.8, 20),
                _param("offset", "Hole offset mm", "number", 5, 0, 50),
                {"name": "screw_size", "label": "Screw size", "type": "select", "options": ["M2", "M2.5", "M3", "M4"], "default": "M3", "required": True},
            ],
            ["pcb", "plate", "mount"],
            "Uses the PCB mounting plate CAD generator.",
            created,
        ),
        _builtin(
            "builtin_simple_l_bracket",
            "Simple L Bracket",
            "L-shaped bracket with base and vertical plate holes.",
            "simple_bracket",
            "Create an L bracket. Base is {base_x} x {base_y} x {thickness} mm. Vertical plate is {vertical_x} x {vertical_y} x {thickness} mm. Add {screw_size} holes.",
            [
                _param("base_x", "Base X mm", "number", 50, 10, 300),
                _param("base_y", "Base Y mm", "number", 30, 10, 200),
                _param("vertical_x", "Vertical X mm", "number", 50, 10, 300),
                _param("vertical_y", "Vertical Y mm", "number", 40, 10, 200),
                _param("thickness", "Thickness mm", "number", 4, 1, 30),
                {"name": "screw_size", "label": "Screw size", "type": "select", "options": ["M2", "M2.5", "M3", "M4"], "default": "M3", "required": True},
            ],
            ["bracket", "l-bracket"],
            "Uses the simple bracket CAD generator.",
            created,
        ),
        _builtin(
            "builtin_display_bezel",
            "Display Bezel",
            "Approximate display bezel prompt using the electronics enclosure generator.",
            "electronics_enclosure",
            "Create a shallow electronics enclosure display bezel with outer size {outer_x} x {outer_y} x {outer_z} mm, wall thickness {wall_thickness} mm, and a rectangular front opening for a {display_x} x {display_y} mm display.",
            [_param("outer_x", "Outer X mm", "number", 90, 20, 300), _param("outer_y", "Outer Y mm", "number", 55, 20, 300), _param("outer_z", "Depth mm", "number", 12, 5, 80), _param("wall_thickness", "Wall thickness mm", "number", 2, 0.8, 8), _param("display_x", "Display X mm", "number", 70, 10, 260), _param("display_y", "Display Y mm", "number", 35, 10, 260)],
            ["display", "bezel", "approximate"],
            "Approximate: current CAD generator does not have a dedicated bezel template.",
            created,
        ),
        _builtin(
            "builtin_sensor_mount_bracket",
            "Sensor Mount Bracket",
            "Approximate sensor mounting bracket using the simple bracket generator.",
            "simple_bracket",
            "Create a compact L bracket sensor mount. Base is {base_x} x {base_y} x {thickness} mm. Vertical plate is {vertical_x} x {vertical_y} x {thickness} mm. Add {screw_size} mounting holes.",
            [_param("base_x", "Base X mm", "number", 35, 10, 200), _param("base_y", "Base Y mm", "number", 25, 10, 160), _param("vertical_x", "Vertical X mm", "number", 35, 10, 200), _param("vertical_y", "Vertical Y mm", "number", 35, 10, 160), _param("thickness", "Thickness mm", "number", 3, 1, 20), {"name": "screw_size", "label": "Screw size", "type": "select", "options": ["M2", "M2.5", "M3"], "default": "M3", "required": True}],
            ["sensor", "bracket", "approximate"],
            "Approximate: maps to the simple L bracket CAD generator.",
            created,
        ),
    ]


def _builtin(template_id: str, name: str, description: str, part_type: str, prompt: str, parameters: list[dict[str, Any]], tags: list[str], notes: str, created: str) -> dict[str, Any]:
    defaults = {parameter["name"]: parameter.get("default") for parameter in parameters}
    return {
        "template_id": template_id,
        "source": "builtin",
        "name": name,
        "description": description,
        "category": part_type,
        "part_type_hint": part_type,
        "spec_builder_mode": "rule_based",
        "prompt_template": prompt,
        "parameters": parameters,
        "default_values": defaults,
        "design_spec_seed": None,
        "tags": tags,
        "notes": notes,
        "recommended_profile": "Default FDM",
        "created_at": created,
        "updated_at": created,
    }


def _param(name: str, label: str, parameter_type: str, default: Any, minimum: float | None = None, maximum: float | None = None) -> dict[str, Any]:
    out = {"name": name, "label": label, "type": parameter_type, "default": default, "required": True}
    if minimum is not None:
        out["min"] = minimum
    if maximum is not None:
        out["max"] = maximum
    return out
