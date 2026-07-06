# CAD Web Harness

Local web-based AI CAD harness MVP using FastAPI, Next.js, and build123d.

## Linux Quick Start

아래 절차는 Linux에서 저장소를 받은 직후, 저장소 루트 기준으로 실행하는
최소 시작 절차입니다.

```bash
cd codex-cad
```

필수 도구가 없다면 먼저 설치합니다. Python은 3.12를 권장하고, 프론트엔드는
Node.js 22 계열을 권장합니다.

```bash
sudo apt update
sudo apt install -y python3.12 python3.12-venv npm
node --version
npm --version
```

배포판 기본 `node`가 22보다 낮으면 NodeSource, nvm, asdf 같은 방식으로
Node.js 22를 설치한 뒤 진행합니다. Docker Compose 경로는 `node:22-alpine`을
사용합니다.

Python 가상환경을 만들고 백엔드 의존성을 설치합니다. 기존 `.venv`가 깨져
있거나 Python symlink가 사라졌다면 지우고 다시 만듭니다.

```bash
rm -rf .venv
python3 -m venv .venv
. .venv/bin/activate
pip install -e .
pip install build123d
```

프론트엔드 의존성을 설치합니다.

```bash
cd frontend
npm install
cd ..
```

첫 번째 터미널에서 백엔드를 실행합니다.

```bash
. .venv/bin/activate
cd backend
uvicorn main:app --host 127.0.0.1 --port 8000 --reload
```

다른 터미널에서 백엔드 상태를 확인합니다.

```bash
curl http://127.0.0.1:8000/health
```

두 번째 터미널에서 프론트엔드를 실행합니다.

```bash
cd frontend
npm run dev
```

브라우저에서 `http://localhost:3000`을 엽니다. 백엔드 API는
`http://localhost:8000`에서 동작합니다.

백엔드 단위 테스트는 다음처럼 실행합니다.

```bash
. .venv/bin/activate
python -m unittest discover backend
```

Freeform 모드는 템플릿을 건너뛰고 vision decomposition -> build123d codegen ->
repair/validation 순서로 실행합니다.

```bash
./codex-cad generate --mode freeform \
  --prompt "Create an L bracket 80 mm x 40 mm x 56 mm with slotted holes" \
  --image reference.jpg
```

`--mode` 기본값은 `template`이므로 기존 템플릿 생성 동작은 유지됩니다.
`--visual-check`를 추가하면 STEP/STL 검증 뒤 `iso`, `front`, `top`, `side`
렌더를 vision model에 보내고, major discrepancy가 있으면 최대 2회까지
decomposition patch -> codegen -> repair를 반복합니다.

이미지 단독 mini-eval은 `cad_harness/eval/images/`에 평가 이미지를 넣고
`cad_harness/eval/manifest.json`을 맞춘 뒤 실행합니다.

```bash
. .venv/bin/activate
python cad_harness/eval/run_eval.py --manifest cad_harness/eval/manifest.json
```

eval은 `cad_harness/eval/results/` 아래에 JSON 결과와 PNG contact sheet를
씁니다. 하나라도 실패하면 non-zero exit로 종료하므로 CI gate로 사용할 수
있습니다.

### Optional Docker Compose

```bash
docker compose up --build
```

Docker는 프론트엔드를 `http://localhost:3000`, 백엔드를
`http://localhost:8000`에 띄웁니다. 로컬 Codex CLI 로그인이나 로컬 개발
도구를 함께 쓸 때는 host에서 직접 실행하는 경로가 더 단순합니다.

## Project Overview

`codex-cad`는 로컬 CAD 생성 및 검증 하니스를 제공하는 프로젝트입니다.
텍스트 프롬프트, 업로드한 reference, 이미지+텍스트 chat 요청, 이미지 단독 chat 요청을 받아
재현 가능한 run 폴더를 만들고, 그 안에 생성된 build123d 코드, CAD export,
검증 메타데이터, render 이미지, review 산출물을 저장합니다.

주요 구성은 다음과 같습니다.

- `backend/`: FastAPI API, prompt/spec parsing, 이미지 decomposition,
  build123d 생성, validation, rendering, review, revision, project, export
  workflow.
- `frontend/`: run 생성, reference 기반 chat, render/STL 확인, 버전 비교,
  project 관리를 위한 Next.js UI.
- `cad_harness/`: 로컬 영속 데이터 디렉터리. run은
  `cad_harness/runs/run_###`에 저장되고, session, project, profile, eval
  결과도 이 아래에 저장됩니다.
- `cad_harness/eval/`: 이미지 단독 batch mini-eval harness. 일반
  chat/decomposition/generation 경로를 그대로 재사용하면서 route,
  connectivity, 실제 primitive 품질, round part smoothness, retry, runtime을
  평가합니다.

일반적인 run 흐름은 다음과 같습니다.

1. 사용자가 prompt, reference, 이미지+텍스트, 또는 이미지 단독 chat 요청을 보냅니다.
2. 백엔드는 `template`, `decomposition`, `freeform`, `edit`, `question` 중 하나를 선택합니다.
3. 가능한 경우 `electronics_enclosure`, `pcb_mounting_plate`, `simple_bracket`용
   `design_spec.json`을 만들고, 복잡한 시각 객체는 `decomposition.json`으로 분해합니다.
