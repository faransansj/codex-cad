from typing import Any, Literal

from pydantic import BaseModel, Field


Technology = Literal["FDM", "SLA", "SLS"]
ScrewSize = Literal["M2", "M2.5", "M3", "M4"]
ReviewMode = Literal["rule_based", "llm"]
SpecBuilderMode = Literal["rule_based", "llm", "llm_with_fallback"]
ReferenceType = Literal["image", "drawing", "pdf", "sketch", "unknown"]
ReferenceView = Literal[
    "top",
    "front",
    "right",
    "left",
    "bottom",
    "back",
    "isometric",
    "section",
    "unknown",
]
ReferenceRole = Literal[
    "visual_reference",
    "geometry_reference",
    "dimension_reference",
    "manufacturing_reference",
    "inspiration",
    "unknown",
]


class ReferenceEntry(BaseModel):
    id: str
    filename: str
    stored_path: str
    type: ReferenceType = "unknown"
    label: str = ""
    view: ReferenceView = "unknown"
    role: ReferenceRole = "visual_reference"
    description: str = ""
    confidence: float = 1.0
    source: str = "user_upload"


class PrinterProfile(BaseModel):
    printer_name: str = "Bambu Lab P1P"
    technology: Technology = "FDM"
    build_volume_mm: list[float] = Field(default_factory=lambda: [256.0, 256.0, 256.0], min_length=3, max_length=3)
    nozzle_diameter_mm: float = 0.4
    layer_height_mm: float = 0.2
    material: str = "PLA"


class ManufacturingRules(BaseModel):
    min_wall_thickness_mm: float = 1.2
    recommended_wall_thickness_mm: float = 2.0
    hole_clearance_mm: float = 0.2
    fit_clearance_mm: float = 0.3
    overhang_limit_deg: float = 45.0


class HardwareDefaults(BaseModel):
    default_screw: ScrewSize = "M3"
    m2_clearance_hole_mm: float = 2.4
    m2_insert_hole_mm: float = 3.2
    m2_boss_outer_diameter_mm: float = 5.0
    m25_clearance_hole_mm: float = 2.9
    m25_insert_hole_mm: float = 3.8
    m25_boss_outer_diameter_mm: float = 6.0
    m3_clearance_hole_mm: float = 3.2
    m3_insert_hole_mm: float = 4.2
    m3_boss_outer_diameter_mm: float = 7.0
    m4_clearance_hole_mm: float = 4.3
    m4_insert_hole_mm: float = 5.6
    m4_boss_outer_diameter_mm: float = 9.0
    use_heat_set_inserts: bool = False


class ManufacturingConfig(BaseModel):
    printer_profile: PrinterProfile = Field(default_factory=PrinterProfile)
    manufacturing_rules: ManufacturingRules = Field(default_factory=ManufacturingRules)
    hardware_defaults: HardwareDefaults = Field(default_factory=HardwareDefaults)


class GenerateRequest(BaseModel):
    prompt: str = Field(min_length=1)
    manufacturing_config: ManufacturingConfig | None = None
    part_type_hint: str | None = None
    auto_review: bool = False
    review_mode: ReviewMode = "rule_based"
    spec_builder_mode: SpecBuilderMode = "rule_based"


class GenerateResponse(BaseModel):
    run_id: str
    status: str
    validation_report: dict
    review_report: dict | None = None


class SpecPreviewRequest(BaseModel):
    prompt: str = Field(min_length=1)
    manufacturing_config: ManufacturingConfig | None = None
    part_type_hint: str | None = None
    spec_builder_mode: SpecBuilderMode = "rule_based"


class DoctorRequest(BaseModel):
    save: bool = True
    include_frontend: bool = True
    include_optional: bool = True


class RunSummary(BaseModel):
    run_id: str
    status: str
    created_at: str | None = None
    prompt: str | None = None
    part_type: str | None = None
    selected_template: str | None = None
    renders: dict[str, str] = Field(default_factory=dict)
    review_status: str = "not_reviewed"
    creation_mode: str | None = None
    created_from: str | None = None
    has_references: bool = False
    reference_count: int = 0
    first_reference_thumb: str | None = None
    has_reference_analysis: bool = False
    has_confirmed_dimensions: bool = False
    has_spec_suggestions: bool = False
    has_applied_spec_suggestions: bool = False
    comparison_count: int = 0
    project_ids: list[str] = Field(default_factory=list)
    manufacturing_readiness_status: str | None = None
    manufacturing_readiness_score: int | None = None
    has_readiness_fix_suggestions: bool = False
    has_applied_readiness_fixes: bool = False
    has_manual_override_plan: bool = False
    spec_builder_mode: str | None = None
    spec_builder_fallback_used: bool | None = None
    annotations: dict = Field(default_factory=dict)
    display_name: str = ""
    tags: list[str] = Field(default_factory=list)
    favorite: bool = False
    archived: bool = False
    candidate_status: str = "none"
    template_usage: dict | None = None
    template_id: str | None = None
    template_name: str | None = None


class RunAnnotationsPatch(BaseModel):
    display_name: str | None = None
    tags: list[str] | None = None
    notes: str | None = None
    favorite: bool | None = None
    archived: bool | None = None
    candidate_status: str | None = None


class QARunRequest(BaseModel):
    strict: bool = False
    skip_cad: bool = False
    skip_frontend: bool = True
    keep_test_runs: bool = False


class TemplatePreviewRequest(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)


