import base64
import binascii
import copy
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from cad_runner import (
    HARNESS_ROOT,
    create_run_from_spec,
    get_run_dir,
    load_config,
    read_run,
)
from decomposition import create_decomposition_run, image_only_spec_or_decomposition, rescale_decomposition_spec, validate_decomposition
from llm_provider import provider_from_environment
from freeform_runner import create_freeform_run
from reference_manager import MAX_REFERENCE_FILE_SIZE_BYTES, ReferenceValidationError, sanitize_filename
from reviser import plan_revision
from run_comparator import RunComparator
from spec_builder import CAD_ASSISTANT_FEW_SHOTS, CAD_ASSISTANT_SYSTEM_PROMPT, build_design_spec
from spec_editor import DesignSpecEditor, SpecEditorError


SESSIONS_ROOT = HARNESS_ROOT / "sessions"
SESSION_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")


class ChatError(ValueError):
    pass


def process_chat(request: Any) -> dict[str, Any]:
    session_id = _validate_session_id(request.session_id)
    session_dir = SESSIONS_ROOT / session_id
    session_dir.mkdir(parents=True, exist_ok=True)
    messages = _read_messages(session_dir)
    turn_number = len(messages) + 1
    image_files, image_paths = _save_images(session_dir, turn_number, request.images)

    active_run = None
    if request.active_run_id:
        active_run = _read_active_run(request.active_run_id)

    user_message = {
        "id": f"msg_{turn_number:04d}",
        "role": "user",
        "created_at": _now(),
        "content": request.message,
        "images": [
            {
                "filename": item["filename"],
                "stored_path": str(path.relative_to(session_dir)),
                "content_type": item["content_type"],
            }
            for item, path in zip(image_files, image_paths, strict=True)
        ],
        "active_run_id": request.active_run_id,
    }
    messages.append(user_message)
    _write_messages(session_dir, session_id, messages)

    decision, fallback_reason, decision_artifacts = _chat_decision(request.message, image_paths, active_run, messages)
    response = _execute_decision(
        decision,
        request.message,
        active_run,
        image_files,
        request.active_run_id,
        decision_artifacts,
    )
    if fallback_reason:
        response.setdefault("warnings", []).append(fallback_reason)

    assistant_message = {
        "id": f"msg_{turn_number + 1:04d}",
        "role": "assistant",
        "created_at": _now(),
        "content": response["message"],
        "intent": response["intent"],
        "run_id": response.get("run_id"),
        "source_run_id": response.get("source_run_id"),
        "comparison": response.get("comparison"),
        "assumptions": response.get("assumptions", []),
        "uncertainties": response.get("uncertainties", []),
        "warnings": response.get("warnings", []),
        "freeform_code": response.get("freeform_code"),
        "selected_route": response.get("selected_route"),
        "decision_artifacts": response.get("decision_artifacts"),
    }
    messages.append(assistant_message)
    _write_messages(session_dir, session_id, messages)
    return {
        "session_id": session_id,
        "message": assistant_message,
        "run": response.get("run"),
        "history_path": f"cad_harness/sessions/{session_id}/messages.json",
    }