4. 템플릿이 맞지 않을 때만 제한된 build123d freeform 코드를 사용합니다.
5. generator가 `model.py`를 쓰고 timeout이 걸린 로컬 프로세스로 실행합니다.
6. STEP/STL export를 검증하고 PNG preview render를 생성합니다.
7. report는 run 폴더에 저장되어 inspection, comparison, revision, readiness
   check, project export에 사용됩니다.

성공한 run에서 자주 보는 핵심 파일은 다음과 같습니다.

```text
cad_harness/runs/run_###/
  design_spec.json
  decomposition.json          # 이미지 decomposition run에만 존재
  chat_decision.json          # chat route/raw decision trace가 있으면 존재
  model.py
  freeform_repair_report.json # freeform run에 있으면 repair 요약
  validation_report.json
  run_metadata.json
  exports/model.step
  exports/model.stl
  renders/iso.png
```

Freeform run은 같은 폴더 구조를 사용하되 다음 파일을 추가로 남깁니다.

```text
cad_harness/runs/run_###/
  decomposition.json
  model.py
  attempt_1.py
  attempt_1.log
  freeform_attempts.json
  freeform_repair_report.json
  exports/model.step
  exports/model.stl
```

이 앱은 local-first 구조입니다. 생성 파일과 메타데이터는 `cad_harness/`
아래 디스크에 남습니다. 외부 LLM 사용은 선택 사항이며 provider 환경변수를
명시적으로 설정했을 때만 사용합니다.

자세한 image+text CAD-native workflow는
[`docs/image_text_to_cad_workflow.md`](docs/image_text_to_cad_workflow.md)를,
현재 흐름 감사와 변경 지점은
[`docs/image_text_to_cad_audit.md`](docs/image_text_to_cad_audit.md)를 참고하세요.

## Image + Text CAD Workflow

이 프로젝트는 generic image-to-mesh pipeline이 아닙니다. 이미지와 텍스트는
CAD 의도를 추출하기 위한 입력이고, STEP/STL은 검증 가능한 CAD 생성 결과입니다.

라우팅 정책:

- `template`: `electronics_enclosure`, `pcb_mounting_plate`, `simple_bracket`에 맞는 경우.
- `decomposition`: 복잡한 시각 객체를 이름 있는 subpart와 primitive로 분해하는 경우.
- `freeform`: 템플릿이 맞지 않지만 build123d 코드로 안전하게 표현 가능한 경우.
- `edit`: active run이 있고 사용자가 명확히 기존 run 수정을 요청한 경우.
- `question`: scale, 주요 치수, 제조상 중요한 제약이 빠진 경우.

`/api/chat` JSON 이미지 payload:

```json
{
  "session_id": "session_001",
  "message": "Make this enclosure 80x50x25mm with 2mm walls",
  "active_run_id": null,
  "images": [
    {
      "filename": "front.png",
      "content_type": "image/png",
      "content_base64": "..."
    }
  ]
}
```

지원 확장자는 `.png`, `.jpg`, `.jpeg`, `.webp`입니다. 이미지+텍스트 입력에서는
텍스트 치수가 시각 추정보다 우선합니다. scale이 없으면 질문하거나 명시적
가정/불확실성으로 기록합니다.

### Freeform Mode

Freeform은 고정 템플릿(`electronics_enclosure`, `pcb_mounting_plate`,
`simple_bracket`)으로 표현하기 어려운 형상을 위한 경로입니다.

1. `backend/freeform/decomposer.py`가 prompt, reference image, dimension notes를
   vision-capable LLM에 보내 `decomposition.json`을 만듭니다.
2. `backend/freeform/codegen.py`가 이미지 없이 `decomposition.json`만 사용해
   build123d Python을 생성합니다. 생성 prompt에는 repo의 `build123d==0.11.1`
   및 허용 API cheat sheet가 포함됩니다.
3. `backend/freeform/repair.py`가 기존 sandbox 실행, STEP/STL export, validation
   report, render 생성 경로를 재사용합니다. 실패하면 최대 4회까지
   `attempt_N.py`와 `attempt_N.log`를 남기며 최소 수정 repair를 요청합니다.

LLM 설정은 기존 provider 환경변수를 재사용합니다.

```bash
export LLM_PROVIDER=openai
export LLM_BASE_URL=https://api.openai.com/v1
export LLM_API_KEY=...
export LLM_MODEL=...
export LLM_VISION_MODEL=... # 생략 시 LLM_MODEL 사용
```

제한사항:

- 이미지 픽셀에서 자동 치수 추정/photogrammetry는 하지 않습니다. 치수는 사용자
  텍스트 또는 명시적으로 기록된 assumption에서만 옵니다.
- Stage B codegen은 이미지에 접근하지 않으므로 `decomposition.json` 검토가
  가능한 중간 계약입니다.
- Freeform run은 decomposition call, codegen call, repair call(실패 시)이
  발생할 수 있어 템플릿 모드보다 LLM 비용이 큽니다. `--visual-check`는 추가로
  약 1-3회의 vision call을 사용합니다.