class TemplateGenerateRequest(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    project_id: str | None = None
    auto_review: bool = True
    review_mode: ReviewMode = "rule_based"
    auto_readiness_check: bool = True


class TemplateCreateRequest(BaseModel):
    template_id: str | None = None
    name: str
    description: str = ""
    category: str = "general"
    part_type_hint: str
    spec_builder_mode: SpecBuilderMode = "rule_based"
    prompt_template: str
    parameters: list[dict[str, Any]] = Field(default_factory=list)
    default_values: dict[str, Any] = Field(default_factory=dict)
    design_spec_seed: dict[str, Any] | None = None
    tags: list[str] = Field(default_factory=list)
    notes: str = ""
    recommended_profile: str = "Default FDM"


class TemplatePatchRequest(BaseModel):
    name: str | None = None
    description: str | None = None
    category: str | None = None
    part_type_hint: str | None = None
    spec_builder_mode: SpecBuilderMode | None = None
    prompt_template: str | None = None
    parameters: list[dict[str, Any]] | None = None
    default_values: dict[str, Any] | None = None
    design_spec_seed: dict[str, Any] | None = None
    tags: list[str] | None = None
    notes: str | None = None
    recommended_profile: str | None = None


class ReviewRequest(BaseModel):
    mode: ReviewMode = "rule_based"
    include_images: bool = False


class ReviseRequest(BaseModel):
    mode: ReviewMode = "rule_based"
    user_instruction: str = ""
    auto_review: bool = True
    review_mode: ReviewMode = "rule_based"


class ReviseResponse(BaseModel):
    new_run_id: str
    source_run_id: str
    revision_plan: dict
    run: dict


class ConfirmedDimensionInput(BaseModel):
    target: str
    label: str = ""
    value: float | list[float]
    unit: str = "mm"
    source_reference: str | None = None
    reason: str = ""


class ConfirmDimensionsRequest(BaseModel):
    dimensions: list[ConfirmedDimensionInput]
    apply_to_current_design_spec: bool = False


class CreateRunFromConfirmedDimensionsRequest(BaseModel):
    dimensions: list[ConfirmedDimensionInput]
    auto_review: bool = True
    review_mode: ReviewMode = "rule_based"


class SuggestSpecUpdatesRequest(BaseModel):
    mode: ReviewMode = "rule_based"


class ApplySpecSuggestionsRequest(BaseModel):
    accepted_suggestion_ids: list[str]
    auto_review: bool = True
    review_mode: ReviewMode = "rule_based"


class CompareRunsRequest(BaseModel):
    source_run_id: str
    target_run_id: str
    save_to_target: bool = True


class CreateProjectRequest(BaseModel):
    name: str
    description: str = ""
    run_ids: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)


class UpdateProjectRequest(BaseModel):
    name: str | None = None
    description: str | None = None
    tags: list[str] | None = None
    metadata: dict | None = None
    selected_run_id: str | None = None
    selected_reason: str | None = None


class ProjectRunsRequest(BaseModel):
    run_ids: list[str]


class SelectProjectRunRequest(BaseModel):
    run_id: str
    reason: str = ""


class ExportProjectRequest(BaseModel):
    run_id: str | None = None
    include_step: bool = True
    include_stl: bool = True
    include_renders: bool = True
    include_reports: bool = True
    include_references: bool = True
    include_source_code: bool = True
    package_name: str = ""


class RunReadinessRequest(BaseModel):
    project_id: str | None = None
    save: bool = True


class ProjectReadinessRequest(BaseModel):
    run_id: str | None = None


class ResolveReadinessRequest(BaseModel):
    project_id: str | None = None
    mode: ReviewMode = "rule_based"


class ApplyReadinessFixesRequest(BaseModel):
    project_id: str | None = None
    accepted_fix_ids: list[str]
    auto_review: bool = True
    review_mode: ReviewMode = "rule_based"
    auto_readiness_check: bool = True
    auto_compare: bool = True


class SpecEdit(BaseModel):
    path: str
    value: Any


class ValidateSpecEditsRequest(BaseModel):
    edits: list[SpecEdit]


class ApplySpecEditsRequest(BaseModel):
    project_id: str | None = None
    edits: list[SpecEdit]
    note: str = ""
    auto_review: bool = True
    review_mode: ReviewMode = "rule_based"
    auto_readiness_check: bool = True
    auto_compare: bool = True
    add_to_project: bool = True


ReferenceAnalysisMode = Literal["rule_based", "llm_vision"]


class AnalyzeReferencesRequest(BaseModel):
    mode: ReferenceAnalysisMode = "rule_based"
    apply_hints: bool = True


class SetupUpdateRequest(BaseModel):
    current_step: str | None = None
    completed_steps: list[str] | None = None
    skipped_steps: list[str] | None = None
    preferences: dict[str, Any] | None = None
    manufacturing_profile: dict[str, Any] | None = None
    llm: dict[str, Any] | None = None


class SetupManufacturingProfileRequest(BaseModel):
    profile_name: str = "Default FDM"
    printer_type: str = "FDM"
    material: str = "PLA"
    min_wall_thickness_mm: float = 1.2
    default_clearance_mm: float = 0.3
    build_volume_mm: list[float] = Field(default_factory=lambda: [256.0, 256.0, 256.0], min_length=3, max_length=3)
    nozzle_diameter_mm: float = 0.4


class SetupPreferencesRequest(BaseModel):
    default_spec_builder_mode: SpecBuilderMode = "rule_based"
    default_review_mode: ReviewMode = "rule_based"
    default_auto_review: bool = True
    default_auto_readiness_check: bool = True
    default_auto_compare: bool = True
    default_project_export_include_sources: bool = True


class SetupSampleRunRequest(BaseModel):
    create_project: bool = True
    sample_type: str = "electronics_enclosure"


class SetupResetRequest(BaseModel):
    reset_app_settings: bool = False
