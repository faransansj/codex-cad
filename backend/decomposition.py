import copy
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from cad_runner import RUNS_ROOT, _attach_render_report, _next_run_id, _write_json, ensure_storage, load_config
from freeform_runner import _execute, _failed_execution, _executable_code, validate_freeform_code
from llm_provider import provider_from_environment
from spec_builder import ARTIFACTS_KEY, RuleBasedSpecBuilder, extract_json_object
from validator import validate_run


PRIMITIVES = {"box", "box_filleted", "cylinder", "swept", "revolved", "tube"}
TEMPLATE_ROUTES = {"electronics_enclosure", "pcb_mounting_plate", "simple_bracket"}

STAGE_A_PROMPT = """You decompose a reference image of a single object into CAD-buildable parts.
Output ONLY the decomposition JSON (schema given). Rules:
- Identify the object class and break it into named subparts a machinist would
  recognize (e.g. a gun = stock, receiver, grip, magazine, trigger_guard,
  handguard, rail, optic, barrel, muzzle).
- Choose `primitive` by real geometry, NOT by what is easy:
  * round/tubular parts (barrels, suppressors, scope tubes, grips) -> cylinder/tube
  * smoothly tapered parts -> swept or revolved
  * blocky parts (receiver, magazine, rail) -> box_filleted with a small fillet,
    NEVER a stack of tiny boxes to fake a ridge.
- Place every non-root part relative to its parent and give a positive
  min_overlap_mm so unioned parts actually intersect. Never butt-join at zero gap.
- Express all positions/sizes as fractions of the overall bounding box; the
  harness applies the real scale from the anchor dimension.
- Never invent an absolute size from pixels. Put the overall scale in
  `overall.anchor` with a sensible class-typical default and
  needs_user_confirmation = true.
- If the shape cleanly matches a template (electronics_enclosure,
  pcb_mounting_plate, simple_bracket), set route="template" and part_type_hint
  instead of listing freeform subparts.

Schema:
{
  "object_class": "firearm_replica",
  "route": "template" | "freeform",
  "part_type_hint": null,
  "overall": {
    "bbox_ratio": [10.0, 1.0, 2.8],
    "symmetry": "bilateral_x",
    "anchor": {
      "axis": "x",
      "default_mm": 480,
      "needs_user_confirmation": true,
      "reason": "Image has no scale; 480mm is a typical replica length."
    }
  },
  "subparts": [
    {
      "name": "receiver",
      "primitive": "box_filleted",
      "rel_center": [0.0, 0.0, 0.0],
      "rel_size": [0.30, 1.0, 0.5],
      "fillet_mm": 2,
      "attach_to": null,
      "min_overlap_mm": null,
      "features": []
    }
  ],
  "assumptions": ["..."],
  "uncertainties": ["depth (y) estimated from a single view"]
}

Few-shot:
Input: one 3/4-view image of a compact SMG, no text.
Output:
{"object_class":"firearm_replica","route":"freeform","part_type_hint":null,"overall":{"bbox_ratio":[9.0,1.0,2.6],"symmetry":"bilateral_x","anchor":{"axis":"x","default_mm":460,"needs_user_confirmation":true,"reason":"Compact SMG replica; 460mm typical. No scale in image."}},"subparts":[{"name":"receiver","primitive":"box_filleted","rel_center":[0,0,0],"rel_size":[0.32,1.0,0.45],"fillet_mm":2,"attach_to":null,"min_overlap_mm":null,"features":[]},{"name":"handguard","primitive":"box_filleted","rel_center":[0.30,0,-0.05],"rel_size":[0.26,0.8,0.35],"fillet_mm":2,"attach_to":"receiver","min_overlap_mm":3,"features":[]},{"name":"barrel","primitive":"cylinder","rel_center":[0.55,0,0.05],"rel_size":[0.22,0.16,0.16],"attach_to":"handguard","min_overlap_mm":4,"features":[]},{"name":"rail","primitive":"box_filleted","rel_center":[0.05,0,0.4],"rel_size":[0.5,0.5,0.12],"fillet_mm":1,"attach_to":"receiver","min_overlap_mm":2,"features":[]},{"name":"optic","primitive":"cylinder","rel_center":[0.0,0,0.62],"rel_size":[0.2,0.5,0.5],"attach_to":"rail","min_overlap_mm":2,"features":[]},{"name":"grip","primitive":"swept","rel_center":[-0.05,0,-0.55],"rel_size":[0.12,0.45,0.6],"attach_to":"receiver","min_overlap_mm":3,"features":[]},{"name":"magazine","primitive":"box_filleted","rel_center":[0.12,0,-0.6],"rel_size":[0.12,0.5,0.7],"fillet_mm":1.5,"attach_to":"receiver","min_overlap_mm":3,"features":[]},{"name":"stock","primitive":"box_filleted","rel_center":[-0.42,0,-0.1],"rel_size":[0.28,0.7,0.7],"fillet_mm":3,"attach_to":"receiver","min_overlap_mm":4,"features":[]}],"assumptions":["Optic modeled as a cylindrical scope tube, not a box","Rail is one filleted bar, not stacked teeth"],"uncertainties":["Width (y) and exact stock shape estimated from a single 3/4 view"]}
"""


