from __future__ import annotations

import copy
from typing import Any

from llm_provider import provider_from_environment
from spec_builder import extract_json_object


FEATURE_TYPES = {"base_solid", "hole", "pocket", "boss", "fillet", "chamfer", "pattern", "shell", "custom"}
KNOWN_VISION_MODEL_PREFIXES = (
    "gpt-4o",
    "gpt-4.1",
    "gpt-5",
    "o3",
    "o4",
    "gemini",
    "claude-3",
    "claude-sonnet",
    "claude-opus",
    "qwen-vl",
    "qwen2-vl",
    "qwen2.5-vl",
    "llama-3.2-vision",
    "pixtral",
    "llava",
)
KNOWN_TEXT_ONLY_MODEL_PREFIXES = (
    "gpt-3.5",
    "text-",
    "babbage",
    "davinci",
    "llama-3.1",
    "llama-3.3",
    "mistral-7b",
    "mixtral",
)

SYSTEM_PROMPT = """You are a CAD vision decomposer.
Return ONLY valid JSON matching the requested schema. Do not include prose.
Every dimension mentioned by the user must appear verbatim in feature.parameters.
Never silently round or substitute user-given numbers.
If a required dimension is missing, do not fail: record a sensible default in assumptions and use it explicitly.
All numeric dimensions are millimeters."""


def decompose(prompt: str, images: list[str] | None = None, dimension_notes: str = "") -> dict[str, Any]:
    provider = provider_from_environment()
    assert_vision_supported(provider, images or [])
    user_prompt = f"""Create decomposition.json for direct build123d generation.

Schema:
{{
  "part_name": "string",
  "overall_bbox_mm": [x, y, z],
  "units": "mm",
  "features": [
    {{
      "id": "f1",
      "type": "base_solid | hole | pocket | boss | fillet | chamfer | pattern | shell | custom",
      "description": "human-readable",
      "parameters": {{ "...": "numeric values in mm, all explicit" }},
      "depends_on": ["f0"]
    }}
  ],
  "ambiguities": ["list of things the image/prompt did not specify; resolved with stated assumptions"],
  "assumptions": [{{ "topic": "...", "assumed_value": "...", "reason": "..." }}]
}}

User prompt:
{prompt}

Dimension notes:
{dimension_notes or "(none)"}

Decomposition rules:
- For L brackets with a base plate thickness and a vertical leg height, overall_bbox_mm Z is base_thickness + vertical_leg_height unless the prompt explicitly says the leg height is already the total outside height.
- Patterns such as "four mounting holes", "8 radial spokes", or "5 concentric rings" may be represented as one pattern feature when all repeated elements share parameters.
"""
    raw = provider.complete(user_prompt, images=images or [], system_prompt=SYSTEM_PROMPT)
    return validate_decomposition(extract_json_object(raw))


def assert_vision_supported(provider: Any, image_paths: list[str]) -> None:
    if not image_paths:
        return
    model = _resolved_model(provider)
    if not getattr(provider, "supports_images", False):
        raise ValueError(
            f"Model '{model or provider.__class__.__name__}' does not support image input; set LLM_VISION_MODEL."
        )
    if model and not _model_supports_vision(model):
        raise ValueError(f"Model '{model}' does not support image input; set LLM_VISION_MODEL.")


def _resolved_model(provider: Any) -> str:
    return str(getattr(provider, "vision_model", None) or getattr(provider, "model", "") or "").strip()


def _model_supports_vision(model: str) -> bool:
    normalized = model.strip().lower()
    if any(normalized.startswith(prefix) for prefix in KNOWN_TEXT_ONLY_MODEL_PREFIXES):
        return False
    return any(normalized.startswith(prefix) for prefix in KNOWN_VISION_MODEL_PREFIXES)


def validate_decomposition(data: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(data)
    if not isinstance(result.get("part_name"), str) or not result["part_name"].strip():
        raise ValueError("decomposition.part_name is required.")
    bbox = _number_array(result.get("overall_bbox_mm"), "overall_bbox_mm", 3, positive=True)
    result["overall_bbox_mm"] = bbox
    if result.get("units") != "mm":
        raise ValueError("decomposition.units must be 'mm'.")
    features = result.get("features")
    if not isinstance(features, list) or not features:
        raise ValueError("decomposition.features must be a non-empty list.")
    ids: set[str] = set()
    for index, feature in enumerate(features):
        if not isinstance(feature, dict):
            raise ValueError(f"features[{index}] must be an object.")
        feature_id = feature.get("id")
        if not isinstance(feature_id, str) or not feature_id.strip():
            raise ValueError(f"features[{index}].id is required.")
        if feature_id in ids:
            raise ValueError(f"duplicate feature id: {feature_id}")
        ids.add(feature_id)
        if feature.get("type") not in FEATURE_TYPES:
            raise ValueError(f"unsupported feature type for {feature_id}: {feature.get('type')}")
        if not isinstance(feature.get("description"), str):
            feature["description"] = ""
        if not isinstance(feature.get("parameters"), dict):
            raise ValueError(f"{feature_id}.parameters must be an object.")
        depends_on = feature.get("depends_on", [])
        if depends_on is None:
            depends_on = []
        if not isinstance(depends_on, list) or not all(isinstance(item, str) for item in depends_on):
            raise ValueError(f"{feature_id}.depends_on must be a list of feature ids.")
        feature["depends_on"] = depends_on
    for feature in features:
        for dep in feature["depends_on"]:
            if dep not in ids:
                raise ValueError(f"{feature['id']} depends on unknown feature {dep}.")
    result["features"] = _topological_features(features)
    result["ambiguities"] = _string_list(result.get("ambiguities"))
    assumptions = result.get("assumptions", [])
    if not isinstance(assumptions, list):
        assumptions = []
    result["assumptions"] = [
        item
        for item in assumptions
        if isinstance(item, dict)
        and isinstance(item.get("topic"), str)
        and isinstance(item.get("assumed_value"), str)
        and isinstance(item.get("reason"), str)
    ]
    return result


def _topological_features(features: list[dict[str, Any]]) -> list[dict[str, Any]]:
    remaining = {feature["id"]: feature for feature in features}
    ordered: list[dict[str, Any]] = []
    done: set[str] = set()
    while remaining:
        ready = [fid for fid, feature in remaining.items() if all(dep in done for dep in feature["depends_on"])]
        if not ready:
            raise ValueError("feature dependency cycle detected.")
        for fid in ready:
            ordered.append(remaining.pop(fid))
            done.add(fid)
    return ordered


def _number_array(value: Any, name: str, length: int, positive: bool) -> list[float]:
    if not isinstance(value, list) or len(value) != length:
        raise ValueError(f"{name} must be a {length}-number array.")
    values: list[float] = []
    for item in value:
        number = float(item)
        if positive and number <= 0:
            raise ValueError(f"{name} values must be positive.")
        values.append(number)
    return values


def _string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str)]
