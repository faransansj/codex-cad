import json
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SUPPORTED_PART_TYPES = {"electronics_enclosure", "pcb_mounting_plate", "simple_bracket"}
REPORT_FILENAME = "manufacturing_readiness_report.json"
RENDER_FILES = ["iso.png", "top.png", "front.png", "right.png"]


class ManufacturingReadinessChecker:
    def __init__(
        self,
        run_id: str,
        run_dir: Path,
        project_id: str | None = None,
        project_dir: Path | None = None,
        project: dict[str, Any] | None = None,
    ) -> None:
        self.run_id = run_id
        self.run_dir = run_dir
        self.project_id = project_id
        self.project_dir = project_dir
        self.project = project or {}
        self.checks: list[dict[str, Any]] = []
        self.blocking_issues: list[str] = []
        self.warnings: list[str] = []
        self.recommendations: list[str] = []

    def run(self, save: bool = False) -> dict[str, Any]:
        data = self._load_context()
        self._check_generated_files(data)
        self._check_validation(data)
        self._check_review(data)
        self._check_design_spec(data)
        self._check_references(data)
        self._check_comparison(data)
        self._check_project(data)
        report = self._build_report()
        if save:
            self.save(report)
        return report

    def save(self, report: dict[str, Any]) -> None:
        _write_json(self.run_dir / REPORT_FILENAME, report)
        if self.project_id and self.project_dir:
            readiness_dir = self.project_dir / "readiness"
            readiness_dir.mkdir(parents=True, exist_ok=True)
            _write_json(readiness_dir / f"{self.run_id}_readiness.json", report)

    def _load_context(self) -> dict[str, Any]:
        return {
            "design_spec": _read_json(self.run_dir / "design_spec.json"),
            "manufacturing_config": _read_json(self.run_dir / "manufacturing_config.json"),
            "validation_report": _read_json(self.run_dir / "validation_report.json"),
            "review_report": _read_json(self.run_dir / "review_report.json"),
            "reference_analysis": _read_json(self.run_dir / "reference_analysis.json"),
            "confirmed_dimensions": _read_json(self.run_dir / "confirmed_dimensions.json"),
            "spec_suggestions": _read_json(self.run_dir / "spec_suggestions.json"),
            "applied_spec_suggestions": _read_json(self.run_dir / "applied_spec_suggestions.json"),
            "latest_comparison_report": _read_json(self.run_dir / "latest_comparison_report.json"),
            "metadata": _read_json(self.run_dir / "run_metadata.json") or _read_json(self.run_dir / "metadata.json"),
            "references": _read_json(self.run_dir / "references.json"),
        }

    def _check_generated_files(self, data: dict[str, Any]) -> None:
        exports = self.run_dir / "exports"
        has_step = (exports / "model.step").exists() or (exports / "full_model.step").exists()
        has_stl = (exports / "model.stl").exists() or (exports / "full_model.stl").exists()
        self._add(
            "chk_step_exists",
            "generated_files",
            "STEP export exists",
            "pass" if has_step else "fail",
            "high",
            "STEP export is available." if has_step else "model.step or full_model.step is missing.",
            {"file": "exports/model.step|exports/full_model.step", "value": has_step},
            "Regenerate the run and verify STEP export completed.",
            blocking=True,
        )
        self._add(
            "chk_stl_exists",
            "generated_files",
            "STL export exists",
            "pass" if has_stl else "fail",
            "high",
            "STL export is available." if has_stl else "model.stl or full_model.stl is missing.",
            {"file": "exports/model.stl|exports/full_model.stl", "value": has_stl},
            "Regenerate the run and verify STL export completed.",
            blocking=True,
        )
        self._add(
            "chk_model_py_exists",
            "generated_files",
            "Generated source code exists",
            "pass" if (self.run_dir / "model.py").exists() else "warning",
            "medium",
            "model.py is available." if (self.run_dir / "model.py").exists() else "model.py is missing.",
            {"file": "model.py", "value": (self.run_dir / "model.py").exists()},
            "Keep generated source code with the manufacturing record.",
        )
        missing_renders = [name for name in RENDER_FILES if not (self.run_dir / "renders" / name).exists()]
        self._add(
            "chk_renders_exist",
            "generated_files",
            "Standard render previews exist",
            "pass" if not missing_renders else "warning",
            "low",
            "All standard renders are available."
            if not missing_renders
            else f"Missing render previews: {', '.join(missing_renders)}.",
            {"file": "renders/", "missing": missing_renders},
            "Regenerate static renders for visual inspection.",
        )
        spec = data["design_spec"]
        requirements = spec.get("requirements", {}) if isinstance(spec, dict) else {}
        lid = requirements.get("lid", {}) if isinstance(requirements, dict) else {}
        if spec.get("part_type") == "electronics_enclosure" and lid.get("enabled", True):
            required = ["base.step", "base.stl", "lid.step", "lid.stl"]
            missing = [name for name in required if not (exports / name).exists()]
            self._add(
                "chk_enclosure_parts_exist",
                "generated_files",
                "Electronics enclosure base/lid exports exist",
                "pass" if not missing else "warning",
                "medium",
                "Base and lid exports are available."
                if not missing
                else f"Missing enclosure part exports: {', '.join(missing)}.",
                {"file": "exports/", "missing": missing},
                "Regenerate the enclosure run with multi-part export enabled.",
            )

    def _check_validation(self, data: dict[str, Any]) -> None:
        validation = data["validation_report"]
        exists = bool(validation)
        self._add(
            "chk_validation_exists",
            "validation",
            "Validation report exists",
            "pass" if exists else "fail",
            "high",
            "validation_report.json exists." if exists else "validation_report.json is missing.",
            {"file": "validation_report.json", "value": exists},
            "Regenerate or rerun validation before export.",
            blocking=True,
        )
        if not exists:
            return
        status = validation.get("status")
        self._add(
            "chk_validation_success",
            "validation",
            "Validation status is success",
            "pass" if status == "success" else "fail",
            "high",
            "validation_report.status is success." if status == "success" else f"validation_report.status is {status}.",
            {"file": "validation_report.json", "field": "status", "value": status},
            "Fix CAD generation or validation errors before manufacturing.",
            blocking=True,
        )
        errors = validation.get("errors") or []
        self._add(
            "chk_validation_errors_empty",
            "validation",
            "Validation errors are empty",
            "pass" if not errors else "fail",
            "high",
            "No validation errors reported." if not errors else f"Validation errors exist: {_short(errors)}",
            {"file": "validation_report.json", "field": "errors", "value": errors},
            "Resolve validation errors and regenerate the run.",
            blocking=bool(errors),
        )
        warnings = validation.get("warnings") or []
        if warnings:
            severity = "medium" if any(_contains(item, ["wall", "build volume", "missing", "failed"]) for item in warnings) else "low"
            self._add(
                "chk_validation_warnings",
                "validation",
                "Validation warnings reviewed",
                "warning",
                severity,
                f"Validation warnings exist: {_short(warnings)}",
                {"file": "validation_report.json", "field": "warnings", "value": warnings},
                "Review validation warnings before manufacturing.",
            )
        else:
            self._add(
                "chk_validation_warnings",
                "validation",
                "Validation warnings reviewed",
                "pass",
                "low",
                "No validation warnings reported.",
                {"file": "validation_report.json", "field": "warnings", "value": []},
                None,
            )

    def _check_review(self, data: dict[str, Any]) -> None:
        review = data["review_report"]
        if not review:
            self._add(
                "chk_review_exists",
                "review",
                "Review report exists",
                "warning",
                "medium",
                "review_report.json is missing.",
                {"file": "review_report.json", "value": False},
                "Run rule-based review before final export.",
            )
            return
        self._add(
            "chk_review_exists",
            "review",
            "Review report exists",
            "pass",
            "medium",
            "review_report.json exists.",
            {"file": "review_report.json", "value": True},
            None,
        )
        status = review.get("status")
        self._add(
            "chk_review_pass",
            "review",
            "Review status is pass",
            "pass" if status == "pass" else "warning",
            "medium",
            "Review status is pass." if status == "pass" else f"Review status is {status}.",
            {"file": "review_report.json", "field": "status", "value": status},
            "Resolve review issues or document why they are acceptable.",
        )
        issues = review.get("issues") or []
        high = [item for item in issues if item.get("severity") == "high"]
        medium = [item for item in issues if item.get("severity") == "medium"]
        self._add(
            "chk_review_high_issues",
            "review",
            "No high severity review issues",
            "pass" if not high else "fail",
            "high",
            "No high severity review issues." if not high else f"High severity review issues exist: {_short(high)}",
            {"file": "review_report.json", "field": "issues", "value": high},
            "Resolve high severity review issues before manufacturing.",
            blocking=bool(high),
        )
        if medium:
            self._add(
                "chk_review_medium_issues",
                "review",
                "Medium severity review issues reviewed",
                "warning",
                "medium",
                f"Medium severity review issues exist: {_short(medium)}",
                {"file": "review_report.json", "field": "issues", "value": medium},
                "Review and resolve medium severity issues where practical.",
            )

    def _check_design_spec(self, data: dict[str, Any]) -> None:
        spec = data["design_spec"]
        config = data["manufacturing_config"]
        exists = bool(spec)
        self._add(
            "chk_design_spec_exists",
            "design_spec",
            "Design spec exists",
            "pass" if exists else "fail",
            "high",
            "design_spec.json exists." if exists else "design_spec.json is missing.",
            {"file": "design_spec.json", "value": exists},
            "Create or restore design_spec.json before manufacturing.",
            blocking=not exists,
        )
        if not exists:
            return
        part_type = spec.get("part_type")
        self._add(
            "chk_part_type_supported",
            "design_spec",
            "Part type is supported",
            "pass" if part_type in SUPPORTED_PART_TYPES else "fail",
            "high",
            f"part_type is {part_type}." if part_type in SUPPORTED_PART_TYPES else f"Unsupported or missing part_type: {part_type}.",
            {"file": "design_spec.json", "field": "part_type", "value": part_type},
            "Use a supported template part_type.",
            blocking=part_type not in SUPPORTED_PART_TYPES,
        )
        requirements = spec.get("requirements")
        self._add(
            "chk_requirements_exist",
            "design_spec",
            "Requirements exist",
            "pass" if isinstance(requirements, dict) else "fail",
            "high",
            "requirements object exists." if isinstance(requirements, dict) else "requirements object is missing.",
            {"file": "design_spec.json", "field": "requirements", "value": isinstance(requirements, dict)},
            "Add requirements to design_spec.json.",
            blocking=not isinstance(requirements, dict),
        )
        if not isinstance(requirements, dict):
            return

        self._check_size_fields(part_type, requirements)
        self._check_thickness_fields(part_type, requirements, config)
        self._check_cutouts(requirements)
        self._check_screw_bosses(requirements)
        self._check_mounting_holes(requirements)

        radius = requirements.get("corner_radius_mm")
        if radius is not None:
            self._add(
                "chk_corner_radius_nonnegative",
                "design_spec",
                "Corner radius is non-negative",
                "pass" if _is_number(radius) and float(radius) >= 0 else "warning",
                "low",
                "corner_radius_mm is non-negative."
                if _is_number(radius) and float(radius) >= 0
                else "corner_radius_mm should be zero or positive.",
                {"file": "design_spec.json", "field": "requirements.corner_radius_mm", "value": radius},
                "Set corner_radius_mm to zero or a positive value.",
            )

    def _check_size_fields(self, part_type: str | None, requirements: dict[str, Any]) -> None:
        if part_type == "electronics_enclosure":
            value = requirements.get("outer_size_mm")
            ok = _positive_array(value, 3)
            target = "requirements.outer_size_mm"
        elif part_type == "pcb_mounting_plate":
            value = requirements.get("board_size_mm") or requirements.get("outer_size_mm")
            ok = _positive_array(value, 2) or _positive_array(value, 3)
            target = "requirements.board_size_mm"
        elif part_type == "simple_bracket":
            base = requirements.get("base_size_mm")
            vertical = requirements.get("vertical_size_mm")
            ok = _positive_array(base, 3) and _positive_array(vertical, 3)
            value = {"base_size_mm": base, "vertical_size_mm": vertical}
            target = "requirements.base_size_mm + requirements.vertical_size_mm"
        else:
            value = None
            ok = False
            target = "requirements.size"
        self._add(
            "chk_size_fields",
            "design_spec",
            "Critical size fields exist",
            "pass" if ok else "fail",
            "high",
            "Critical size fields are present." if ok else f"Missing or invalid size field: {target}.",
            {"file": "design_spec.json", "field": target, "value": value},
            "Confirm and add the required size fields.",
            blocking=not ok,
        )

    def _check_thickness_fields(
        self, part_type: str | None, requirements: dict[str, Any], config: dict[str, Any]
    ) -> None:
        if part_type == "pcb_mounting_plate":
            value = requirements.get("thickness_mm")
            field = "requirements.thickness_mm"
        elif part_type == "simple_bracket":
            values = [
                (requirements.get("base_size_mm") or [None, None, None])[2],
                (requirements.get("vertical_size_mm") or [None, None, None])[2],
            ]
            value = min([float(v) for v in values if _is_number(v)], default=None)
            field = "requirements.base_size_mm[2]/vertical_size_mm[2]"
        else:
            value = requirements.get("wall_thickness_mm")
            field = "requirements.wall_thickness_mm"
        positive = _is_number(value) and float(value) > 0
        self._add(
            "chk_thickness_positive",
            "design_spec",
            "Wall or plate thickness is positive",
            "pass" if positive else "fail",
            "high",
            "Thickness value is positive." if positive else "Thickness value is missing or invalid.",
            {"file": "design_spec.json", "field": field, "value": value},
            "Set a positive thickness value.",
            blocking=not positive,
        )
        if not positive:
            return
        min_wall = (
            ((config.get("manufacturing_rules") or {}).get("min_wall_thickness_mm"))
            if isinstance(config, dict)
            else None
        )
        threshold = float(min_wall) if _is_number(min_wall) else 1.2
        if float(value) < threshold:
            self._add(
                "chk_thickness_minimum",
                "manufacturability",
                "Thickness meets minimum manufacturing rule",
                "warning",
                "medium",
                f"Thickness {value} mm is below minimum {threshold} mm.",
                {"file": "design_spec.json", "field": field, "value": value, "minimum": threshold},
                "Increase thickness or confirm the manufacturing rule is acceptable.",
            )
        else:
            self._add(
                "chk_thickness_minimum",
                "manufacturability",
                "Thickness meets minimum manufacturing rule",
                "pass",
                "medium",
                f"Thickness {value} mm meets minimum {threshold} mm.",
                {"file": "design_spec.json", "field": field, "value": value, "minimum": threshold},
                None,
            )

    def _check_cutouts(self, requirements: dict[str, Any]) -> None:
        cutouts = requirements.get("cutouts") or []
        if not cutouts:
            self._add(
                "chk_cutouts_valid",
                "design_spec",
                "Cutouts are defined when present",
                "skipped",
                "low",
                "No cutouts are defined.",
                {"file": "design_spec.json", "field": "requirements.cutouts", "value": []},
                None,
            )
            return
        invalid = []
        placeholder_usb = []
        for idx, cutout in enumerate(cutouts):
            if not isinstance(cutout, dict) or not cutout.get("type") or not (cutout.get("face") or cutout.get("position")) or not cutout.get("size_mm"):
                invalid.append(idx)
            if (cutout.get("type") in {"usb_c", "rectangular"} or "usb" in str(cutout.get("name", "")).lower()) and cutout.get("size_mm") == [12.0, 6.0]:
                placeholder_usb.append(idx)
        self._add(
            "chk_cutouts_valid",
            "design_spec",
            "Cutouts are defined when present",
            "pass" if not invalid else "warning",
            "medium",
            "Cutouts include type, face/position, and size."
            if not invalid
            else f"Cutouts missing type, face/position, or size at indexes: {invalid}.",
            {"file": "design_spec.json", "field": "requirements.cutouts", "invalid_indexes": invalid},
            "Complete cutout metadata before manufacturing.",
        )
        if placeholder_usb:
            self._add(
                "chk_usb_cutout_confirmed",
                "dimensions",
                "USB-C cutout dimensions confirmed",
                "warning",
                "medium",
                "USB-C cutout appears to use placeholder [12, 6] mm dimensions.",
                {"file": "design_spec.json", "field": "requirements.cutouts", "placeholder_indexes": placeholder_usb},
                "Confirm actual connector opening size and board offset.",
            )

    def _check_screw_bosses(self, requirements: dict[str, Any]) -> None:
        bosses = requirements.get("screw_bosses") or {}
        if not bosses.get("enabled"):
            return
        outer = bosses.get("outer_diameter_mm")
        hole = bosses.get("hole_diameter_mm")
        ok = _is_number(outer) and _is_number(hole) and float(outer) > float(hole)
        self._add(
            "chk_screw_boss_dimensions",
            "design_spec",
            "Screw boss outer diameter exceeds hole diameter",
            "pass" if ok else "warning",
            "medium",
            "Screw boss dimensions are plausible." if ok else "Screw boss outer diameter must exceed hole diameter.",
            {"file": "design_spec.json", "field": "requirements.screw_bosses", "value": bosses},
            "Set screw boss outer_diameter_mm greater than hole_diameter_mm.",
        )
        if not _is_number(bosses.get("height_mm")):
            self._add(
                "chk_screw_boss_height",
                "design_spec",
                "Screw boss height exists",
                "warning",
                "medium",
                "Screw boss height_mm is missing.",
                {"file": "design_spec.json", "field": "requirements.screw_bosses.height_mm"},
                "Confirm and set screw boss height.",
            )

    def _check_mounting_holes(self, requirements: dict[str, Any]) -> None:
        holes = requirements.get("mounting_holes") or {}
        if not holes.get("enabled"):
            return
        diameter = holes.get("diameter_mm")
        self._add(
            "chk_mounting_hole_diameter",
            "design_spec",
            "Mounting hole diameter exists",
            "pass" if _is_number(diameter) and float(diameter) > 0 else "warning",
            "medium",
            "Mounting hole diameter is positive."
            if _is_number(diameter) and float(diameter) > 0
            else "Mounting holes are enabled but diameter_mm is missing or invalid.",
            {"file": "design_spec.json", "field": "requirements.mounting_holes.diameter_mm", "value": diameter},
            "Confirm screw clearance and set mounting_holes.diameter_mm.",
        )

    def _check_references(self, data: dict[str, Any]) -> None:
        references = data["references"].get("references", []) if isinstance(data["references"], dict) else []
        analysis = data["reference_analysis"]
        if references:
            self._add(
                "chk_reference_analysis_exists",
                "references",
                "Reference analysis exists for attached references",
                "pass" if analysis else "warning",
                "low",
                "reference_analysis.json exists." if analysis else "References exist but reference_analysis.json is missing.",
                {"file": "reference_analysis.json", "value": bool(analysis)},
                "Run reference analysis before final manufacturing review.",
            )
        uncertainties = _dimension_uncertainties(analysis, data["design_spec"])
        confirmed = data["confirmed_dimensions"]
        if uncertainties:
            self._add(
                "chk_confirmed_dimensions",
                "dimensions",
                "Critical dimensions confirmed",
                "pass" if confirmed else "warning",
                "medium",
                "confirmed_dimensions.json exists."
                if confirmed
                else "Reference analysis contains dimension uncertainties, but confirmed_dimensions.json is missing.",
                {"file": "confirmed_dimensions.json", "uncertainty_count": len(uncertainties)},
                "Confirm outer size, wall thickness, and cutout dimensions before manufacturing.",
            )
        if confirmed:
            invalid = [
                item for item in confirmed.get("dimensions", []) if item.get("unit") != "mm" or not _positive_value(item.get("value"))
            ]
            self._add(
                "chk_confirmed_dimension_values",
                "dimensions",
                "Confirmed dimension values are valid",
                "pass" if not invalid else "warning",
                "medium",
                "Confirmed dimensions are positive millimeter values."
                if not invalid
                else f"Invalid confirmed dimension entries exist: {_short(invalid)}",
                {"file": "confirmed_dimensions.json", "invalid": invalid},
                "Use positive mm values for all confirmed dimensions.",
            )
        suggestions = data["spec_suggestions"].get("suggestions", []) if isinstance(data["spec_suggestions"], dict) else []
        pending = [item for item in suggestions if item.get("status", "pending") == "pending"]
        if pending:
            high_conf = [item for item in pending if float(item.get("confidence") or 0) >= 0.7]
            self._add(
                "chk_pending_spec_suggestions",
                "spec_suggestions",
                "Spec suggestions reviewed",
                "warning",
                "medium" if high_conf else "low",
                f"Pending spec suggestions exist: {len(pending)}.",
                {"file": "spec_suggestions.json", "pending_count": len(pending), "high_confidence_count": len(high_conf)},
                "Apply or reject relevant spec suggestions before final export.",
            )
        elif data["applied_spec_suggestions"]:
            self._add(
                "chk_applied_spec_suggestions",
                "spec_suggestions",
                "Applied spec suggestions recorded",
                "pass",
                "low",
                "applied_spec_suggestions.json exists.",
                {"file": "applied_spec_suggestions.json", "value": True},
                None,
            )

    def _check_comparison(self, data: dict[str, Any]) -> None:
        metadata = data["metadata"]
        created_from = metadata.get("created_from")
        latest = data["latest_comparison_report"]
        if created_from:
            expected = self.run_dir / "comparisons" / f"{created_from}_to_{self.run_id}.json"
            exists = expected.exists() or bool(latest)
            self._add(
                "chk_parent_comparison_exists",
                "comparison",
                "Comparison with parent exists",
                "pass" if exists else "warning",
                "low",
                "Comparison report with parent exists."
                if exists
                else f"Run was created from {created_from}, but no parent comparison report was found.",
                {"file": f"comparisons/{created_from}_to_{self.run_id}.json", "value": exists},
                "Generate a comparison with the parent run.",
            )
        if latest:
            self._add(
                "chk_latest_comparison_exists",
                "comparison",
                "Latest comparison report exists",
                "pass",
                "low",
                "latest_comparison_report.json exists.",
                {"file": "latest_comparison_report.json", "value": True},
                None,
            )
            validation = latest.get("validation_changes") or {}
            review = latest.get("review_changes") or {}
            worsened = bool(validation.get("errors_added")) or (
                review.get("source_status") == "pass" and review.get("target_status") != "pass"
            )
            if worsened:
                self._add(
                    "chk_comparison_not_worsened",
                    "comparison",
                    "Comparison does not show worsened validation or review",
                    "warning",
                    "medium",
                    "Latest comparison suggests validation or review may have worsened.",
                    {"file": "latest_comparison_report.json"},
                    "Review comparison before selecting this run for manufacturing.",
                )

    def _check_project(self, data: dict[str, Any]) -> None:
        if not self.project_id:
            return
        project_exists = bool(self.project)
        self._add(
            "chk_project_exists",
            "project",
            "Project context exists",
            "pass" if project_exists else "warning",
            "low",
            "project.json exists." if project_exists else "Project context was provided but project.json was not loaded.",
            {"file": "project.json", "value": project_exists},
            "Check the project_id and rerun readiness.",
        )
        if not project_exists:
            return
        selected = self.project.get("selected_run_id")
        self._add(
            "chk_project_selected_run",
            "project",
            "Run is selected project candidate",
            "pass" if selected == self.run_id else "warning",
            "low",
            "This run is the selected project candidate."
            if selected == self.run_id
            else f"Project selected_run_id is {selected}, not {self.run_id}.",
            {"file": "project.json", "field": "selected_run_id", "value": selected},
            "Select this run as final candidate or run readiness on the selected run.",
        )
        reason = self.project.get("selected_reason")
        self._add(
            "chk_project_selected_reason",
            "project",
            "Selected candidate reason is recorded",
            "pass" if reason else "warning",
            "low",
            "selected_reason is recorded." if reason else "selected_reason is missing.",
            {"file": "project.json", "field": "selected_reason", "value": reason},
            "Record why this run was selected.",
        )
        try:
            lineage_path = self.project_dir / "lineage.json" if self.project_dir else None
            lineage_ok = bool(lineage_path and lineage_path.exists())
        except Exception:
            lineage_ok = False
        self._add(
            "chk_project_lineage_exists",
            "project",
            "Project lineage is available",
            "pass" if lineage_ok else "warning",
            "low",
            "lineage.json exists." if lineage_ok else "lineage.json has not been generated yet.",
            {"file": "lineage.json", "value": lineage_ok},
            "Generate project lineage before final export.",
        )

    def _add(
        self,
        check_id: str,
        category: str,
        label: str,
        status: str,
        severity: str,
        message: str,
        evidence: dict[str, Any],
        suggested_fix: str | None,
        blocking: bool = False,
    ) -> None:
        check = {
            "id": check_id,
            "category": category,
            "label": label,
            "status": status,
            "severity": severity,
            "message": message,
            "evidence": evidence,
            "suggested_fix": suggested_fix,
        }
        self.checks.append(check)
        if status == "fail" and blocking:
            self.blocking_issues.append(message)
        elif status == "warning":
            self.warnings.append(message)
        if suggested_fix and status in {"fail", "warning"}:
            self.recommendations.append(suggested_fix)

    def _build_report(self) -> dict[str, Any]:
        score = 100
        for check in self.checks:
            status = check["status"]
            severity = check["severity"]
            if status == "fail":
                score -= {"high": 30, "medium": 15, "low": 5}.get(severity, 5)
            elif status == "warning":
                score -= {"high": 15, "medium": 8, "low": 3}.get(severity, 3)
        score = max(0, min(100, score))
        has_blocking = bool(self.blocking_issues)
        has_medium_warning = any(check["status"] == "warning" and check["severity"] in {"medium", "high"} for check in self.checks)
        if has_blocking:
            status = "fail"
        elif score >= 90 and not has_medium_warning:
            status = "pass"
        else:
            status = "warning"
        summary = {
            "pass": "Run is ready for manufacturing export based on the local checklist.",
            "warning": "Run is mostly ready, but some manufacturing assumptions need review.",
            "fail": "Run has blocking manufacturing readiness issues.",
        }[status]
        return {
            "run_id": self.run_id,
            "project_id": self.project_id,
            "status": status,
            "score": score,
            "summary": summary,
            "checks": self.checks,
            "blocking_issues": self.blocking_issues,
            "warnings": _dedupe(self.warnings),
            "recommendations": _dedupe(self.recommendations),
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }


