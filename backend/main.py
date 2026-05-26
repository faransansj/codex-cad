import json
import mimetypes
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from project_manager import ProjectError, ProjectManager
from qa_runner import QARunner
from manufacturing_readiness import ManufacturingReadinessChecker, read_readiness_report
from readiness_resolver import (
    ReadinessResolverError,
    apply_readiness_fixes,
    generate_readiness_fix_suggestions,
    read_applied_readiness_fixes,
    read_readiness_fix_suggestions,
    write_applied_readiness_fixes,
)

from reference_analyzer import analyze_references as run_reference_analysis
from reference_analyzer import read_analysis as read_reference_analysis
from reference_manager import (
    MAX_REFERENCE_FILE_SIZE_BYTES,
    MAX_REFERENCES_PER_RUN,
    ReferenceValidationError,
    parse_reference_metadata,
    read_references,
    resolve_reference_file,
)


from renderer import RENDER_FILENAMES
from reviser import plan_revision, read_revision_plan
from reviewer import generate_review, read_review
from run_annotations import read_annotations, write_annotations
from run_comparator import RunComparator, list_comparison_reports, read_comparison_report
from spec_editor import DesignSpecEditor, SpecEditorError, write_manual_override_plan
from spec_builder import SpecBuilderError, preview_design_spec
from spec_suggester import (
    SpecSuggestionError,
    apply_spec_suggestions,
    generate_spec_suggestions,
    read_spec_suggestions,
    write_applied_spec_suggestions,
)
from setup_manager import SetupManager
from template_library import TemplateLibrary, TemplateLibraryError

from cad_runner import (
    EXPORT_FILENAMES,
    create_run,
    create_run_from_spec,
    get_run_dir,
    list_runs,
    load_config,
    read_run,
    save_config,
)
from dimension_confirmation import DimensionConfirmationError, DimensionConfirmationManager
from environment_doctor import EnvironmentDoctor
from schemas import (
    AnalyzeReferencesRequest,
    ApplySpecEditsRequest,
    ApplySpecSuggestionsRequest,
    ApplyReadinessFixesRequest,
    CompareRunsRequest,
    ConfirmDimensionsRequest,
    CreateRunFromConfirmedDimensionsRequest,
    CreateProjectRequest,
    DoctorRequest,
    ExportProjectRequest,
    GenerateRequest,
    GenerateResponse,
    ManufacturingConfig,
    ReviseRequest,
    ReviseResponse,
    ReviewRequest,
    RunAnnotationsPatch,
    RunSummary,
    ProjectRunsRequest,
    QARunRequest,
    ProjectReadinessRequest,
    ResolveReadinessRequest,
    RunReadinessRequest,
    SelectProjectRunRequest,
    SetupManufacturingProfileRequest,
    SetupPreferencesRequest,
    SetupResetRequest,
    SetupSampleRunRequest,
    SetupUpdateRequest,
    SpecPreviewRequest,
    SuggestSpecUpdatesRequest,
    TemplateCreateRequest,
    TemplateGenerateRequest,
    TemplatePatchRequest,
    TemplatePreviewRequest,
    UpdateProjectRequest,
    ValidateSpecEditsRequest,
)