def _chat_decision(
    message: str,
    image_paths: list[Path],
    active_run: dict[str, Any] | None,
    messages: list[dict[str, Any]],
) -> tuple[dict[str, Any], str | None, dict[str, Any]]:
    if image_paths and not message.strip() and active_run is None:
        mode, payload, artifacts = image_only_spec_or_decomposition(
            message or "Image-only CAD request.",
            [str(path) for path in image_paths],
            load_config(),
        )
        if mode == "freeform":
            decision = {
                "intent": "decomposition_freeform",
                "route": "decomposition",
                "decomposition": payload,
                "assumptions": payload.get("assumptions", []),
                "uncertainties": payload.get("uncertainties", []),
            }
            return decision, artifacts.get("fallback_reason"), _decision_artifacts(None, decision, image_paths, artifacts)
        decision = {
            "intent": "new_design",
            "route": "template",
            "design_spec": payload,
            "spec_edits": None,
            "question": None,
            "assumptions": payload.get("assumptions", []),
            "uncertainties": payload.get("uncertainties", []),
        }
        return decision, artifacts.get("fallback_reason"), _decision_artifacts(None, decision, image_paths, artifacts)

    provider = provider_from_environment()
    context = {
        "current_design_spec": active_run.get("design_spec") if active_run else None,
        "recent_messages": [
            {"role": item.get("role"), "content": item.get("content"), "run_id": item.get("run_id")}
            for item in messages[-8:]
        ],
        "user_message": message,
        "image_count": len(image_paths),
        "routing_policy": {
            "image_text": "Fuse images and text. Text dimensions override visual estimates.",
            "active_run": "Use edit only for explicit modification requests; otherwise allow a new image-based design.",
            "master_representation": "CAD templates/decomposition/freeform build123d, not mesh-first STL.",
        },
    }
    prompt = (
        f"{CAD_ASSISTANT_SYSTEM_PROMPT}\n{CAD_ASSISTANT_FEW_SHOTS}\n\n"
        f"Context:\n{json.dumps(context, ensure_ascii=False)}"
    )
    errors: list[str] = []
    for attempt in range(2):
        try:
            retry = "\nPrevious response was invalid. Return valid JSON only." if attempt else ""
            raw = provider.complete(prompt + retry, images=[str(path) for path in image_paths] or None)
            decision = _normalize_decision(_parse_json_object(raw), active_run is not None, message, bool(image_paths))
            return decision, None, _decision_artifacts(raw, decision, image_paths)
        except Exception as exc:
            errors.append(str(exc))
    decision = _fallback_decision(message, active_run, bool(image_paths))
    return decision, f"LLM chat fallback used: {'; '.join(errors)}", _decision_artifacts(None, decision, image_paths, {"errors": errors})


def _execute_decision(
    decision: dict[str, Any],
    message: str,
    active_run: dict[str, Any] | None,
    image_files: list[dict[str, Any]],
    active_run_id: str | None,
    decision_artifacts: dict[str, Any] | None = None,
) -> dict[str, Any]:
    intent = decision["intent"]
    common = {
        "intent": intent,
        "assumptions": decision.get("assumptions", []),
        "uncertainties": decision.get("uncertainties", []),
        "warnings": [],
        "selected_route": decision.get("route") or _route_for_intent(intent),
        "decision_artifacts": decision_artifacts,
    }
    if intent == "question":
        return {**common, "message": decision["question"]}
    if intent == "decomposition_freeform":
        reference_metadata = [
            {
                "id": f"ref_{index + 1:03d}",
                "filename": item["filename"],
                "type": "image",
                "label": Path(item["filename"]).stem,
                "view": "unknown",
                "role": "visual_reference",
                "description": "Uploaded in chat.",
            }
            for index, item in enumerate(image_files)
        ]
        result = create_decomposition_run(
            decision["decomposition"],
            message or "Image-only CAD request.",
            references=reference_metadata or None,
            reference_files=[(item["filename"], item["data"]) for item in image_files] or None,
            metadata={
                "creation_mode": "chat",
                "chat_intent": "image_decomposition",
                "selected_route": common["selected_route"],
                "chat_decision": decision_artifacts,
                "decomposition_artifacts": decision_artifacts,
                "fallback_reason": (decision_artifacts or {}).get("fallback_reason"),
            },
        )
        run = read_run(result["run_id"])
        if result["validation_report"]["status"] != "success":
            common["warnings"].append("Image decomposition CAD generation failed.")
        return {
            **common,
            "message": f"이미지 기반 CAD 버전을 생성했습니다: {result['run_id']}",
            "run_id": result["run_id"],
            "run": run,
        }
    if intent == "freeform":
        provider = provider_from_environment()

        def repair(previous_code: str, stderr: str, attempt: int) -> str:
            prompt = (
                f"{CAD_ASSISTANT_SYSTEM_PROMPT}\n"
                "Repair this freeform build123d code. Return the standard JSON object with "
                "intent=freeform and corrected build123d_code only.\n"
                f"Attempt: {attempt}\nCode:\n{previous_code}\nError:\n{stderr}"
            )
            parsed = _parse_json_object(provider.complete(prompt))
            repaired = parsed.get("build123d_code")
            if not isinstance(repaired, str) or not repaired.strip():
                raise ChatError("Freeform repair response did not contain build123d_code.")
            return repaired

        result = create_freeform_run(
            decision["build123d_code"],
            message,
            decision.get("assumptions", []),
            decision.get("uncertainties", []),
            repair=repair,
            metadata={
                "creation_mode": "chat",
                "chat_intent": "freeform",
                "selected_route": common["selected_route"],
                "chat_decision": decision_artifacts,
            },
        )
        run = read_run(result["run_id"])
        if result["validation_report"]["status"] != "success":
            common["warnings"].append("Freeform generation failed after repair attempts.")
        return {
            **common,
            "message": (
                f"Freeform CAD 버전을 생성했습니다: {result['run_id']}"
                if result["validation_report"]["status"] == "success"
                else f"Freeform 생성에 실패했습니다: {result['run_id']}"
            ),
            "run_id": result["run_id"],
            "run": run,
            "freeform_code": decision["build123d_code"],
        }
    if intent == "edit":
        if not active_run or not active_run_id:
            raise ChatError("An active_run_id is required for edit intent.")
        return {
            **common,
            **_create_edited_run(active_run_id, active_run, message, decision.get("spec_edits")),
        }

    design_spec = decision.get("design_spec")
    reference_metadata = [
        {
            "id": f"ref_{index + 1:03d}",
            "filename": item["filename"],
            "type": "image",
            "label": Path(item["filename"]).stem,
            "view": "unknown",
            "role": "visual_reference",
            "description": "Uploaded in chat.",
        }
        for index, item in enumerate(image_files)
    ]
    reference_payloads = [(item["filename"], item["data"]) for item in image_files]
    if design_spec:
        result = create_run_from_spec(
            copy.deepcopy(design_spec),
            load_config(),
            message,
            metadata={
                "creation_mode": "chat",
                "chat_intent": "new_design",
                "selected_route": common["selected_route"],
                "chat_decision": decision_artifacts,
            },
            references=reference_metadata or None,
            reference_files=reference_payloads or None,
        )
    else:
        fallback_spec = build_design_spec(message or "Image-based CAD request.", load_config(), mode="rule_based")
        result = create_run_from_spec(
            fallback_spec,
            load_config(),
            message or "Image-based CAD request.",
            metadata={
                "creation_mode": "chat",
                "chat_intent": "rule_based_fallback",
                "selected_route": common["selected_route"],
                "chat_decision": decision_artifacts,
            },
            references=reference_metadata or None,
            reference_files=reference_payloads or None,
        )
    run = read_run(result["run_id"])
    return {
        **common,
        "message": f"새 CAD 버전을 생성했습니다: {result['run_id']}",
        "run_id": result["run_id"],
        "run": run,
    }