def read_readiness_report(run_dir: Path) -> dict[str, Any] | None:
    data = _read_json(run_dir / REPORT_FILENAME)
    return data or None


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def _write_json(path: Path, data: dict[str, Any]) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _positive_array(value: Any, length: int) -> bool:
    return isinstance(value, list) and len(value) == length and all(_is_number(item) and float(item) > 0 for item in value)


def _positive_value(value: Any) -> bool:
    if _is_number(value):
        return float(value) > 0
    if isinstance(value, list):
        return bool(value) and all(_is_number(item) and float(item) > 0 for item in value)
    return False


def _contains(value: Any, needles: list[str]) -> bool:
    text = json.dumps(value, ensure_ascii=False).lower()
    return any(needle in text for needle in needles)


def _short(value: Any, limit: int = 220) -> str:
    text = json.dumps(value, ensure_ascii=False)
    return text if len(text) <= limit else f"{text[:limit]}..."


def _dimension_uncertainties(reference_analysis: dict[str, Any], design_spec: dict[str, Any]) -> list[dict[str, Any]]:
    uncertainties: list[dict[str, Any]] = []
    for item in reference_analysis.get("references_analyzed", []) if isinstance(reference_analysis, dict) else []:
        for hint in item.get("dimension_hints", []) if isinstance(item, dict) else []:
            if hint.get("status") == "requires_user_confirmation":
                uncertainties.append(deepcopy(hint))
    hints = design_spec.get("reference_hints", {}) if isinstance(design_spec, dict) else {}
    for item in hints.get("dimension_uncertainties", []) if isinstance(hints, dict) else []:
        if isinstance(item, dict):
            uncertainties.append(deepcopy(item))
    return uncertainties


def _dedupe(values: list[str]) -> list[str]:
    out: list[str] = []
    for value in values:
        if value not in out:
            out.append(value)
    return out