`/api/generate-with-references`는 multipart form data로 `prompt`,
`reference_metadata_json`, `references`, `part_type_hint`, `spec_builder_mode`,
`analyze_references`를 받습니다. 업로드된 reference는 run 폴더에 보존되고
`references.json` 및 `design_spec.references`에 추적됩니다.

## What works now

- Manufacturing config JSON saved locally.
- Rule-based prompt to `design_spec.json` generation.
- Optional LLM-backed `design_spec.json` generation with schema validation and rule-based fallback.
- Template-based build123d generation for electronics enclosures, PCB mounting plates, and simple L brackets.
- Per-run folders under `cad_harness/runs/run_###`.
- Local execution of generated `model.py` with a timeout.
- STEP/STL export checks and validation report JSON.
- Static PNG render previews for iso, top, front, right, and side views.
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
- Basic Next.js GUI with config, prompt generation, run detail, downloads, render previews, generated code display, and STL viewer.
- STL viewer controls for transparency, opacity, section clipping by X/Y/Z axis, section position, camera reset, part selection, and exploded base/lid inspection.

## Local backend setup

```bash
cd codex-cad
rm -rf .venv
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
cd backend
uvicorn main:app --reload --port 8000
```

Open `http://localhost:8000/health` to verify the backend.

This repo pins `build123d==0.11.1`, which has wheels for the Python 3.14
environment used by the current dev harness.

## Local frontend setup

```bash
cd codex-cad/frontend
npm install
npm run dev
```

Open `http://localhost:3000`.

## Docker Compose

```bash
cd codex-cad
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
- `GET /api/config`
- `POST /api/config`
- `POST /api/spec/preview`
- `POST /api/generate`
- `POST /api/generate-with-references`
- `GET /api/runs`
- `GET /api/runs/{run_id}`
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

Codex CLI can be used through an existing ChatGPT/Codex login without setting
`LLM_API_KEY`:

```bash
codex login
export LLM_PROVIDER=codex_cli
export CODEX_CLI_COMMAND=codex
export CODEX_CLI_MODEL=gpt-5.1-codex-mini  # optional
export LLM_TIMEOUT_SECONDS=180
```

The Codex CLI provider invokes `codex exec` in ephemeral, read-only mode and
forwards every reference image with `--image`. Run the backend directly on the
host so it can access the installed CLI and `~/.codex` login. A Docker backend
needs the Codex binary and login directory explicitly mounted into the
container, so host execution is the simpler supported setup.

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

The LLM spec builder accepts optional image paths and sends them through a
vision-capable OpenAI-compatible provider. Its system prompt includes template,
edit, freeform, and clarification examples; the current builder stage accepts a
`new_design` template response while preserving compatibility with the older
direct design-spec JSON response.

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

## Chat sessions

`POST /api/chat` accepts a session-scoped CAD message and optionally creates a
new run. Session history is stored at
`cad_harness/sessions/{session_id}/messages.json`. Geometry-changing assistant
messages include the new `run_id`; edits also include `source_run_id` and a
saved comparison link.

```json
{
  "session_id": "demo_session",
  "message": "Create an 80x50x25 mm ESP32 enclosure",
  "images": [
    {
      "filename": "reference.png",
      "content_type": "image/png",
      "content_base64": "..."
    }
  ],
  "active_run_id": null
}
```

For a revision, send the current run as `active_run_id`. Images support PNG,
JPEG, and WebP and use the same 10 MB per-file limit as run references.

The `/chat` page presents chat and 3D preview side-by-side. Run-producing
assistant messages include render previews, version switching, STL/STEP
downloads, and parent comparison context. The quick-edit panel is generated
from the active run's editable spec schema and always creates a new run.

Freeform responses are AST-validated before execution. Generated code may only
import `build123d` and `math`, must assign `result`, and cannot perform file I/O,
network, subprocess, dynamic execution, or builtin-introspection calls. The
harness owns export and keeps each failed/repaired source attempt in the run
folder.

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

From the Run Detail page, use the **Reference Analysis** section: pick mode (Rule-based or LLM Vision), toggle **Apply hints to design_spec**, and click **Analyze References**. LLM Vision uses the OpenAI-compatible provider configured by `LLM_BASE_URL`, `LLM_API_KEY`, and `LLM_MODEL`; image files are sent as base64 data URLs. Invalid JSON is retried once, then analysis falls back to the rule-based analyzer.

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

- Chat-oriented multimodal design and revision flow.
- LLM-backed spec suggestion generation (`LLMSpecSuggester` placeholder is wired but disabled).
- Drawing/OCR dimension extraction.
- More confident `design_spec` update suggestions backed by detected geometry.

## Notes

The default prompt parser is intentionally simple and lives alongside the optional LLM builder in `backend/spec_builder.py`. CAD templates live in `backend/cad_templates/`; each module exposes `generate_model_code(design_spec, manufacturing_config)`.

Generated Python is executed only from its run folder, run IDs are sanitized, and execution is time-limited. This is still a local development harness and should not be exposed on a network.
