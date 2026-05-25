import json
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from reference_manager import read_references


CONFIDENCE_METADATA = 1.0
CONFIDENCE_FILENAME_OR_LABEL = 0.7
CONFIDENCE_DESCRIPTION_OR_PROMPT = 0.5
CONFIDENCE_APPLY_THRESHOLD = 0.5

FEATURE_KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    ("top_view_reference", ("top", "상단", "탑")),
    ("front_view_reference", ("front", "전면", "정면")),
    ("right_view_reference", ("right side", "right view", "right ", "우측")),
    ("left_view_reference", ("left side", "left view", "left ", "좌측")),
    ("back_view_reference", ("back ", "rear", "후면", "배면")),
    ("bottom_view_reference", ("bottom", "하단", "밑면")),
    ("isometric_view_reference", ("isometric", "iso view", "아이소")),
    ("section_view_reference", ("section view", "cross section", "단면")),
    ("lid_reference", ("lid", "뚜껑", "cover")),
    ("enclosure_reference", ("case", "케이스", "enclosure", "외함", "박스")),
    ("possible_mounting_holes", ("hole", "screw", "나사", "홀")),
    ("possible_usb_cutout", ("usb-c", "usb c", "usbc", "type-c", "type c")),
    ("possible_dimension_reference", ("dimension", "치수", "drawing", "도면", "schematic")),
    ("possible_bracket_reference", ("bracket", "브라켓", "L bracket", "angle bracket")),
    ("possible_pcb_reference", ("pcb", "board", "기판")),
]

PART_TYPE_KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    ("electronics_enclosure", ("enclosure", "case", "케이스", "박스", "외함", "lid", "뚜껑")),
    ("pcb_mounting_plate", ("pcb", "board", "기판", "mounting plate", "mount plate")),
    ("simple_bracket", ("bracket", "L bracket", "angle bracket", "브라켓")),
]


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def _haystack(reference: dict[str, Any]) -> str:
    parts = [
        reference.get("filename") or "",
        reference.get("label") or "",
        reference.get("description") or "",
    ]
    return " ".join(parts).lower()


def _evidence(source: str, snippet: str) -> str:
    snippet_clean = snippet.strip()
    return f"{source}: '{snippet_clean}'"


class BaseReferenceAnalyzer(ABC):
    analysis_mode: str = "base"

    @abstractmethod
    def analyze(self, run_id: str, run_dir: Path) -> dict[str, Any]:
        raise NotImplementedError


