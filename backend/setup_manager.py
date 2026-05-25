import json
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from cad_runner import create_run, get_run_dir, load_config, save_config
from environment_doctor import EnvironmentDoctor
from manufacturing_readiness import ManufacturingReadinessChecker
from project_manager import ProjectManager
from reviewer import generate_review
from schemas import ManufacturingConfig


PROJECT_ROOT = Path(__file__).resolve().parents[1]
HARNESS_ROOT = PROJECT_ROOT / "cad_harness"
SETUP_STATUS_PATH = HARNESS_ROOT / "setup_status.json"
APP_SETTINGS_PATH = HARNESS_ROOT / "app_settings.json"

SETUP_STEPS = {"welcome", "doctor", "manufacturing", "preferences", "llm", "sample", "complete"}
SPEC_BUILDER_MODES = {"rule_based", "llm", "llm_with_fallback"}
REVIEW_MODES = {"rule_based", "llm"}
PRINTER_TYPES = {"FDM", "SLA", "CNC", "Other"}
LLM_PROVIDER_TYPES = {None, "none", "openai_compatible", "local_command"}


DEFAULT_PREFERENCES: dict[str, Any] = {
    "default_spec_builder_mode": "rule_based",
    "default_review_mode": "rule_based",
    "default_auto_review": True,
    "default_auto_readiness_check": True,
    "default_auto_compare": True,
    "default_project_export_include_sources": True,
}

DEFAULT_MANUFACTURING_PROFILE: dict[str, Any] = {
    "profile_name": "Default FDM",
    "min_wall_thickness_mm": 1.2,
    "default_clearance_mm": 0.3,
    "printer_type": "FDM",
    "material": "PLA",
    "build_volume_mm": [256.0, 256.0, 256.0],
    "nozzle_diameter_mm": 0.4,
}

