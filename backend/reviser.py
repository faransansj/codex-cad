import copy
import json
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from llm_provider import ProviderNotConfigured


class BaseReviser(ABC):
    @abstractmethod
    def revise(
        self,
        source_run_id: str,
        source_run_dir: Path,
        user_instruction: str = "",
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        raise NotImplementedError


class RuleBasedReviser(BaseReviser):
    revision_mode = "rule_based"

    def revise(
        self,
        source_run_id: str,
        source_run_dir: Path,
        user_instruction: str = "",
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        design_spec = _read_json(source_run_dir / "design_spec.json")
        manufacturing_config = _read_json(source_run_dir / "manufacturing_config.json")
        review_report = _read_json(source_run_dir / "review_report.json")
        revised = copy.deepcopy(design_spec)
        changes: list[dict[str, Any]] = []
        notes: list[str] = []

        requirements = revised.setdefault("requirements", {})
        rules = manufacturing_config.get("manufacturing_rules", {})
        part_type = revised.get("part_type")
        instruction = user_instruction.lower()

        if _review_mentions(review_report, "manufacturability", "wall thickness") and "wall_thickness_mm" in requirements:
            recommended = float(rules.get("recommended_wall_thickness_mm", requirements["wall_thickness_mm"]))
            _set_if_changed(
                requirements,
                "wall_thickness_mm",
                max(float(requirements["wall_thickness_mm"]), recommended),
                "Wall thickness warning from review report",
                "requirements.wall_thickness_mm",
                changes,
            )

        if _review_mentions(review_report, "uncertainty", "render"):
            notes.append("Review reported missing renders; geometry was not changed for that issue.")

        if part_type == "electronics_enclosure":
            if "lid" not in requirements:
                new_value = {
                    "enabled": True,
                    "thickness_mm": 2.0,
                    "clearance_mm": float(rules.get("fit_clearance_mm", 0.3)),
                }
                requirements["lid"] = new_value
                changes.append(
                    _change("requirements.lid", "set", None, new_value, "Added default lid settings.")
                )
            mounting = requirements.get("mounting_holes", {})
            if mounting.get("enabled") and "screw_bosses" not in requirements:
                hardware = manufacturing_config.get("hardware_defaults", {})
                new_value = {
                    "enabled": True,
                    "outer_diameter_mm": float(hardware.get("m3_boss_outer_diameter_mm", 7.0)),
                    "hole_diameter_mm": float(mounting.get("diameter_mm", hardware.get("m3_clearance_hole_mm", 3.2))),
                    "height_mm": 8.0,
                }
                requirements["screw_bosses"] = new_value
                changes.append(
                    _change("requirements.screw_bosses", "set", None, new_value, "Added default screw boss settings.")
                )

        if ("thicker wall" in instruction or "wall thicker" in instruction) and "wall_thickness_mm" in requirements:
            old = float(requirements["wall_thickness_mm"])
            _set_if_changed(
                requirements,
                "wall_thickness_mm",
                old + 1.0,
                "User requested thicker wall.",
                "requirements.wall_thickness_mm",
                changes,
            )

        holes = requirements.get("mounting_holes")
        if isinstance(holes, dict):
            if "larger holes" in instruction:
                old = float(holes.get("diameter_mm", 3.2))
                _set_nested_if_changed(
                    holes,
                    "diameter_mm",
                    old + 0.2,
                    "User requested larger holes.",
                    "requirements.mounting_holes.diameter_mm",
                    changes,
                )
            if "smaller holes" in instruction:
                old = float(holes.get("diameter_mm", 3.2))
                _set_nested_if_changed(
                    holes,
                    "diameter_mm",
                    max(2.0, old - 0.2),
                    "User requested smaller holes.",
                    "requirements.mounting_holes.diameter_mm",
                    changes,
                )

        summary = "Prepared rule-based design_spec revision."
        if notes:
            summary += " " + " ".join(notes)
        plan = {
            "source_run_id": source_run_id,
            "revision_mode": self.revision_mode,
            "summary": summary,
            "changes": changes,
            "user_instruction": user_instruction,
            "status": "planned",
            "errors": [],
        }
        return plan, revised


class LLMReviser(BaseReviser):
    revision_mode = "llm"

    def revise(
        self,
        source_run_id: str,
        source_run_dir: Path,
        user_instruction: str = "",
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        raise ProviderNotConfigured(
            "LLM revision is not enabled yet. Revisions are limited to rule-based design_spec edits."
        )


def plan_revision(
    source_run_id: str,
    source_run_dir: Path,
    mode: str = "rule_based",
    user_instruction: str = "",
) -> tuple[dict[str, Any], dict[str, Any]]:
    normalized = mode.strip().lower().replace("-", "_")
    if normalized == "llm":
        return LLMReviser().revise(source_run_id, source_run_dir, user_instruction)
    plan, revised = RuleBasedReviser().revise(source_run_id, source_run_dir, user_instruction)
    validate_design_spec(revised)
    return plan, revised


def validate_design_spec(design_spec: dict[str, Any]) -> None:
    if not isinstance(design_spec, dict):
        raise ValueError("Revised design_spec must be a JSON object.")
    if not isinstance(design_spec.get("part_type"), str):
        raise ValueError("Revised design_spec.part_type is required.")
    if not isinstance(design_spec.get("requirements"), dict):
        raise ValueError("Revised design_spec.requirements is required.")
    if design_spec["part_type"] == "electronics_enclosure":
        outer_size = design_spec["requirements"].get("outer_size_mm")
        if not isinstance(outer_size, list) or len(outer_size) != 3:
            raise ValueError("electronics_enclosure requires requirements.outer_size_mm with 3 values.")


def read_revision_plan(run_dir: Path) -> dict[str, Any] | None:
    path = run_dir / "revision_plan.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _review_mentions(review_report: dict[str, Any], issue_type: str, text: str) -> bool:
    needle = text.lower()
    return any(
        issue.get("type") == issue_type
        and needle in f"{issue.get('description', '')} {issue.get('suggested_fix', '')}".lower()
        for issue in review_report.get("issues", [])
    )


def _set_if_changed(
    target: dict[str, Any],
    key: str,
    new_value: Any,
    reason: str,
    path: str,
    changes: list[dict[str, Any]],
) -> None:
    old_value = target.get(key)
    if old_value != new_value:
        target[key] = new_value
        changes.append(_change(path, "set", old_value, new_value, reason))


def _set_nested_if_changed(
    target: dict[str, Any],
    key: str,
    new_value: Any,
    reason: str,
    path: str,
    changes: list[dict[str, Any]],
) -> None:
    _set_if_changed(target, key, new_value, reason, path, changes)


def _change(target: str, operation: str, old_value: Any, new_value: Any, reason: str) -> dict[str, Any]:
    return {
        "target": target,
        "operation": operation,
        "old_value": old_value,
        "new_value": new_value,
        "reason": reason,
    }
