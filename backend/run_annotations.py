import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


CANDIDATE_STATUSES = {"none", "candidate", "rejected", "final"}
MAX_TAGS = 20
MAX_NOTES_LENGTH = 5000
MAX_DISPLAY_NAME_LENGTH = 120
TAG_PATTERN = re.compile(r"[^a-z0-9._-]+")


def default_annotation(run_id: str) -> dict[str, Any]:
    now = _now()
    return {
        "run_id": run_id,
        "display_name": "",
        "tags": [],
        "notes": "",
        "favorite": False,
        "archived": False,
        "candidate_status": "none",
        "created_at": now,
        "updated_at": now,
    }


def read_annotations(run_dir: Path, run_id: str | None = None) -> dict[str, Any]:
    run_id = run_id or run_dir.name
    path = run_dir / "run_annotations.json"
    if not path.exists():
        return default_annotation(run_id)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return default_annotation(run_id)
    if not isinstance(data, dict):
        return default_annotation(run_id)
    base = default_annotation(run_id)
    base.update({key: value for key, value in data.items() if key in base})
    try:
        return validate_annotation(base, existing=base)
    except ValueError:
        return default_annotation(run_id)


def write_annotations(run_dir: Path, patch: dict[str, Any], run_id: str | None = None) -> dict[str, Any]:
    run_id = run_id or run_dir.name
    existing = read_annotations(run_dir, run_id)
    merged = validate_annotation({**existing, **patch, "run_id": run_id}, existing=existing)
    path = run_dir / "run_annotations.json"
    path.write_text(json.dumps(merged, indent=2), encoding="utf-8")
    return merged


def normalize_tags(tags: Any) -> list[str]:
    if tags is None:
        return []
    if not isinstance(tags, list):
        raise ValueError("tags must be a list.")
    normalized: list[str] = []
    for raw in tags:
        tag = TAG_PATTERN.sub("-", str(raw).strip().lower()).strip("-")
        if tag and tag not in normalized:
            normalized.append(tag)
        if len(normalized) > MAX_TAGS:
            raise ValueError(f"tags may contain at most {MAX_TAGS} items.")
    return normalized


def validate_annotation(data: dict[str, Any], existing: dict[str, Any] | None = None) -> dict[str, Any]:
    existing = existing or default_annotation(str(data.get("run_id") or ""))
    display_name = str(data.get("display_name") or "").strip()
    if len(display_name) > MAX_DISPLAY_NAME_LENGTH:
        raise ValueError(f"display_name must be {MAX_DISPLAY_NAME_LENGTH} characters or fewer.")
    notes = str(data.get("notes") or "")
    if len(notes) > MAX_NOTES_LENGTH:
        raise ValueError(f"notes must be {MAX_NOTES_LENGTH} characters or fewer.")
    candidate_status = str(data.get("candidate_status") or "none")
    if candidate_status not in CANDIDATE_STATUSES:
        raise ValueError("candidate_status must be one of: none, candidate, rejected, final.")
    created_at = str(data.get("created_at") or existing.get("created_at") or _now())
    return {
        "run_id": str(data.get("run_id") or existing.get("run_id")),
        "display_name": display_name,
        "tags": normalize_tags(data.get("tags")),
        "notes": notes,
        "favorite": bool(data.get("favorite", False)),
        "archived": bool(data.get("archived", False)),
        "candidate_status": candidate_status,
        "created_at": created_at,
        "updated_at": _now(),
    }


def annotation_search_text(annotation: dict[str, Any]) -> str:
    return " ".join(
        [
            str(annotation.get("display_name") or ""),
            str(annotation.get("notes") or ""),
            " ".join(annotation.get("tags") or []),
            str(annotation.get("candidate_status") or ""),
        ]
    ).lower()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()
