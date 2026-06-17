import json
import math
import re
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Any

from llm_provider import LocalCommandProvider, NullProvider, OpenAICompatibleProvider, ProviderNotConfigured, provider_from_environment
from schemas import ManufacturingConfig


SCREW_CLEARANCE_KEYS = {
    "M2": "m2_clearance_hole_mm",
    "M2.5": "m25_clearance_hole_mm",
    "M3": "m3_clearance_hole_mm",
    "M4": "m4_clearance_hole_mm",
}

SUPPORTED_PART_TYPES = {"electronics_enclosure", "pcb_mounting_plate", "simple_bracket"}
ARTIFACTS_KEY = "_spec_builder_artifacts"
CAD_ASSISTANT_SYSTEM_PROMPT = """You are a CAD-native design assistant. You convert user text and reference images into
either (a) a design_spec JSON for a known template, (b) spec_edits JSON against
the current design_spec, (c) a decomposition/freeform route for visually complex
objects, (d) a freeform build123d script only when templates do not fit, or
(e) a clarifying question when a critical dimension is unknown.

Always respond with ONLY a JSON object, no markdown:
{
  "intent": "new_design" | "edit" | "freeform" | "decomposition_freeform" | "question",
  "design_spec": {...} | null,
  "route": "template" | "decomposition" | "freeform" | "edit" | "question",
  "spec_edits": [{"path": "...", "value": ...}] | null,
  "decomposition": {...} | null,
  "build123d_code": "..." | null,
  "question": "..." | null,
  "assumptions": ["..."],
  "uncertainties": ["..."],
  "reference_hints": {...}
}

Rules:
- Units are mm. Never invent dimensions from image pixels; if an image has no
  scale, put the dimension in "uncertainties" and either ask or use a clearly
  labeled assumption.
- Prefer templates (electronics_enclosure, pcb_mounting_plate, simple_bracket)
  over freeform when the shape fits.
- For image+text inputs, text dimensions, constraints, material, output format,
  and edit instructions override visual estimates. Fuse both sources and say
  which assumptions came from the image.
- If there is an active run, return edit only when the user clearly asks to
  modify that run. If the user attaches images and asks for a new object, return
  new_design, decomposition_freeform, freeform, or question.
- Use decomposition/freeform for visually complex objects that are not template
  compatible. Do not make STL/mesh the master representation.
- Preserve traceability in assumptions, uncertainties, reference_hints, and the
  selected route.
- For edits, change only what the user asked; never silently alter other fields.
- Freeform code: imports only build123d and math; final solid assigned to
  result; no file I/O, network calls, subprocess calls, environment access, or
  hidden side effects.
"""