class DecompositionError(ValueError):
    pass


def analyze_images(images: list[str]) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    provider = provider_from_environment()
    prompt = STAGE_A_PROMPT
    if len(images) > 1:
        prompt += "\nMultiple reference images are attached. Fuse views: side gives length/height; top/front give width."
    raw = provider.complete(prompt, images=images)
    repair_attempts: list[dict[str, Any]] = []
    try:
        decomposition = validate_decomposition(extract_json_object(raw))
    except Exception as exc:
        repair_prompt = (
            f"{STAGE_A_PROMPT}\n\n"
            "The previous decomposition failed validation. Return JSON only with a corrected decomposition.\n"
            f"Validation error: {exc}\n"
            f"Previous output:\n{raw}"
        )
        try:
            repaired_raw = provider.complete(repair_prompt, images=images)
            repair_attempts.append({"attempt": 1, "validation_error": str(exc), "raw_output": repaired_raw})
            decomposition = validate_decomposition(extract_json_object(repaired_raw))
        except Exception as repair_exc:
            if repair_attempts:
                repair_attempts[-1]["repair_error"] = str(repair_exc)
            return None, {
                "mode": "image_decomposition",
                "fallback_used": True,
                "fallback_reason": str(repair_exc),
                "raw_llm_output": raw,
                "repair_attempts": repair_attempts,
            }
    return decomposition, {
        "mode": "image_decomposition",
        "provider": provider.__class__.__name__,
        "fallback_used": False,
        "raw_llm_output": raw,
        "repair_attempts": repair_attempts,
    }


def image_only_spec_or_decomposition(
    message: str,
    images: list[str],
    config: Any,
) -> tuple[str, dict[str, Any], dict[str, Any]]:
    decomposition, artifacts = analyze_images(images)
    if decomposition is None:
        spec = RuleBasedSpecBuilder().build(message, config, images=images)
        spec.setdefault("assumptions", []).append("Image decomposition failed; used existing rule-based fallback.")
        spec[ARTIFACTS_KEY] = {**spec.get(ARTIFACTS_KEY, {}), **artifacts}
        return "template", spec, artifacts
    if decomposition["route"] == "template":
        spec = RuleBasedSpecBuilder().build(message, config, decomposition.get("part_type_hint"), images=images)
        spec[ARTIFACTS_KEY] = {**spec.get(ARTIFACTS_KEY, {}), **artifacts}
        return "template", spec, artifacts
    return "freeform", decomposition, artifacts


