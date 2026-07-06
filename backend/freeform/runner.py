from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from cad_runner import RUNS_ROOT, _attach_render_report, _next_run_id, _write_json, ensure_storage, load_config
from reference_manager import create_references_json, save_reference_files

from .codegen import generate_code, repair_code
from .decomposer import decompose, validate_decomposition
from .repair import execute_with_repair
from .visual import run_visual_check


def create_freeform_generation_run(
    prompt: str,
    image_paths: list[str] | None = None,
    dimension_notes: str = "",
    visual_check: bool = False,
    timeout_seconds: int = 60,
    references: list[dict[str, Any]] | None = None,
    reference_files: list[tuple[str, bytes]] | None = None,
    decomposition: dict[str, Any] | None = None,
    code: str | None = None,
) -> dict[str, Any]:
    ensure_storage()
    run_id = _next_run_id()
    run_dir = RUNS_ROOT / run_id
    run_dir.mkdir(parents=False, exist_ok=False)
    config = load_config().model_dump()

    persisted_references: list[dict[str, Any]] = []
    if reference_files:
        persisted_references = save_reference_files(run_dir, reference_files, references)
        create_references_json(run_dir, persisted_references)
    elif references:
        create_references_json(run_dir, references)
        persisted_references = references

    decomposition = validate_decomposition(decomposition) if decomposition else decompose(prompt, image_paths, dimension_notes)
    _write_json(run_dir / "decomposition.json", decomposition)
    generated_code = code or generate_code(decomposition)
    design_spec = _design_spec(decomposition, persisted_references)

    (run_dir / "prompt.txt").write_text(prompt, encoding="utf-8")
    _write_json(run_dir / "manufacturing_config.json", config)
    _write_json(run_dir / "design_spec.json", design_spec)
    _write_json(
        run_dir / "run_metadata.json",
        {
            "run_id": run_id,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "creation_mode": "freeform",
            "mode": "freeform",
            "visual_check_requested": visual_check,
        },
    )
    _write_json(run_dir / "metadata.json", json.loads((run_dir / "run_metadata.json").read_text(encoding="utf-8")))

    report, attempts, final_code = execute_with_repair(
        run_id,
        run_dir,
        generated_code,
        decomposition,
        design_spec,
        config,
        repair_code,
        timeout_seconds=timeout_seconds,
        max_attempts=4,
    )
    visual_report = {"requested": visual_check, "status": "not_requested", "iterations": []}
    if visual_check and report.get("status") == "success":
        try:
            visual_report, patched = run_visual_check(run_dir, decomposition, image_paths or [], max_iterations=2)
            visual_iterations = 1
            while patched is not None and visual_iterations < 2:
                decomposition = patched
                _write_json(run_dir / "decomposition.json", decomposition)
                design_spec = _design_spec(decomposition, persisted_references)
                _write_json(run_dir / "design_spec.json", design_spec)
                generated_code = generate_code(decomposition)
                report, attempts, final_code = execute_with_repair(
                    run_id,
                    run_dir,
                    generated_code,
                    decomposition,
                    design_spec,
                    config,
                    repair_code,
                    timeout_seconds=timeout_seconds,
                    max_attempts=4,
                )
                if report.get("status") != "success":
                    visual_report = {
                        **visual_report,
                        "status": "regeneration_failed",
                        "regeneration_validation_status": report.get("status"),
                    }
                    break
                visual_report, patched = run_visual_check(run_dir, decomposition, image_paths or [], max_iterations=2)
                visual_iterations += 1
        except Exception as exc:
            visual_report = {"requested": True, "status": "failed", "error": str(exc), "iterations": []}
        report["visual_check"] = visual_report
        _write_json(run_dir / "validation_report.json", report)
    (run_dir / "freeform_source.py").write_text(final_code, encoding="utf-8")
    _write_json(run_dir / "freeform_attempts.json", {"run_id": run_id, "attempts": attempts})
    _write_json(
        run_dir / "freeform_repair_report.json",
        {
            "run_id": run_id,
            "attempt_count": len(attempts),
            "max_attempts": 4,
            "success": report.get("status") == "success",
            "attempts": attempts,
            "visual_check": visual_report,
        },
    )
    report = _attach_render_report(run_dir, report)
    return {
        "run_id": run_id,
        "run_dir": run_dir,
        "design_spec": design_spec,
        "decomposition": decomposition,
        "validation_report": report,
        "attempts": attempts,
    }


def _design_spec(decomposition: dict[str, Any], references: list[dict[str, Any]]) -> dict[str, Any]:
    assumptions = [
        f"{item['topic']}: {item['assumed_value']} ({item['reason']})"
        for item in decomposition.get("assumptions", [])
        if isinstance(item, dict)
    ]
    spec = {
        "project_name": decomposition.get("part_name", "freeform_model"),
        "unit": "mm",
        "part_type": "freeform",
        "requirements": {
            "outer_size_mm": decomposition.get("overall_bbox_mm", [0, 0, 0]),
            "overall_bbox_mm": decomposition.get("overall_bbox_mm", [0, 0, 0]),
            "feature_count": len(decomposition.get("features", [])),
            "decomposition": decomposition,
        },
        "assumptions": assumptions,
        "uncertainties": list(decomposition.get("ambiguities", [])),
    }
    if references:
        spec["references"] = {"count": len(references)}
    return spec