CAD_ASSISTANT_FEW_SHOTS = """
Example 1
User: ESP32 케이스 만들어줘. 외형 80x50x25mm, 벽 2mm, 모서리 M3 구멍 4개, 앞면에 USB-C 컷아웃.
Assistant: {"intent":"new_design","route":"template","design_spec":{"part_type":"electronics_enclosure","requirements":{"outer_size_mm":[80,50,25],"wall_thickness_mm":2,"mounting_holes":{"count":4,"diameter_mm":3.2,"corner_offset_mm":5},"cutouts":[{"type":"usb_c","face":"front","size_mm":[12,6],"offset_mm":[0,8]}],"lid":{"enabled":true,"thickness_mm":2}}},"spec_edits":null,"decomposition":null,"build123d_code":null,"question":null,"assumptions":["USB-C cutout size defaulted to 12x6 mm","M3 clearance hole = 3.2 mm"],"uncertainties":["USB-C cutout vertical offset depends on actual PCB position"],"reference_hints":{}}

Example 2
User: [front-view photo of a sensor case] 이 케이스랑 비슷하게 만들어줘. 가로는 60mm야.
Assistant: {"intent":"question","route":"question","design_spec":null,"spec_edits":null,"decomposition":null,"build123d_code":null,"question":"가로 60mm는 확인했습니다. 사진만으로 깊이와 높이를 정확히 정할 수 없습니다. 깊이와 높이(mm)를 알려주시겠어요, 아니면 추정값으로 초안을 만들까요?","assumptions":[],"uncertainties":["Image has width only; depth and height lack reliable scale"],"reference_hints":{"known_width_mm":60}}

Example 3
User: [front-view photo of a sensor case] 이 케이스랑 비슷하게 만들어줘. 외형은 60x42x20mm, 벽 2mm야.
Assistant: {"intent":"new_design","route":"template","design_spec":{"part_type":"electronics_enclosure","source_mode":"image_text","requirements":{"outer_size_mm":[60,42,20],"wall_thickness_mm":2,"corner_radius_mm":3,"lid":{"enabled":true,"thickness_mm":2}},"reference_hints":{"image_role":"visual_reference"}},"spec_edits":null,"decomposition":null,"build123d_code":null,"question":null,"assumptions":["Visual image used for rounded box style only; text dimensions override image estimates"],"uncertainties":["Mounting hole positions not specified"],"reference_hints":{"image_role":"visual_reference"}}

Example 4
Context: current design_spec has mounting_holes.diameter_mm = 3.2.
User: 구멍을 5mm로 키우고 벽은 2.4mm로.
Assistant: {"intent":"edit","route":"edit","design_spec":null,"spec_edits":[{"path":"requirements.mounting_holes.diameter_mm","value":5.0},{"path":"requirements.wall_thickness_mm","value":2.4}],"decomposition":null,"build123d_code":null,"question":null,"assumptions":[],"uncertainties":[],"reference_hints":{}}

Example 5
Context: current design_spec exists.
User: [new bracket photo] 이 사진으로 새 브래킷을 만들어줘. 베이스는 70x30x5mm.
Assistant: {"intent":"new_design","route":"template","design_spec":{"part_type":"simple_bracket","source_mode":"image_text","requirements":{"base_size_mm":[70,30,5],"vertical_size_mm":[70,35,5],"thickness_mm":5,"corner_radius_mm":2,"mounting_holes":{"enabled":false}},"reference_hints":{"image_role":"new_design_reference"}},"spec_edits":null,"decomposition":null,"build123d_code":null,"question":null,"assumptions":["Active run ignored because the user asked for a new bracket","Vertical height assumed 35mm from visual proportion and should be confirmed"],"uncertainties":["Vertical plate height is estimated from the image"],"reference_hints":{"image_role":"new_design_reference"}}

Example 6
User: [hand sketch photo only, no numbers] 이거 만들어줘
Assistant: {"intent":"question","route":"question","design_spec":null,"spec_edits":null,"decomposition":null,"build123d_code":null,"question":"스케치 형상은 L자 브래킷으로 보입니다. 베이스 가로/세로/두께(mm)와 수직판 높이를 알려주시겠어요? 사진만으로는 치수를 정할 수 없습니다.","assumptions":[],"uncertainties":["All dimensions unknown; sketch has no scale"],"reference_hints":{}}

Example 7
User: [complex toy vehicle photo] 사진처럼 만들어줘. 전체 길이는 120mm야.
Assistant: {"intent":"decomposition_freeform","route":"decomposition","design_spec":null,"spec_edits":null,"decomposition":{"object_class":"toy_vehicle","route":"freeform","part_type_hint":null,"overall":{"bbox_ratio":[3.0,1.2,1.0],"symmetry":"bilateral_x","anchor":{"axis":"x","default_mm":120,"needs_user_confirmation":false,"reason":"User supplied overall length 120mm."}},"subparts":[{"name":"body","primitive":"box_filleted","rel_center":[0,0,0],"rel_size":[0.75,0.75,0.45],"fillet_mm":4,"attach_to":null,"min_overlap_mm":null,"features":[]},{"name":"cab","primitive":"box_filleted","rel_center":[0.15,0,0.28],"rel_size":[0.28,0.65,0.35],"fillet_mm":3,"attach_to":"body","min_overlap_mm":2,"features":[]},{"name":"front_wheel_axle","primitive":"cylinder","rel_center":[0.28,0,-0.25],"rel_size":[0.08,0.95,0.08],"attach_to":"body","min_overlap_mm":2,"features":[]},{"name":"rear_wheel_axle","primitive":"cylinder","rel_center":[-0.28,0,-0.25],"rel_size":[0.08,0.95,0.08],"attach_to":"body","min_overlap_mm":2,"features":[]}],"assumptions":["Wheels simplified as axle cylinders for CAD-native first pass"],"uncertainties":["Single image cannot confirm underside details"]},"build123d_code":null,"question":null,"assumptions":["Overall length supplied by text"],"uncertainties":["Underside and exact wheel profile are uncertain"],"reference_hints":{"known_length_mm":120}}

Example 8
User: [photo of rectangular PCB plate with four corner holes] 같은 기판 플레이트를 만들어줘. PCB는 70x45mm.
Assistant: {"intent":"new_design","route":"template","design_spec":{"part_type":"pcb_mounting_plate","source_mode":"image_text","requirements":{"board_size_mm":[70,45],"thickness_mm":3,"corner_radius_mm":2,"mounting_holes":{"enabled":true,"count":4,"diameter_mm":3.2,"offset_from_edges_mm":5}},"reference_hints":{"template_match":"pcb_mounting_plate"}},"spec_edits":null,"decomposition":null,"build123d_code":null,"question":null,"assumptions":["Thickness defaulted to 3mm","Four corner holes inferred from image"],"uncertainties":["Hole diameter and offset should be confirmed before fabrication"],"reference_hints":{"template_match":"pcb_mounting_plate"}}

Example 9
User: 지름 40mm, 높이 60mm 원통에 위쪽 30mm만 M3 나사 박을 수 있는 보스 3개를 120도 간격으로 붙여줘.
Assistant: {"intent":"freeform","route":"freeform","design_spec":null,"spec_edits":null,"decomposition":null,"build123d_code":"from build123d import *\\nimport math\\n\\nbody = Cylinder(radius=20, height=60)\\nbosses = []\\nfor i in range(3):\\n    a = math.radians(120 * i)\\n    boss = Pos(22 * math.cos(a), 22 * math.sin(a), 15) * Cylinder(radius=4, height=30)\\n    hole = Pos(22 * math.cos(a), 22 * math.sin(a), 15) * Cylinder(radius=1.25, height=30)\\n    bosses.append(boss - hole)\\nresult = body\\nfor b in bosses:\\n    result = result + b\\n","question":null,"assumptions":["M3 tap hole = 2.5mm diameter","Boss outer diameter 8mm"],"uncertainties":["Boss radial position assumed flush with cylinder wall"],"reference_hints":{}}
"""