def validate_decomposition(data: dict[str, Any]) -> dict[str, Any]:
    if data.get("route") not in {"template", "freeform"}:
        raise DecompositionError("route must be template or freeform.")
    _require_str(data, "object_class")
    overall = _require_dict(data, "overall")
    bbox_ratio = _number_array(overall.get("bbox_ratio"), "overall.bbox_ratio", 3, positive=True)
    anchor = _require_dict(overall, "anchor")
    axis = anchor.get("axis")
    if axis not in {"x", "y", "z"}:
        raise DecompositionError("overall.anchor.axis must be x, y, or z.")
    default_mm = _finite(anchor.get("default_mm"), "overall.anchor.default_mm")
    if default_mm <= 0:
        raise DecompositionError("overall.anchor.default_mm must be positive.")
    if not isinstance(anchor.get("reason"), str) or not anchor["reason"].strip():
        raise DecompositionError("overall.anchor.reason is required.")
    if not isinstance(anchor.get("needs_user_confirmation"), bool):
        raise DecompositionError("overall.anchor.needs_user_confirmation must be a boolean.")
    anchor["default_mm"] = default_mm
    overall["bbox_ratio"] = bbox_ratio

    if data["route"] == "template":
        hint = data.get("part_type_hint")
        if hint not in TEMPLATE_ROUTES:
            raise DecompositionError("template route requires a supported part_type_hint.")
        data["subparts"] = data.get("subparts") if isinstance(data.get("subparts"), list) else []
        return data

    subparts = data.get("subparts")
    if not isinstance(subparts, list) or not subparts:
        raise DecompositionError("freeform route requires subparts.")
    names: set[str] = set()
    roots = 0
    tiny_parts = 0
    for index, part in enumerate(subparts):
        if not isinstance(part, dict):
            raise DecompositionError(f"subparts[{index}] must be an object.")
        name = _require_str(part, "name")
        if name in names:
            raise DecompositionError(f"duplicate subpart name: {name}")
        names.add(name)
        if part.get("primitive") not in PRIMITIVES:
            raise DecompositionError(f"unsupported primitive for {name}: {part.get('primitive')}")
        part["rel_center"] = _number_array(part.get("rel_center"), f"{name}.rel_center", 3, positive=False)
        part["rel_size"] = _number_array(part.get("rel_size"), f"{name}.rel_size", 3, positive=True)
        if part["rel_size"][0] * part["rel_size"][1] * part["rel_size"][2] < 0.001:
            tiny_parts += 1
        if part.get("attach_to") is None:
            roots += 1
            if part.get("min_overlap_mm") is not None:
                raise DecompositionError(f"root part {name} must not set min_overlap_mm.")
        else:
            overlap = _finite(part.get("min_overlap_mm"), f"{name}.min_overlap_mm")
            if overlap <= 0:
                raise DecompositionError(f"{name}.min_overlap_mm must be positive.")
            part["min_overlap_mm"] = overlap
        if "fillet_mm" in part and part["fillet_mm"] is not None:
            fillet = _finite(part["fillet_mm"], f"{name}.fillet_mm")
            if fillet < 0:
                raise DecompositionError(f"{name}.fillet_mm must be non-negative.")
            part["fillet_mm"] = fillet
    if roots != 1:
        raise DecompositionError("freeform decomposition must have exactly one root part.")
    if tiny_parts > 8 or (len(subparts) > 12 and tiny_parts / len(subparts) > 0.5):
        raise DecompositionError("decomposition has too many tiny decorative parts; consolidate them into functional subparts.")
    for part in subparts:
        parent = part.get("attach_to")
        if parent is not None and parent not in names:
            raise DecompositionError(f"{part['name']} attaches to unknown part: {parent}")
    data["assumptions"] = _string_list(data.get("assumptions"))
    data["uncertainties"] = _string_list(data.get("uncertainties"))
    return data