class RuleBasedReferenceAnalyzer(BaseReferenceAnalyzer):
    analysis_mode = "rule_based_mock"

    def analyze(self, run_id: str, run_dir: Path) -> dict[str, Any]:
        prompt_text = (run_dir / "prompt.txt").read_text(encoding="utf-8") if (run_dir / "prompt.txt").exists() else ""
        design_spec = _read_json(run_dir / "design_spec.json")
        references = read_references(run_dir)
        refs_dir = run_dir / "references"

        if not references:
            return _no_references_report(run_id, self.analysis_mode)

        prompt_lower = prompt_text.lower()
        part_type = design_spec.get("part_type") or ""

        analyzed_entries: list[dict[str, Any]] = []
        warnings: list[str] = []

        for reference in references:
            entry = self._analyze_reference(reference, refs_dir, prompt_lower, part_type)
            analyzed_entries.append(entry)
            warnings.extend(entry.get("warnings", []))

        global_hints = self._infer_global_hints(prompt_lower, part_type, analyzed_entries)
        design_spec_updates = self._build_design_spec_updates(analyzed_entries, design_spec)

        if not any(entry.get("dimension_hints") for entry in analyzed_entries):
            warnings.append(
                "Image-only references cannot provide exact dimensions unless scale or measurements are supplied."
            )

        summary = self._build_summary(analyzed_entries, global_hints)
        return {
            "run_id": run_id,
            "analysis_mode": self.analysis_mode,
            "summary": summary,
            "references_analyzed": analyzed_entries,
            "global_hints": global_hints,
            "design_spec_updates": design_spec_updates,
            "warnings": _unique_preserving_order(warnings),
            "errors": [],
        }

    def _analyze_reference(
        self,
        reference: dict[str, Any],
        refs_dir: Path,
        prompt_lower: str,
        part_type: str,
    ) -> dict[str, Any]:
        ref_id = reference.get("id") or "ref_unknown"
        filename = reference.get("filename") or ""
        stored = (reference.get("stored_path") or "").split("/")[-1]
        ref_type = (reference.get("type") or "unknown").lower()
        view = (reference.get("view") or "unknown").lower()
        role = (reference.get("role") or "unknown").lower()
        description = reference.get("description") or ""
        label = reference.get("label") or ""

        warnings: list[str] = []
        status = "analyzed"
        file_path = refs_dir / stored if stored else None
        if not file_path or not file_path.exists():
            status = "missing_file"
            warnings.append(f"Reference file is not available on disk for {ref_id}.")

        detected: list[dict[str, Any]] = []

        if view and view != "unknown":
            detected.append(
                {
                    "feature": f"{view}_view_reference",
                    "confidence": CONFIDENCE_METADATA,
                    "evidence": _evidence("metadata.view", view),
                    "status": "confirmed_from_metadata",
                }
            )
        if role and role not in {"unknown", "visual_reference"}:
            detected.append(
                {
                    "feature": f"role_{role}",
                    "confidence": CONFIDENCE_METADATA,
                    "evidence": _evidence("metadata.role", role),
                    "status": "confirmed_from_metadata",
                }
            )

        haystack = _haystack(reference)
        for feature_name, keywords in FEATURE_KEYWORDS:
            for keyword in keywords:
                if keyword in haystack:
                    confidence = CONFIDENCE_FILENAME_OR_LABEL
                    source = "filename_or_label"
                    if description and keyword.strip().lower() in description.lower():
                        confidence = max(confidence, CONFIDENCE_FILENAME_OR_LABEL)
                    elif keyword.strip().lower() in (label or "").lower():
                        confidence = CONFIDENCE_FILENAME_OR_LABEL
                    elif keyword.strip().lower() in (filename or "").lower():
                        confidence = CONFIDENCE_FILENAME_OR_LABEL
                    detected.append(
                        {
                            "feature": feature_name,
                            "confidence": confidence,
                            "evidence": _evidence(source, keyword),
                            "status": "inferred_from_metadata",
                        }
                    )
                    break

        if prompt_lower:
            for feature_name, keywords in FEATURE_KEYWORDS:
                for keyword in keywords:
                    if keyword in prompt_lower and not any(d["feature"] == feature_name for d in detected):
                        detected.append(
                            {
                                "feature": feature_name,
                                "confidence": CONFIDENCE_DESCRIPTION_OR_PROMPT,
                                "evidence": _evidence("prompt", keyword),
                                "status": "inferred_from_prompt",
                            }
                        )
                        break

        detected = _deduplicate_features(detected)

        dimension_hints: list[dict[str, Any]] = []
        if ref_type in {"image", "drawing", "sketch"}:
            dimension_hints.append(
                {
                    "target": "outer_size_mm",
                    "value": None,
                    "unit": "mm",
                    "status": "requires_user_confirmation",
                    "reason": "No reliable scale was provided in the image metadata.",
                }
            )
        if ref_type == "pdf":
            dimension_hints.append(
                {
                    "target": "outer_size_mm",
                    "value": None,
                    "unit": "mm",
                    "status": "requires_user_confirmation",
                    "reason": "PDF content is not parsed yet. Dimensions cannot be inferred without OCR.",
                }
            )

        return {
            "reference_id": ref_id,
            "filename": filename,
            "type": ref_type,
            "view": view,
            "role": role,
            "status": status,
            "detected_features": detected,
            "dimension_hints": dimension_hints,
            "warnings": warnings,
        }

    def _infer_global_hints(
        self,
        prompt_lower: str,
        part_type: str,
        analyzed_entries: list[dict[str, Any]],
    ) -> dict[str, Any]:
        scores: dict[str, float] = {key: 0.0 for key, _ in PART_TYPE_KEYWORDS}
        reasons: list[str] = []
        for key, keywords in PART_TYPE_KEYWORDS:
            for keyword in keywords:
                if keyword in prompt_lower:
                    scores[key] += 0.3
                    reasons.append(f"Prompt mentions '{keyword}'.")
                    break
            for entry in analyzed_entries:
                for feature in entry.get("detected_features", []):
                    if key.split("_")[0] in feature["feature"]:
                        scores[key] += 0.15
                        break

        if part_type and part_type in scores:
            scores[part_type] += 0.4
            reasons.append(f"design_spec.part_type already set to '{part_type}'.")

        suggested = max(scores, key=scores.get) if scores else None
        confidence = round(min(1.0, scores.get(suggested or "", 0.0)), 2)
        if not suggested or confidence == 0.0:
            return {
                "suggested_part_type": part_type or None,
                "confidence": 0.0,
                "reason": "No strong signals detected from prompt or reference metadata.",
            }
        return {
            "suggested_part_type": suggested,
            "confidence": confidence,
            "reason": " ".join(reasons) or "Inferred from prompt and reference metadata.",
        }

    def _build_design_spec_updates(
        self,
        analyzed_entries: list[dict[str, Any]],
        design_spec: dict[str, Any],
    ) -> dict[str, Any]:
        updates: list[dict[str, Any]] = []
        if analyzed_entries:
            updates.append(
                {
                    "target": "references",
                    "operation": "confirm",
                    "reason": "References exist and were linked to the design spec.",
                }
            )
        if not design_spec:
            return {"safe_to_apply": False, "updates": updates}
        return {"safe_to_apply": True, "updates": updates}

    def _build_summary(self, analyzed_entries: list[dict[str, Any]], global_hints: dict[str, Any]) -> str:
        count = len(analyzed_entries)
        suggested = global_hints.get("suggested_part_type") or "unknown"
        return f"Analyzed {count} reference(s); suggested part_type='{suggested}'."