def _create_edited_run(
    source_run_id: str,
    source_run: dict[str, Any],
    message: str,
    spec_edits: list[dict[str, Any]] | None,
) -> dict[str, Any]:
    source_run_dir = get_run_dir(source_run_id)
    if source_run.get("design_spec", {}).get("part_type") == "freeform_decomposition" and spec_edits:
        anchor_edit = next((edit for edit in spec_edits if edit.get("path") == "requirements.anchor_length_mm"), None)
        if anchor_edit:
            revised_spec = rescale_decomposition_spec(source_run["design_spec"], float(anchor_edit["value"]))
            result = create_decomposition_run(
                revised_spec["requirements"]["decomposition"],
                source_run.get("prompt") or message,
                metadata={
                    "creation_mode": "chat_revision",
                    "created_from": source_run_id,
                    "chat_instruction": message,
                },
                copy_assets_from_run_dir=source_run_dir,
            )
            new_run_id = result["run_id"]
            new_run_dir = get_run_dir(new_run_id)
            comparison = RunComparator(source_run_id, source_run_dir, new_run_id, new_run_dir).compare()
            comparison_path = RunComparator(source_run_id, source_run_dir, new_run_id, new_run_dir).save_to_target(comparison)
            return {
                "message": f"요청한 변경을 적용해 새 버전을 생성했습니다: {new_run_id}",
                "run_id": new_run_id,
                "source_run_id": source_run_id,
                "comparison": {
                    "path": str(comparison_path.relative_to(new_run_dir)),
                    "summary": comparison.get("summary"),
                    "design_changes": comparison.get("design_changes", []),
                },
                "run": read_run(new_run_id),
            }
    if spec_edits:
        editor = DesignSpecEditor(source_run_id, source_run_dir)
        try:
            revised_spec, validation = editor.apply_edits_to_copy(spec_edits)
        except SpecEditorError as exc:
            raise ChatError(str(exc)) from exc
        changes = validation.get("diff", [])
    else:
        revision_plan, revised_spec = plan_revision(
            source_run_id,
            source_run_dir,
            mode="rule_based",
            user_instruction=message,
        )
        changes = revision_plan.get("changes", [])
    if not changes:
        raise ChatError("The requested edit did not produce a supported geometry change.")

    result = create_run_from_spec(
        revised_spec,
        source_run["manufacturing_config"],
        source_run.get("prompt") or message,
        metadata={
            "creation_mode": "chat_revision",
            "created_from": source_run_id,
            "chat_instruction": message,
        },
        copy_assets_from_run_dir=source_run_dir,
    )
    new_run_id = result["run_id"]
    new_run_dir = get_run_dir(new_run_id)
    comparison = RunComparator(source_run_id, source_run_dir, new_run_id, new_run_dir).compare()
    comparison_path = RunComparator(source_run_id, source_run_dir, new_run_id, new_run_dir).save_to_target(comparison)
    return {
        "message": f"요청한 변경을 적용해 새 버전을 생성했습니다: {new_run_id}",
        "run_id": new_run_id,
        "source_run_id": source_run_id,
        "comparison": {
            "path": str(comparison_path.relative_to(new_run_dir)),
            "summary": comparison.get("summary"),
            "design_changes": comparison.get("design_changes", []),
        },
        "run": read_run(new_run_id),
    }


