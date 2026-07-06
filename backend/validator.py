import json
import math
import struct
import subprocess
import sys
from pathlib import Path
from typing import Any


EXPORT_FILES = [
    "model.step",
    "model.stl",
    "full_model.step",
    "full_model.stl",
    "base.step",
    "base.stl",
    "lid.step",
    "lid.stl",
]


def _file_info(path: Path) -> dict[str, Any]:
    return {"exists": path.exists(), "size_bytes": path.stat().st_size if path.exists() else 0}


def _read_stl_bbox(stl_path: Path) -> list[float] | None:
    if not stl_path.exists() or stl_path.stat().st_size <= 0:
        return None

    data = stl_path.read_bytes()
    if len(data) >= 84:
        triangle_count = struct.unpack("<I", data[80:84])[0]
        expected_size = 84 + triangle_count * 50
        if expected_size == len(data):
            mins = [math.inf, math.inf, math.inf]
            maxs = [-math.inf, -math.inf, -math.inf]
            offset = 84
            for _ in range(triangle_count):
                offset += 12
                for _vertex in range(3):
                    x, y, z = struct.unpack("<fff", data[offset : offset + 12])
                    offset += 12
                    mins[0] = min(mins[0], x)
                    mins[1] = min(mins[1], y)
                    mins[2] = min(mins[2], z)
                    maxs[0] = max(maxs[0], x)
                    maxs[1] = max(maxs[1], y)
                    maxs[2] = max(maxs[2], z)
                offset += 2
            if all(math.isfinite(v) for v in mins + maxs):
                return [maxs[i] - mins[i] for i in range(3)]

    vertices: list[tuple[float, float, float]] = []
    try:
        for line in data.decode("utf-8", errors="ignore").splitlines():
            stripped = line.strip()
            if stripped.startswith("vertex "):
                _, x, y, z = stripped.split()
                vertices.append((float(x), float(y), float(z)))
    except ValueError:
        return None

    if not vertices:
        return None
    return [
        max(vertex[index] for vertex in vertices) - min(vertex[index] for vertex in vertices)
        for index in range(3)
    ]