class LLMVisionReferenceAnalyzer(BaseReferenceAnalyzer):
    analysis_mode = "llm_vision"

    def analyze(self, run_id: str, run_dir: Path) -> dict[str, Any]:
        references = read_references(run_dir)
        message = (
            "LLM vision reference analysis is not enabled yet. "
            "Configure a multimodal provider or use rule_based mode."
        )
        return {
            "run_id": run_id,
            "analysis_mode": self.analysis_mode,
            "summary": message,
            "references_analyzed": [],
            "global_hints": {
                "suggested_part_type": None,
                "confidence": 0.0,
                "reason": message,
            },
            "design_spec_updates": {"safe_to_apply": False, "updates": []},
            "warnings": [message],
            "errors": ["llm_vision_not_implemented"],
            "input_reference_count": len(references),
        }


def _no_references_report(run_id: str, mode: str) -> dict[str, Any]:
    message = "No references are available for this run. Upload references before running analysis."
    return {
        "run_id": run_id,
        "analysis_mode": mode,
        "summary": message,
        "references_analyzed": [],
        "global_hints": {
            "suggested_part_type": None,
            "confidence": 0.0,
            "reason": message,
        },
        "design_spec_updates": {"safe_to_apply": False, "updates": []},
        "warnings": [message],
        "errors": [],
    }


def _deduplicate_features(detected: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_feature: dict[str, dict[str, Any]] = {}
    for entry in detected:
        feature = entry["feature"]
        existing = by_feature.get(feature)
        if existing is None or entry["confidence"] > existing["confidence"]:
            by_feature[feature] = entry
    return list(by_feature.values())


def _unique_preserving_order(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item in seen:
            continue
        seen.add(item)
        out.append(item)
    return out


def build_reference_hints(analysis: dict[str, Any]) -> dict[str, Any]:
    suggested_features: list[dict[str, Any]] = []
    dimension_uncertainties: list[dict[str, Any]] = []
    for entry in analysis.get("references_analyzed", []):
        for feature in entry.get("detected_features", []):
            if feature.get("confidence", 0.0) >= CONFIDENCE_APPLY_THRESHOLD:
                suggested_features.append(
                    {
                        "feature": feature["feature"],
                        "confidence": feature["confidence"],
                        "source_reference": entry.get("reference_id"),
                    }
                )
        for hint in entry.get("dimension_hints", []):
            if hint.get("status") == "requires_user_confirmation":
                dimension_uncertainties.append(
                    {
                        "target": hint.get("target"),
                        "reason": hint.get("reason"),
                    }
                )
    return {
        "has_references": True,
        "analysis_file": "reference_analysis.json",
        "suggested_features": suggested_features,
        "dimension_uncertainties": dimension_uncertainties,
    }


def apply_reference_hints(run_dir: Path, hints: dict[str, Any]) -> dict[str, Any]:
    spec_path = run_dir / "design_spec.json"
    if not spec_path.exists():
        return {}
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    spec["reference_hints"] = hints
    spec_path.write_text(json.dumps(spec, indent=2, ensure_ascii=False), encoding="utf-8")
    return spec


def write_analysis(run_dir: Path, analysis: dict[str, Any]) -> Path:
    path = run_dir / "reference_analysis.json"
    path.write_text(json.dumps(analysis, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def read_analysis(run_dir: Path) -> dict[str, Any] | None:
    path = run_dir / "reference_analysis.json"
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def analyze_references(
    run_id: str,
    run_dir: Path,
    mode: str = "rule_based",
    apply_hints: bool = True,
) -> dict[str, Any]:
    normalized = mode.strip().lower().replace("-", "_")
    analyzer: BaseReferenceAnalyzer
    if normalized == "llm_vision":
        analyzer = LLMVisionReferenceAnalyzer()
    else:
        analyzer = RuleBasedReferenceAnalyzer()
    analysis = analyzer.analyze(run_id, run_dir)
    write_analysis(run_dir, analysis)
    if apply_hints and analysis.get("references_analyzed"):
        hints = build_reference_hints(analysis)
        apply_reference_hints(run_dir, hints)
    return analysis
