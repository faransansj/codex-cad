# Image + Text to CAD Audit

## Current Working Flow

- `backend/main.py` exposes `/api/generate`, `/api/generate-with-references`, and `/api/chat`.
- `/api/generate` builds a `design_spec.json` through `spec_builder.build_design_spec`, then `cad_runner.create_run_from_spec` renders a build123d template and validates STEP/STL exports.
- `/api/generate-with-references` saves uploaded files through `reference_manager`, optionally runs `reference_analyzer`, and builds a template run with references copied into the run folder.
- `/api/chat` saves base64 image payloads under `cad_harness/sessions/.../uploads`, asks the chat LLM for a JSON decision, then routes to template, edit, decomposition, freeform, or question.
- Image-only chat already has a special path through `decomposition.image_only_spec_or_decomposition`.
- `decomposition.py` can turn a structured decomposition into build123d code and validate the resulting run.
- `freeform_runner.py` validates generated build123d Python, executes it with a timeout, exports STEP/STL, and can call a repair callback.
- `validator.py` checks execution status, export presence, STL bounding box, build volume, and wall-thickness warnings.
- Frontend chat and new-model pages already support uploads; run detail exposes viewer, renders, references, spec, generated code, validation, reviews, and dimension confirmation.

## Missing Pieces

- Chat decision artifacts were not persisted as first-class run artifacts.
- Image+text decisions depended on the generic chat prompt and lacked explicit fusion policy in persisted metadata.
- Active-run chat could be interpreted as an edit too eagerly by the model or fallback path.
- Decomposition validation did not repair invalid LLM output before fallback and did not persist repair attempts.
- Decomposition schema needed stricter checks for anchor confirmation and excessive decorative subparts.
- Freeform repair attempts were saved, but no `freeform_repair_report.json` summarized final repair status.
- Spec normalization silently dropped unknown LLM requirement fields before validation.
- `ChatRequest.message` required text even though image-only chat is supported.
- Run detail did not show `chat_decision.json` or `decomposition.json`.

## Brittle Assumptions

- Rule-based fallback defaults to an electronics enclosure if the LLM fails; this is safe for text prompts but weak for complex image-only prompts.
- Single-view images cannot provide exact depth or scale; assumptions must be confirmed before manufacturing readiness/export.
- Decomposition-to-build123d uses conservative primitive placeholders for swept/revolved parts.
- STL watertightness is approximated by export validity and solid count; a deeper mesh manifold check is still not present.
- Freeform execution relies on AST validation plus a subprocess timeout; this is safer than direct eval but not a full OS sandbox.

## Exact Files / Functions To Change

- `backend/chat_service.py`
  - `_chat_decision`: add explicit image+text routing context, persist raw/normalized decisions.
  - `_normalize_decision`: enforce conservative edit routing and validate decomposition decisions.
  - `_execute_decision`: pass route and decision artifacts into created runs.
  - `_save_images`: retain explicit image validation behavior.
- `backend/spec_builder.py`
  - `CAD_ASSISTANT_SYSTEM_PROMPT`, `CAD_ASSISTANT_FEW_SHOTS`: strengthen CAD-native policy.
  - `LLMSpecBuilder.build`, `validate_design_spec`, `normalize_design_spec`: reject unknown fields and preserve source/traceability fields.
- `backend/decomposition.py`
  - `STAGE_A_PROMPT`, `analyze_images`, `validate_decomposition`, `create_decomposition_run`: stricter schema, repair pass, artifact persistence.
- `backend/freeform_runner.py`
  - `validate_freeform_code`, `create_freeform_run`: stronger import/call denylist and repair report.
- `backend/validator.py`
  - `validate_run`: fail clearly on unreadable STL export.
- `backend/schemas.py`
  - `ChatRequest`: allow image-only turns and document payload expectations.
- `backend/cad_runner.py`
  - `create_run_from_spec`, `read_run`: persist/read chat decision and decomposition artifacts.
- Frontend
  - `frontend/app/chat/page.tsx`: show selected route and decision artifacts.
  - `frontend/app/runs/[runId]/page.tsx`: expose chat decision and decomposition JSON.
  - `frontend/app/new/page.tsx`: keep reference upload contract visible.

## Tests / Smoke Checks Needed

- Unit tests for chat decision normalization: active run plus new image request must not become edit.
- Unit tests for decomposition duplicate names, invalid parent, invalid primitive, zero/negative sizes, bad overlap, missing anchor confirmation, and too many tiny parts.
- Unit tests for freeform code validation: forbidden imports, file/network/subprocess access, missing `result`.
- Unit tests for spec builder parsing/normalization: unknown fields rejected, source fields preserved, image paths passed to provider.
- Smoke generation for a simple bracket or enclosure through template path.
- Smoke generation for image payload saving and reference preservation in chat.
- API smoke checks for invalid image type, oversized image, image-only question/fallback path, and image+text with one known dimension.