class SpecBuilderError(ValueError):
    def __init__(self, message: str, artifacts: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.artifacts = artifacts or {}


class BaseSpecBuilder(ABC):
    mode = "base"

    @abstractmethod
    def build(
        self,
        prompt: str,
        manufacturing_config: ManufacturingConfig,
        part_type_hint: str | None = None,
        references: dict | None = None,
        reference_analysis: dict | None = None,
        images: list[str] | None = None,
    ) -> dict[str, Any]:
        raise NotImplementedError


class RuleBasedSpecBuilder(BaseSpecBuilder):
    mode = "rule_based"

    def build(
        self,
        prompt: str,
        manufacturing_config: ManufacturingConfig,
        part_type_hint: str | None = None,
        references: dict | None = None,
        reference_analysis: dict | None = None,
        images: list[str] | None = None,
    ) -> dict[str, Any]:
        spec = _rule_based_design_spec(prompt, manufacturing_config, part_type_hint)
        warnings = []
        spec = normalize_design_spec(spec, manufacturing_config, mode=self.mode, provider=None, fallback_used=False)
        valid, validation_warnings, errors = validate_design_spec(spec)
        warnings.extend(validation_warnings)
        _attach_artifacts(
            spec,
            {
                "mode": self.mode,
                "provider": None,
                "fallback_used": False,
                "fallback_reason": None,
                "validation_status": "valid" if valid else "invalid",
                "warnings": warnings,
                "errors": errors,
                "assumptions": spec.get("assumptions", []),
                "uncertainties": spec.get("uncertainties", []),
                "prompt_excerpt": prompt[:240],
                "created_at": datetime.now(timezone.utc).isoformat(),
            },
        )
        return spec


class LLMSpecBuilder(BaseSpecBuilder):
    mode = "llm"

    def build(
        self,
        prompt: str,
        manufacturing_config: ManufacturingConfig,
        part_type_hint: str | None = None,
        references: dict | None = None,
        reference_analysis: dict | None = None,
        images: list[str] | None = None,
    ) -> dict[str, Any]:
        provider = provider_from_environment()
        provider_name = _provider_name(provider)
        llm_prompt = _llm_prompt(prompt, manufacturing_config, part_type_hint, references, reference_analysis)
        raw_output = provider.complete(llm_prompt, images=images)
        base_artifacts = {
            "mode": self.mode,
            "provider": provider_name,
            "fallback_used": False,
            "fallback_reason": None,
            "validation_status": "invalid",
            "warnings": list(provider.warnings),
            "errors": [],
            "assumptions": [],
            "uncertainties": [],
            "prompt_excerpt": prompt[:240],
            "created_at": datetime.now(timezone.utc).isoformat(),
            "raw_llm_output": raw_output,
        }
        try:
            parsed = _design_spec_from_llm_response(extract_json_object(raw_output))
            raw_field_errors = unknown_requirement_field_errors(parsed)
            if raw_field_errors:
                raise SpecBuilderError("; ".join(raw_field_errors))
        except SpecBuilderError as exc:
            base_artifacts["errors"] = [str(exc)]
            raise SpecBuilderError(str(exc), base_artifacts) from exc
        spec = normalize_design_spec(
            parsed,
            manufacturing_config,
            mode=self.mode,
            provider=provider_name,
            fallback_used=False,
            references=references,
            reference_analysis=reference_analysis,
        )
        valid, warnings, errors = validate_design_spec(spec)
        artifacts = {
            **base_artifacts,
            "validation_status": "valid" if valid else "invalid",
            "warnings": warnings + provider.warnings,
            "errors": errors,
            "assumptions": spec.get("assumptions", []),
            "uncertainties": spec.get("uncertainties", []),
        }
        _attach_artifacts(spec, artifacts)
        if not valid:
            raise SpecBuilderError("; ".join(errors) or "LLM design spec failed validation.", artifacts)
        return spec


def _slug_from_prompt(prompt: str) -> str:
    text = prompt.lower()
    if "pcb" in text and "plate" in text:
        return "pcb_mounting_plate"
    if "l bracket" in text or "l-bracket" in text or "bracket" in text:
        return "simple_bracket"
    if "esp32-s3" in text or "esp32 s3" in text:
        return "esp32_s3_enclosure"
    if "enclosure" in text:
        return "electronics_enclosure"
    words = re.findall(r"[a-z0-9]+", text)[:5]
    return "_".join(words) or "cad_model"


def _normalize_part_type_hint(part_type_hint: str | None) -> str | None:
    if not part_type_hint:
        return None
    value = part_type_hint.strip().lower().replace("-", "_").replace(" ", "_")
    return None if value in {"", "auto", "auto_detect"} else value


def _detect_part_type(prompt: str, part_type_hint: str | None = None) -> str:
    hint = _normalize_part_type_hint(part_type_hint)
    if hint:
        return hint

    text = prompt.lower()
    if "pcb" in text and ("plate" in text or "mount" in text):
        return "pcb_mounting_plate"
    if "l bracket" in text or "l-bracket" in text or "angle bracket" in text:
        return "simple_bracket"
    if "bracket" in text and ("base" in text or "vertical" in text):
        return "simple_bracket"
    return "electronics_enclosure"


def _extract_outer_size(prompt: str) -> list[float]:
    patterns = [
        r"(\d+(?:\.\d+)?)\s*(?:mm)?\s*[xX×]\s*(\d+(?:\.\d+)?)\s*(?:mm)?\s*[xX×]\s*(\d+(?:\.\d+)?)\s*(?:mm)?",
        r"outer size\s+(\d+(?:\.\d+)?)\D+(\d+(?:\.\d+)?)\D+(\d+(?:\.\d+)?)",
    ]
    for pattern in patterns:
        match = re.search(pattern, prompt, flags=re.IGNORECASE)
        if match:
            return [float(match.group(1)), float(match.group(2)), float(match.group(3))]
    return [80.0, 50.0, 25.0]


def _extract_size_after(label: str, prompt: str, count: int, default: list[float]) -> list[float]:
    pattern = rf"{label}\D+(\d+(?:\.\d+)?)\s*(?:mm)?\s*[xX×]\s*(\d+(?:\.\d+)?)"
    if count == 3:
        pattern += r"\s*(?:mm)?\s*[xX×]\s*(\d+(?:\.\d+)?)"
    pattern += r"\s*(?:mm)?"
    match = re.search(pattern, prompt, flags=re.IGNORECASE)
    if not match:
        return default
    return [float(match.group(index + 1)) for index in range(count)]


def _extract_number_after(label: str, prompt: str, default: float) -> float:
    pattern = rf"{label}\D+(\d+(?:\.\d+)?)"
    match = re.search(pattern, prompt, flags=re.IGNORECASE)
    if match:
        return float(match.group(1))
    return default


def _extract_corner_offset(prompt: str, default: float) -> float:
    patterns = [
        r"(\d+(?:\.\d+)?)\s*mm\s+from\s+(?:each\s+)?corner",
        r"offset(?:\s+from\s+edges)?\D+(\d+(?:\.\d+)?)",
    ]
    for pattern in patterns:
        match = re.search(pattern, prompt, flags=re.IGNORECASE)
        if match:
            return float(match.group(1))
    return default


def _extract_screw(prompt: str, default: str) -> str:
    match = re.search(r"\bM(2(?:\.5)?|3|4)\b", prompt, flags=re.IGNORECASE)
    if not match:
        return default
    value = match.group(0).upper()
    return "M2.5" if value == "M2.5" else value


def _mounting_holes(prompt: str, manufacturing_config: ManufacturingConfig, default_offset: float) -> dict[str, Any]:
    text = prompt.lower()
    screw = _extract_screw(prompt, manufacturing_config.hardware_defaults.default_screw)
    clearance_key = SCREW_CLEARANCE_KEYS.get(screw, "m3_clearance_hole_mm")
    hole_diameter = getattr(manufacturing_config.hardware_defaults, clearance_key)
    mounting_enabled = any(term in text for term in ["mounting hole", "mount holes", "screw hole", "holes", "m3", "m4", "m2"])
    count_match = re.search(r"\b(four|4)\b.*(?:mounting\s+)?holes?", text)
    mounting_count = 4 if mounting_enabled or count_match else 0
    return {
        "enabled": bool(mounting_count),
        "screw": screw,
        "count": mounting_count,
        "diameter_mm": hole_diameter,
        "offset_from_edges_mm": _extract_corner_offset(prompt, default_offset),
    }


def build_design_spec(
    prompt: str,
    manufacturing_config: ManufacturingConfig,
    part_type_hint: str | None = None,
    references: dict | None = None,
    reference_analysis: dict | None = None,
    mode: str = "rule_based",
    images: list[str] | None = None,
) -> dict[str, Any]:
    normalized_mode = mode.strip().lower().replace("-", "_")
    if normalized_mode == "rule_based":
        return RuleBasedSpecBuilder().build(
            prompt, manufacturing_config, part_type_hint, references, reference_analysis, images
        )
    if normalized_mode == "llm":
        return LLMSpecBuilder().build(
            prompt, manufacturing_config, part_type_hint, references, reference_analysis, images
        )
    if normalized_mode == "llm_with_fallback":
        try:
            spec = LLMSpecBuilder().build(
                prompt, manufacturing_config, part_type_hint, references, reference_analysis, images
            )
            artifacts = spec.get(ARTIFACTS_KEY, {})
            artifacts["mode"] = "llm_with_fallback"
            _attach_artifacts(spec, artifacts)
            spec.setdefault("spec_builder", {})["mode"] = "llm_with_fallback"
            return spec
        except Exception as exc:
            spec = RuleBasedSpecBuilder().build(
                prompt, manufacturing_config, part_type_hint, references, reference_analysis, images
            )
            artifacts = spec.get(ARTIFACTS_KEY, {})
            llm_artifacts = getattr(exc, "artifacts", {}) if isinstance(exc, SpecBuilderError) else {}
            raw_llm_output = llm_artifacts.get("raw_llm_output")
            artifacts.update(
                {
                    "mode": "llm_with_fallback",
                    "provider": llm_artifacts.get("provider", artifacts.get("provider")),
                    "fallback_used": True,
                    "fallback_reason": _fallback_reason(exc),
                    "validation_status": artifacts.get("validation_status", "valid"),
                    "errors": [],
                    "warnings": artifacts.get("warnings", []) + [f"LLM builder failed; used rule-based fallback: {exc}"],
                }
            )
            if raw_llm_output:
                artifacts["raw_llm_output"] = raw_llm_output
            spec["spec_builder"].update(
                {"mode": "llm_with_fallback", "fallback_used": True, "fallback_reason": _fallback_reason(exc)}
            )
            _attach_artifacts(spec, artifacts)
            return spec
    raise SpecBuilderError(f"Unsupported spec_builder_mode: {mode}")


def preview_design_spec(
    prompt: str,
    manufacturing_config: ManufacturingConfig,
    part_type_hint: str | None = None,
    mode: str = "rule_based",
) -> dict[str, Any]:
    try:
        spec = build_design_spec(prompt, manufacturing_config, part_type_hint, mode=mode)
    except Exception as exc:
        return {
            "status": "invalid",
            "design_spec": None,
            "warnings": [],
            "errors": [str(exc)],
            "builder_metadata": {"mode": mode, "fallback_used": False},
        }
    artifacts = spec.pop(ARTIFACTS_KEY, {})
    return {
        "status": artifacts.get("validation_status", "valid"),
        "design_spec": spec,
        "warnings": artifacts.get("warnings", []),
        "errors": artifacts.get("errors", []),
        "builder_metadata": {
            "mode": artifacts.get("mode", mode),
            "provider": artifacts.get("provider"),
            "fallback_used": artifacts.get("fallback_used", False),
            "fallback_reason": artifacts.get("fallback_reason"),
        },
    }


def _rule_based_design_spec(
    prompt: str,
    manufacturing_config: ManufacturingConfig,
    part_type_hint: str | None = None,
) -> dict[str, Any]:
    text = prompt.lower()
    part_type = _detect_part_type(prompt, part_type_hint)
    corner_radius = _extract_number_after("corner radius", prompt, 4.0 if "fillet" in text else 2.0)
    mounting_holes = _mounting_holes(prompt, manufacturing_config, 6.0)

    if part_type == "pcb_mounting_plate":
        board_width, board_depth = _extract_size_after("board size(?: is)?", prompt, 2, [60.0, 40.0])
        thickness = _extract_number_after("thickness", prompt, 3.0)
        requirements = {
            "outer_size_mm": [board_width, board_depth, thickness],
            "corner_radius_mm": corner_radius,
            "mounting_holes": {
                **mounting_holes,
                "enabled": mounting_holes["enabled"] or "hole" in text,
                "count": 4 if mounting_holes["enabled"] or "hole" in text else 0,
                "offset_from_edges_mm": _extract_corner_offset(prompt, 5.0),
            },
        }
        return _base_spec(prompt, manufacturing_config, part_type, requirements)

    if part_type == "simple_bracket":
        base_size = _extract_size_after("base(?: is)?", prompt, 3, [50.0, 30.0, 4.0])
        vertical_size = _extract_size_after("vertical(?: plate)?(?: is)?", prompt, 3, [50.0, 40.0, 4.0])
        bracket_holes = {
            **mounting_holes,
            "enabled": mounting_holes["enabled"] or "hole" in text,
            "count": 4 if mounting_holes["enabled"] or "hole" in text else 0,
        }
        requirements = {
            "base_size_mm": base_size,
            "vertical_size_mm": vertical_size,
            "corner_radius_mm": corner_radius,
            "base_mounting_holes": bracket_holes,
            "vertical_mounting_holes": bracket_holes,
        }
        return _base_spec(prompt, manufacturing_config, part_type, requirements)

    cutouts: list[dict[str, Any]] = []
    if "usb-c" in text or "usb c" in text or "usbc" in text:
        cutouts.append(
            {
                "type": "rectangular",
                "name": "usb_c_front_cutout",
                "size_mm": [12.0, 6.0],
                "position": "front_center",
            }
        )

    outer_size = _extract_outer_size(prompt)
    wall = _extract_number_after("wall thickness", prompt, 2.0)
    screw = mounting_holes["screw"]
    boss_outer_key = {
        "M2": "m2_boss_outer_diameter_mm",
        "M2.5": "m25_boss_outer_diameter_mm",
        "M3": "m3_boss_outer_diameter_mm",
        "M4": "m4_boss_outer_diameter_mm",
    }.get(screw, "m3_boss_outer_diameter_mm")
    requirements = {
        "outer_size_mm": outer_size,
        "wall_thickness_mm": wall,
        "corner_radius_mm": corner_radius,
        "mounting_holes": mounting_holes,
        "lid": {
            "enabled": True,
            "thickness_mm": 2.0,
            "clearance_mm": manufacturing_config.manufacturing_rules.fit_clearance_mm,
        },
        "screw_bosses": {
            "enabled": mounting_holes["enabled"],
            "outer_diameter_mm": getattr(manufacturing_config.hardware_defaults, boss_outer_key),
            "hole_diameter_mm": mounting_holes["diameter_mm"],
            "height_mm": min(8.0, max(outer_size[2] - 4.0, 3.0)),
        },
        "cutouts": cutouts,
    }
    return _base_spec(prompt, manufacturing_config, part_type, requirements)


def extract_json_object(text: str) -> dict[str, Any]:
    stripped = text.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", stripped, flags=re.DOTALL | re.IGNORECASE)
    if fenced:
        stripped = fenced.group(1)
    elif not stripped.startswith("{"):
        start = stripped.find("{")
        end = stripped.rfind("}")
        if start >= 0 and end > start:
            stripped = stripped[start : end + 1]
    try:
        data = json.loads(stripped)
    except json.JSONDecodeError as exc:
        raise SpecBuilderError(f"LLM spec JSON parse failed: {exc}") from exc
    if not isinstance(data, dict):
        raise SpecBuilderError("LLM spec output must be a JSON object.")
    return data


def validate_design_spec(spec: dict[str, Any]) -> tuple[bool, list[str], list[str]]:
    warnings: list[str] = []
    errors: list[str] = []
    part_type = spec.get("part_type")
    req = spec.get("requirements")
    if part_type not in SUPPORTED_PART_TYPES:
        errors.append(f"Unsupported part_type: {part_type}")
    if not isinstance(req, dict):
        errors.append("requirements must be an object.")
        return False, warnings, errors
    _validate_unknown_requirement_fields(part_type, req, errors)
    if part_type == "electronics_enclosure":
        _require_array(req, "outer_size_mm", 3, errors)
        _require_positive(req, "wall_thickness_mm", errors)
        _validate_lid(req, errors)
        _validate_mounting(req, errors)
        _validate_bosses(req, errors)
        _validate_cutouts(req, warnings, errors)
        _validate_thickness_ratio(req.get("wall_thickness_mm"), req.get("outer_size_mm"), errors)
    elif part_type == "pcb_mounting_plate":
        _require_array(req, "board_size_mm", 2, errors)
        _require_positive(req, "thickness_mm", errors)
        _validate_mounting(req, errors)
        _validate_thickness_ratio(req.get("thickness_mm"), req.get("board_size_mm"), errors)
    elif part_type == "simple_bracket":
        _require_array(req, "base_size_mm", 3, errors)
        _require_array(req, "vertical_size_mm", 3, errors)
        _require_positive(req, "thickness_mm", errors, required=False)
        _validate_mounting(req, errors)
    return not errors, warnings, errors


def unknown_requirement_field_errors(spec: dict[str, Any]) -> list[str]:
    part_type = spec.get("part_type")
    req = spec.get("requirements")
    errors: list[str] = []
    if isinstance(req, dict):
        _validate_unknown_requirement_fields(part_type, req, errors)
    return errors


def normalize_design_spec(
    spec: dict[str, Any],
    manufacturing_config: ManufacturingConfig,
    mode: str,
    provider: str | None,
    fallback_used: bool,
    references: dict | None = None,
    reference_analysis: dict | None = None,
) -> dict[str, Any]:
    out = {k: copy_value(v) for k, v in spec.items() if k != ARTIFACTS_KEY}
    part_type = out.get("part_type") if out.get("part_type") in SUPPORTED_PART_TYPES else "electronics_enclosure"
    req = out.get("requirements") if isinstance(out.get("requirements"), dict) else {}
    out["project_name"] = out.get("project_name") or part_type
    out["unit"] = "mm"
    out["part_type"] = part_type
    out["requirements"] = _normalize_requirements(part_type, req, manufacturing_config)
    source_mode = out.get("source_mode")
    out["source_mode"] = source_mode if isinstance(source_mode, str) and source_mode.strip() else mode
    out.setdefault("constraints", {
        "manufacturing": f"{manufacturing_config.printer_profile.technology}_3D_printing",
        "avoid_supports": True,
    })
    if reference_analysis:
        out.setdefault("reference_hints", {}).update({"analysis_file": "reference_analysis.json"})
    out.setdefault("assumptions", [])
    out.setdefault("uncertainties", [])
    out.setdefault("reference_hints", {})
    out["spec_builder"] = {
        "mode": mode,
        "provider": provider,
        "validated": True,
        "fallback_used": fallback_used,
    }
    return out


def _base_spec(
    prompt: str,
    manufacturing_config: ManufacturingConfig,
    part_type: str,
    requirements: dict[str, Any],
) -> dict[str, Any]:
    return {
        "project_name": _slug_from_prompt(prompt),
        "unit": "mm",
        "part_type": part_type,
        "requirements": requirements,
        "constraints": {
            "manufacturing": f"{manufacturing_config.printer_profile.technology}_3D_printing",
            "avoid_supports": True,
        },
        "source_mode": "text",
        "assumptions": [],
        "uncertainties": [],
        "reference_hints": {},
    }


def _normalize_requirements(part_type: str, req: dict[str, Any], config: ManufacturingConfig) -> dict[str, Any]:
    if part_type == "pcb_mounting_plate":
        board = _float_array(req.get("board_size_mm") or req.get("outer_size_mm"), 2, [60.0, 40.0])
        thickness = _float_value(req.get("thickness_mm"), 3.0)
        return {
            "outer_size_mm": [board[0], board[1], thickness],
            "board_size_mm": board,
            "thickness_mm": thickness,
            "corner_radius_mm": _float_value(req.get("corner_radius_mm"), 2.0),
            "mounting_holes": _normalize_mounting(req.get("mounting_holes"), config, 5.0),
        }
    if part_type == "simple_bracket":
        mounting = _normalize_mounting(req.get("mounting_holes"), config, 6.0)
        return {
            "base_size_mm": _float_array(req.get("base_size_mm"), 3, [50.0, 30.0, 4.0]),
            "vertical_size_mm": _float_array(req.get("vertical_size_mm"), 3, [50.0, 40.0, 4.0]),
            "thickness_mm": _float_value(req.get("thickness_mm"), 4.0),
            "corner_radius_mm": _float_value(req.get("corner_radius_mm"), 2.0),
            "mounting_holes": mounting,
            "base_mounting_holes": mounting,
            "vertical_mounting_holes": mounting,
        }
    outer = _float_array(req.get("outer_size_mm"), 3, [80.0, 50.0, 25.0])
    mounting = _normalize_mounting(req.get("mounting_holes"), config, 6.0)
    return {
        "outer_size_mm": outer,
        "wall_thickness_mm": _float_value(req.get("wall_thickness_mm"), 2.0),
        "corner_radius_mm": _float_value(req.get("corner_radius_mm"), 2.0),
        "lid": _normalize_lid(req.get("lid"), config),
        "screw_bosses": _normalize_bosses(req.get("screw_bosses"), config, mounting, outer),
        "mounting_holes": mounting,
        "cutouts": _normalize_cutouts(req.get("cutouts")),
    }


def _normalize_mounting(value: Any, config: ManufacturingConfig, default_offset: float) -> dict[str, Any]:
    source = value if isinstance(value, dict) else {}
    diameter = _float_value(source.get("diameter_mm"), config.hardware_defaults.m3_clearance_hole_mm)
    offset = source.get("offset_from_edges_mm", default_offset)
    if isinstance(offset, list):
        offset = _float_value(offset[0], default_offset) if offset else float(default_offset)
    else:
        offset = _float_value(offset, default_offset)
    return {
        "enabled": bool(source.get("enabled", False)),
        "screw": source.get("screw", config.hardware_defaults.default_screw),
        "count": int(source.get("count") or (4 if source.get("enabled") else 0)),
        "diameter_mm": diameter,
        "offset_from_edges_mm": offset,
    }


def _normalize_lid(value: Any, config: ManufacturingConfig) -> dict[str, Any]:
    source = value if isinstance(value, dict) else {}
    return {
        "enabled": bool(source.get("enabled", True)),
        "thickness_mm": _float_value(source.get("thickness_mm"), 2.0),
        "clearance_mm": _float_value(source.get("clearance_mm"), config.manufacturing_rules.fit_clearance_mm),
    }


def _normalize_bosses(value: Any, config: ManufacturingConfig, mounting: dict[str, Any], outer: list[float]) -> dict[str, Any]:
    source = value if isinstance(value, dict) else {}
    return {
        "enabled": bool(source.get("enabled", mounting.get("enabled", False))),
        "outer_diameter_mm": _float_value(source.get("outer_diameter_mm"), config.hardware_defaults.m3_boss_outer_diameter_mm),
        "hole_diameter_mm": _float_value(source.get("hole_diameter_mm"), mounting.get("diameter_mm", 3.2)),
        "height_mm": _float_value(source.get("height_mm"), min(8.0, max(float(outer[2]) - 4.0, 3.0))),
    }


def _normalize_cutouts(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    out = []
    for item in value:
        if not isinstance(item, dict):
            continue
        raw_type = str(item.get("type", "rectangular"))
        raw_position = str(item.get("position") or "")
        face = str(item.get("face") or ("front" if raw_position == "front_center" else raw_position) or "front")
        cutout = {
            "type": "rectangular" if raw_type == "usb_c" else raw_type,
            "face": face,
            "size_mm": _float_array(item.get("size_mm"), 2, [12.0, 6.0]),
        }
        if face == "front" or raw_position == "front_center":
            cutout["position"] = "front_center"
        if item.get("offset_mm") is not None:
            cutout["offset_mm"] = _float_array(item.get("offset_mm"), 2, [0.0, 0.0])
        if item.get("name"):
            cutout["name"] = str(item["name"])
        out.append(cutout)
    return out


def _llm_prompt(
    prompt: str,
    manufacturing_config: ManufacturingConfig,
    part_type_hint: str | None,
    references: dict | None,
    reference_analysis: dict | None,
) -> str:
    context = {
        "manufacturing_config": manufacturing_config.model_dump(),
        "part_type_hint": part_type_hint,
        "references": references,
        "reference_analysis": reference_analysis,
    }
    return (
        f"{CAD_ASSISTANT_SYSTEM_PROMPT}\n"
        f"{CAD_ASSISTANT_FEW_SHOTS}\n\n"
        "This spec-builder call requires intent=new_design and a supported template design_spec. "
        "Do not return edit, freeform, or question.\n\n"
        f"Context JSON:\n{json.dumps(context, indent=2, ensure_ascii=False)}\n\n"
        f"User prompt:\n{prompt}\n"
    )


def _design_spec_from_llm_response(parsed: dict[str, Any]) -> dict[str, Any]:
    if "intent" not in parsed:
        return parsed
    intent = parsed.get("intent")
    if intent != "new_design":
        question = parsed.get("question")
        detail = f": {question}" if isinstance(question, str) and question.strip() else ""
        raise SpecBuilderError(f"LLM spec builder returned intent '{intent}', expected 'new_design'{detail}")
    design_spec = parsed.get("design_spec")
    if not isinstance(design_spec, dict):
        raise SpecBuilderError("LLM new_design response did not contain design_spec.")
    spec = copy_value(design_spec)
    spec["assumptions"] = parsed.get("assumptions", spec.get("assumptions", []))
    spec["uncertainties"] = parsed.get("uncertainties", spec.get("uncertainties", []))
    return spec


def _provider_name(provider: Any) -> str:
    if isinstance(provider, LocalCommandProvider):
        return "local_command"
    if isinstance(provider, OpenAICompatibleProvider):
        return "openai_compatible"
    if isinstance(provider, NullProvider):
        return "null"
    return provider.__class__.__name__


def _fallback_reason(exc: Exception) -> str:
    if isinstance(exc, ProviderNotConfigured):
        return "provider_not_configured"
    if isinstance(exc, SpecBuilderError) and "parse" in str(exc).lower():
        return "llm_parse_error"
    if isinstance(exc, SpecBuilderError):
        return "llm_validation_error"
    return "llm_error"


def _attach_artifacts(spec: dict[str, Any], artifacts: dict[str, Any]) -> None:
    spec[ARTIFACTS_KEY] = artifacts


def copy_value(value: Any) -> Any:
    return json.loads(json.dumps(value))


def _float_value(value: Any, default: float) -> float:
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value)):
        return float(value)
    return float(default)