def validate_run(
    run_id: str,
    run_dir: Path,
    design_spec: dict[str, Any],
    manufacturing_config: dict[str, Any],
    execution: dict[str, Any],
    selected_template: str | None,
    pre_errors: list[str] | None = None,
) -> dict[str, Any]:
    exports_dir = run_dir / "exports"
    step_path = exports_dir / "model.step"
    stl_path = exports_dir / "model.stl"
    step_info = _file_info(step_path)
    stl_info = _file_info(stl_path)
    export_info = {filename: _file_info(exports_dir / filename) for filename in EXPORT_FILES}

    warnings: list[str] = []
    errors: list[str] = list(pre_errors or [])

    execution_skipped = bool(execution.get("skipped"))

    if execution["returncode"] != 0 and not execution_skipped:
        errors.append("Generated model.py failed to execute.")
    if not execution_skipped:
        if not step_info["exists"]:
            errors.append("STEP export was not created.")
        elif step_info["size_bytes"] <= 0:
            errors.append("STEP export is empty.")
        if not stl_info["exists"]:
            errors.append("STL export was not created.")
        elif stl_info["size_bytes"] <= 0:
            errors.append("STL export is empty.")

    part_type = design_spec.get("part_type", "unknown")
    requirements = design_spec.get("requirements", {})
    outer_size = _expected_outer_size(requirements, part_type)
    wall = requirements.get("wall_thickness_mm", requirements.get("base_size_mm", [0, 0, 0])[2] if part_type == "simple_bracket" else 0)
    min_wall = manufacturing_config.get("manufacturing_rules", {}).get("min_wall_thickness_mm", 0)
    if wall and min_wall and wall < min_wall:
        warnings.append(f"Wall thickness {wall} mm is below configured minimum {min_wall} mm.")

    build_volume = manufacturing_config.get("printer_profile", {}).get("build_volume_mm", [0, 0, 0])
    if len(outer_size) == 3 and len(build_volume) == 3:
        for axis, size, volume in zip("XYZ", outer_size, build_volume, strict=False):
            if size > volume:
                warnings.append(f"Model {axis} size {size} mm exceeds printer build volume {volume} mm.")

    bbox = _read_stl_bbox(stl_path)
    volume = _result_volume(run_dir) if execution.get("returncode") == 0 and not execution_skipped else None
    if not execution_skipped and stl_info["exists"] and stl_info["size_bytes"] > 0 and bbox is None:
        errors.append("STL export is invalid or unreadable.")
    if not execution_skipped and execution.get("returncode") == 0:
        if volume is None:
            warnings.append("Generated result volume could not be measured.")
        elif volume <= 0:
            errors.append("Generated result is empty or has non-positive volume.")
    if bbox and len(outer_size) == 3:
        for axis, measured, expected in zip("XYZ", bbox, outer_size, strict=False):
            tolerance = max(1.0, expected * 0.03)
            if abs(measured - expected) > tolerance:
                warnings.append(
                    f"STL bounding box {axis} dimension {measured:.2f} mm differs from expected {expected:.2f} mm."
                )

    report = {
        "status": "success" if not errors else "failed",
        "selected_template": selected_template,
        "part_type": part_type,
        "files": {
            "step_exists": step_info["exists"],
            "stl_exists": stl_info["exists"],
            "step_size_bytes": step_info["size_bytes"],
            "stl_size_bytes": stl_info["size_bytes"],
        },
        "generated_files": _generated_files(run_dir, export_info),
        "parts": _parts(export_info),
        "geometry": {"stl_bounding_box_mm": bbox, "volume_mm3": volume},
        "warnings": warnings,
        "errors": errors,
        "execution": execution,
        "run_id": run_id,
    }
    (run_dir / "validation_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def _expected_outer_size(requirements: dict[str, Any], part_type: str) -> list[float]:
    if part_type == "simple_bracket":
        base = requirements.get("base_size_mm", [0, 0, 0])
        vertical = requirements.get("vertical_size_mm", [0, 0, 0])
        if len(base) == 3 and len(vertical) == 3:
            return [max(base[0], vertical[0]), base[1], base[2] + vertical[1]]
    return requirements.get("outer_size_mm", [0, 0, 0])


def _result_volume(run_dir: Path) -> float | None:
    script = (
        "import contextlib, io, json, runpy\n"
        "buf = io.StringIO()\n"
        "with contextlib.redirect_stdout(buf):\n"
        "    ns = runpy.run_path('model.py')\n"
        "obj = ns.get('result')\n"
        "volume = None\n"
        "if obj is not None:\n"
        "    if hasattr(obj, 'volume'):\n"
        "        value = obj.volume\n"
        "        volume = value() if callable(value) else value\n"
        "    elif hasattr(obj, 'part') and hasattr(obj.part, 'volume'):\n"
        "        value = obj.part.volume\n"
        "        volume = value() if callable(value) else value\n"
        "print(json.dumps({'volume': volume}))\n"
    )
    try:
        completed = subprocess.run(
            [sys.executable, "-c", script],
            cwd=run_dir,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except Exception:
        return None
    if completed.returncode != 0:
        return None
    try:
        return float(json.loads(completed.stdout.strip().splitlines()[-1])["volume"])
    except Exception:
        return None


def _generated_files(run_dir: Path, export_info: dict[str, dict[str, Any]]) -> dict[str, bool]:
    files = {
        filename.replace(".", "_"): info["exists"] and info["size_bytes"] > 0
        for filename, info in export_info.items()
    }
    files["model_py"] = (run_dir / "model.py").exists()
    return files


def _parts(export_info: dict[str, dict[str, Any]]) -> list[dict[str, str]]:
    parts: list[dict[str, str]] = []
    for name in ["base", "lid", "full_model"]:
        stl_name = f"{name}.stl"
        step_name = f"{name}.step"
        if export_info.get(stl_name, {}).get("exists") and export_info.get(step_name, {}).get("exists"):
            parts.append(
                {
                    "name": name,
                    "stl": f"exports/{stl_name}",
                    "step": f"exports/{step_name}",
                }
            )
    return parts