def _fallback_decision(message: str, active_run: dict[str, Any] | None, has_images: bool = False) -> dict[str, Any]:
    return {
        "intent": "edit" if active_run and _looks_like_edit(message) and not has_images else "new_design",
        "route": "edit" if active_run and _looks_like_edit(message) and not has_images else "template",
        "design_spec": None,
        "spec_edits": None,
        "question": None,
        "assumptions": [],
        "uncertainties": [],
    }


def _normalize_decision(parsed: dict[str, Any], has_active_run: bool, message: str = "", has_images: bool = False) -> dict[str, Any]:
    intent = parsed.get("intent")
    if intent not in {"new_design", "edit", "freeform", "question", "decomposition_freeform"}:
        raise ChatError("Invalid chat intent.")
    if intent == "new_design" and not isinstance(parsed.get("design_spec"), dict):
        raise ChatError("new_design intent requires design_spec.")
    if intent == "edit":
        if not has_active_run:
            raise ChatError("edit intent requires an active run.")
        if not _looks_like_edit(message) and has_images:
            raise ChatError("edit intent with images requires an explicit edit instruction.")
        edits = parsed.get("spec_edits")
        if not isinstance(edits, list) or not edits:
            raise ChatError("edit intent requires spec_edits.")
        for edit in edits:
            if not isinstance(edit, dict) or not isinstance(edit.get("path"), str) or "value" not in edit:
                raise ChatError("Each spec edit requires path and value.")
    if intent == "question" and not str(parsed.get("question") or "").strip():
        raise ChatError("question intent requires question text.")
    if intent == "freeform" and not str(parsed.get("build123d_code") or "").strip():
        raise ChatError("freeform intent requires build123d_code.")
    if intent == "decomposition_freeform" and not isinstance(parsed.get("decomposition"), dict):
        raise ChatError("decomposition_freeform intent requires decomposition.")
    if intent == "decomposition_freeform":
        parsed["decomposition"] = validate_decomposition(parsed["decomposition"])
    parsed["assumptions"] = _string_list(parsed.get("assumptions"))
    parsed["uncertainties"] = _string_list(parsed.get("uncertainties"))
    parsed["route"] = parsed.get("route") if parsed.get("route") in {"template", "decomposition", "freeform", "edit", "question"} else _route_for_intent(intent)
    if isinstance(parsed.get("design_spec"), dict):
        parsed["design_spec"].setdefault("source_mode", "image_text" if has_images and message.strip() else ("image" if has_images else "text"))
        parsed["design_spec"].setdefault("assumptions", parsed["assumptions"])
        parsed["design_spec"].setdefault("uncertainties", parsed["uncertainties"])
        parsed["design_spec"].setdefault("reference_hints", parsed.get("reference_hints") or {})
    return parsed


