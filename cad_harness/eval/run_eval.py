#!/usr/bin/env python3
from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from cad_runner import get_run_dir  # noqa: E402
from chat_service import process_chat  # noqa: E402
from freeform import create_freeform_generation_run  # noqa: E402


DEFAULT_SMOOTHNESS_DEFLECTION_THRESHOLD = 0.1
ROUND_BUILT_AS = {"cylinder", "tube", "swept", "revolved"}
SWEPT_BUILT_AS = {"swept", "revolved"}


def main() -> int:
    parser = argparse.ArgumentParser(description="Run image-only CAD mini-eval.")
    parser.add_argument("--manifest", default="cad_harness/eval/manifest.json")
    parser.add_argument("--results-dir", default="cad_harness/eval/results")
    parser.add_argument(
        "--smoothness-threshold",
        type=float,
        default=DEFAULT_SMOOTHNESS_DEFLECTION_THRESHOLD,
        help="Maximum allowed round-part tessellation deflection when numeric metadata is available.",
    )
    parser.add_argument(
        "--visual-check-case",
        default="",
        help="Run --visual-check for the matching freeform case id as a smoke test.",
    )
    parser.add_argument(
        "--mode-filter",
        choices=["all", "freeform", "image"],
        default="all",
        help="Limit cases by harness mode.",
    )
    parser.add_argument("--case-id", default="", help="Run only the matching case id.")
    args = parser.parse_args()

    manifest_path = (ROOT / args.manifest).resolve() if not Path(args.manifest).is_absolute() else Path(args.manifest)
    results_dir = (ROOT / args.results_dir).resolve() if not Path(args.results_dir).is_absolute() else Path(args.results_dir)
    image_dir = manifest_path.parent / "images"
    results_dir.mkdir(parents=True, exist_ok=True)

    manifest = _read_json(manifest_path)
    cases = manifest.get("cases")
    if not isinstance(cases, list):
        raise SystemExit("manifest must contain a cases array")
    if args.mode_filter == "freeform":
        cases = [case for case in cases if case.get("mode") == "freeform"]
    elif args.mode_filter == "image":
        cases = [case for case in cases if case.get("mode") != "freeform"]
    if args.case_id:
        cases = [case for case in cases if _case_id(case) == args.case_id]

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    config = {"smoothness_deflection_threshold": args.smoothness_threshold, "visual_check_case": args.visual_check_case}
    results = [_run_case(case, image_dir, timestamp, config) for case in cases]

    payload = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "manifest": str(manifest_path.relative_to(ROOT)),
        "config": config,
        "cases": results,
    }
    json_path = results_dir / f"eval_{timestamp}.json"
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    contact_path = results_dir / f"contact_{timestamp}.png"
    _write_contact_sheet(results, contact_path)

    print(_markdown_table(results))
    print(f"\nresults_json: {json_path.relative_to(ROOT)}")
    print(f"contact_sheet: {contact_path.relative_to(ROOT)}")
    return 1 if any(result["verdict"] == "FAIL" for result in results) else 0


def _run_case(case: dict[str, Any], image_dir: Path, timestamp: str, config: dict[str, Any]) -> dict[str, Any]:
    start = time.perf_counter()
    case_id = _case_id(case)
    result: dict[str, Any] = {
        "id": case_id,
        "image": case.get("image"),
        "status": "pending",
        "run_id": None,
        "time_seconds": 0.0,
        "metrics": {},
        "regressions": [],
        "verdict": "FAIL",
    }
    try:
        if case.get("mode") == "freeform":
            return _run_freeform_case(case, start, config)
        image_path = image_dir / _required_str(case, "image")
        if not image_path.exists():
            raise FileNotFoundError(f"image not found: {image_path.relative_to(ROOT)}")
        response = process_chat(_chat_request(case_id, image_path, timestamp))
        run_id = response.get("message", {}).get("run_id")
        if not run_id:
            raise RuntimeError("chat response did not include run_id")
        result["run_id"] = run_id
        result["status"] = "ok"
        result["metrics"] = _extract_metrics(get_run_dir(run_id))
        result["regressions"] = _score_case(case, result["metrics"], config)
        result["verdict"] = "PASS" if not result["regressions"] else "FAIL"
    except Exception as exc:
        result["status"] = "error"
        result["error"] = str(exc)
        result["regressions"] = ["error"]
    finally:
        result["time_seconds"] = round(time.perf_counter() - start, 3)
    return result


def _run_freeform_case(case: dict[str, Any], start: float, config: dict[str, Any]) -> dict[str, Any]:
    case_id = _case_id(case)
    result: dict[str, Any] = {
        "id": case_id,
        "mode": "freeform",
        "status": "pending",
        "run_id": None,
        "time_seconds": 0.0,
        "metrics": {},
        "regressions": [],
        "verdict": "FAIL",
    }
    try:
        response = create_freeform_generation_run(
            _required_str(case, "prompt"),
            dimension_notes=case.get("dimension_notes", ""),
            visual_check=bool(case.get("visual_check", False) or config.get("visual_check_case") == case_id),
        )
        run_id = response["run_id"]
        result["run_id"] = run_id
        result["status"] = "ok"
        result["metrics"] = _extract_freeform_metrics(get_run_dir(run_id))
        result["regressions"] = _score_freeform_case(case, result["metrics"])
        result["verdict"] = "PASS" if not result["regressions"] else "FAIL"
    except Exception as exc:
        result["status"] = "error"
        result["error"] = str(exc)
        result["regressions"] = ["error"]
    finally:
        result["time_seconds"] = round(time.perf_counter() - start, 3)
    return result


