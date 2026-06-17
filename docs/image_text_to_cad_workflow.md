# Image + Text to CAD Workflow

## Architecture

The harness stays CAD-native. Images and text are converted into structured CAD intent, not a mesh-first artifact:

1. Parse request text and uploaded image references.
2. Select a route: `template`, `decomposition`, `freeform`, `edit`, or `question`.
3. Prefer a template-compatible `design_spec.json` for known parts.
4. Use decomposition JSON for visually complex objects.
5. Use freeform build123d only when templates do not fit.
6. Validate generated STEP/STL and attach render previews when possible.
7. Preserve traceability in the run folder.

## Routes

`template`
: Used for `electronics_enclosure`, `pcb_mounting_plate`, and `simple_bracket`. Text dimensions override visual estimates.

`decomposition`
: Used for complex visual objects that can be represented as named CAD subparts. The master artifact is `decomposition.json`, then build123d code is generated from it.

`freeform`
: Used for non-template CAD operations where the model can still be expressed as safe build123d code assigned to `result`.

`edit`
: Used only when an active run exists and the user clearly asks to modify it.

`question`
: Used when critical dimensions or scale are missing and a safe assumption would be misleading.

## `/api/chat` Image Payload

`POST /api/chat` accepts JSON:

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

Supported chat image extensions are `.png`, `.jpg`, `.jpeg`, and `.webp`. Empty files, invalid base64, unsupported extensions, and oversized files are rejected before generation.

## `/api/generate-with-references`

`POST /api/generate-with-references` accepts multipart form data:

- `prompt`: text prompt.
- `part_type_hint`: optional template hint.
- `spec_builder_mode`: `rule_based`, `llm`, or `llm_with_fallback`.
- `reference_metadata_json`: optional JSON metadata for uploads.
- `references`: one or more uploaded files.
- `analyze_references`: optional rule-based reference analysis.

References are copied into each run and summarized in `references.json`.

## Traceability Artifacts

Generated runs may include:

- `design_spec.json`
- `decomposition.json`
- `chat_decision.json`
- `raw_llm_spec_output.txt`
- `raw_decomposition_output.txt`
- `decomposition_repair_attempts.json`
- `freeform_attempt_1.py`, `freeform_attempt_2.py`, `freeform_attempt_3.py`
- `freeform_repair_report.json`
- `validation_report.json`
- `model.py`
- `exports/model.step`
- `exports/model.stl`
- `renders/*.png`

## Validation and Repair

Template runs validate the normalized `design_spec.json`, generated exports, STL readability, expected bounding box, and manufacturing warnings.

Decomposition runs validate schema, part connectivity, supported primitives, positive sizes, parent references, overlap, and anchor scale. Invalid LLM decompositions get one JSON-only repair attempt before fallback.

Freeform runs validate Python AST safety before execution. Imports are limited to `build123d` and `math`; file, network, subprocess, environment, dunder, and dynamic built-in access are rejected. Execution runs with a timeout and up to two repair attempts.

## Limitations

- Single-view images do not provide exact scale, depth, or hidden geometry.
- Decomposition is a coarse CAD intent format, not a detailed reverse-engineering tool.
- STL watertightness is not deeply mesh-analyzed yet; invalid/unreadable STL exports fail validation.
- Freeform code is constrained but should still be treated as generated code and run only inside the harness workflow.

## Example Prompts

- `Make an ESP32 enclosure, outer size 80x50x25mm, 2mm wall, four M3 corner holes.`
- `Use this photo as a visual reference. The width is 60mm; ask before assuming depth.`
- `Make this PCB mounting plate for a 70x45mm board with four M3 holes.`
- `This is a new bracket from the attached image. Base is 70x30x5mm.`
- `Edit the active run: increase wall thickness to 2.4mm and hole diameter to 5mm.`

## Provider Configuration

The harness supports local and OpenAI-compatible LLM providers through the existing backend environment configuration. Use `spec_builder_mode=llm_with_fallback` for a vision-capable provider with rule-based fallback, and ensure the selected provider supports image inputs when using image+text chat.

## Safety Notes

- Uploaded filenames are sanitized and stored under the harness run/session directories.
- Generated freeform code cannot perform file I/O, network calls, subprocess calls, or import arbitrary modules.
- STEP/STL are outputs, not the master representation.
- Manufacturing readiness should not proceed until assumptions and dimension uncertainties are reviewed.
