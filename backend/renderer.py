import math
import os
import struct
import traceback
from pathlib import Path
from typing import Any


RENDER_FILENAMES = {
    "iso": "iso.png",
    "top": "top.png",
    "front": "front.png",
    "right": "right.png",
    "side": "side.png",
    "exploded_iso": "exploded_iso.png",
}

STANDARD_RENDER_FILENAMES = {
    "iso": "iso.png",
    "top": "top.png",
    "front": "front.png",
    "right": "right.png",
    "side": "side.png",
}


def render_run(run_dir: Path) -> dict[str, Any]:
    stl_path = _main_stl_path(run_dir)
    renders_dir = run_dir / "renders"

    if not stl_path.exists() or stl_path.stat().st_size <= 0:
        return {
            "render_status": "failed",
            "renders": {},
            "render_warnings": ["STL file is missing or empty; renders were not generated."],
            "renderer_message": "Missing STL input.",
        }

    try:
        triangles = _read_stl_triangles(stl_path)
        if not triangles:
            raise ValueError("No triangles found in STL.")

        renders_dir.mkdir(parents=True, exist_ok=True)
        renders = {}
        render_warnings: list[str] = []
        for view_name, filename in STANDARD_RENDER_FILENAMES.items():
            _render_view(triangles, renders_dir / filename, view_name)
            renders[view_name] = f"renders/{filename}"

        exploded = _render_exploded_if_available(run_dir, renders_dir)
        if exploded["path"]:
            renders["exploded_iso"] = exploded["path"]
        render_warnings.extend(exploded["warnings"])

        return {
            "render_status": "success" if not render_warnings else "partial",
            "renders": renders,
            "render_warnings": render_warnings,
            "renderer_message": "",
        }
    except Exception as exc:
        return {
            "render_status": "failed",
            "renders": {},
            "render_warnings": [f"Render generation failed: {exc}"],
            "renderer_message": traceback.format_exc(limit=3),
        }


def _main_stl_path(run_dir: Path) -> Path:
    full_model = run_dir / "exports" / "full_model.stl"
    if full_model.exists() and full_model.stat().st_size > 0:
        return full_model
    return run_dir / "exports" / "model.stl"


def _render_exploded_if_available(run_dir: Path, renders_dir: Path) -> dict[str, Any]:
    base_path = run_dir / "exports" / "base.stl"
    lid_path = run_dir / "exports" / "lid.stl"
    if not base_path.exists() or not lid_path.exists():
        return {"path": None, "warnings": []}
    try:
        base_triangles = _read_stl_triangles(base_path)
        lid_triangles = _read_stl_triangles(lid_path)
        if not base_triangles or not lid_triangles:
            raise ValueError("Base or lid STL had no triangles.")
        base_height = _height(base_triangles)
        lid_triangles = _translate_triangles(lid_triangles, dz=max(base_height * 0.45, 12.0))
        _render_view(base_triangles + lid_triangles, renders_dir / "exploded_iso.png", "iso")
        return {"path": "renders/exploded_iso.png", "warnings": []}
    except Exception as exc:
        return {"path": None, "warnings": [f"Exploded render generation failed: {exc}"]}


def _read_stl_triangles(stl_path: Path) -> list[list[tuple[float, float, float]]]:
    data = stl_path.read_bytes()
    if len(data) >= 84:
        triangle_count = struct.unpack("<I", data[80:84])[0]
        expected_size = 84 + triangle_count * 50
        if expected_size == len(data):
            triangles: list[list[tuple[float, float, float]]] = []
            offset = 84
            for _ in range(triangle_count):
                offset += 12
                triangle = []
                for _vertex in range(3):
                    triangle.append(struct.unpack("<fff", data[offset : offset + 12]))
                    offset += 12
                triangles.append(triangle)
                offset += 2
            return triangles
    return _read_ascii_stl_triangles(data)


def _read_ascii_stl_triangles(data: bytes) -> list[list[tuple[float, float, float]]]:
    vertices: list[tuple[float, float, float]] = []
    for line in data.decode("utf-8", errors="ignore").splitlines():
        stripped = line.strip()
        if stripped.startswith("vertex "):
            parts = stripped.split()
            if len(parts) == 4:
                vertices.append((float(parts[1]), float(parts[2]), float(parts[3])))
    return [vertices[index : index + 3] for index in range(0, len(vertices) - 2, 3)]


def _height(triangles: list[list[tuple[float, float, float]]]) -> float:
    zs = [point[2] for triangle in triangles for point in triangle]
    return max(zs) - min(zs)


def _translate_triangles(
    triangles: list[list[tuple[float, float, float]]],
    dz: float,
) -> list[list[tuple[float, float, float]]]:
    return [[(x, y, z + dz) for x, y, z in triangle] for triangle in triangles]


def _render_view(triangles: list[list[tuple[float, float, float]]], output_path: Path, view_name: str) -> None:
    os.environ.setdefault("MPLCONFIGDIR", "/tmp/cad-web-harness-matplotlib")
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection

    points = [point for triangle in triangles for point in triangle]
    xs = [point[0] for point in points]
    ys = [point[1] for point in points]
    zs = [point[2] for point in points]

    fig = plt.figure(figsize=(5.2, 5.2), dpi=140)
    ax = fig.add_subplot(111, projection="3d")
    mesh = Poly3DCollection(
        triangles,
        facecolor="#9bb7ff",
        edgecolor="#2f3a4a",
        linewidths=0.08,
        alpha=0.96,
    )
    ax.add_collection3d(mesh)

    _set_equal_axes(ax, xs, ys, zs)
    elevation, azimuth = _view_angles(view_name)
    ax.view_init(elev=elevation, azim=azimuth)
    ax.set_axis_off()
    ax.set_facecolor("#f6f7f9")
    fig.patch.set_facecolor("#f6f7f9")
    fig.tight_layout(pad=0)
    fig.savefig(output_path, bbox_inches="tight", pad_inches=0.03)
    plt.close(fig)


def _view_angles(view_name: str) -> tuple[float, float]:
    if view_name == "top":
        return 90, -90
    if view_name == "front":
        return 0, -90
    if view_name == "right":
        return 0, 0
    if view_name == "side":
        return 0, 0
    return 28, -45


def _set_equal_axes(ax: Any, xs: list[float], ys: list[float], zs: list[float]) -> None:
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    min_z, max_z = min(zs), max(zs)
    center_x = (min_x + max_x) / 2
    center_y = (min_y + max_y) / 2
    center_z = (min_z + max_z) / 2
    radius = max(max_x - min_x, max_y - min_y, max_z - min_z) / 2
    if radius <= 0 or not math.isfinite(radius):
        radius = 1
    padding = radius * 0.12
    radius += padding
    ax.set_xlim(center_x - radius, center_x + radius)
    ax.set_ylim(center_y - radius, center_y + radius)
    ax.set_zlim(center_z - radius, center_z + radius)
    ax.set_box_aspect((1, 1, 1))