def _route_for_intent(intent: str) -> str:
    return {
        "new_design": "template",
        "decomposition_freeform": "decomposition",
        "freeform": "freeform",
        "edit": "edit",
        "question": "question",
    }.get(intent, "question")


def _looks_like_edit(message: str) -> bool:
    text = message.lower()
    edit_terms = [
        "edit",
        "modify",
        "change",
        "update",
        "revise",
        "increase",
        "decrease",
        "make it",
        "키워",
        "줄여",
        "바꿔",
        "수정",
        "변경",
        "두껍",
        "얇",
        "추가",
        "삭제",
    ]
    new_terms = ["new", "새", "새로", "다른", "from this image", "이 사진으로 새"]
    return any(term in text for term in edit_terms) and not any(term in text for term in new_terms)


def _decision_artifacts(
    raw_output: str | None,
    decision: dict[str, Any],
    image_paths: list[Path],
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "created_at": _now(),
        "raw_llm_output": raw_output,
        "normalized_decision": {
            key: value
            for key, value in decision.items()
            if key not in {"build123d_code"}
        },
        "assumptions": decision.get("assumptions", []),
        "uncertainties": decision.get("uncertainties", []),
        "image_filenames": [path.name for path in image_paths],
        "selected_route": decision.get("route") or _route_for_intent(decision.get("intent", "")),
        **(extra or {}),
    }


def _parse_json_object(raw: str) -> dict[str, Any]:
    text = raw.strip()
    if text.startswith("```"):
        lines = text.splitlines()[1:]
        if lines and lines[-1].strip() == "```":
            lines.pop()
        text = "\n".join(lines)
    parsed = json.loads(text)
    if not isinstance(parsed, dict):
        raise ChatError("LLM response must be a JSON object.")
    return parsed


def _save_images(session_dir: Path, turn_number: int, images: list[Any]) -> tuple[list[dict[str, Any]], list[Path]]:
    if not images:
        return [], []
    turn_dir = session_dir / "uploads" / f"turn_{turn_number:04d}"
    turn_dir.mkdir(parents=True, exist_ok=True)
    files: list[dict[str, Any]] = []
    paths: list[Path] = []
    for image in images:
        try:
            filename = sanitize_filename(image.filename)
        except ReferenceValidationError as exc:
            raise ChatError(str(exc)) from exc
        if Path(filename).suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"}:
            raise ChatError(f"Unsupported chat image: {filename}")
        try:
            data = base64.b64decode(image.content_base64, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ChatError(f"Invalid base64 image data for {filename}.") from exc
        if not data or len(data) > MAX_REFERENCE_FILE_SIZE_BYTES:
            raise ChatError(f"Chat image {filename} is empty or exceeds the size limit.")
        path = turn_dir / filename
        path.write_bytes(data)
        files.append({"filename": filename, "content_type": image.content_type, "data": data})
        paths.append(path)
    return files, paths


def _read_active_run(run_id: str) -> dict[str, Any]:
    run_dir = get_run_dir(run_id)
    if not run_dir.exists():
        raise ChatError("Active run not found.")
    return read_run(run_id)


def _validate_session_id(session_id: str) -> str:
    if not SESSION_ID_PATTERN.fullmatch(session_id):
        raise ChatError("Invalid session_id. Use 1-64 letters, numbers, underscores, or hyphens.")
    return session_id


def _read_messages(session_dir: Path) -> list[dict[str, Any]]:
    path = session_dir / "messages.json"
    if not path.exists():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ChatError("Session messages.json is invalid.") from exc
    messages = payload.get("messages", []) if isinstance(payload, dict) else []
    if not isinstance(messages, list):
        raise ChatError("Session messages.json has an invalid messages field.")
    return messages


def _write_messages(session_dir: Path, session_id: str, messages: list[dict[str, Any]]) -> None:
    path = session_dir / "messages.json"
    temp = session_dir / "messages.json.tmp"
    temp.write_text(
        json.dumps(
            {"session_id": session_id, "updated_at": _now(), "messages": messages},
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    temp.replace(path)


def _string_list(value: Any) -> list[str]:
    return [str(item) for item in value] if isinstance(value, list) else []


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()
