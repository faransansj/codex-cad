# CAD Web Harness

Local web-based AI CAD harness MVP using FastAPI, Next.js, and build123d.

## What works now

- Manufacturing config JSON saved locally.
- Rule-based prompt to `design_spec.json` generation.
- Optional LLM-backed `design_spec.json` generation with schema validation and rule-based fallback.
- Template-based build123d generation for electronics enclosures, PCB mounting plates, and simple L brackets.
- Per-run folders under `cad_harness/runs/run_###`.
- Local execution of generated `model.py` with a timeout.
- STEP/STL export checks and validation report JSON.
- Static PNG render previews for iso, top, front, and right views.
- Electronics enclosures export a multi-part base/lid/full model set for inspection.
- Local rule-based mock CAD review reports, plus optional LLM review adapters.
- Safe revision loop that creates a new run from a revised `design_spec.json`.
- Reference upload workflow: images, drawings, and PDFs are stored per-run with structured metadata for later LLM/vision analysis.
- Rule-based reference analysis harness: produces `reference_analysis.json` and optional `design_spec.reference_hints` from metadata without external LLM/vision APIs.
- Dimension confirmation workflow: turns uncertain reference dimensions into traceable `confirmed_dimensions.json` entries and can create a new generated run from confirmed values.
- Reference-to-spec suggestion workflow: creates traceable `spec_suggestions.json` reports and applies only user-selected safe JSON updates into a new CAD run.
- Run comparison workflow: compares parent/child runs with design-spec, validation, review, render, and bounding-box diffs.
- Project workspace workflow: groups existing runs into local JSON projects, computes lineage, selects a final candidate, and exports a clean ZIP package.
- Manufacturing readiness workflow: runs a final deterministic checklist, writes `manufacturing_readiness_report.json`, and includes it in export packages.
- Environment Doctor workflow: checks local Python, CAD, renderer, storage, LLM, and frontend readiness before generation fails.
- First-run setup wizard: `/setup` guides local readiness checks, manufacturing defaults, optional LLM metadata, app defaults, and sample run creation.
- Basic Next.js GUI with config, prompt generation, run detail, downloads, render previews, generated code display, and STL viewer.
- STL viewer controls for transparency, opacity, section clipping by X/Y/Z axis, section position, camera reset, part selection, and exploded base/lid inspection.

## Local backend setup

```bash
cd cad-web-harness/backend
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python run_doctor.py
uvicorn main:app --reload --port 8000
```

Open `http://localhost:8000/health` to verify the backend.

build123d currently requires Python 3.10 through 3.13. Use Python 3.12 for the least surprising local setup.

## Local frontend setup

```bash
cd cad-web-harness/frontend
npm install
npm run dev
```

Open `http://localhost:3000`.

## First-run setup wizard

After installing dependencies and starting the backend/frontend, open:

```text
http://localhost:3000/setup
```

The setup wizard is optional. It does not install dependencies, does not make network calls, and does not store secrets. Advanced users can skip it; incomplete setup does not block the rest of the app.

The wizard helps you:

- Run Environment Doctor and review missing dependency hints.
- Save a manufacturing profile, including printer type, material, build volume, nozzle diameter, wall thickness, and clearance.
- Choose default spec builder and review modes.
- Save optional LLM provider metadata. API keys and secrets must be configured through environment variables or other existing secure mechanisms.
- Create an optional sample ESP32 electronics enclosure run and sample project.
- Mark local setup complete.

Setup writes local JSON files under `cad_harness/`:

```text
cad_harness/setup_status.json
cad_harness/app_settings.json
```

`setup_status.json` stores wizard progress, preferences, manufacturing profile, non-secret LLM metadata, doctor summary, and the optional sample run reference. `app_settings.json` stores default app behavior such as `default_spec_builder_mode`, `default_review_mode`, and auto-review/readiness/compare defaults.

Recommended first run:

```bash
cd cad-web-harness
python backend/run_doctor.py
cd backend
uvicorn main:app --reload --port 8000
cd ../frontend
npm run dev
```

Then open `/setup`, run Doctor, save the manufacturing profile, save defaults, optionally create the sample run, and finish setup.

## Docker Compose

```bash
cd cad-web-harness
docker compose up --build
```

The frontend runs on `http://localhost:3000`; the backend runs on `http://localhost:8000`.

## Supported Templates

The rule-based parser can auto-detect these part types, or the frontend can send a `part_type_hint`.

- `electronics_enclosure`: rectangular hollow enclosure with base, removable lid, optional corner fillets, screw bosses, aligned lid holes, and a USB-C style front cutout.
- `pcb_mounting_plate`: flat rectangular plate, optional rounded corners, and four through holes near the corners.
- `simple_bracket`: L-shaped bracket with a base plate, vertical plate, and holes through both faces.

## Sample prompts

```text
Create an ESP32-S3 enclosure. Outer size 80 x 50 x 25 mm. Wall thickness 2 mm. Add four M3 mounting holes near the corners. Add a rectangular USB-C cutout on the front side. Add fillets to the outer edges.
```

```text
Create a PCB mounting plate. Board size is 60 x 40 mm. Thickness 3 mm. Add M3 holes 5 mm from each corner.
```

```text
Create an L bracket. Base is 50 x 30 x 4 mm. Vertical plate is 50 x 40 x 4 mm. Add M3 holes.
```

## Backend API