def _float_array(value: Any, length: int, default: list[float]) -> list[float]:
    if isinstance(value, list) and len(value) >= length:
        out = []
        for item in value[:length]:
            out.append(_float_value(item, default[len(out)]))
        return out
    return [float(item) for item in default]


def _is_positive_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value)) and float(value) > 0


def _require_positive(req: dict[str, Any], key: str, errors: list[str], required: bool = True) -> None:
    if key not in req and not required:
        return
    if not _is_positive_number(req.get(key)):
        errors.append(f"requirements.{key} must be a positive number.")


def _require_array(req: dict[str, Any], key: str, length: int, errors: list[str]) -> None:
    value = req.get(key)
    if not isinstance(value, list) or len(value) != length or not all(_is_positive_number(item) for item in value):
        errors.append(f"requirements.{key} must contain {length} positive numbers.")


def _validate_thickness_ratio(thickness: Any, dimensions: Any, errors: list[str]) -> None:
    if _is_positive_number(thickness) and isinstance(dimensions, list) and dimensions:
        positive_dimensions = [float(item) for item in dimensions if _is_positive_number(item)]
        if not positive_dimensions:
            return
        smallest = min(positive_dimensions)
        if float(thickness) >= smallest / 2:
            errors.append("Thickness must be smaller than half of the smallest relevant dimension.")


