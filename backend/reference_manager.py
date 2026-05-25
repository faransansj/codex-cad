import json
import re
import shutil
from pathlib import Path
from typing import Any, Iterable


ALLOWED_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".pdf"}
EXTENSION_TO_TYPE = {
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
    ".webp": "image",
    ".pdf": "pdf",
}
ALLOWED_TYPES = {"image", "drawing", "pdf", "sketch", "unknown"}
ALLOWED_VIEWS = {"top", "front", "right", "left", "bottom", "back", "isometric", "section", "unknown"}
ALLOWED_ROLES = {
    "visual_reference",
    "geometry_reference",
    "dimension_reference",
    "manufacturing_reference",
    "inspiration",
    "unknown",
}

MAX_REFERENCE_FILE_SIZE_BYTES = 10 * 1024 * 1024
MAX_REFERENCES_PER_RUN = 12

_FILENAME_SAFE_RE = re.compile(r"[^A-Za-z0-9._-]+")


class ReferenceValidationError(ValueError):
    pass


def sanitize_filename(filename: str) -> str:
    if not filename:
        raise ReferenceValidationError("Empty reference filename.")
    candidate = Path(filename).name
    candidate = candidate.replace("\\", "_")
    if not candidate or candidate in {".", ".."}:
        raise ReferenceValidationError("Invalid reference filename.")
    safe = _FILENAME_SAFE_RE.sub("_", candidate).strip("._-")
    if not safe:
        raise ReferenceValidationError("Reference filename has no usable characters.")
    suffix = Path(safe).suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise ReferenceValidationError(f"Unsupported reference extension: {suffix or '(none)'}")
    stem = Path(safe).stem
    if not stem:
        raise ReferenceValidationError("Reference filename has empty stem.")
    return f"{stem}{suffix}"


def _ensure_unique_name(base_name: str, used: set[str]) -> str:
    if base_name not in used:
        used.add(base_name)
        return base_name
    stem = Path(base_name).stem
    suffix = Path(base_name).suffix
    counter = 1
    while True:
        candidate = f"{stem}_{counter}{suffix}"
        if candidate not in used:
            used.add(candidate)
            return candidate
        counter += 1


def detect_default_type(filename: str) -> str:
    suffix = Path(filename).suffix.lower()
    return EXTENSION_TO_TYPE.get(suffix, "unknown")


def _coerce_metadata_entry(raw: dict[str, Any], filename: str, stored_name: str, index: int) -> dict[str, Any]:
    label = str(raw.get("label") or Path(filename).stem).strip() or Path(filename).stem
    description = str(raw.get("description") or "").strip()
    ref_type = str(raw.get("type") or detect_default_type(filename)).strip().lower() or "unknown"
    view = str(raw.get("view") or "unknown").strip().lower() or "unknown"
    role = str(raw.get("role") or "visual_reference").strip().lower() or "visual_reference"
    if ref_type not in ALLOWED_TYPES:
        ref_type = "unknown"
    if view not in ALLOWED_VIEWS:
        view = "unknown"
    if role not in ALLOWED_ROLES:
        role = "unknown"
    try:
        confidence = float(raw.get("confidence", 1.0))
    except (TypeError, ValueError):
        confidence = 1.0
    confidence = max(0.0, min(1.0, confidence))
    source = str(raw.get("source") or "user_upload").strip() or "user_upload"
    ref_id = str(raw.get("id") or f"ref_{index + 1:03d}").strip() or f"ref_{index + 1:03d}"
    return {
        "id": ref_id,
        "filename": filename,
        "stored_path": f"references/{stored_name}",
        "type": ref_type,
        "label": label,
        "view": view,
        "role": role,
        "description": description,
        "confidence": confidence,
        "source": source,
    }