- `GET /health`
- `GET /api/doctor`
- `POST /api/doctor`
- `GET /api/doctor/report`
- `GET /api/qa/report`
- `POST /api/qa/run`
- `GET /api/setup/status`
- `POST /api/setup/update`
- `POST /api/setup/run-doctor`
- `POST /api/setup/save-manufacturing-profile`
- `POST /api/setup/save-preferences`
- `POST /api/setup/create-sample-run`
- `POST /api/setup/complete`
- `POST /api/setup/reset`
- `GET /api/config`
- `POST /api/config`
- `POST /api/spec/preview`
- `GET /api/templates`
- `POST /api/templates`
- `GET /api/templates/{template_id}`
- `PATCH /api/templates/{template_id}`
- `DELETE /api/templates/{template_id}`
- `POST /api/templates/{template_id}/duplicate`
- `POST /api/templates/{template_id}/preview`
- `POST /api/templates/{template_id}/generate`
- `POST /api/generate`
- `POST /api/generate-with-references`
- `GET /api/runs`
- `GET /api/runs/tags`
- `GET /api/runs/{run_id}`
- `GET /api/runs/{run_id}/annotations`
- `PATCH /api/runs/{run_id}/annotations`
- `POST /api/runs/{run_id}/archive`
- `POST /api/runs/{run_id}/unarchive`
- `GET /api/runs/{run_id}/references`
- `GET /api/runs/{run_id}/references/{filename}`
- `POST /api/runs/{run_id}/analyze-references`
- `GET /api/runs/{run_id}/reference-analysis`
- `GET /api/runs/{run_id}/dimension-uncertainties`
- `POST /api/runs/{run_id}/confirm-dimensions`
- `POST /api/runs/{run_id}/create-run-from-confirmed-dimensions`
- `GET /api/runs/{run_id}/confirmed-dimensions`
- `POST /api/runs/{run_id}/suggest-spec-updates`
- `GET /api/runs/{run_id}/spec-suggestions`
- `POST /api/runs/{run_id}/apply-spec-suggestions`
- `POST /api/runs/compare`
- `GET /api/runs/{source_run_id}/compare/{target_run_id}`
- `GET /api/runs/{run_id}/comparisons`
- `GET /api/runs/{run_id}/comparisons/{comparison_filename}`
- `GET /api/runs/{run_id}/files/model.stl`
- `GET /api/runs/{run_id}/files/model.step`
- `GET /api/runs/{run_id}/files/full_model.stl`
- `GET /api/runs/{run_id}/files/full_model.step`
- `GET /api/runs/{run_id}/files/base.stl`
- `GET /api/runs/{run_id}/files/base.step`
- `GET /api/runs/{run_id}/files/lid.stl`
- `GET /api/runs/{run_id}/files/lid.step`
- `GET /api/runs/{run_id}/files/model.py`
- `GET /api/runs/{run_id}/renders/{iso.png|top.png|front.png|right.png|exploded_iso.png}`
- `GET /api/runs/{run_id}/validation`
- `GET /api/runs/{run_id}/editable-spec-schema`
- `POST /api/runs/{run_id}/validate-spec-edits`
- `POST /api/runs/{run_id}/apply-spec-edits`
- `POST /api/runs/{run_id}/readiness-check`
- `GET /api/runs/{run_id}/readiness-check`
- `POST /api/runs/{run_id}/resolve-readiness`
- `GET /api/runs/{run_id}/readiness-fix-suggestions`
- `POST /api/runs/{run_id}/apply-readiness-fixes`
- `GET /api/runs/{run_id}/applied-readiness-fixes`
- `POST /api/runs/{run_id}/review`
- `GET /api/runs/{run_id}/review`
- `POST /api/runs/{run_id}/revise`
- `GET /api/runs/{run_id}/revision`
- `POST /api/projects`
- `GET /api/projects`
- `GET /api/projects/{project_id}`
- `PATCH /api/projects/{project_id}`
- `POST /api/projects/{project_id}/runs`
- `DELETE /api/projects/{project_id}/runs/{run_id}`
- `GET /api/projects/{project_id}/lineage`
- `POST /api/projects/{project_id}/select-run`
- `POST /api/projects/{project_id}/readiness-check`
- `GET /api/projects/{project_id}/readiness-check`
- `POST /api/projects/{project_id}/export`
- `GET /api/projects/{project_id}/exports`
- `GET /api/projects/{project_id}/exports/{export_id}`
- `GET /api/projects/{project_id}/exports/{export_id}/download`

## Environment Doctor

The Environment Doctor is a local, non-destructive diagnostics workflow. It does not install packages and does not make network calls. It only checks whether the current machine appears ready for backend APIs, build123d CAD generation, local rendering, storage writes, LLM provider configuration, and frontend build inputs.

Run it from the backend virtual environment:

```bash
cd cad-web-harness/backend
python run_doctor.py
```

From the project root, the equivalent command is:

```bash
python backend/run_doctor.py
```

The CLI writes:

```text
cad_harness/doctor_report.json
```

Exit codes are:

- `0`: pass
- `1`: warning
- `2`: fail

API usage:

```bash
curl http://localhost:8000/api/doctor
curl 'http://localhost:8000/api/doctor?save=true'
curl -X POST http://localhost:8000/api/doctor \
  -H 'Content-Type: application/json' \
  -d '{"save": true, "include_frontend": true, "include_optional": true}'
curl http://localhost:8000/api/doctor/report
```

The dashboard links to `/doctor`, where you can run the same checks and inspect grouped results, install hints, and raw JSON.

## QA smoke tests

The QA harness is a repeatable local verification command. It runs Environment Doctor, backend import and data checks, annotation and spec-editor smoke tests, optional FastAPI `TestClient` checks, optional build123d CAD generation, optional project export checks, and optional frontend typecheck/build.

Run from the project root:

```bash
python backend/run_qa.py
```

Useful options:

```bash
python backend/run_qa.py --skip-frontend
python backend/run_qa.py --strict --skip-frontend
python backend/run_qa.py --skip-cad
python backend/run_qa.py --keep-test-runs
python backend/run_qa.py --json
```

The CLI writes:

```text
cad_harness/qa_report.json
```

Exit codes are:

- `0`: pass
- `1`: warning or skipped optional checks
- `2`: fail

Non-strict mode skips missing optional dependencies cleanly. If `fastapi` is missing, API smoke tests are skipped; if `build123d` is missing, CAD generation is skipped. Strict mode turns those missing capabilities into failures where they block the requested checks. QA-created CAD runs are marked with `creation_mode: qa_smoke_test` and `qa_test: true`, then cleaned up by default unless `--keep-test-runs` is used.

API usage:

```bash
curl http://localhost:8000/api/qa/report
curl -X POST http://localhost:8000/api/qa/run \
  -H 'Content-Type: application/json' \
  -d '{"strict": false, "skip_cad": false, "skip_frontend": true, "keep_test_runs": false}'
```

The frontend `/qa` page shows the latest report, grouped checks, pass/warning/fail/skipped totals, and a button to run QA. The dashboard includes a compact QA card with the latest status and a quick QA action.

Recommended before committing:

```bash
python backend/run_doctor.py
python backend/run_qa.py --skip-frontend
cd frontend && npm run build
```

## Prompt templates

Prompt Templates, also called Design Request Templates in the UI, are user-facing request presets. They are separate from the backend build123d CAD template modules under `backend/cad_templates/`. Prompt templates render natural-language prompts and generation options; CAD templates are Python model generators.

Template storage is local:

```text
cad_harness/templates/
  builtin/
  user/
    user_my_template.json
```