def create_decomposition_run(
    decomposition: dict[str, Any],
    prompt: str,
    references: list[dict[str, Any]] | None = None,
    reference_files: list[tuple[str, bytes]] | None = None,
    metadata: dict[str, Any] | None = None,
    copy_assets_from_run_dir: Path | None = None,
    timeout_seconds: int = 60,
) -> dict[str, Any]:
    ensure_storage()
    run_id = _next_run_id()
    run_dir = RUNS_ROOT / run_id
    run_dir.mkdir(parents=False, exist_ok=False)
    config = load_config().model_dump()
    decomposition = validate_decomposition(copy.deepcopy(decomposition))
    code = decomposition_to_build123d(decomposition)
    design_spec = _design_spec(decomposition)

    persisted_references: list[dict[str, Any]] = []
    if reference_files:
        from reference_manager import create_references_json, save_reference_files

        persisted_references = save_reference_files(run_dir, reference_files, references)
        create_references_json(run_dir, persisted_references)
    elif references:
        from reference_manager import create_references_json

        create_references_json(run_dir, references)
        persisted_references = references
    elif copy_assets_from_run_dir:
        from reference_manager import copy_references

        persisted_references = copy_references(copy_assets_from_run_dir, run_dir)
    if persisted_references:
        design_spec["references"] = {"count": len(persisted_references)}

    (run_dir / "prompt.txt").write_text(prompt, encoding="utf-8")
    _write_json(run_dir / "manufacturing_config.json", config)
    _write_json(run_dir / "design_spec.json", design_spec)
    _write_json(run_dir / "decomposition.json", decomposition)
    if metadata and isinstance(metadata.get("decomposition_artifacts"), dict):
        _write_json(run_dir / "decomposition_artifacts.json", metadata["decomposition_artifacts"])
        raw_output = metadata["decomposition_artifacts"].get("raw_llm_output")
        if raw_output:
            (run_dir / "raw_decomposition_output.txt").write_text(str(raw_output), encoding="utf-8")
        repair_attempts = metadata["decomposition_artifacts"].get("repair_attempts")
        if repair_attempts:
            _write_json(run_dir / "decomposition_repair_attempts.json", {"attempts": repair_attempts})
    if metadata and metadata.get("fallback_reason"):
        _write_json(run_dir / "decomposition_fallback.json", {"fallback_reason": metadata["fallback_reason"]})
    _write_json(
        run_dir / "run_metadata.json",
        {
            "run_id": run_id,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "creation_mode": "image_decomposition",
            **(metadata or {}),
        },
    )
    _write_json(run_dir / "metadata.json", json.loads((run_dir / "run_metadata.json").read_text(encoding="utf-8")))
    if metadata and isinstance(metadata.get("chat_decision"), dict):
        _write_json(run_dir / "chat_decision.json", metadata["chat_decision"])

    attempts: list[dict[str, Any]] = []
    execution: dict[str, Any] = {}
    for attempt in range(2):
        try:
            validate_freeform_code(code)
            (run_dir / f"freeform_attempt_{attempt + 1}.py").write_text(code, encoding="utf-8")
            (run_dir / "model.py").write_text(_executable_code(code), encoding="utf-8")
            execution = _execute(run_dir, timeout_seconds)
        except Exception as exc:
            execution = _failed_execution(str(exc), timeout_seconds, skipped=True)
        report = _post_validate(run_id, run_dir, design_spec, config, execution, decomposition)
        attempts.append({"attempt": attempt + 1, "status": report["status"], "stderr": execution.get("stderr", "")})
        if report["status"] == "success":
            break
        if "disconnected_parts" not in report.get("errors", []):
            break
        code = decomposition_to_build123d(decomposition, repair_overlap_mm=4 * (attempt + 1))

    (run_dir / "freeform_source.py").write_text(code, encoding="utf-8")
    _write_json(run_dir / "freeform_attempts.json", {"run_id": run_id, "attempts": attempts})
    report = _attach_render_report(run_dir, report)
    return {"run_id": run_id, "run_dir": run_dir, "design_spec": design_spec, "validation_report": report}