DEFAULT_LLM: dict[str, Any] = {
    "enabled": False,
    "provider_type": None,
    "configured": False,
    "notes": "No secrets are stored here.",
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class SetupManager:
    def __init__(self, harness_root: Path | None = None) -> None:
        self.harness_root = harness_root or HARNESS_ROOT
        self.status_path = self.harness_root / "setup_status.json"
        self.settings_path = self.harness_root / "app_settings.json"

    def ensure_storage(self) -> None:
        self.harness_root.mkdir(parents=True, exist_ok=True)

    def initial_status(self) -> dict[str, Any]:
        now = _now()
        return {
            "setup_complete": False,
            "current_step": "doctor",
            "completed_steps": ["welcome"],
            "skipped_steps": [],
            "created_at": now,
            "updated_at": now,
            "preferences": deepcopy(DEFAULT_PREFERENCES),
            "manufacturing_profile": deepcopy(DEFAULT_MANUFACTURING_PROFILE),
            "llm": deepcopy(DEFAULT_LLM),
            "doctor_summary": {
                "last_status": "unknown",
                "cad_generation": "unknown",
                "rendering": "unknown",
                "storage": "unknown",
                "llm_provider": "unknown",
                "last_run_at": None,
            },
            "sample_run": {"created": False, "run_id": None, "project_id": None},
        }

    def read_status(self, create: bool = True) -> dict[str, Any]:
        if not self.status_path.exists():
            if not create:
                raise FileNotFoundError(self.status_path)
            status = self.initial_status()
            self.write_status(status)
            return status
        try:
            loaded = json.loads(self.status_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            loaded = {}
        status = self._normalize_status(loaded)
        if status != loaded:
            self.write_status(status)
        return status

    def write_status(self, status: dict[str, Any]) -> dict[str, Any]:
        self.ensure_storage()
        self.status_path.write_text(json.dumps(status, indent=2), encoding="utf-8")
        return status

    def update_status(self, patch: dict[str, Any]) -> dict[str, Any]:
        status = self.read_status()
        for key in ["current_step", "completed_steps", "skipped_steps"]:
            if key in patch:
                status[key] = self._sanitize_step_value(key, patch[key])
        if "preferences" in patch and isinstance(patch["preferences"], dict):
            status["preferences"] = self._sanitize_preferences({**status["preferences"], **patch["preferences"]})
        if "manufacturing_profile" in patch and isinstance(patch["manufacturing_profile"], dict):
            status["manufacturing_profile"] = self._sanitize_manufacturing_profile(
                {**status["manufacturing_profile"], **patch["manufacturing_profile"]},
                allow_partial=True,
            )
        if "llm" in patch and isinstance(patch["llm"], dict):
            status["llm"] = self._sanitize_llm({**status["llm"], **patch["llm"]})
        status["updated_at"] = _now()
        return self.write_status(status)

    def run_doctor(self) -> dict[str, Any]:
        report = EnvironmentDoctor().run_all_checks(save=True, include_frontend=True, include_optional=True)
        status = self.read_status()
        status["doctor_summary"] = self.doctor_summary(report)
        self._mark_completed(status, "doctor")
        status["current_step"] = "manufacturing"
        status["updated_at"] = _now()
        self.write_status(status)
        return {"setup_status": status, "doctor_report": report}

    def doctor_summary(self, report: dict[str, Any]) -> dict[str, Any]:
        capabilities = report.get("capabilities") or {}
        return {
            "last_status": report.get("status", "unknown"),
            "cad_generation": capabilities.get("cad_generation", "unknown"),
            "rendering": capabilities.get("rendering", "unknown"),
            "storage": capabilities.get("storage", "unknown"),
            "llm_provider": capabilities.get("llm_provider", "unknown"),
            "last_run_at": report.get("generated_at") or _now(),
        }

    def save_manufacturing_profile(self, profile: dict[str, Any]) -> dict[str, Any]:
        clean = self._sanitize_manufacturing_profile(profile, allow_partial=False)
        config = self._profile_to_config(clean)
        save_config(config)
        status = self.read_status()
        status["manufacturing_profile"] = clean
        self._mark_completed(status, "manufacturing")
        status["current_step"] = "preferences"
        status["updated_at"] = _now()
        return self.write_status(status)

    def save_preferences(self, preferences: dict[str, Any]) -> dict[str, Any]:
        clean = self._sanitize_preferences({**DEFAULT_PREFERENCES, **preferences})
        self.save_app_settings(clean)
        status = self.read_status()
        status["preferences"] = clean
        self._mark_completed(status, "preferences")
        status["current_step"] = "llm"
        status["updated_at"] = _now()
        return self.write_status(status)

    def save_app_settings(self, preferences: dict[str, Any]) -> dict[str, Any]:
        settings = {
            "default_spec_builder_mode": preferences["default_spec_builder_mode"],
            "default_review_mode": preferences["default_review_mode"],
            "default_auto_review": preferences["default_auto_review"],
            "default_auto_readiness_check": preferences["default_auto_readiness_check"],
            "default_auto_compare": preferences["default_auto_compare"],
            "default_manufacturing_profile": self.read_status().get("manufacturing_profile", {}).get(
                "profile_name", "Default FDM"
            ),
        }
        self.ensure_storage()
        self.settings_path.write_text(json.dumps(settings, indent=2), encoding="utf-8")
        return settings

    def read_app_settings(self) -> dict[str, Any]:
        if not self.settings_path.exists():
            return self.save_app_settings(DEFAULT_PREFERENCES)
        try:
            data = json.loads(self.settings_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            data = {}
        return {**self.save_app_settings(DEFAULT_PREFERENCES), **data} if not data else data

    def create_sample_run(self, create_project: bool = True, sample_type: str = "electronics_enclosure") -> dict[str, Any]:
        if sample_type != "electronics_enclosure":
            raise ValueError("Only electronics_enclosure sample runs are currently supported.")
        status = self.read_status()
        preferences = status.get("preferences") or DEFAULT_PREFERENCES
        prompt = "Create a small ESP32 electronics enclosure with a USB-C front cutout, lid, screw bosses, and mounting holes."
        try:
            result = create_run(
                prompt,
                load_config(),
                "electronics_enclosure",
                auto_review=bool(preferences.get("default_auto_review", True)),
                review_mode=preferences.get("default_review_mode", "rule_based"),
                spec_builder_mode=preferences.get("default_spec_builder_mode", "rule_based"),
            )
            run_id = result["run_id"]
            run_dir = get_run_dir(run_id)
            if not result.get("review_report"):
                generate_review(run_id, run_dir, mode="rule_based")
            readiness = ManufacturingReadinessChecker(run_id, run_dir).run(save=True)
            project_id = None
            if create_project:
                project = ProjectManager().create_project(
                    "Sample Electronics Enclosure",
                    "First-run setup sample generated by the setup wizard.",
                    [run_id],
                    ["sample", "setup"],
                    {"status": "sample"},
                )
                project_id = project["project_id"]
                ProjectManager().set_selected_run(project_id, run_id, "Generated during setup.")
            status["sample_run"] = {"created": True, "run_id": run_id, "project_id": project_id}
            self._mark_completed(status, "sample")
            status["current_step"] = "complete"
            status["updated_at"] = _now()
            self.write_status(status)
            return {
                "status": "success",
                "setup_status": status,
                "run_id": run_id,
                "project_id": project_id,
                "validation_report": result.get("validation_report"),
                "readiness_report": readiness,
            }
        except Exception as exc:
            hint = self._doctor_hint_for_generation_failure()
            return {
                "status": "failed",
                "setup_status": status,
                "error": str(exc),
                "doctor_hint": hint,
            }

    def complete_setup(self) -> dict[str, Any]:
        status = self.read_status()
        status["setup_complete"] = True
        status["current_step"] = "complete"
        self._mark_completed(status, "complete")
        status["updated_at"] = _now()
        return self.write_status(status)

    def reset_setup(self, reset_app_settings: bool = False) -> dict[str, Any]:
        status = self.initial_status()
        self.write_status(status)
        if reset_app_settings and self.settings_path.exists():
            self.settings_path.unlink()
        return status

    def _normalize_status(self, loaded: dict[str, Any]) -> dict[str, Any]:
        status = self.initial_status()
        if isinstance(loaded, dict):
            status.update({key: value for key, value in loaded.items() if key in status})
            status["preferences"] = self._sanitize_preferences({**DEFAULT_PREFERENCES, **(loaded.get("preferences") or {})})
            status["manufacturing_profile"] = self._sanitize_manufacturing_profile(
                {**DEFAULT_MANUFACTURING_PROFILE, **(loaded.get("manufacturing_profile") or {})},
                allow_partial=True,
            )
            status["llm"] = self._sanitize_llm({**DEFAULT_LLM, **(loaded.get("llm") or {})})
        return status

    def _sanitize_step_value(self, key: str, value: Any) -> Any:
        if key == "current_step":
            return value if value in SETUP_STEPS else "doctor"
        if isinstance(value, list):
            return [item for item in value if item in SETUP_STEPS]
        return []

    def _sanitize_preferences(self, preferences: dict[str, Any]) -> dict[str, Any]:
        clean = deepcopy(DEFAULT_PREFERENCES)
        clean.update(preferences)
        if clean["default_spec_builder_mode"] not in SPEC_BUILDER_MODES:
            clean["default_spec_builder_mode"] = "rule_based"
        if clean["default_review_mode"] not in REVIEW_MODES:
            clean["default_review_mode"] = "rule_based"
        for key in [
            "default_auto_review",
            "default_auto_readiness_check",
            "default_auto_compare",
            "default_project_export_include_sources",
        ]:
            clean[key] = bool(clean.get(key))
        return clean

    def _sanitize_llm(self, llm: dict[str, Any]) -> dict[str, Any]:
        provider_type = llm.get("provider_type")
        if provider_type == "none":
            provider_type = None
        if provider_type not in LLM_PROVIDER_TYPES:
            provider_type = None
        return {
            "enabled": bool(llm.get("enabled")),
            "provider_type": provider_type,
            "configured": bool(llm.get("configured")),
            "notes": "No secrets are stored here.",
        }

    def _sanitize_manufacturing_profile(self, profile: dict[str, Any], allow_partial: bool) -> dict[str, Any]:
        clean = deepcopy(DEFAULT_MANUFACTURING_PROFILE)
        clean.update({key: value for key, value in profile.items() if value is not None})
        clean["profile_name"] = str(clean.get("profile_name") or "Default FDM").strip() or "Default FDM"
        clean["printer_type"] = clean.get("printer_type") if clean.get("printer_type") in PRINTER_TYPES else "FDM"
        clean["material"] = str(clean.get("material") or "PLA").strip() or "PLA"
        for key in ["min_wall_thickness_mm", "default_clearance_mm", "nozzle_diameter_mm"]:
            clean[key] = self._positive_float(clean.get(key), key, allow_zero=key == "default_clearance_mm")
        build_volume = clean.get("build_volume_mm")
        if not isinstance(build_volume, list) or len(build_volume) != 3:
            if allow_partial:
                build_volume = deepcopy(DEFAULT_MANUFACTURING_PROFILE["build_volume_mm"])
            else:
                raise ValueError("build_volume_mm must contain three positive numbers.")
        clean["build_volume_mm"] = [self._positive_float(item, "build_volume_mm") for item in build_volume]
        return clean

    def _profile_to_config(self, profile: dict[str, Any]) -> ManufacturingConfig:
        config = load_config()
        data = config.model_dump()
        technology = profile["printer_type"] if profile["printer_type"] in {"FDM", "SLA"} else "FDM"
        data["printer_profile"].update(
            {
                "printer_name": profile["profile_name"],
                "technology": technology,
                "build_volume_mm": profile["build_volume_mm"],
                "nozzle_diameter_mm": profile["nozzle_diameter_mm"],
                "material": profile["material"],
            }
        )
        data["manufacturing_rules"].update(
            {
                "min_wall_thickness_mm": profile["min_wall_thickness_mm"],
                "fit_clearance_mm": profile["default_clearance_mm"],
                "hole_clearance_mm": profile["default_clearance_mm"],
            }
        )
        return ManufacturingConfig.model_validate(data)

    def _positive_float(self, value: Any, field: str, allow_zero: bool = False) -> float:
        try:
            number = float(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{field} must be a number.") from exc
        if number < 0 or (number == 0 and not allow_zero):
            raise ValueError(f"{field} must be positive.")
        return number

    def _mark_completed(self, status: dict[str, Any], step: str) -> None:
        completed = list(status.get("completed_steps") or [])
        if step not in completed:
            completed.append(step)
        status["completed_steps"] = completed

    def _doctor_hint_for_generation_failure(self) -> dict[str, Any] | None:
        report_path = self.harness_root / "doctor_report.json"
        if not report_path.exists():
            return {"message": "Run Environment Doctor to check CAD dependencies.", "link": "/doctor"}
        try:
            report = json.loads(report_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {"message": "Doctor report is unreadable; rerun Environment Doctor.", "link": "/doctor"}
        for check in report.get("checks", []):
            if check.get("id") in {"chk_build123d_import", "chk_cad_templates_electronics_enclosure_import"}:
                if check.get("status") != "pass":
                    return {
                        "message": check.get("message", "CAD dependency check did not pass."),
                        "suggested_fix": check.get("suggested_fix"),
                        "install_hint": check.get("install_hint"),
                        "link": "/doctor",
                    }
        return {"message": "Review Environment Doctor CAD generation and rendering checks.", "link": "/doctor"}