Built-in templates are generated from code and exposed through the same API as user templates. User templates are stored as JSON files and can be created, edited, duplicated, and deleted. Built-ins cannot be edited or deleted directly; duplicate one to make a user-owned copy.

Example template:

```json
{
  "template_id": "builtin_esp32_enclosure",
  "source": "builtin",
  "name": "ESP32 USB-C Enclosure",
  "category": "electronics_enclosure",
  "part_type_hint": "electronics_enclosure",
  "spec_builder_mode": "rule_based",
  "prompt_template": "Create a {board_name} electronics enclosure with outer size {outer_x} x {outer_y} x {outer_z} mm.",
  "parameters": [
    {"name": "board_name", "label": "Board name", "type": "string", "default": "ESP32-S3", "required": true},
    {"name": "outer_x", "label": "Outer X mm", "type": "number", "default": 80, "min": 10, "max": 300, "required": true}
  ],
  "default_values": {"board_name": "ESP32-S3", "outer_x": 80},
  "tags": ["esp32", "enclosure"],
  "notes": "Confirm dimensions before manufacturing."
}
```

Supported parameter types are `string`, `number`, `integer`, `boolean`, and `select`. Template preview replaces `{parameter_name}` placeholders using submitted values or defaults and validates required values, numeric ranges, and select options.

Run a template from `/templates`, open a template detail page, edit parameters, preview the rendered prompt, then generate a run. Generated runs get:

- `template_usage.json` in the run folder.
- Run annotations with template tags and display name.
- `template_id` and `template_name` in run list/detail API responses.

Template generation still uses the existing generation path, so if build123d or other CAD dependencies are missing, generation fails cleanly through the same backend error handling used by `/api/generate`.

Recommended local setup:

```bash
cd cad-web-harness/backend
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python run_doctor.py
```

Common findings:

- `build123d` missing: CAD generation will fail. Install backend requirements or run `pip install build123d`.
- `python-multipart` missing: reference upload endpoints may not work. Run `pip install python-multipart`.
- Renderer dependency missing: CAD may still generate, but PNG renders can fail. Install `matplotlib` and related backend requirements.
- Unsupported Python or no venv: use a Python 3.12 virtual environment for the least surprising build123d setup.
- `frontend/node_modules` missing: run `npm install` in `frontend/`.
- LLM provider warning: rule-based workflows still work. LLM checks only verify local environment variables or local command resolution.

## Multi-part enclosures

Electronics enclosure runs export:

```text
exports/
  model.step
  model.stl
  full_model.step
  full_model.stl
  base.step
  base.stl
  lid.step
  lid.stl
```

`model.step` and `model.stl` are compatibility copies of the full model. The run detail page can load full model, base only, lid only, or base + lid. When base + lid is selected, the STL viewer exposes an exploded-view toggle and distance slider.

## STL viewer

The interactive STL viewer is a browser-only Next.js client island. Server components import `frontend/components/StlViewerClient.tsx`, which dynamically loads `StlViewer.tsx` with `ssr: false`; do not import `StlViewer.tsx` directly from a server component because it imports `@react-three/fiber`, `@react-three/drei`, `three`, and `STLLoader`.

The viewer supports old runs with only `model.stl`, multi-part enclosure runs with `full_model`, `base`, and `lid`, and partial multi-part runs where only some STL files exist. If no STL is available, the Run Detail page shows a clean fallback and still displays validation errors, generated code, downloads, and render previews when those artifacts exist.

WebGL is required for the interactive 3D view. If WebGL is unavailable or the viewer fails to load in the browser, use the generated PNG render previews or download the STL/STEP files from the Run Detail page.

Troubleshooting:

- Viewer does not load: confirm the Run Detail page imports `StlViewerClient`, not `StlViewer`, then restart the Next.js dev server.
- WebGL unavailable: try a browser/session with hardware acceleration and WebGL enabled, or use PNG renders and STL/STEP downloads.
- STL missing: inspect `validation_report.json`, `generated_files`, and the Run Detail `available_files` flags; failed CAD runs may still have `model.py` and validation errors.
- Next.js server component import issue: keep all Three.js, React Three Fiber, Drei, and STLLoader imports inside client-only components.

## Render previews

Successful runs create:

```text
cad_harness/runs/{run_id}/renders/
  iso.png
  top.png
  front.png
  right.png
  exploded_iso.png
```

The renderer is local and headless. It reads the exported STL and uses matplotlib to create simple review images. Multi-part enclosure runs also get `exploded_iso.png` when `base.stl` and `lid.stl` are available. Rendering failures do not fail CAD generation; they are recorded in `validation_report.json` under `render_status`, `render_warnings`, and `renderer_message` when available.

## CAD review

Runs can be reviewed locally without any external LLM call:

```text
cad_harness/runs/{run_id}/review_report.json
```

The default reviewer is `rule_based_mock`. It checks whether design specs, validation reports, renders, STEP/STL exports, build-volume fit, wall thickness, and enclosure multi-part exports are present. It reports `pass`, `needs_revision`, or `failed`, plus structured issues and suggested fixes.

Use the Run Detail page button, `POST /api/runs/{run_id}/review`, or set `auto_review: true` in `POST /api/generate`.

LLM review is optional and only runs when `mode: "llm"` or `review_mode: "llm"` is explicitly selected. If no provider is configured, the app returns a failed review report with a clear configuration message instead of crashing.

OpenAI-compatible HTTP endpoint example:

```bash
export LLM_BASE_URL=http://localhost:11434/v1
export LLM_API_KEY=ollama
export LLM_MODEL=llama3.2
```

Another OpenAI-compatible endpoint can use:

```bash
export LLM_BASE_URL=https://api.openai.com/v1
export LLM_API_KEY=...
export LLM_MODEL=...
```

Local command adapter example:

```bash
export LLM_LOCAL_COMMAND="python local_reviewer.py"
```

For a built-in smoke-test adapter:

```bash
export LLM_LOCAL_COMMAND="python backend/mock_llm_reviewer.py"
```

`backend/reviewer.py` includes `BaseReviewer`, `RuleBasedReviewer`, and `LLMReviewer`. Provider adapters live in `backend/llm_provider.py`. No API key is required for normal local usage.

## Design spec builder

New runs can build `design_spec.json` with one of three modes:

- `rule_based`: deterministic local parser and the default for `/api/generate`.
- `llm`: uses the configured LLM provider and fails cleanly if the provider, JSON parsing, or validation fails.
- `llm_with_fallback`: tries the LLM builder, then falls back to the rule-based builder if the provider is missing or the LLM output is invalid.

