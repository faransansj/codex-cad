from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from llm_provider import ProviderNotConfigured, provider_from_environment
from renderer import render_run
from spec_builder import extract_json_object

from .decomposer import assert_vision_supported, validate_decomposition


SYSTEM_PROMPT = """You are a CAD visual verification assistant.
Compare generated CAD renders against the request/reference and decomposition.
Return ONLY valid JSON:
{
  "match": true,
  "discrepancies": [
    {"severity": "major | minor", "feature_id": "f2", "description": "..."}
  ]
}
Use severity="major" only when the generated model misses or badly alters a requested primary feature."""

PATCH_SYSTEM_PROMPT = """You patch decomposition.json for CAD regeneration.
Return ONLY the complete corrected decomposition JSON. Edit only features implicated by major discrepancies unless a dependency must change."""


def run_visual_check(
    run_dir: Path,
    decomposition: dict[str, Any],
    reference_images: list[str] | None,
    max_iterations: int = 2,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    provider = provider_from_environment()
    reference_images = reference_images or []
    history: list[dict[str, Any]] = []
    current = decomposition
    for iteration in range(1, max_iterations + 1):
        render_report = render_run(run_dir)
        render_images = _render_images(run_dir)
        images = render_images + reference_images
        assert_vision_supported(provider, images)
        prompt = _verification_prompt(current, render_report, bool(reference_images))
        try:
            raw = provider.complete(prompt, images=images, system_prompt=SYSTEM_PROMPT)
            report = _validate_visual_report(extract_json_object(raw))
        except ProviderNotConfigured:
            raise
        except Exception as exc:
            report = {
                "match": False,
                "discrepancies": [
                    {
                        "severity": "major",
                        "feature_id": "",
                        "description": f"Visual verification failed: {exc}",
                    }
                ],
            }
        history.append({"iteration": iteration, "report": report, "renders": [Path(path).name for path in render_images]})
        if not _has_major_discrepancy(report):
            return {"status": "pass", "iterations": history, "final_report": report}, None
        if iteration >= max_iterations:
            return {"status": "major_discrepancy", "iterations": history, "final_report": report}, None
        current = patch_decomposition(current, report)
        (run_dir / f"decomposition_visual_patch_{iteration}.json").write_text(
            json.dumps(current, indent=2),
            encoding="utf-8",
        )
        return {"status": "patched", "iterations": history, "final_report": report}, current
    return {"status": "not_run", "iterations": history}, None


def patch_decomposition(decomposition: dict[str, Any], visual_report: dict[str, Any]) -> dict[str, Any]:
    provider = provider_from_environment()
    prompt = (
        "Patch this decomposition based on the visual discrepancy report.\n\n"
        f"Visual report:\n{json.dumps(visual_report, indent=2)}\n\n"
        f"Decomposition:\n{json.dumps(decomposition, indent=2)}\n"
    )
    raw = provider.complete(prompt, system_prompt=PATCH_SYSTEM_PROMPT)
    return validate_decomposition(extract_json_object(raw))


def _verification_prompt(decomposition: dict[str, Any], render_report: dict[str, Any], has_reference: bool) -> str:
    return (
        "Assess whether the generated model matches the requested part.\n"
        "Images are ordered as generated renders iso, front, top, side, then original reference images if present.\n"
        f"Original reference image present: {has_reference}\n"
        f"Render report:\n{json.dumps(render_report, indent=2)}\n\n"
        f"decomposition.json:\n{json.dumps(decomposition, indent=2)}\n"
    )


def _render_images(run_dir: Path) -> list[str]:
    names = ["iso.png", "front.png", "top.png", "side.png"]
    paths = [run_dir / "renders" / name for name in names]
    missing = [path.name for path in paths if not path.exists()]
    if missing:
        raise FileNotFoundError(f"Missing visual-check render(s): {', '.join(missing)}")
    return [str(path) for path in paths]


def _validate_visual_report(data: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(data.get("match"), bool):
        raise ValueError("visual report match must be boolean.")
    discrepancies = data.get("discrepancies", [])
    if not isinstance(discrepancies, list):
        raise ValueError("visual report discrepancies must be a list.")
    normalized: list[dict[str, str]] = []
    for item in discrepancies:
        if not isinstance(item, dict):
            continue
        severity = item.get("severity")
        if severity not in {"major", "minor"}:
            continue
        normalized.append(
            {
                "severity": severity,
                "feature_id": str(item.get("feature_id", "")),
                "description": str(item.get("description", "")),
            }
        )
    return {"match": data["match"], "discrepancies": normalized}


def _has_major_discrepancy(report: dict[str, Any]) -> bool:
    return any(item.get("severity") == "major" for item in report.get("discrepancies", []))