def parse_reference_metadata(raw_metadata: str | None) -> list[dict[str, Any]]:
    if not raw_metadata:
        return []
    try:
        data = json.loads(raw_metadata)
    except json.JSONDecodeError as exc:
        raise ReferenceValidationError(f"reference_metadata is not valid JSON: {exc}") from exc
    if isinstance(data, dict) and "references" in data:
        data = data["references"]
    if not isinstance(data, list):
        raise ReferenceValidationError("reference_metadata must be a list or {references: [...]}")
    for entry in data:
        if not isinstance(entry, dict):
            raise ReferenceValidationError("Each reference metadata entry must be an object.")
    return data


def save_reference_files(
    run_dir: Path,
    files: Iterable[tuple[str, bytes]],
    metadata_entries: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    file_list = list(files)
    if not file_list:
        return []
    if len(file_list) > MAX_REFERENCES_PER_RUN:
        raise ReferenceValidationError(
            f"Too many references uploaded ({len(file_list)} > {MAX_REFERENCES_PER_RUN})."
        )

    refs_dir = run_dir / "references"
    refs_dir.mkdir(parents=True, exist_ok=True)
    used_names: set[str] = set()
    saved: list[dict[str, Any]] = []
    metadata_entries = metadata_entries or []

    for index, (filename, data) in enumerate(file_list):
        if data is None:
            raise ReferenceValidationError(f"Reference '{filename}' has no data.")
        if len(data) == 0:
            raise ReferenceValidationError(f"Reference '{filename}' is empty.")
        if len(data) > MAX_REFERENCE_FILE_SIZE_BYTES:
            raise ReferenceValidationError(
                f"Reference '{filename}' exceeds max size of {MAX_REFERENCE_FILE_SIZE_BYTES} bytes."
            )
        safe_name = sanitize_filename(filename)
        stored_name = _ensure_unique_name(safe_name, used_names)
        target_path = (refs_dir / stored_name).resolve()
        if refs_dir.resolve() not in target_path.parents:
            raise ReferenceValidationError("Resolved reference path escapes references directory.")
        target_path.write_bytes(data)

        raw_entry = metadata_entries[index] if index < len(metadata_entries) else {}
        if not isinstance(raw_entry, dict):
            raw_entry = {}
        saved.append(_coerce_metadata_entry(raw_entry, filename, stored_name, index))
    return saved


def create_references_json(run_dir: Path, references: list[dict[str, Any]]) -> Path:
    path = run_dir / "references.json"
    payload = {"references": references}
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def read_references(run_dir: Path) -> list[dict[str, Any]]:
    path = run_dir / "references.json"
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []
    refs = data.get("references", []) if isinstance(data, dict) else []
    return refs if isinstance(refs, list) else []


def design_spec_reference_summary(references: list[dict[str, Any]]) -> list[dict[str, Any]]:
    summary: list[dict[str, Any]] = []
    for ref in references:
        summary.append(
            {
                "id": ref.get("id"),
                "label": ref.get("label"),
                "view": ref.get("view"),
                "role": ref.get("role"),
            }
        )
    return summary


def copy_references(source_run_dir: Path, target_run_dir: Path) -> list[dict[str, Any]]:
    src_refs_dir = source_run_dir / "references"
    src_json = source_run_dir / "references.json"
    if not src_refs_dir.exists() and not src_json.exists():
        return []
    target_refs_dir = target_run_dir / "references"
    target_refs_dir.mkdir(parents=True, exist_ok=True)
    if src_refs_dir.exists():
        for entry in src_refs_dir.iterdir():
            if entry.is_file():
                shutil.copy2(entry, target_refs_dir / entry.name)
    references = read_references(source_run_dir)
    if references:
        create_references_json(target_run_dir, references)
    return references


def resolve_reference_file(run_dir: Path, filename: str) -> Path:
    if not filename or filename in {".", ".."} or "/" in filename or "\\" in filename:
        raise ReferenceValidationError("Invalid reference filename.")
    refs_dir = (run_dir / "references").resolve()
    target = (refs_dir / filename).resolve()
    if refs_dir not in target.parents or not target.exists() or not target.is_file():
        raise ReferenceValidationError("Reference file not found.")
    return target