The LLM builder uses the existing provider adapters in `backend/llm_provider.py`; configure it the same way as LLM review:

```bash
export LLM_LOCAL_COMMAND="python backend/mock_llm_spec_builder.py"
# or set LLM_BASE_URL, LLM_API_KEY, and LLM_MODEL for an OpenAI-compatible endpoint.
```

Preview a spec before creating CAD:

```bash
curl -X POST http://localhost:8000/api/spec/preview \
  -H 'Content-Type: application/json' \
  -d '{
    "prompt": "Make an ESP32 enclosure with USB-C cutout and screw bosses.",
    "part_type_hint": "electronics_enclosure",
    "spec_builder_mode": "llm_with_fallback"
  }'
```

Generate with a selected builder:

```bash
curl -X POST http://localhost:8000/api/generate \
  -H 'Content-Type: application/json' \
  -d '{
    "prompt": "Make an ESP32 enclosure with USB-C cutout and screw bosses.",
    "part_type_hint": "electronics_enclosure",
    "spec_builder_mode": "llm_with_fallback",
    "auto_review": true
  }'
```

Every generated run writes `spec_builder_report.json` with builder mode, provider, fallback status, validation status, warnings, errors, assumptions, uncertainties, and a prompt excerpt. LLM-backed runs also save `raw_llm_spec_output.txt` for debugging. LLM output is never trusted directly; it is parsed, normalized to the template-compatible JSON contract, and validated before CAD generation.

LLM dimensions may still need confirmation. Use reference analysis and dimension confirmation before manufacturing readiness or export when the report lists uncertainties.

## Revisions

Revisions never overwrite source runs. A revision creates a new `run_###` folder from a copied and modified `design_spec.json`.

```text
cad_harness/runs/{new_run_id}/revision_plan.json
cad_harness/runs/{new_run_id}/metadata.json
```

The current implementation revises design specs only. It does not let an LLM edit generated Python. Rule-based revision supports simple changes such as:

- `Make the wall thicker`
- `Use larger holes`
- `Use smaller holes`

Example request:

```bash
curl -X POST http://localhost:8000/api/runs/run_010/revise \
  -H 'Content-Type: application/json' \
  -d '{
    "mode": "rule_based",
    "user_instruction": "Make the wall thicker",
    "auto_review": true,
    "review_mode": "rule_based"
  }'
```

The response includes `new_run_id`, the applied `revision_plan`, and the new run detail. Run pages show parent/child revision links when available. References uploaded to the source run are copied into the revised run's `references/` folder so the new run can be reviewed against the same visual material.

## Reference uploads

Reference images, drawings, sketches, and PDFs can be attached to a run from the New Model page. Each upload is stored alongside the run and described by a structured metadata entry:

```text
cad_harness/runs/{run_id}/references/
  case_top.png
  case_front.png
  enclosure_drawing.pdf

cad_harness/runs/{run_id}/references.json
```

`references.json` looks like:

```json
{
  "references": [
    {
      "id": "ref_001",
      "filename": "case_top.png",
      "stored_path": "references/case_top.png",
      "type": "image",
      "label": "case-top",
      "view": "top",
      "role": "visual_reference",
      "description": "Top outline and corner radius reference.",
      "confidence": 1.0,
      "source": "user_upload"
    }
  ]
}
```

Allowed file extensions: `.png`, `.jpg`, `.jpeg`, `.webp`, `.pdf`. Each upload is sanitized to a safe filename, capped at 10 MB, and up to 12 references can be attached per run. Allowed `type` values are `image`, `drawing`, `pdf`, `sketch`, `unknown`; allowed `view` values are `top`, `front`, `right`, `left`, `bottom`, `back`, `isometric`, `section`, `unknown`; allowed `role` values are `visual_reference`, `geometry_reference`, `dimension_reference`, `manufacturing_reference`, `inspiration`, `unknown`.

When references are present, the run's `design_spec.json` gains a lightweight summary so later LLM/vision passes can be wired in without re-uploading:

```json
"references": [
  {"id": "ref_001", "label": "case-top", "view": "top", "role": "visual_reference"}
]
```

The frontend uses `POST /api/generate-with-references` (multipart/form-data) when uploads are present and the unchanged JSON `POST /api/generate` otherwise. The rule-based reviewer adds `has_references` to its checks, and the Run Detail page renders image thumbnails plus the raw `references.json` view. PDFs are stored only and exposed as downloadable links — content parsing is intentionally deferred.

Reference geometry is **not** auto-applied to the CAD output yet. The system just stores and surfaces references so future LLM/vision work can interpret them.

## Reference analysis

`references.json` is the **what was uploaded** record. `reference_analysis.json` is the **what we inferred from those uploads** record — it's a separate file so the raw uploads are never mutated by analysis. The analyzer reads:

- `prompt.txt`
- `references.json`
- `design_spec.json`
- `manufacturing_config.json`
- the files inside `references/`

It writes:

```text
cad_harness/runs/{run_id}/reference_analysis.json
```

Schema:

```json
{
  "run_id": "run_014",
  "analysis_mode": "rule_based_mock",
  "summary": "Short summary.",
  "references_analyzed": [
    {
      "reference_id": "ref_001",
      "filename": "case_top.png",
      "type": "image",
      "view": "top",
      "role": "visual_reference",
      "status": "analyzed",
      "detected_features": [
        {"feature": "top_view_reference", "confidence": 1.0, "evidence": "metadata.view: 'top'", "status": "confirmed_from_metadata"}
      ],
      "dimension_hints": [
        {"target": "outer_size_mm", "value": null, "unit": "mm", "status": "requires_user_confirmation", "reason": "No reliable scale was provided in the image metadata."}
      ],
      "warnings": []
    }
  ],
  "global_hints": {"suggested_part_type": "electronics_enclosure", "confidence": 0.7, "reason": "..."},
  "design_spec_updates": {"safe_to_apply": true, "updates": [...]},
  "warnings": [...],
  "errors": []
}
```

Confidence scale used by the rule-based analyzer:

- `1.0` — value comes directly from user-supplied metadata (`view`, `role`)
- `0.7` — inferred from filename or label keywords
- `0.5` — inferred from description or user prompt
- below `0.5` is dropped (not propagated into `reference_hints`)

The analyzer never invents dimensions from pixel sizes. Dimensions are recorded as `null` with `status: requires_user_confirmation` until the user supplies them.

### Running analysis