app = FastAPI(title="CAD Web Harness", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
QA_REPORT_PATH = PROJECT_ROOT / "cad_harness" / "qa_report.json"


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/doctor")
def get_doctor(save: bool = False, include_frontend: bool = True, include_optional: bool = True) -> dict:
    return EnvironmentDoctor().run_all_checks(
        save=save,
        include_frontend=include_frontend,
        include_optional=include_optional,
    )


@app.post("/api/doctor")
def post_doctor(request: DoctorRequest) -> dict:
    return EnvironmentDoctor().run_all_checks(
        save=request.save,
        include_frontend=request.include_frontend,
        include_optional=request.include_optional,
    )


@app.get("/api/doctor/report")
def get_doctor_report() -> dict:
    doctor = EnvironmentDoctor()
    if not doctor.report_path.exists():
        raise HTTPException(status_code=404, detail="Doctor report not found.")
    return doctor.read_saved_report()


@app.get("/api/qa/report")
def get_qa_report() -> dict:
    if not QA_REPORT_PATH.exists():
        raise HTTPException(status_code=404, detail="QA report not found.")
    return json.loads(QA_REPORT_PATH.read_text(encoding="utf-8"))


@app.post("/api/qa/run")
def post_qa_run(request: QARunRequest) -> dict:
    return QARunner().run_all(
        strict=request.strict,
        skip_cad=request.skip_cad,
        skip_frontend=request.skip_frontend,
        keep_test_runs=request.keep_test_runs,
    )


@app.get("/api/setup/status")
def get_setup_status() -> dict:
    return SetupManager().read_status()


@app.post("/api/setup/update")
def post_setup_update(request: SetupUpdateRequest) -> dict:
    try:
        return SetupManager().update_status(request.model_dump(exclude_unset=True, exclude_none=True))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/setup/run-doctor")
def post_setup_run_doctor() -> dict:
    return SetupManager().run_doctor()


@app.post("/api/setup/save-manufacturing-profile")
def post_setup_save_manufacturing_profile(request: SetupManufacturingProfileRequest) -> dict:
    try:
        return SetupManager().save_manufacturing_profile(request.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/setup/save-preferences")
def post_setup_save_preferences(request: SetupPreferencesRequest) -> dict:
    try:
        return SetupManager().save_preferences(request.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/setup/create-sample-run")
def post_setup_create_sample_run(request: SetupSampleRunRequest) -> dict:
    try:
        result = SetupManager().create_sample_run(request.create_project, request.sample_type)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return result


@app.post("/api/setup/complete")
def post_setup_complete() -> dict:
    return SetupManager().complete_setup()


@app.post("/api/setup/reset")
def post_setup_reset(request: SetupResetRequest | None = None) -> dict:
    payload = request or SetupResetRequest()
    return SetupManager().reset_setup(reset_app_settings=payload.reset_app_settings)


@app.post("/api/config", response_model=ManufacturingConfig)
def post_config(config: ManufacturingConfig) -> ManufacturingConfig:
    return save_config(config)


@app.get("/api/config", response_model=ManufacturingConfig)
def get_config() -> ManufacturingConfig:
    return load_config()


@app.post("/api/spec/preview")
def post_spec_preview(request: SpecPreviewRequest) -> dict:
    config = request.manufacturing_config or load_config()
    return preview_design_spec(
        request.prompt,
        config,
        request.part_type_hint,
        mode=request.spec_builder_mode,
    )


@app.get("/api/templates")
def get_templates(q: str | None = None, category: str | None = None, source: str | None = None, tag: str | None = None) -> list[dict]:
    return TemplateLibrary().list_templates({"q": q, "category": category, "source": source, "tag": tag})


@app.post("/api/templates")
def post_template(request: TemplateCreateRequest) -> dict:
    try:
        return TemplateLibrary().create_template(request.model_dump(exclude_none=True))
    except TemplateLibraryError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/templates/{template_id}")
def get_template(template_id: str) -> dict:
    try:
        return TemplateLibrary().get_template(template_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Template not found.") from exc


@app.patch("/api/templates/{template_id}")
def patch_template(template_id: str, request: TemplatePatchRequest) -> dict:
    try:
        return TemplateLibrary().update_template(template_id, request.model_dump(exclude_unset=True, exclude_none=True))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Template not found.") from exc
    except TemplateLibraryError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.delete("/api/templates/{template_id}")
def delete_template(template_id: str) -> dict:
    try:
        return TemplateLibrary().delete_template(template_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Template not found.") from exc
    except TemplateLibraryError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/templates/{template_id}/duplicate")
def duplicate_template(template_id: str) -> dict:
    try:
        return TemplateLibrary().duplicate_template(template_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Template not found.") from exc
    except TemplateLibraryError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/templates/{template_id}/preview")
def preview_template(template_id: str, request: TemplatePreviewRequest) -> dict:
    try:
        return TemplateLibrary().instantiate(template_id, request.values)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Template not found.") from exc
    except TemplateLibraryError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/templates/{template_id}/generate")
def generate_template(template_id: str, request: TemplateGenerateRequest) -> dict:
    try:
        return TemplateLibrary().generate_from_template(
            template_id,
            request.values,
            project_id=request.project_id,
            auto_review=request.auto_review,
            review_mode=request.review_mode,
            auto_readiness_check=request.auto_readiness_check,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Template not found.") from exc
    except (TemplateLibraryError, SpecBuilderError, RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/generate", response_model=GenerateResponse)
def post_generate(request: GenerateRequest) -> GenerateResponse:
    try:
        result = create_run(
            request.prompt,
            request.manufacturing_config,
            request.part_type_hint,
            request.auto_review,
            request.review_mode,
            spec_builder_mode=request.spec_builder_mode,
        )
    except (SpecBuilderError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    report = result["validation_report"]
    return GenerateResponse(
        run_id=result["run_id"],
        status=report["status"],
        validation_report=report,
        review_report=result.get("review_report"),
    )


@app.post("/api/generate-with-references", response_model=GenerateResponse)
async def post_generate_with_references(
    prompt: str = Form(...),
    manufacturing_config: str | None = Form(None),
    part_type_hint: str | None = Form(None),
    auto_review: bool = Form(False),
    review_mode: str = Form("rule_based"),
    reference_metadata: str | None = Form(None),
    analyze_references: bool = Form(False),
    reference_analysis_mode: str = Form("rule_based"),
    spec_builder_mode: str = Form("rule_based"),
    references: list[UploadFile] = File(default_factory=list),
) -> GenerateResponse:
    if review_mode not in {"rule_based", "llm"}:
        raise HTTPException(status_code=400, detail="Invalid review_mode.")
    if reference_analysis_mode not in {"rule_based", "llm_vision"}:
        raise HTTPException(status_code=400, detail="Invalid reference_analysis_mode.")
    if not prompt.strip():
        raise HTTPException(status_code=400, detail="prompt is required.")

    config_obj: ManufacturingConfig | None = None
    if manufacturing_config:
        try:
            config_obj = ManufacturingConfig.model_validate_json(manufacturing_config)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid manufacturing_config: {exc}") from exc

    try:
        metadata_entries = parse_reference_metadata(reference_metadata)
    except ReferenceValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    file_payloads: list[tuple[str, bytes]] = []
    if references:
        if len(references) > MAX_REFERENCES_PER_RUN:
            raise HTTPException(
                status_code=400,
                detail=f"Too many reference uploads (max {MAX_REFERENCES_PER_RUN}).",
            )
        for upload in references:
            data = await upload.read()
            if len(data) > MAX_REFERENCE_FILE_SIZE_BYTES:
                raise HTTPException(
                    status_code=400,
                    detail=f"Reference '{upload.filename}' exceeds max size of {MAX_REFERENCE_FILE_SIZE_BYTES} bytes.",
                )
            file_payloads.append((upload.filename or "", data))

    normalized_hint = part_type_hint if part_type_hint not in {"", "auto"} else None
    try:
        result = create_run(
            prompt,
            config_obj,
            normalized_hint,
            auto_review,
            review_mode,
            references=metadata_entries if metadata_entries else None,
            reference_files=file_payloads if file_payloads else None,
            spec_builder_mode=spec_builder_mode,
        )
    except (ReferenceValidationError, SpecBuilderError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if analyze_references and file_payloads:
        new_run_dir = get_run_dir(result["run_id"])
        run_reference_analysis(
            result["run_id"],
            new_run_dir,
            mode=reference_analysis_mode,
            apply_hints=True,
        )
        if auto_review:
            generate_review(result["run_id"], new_run_dir, mode=review_mode)
            result["review_report"] = read_review(new_run_dir)

    report = result["validation_report"]
    return GenerateResponse(
        run_id=result["run_id"],
        status=report["status"],
        validation_report=report,
        review_report=result.get("review_report"),
    )


@app.get("/api/runs", response_model=list[RunSummary])
def get_runs(
    q: str | None = None,
    tag: str | None = None,
    part_type: str | None = None,
    template: str | None = None,
    validation_status: str | None = None,
    review_status: str | None = None,
    readiness_status: str | None = None,
    creation_mode: str | None = None,
    project_id: str | None = None,
    favorite: bool | None = None,
    archived: bool | None = None,
    candidate_status: str | None = None,
) -> list[dict]:
    return list_runs(
        {
            "q": q,
            "tag": tag,
            "part_type": part_type,
            "template": template,
            "validation_status": validation_status,
            "review_status": review_status,
            "readiness_status": readiness_status,
            "creation_mode": creation_mode,
            "project_id": project_id,
            "favorite": favorite,
            "archived": archived,
            "candidate_status": candidate_status,
        }
    )


@app.get("/api/runs/tags")
def get_run_tags() -> dict:
    counts: dict[str, int] = {}
    for run in list_runs({"archived": True}):
        for tag in run.get("tags", []):
            counts[tag] = counts.get(tag, 0) + 1
    return {"tags": [{"tag": tag, "count": count} for tag, count in sorted(counts.items())]}


@app.get("/api/runs/{run_id}")
def get_run(run_id: str) -> dict:
    try:
        return read_run(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Run not found.") from exc


@app.get("/api/runs/{run_id}/annotations")
def get_run_annotations(run_id: str) -> dict:
    try:
        run_dir = get_run_dir(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not run_dir.exists():
        raise HTTPException(status_code=404, detail="Run not found.")
    return read_annotations(run_dir, run_id)


@app.patch("/api/runs/{run_id}/annotations")
def patch_run_annotations(run_id: str, request: RunAnnotationsPatch) -> dict:
    try:
        run_dir = get_run_dir(run_id)
        if not run_dir.exists():
            raise FileNotFoundError(run_id)
        return write_annotations(run_dir, request.model_dump(exclude_unset=True), run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Run not found.") from exc


@app.post("/api/runs/{run_id}/archive")
def archive_run(run_id: str) -> dict:
    try:
        run_dir = get_run_dir(run_id)
        if not run_dir.exists():
            raise FileNotFoundError(run_id)
        return write_annotations(run_dir, {"archived": True}, run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Run not found.") from exc


@app.post("/api/runs/{run_id}/unarchive")
def unarchive_run(run_id: str) -> dict:
    try:
        run_dir = get_run_dir(run_id)
        if not run_dir.exists():
            raise FileNotFoundError(run_id)
        return write_annotations(run_dir, {"archived": False}, run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Run not found.") from exc


@app.get("/api/runs/{run_id}/validation")
def get_validation(run_id: str) -> dict:
    try:
        run = read_run(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Run not found.") from exc
    return run.get("validation_report") or {}


@app.get("/api/runs/{run_id}/editable-spec-schema")
def get_editable_spec_schema(run_id: str) -> dict:
    try:
        run_dir = get_run_dir(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not run_dir.exists():
        raise HTTPException(status_code=404, detail="Run not found.")
    return DesignSpecEditor(run_id, run_dir).editable_schema()


@app.post("/api/runs/{run_id}/validate-spec-edits")
def post_validate_spec_edits(run_id: str, request: ValidateSpecEditsRequest) -> dict:
    try:
        run_dir = get_run_dir(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not run_dir.exists():
        raise HTTPException(status_code=404, detail="Run not found.")
    return DesignSpecEditor(run_id, run_dir).validate_edits([item.model_dump() for item in request.edits])


@app.post("/api/runs/{run_id}/apply-spec-edits")
def post_apply_spec_edits(run_id: str, request: ApplySpecEditsRequest) -> dict:
    try:
        source_run_dir = get_run_dir(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not source_run_dir.exists():
        raise HTTPException(status_code=404, detail="Run not found.")

    if request.project_id:
        try:
            project = ProjectManager().read_project(request.project_id, include_runs=False)
            if run_id not in project.get("run_ids", []):
                raise HTTPException(status_code=400, detail="Run does not belong to the provided project.")
        except ProjectError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Project not found.") from exc

    editor = DesignSpecEditor(run_id, source_run_dir)
    edits = [item.model_dump() for item in request.edits]
    validation = editor.validate_edits(edits)
    if validation.get("status") != "valid":
        raise HTTPException(status_code=400, detail=validation)
    try:
        updated_spec, validation = editor.apply_edits_to_copy(edits)
    except SpecEditorError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    source_run = read_run(run_id)
    metadata = {
        "creation_mode": "manual_spec_edit",
        "created_from": run_id,
        "manual_override_from": run_id,
    }
    if source_run.get("has_references"):
        metadata["references_copied_from"] = run_id
    if source_run.get("has_reference_analysis"):
        metadata["reference_analysis_copied_from"] = run_id
    if source_run.get("has_confirmed_dimensions"):
        metadata["confirmed_dimensions_copied_from"] = run_id
    if source_run.get("has_spec_suggestions"):
        metadata["spec_suggestions_copied_from"] = run_id
    result = create_run_from_spec(
        updated_spec,
        source_run["manufacturing_config"],
        source_run.get("prompt") or "",
        metadata=metadata,
        auto_review=request.auto_review,
        review_mode=request.review_mode,
        copy_assets_from_run_dir=source_run_dir,
    )
    new_run_id = result["run_id"]
    new_run_dir = get_run_dir(new_run_id)
    if request.project_id and request.add_to_project:
        ProjectManager().add_runs(request.project_id, [new_run_id])

    comparison_created = False
    if request.auto_compare:
        comparator = RunComparator(run_id, source_run_dir, new_run_id, new_run_dir)
        comparison = comparator.compare()
        comparator.save_to_target(comparison)
        comparison_created = True

    readiness = None
    if request.auto_readiness_check:
        project_dir = ProjectManager()._project_dir(request.project_id) if request.project_id else None
        project = ProjectManager().read_project(request.project_id, include_runs=False) if request.project_id else None
        readiness = ManufacturingReadinessChecker(
            new_run_id,
            new_run_dir,
            project_id=request.project_id,
            project_dir=project_dir,
            project=project,
        ).run(save=True)
    review = read_review(new_run_dir)
    post_apply = {
        "review_status": review.get("status") if review else None,
        "readiness_status": readiness.get("status") if readiness else None,
        "readiness_score": readiness.get("score") if readiness else None,
        "comparison_created": comparison_created,
        "recommendation": "New manually edited run created. Review before selecting as final.",
    }
    write_manual_override_plan(
        new_run_dir,
        run_id,
        new_run_id,
        request.project_id,
        request.note,
        validation,
        post_apply,
    )
    return {
        "source_run_id": run_id,
        "new_run_id": new_run_id,
        "project_id": request.project_id,
        "validation": validation,
        "post_apply": post_apply,
        "run": read_run(new_run_id),
    }


@app.post("/api/runs/{run_id}/readiness-check")
def post_run_readiness_check(run_id: str, request: RunReadinessRequest | None = None) -> dict:
    payload = request or RunReadinessRequest()
    try:
        run_dir = get_run_dir(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not run_dir.exists():
        raise HTTPException(status_code=404, detail="Run not found.")

    project_id = payload.project_id
    project = None
    project_dir = None
    if project_id:
        manager = ProjectManager()
        try:
            project = manager.read_project(project_id, include_runs=False)
            if run_id not in project.get("run_ids", []):
                raise HTTPException(status_code=400, detail="Run does not belong to the provided project.")
            project_dir = manager._project_dir(project_id)
        except ProjectError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Project not found.") from exc

    checker = ManufacturingReadinessChecker(run_id, run_dir, project_id=project_id, project_dir=project_dir, project=project)
    return checker.run(save=payload.save)


@app.get("/api/runs/{run_id}/readiness-check")
def get_run_readiness_check(run_id: str) -> dict:
    try:
        run_dir = get_run_dir(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not run_dir.exists():
        raise HTTPException(status_code=404, detail="Run not found.")
    report = read_readiness_report(run_dir)
    if not report:
        raise HTTPException(status_code=404, detail="Manufacturing readiness report not found.")
    return report


@app.post("/api/runs/{run_id}/resolve-readiness")
def post_resolve_readiness(run_id: str, request: ResolveReadinessRequest | None = None) -> dict:
    payload = request or ResolveReadinessRequest()
    try:
        run_dir = get_run_dir(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not run_dir.exists():
        raise HTTPException(status_code=404, detail="Run not found.")

    project = None
    project_dir = None
    if payload.project_id:
        manager = ProjectManager()
        try:
            project = manager.read_project(payload.project_id, include_runs=False)
            if run_id not in project.get("run_ids", []):
                raise HTTPException(status_code=400, detail="Run does not belong to the provided project.")
            project_dir = manager._project_dir(payload.project_id)
        except ProjectError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Project not found.") from exc

    if not read_readiness_report(run_dir):
        ManufacturingReadinessChecker(
            run_id,
            run_dir,
            project_id=payload.project_id,
            project_dir=project_dir,
            project=project,
        ).run(save=True)
    return generate_readiness_fix_suggestions(run_id, run_dir, project_id=payload.project_id, mode=payload.mode)


@app.get("/api/runs/{run_id}/readiness-fix-suggestions")
def get_readiness_fix_suggestions(run_id: str) -> dict:
    try:
        run_dir = get_run_dir(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not run_dir.exists():
        raise HTTPException(status_code=404, detail="Run not found.")
    suggestions = read_readiness_fix_suggestions(run_dir)
    if not suggestions:
        raise HTTPException(status_code=404, detail="Readiness fix suggestions not found.")
    return suggestions


@app.post("/api/runs/{run_id}/apply-readiness-fixes")
def post_apply_readiness_fixes(run_id: str, request: ApplyReadinessFixesRequest) -> dict:
    try:
        source_run_dir = get_run_dir(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not source_run_dir.exists():
        raise HTTPException(status_code=404, detail="Run not found.")

    source_run = read_run(run_id)
    suggestions = read_readiness_fix_suggestions(source_run_dir)
    if not suggestions:
        raise HTTPException(status_code=404, detail="Readiness fix suggestions not found.")

    if request.project_id:
        try:
            project = ProjectManager().read_project(request.project_id, include_runs=False)
            if run_id not in project.get("run_ids", []):
                raise HTTPException(status_code=400, detail="Run does not belong to the provided project.")
        except ProjectError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Project not found.") from exc

    try:
        updated_spec, application_report = apply_readiness_fixes(
            source_run.get("design_spec") or {},
            suggestions,
            request.accepted_fix_ids,
            {"project_id": request.project_id},
        )
    except ReadinessResolverError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    action_results = _execute_readiness_action_requests(run_id, source_run_dir, application_report)
    application_report["action_results"] = action_results
    new_run_id = None
    new_run = None
    post_apply: dict = {
        "review_status": None,
        "readiness_status": None,
        "readiness_score": None,
        "comparison_created": False,
        "recommendation": "No new run was created.",
    }

    if application_report.get("applied_design_fixes"):
        metadata = {
            "creation_mode": "readiness_fix_application",
            "created_from": run_id,
            "applied_readiness_fixes_from": run_id,
        }
        if source_run.get("has_references"):
            metadata["references_copied_from"] = run_id
        if source_run.get("has_reference_analysis"):
            metadata["reference_analysis_copied_from"] = run_id
        if source_run.get("has_confirmed_dimensions"):
            metadata["confirmed_dimensions_copied_from"] = run_id
        if source_run.get("has_spec_suggestions"):
            metadata["spec_suggestions_copied_from"] = run_id
        result = create_run_from_spec(
            updated_spec,
            source_run["manufacturing_config"],
            source_run.get("prompt") or "",
            metadata=metadata,
            auto_review=request.auto_review,
            review_mode=request.review_mode,
            copy_assets_from_run_dir=source_run_dir,
        )
        new_run_id = result["run_id"]
        new_run_dir = get_run_dir(new_run_id)
        if request.project_id:
            ProjectManager().add_runs(request.project_id, [new_run_id])
        comparison_created = False
        if request.auto_compare:
            comparison = RunComparator(run_id, source_run_dir, new_run_id, new_run_dir).compare()
            RunComparator(run_id, source_run_dir, new_run_id, new_run_dir).save_to_target(comparison)
            comparison_created = True
        readiness = None
        if request.auto_readiness_check:
            project_dir = ProjectManager()._project_dir(request.project_id) if request.project_id else None
            project = ProjectManager().read_project(request.project_id, include_runs=False) if request.project_id else None
            readiness = ManufacturingReadinessChecker(
                new_run_id,
                new_run_dir,
                project_id=request.project_id,
                project_dir=project_dir,
                project=project,
            ).run(save=True)
        review = read_review(new_run_dir)
        post_apply = {
            "review_status": review.get("status") if review else None,
            "readiness_status": readiness.get("status") if readiness else None,
            "readiness_score": readiness.get("score") if readiness else None,
            "comparison_created": comparison_created,
            "recommendation": "New run created. Review before selecting as final.",
        }
        write_applied_readiness_fixes(
            new_run_dir,
            run_id,
            new_run_id,
            request.project_id,
            request.accepted_fix_ids,
            application_report,
            suggestions,
            post_apply,
        )
        new_run = read_run(new_run_id)
    else:
        write_applied_readiness_fixes(
            source_run_dir,
            run_id,
            None,
            request.project_id,
            request.accepted_fix_ids,
            application_report,
            suggestions,
            post_apply,
        )

    return {
        "source_run_id": run_id,
        "new_run_id": new_run_id,
        "project_id": request.project_id,
        "application_report": application_report,
        "post_apply": post_apply,
        "run": new_run,
    }


@app.get("/api/runs/{run_id}/applied-readiness-fixes")
def get_applied_readiness_fixes(run_id: str) -> dict:
    try:
        run_dir = get_run_dir(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not run_dir.exists():
        raise HTTPException(status_code=404, detail="Run not found.")
    report = read_applied_readiness_fixes(run_dir)
    if not report:
        raise HTTPException(status_code=404, detail="Applied readiness fixes not found.")
    return report


def _execute_readiness_action_requests(run_id: str, run_dir, application_report: dict) -> list[dict]:
    results: list[dict] = []
    for action in application_report.get("action_requests", []):
        operation = action.get("operation")
        payload = action.get("payload") or {}
        try:
            if operation == "generate_comparison":
                source_run_id = payload.get("source_run_id")
                target_run_id = payload.get("target_run_id")
                if not source_run_id or not target_run_id:
                    raise ValueError("source_run_id and target_run_id are required.")
                source_dir = get_run_dir(source_run_id)
                target_dir = get_run_dir(target_run_id)
                if not source_dir.exists() or not target_dir.exists():
                    raise FileNotFoundError("Source or target run not found.")
                comparator = RunComparator(source_run_id, source_dir, target_run_id, target_dir)
                report = comparator.compare()
                comparator.save_to_target(report)
                results.append({"id": action.get("id"), "operation": operation, "status": "complete", "report": report})
            elif operation == "run_reference_analysis":
                report = run_reference_analysis(
                    run_id,
                    run_dir,
                    mode=payload.get("mode", "rule_based"),
                    apply_hints=payload.get("apply_hints", True),
                )
                results.append({"id": action.get("id"), "operation": operation, "status": "complete", "report": report})
            elif operation == "generate_spec_suggestions":
                report = generate_spec_suggestions(run_id, run_dir, mode=payload.get("mode", "rule_based"))
                results.append({"id": action.get("id"), "operation": operation, "status": "complete", "report": report})
            elif operation == "apply_existing_spec_suggestions":
                results.append(
                    {
                        "id": action.get("id"),
                        "operation": operation,
                        "status": "needs_user_input",
                        "message": "Apply these through the spec suggestions workflow.",
                        "payload": payload,
                    }
                )
            elif operation == "no_action":
                results.append({"id": action.get("id"), "operation": operation, "status": "skipped", "payload": payload})
            else:
                results.append({"id": action.get("id"), "operation": operation, "status": "unsupported", "payload": payload})
        except Exception as exc:
            results.append({"id": action.get("id"), "operation": operation, "status": "failed", "error": str(exc)})
    return results


@app.post("/api/projects")
def post_project(request: CreateProjectRequest) -> dict:
    try:
        return ProjectManager().create_project(request.name, request.description, request.run_ids, request.tags)
    except ProjectError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/projects")
def get_projects() -> list[dict]:
    return ProjectManager().list_projects()


@app.get("/api/projects/{project_id}")
def get_project(project_id: str) -> dict:
    try:
        return ProjectManager().read_project(project_id)
    except ProjectError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Project not found.") from exc


@app.patch("/api/projects/{project_id}")
def patch_project(project_id: str, request: UpdateProjectRequest) -> dict:
    try:
        return ProjectManager().update_project(project_id, request.model_dump(exclude_unset=True))
    except ProjectError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Project not found.") from exc


@app.post("/api/projects/{project_id}/runs")
def post_project_runs(project_id: str, request: ProjectRunsRequest) -> dict:
    try:
        return ProjectManager().add_runs(project_id, request.run_ids)
    except ProjectError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Project not found.") from exc


@app.delete("/api/projects/{project_id}/runs/{run_id}")
def delete_project_run(project_id: str, run_id: str) -> dict:
    try:
        return ProjectManager().remove_run(project_id, run_id)
    except ProjectError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Project not found.") from exc


@app.get("/api/projects/{project_id}/lineage")
def get_project_lineage(project_id: str) -> dict:
    try:
        return ProjectManager().lineage(project_id)
    except ProjectError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Project not found.") from exc


@app.post("/api/projects/{project_id}/select-run")
def post_project_select_run(project_id: str, request: SelectProjectRunRequest) -> dict:
    try:
        return ProjectManager().set_selected_run(project_id, request.run_id, request.reason)
    except ProjectError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Project not found.") from exc


@app.post("/api/projects/{project_id}/export")
def post_project_export(project_id: str, request: ExportProjectRequest) -> dict:
    try:
        return ProjectManager().create_export(project_id, request.model_dump())
    except ProjectError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Project not found.") from exc


@app.post("/api/projects/{project_id}/readiness-check")
def post_project_readiness_check(project_id: str, request: ProjectReadinessRequest | None = None) -> dict:
    payload = request or ProjectReadinessRequest()
    try:
        return ProjectManager().readiness_check(project_id, payload.run_id, save=True)
    except ProjectError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Project not found.") from exc


@app.get("/api/projects/{project_id}/readiness-check")
def get_project_readiness_check(project_id: str) -> dict:
    try:
        manager = ProjectManager()
        project = manager.read_project(project_id, include_runs=False)
        run_id = project.get("selected_run_id")
        if not run_id:
            raise HTTPException(status_code=400, detail="Project has no selected_run_id.")
        report = read_readiness_report(get_run_dir(run_id))
    except ProjectError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Project not found.") from exc
    if not report:
        raise HTTPException(status_code=404, detail="Manufacturing readiness report not found.")
    return report


@app.get("/api/projects/{project_id}/exports")
def get_project_exports(project_id: str) -> list[dict]:
    try:
        return ProjectManager().list_exports(project_id)
    except ProjectError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/projects/{project_id}/exports/{export_id}")
def get_project_export(project_id: str, export_id: str) -> dict:
    try:
        return ProjectManager().read_export(project_id, export_id)
    except ProjectError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/projects/{project_id}/exports/{export_id}/download")
def get_project_export_download(project_id: str, export_id: str) -> FileResponse:
    try:
        path = ProjectManager().export_zip_path(project_id, export_id)
    except ProjectError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return FileResponse(path, media_type="application/zip", filename=path.name)


@app.post("/api/runs/compare")
def post_compare_runs(request: CompareRunsRequest) -> dict:
    try:
        source_run_dir = get_run_dir(request.source_run_id)
        target_run_dir = get_run_dir(request.target_run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not source_run_dir.exists() or not target_run_dir.exists():
        raise HTTPException(status_code=404, detail="Source or target run not found.")
    comparator = RunComparator(request.source_run_id, source_run_dir, request.target_run_id, target_run_dir)
    report = comparator.compare()
    if request.save_to_target:
        comparator.save_to_target(report)
    return report


@app.get("/api/runs/{source_run_id}/compare/{target_run_id}")
def get_compare_runs(source_run_id: str, target_run_id: str) -> dict:
    try:
        source_run_dir = get_run_dir(source_run_id)
        target_run_dir = get_run_dir(target_run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not source_run_dir.exists() or not target_run_dir.exists():
        raise HTTPException(status_code=404, detail="Source or target run not found.")
    return RunComparator(source_run_id, source_run_dir, target_run_id, target_run_dir).compare()


@app.post("/api/runs/{run_id}/review")
def post_review(run_id: str, request: ReviewRequest | None = None) -> dict:
    try:
        run_dir = get_run_dir(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not run_dir.exists():
        raise HTTPException(status_code=404, detail="Run not found.")
    mode = request.mode if request else "rule_based"
    include_images = request.include_images if request else False
    return generate_review(run_id, run_dir, mode=mode, include_images=include_images)


@app.get("/api/runs/{run_id}/review")
def get_review(run_id: str) -> dict:
    try:
        run_dir = get_run_dir(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not run_dir.exists():
        raise HTTPException(status_code=404, detail="Run not found.")
    review = read_review(run_dir)
    if not review:
        raise HTTPException(status_code=404, detail="Review report not found.")
    return review


@app.get("/api/runs/{run_id}/comparisons")
def get_comparisons(run_id: str) -> dict:
    try:
        run_dir = get_run_dir(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not run_dir.exists():
        raise HTTPException(status_code=404, detail="Run not found.")
    return {"run_id": run_id, "comparisons": list_comparison_reports(run_dir)}


@app.get("/api/runs/{run_id}/comparisons/{comparison_filename}")
def get_comparison(run_id: str, comparison_filename: str) -> dict:
    try:
        run_dir = get_run_dir(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not run_dir.exists():
        raise HTTPException(status_code=404, detail="Run not found.")
    report = read_comparison_report(run_dir, comparison_filename)
    if not report:
        raise HTTPException(status_code=404, detail="Comparison report not found.")
    return report


@app.post("/api/runs/{run_id}/revise", response_model=ReviseResponse)
def post_revise(run_id: str, request: ReviseRequest) -> ReviseResponse:
    try:
        source_run_dir = get_run_dir(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not source_run_dir.exists():
        raise HTTPException(status_code=404, detail="Run not found.")

    try:
        revision_plan, revised_spec = plan_revision(
            run_id,
            source_run_dir,
            mode=request.mode,
            user_instruction=request.user_instruction,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if request.mode == "llm":
        raise HTTPException(status_code=400, detail="LLM revision planning is not enabled yet.")

    try:
        source_run = read_run(run_id)
        existing_references = read_references(source_run_dir)
        revision_metadata: dict = {
            "created_from": run_id,
            "creation_mode": "revision",
            "revision_plan_path": "revision_plan.json",
        }
        if existing_references:
            revision_metadata["copied_from_run"] = run_id
            revision_metadata["references_copied_from"] = run_id
        if (source_run_dir / "reference_analysis.json").exists():
            revision_metadata["reference_analysis_copied_from"] = run_id
        if (source_run_dir / "confirmed_dimensions.json").exists():
            revision_metadata["confirmed_dimensions_copied_from"] = run_id
        if (source_run_dir / "spec_suggestions.json").exists():
            revision_metadata["spec_suggestions_copied_from"] = run_id
        if (source_run_dir / "applied_spec_suggestions.json").exists():
            revision_metadata["applied_spec_suggestions_copied_from"] = run_id
        result = create_run_from_spec(
            revised_spec,
            source_run["manufacturing_config"],
            source_run.get("prompt") or "",
            metadata=revision_metadata,
            auto_review=request.auto_review,
            review_mode=request.review_mode,
            copy_assets_from_run_dir=source_run_dir,
        )
        new_run_id = result["run_id"]
        new_run_dir = get_run_dir(new_run_id)
        revision_plan["status"] = "applied"
        (new_run_dir / "revision_plan.json").write_text(json.dumps(revision_plan, indent=2), encoding="utf-8")
        new_run = read_run(new_run_id)
    except Exception as exc:
        revision_plan["status"] = "failed"
        revision_plan.setdefault("errors", []).append(str(exc))
        raise HTTPException(status_code=500, detail=revision_plan) from exc

    return ReviseResponse(
        new_run_id=new_run_id,
        source_run_id=run_id,
        revision_plan=revision_plan,
        run=new_run,
    )


@app.get("/api/runs/{run_id}/revision")
def get_revision(run_id: str) -> dict:
    try:
        run_dir = get_run_dir(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not run_dir.exists():
        raise HTTPException(status_code=404, detail="Run not found.")
    plan = read_revision_plan(run_dir)
    if not plan:
        raise HTTPException(status_code=404, detail="Revision plan not found.")
    return plan


@app.get("/api/runs/{run_id}/dimension-uncertainties")
def get_dimension_uncertainties(run_id: str) -> dict:
    try:
        run_dir = get_run_dir(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not run_dir.exists():
        raise HTTPException(status_code=404, detail="Run not found.")
    return DimensionConfirmationManager(run_id, run_dir).extract_uncertainties()


@app.get("/api/runs/{run_id}/confirmed-dimensions")
def get_confirmed_dimensions(run_id: str) -> dict:
    try:
        run_dir = get_run_dir(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not run_dir.exists():
        raise HTTPException(status_code=404, detail="Run not found.")
    confirmed = DimensionConfirmationManager(run_id, run_dir).read_confirmed_dimensions()
    if not confirmed:
        raise HTTPException(status_code=404, detail="Confirmed dimensions not found.")
    return confirmed


@app.post("/api/runs/{run_id}/confirm-dimensions")
def post_confirm_dimensions(run_id: str, request: ConfirmDimensionsRequest) -> dict:
    try:
        run_dir = get_run_dir(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not run_dir.exists():
        raise HTTPException(status_code=404, detail="Run not found.")

    manager = DimensionConfirmationManager(run_id, run_dir)
    try:
        report, updated_spec = manager.confirm_dimensions(
            [item.model_dump() for item in request.dimensions],
            apply_to_current_design_spec=request.apply_to_current_design_spec,
        )
    except DimensionConfirmationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "run_id": run_id,
        "confirmed_dimensions": report,
        "design_spec": updated_spec or read_run(run_id).get("design_spec"),
    }


@app.post("/api/runs/{run_id}/create-run-from-confirmed-dimensions")
def post_create_run_from_confirmed_dimensions(
    run_id: str,
    request: CreateRunFromConfirmedDimensionsRequest,
) -> dict:
    try:
        source_run_dir = get_run_dir(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not source_run_dir.exists():
        raise HTTPException(status_code=404, detail="Run not found.")

    source_run = read_run(run_id)
    manager = DimensionConfirmationManager(run_id, source_run_dir)
    try:
        report, updated_spec = manager.build_confirmed_report(
            [item.model_dump() for item in request.dimensions],
            source_run.get("design_spec") or {},
        )
        manager.write_confirmed_dimensions(report)
    except DimensionConfirmationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    metadata = {
        "created_from": run_id,
        "creation_mode": "dimension_confirmation",
        "confirmed_dimensions_from": run_id,
    }
    if source_run.get("has_references"):
        metadata["references_copied_from"] = run_id
    if source_run.get("has_reference_analysis"):
        metadata["reference_analysis_copied_from"] = run_id
    result = create_run_from_spec(
        updated_spec,
        source_run["manufacturing_config"],
        source_run.get("prompt") or "",
        metadata=metadata,
        auto_review=request.auto_review,
        review_mode=request.review_mode,
        copy_assets_from_run_dir=source_run_dir,
    )
    new_run = read_run(result["run_id"])
    return {
        "new_run_id": result["run_id"],
        "source_run_id": run_id,
        "confirmed_dimensions": report,
        "run": new_run,
    }


@app.post("/api/runs/{run_id}/suggest-spec-updates")
def post_suggest_spec_updates(run_id: str, request: SuggestSpecUpdatesRequest | None = None) -> dict:
    try:
        run_dir = get_run_dir(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not run_dir.exists():
        raise HTTPException(status_code=404, detail="Run not found.")
    payload = request or SuggestSpecUpdatesRequest()
    try:
        return generate_spec_suggestions(run_id, run_dir, mode=payload.mode)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/runs/{run_id}/spec-suggestions")
def get_spec_suggestions(run_id: str) -> dict:
    try:
        run_dir = get_run_dir(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not run_dir.exists():
        raise HTTPException(status_code=404, detail="Run not found.")
    suggestions = read_spec_suggestions(run_dir)
    if not suggestions:
        raise HTTPException(status_code=404, detail="Spec suggestions not found.")
    return suggestions


@app.post("/api/runs/{run_id}/apply-spec-suggestions")
def post_apply_spec_suggestions(run_id: str, request: ApplySpecSuggestionsRequest) -> dict:
    try:
        source_run_dir = get_run_dir(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not source_run_dir.exists():
        raise HTTPException(status_code=404, detail="Run not found.")

    source_run = read_run(run_id)
    suggestions = read_spec_suggestions(source_run_dir)
    if not suggestions:
        raise HTTPException(status_code=404, detail="Spec suggestions not found.")

    try:
        updated_spec, application_report = apply_spec_suggestions(
            source_run.get("design_spec") or {},
            suggestions,
            request.accepted_suggestion_ids,
        )
    except SpecSuggestionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    metadata = {
        "created_from": run_id,
        "creation_mode": "spec_suggestion_application",
        "applied_suggestions_from": run_id,
    }
    if source_run.get("has_references"):
        metadata["references_copied_from"] = run_id
    if source_run.get("has_reference_analysis"):
        metadata["reference_analysis_copied_from"] = run_id
    if source_run.get("has_confirmed_dimensions"):
        metadata["confirmed_dimensions_copied_from"] = run_id
    result = create_run_from_spec(
        updated_spec,
        source_run["manufacturing_config"],
        source_run.get("prompt") or "",
        metadata=metadata,
        auto_review=request.auto_review,
        review_mode=request.review_mode,
        copy_assets_from_run_dir=source_run_dir,
    )
    new_run_id = result["run_id"]
    new_run_dir = get_run_dir(new_run_id)
    write_applied_spec_suggestions(
        new_run_dir,
        run_id,
        new_run_id,
        request.accepted_suggestion_ids,
        application_report,
        suggestions,
    )
    if request.auto_review:
        generate_review(new_run_id, new_run_dir, mode=request.review_mode)
    new_run = read_run(new_run_id)
    return {
        "new_run_id": new_run_id,
        "source_run_id": run_id,
        "application_report": application_report,
        "run": new_run,
    }


def _run_file_response(run_id: str, filename: str, media_type: str) -> FileResponse:
    if filename not in EXPORT_FILENAMES:
        raise HTTPException(status_code=404, detail="File not found.")
    try:
        run_dir = get_run_dir(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    path = (run_dir / "exports" / filename).resolve()
    exports_dir = (run_dir / "exports").resolve()
    if exports_dir not in path.parents or not path.exists():
        raise HTTPException(status_code=404, detail="File not found.")
    return FileResponse(path, media_type=media_type, filename=filename)


@app.get("/api/runs/{run_id}/files/model.stl")
def get_stl(run_id: str) -> FileResponse:
    return _run_file_response(run_id, "model.stl", "model/stl")


@app.get("/api/runs/{run_id}/files/model.step")
def get_step(run_id: str) -> FileResponse:
    return _run_file_response(run_id, "model.step", "application/step")


@app.get("/api/runs/{run_id}/files/{filename}")
def get_export_file(run_id: str, filename: str) -> FileResponse:
    if filename == "model.py":
        return get_model_py(run_id)
    if filename.endswith(".stl"):
        return _run_file_response(run_id, filename, "model/stl")
    if filename.endswith(".step"):
        return _run_file_response(run_id, filename, "application/step")
    raise HTTPException(status_code=404, detail="File not found.")


@app.get("/api/runs/{run_id}/files/model.py")
def get_model_py(run_id: str) -> FileResponse:
    try:
        run_dir = get_run_dir(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    path = (run_dir / "model.py").resolve()
    if run_dir.resolve() not in path.parents or not path.exists():
        raise HTTPException(status_code=404, detail="File not found.")
    return FileResponse(path, media_type="text/plain", filename="model.py")


@app.get("/api/runs/{run_id}/references")
def get_references(run_id: str) -> dict:
    try:
        run_dir = get_run_dir(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not run_dir.exists():
        raise HTTPException(status_code=404, detail="Run not found.")
    references = read_references(run_dir)
    refs_dir = run_dir / "references"
    available: dict[str, bool] = {}
    for ref in references:
        stored = (ref.get("stored_path") or "").split("/")[-1]
        if stored:
            available[stored] = (refs_dir / stored).exists()
    return {
        "run_id": run_id,
        "references": references,
        "has_references": bool(references),
        "reference_files": available,
    }


@app.post("/api/runs/{run_id}/analyze-references")
def post_analyze_references(run_id: str, request: AnalyzeReferencesRequest | None = None) -> dict:
    try:
        run_dir = get_run_dir(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not run_dir.exists():
        raise HTTPException(status_code=404, detail="Run not found.")
    payload = request or AnalyzeReferencesRequest()
    analysis = run_reference_analysis(run_id, run_dir, mode=payload.mode, apply_hints=payload.apply_hints)
    return analysis


@app.get("/api/runs/{run_id}/reference-analysis")
def get_reference_analysis(run_id: str) -> dict:
    try:
        run_dir = get_run_dir(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not run_dir.exists():
        raise HTTPException(status_code=404, detail="Run not found.")
    analysis = read_reference_analysis(run_dir)
    if analysis is None:
        raise HTTPException(status_code=404, detail="Reference analysis has not been generated for this run.")
    return analysis


@app.get("/api/runs/{run_id}/references/{filename}")
def get_reference_file(run_id: str, filename: str) -> FileResponse:
    try:
        run_dir = get_run_dir(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not run_dir.exists():
        raise HTTPException(status_code=404, detail="Run not found.")
    try:
        path = resolve_reference_file(run_dir, filename)
    except ReferenceValidationError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    media_type, _ = mimetypes.guess_type(path.name)
    return FileResponse(path, media_type=media_type or "application/octet-stream", filename=path.name)


@app.get("/api/runs/{run_id}/renders/{filename}")
def get_render(run_id: str, filename: str) -> FileResponse:
    allowed = set(RENDER_FILENAMES.values())
    if filename not in allowed:
        raise HTTPException(status_code=404, detail="Render not found.")
    try:
        run_dir = get_run_dir(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    path = (run_dir / "renders" / filename).resolve()
    renders_dir = (run_dir / "renders").resolve()
    if renders_dir not in path.parents or not path.exists():
        raise HTTPException(status_code=404, detail="Render not found.")
    return FileResponse(path, media_type="image/png", filename=filename)