def decomposition_to_build123d(decomposition: dict[str, Any], repair_overlap_mm: float = 0) -> str:
    validate_decomposition(copy.deepcopy(decomposition))
    bbox = _bbox_mm(decomposition)
    lines = [
        "from build123d import *",
        "import math",
        "",
        "parts = {}",
    ]
    for part in decomposition["subparts"]:
        name = _safe_name(part["name"])
        sx, sy, sz = [max(0.1, part["rel_size"][i] * bbox[i]) for i in range(3)]
        overlap = float(part.get("min_overlap_mm") or 0) + repair_overlap_mm
        if part.get("attach_to") is not None:
            sx += overlap
        cx, cy, cz = [part["rel_center"][i] * bbox[i] for i in range(3)]
        primitive = part["primitive"]
        fillet = min(float(part.get("fillet_mm") or 0), sx / 3, sy / 3, sz / 3)
        if primitive in {"box", "box_filleted"}:
            lines.append(f"{name} = Box({sx:.6f}, {sy:.6f}, {sz:.6f})")
            if primitive == "box_filleted" and fillet > 0:
                lines.append(f"{name} = fillet({name}.edges(), radius={fillet:.6f})")
        elif primitive in {"cylinder", "tube"}:
            radius = max(0.1, min(sy, sz) / 2)
            lines.append(f"{name} = Rot(0, 90, 0) * Cylinder(radius={radius:.6f}, height={sx:.6f})")
            if primitive == "tube":
                inner = max(0.05, radius * 0.62)
                lines.append(f"{name} = {name} - (Rot(0, 90, 0) * Cylinder(radius={inner:.6f}, height={sx + 0.2:.6f}))")
        else:
            # Conservative smooth placeholder for swept/revolved single-view estimates.
            radius = max(0.1, min(sx, sy) / 2)
            lines.append(f"{name} = Cylinder(radius={radius:.6f}, height={sz:.6f})")
        lines.append(f"{name} = Pos({cx:.6f}, {cy:.6f}, {cz:.6f}) * {name}")
        lines.append(f"parts[{part['name']!r}] = {name}")
    root = next(part["name"] for part in decomposition["subparts"] if part.get("attach_to") is None)
    lines.append(f"result = parts[{root!r}]")
    for part in decomposition["subparts"]:
        if part["name"] != root:
            lines.append(f"result = result + parts[{part['name']!r}]")
    return "\n".join(lines) + "\n"


def _built_as_for_part(part: dict[str, Any]) -> str:
    primitive = part["primitive"]
    if primitive in {"box", "box_filleted", "cylinder", "tube"}:
        return primitive
    if primitive in {"swept", "revolved"}:
        return "cylinder"
    return "unknown"


def _realized_primitives(decomposition: dict[str, Any]) -> list[dict[str, str]]:
    return [
        {
            "name": part["name"],
            "declared": part["primitive"],
            "built_as": _built_as_for_part(part),
        }
        for part in decomposition["subparts"]
    ]


def _post_validate(
    run_id: str,
    run_dir: Path,
    design_spec: dict[str, Any],
    config: dict[str, Any],
    execution: dict[str, Any],
    decomposition: dict[str, Any],
) -> dict[str, Any]:
    pre_errors = None
    if execution.get("returncode") == 0:
        solid_count = _solid_count(run_dir)
        if solid_count and solid_count > 1:
            pre_errors = ["disconnected_parts"]
    report = validate_run(run_id, run_dir, design_spec, config, execution, "freeform", pre_errors=pre_errors)
    smooth = {
        "declared_smooth_parts": [
            part["name"] for part in decomposition["subparts"] if part["primitive"] in {"cylinder", "tube", "swept", "revolved"}
        ],
        "stl_tessellation": "high_resolution_requested",
        "geometry_vs_tessellation": "geometry" if report["status"] == "failed" else "ok",
    }
    report["connectivity"] = {"solid_count": _solid_count(run_dir)}
    report["smoothness"] = smooth
    report["realized_primitives"] = _realized_primitives(decomposition)
    _write_json(run_dir / "validation_report.json", report)
    return report