From the Run Detail page, use the **Reference Analysis** section: pick mode (Rule-based or LLM Vision placeholder), toggle **Apply hints to design_spec**, and click **Analyze References**.

Or call the API directly:

```bash
curl -X POST http://localhost:8000/api/runs/run_014/analyze-references \
  -H 'Content-Type: application/json' \
  -d '{"mode": "rule_based", "apply_hints": true}'

curl http://localhost:8000/api/runs/run_014/reference-analysis
```

Inline during generation:

```bash
curl -X POST http://localhost:8000/api/generate-with-references \
  -F 'prompt=Create an ESP32-S3 enclosure ...' \
  -F 'part_type_hint=electronics_enclosure' \
  -F 'analyze_references=true' \
  -F 'reference_analysis_mode=rule_based' \
  -F 'reference_metadata=[{"label":"case top","type":"image","view":"top","role":"visual_reference"}]' \
  -F 'references=@case_top.png;type=image/png'
```

### `reference_hints` on `design_spec.json`

When `apply_hints` is true, the analyzer adds a non-destructive `reference_hints` block to `design_spec.json`:

```json
"reference_hints": {
  "has_references": true,
  "analysis_file": "reference_analysis.json",
  "suggested_features": [
    {"feature": "lid_reference", "confidence": 0.7, "source_reference": "ref_001"}
  ],
  "dimension_uncertainties": [
    {"target": "outer_size_mm", "reason": "Reference image has no scale."}
  ]
}
```

Hints only add, never overwrite existing geometry fields. `model.py` and exported STL/STEP files are not touched by analysis.

## Dimension confirmation

Reference analysis intentionally does not infer exact dimensions from image pixels. A photo or drawing without a known scale is useful context, but using it as measured geometry would create false precision. Instead, uncertain values are surfaced for explicit user confirmation.

The files have separate jobs:

- `reference_analysis.json`: records reference-derived hints and uncertainty. It can say "outer size needs confirmation".
- `confirmed_dimensions.json`: records user-confirmed dimensions, units, source reference, reason, and whether each value was applied.
- `design_spec.confirmed_dimensions`: a compact trace summary embedded in the spec used for generation.
- `spec_suggestions.json`: records safe proposed `design_spec.json` changes derived from references, confirmed dimensions, and current spec state.
- `applied_spec_suggestions.json`: records which suggestions were selected and applied into a newly generated run.

Confirmed dimensions use this schema:

```json
{
  "run_id": "run_014",
  "source": "user_confirmation",
  "status": "confirmed",
  "dimensions": [
    {
      "id": "dim_001",
      "target": "requirements.outer_size_mm",
      "label": "Outer size",
      "value": [80, 50, 25],
      "unit": "mm",
      "value_type": "number_array",
      "source_reference": "ref_001",
      "reason": "User confirmed outer dimensions from drawing/reference.",
      "applied": true
    }
  ],
  "warnings": [],
  "errors": []
}
```

Supported targets are intentionally limited to safe design-spec paths such as `requirements.outer_size_mm`, `requirements.wall_thickness_mm`, mounting-hole dimensions, enclosure lid and screw-boss dimensions, cutout size/offset, bracket sizes, and PCB plate board/thickness values. Unsupported targets and invalid values are rejected before any file is written.

Workflow:

1. Upload references on the New Model page.
2. Run reference analysis during generation or from Run Detail.
3. Confirm uncertain dimensions in the Run Detail **Dimension Confirmation** section.
4. Either save confirmations into the current run's `design_spec.json`, or create a new run from the confirmed design spec.
5. Review and revise the new run as usual.

API examples:

```bash
curl http://localhost:8000/api/runs/run_014/dimension-uncertainties

curl -X POST http://localhost:8000/api/runs/run_014/confirm-dimensions \
  -H 'Content-Type: application/json' \
  -d '{
    "dimensions": [
      {
        "target": "requirements.outer_size_mm",
        "label": "Outer size",
        "value": [80, 50, 25],
        "unit": "mm",
        "source_reference": "ref_001",
        "reason": "Confirmed from drawing."
      }
    ],
    "apply_to_current_design_spec": true
  }'

curl -X POST http://localhost:8000/api/runs/run_014/create-run-from-confirmed-dimensions \
  -H 'Content-Type: application/json' \
  -d '{
    "dimensions": [
      {
        "target": "requirements.outer_size_mm",
        "label": "Outer size",
        "value": [85, 55, 28],
        "unit": "mm",
        "source_reference": "ref_001",
        "reason": "Confirmed updated dimensions from drawing."
      }
    ],
    "auto_review": true,
    "review_mode": "rule_based"
  }'
```

Creating a new run from confirmed dimensions preserves the original prompt, manufacturing config, references, reference analysis, and confirmation trace. The source run is not regenerated or overwritten.

## Spec suggestions

Spec suggestions are a conservative bridge from reference analysis to CAD regeneration:

```text
reference_analysis.json
+ confirmed_dimensions.json
+ design_spec.json
→ spec_suggestions.json
→ user-selected suggestions
→ new run from updated design_spec.json
```

The suggester never edits `model.py` and never applies changes automatically. Every suggestion has a safe target path, operation, current value, suggested value, confidence, source reference/feature, and a `requires_user_confirmation` flag.

Example `spec_suggestions.json`:

```json
{
  "run_id": "run_017",
  "suggestion_mode": "rule_based",
  "status": "ready",
  "summary": "Generated safe design spec suggestions from reference analysis.",
  "suggestions": [
    {
      "id": "sug_001",
      "target": "requirements.cutouts",
      "operation": "add",
      "current_value": [],
      "suggested_value": {
        "type": "usb_c",
        "face": "front",
        "size_mm": [12.0, 6.0],
        "offset_mm": [0.0, 8.0]
      },
      "confidence": 0.7,
      "requires_user_confirmation": true,
      "reason": "Reference analysis detected a possible USB-C cutout. Default size and offset must be verified.",
      "source": {
        "type": "reference_analysis",
        "reference_id": "ref_001",
        "feature": "possible_usb_cutout"
      },
      "status": "pending"
    }
  ],
  "warnings": [],
  "errors": []
}
```

Supported operations are `set`, `add`, and `merge`. Supported targets are intentionally allow-listed: `part_type`, common size/wall/radius/mounting-hole fields, enclosure lid and screw-boss fields, `requirements.cutouts`, PCB plate size/thickness fields, and bracket base/vertical sizes. Unsupported targets are rejected.

Apply selected suggestions from the Run Detail page or by API:

