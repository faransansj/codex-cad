import json
import re
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from dimension_confirmation import read_confirmed_dimensions
from llm_provider import BaseLLMProvider, ProviderNotConfigured, provider_from_environment
from reference_analyzer import read_analysis as read_reference_analysis
from reference_manager import read_references
from run_comparator import list_comparison_reports
from spec_suggester import read_applied_spec_suggestions, read_spec_suggestions


ALLOWED_REVIEW_STATUSES = {"pass", "needs_revision", "failed"}
ALLOWED_SEVERITIES = {"low", "medium", "high"}
ALLOWED_ISSUE_TYPES = {"missing_feature", "manufacturability", "geometry", "spec_mismatch", "uncertainty"}
REQUIRED_CHECKS = {
    "has_design_spec",
    "has_validation_report",
    "has_renders",
    "has_step",
    "has_stl",
    "fits_build_volume",
    "wall_thickness_ok",
    "multipart_available",
    "has_references",
    "has_reference_analysis",
    "has_confirmed_dimensions",
    "has_spec_suggestions",
    "has_applied_spec_suggestions",
}


class BaseReviewer(ABC):
    @abstractmethod
    def review(self, run_id: str, run_dir: Path) -> dict[str, Any]:
        raise NotImplementedError


class RuleBasedReviewer(BaseReviewer):
    review_mode = "rule_based_mock"

    def review(self, run_id: str, run_dir: Path) -> dict[str, Any]:
        prompt = _read_text(run_dir / "prompt.txt")
        design_spec = _read_json(run_dir / "design_spec.json")
        manufacturing_config = _read_json(run_dir / "manufacturing_config.json")
        validation_report = _read_json(run_dir / "validation_report.json")
        renders = _available_renders(run_dir)
        references = read_references(run_dir)
        reference_analysis = read_reference_analysis(run_dir)
        confirmed_dimensions = read_confirmed_dimensions(run_dir)
        spec_suggestions = read_spec_suggestions(run_dir)
        applied_spec_suggestions = read_applied_spec_suggestions(run_dir)
        metadata = _read_json(run_dir / "run_metadata.json") or _read_json(run_dir / "metadata.json")
        comparisons = list_comparison_reports(run_dir)
        issues: list[dict[str, str]] = []

        checks = {
            "has_design_spec": bool(design_spec),
            "has_validation_report": bool(validation_report),
            "has_renders": bool(renders),
            "has_step": _exists(run_dir / "exports" / "model.step"),
            "has_stl": _exists(run_dir / "exports" / "model.stl"),
            "fits_build_volume": _fits_build_volume(design_spec, manufacturing_config, validation_report),
            "wall_thickness_ok": _wall_thickness_ok(validation_report),
            "multipart_available": _multipart_available(validation_report),
            "has_references": bool(references),
            "has_reference_analysis": reference_analysis is not None,
            "has_confirmed_dimensions": confirmed_dimensions is not None,
            "has_spec_suggestions": spec_suggestions is not None,
            "has_applied_spec_suggestions": applied_spec_suggestions is not None,
        }

        validation_status = validation_report.get("status")
        if validation_status != "success":
            issues.append(
                _issue(
                    "high",
                    "geometry",
                    "CAD generation or validation did not complete successfully.",
                    "Inspect validation_report.json and generated model.py stderr before revising the prompt.",
                    "validation_report.json",
                )
            )

        for warning in validation_report.get("warnings", []):
            if "Wall thickness" in warning:
                issues.append(
                    _issue(
                        "medium",
                        "manufacturability",
                        warning,
                        "Increase wall thickness or adjust the configured minimum wall thickness.",
                        "validation_report.json",
                    )
                )

        part_type = design_spec.get("part_type")
        if part_type == "electronics_enclosure" and not checks["multipart_available"]:
            issues.append(
                _issue(
                    "medium",
                    "missing_feature",
                    "Electronics enclosure does not include separate base and lid part exports.",
                    "Regenerate with the current electronics_enclosure template.",
                    "validation_report.json",
                )
            )

        if not checks["has_renders"]:
            issues.append(
                _issue(
                    "medium",
                    "uncertainty",
                    "No render previews are available for visual review.",
                    "Regenerate renders or inspect the STL interactively in the run detail viewer.",
                    "renders/iso.png",
                )
            )

        generated_files = validation_report.get("generated_files", {})
        missing_files = _missing_generated_files(generated_files)
        if missing_files:
            issues.append(
                _issue(
                    "high",
                    "missing_feature",
                    f"Expected generated file flags are missing or false: {', '.join(missing_files)}.",
                    "Check export_model() in the selected CAD template and rerun generation.",
                    "validation_report.json",
                )
            )

        requirements = design_spec.get("requirements", {})
        if requirements.get("cutouts") and not _model_mentions(run_dir, "cutout"):
            issues.append(
                _issue(
                    "medium",
                    "spec_mismatch",
                    "Design spec requests cutouts, but generated model.py does not mention cutout logic.",
                    "Update the selected CAD template to implement requested cutouts.",
                    "model.py",
                )
            )

        mounting_holes = requirements.get("mounting_holes") or {}
        screw_bosses = requirements.get("screw_bosses") or {}
        if mounting_holes.get("enabled") and part_type == "electronics_enclosure" and not screw_bosses:
            issues.append(
                _issue(
                    "medium",
                    "missing_feature",
                    "Mounting holes are enabled but no screw_bosses settings are present in the design spec.",
                    "Add screw_bosses defaults to the design spec or template.",
                    "design_spec.json",
                )
            )

        if not checks["fits_build_volume"]:
            issues.append(
                _issue(
                    "high",
                    "manufacturability",
                    "Model may exceed the configured printer build volume.",
                    "Reduce model dimensions or select a larger printer profile.",
                    "validation_report.json",
                )
            )

        spec_references = design_spec.get("references") if isinstance(design_spec, dict) else None
        if references and not spec_references:
            issues.append(
                _issue(
                    "low",
                    "uncertainty",
                    "references.json exists but design_spec has no reference summaries.",
                    "Re-run generation through /api/generate-with-references so the design_spec captures references.",
                    "design_spec.json",
                )
            )

        image_references = [
            ref for ref in references if (ref.get("type") or "") in {"image", "drawing", "sketch"}
        ]
        if image_references and not renders:
            issues.append(
                _issue(
                    "low",
                    "uncertainty",
                    "Image references uploaded but the run has no rendered previews for visual comparison.",
                    "Regenerate renders so reviewers can compare against the uploaded references.",
                    "renders/iso.png",
                )
            )

        if references and reference_analysis is None:
            issues.append(
                _issue(
                    "low",
                    "uncertainty",
                    "References exist but have not been analyzed.",
                    "Run reference analysis before finalizing the design.",
                    "reference_analysis.json",
                )
            )
        elif reference_analysis is not None:
            dimension_uncertainties: list[str] = []
            for entry in reference_analysis.get("references_analyzed", []) or []:
                for hint in entry.get("dimension_hints", []) or []:
                    if hint.get("status") == "requires_user_confirmation":
                        target = hint.get("target") or "(unknown)"
                        dimension_uncertainties.append(target)
            if dimension_uncertainties and not confirmed_dimensions:
                severity = "medium" if "outer_size_mm" in dimension_uncertainties else "low"
                unique_targets = sorted(set(dimension_uncertainties))
                issues.append(
                    _issue(
                        severity,
                        "uncertainty",
                        f"Reference analysis reports dimensions requiring user confirmation: {', '.join(unique_targets)}.",
                        "Confirm dimensions before final manufacturing export.",
                        "reference_analysis.json",
                    )
                )

        if reference_analysis is not None and spec_suggestions is None:
            issues.append(
                _issue(
                    "low",
                    "uncertainty",
                    "Reference analysis exists, but no design spec suggestions have been generated.",
                    "Generate spec suggestions before finalizing the design.",
                    "spec_suggestions.json",
                )
            )

        if spec_suggestions:
            pending_high = [
                suggestion
                for suggestion in spec_suggestions.get("suggestions", []) or []
                if suggestion.get("status") == "pending" and float(suggestion.get("confidence", 0.0)) >= 0.75
            ]
            if pending_high:
                issues.append(
                    _issue(
                        "medium",
                        "spec_mismatch",
                        "There are pending design spec suggestions that may improve alignment with references.",
                        "Review and apply or reject relevant suggestions.",
                        "spec_suggestions.json",
                    )
                )

        if metadata.get("created_from") and not comparisons:
            issues.append(
                _issue(
                    "low",
                    "uncertainty",
                    "This run was derived from another run, but no comparison report exists.",
                    "Generate a comparison with the parent run to review changes.",
                    "comparison_report.json",
                )
            )

        status = _status(validation_status, issues)
        summary = _summary(status, issues, prompt, part_type)
        report = {
            "status": status,
            "review_mode": self.review_mode,
            "summary": summary,
            "issues": issues,
            "checks": checks,
        }
        (run_dir / "review_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        return report


class LLMReviewer(BaseReviewer):
    review_mode = "llm"

    def __init__(self, provider: BaseLLMProvider | None = None, include_images: bool = False) -> None:
        self.provider = provider or provider_from_environment()
        self.include_images = include_images

    def review(self, run_id: str, run_dir: Path) -> dict[str, Any]:
        context = _run_context(run_id, run_dir)
        image_paths = list(context["renders"].values()) if self.include_images else []
        prompt = _build_llm_review_prompt(context, image_paths)
        try:
            raw_output = self.provider.complete(prompt, image_paths)
            report = _parse_llm_report(raw_output)
            _validate_review_report(report)
            report["review_mode"] = self.review_mode
            for warning in self.provider.warnings:
                report.setdefault("issues", []).append(
                    _issue("low", "uncertainty", warning, "Use a multimodal provider if image review is required.", "")
                )
        except ProviderNotConfigured as exc:
            report = _failed_llm_report(str(exc), context)
        except Exception as exc:
            raw = locals().get("raw_output")
            if raw:
                (run_dir / "raw_llm_output.txt").write_text(raw, encoding="utf-8")
            report = _failed_llm_report(f"LLM review failed: {exc}", context)

        (run_dir / "review_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        return report


def generate_review(
    run_id: str,
    run_dir: Path,
    mode: str = "rule_based",
    include_images: bool = False,
) -> dict[str, Any]:
    normalized = mode.strip().lower().replace("-", "_")
    if normalized == "llm":
        return LLMReviewer(include_images=include_images).review(run_id, run_dir)
    return RuleBasedReviewer().review(run_id, run_dir)


def read_review(run_dir: Path) -> dict[str, Any] | None:
    path = run_dir / "review_report.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.exists() else ""


def _exists(path: Path) -> bool:
    return path.exists() and path.stat().st_size > 0


def _available_renders(run_dir: Path) -> dict[str, str]:
    renders: dict[str, str] = {}
    render_dir = run_dir / "renders"
    for path in sorted(render_dir.glob("*.png")) if render_dir.exists() else []:
        if path.stat().st_size > 0:
            renders[path.stem] = f"renders/{path.name}"
    return renders


def _run_context(run_id: str, run_dir: Path) -> dict[str, Any]:
    validation_report = _read_json(run_dir / "validation_report.json")
    references = read_references(run_dir)
    reference_analysis = read_reference_analysis(run_dir)
    confirmed_dimensions = read_confirmed_dimensions(run_dir)
    spec_suggestions = read_spec_suggestions(run_dir)
    applied_spec_suggestions = read_applied_spec_suggestions(run_dir)
    return {
        "run_id": run_id,
        "prompt": _read_text(run_dir / "prompt.txt"),
        "design_spec": _read_json(run_dir / "design_spec.json"),
        "manufacturing_config": _read_json(run_dir / "manufacturing_config.json"),
        "validation_report": validation_report,
        "renders": _available_renders(run_dir),
        "references": references,
        "reference_analysis": reference_analysis,
        "confirmed_dimensions": confirmed_dimensions,
        "spec_suggestions": spec_suggestions,
        "applied_spec_suggestions": applied_spec_suggestions,
        "files": {
            "model_step": _exists(run_dir / "exports" / "model.step"),
            "model_stl": _exists(run_dir / "exports" / "model.stl"),
            "model_py": _exists(run_dir / "model.py"),
        },
        "checks": {
            "has_design_spec": (run_dir / "design_spec.json").exists(),
            "has_validation_report": (run_dir / "validation_report.json").exists(),
            "has_renders": bool(_available_renders(run_dir)),
            "has_step": _exists(run_dir / "exports" / "model.step"),
            "has_stl": _exists(run_dir / "exports" / "model.stl"),
            "fits_build_volume": _fits_build_volume(
                _read_json(run_dir / "design_spec.json"),
                _read_json(run_dir / "manufacturing_config.json"),
                validation_report,
            ),
            "wall_thickness_ok": _wall_thickness_ok(validation_report),
            "multipart_available": _multipart_available(validation_report),
            "has_references": bool(references),
            "has_reference_analysis": reference_analysis is not None,
            "has_confirmed_dimensions": confirmed_dimensions is not None,
            "has_spec_suggestions": spec_suggestions is not None,
            "has_applied_spec_suggestions": applied_spec_suggestions is not None,
        },
    }


def _build_llm_review_prompt(context: dict[str, Any], image_paths: list[str]) -> str:
    schema = {
        "status": "pass | needs_revision | failed",
        "review_mode": "llm",
        "summary": "Short human-readable summary",
        "issues": [
            {
                "severity": "low | medium | high",
                "type": "missing_feature | manufacturability | geometry | spec_mismatch | uncertainty",
                "description": "...",
                "suggested_fix": "...",
                "related_file": "...",
            }
        ],
        "checks": {key: True for key in sorted(REQUIRED_CHECKS)},
    }
    return (
        "Act as a senior CAD and manufacturing reviewer.\n"
        "Review this generated CAD run. Check whether the CAD matches the user prompt, whether "
        "design_spec.json is consistent with the prompt, whether validation_report.json shows missing files "
        "or errors, whether manufacturing rules are respected, and whether wall thickness, clearances, "
        "mounting holes, screw bosses, cutouts, and electronics enclosure multipart base/lid exports are reasonable. "
        "List uncertainties that require user confirmation.\n\n"
        "Return ONLY valid JSON. Do not include markdown or commentary. The JSON must match this schema:\n"
        f"{json.dumps(schema, indent=2)}\n\n"
        "Run context:\n"
        f"{json.dumps(context, indent=2)}\n\n"
        f"Render image paths available to you: {json.dumps(image_paths, indent=2)}\n"
    )


def _parse_llm_report(output: str) -> dict[str, Any]:
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", output, flags=re.DOTALL | re.IGNORECASE)
    text = fenced.group(1) if fenced else output.strip()
    return json.loads(text)


def _validate_review_report(report: dict[str, Any]) -> None:
    if report.get("status") not in ALLOWED_REVIEW_STATUSES:
        raise ValueError("review_report.status is invalid.")
    if not isinstance(report.get("summary"), str):
        raise ValueError("review_report.summary must be a string.")
    if not isinstance(report.get("issues"), list):
        raise ValueError("review_report.issues must be a list.")
    checks = report.get("checks")
    if not isinstance(checks, dict) or not REQUIRED_CHECKS.issubset(checks):
        raise ValueError("review_report.checks is missing required checks.")
    for key in REQUIRED_CHECKS:
        if not isinstance(checks[key], bool):
            raise ValueError(f"review_report.checks.{key} must be boolean.")
    for issue in report["issues"]:
        if issue.get("severity") not in ALLOWED_SEVERITIES:
            raise ValueError("review_report issue severity is invalid.")
        if issue.get("type") not in ALLOWED_ISSUE_TYPES:
            raise ValueError("review_report issue type is invalid.")
        for key in ["description", "suggested_fix", "related_file"]:
            if not isinstance(issue.get(key), str):
                raise ValueError(f"review_report issue {key} must be a string.")


def _failed_llm_report(message: str, context: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": "failed",
        "review_mode": "llm",
        "summary": message,
        "issues": [
            _issue(
                "high",
                "uncertainty",
                message,
                "Configure an LLM provider or run the rule-based reviewer.",
                "review_report.json",
            )
        ],
        "checks": context["checks"],
    }


def _fits_build_volume(
    design_spec: dict[str, Any],
    manufacturing_config: dict[str, Any],
    validation_report: dict[str, Any],
) -> bool:
    warnings = validation_report.get("warnings", [])
    if any("exceeds printer build volume" in warning for warning in warnings):
        return False
    requirements = design_spec.get("requirements", {})
    outer_size = requirements.get("outer_size_mm")
    build_volume = manufacturing_config.get("printer_profile", {}).get("build_volume_mm")
    if not outer_size or not build_volume or len(outer_size) != 3 or len(build_volume) != 3:
        return True
    return all(size <= volume for size, volume in zip(outer_size, build_volume, strict=False))


def _wall_thickness_ok(validation_report: dict[str, Any]) -> bool:
    return not any("Wall thickness" in warning for warning in validation_report.get("warnings", []))


def _multipart_available(validation_report: dict[str, Any]) -> bool:
    part_names = {part.get("name") for part in validation_report.get("parts", [])}
    return {"base", "lid"}.issubset(part_names)


def _missing_generated_files(generated_files: dict[str, Any]) -> list[str]:
    if not generated_files:
        return ["generated_files"]
    return [name for name, exists in generated_files.items() if name != "model_py" and not exists]


def _model_mentions(run_dir: Path, text: str) -> bool:
    model_path = run_dir / "model.py"
    return model_path.exists() and text.lower() in model_path.read_text(encoding="utf-8").lower()


def _issue(
    severity: str,
    issue_type: str,
    description: str,
    suggested_fix: str,
    related_file: str,
) -> dict[str, str]:
    return {
        "severity": severity,
        "type": issue_type,
        "description": description,
        "suggested_fix": suggested_fix,
        "related_file": related_file,
    }


def _status(validation_status: str | None, issues: list[dict[str, str]]) -> str:
    if validation_status != "success":
        return "failed"
    if any(issue["severity"] in {"medium", "high"} for issue in issues):
        return "needs_revision"
    return "pass"


def _summary(status: str, issues: list[dict[str, str]], prompt: str, part_type: str | None) -> str:
    subject = part_type or "CAD run"
    if status == "pass":
        return f"{subject} passed rule-based review with no blocking issues."
    if status == "failed":
        return f"{subject} failed review because validation did not succeed."
    return f"{subject} needs revision: {len(issues)} issue(s) found for prompt '{prompt[:80]}'."