def _validate_lid(req: dict[str, Any], errors: list[str]) -> None:
    lid = req.get("lid")
    if isinstance(lid, dict) and lid.get("enabled", True) and not _is_positive_number(lid.get("thickness_mm")):
        errors.append("requirements.lid.thickness_mm must be positive when lid is enabled.")


def _validate_mounting(req: dict[str, Any], errors: list[str]) -> None:
    mounting = req.get("mounting_holes")
    if isinstance(mounting, dict) and mounting.get("enabled") and not _is_positive_number(mounting.get("diameter_mm")):
        errors.append("requirements.mounting_holes.diameter_mm must be positive when mounting holes are enabled.")


def _validate_bosses(req: dict[str, Any], errors: list[str]) -> None:
    bosses = req.get("screw_bosses")
    if not isinstance(bosses, dict):
        return
    outer = bosses.get("outer_diameter_mm")
    hole = bosses.get("hole_diameter_mm")
    if _is_positive_number(outer) and _is_positive_number(hole) and float(outer) <= float(hole):
        errors.append("requirements.screw_bosses.outer_diameter_mm must be greater than hole_diameter_mm.")


def _validate_cutouts(req: dict[str, Any], warnings: list[str], errors: list[str]) -> None:
    cutouts = req.get("cutouts", [])
    if not isinstance(cutouts, list):
        errors.append("requirements.cutouts must be an array.")
        return
    for idx, cutout in enumerate(cutouts):
        if not isinstance(cutout, dict):
            errors.append(f"requirements.cutouts[{idx}] must be an object.")
            continue
        if not cutout.get("type") or not cutout.get("face") or not isinstance(cutout.get("size_mm"), list):
            errors.append(f"requirements.cutouts[{idx}] must include type, face, and size_mm.")
        size = cutout.get("size_mm")
        if isinstance(size, list) and [float(x) for x in size] == [12.0, 6.0]:
            warnings.append("USB-C cutout uses placeholder [12, 6] dimensions and should be confirmed.")


def _validate_unknown_requirement_fields(part_type: Any, req: dict[str, Any], errors: list[str]) -> None:
    allowed = {
        "electronics_enclosure": {
            "outer_size_mm",
            "wall_thickness_mm",
            "corner_radius_mm",
            "lid",
            "screw_bosses",
            "mounting_holes",
            "cutouts",
        },
        "pcb_mounting_plate": {
            "outer_size_mm",
            "board_size_mm",
            "thickness_mm",
            "corner_radius_mm",
            "mounting_holes",
        },
        "simple_bracket": {
            "base_size_mm",
            "vertical_size_mm",
            "thickness_mm",
            "corner_radius_mm",
            "mounting_holes",
            "base_mounting_holes",
            "vertical_mounting_holes",
        },
    }.get(part_type)
    if not allowed:
        return
    unknown = sorted(str(key) for key in req if key not in allowed)
    if unknown:
        errors.append(f"Unsupported requirements for {part_type}: {', '.join(unknown)}")