```bash
curl -X POST http://localhost:8000/api/runs/run_017/suggest-spec-updates \
  -H 'Content-Type: application/json' \
  -d '{"mode": "rule_based"}'

curl -X POST http://localhost:8000/api/runs/run_017/apply-spec-suggestions \
  -H 'Content-Type: application/json' \
  -d '{
    "accepted_suggestion_ids": ["sug_003"],
    "auto_review": true,
    "review_mode": "rule_based"
  }'
```

Applying suggestions creates a new run with metadata like:

```json
{
  "creation_mode": "spec_suggestion_application",
  "created_from": "run_017",
  "applied_suggestions_from": "run_017"
}
```

The new run preserves prompt, manufacturing config, references, reference analysis, confirmed dimensions, and the original `spec_suggestions.json`. It also writes:

```text
cad_harness/runs/{new_run_id}/applied_spec_suggestions.json
```

Rule-based suggestions are deliberately conservative. Ambiguous features require user confirmation. USB-C cutout dimensions are placeholders and should be verified against the actual connector and board position before manufacturing export.

## Run comparison

Comparison reports explain what changed between two runs without modifying either one. This is useful after a revision, dimension-confirmed run, or spec-suggestion application.

```text
source run
+ target run
→ comparison_report.json
→ side-by-side UI
→ design_spec diff
→ validation/review diff
→ render comparison
→ bounding-box diff
```

Saved reports live in the target run:

```text
cad_harness/runs/{target_run_id}/comparisons/{source_run_id}_to_{target_run_id}.json
cad_harness/runs/{target_run_id}/latest_comparison_report.json
```

Example request:

```bash
curl -X POST http://localhost:8000/api/runs/compare \
  -H 'Content-Type: application/json' \
  -d '{
    "source_run_id": "run_017",
    "target_run_id": "run_020",
    "save_to_target": true
  }'
```

The report includes:

- `relationship`: parent/child metadata and creation mode.
- `design_changes`: recursive `design_spec.json` diff with `added`, `removed`, and `changed` entries.
- `geometry_changes`: STL bounding-box comparison from validation reports.
- `validation_changes`: status, warning/error, generated-file, template, and part-type diff.
- `review_changes`: status, issue, and check diff.
- `reference_changes`: reference, analysis, and confirmed-dimension preservation.
- `applied_changes`: revision, dimension confirmation, and spec suggestion application metadata.
- `render_comparison`: which source/target render images are available.

The frontend `/compare` page lets you pick source and target runs, generates the report, and shows render pairs for `iso`, `top`, `front`, `right`, and `exploded_iso` when available. Derived run detail pages also link to `/compare?source={parent}&target={current}`.

`comparison_report.json` is different from the other run records:

- `revision_plan.json`: planned design-spec edits for a revision.
- `confirmed_dimensions.json`: user-confirmed measurements.
- `spec_suggestions.json`: proposed safe design-spec changes.
- `applied_spec_suggestions.json`: selected suggestions applied to create a new run.
- `comparison_report.json`: read-only explanation of differences between two existing runs.

Typical workflow:

1. Generate a base run.
2. Create a revised, dimension-confirmed, or suggestion-applied run.
3. Compare the new run with its parent.
4. Review design, geometry, validation, review, and render diffs.
5. Decide whether to continue iterating.

## Run annotations, search, and archive

Runs can be labeled without changing CAD inputs or generated artifacts. UI-only metadata is stored per run:

```text
cad_harness/runs/{run_id}/run_annotations.json
```

Example:

```json
{
  "run_id": "run_025",
  "display_name": "Thicker wall ESP32 enclosure",
  "tags": ["esp32", "usb-c", "candidate"],
  "notes": "Wall thickness increased after readiness warning.",
  "favorite": true,
  "archived": false,
  "candidate_status": "candidate",
  "created_at": "2026-05-26T00:00:00+00:00",
  "updated_at": "2026-05-26T00:00:00+00:00"
}
```

`candidate_status` is one of `none`, `candidate`, `rejected`, or `final`. Tags are normalized to lowercase, deduplicated, and limited to 20 tags. Notes are limited to 5000 characters, and display names are limited to 120 characters.

The dashboard supports search and filters for tag, validation status, readiness status, creation mode, favorite runs, archived runs, and candidate status. Archived runs are not deleted; they are hidden from the default dashboard and `/api/runs` response until `archived=true` is requested. Search text matches run ID, display name, notes, prompt, part type, selected template, and tags.

Run detail pages include an annotation panel for display name, tags, notes, favorite, archive, and candidate status. Project run lists show annotations and allow quick candidate-status changes. Marking a run `final` does not automatically change a project's `selected_run_id`; set the selected project run explicitly when ready.

Project export packages include `run_annotations.json` when it exists, and the export manifest records the selected run's annotations in its summary.

## Project workspaces

Projects group related runs without moving or rewriting the existing run folders. The storage stays metadata-based:

```text
cad_harness/
  runs/
    run_017/
    run_020/
  projects/
    project_001/
      project.json
      lineage.json
      exports/
        export_001/
        export_001.zip
```

`project.json` records the workspace name, description, tags, assigned run IDs, and selected final candidate:

```json
{
  "project_id": "project_001",
  "name": "ESP32 enclosure",
  "description": "Electronics enclosure prototype.",
  "run_ids": ["run_017", "run_020", "run_021"],
  "selected_run_id": "run_020",
  "selected_reason": "Best candidate after review.",
  "tags": ["enclosure", "esp32"],
  "metadata": {"status": "active"}
}
```

`lineage.json` is computed from each run's `run_metadata.json`. It lists root runs, nodes, child links, and edges such as `revision`, `dimension_confirmation`, and `spec_suggestion_application`. Old runs with no metadata still load and appear as root runs.

Create and manage projects from `/projects`, or use the API:

```bash
curl -X POST http://localhost:8000/api/projects \
  -H 'Content-Type: application/json' \
  -d '{
    "name": "ESP32 enclosure",
    "description": "Electronics enclosure prototype.",
    "run_ids": ["run_017", "run_020"],
    "tags": ["enclosure", "esp32"]
  }'

curl -X POST http://localhost:8000/api/projects/project_001/runs \
  -H 'Content-Type: application/json' \
  -d '{"run_ids": ["run_021"]}'

curl http://localhost:8000/api/projects/project_001/lineage

curl -X POST http://localhost:8000/api/projects/project_001/select-run \
  -H 'Content-Type: application/json' \
  -d '{"run_id": "run_020", "reason": "Best candidate after review."}'
```