def _chat_request(case_id: str, image_path: Path, timestamp: str) -> SimpleNamespace:
    content_type = _content_type(image_path)
    encoded = base64.b64encode(image_path.read_bytes()).decode("ascii")
    image = SimpleNamespace(filename=image_path.name, content_base64=encoded, content_type=content_type)
    return SimpleNamespace(
        session_id=f"eval_{timestamp}_{case_id}",
        message="",
        images=[image],
        active_run_id=None,
    )


def _extract_metrics(run_dir: Path) -> dict[str, Any]:
    decomposition = _read_json(run_dir / "decomposition.json") if (run_dir / "decomposition.json").exists() else {}
    validation = _read_json(run_dir / "validation_report.json")
    attempts = _read_json(run_dir / "freeform_attempts.json") if (run_dir / "freeform_attempts.json").exists() else {}
    design_spec = _read_json(run_dir / "design_spec.json") if (run_dir / "design_spec.json").exists() else {}
    metadata = _read_json(run_dir / "run_metadata.json") if (run_dir / "run_metadata.json").exists() else {}

    route = decomposition.get("route")
    if route is None:
        route = "template" if validation.get("selected_template") != "freeform" else "freeform"
    solid_count = validation.get("connectivity", {}).get("solid_count")
    solid_count_source = "validation_report.connectivity.solid_count"
    if solid_count is None and route == "template" and _template_model_exported(validation):
        solid_count = 1
        solid_count_source = "template_export_success"
    return {
        "route": route,
        "object_class": decomposition.get("object_class") or design_spec.get("part_type"),
        "solid_count": solid_count,
        "solid_count_source": solid_count_source,
        "declared_primitives": {part.get("name"): part.get("primitive") for part in decomposition.get("subparts", [])},
        "realized_primitives": {
            part.get("name"): part.get("built_as") for part in validation.get("realized_primitives", [])
        },
        "smoothness": validation.get("smoothness", {}),
        "repair_attempts": _repair_attempts(attempts),
        "generation_status": validation.get("status"),
        "execution": validation.get("execution", {}),
        "created_at": metadata.get("created_at"),
    }


def _extract_freeform_metrics(run_dir: Path) -> dict[str, Any]:
    decomposition = _read_json(run_dir / "decomposition.json")
    validation = _read_json(run_dir / "validation_report.json")
    attempts = _read_json(run_dir / "freeform_attempts.json") if (run_dir / "freeform_attempts.json").exists() else {}
    return {
        "route": "freeform",
        "generation_status": validation.get("status"),
        "visual_check": validation.get("visual_check"),
        "expected_bbox_mm": decomposition.get("overall_bbox_mm"),
        "measured_bbox_mm": validation.get("geometry", {}).get("stl_bounding_box_mm"),
        "feature_count": len(decomposition.get("features", [])),
        "repair_attempts": _repair_attempts(attempts),
    }


def _template_model_exported(validation: dict[str, Any]) -> bool:
    files = validation.get("files", {})
    return (
        validation.get("status") == "success"
        and bool(files.get("step_exists"))
        and bool(files.get("stl_exists"))
        and validation.get("selected_template") != "freeform"
    )


def _score_case(case: dict[str, Any], metrics: dict[str, Any], config: dict[str, Any]) -> list[str]:
    regressions: list[str] = []
    if metrics.get("solid_count") != case.get("expected_solid_count"):
        regressions.append("disconnected")
    if metrics.get("route") != case.get("expected_route"):
        regressions.append("misrouted")

    realized = metrics.get("realized_primitives", {})
    for name in case.get("must_be_swept", []):
        if realized.get(name) not in SWEPT_BUILT_AS:
            regressions.append("silent_primitive_substitution")
            break
    if "silent_primitive_substitution" not in regressions:
        for name in case.get("must_be_round", []):
            if realized.get(name) not in ROUND_BUILT_AS:
                regressions.append("silent_primitive_substitution")
                break

    if _round_parts_are_faceted(metrics.get("smoothness", {}), case.get("must_be_round", []), config):
        regressions.append("faceted_round_part")
    return regressions