def _solid_count(run_dir: Path) -> int | None:
    script = run_dir / "_count_solids.py"
    script.write_text(
        "import runpy\nns=runpy.run_path('model.py')\nobj=ns.get('result')\n"
        "print(len(getattr(obj, 'solids', lambda: [])()))\n",
        encoding="utf-8",
    )
    execution = _execute_script(run_dir, script.name)
    try:
        return int((execution.get("stdout") or "").strip().splitlines()[-1])
    except Exception:
        return None


def _execute_script(run_dir: Path, name: str) -> dict[str, Any]:
    import subprocess
    import sys

    completed = subprocess.run([sys.executable, name], cwd=run_dir, capture_output=True, text=True, timeout=30, check=False)
    return {"stdout": completed.stdout, "stderr": completed.stderr, "returncode": completed.returncode}


def _design_spec(decomposition: dict[str, Any]) -> dict[str, Any]:
    anchor = decomposition["overall"]["anchor"]
    bbox = _bbox_mm(decomposition)
    assumptions = list(decomposition.get("assumptions", []))
    assumptions.append(f"{anchor['reason']} 기본 전체 길이 {anchor['default_mm']} mm로 생성했습니다.")
    return {
        "project_name": decomposition.get("object_class", "image_decomposition"),
        "unit": "mm",
        "part_type": "freeform_decomposition",
        "requirements": {
            "outer_size_mm": bbox,
            "overall_size_mm": bbox,
            "anchor_length_mm": anchor["default_mm"],
            "anchor_axis": anchor["axis"],
            "anchor_reason": anchor["reason"],
            "decomposition": decomposition,
        },
        "assumptions": assumptions,
        "uncertainties": list(decomposition.get("uncertainties", [])),
    }


def _bbox_mm(decomposition: dict[str, Any]) -> list[float]:
    ratio = decomposition["overall"]["bbox_ratio"]
    anchor = decomposition["overall"]["anchor"]
    axis_index = {"x": 0, "y": 1, "z": 2}[anchor["axis"]]
    scale = anchor["default_mm"] / ratio[axis_index]
    return [value * scale for value in ratio]


def rescale_decomposition_spec(spec: dict[str, Any], anchor_length_mm: float) -> dict[str, Any]:
    updated = copy.deepcopy(spec)
    decomposition = updated["requirements"]["decomposition"]
    decomposition["overall"]["anchor"]["default_mm"] = float(anchor_length_mm)
    updated.update(_design_spec(decomposition))
    return updated


def _safe_name(value: str) -> str:
    text = "".join(ch if ch.isalnum() else "_" for ch in value)
    if not text or text[0].isdigit():
        text = f"part_{text}"
    return text


def _require_dict(data: dict[str, Any], key: str) -> dict[str, Any]:
    value = data.get(key)
    if not isinstance(value, dict):
        raise DecompositionError(f"{key} must be an object.")
    return value


def _require_str(data: dict[str, Any], key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value.strip():
        raise DecompositionError(f"{key} must be a non-empty string.")
    return value


def _finite(value: Any, label: str) -> float:
    if not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        raise DecompositionError(f"{label} must be a finite number.")
    return float(value)


def _number_array(value: Any, label: str, length: int, positive: bool) -> list[float]:
    if not isinstance(value, list) or len(value) != length:
        raise DecompositionError(f"{label} must be an array of length {length}.")
    numbers = [_finite(item, f"{label}[{index}]") for index, item in enumerate(value)]
    if positive and any(item <= 0 for item in numbers):
        raise DecompositionError(f"{label} values must be positive.")
    return numbers


def _string_list(value: Any) -> list[str]:
    return [str(item) for item in value] if isinstance(value, list) else []