Run detail pages show project membership when known. The dashboard shows a project-count indicator for runs that belong to one or more projects.

## Export packages

Export packages create a clean manufacturing/share bundle from a selected project run. Exports are versioned and never overwrite older packages:

```text
cad_harness/projects/project_001/exports/export_001/
  export_manifest.json
  README_export.md
  design_spec.json
  manufacturing_config.json
  validation_report.json
  review_report.json
  comparison_report.json
  model.py
  model.step
  model.stl
  full_model.step
  full_model.stl
  base.step
  base.stl
  lid.step
  lid.stl
  renders/
  references/

cad_harness/projects/project_001/exports/export_001.zip
```

`export_manifest.json` records project/run IDs, package name, included files, missing optional files, and summary status:

```json
{
  "project_id": "project_001",
  "project_name": "ESP32 enclosure",
  "run_id": "run_020",
  "export_id": "export_001",
  "package_name": "esp32_enclosure_export",
  "included_files": ["design_spec.json", "model.step", "model.stl"],
  "missing_optional_files": [],
  "summary": {
    "part_type": "electronics_enclosure",
    "validation_status": "success",
    "review_status": "pass",
    "selected_template": "electronics_enclosure"
  }
}
```

`README_export.md` gives a human-readable summary and reminds the user that exported CAD should be checked before manufacturing.

Generate an export from the selected project run:

```bash
curl -X POST http://localhost:8000/api/projects/project_001/export \
  -H 'Content-Type: application/json' \
  -d '{
    "include_step": true,
    "include_stl": true,
    "include_renders": true,
    "include_reports": true,
    "include_references": true,
    "include_source_code": true,
    "package_name": "esp32_enclosure_export"
  }'

curl http://localhost:8000/api/projects/project_001/exports
curl -O http://localhost:8000/api/projects/project_001/exports/export_001/download
```

The ZIP writer only adds files from inside the export directory using relative archive paths. Missing optional files are listed in the manifest instead of crashing the export.

Typical project workflow:

1. Generate a base run.
2. Create revisions, dimension-confirmed runs, or suggestion-applied runs.
3. Compare candidate runs with their parents.
4. Create a project and assign the related runs.
5. Generate lineage and select the best candidate.
6. Generate and download an export ZIP.

## Manufacturing readiness

Manufacturing readiness is the final local quality gate before sharing or printing a selected run. It is read-only: it does not modify CAD geometry, `model.py`, or `design_spec.json`.

The checker writes:

```text
cad_harness/runs/{run_id}/manufacturing_readiness_report.json
cad_harness/projects/{project_id}/readiness/{run_id}_readiness.json
```

Report shape:

```json
{
  "run_id": "run_020",
  "project_id": "project_001",
  "status": "warning",
  "score": 82,
  "summary": "Run is mostly ready, but some manufacturing assumptions need review.",
  "checks": [
    {
      "id": "chk_validation_success",
      "category": "validation",
      "label": "Validation status is success",
      "status": "pass",
      "severity": "high",
      "message": "validation_report.status is success.",
      "evidence": {
        "file": "validation_report.json",
        "field": "status",
        "value": "success"
      },
      "suggested_fix": null
    }
  ],
  "blocking_issues": [],
  "warnings": [],
  "recommendations": [],
  "generated_at": "ISO timestamp"
}
```

Status meaning:

- `pass`: no blocking high-severity failures and score is at least 90.
- `warning`: no blocking high-severity failures, but score is below 90 or medium/high warnings exist.
- `fail`: one or more blocking high-severity checks failed.

Scoring starts at 100 and subtracts:

- high severity fail: 30
- medium severity fail: 15
- low severity fail: 5
- high severity warning: 15
- medium severity warning: 8
- low severity warning: 3

The checklist covers generated CAD files, renders, validation status, review status, supported `part_type`, required size/thickness fields, wall thickness rules, cutouts, mounting holes, screw bosses, reference analysis, confirmed dimensions, pending spec suggestions, comparison reports, and project selected-run context.

This is different from the other reports:

- `validation_report.json`: did CAD generation execute and produce expected files?
- `review_report.json`: does the run look logically consistent with the prompt/spec?
- `comparison_report.json`: what changed between two runs?
- `manufacturing_readiness_report.json`: is this run sufficiently complete and traceable for manufacturing/export?

Run from API:

```bash
curl -X POST http://localhost:8000/api/runs/run_020/readiness-check \
  -H 'Content-Type: application/json' \
  -d '{"project_id": "project_001", "save": true}'

curl -X POST http://localhost:8000/api/projects/project_001/readiness-check \
  -H 'Content-Type: application/json' \
  -d '{"run_id": "run_020"}'
```

Export integration:

- If `manufacturing_readiness_report.json` already exists, export packages include it.
- If it does not exist, project export automatically generates it for the export run.
- `export_manifest.json` includes `summary.manufacturing_readiness`.
- Failing readiness does not block ZIP creation, but the manifest records a warning.

Suggested final workflow:

1. Select the final project run.
2. Compare it with its parent run.
3. Run the manufacturing readiness check.
4. Fix or explicitly accept warnings.
5. Generate the export package.

### Readiness resolver

The readiness resolver turns `manufacturing_readiness_report.json` warnings into traceable fix suggestions. It writes:

```text
cad_harness/runs/{run_id}/readiness_fix_suggestions.json
cad_harness/runs/{new_run_id}/applied_readiness_fixes.json
```

The rule-based resolver is deterministic and local. It can suggest safe `design_spec.json` updates for known manufacturability issues such as wall thickness, screw boss dimensions, and mounting hole diameters. It also creates action requests for comparison generation, reference analysis, and spec suggestion generation. It does not edit `model.py`, and it never modifies the source run geometry.

`readiness_fix_suggestions.json` contains `fix_suggestions` with `source_check_id`, `category`, `target`, `operation`, `current_value`, `suggested_value`, confidence, severity, confirmation requirement, reason, expected effect, and status. Supported statuses are `pending`, `accepted`, `rejected`, `applied`, `failed`, and `needs_user_input`.

Supported operations:

- `set`, `merge`, `add`: allowed only for a strict design-spec target allow-list.
- `confirm_required`: creates a confirmation task and does not change geometry.
- `generate_comparison`, `run_reference_analysis`, `generate_spec_suggestions`: action requests.
- `apply_existing_spec_suggestions`: points the user back to the spec suggestion workflow.
- `no_action`: records non-geometry issues such as missing renders.