def _score_freeform_case(case: dict[str, Any], metrics: dict[str, Any]) -> list[str]:
    regressions: list[str] = []
    if metrics.get("generation_status") != "success":
        regressions.append("generation_failed")
    if metrics.get("feature_count") != case.get("expected_feature_count"):
        regressions.append("feature_count")
    expected_bbox = case.get("expected_bbox_mm")
    measured_bbox = metrics.get("measured_bbox_mm")
    if isinstance(expected_bbox, list) and isinstance(measured_bbox, list) and len(expected_bbox) == 3 and len(measured_bbox) == 3:
        for expected, measured in zip(expected_bbox, measured_bbox, strict=False):
            if expected and abs(float(measured) - float(expected)) > float(expected) * 0.10:
                regressions.append("bbox")
                break
    else:
        regressions.append("bbox_missing")
    attempts = metrics.get("repair_attempts")
    if attempts is not None and attempts > 4:
        regressions.append("too_many_repairs")
    return regressions


def _round_parts_are_faceted(smoothness: dict[str, Any], round_parts: list[str], config: dict[str, Any]) -> bool:
    if not round_parts:
        return False
    threshold = config["smoothness_deflection_threshold"]
    per_part = smoothness.get("parts", {})
    if isinstance(per_part, dict):
        for name in round_parts:
            part = per_part.get(name, {})
            if isinstance(part, dict) and "deflection" in part:
                try:
                    if float(part["deflection"]) > threshold:
                        return True
                except (TypeError, ValueError):
                    return True
    tessellation = smoothness.get("stl_tessellation")
    return tessellation not in {"high_resolution_requested", "ok", "within_threshold"}


def _repair_attempts(attempts_payload: dict[str, Any]) -> int | None:
    attempts = attempts_payload.get("attempts")
    if not isinstance(attempts, list):
        return None
    return max(0, len(attempts) - 1)


def _write_contact_sheet(results: list[dict[str, Any]], output_path: Path) -> None:
    os.environ.setdefault("MPLCONFIGDIR", "/tmp/codex_cad_matplotlib")
    import matplotlib.pyplot as plt

    count = max(1, len(results))
    cols = min(3, count)
    rows = (count + cols - 1) // cols
    fig, axes = plt.subplots(rows, cols, figsize=(4 * cols, 3.4 * rows))
    if not isinstance(axes, (list, tuple)):
        axes_list = [axes]
    else:
        axes_list = list(axes)
    axes_flat = []
    for axis in axes_list:
        if isinstance(axis, (list, tuple)):
            axes_flat.extend(axis)
        elif hasattr(axis, "flat"):
            axes_flat.extend(list(axis.flat))
        else:
            axes_flat.append(axis)

    for axis, result in zip(axes_flat, results, strict=False):
        axis.axis("off")
        image_path = _iso_path(result)
        if image_path and image_path.exists():
            axis.imshow(plt.imread(image_path))
        else:
            axis.text(0.5, 0.5, "no iso.png", ha="center", va="center")
        caption = f"{result['id']} {result['verdict']}"
        if result.get("regressions"):
            caption += "\n" + ", ".join(result["regressions"])
        axis.set_title(caption, fontsize=9)
    for axis in axes_flat[len(results) :]:
        axis.axis("off")
    fig.tight_layout()
    fig.savefig(output_path, dpi=160)
    plt.close(fig)


def _iso_path(result: dict[str, Any]) -> Path | None:
    run_id = result.get("run_id")
    if not run_id:
        return None
    return get_run_dir(run_id) / "renders" / "iso.png"


def _markdown_table(results: list[dict[str, Any]]) -> str:
    lines = [
        "| id | route | class | solids | round | swept | repair | time | verdict |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for result in results:
        metrics = result.get("metrics", {})
        lines.append(
            "| {id} | {route} | {klass} | {solids} | {round_} | {swept} | {repair} | {time_:.1f}s | {verdict} |".format(
                id=result["id"],
                route=_cell(metrics.get("route"), "misrouted" not in result.get("regressions", [])),
                klass=metrics.get("object_class") or "n/a",
                solids=_cell(metrics.get("solid_count"), "disconnected" not in result.get("regressions", [])),
                round_=_flag_cell(result, "faceted_round_part"),
                swept=_flag_cell(result, "silent_primitive_substitution"),
                repair=metrics.get("repair_attempts") if metrics.get("repair_attempts") is not None else "n/a",
                time_=result.get("time_seconds", 0.0),
                verdict=result["verdict"],
            )
        )
    return "\n".join(lines)


def _cell(value: Any, ok: bool) -> str:
    if value is None:
        return "n/a"
    suffix = "OK" if ok else "FAIL"
    return f"{value} {suffix}"


def _flag_cell(result: dict[str, Any], flag: str) -> str:
    if result.get("status") == "error":
        return "error"
    return "FAIL" if flag in result.get("regressions", []) else "OK"


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _content_type(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".png":
        return "image/png"
    if suffix in {".jpg", ".jpeg"}:
        return "image/jpeg"
    if suffix == ".webp":
        return "image/webp"
    return "application/octet-stream"


def _case_id(case: dict[str, Any]) -> str:
    return str(case.get("id") or "unnamed")


def _required_str(case: dict[str, Any], key: str) -> str:
    value = case.get(key)
    if not isinstance(value, str) or not value:
        raise ValueError(f"case {_case_id(case)} requires {key}")
    return value


if __name__ == "__main__":
    raise SystemExit(main())