Confirmation-required fixes are not applied silently. Placeholder USB-C cutouts, uncertain outer sizes, ambiguous wall thickness, and fastener defaults remain user-confirmation tasks until the user supplies dimensions through the confirmation or spec suggestion workflows.

Apply selected fixes:

```bash
curl -X POST http://localhost:8000/api/runs/run_020/resolve-readiness \
  -H 'Content-Type: application/json' \
  -d '{"project_id": "project_001", "mode": "rule_based"}'

curl -X POST http://localhost:8000/api/runs/run_020/apply-readiness-fixes \
  -H 'Content-Type: application/json' \
  -d '{
    "project_id": "project_001",
    "accepted_fix_ids": ["fix_001"],
    "auto_review": true,
    "review_mode": "rule_based",
    "auto_readiness_check": true,
    "auto_compare": true
  }'
```

If selected fixes change `design_spec.json`, the system creates a new run with metadata:

```json
{
  "creation_mode": "readiness_fix_application",
  "created_from": "run_020",
  "applied_readiness_fixes_from": "run_020"
}
```

The new run preserves references, reference analysis, confirmed dimensions, and spec suggestions where appropriate. If `project_id` is provided, the new run is added to the project, but the selected/final run is not changed automatically. The response recommends reviewing the new run before selecting it as final.

Recommended resolver workflow:

1. Run readiness check.
2. Generate readiness fix suggestions.
3. Confirm dimensions if needed.
4. Apply selected safe fixes.
5. Create a new run.
6. Compare with the source run.
7. Re-run readiness.
8. Export the final package.

## Manual design spec editor

The manual parameter editor lets a user adjust approved `design_spec.json` fields without editing the source run or generated `model.py`. Edits are validated first, previewed as a diff, then applied to a copied design spec in a new CAD run.

Editable fields are allow-listed by part type:

- Common enclosure-style fields: `requirements.outer_size_mm`, `requirements.wall_thickness_mm`, `requirements.corner_radius_mm`.
- Electronics enclosure: lid settings, screw boss dimensions, mounting hole settings, and `requirements.cutouts`.
- PCB mounting plate: `requirements.board_size_mm`, `requirements.thickness_mm`, and mounting hole settings.
- Simple bracket: `requirements.base_size_mm`, `requirements.vertical_size_mm`, `requirements.thickness_mm`, and mounting hole settings.

The editor does not allow changing run metadata, references, reference hints, validation/review/readiness reports, generated code, project metadata, or arbitrary unknown fields.

Schema and validation:

```bash
curl http://localhost:8000/api/runs/run_024/editable-spec-schema

curl -X POST http://localhost:8000/api/runs/run_024/validate-spec-edits \
  -H 'Content-Type: application/json' \
  -d '{
    "edits": [
      {"path": "requirements.wall_thickness_mm", "value": 2.4}
    ]
  }'
```

Apply edits:

```bash
curl -X POST http://localhost:8000/api/runs/run_024/apply-spec-edits \
  -H 'Content-Type: application/json' \
  -d '{
    "project_id": "project_001",
    "edits": [
      {"path": "requirements.wall_thickness_mm", "value": 2.4}
    ],
    "note": "Increased wall thickness after readiness warning.",
    "auto_review": true,
    "review_mode": "rule_based",
    "auto_readiness_check": true,
    "auto_compare": true,
    "add_to_project": true
  }'
```

New manual-edit runs write:

```text
cad_harness/runs/{new_run_id}/manual_override_plan.json
```

Plan shape:

```json
{
  "source_run_id": "run_024",
  "new_run_id": "run_025",
  "project_id": "project_001",
  "note": "Increased wall thickness after readiness warning.",
  "edits": [
    {
      "path": "requirements.wall_thickness_mm",
      "old_value": 1.6,
      "new_value": 2.4
    }
  ],
  "validation": {
    "status": "valid",
    "warnings": [],
    "errors": []
  },
  "post_apply": {
    "review_status": "pass",
    "readiness_status": "pass",
    "readiness_score": 98,
    "comparison_created": true
  }
}
```

Safety rules include finite positive numeric values, expected array lengths, thickness less than half of the smallest relevant outer dimension, screw boss outer diameter greater than hole diameter, positive hole diameters, positive lid thickness when the lid is enabled, and valid cutout objects with `type`, `face`, and `size_mm`. USB-C placeholder `[12, 6]` dimensions produce a warning instead of an error.

Recommended manual override workflow:

1. Open a run.
2. Edit allowed parameters.
3. Validate edits.
4. Review the diff and warnings.
5. Apply to a new run.
6. Compare and readiness-check the new run.
7. Select the final project candidate if the result is good.

### Reviewer integration

`review_report.checks` now includes `has_reference_analysis`, `has_confirmed_dimensions`, `has_spec_suggestions`, and `has_applied_spec_suggestions`. The rule-based reviewer adds a low-severity `uncertainty` issue when references exist but analysis has not been run, a low/medium issue when `dimension_uncertainties` are present but no confirmed dimensions exist, a low issue when reference analysis exists but spec suggestions have not been generated, a medium issue when high-confidence suggestions remain pending, and a low issue when a derived run has no comparison report.

### Revision

If the source run has `reference_analysis.json`, `confirmed_dimensions.json`, `spec_suggestions.json`, or `applied_spec_suggestions.json`, those files are copied into the revised run and tagged with source context where applicable. The revised run's `design_spec.reference_hints` and `design_spec.confirmed_dimensions` summaries are preserved through the deep-copy of `design_spec`. Re-analysis and re-suggestion are not automatic — the user runs them again if they want fresh inferences.

### Current limitations

- Rule-based metadata analysis only — no real computer vision.
- No reliable dimension extraction without an explicit scale or measurements.
- PDFs are stored but not parsed (no OCR).
- LLM vision mode returns a clean placeholder report; it does not call any external API.

### Future plan

- Multimodal LLM image analysis (`LLMVisionReferenceAnalyzer` placeholder is already wired in).
- LLM-backed spec suggestion generation (`LLMSpecSuggester` placeholder is wired but disabled).
- Drawing/OCR dimension extraction.
- More confident `design_spec` update suggestions backed by detected geometry.

## Notes

The default prompt parser is intentionally simple and lives alongside the optional LLM builder in `backend/spec_builder.py`. CAD templates live in `backend/cad_templates/`; each module exposes `generate_model_code(design_spec, manufacturing_config)`.

Generated Python is executed only from its run folder, run IDs are sanitized, and execution is time-limited. This is still a local development harness and should not be exposed on a network.
