import pprint
from typing import Any


def generate_model_code(design_spec: dict[str, Any], manufacturing_config: dict[str, Any]) -> str:
    params_literal = pprint.pformat(design_spec, sort_dicts=False, width=100)
    config_literal = pprint.pformat(manufacturing_config, sort_dicts=False, width=100)
    return f'''"""Generated build123d simple L bracket model."""

from pathlib import Path

from build123d import *


PARAMETERS = {params_literal}
MANUFACTURING_CONFIG = {config_literal}


def _hole_locations(width, span, offset, z_or_y):
    return [
        (-width / 2 + offset, -span / 2 + offset, z_or_y),
        (width / 2 - offset, -span / 2 + offset, z_or_y),
        (-width / 2 + offset, span / 2 - offset, z_or_y),
        (width / 2 - offset, span / 2 - offset, z_or_y),
    ]


def generate_model(params):
    req = params["requirements"]
    base_w, base_d, base_t = req["base_size_mm"]
    vert_w, vert_h, vert_t = req["vertical_size_mm"]
    corner_radius = req.get("corner_radius_mm", 0)
    base_mounting = req.get("base_mounting_holes", {{}})
    vertical_mounting = req.get("vertical_mounting_holes", {{}})
    vertical_y = -base_d / 2 + vert_t / 2

    with BuildPart() as model:
        with Locations((0, 0, base_t / 2)):
            Box(base_w, base_d, base_t)
        with Locations((0, vertical_y, base_t + vert_h / 2)):
            Box(vert_w, vert_t, vert_h)

        if corner_radius > 0:
            radius = min(corner_radius, base_t / 2, vert_t / 2, base_w / 4, base_d / 4, vert_h / 4)
            try:
                fillet(model.edges(), radius=radius)
            except Exception:
                pass

        if base_mounting.get("enabled") and base_mounting.get("count", 0) >= 4:
            diameter = base_mounting.get("diameter_mm", 3.2)
            offset = base_mounting.get("offset_from_edges_mm", 6.0)
            hole_locations = [
                (-base_w / 2 + offset, -base_d / 2 + offset, base_t / 2),
                (base_w / 2 - offset, -base_d / 2 + offset, base_t / 2),
                (-base_w / 2 + offset, base_d / 2 - offset, base_t / 2),
                (base_w / 2 - offset, base_d / 2 - offset, base_t / 2),
            ]
            with Locations(*hole_locations):
                Cylinder(radius=diameter / 2, height=base_t + 2, mode=Mode.SUBTRACT)

        if vertical_mounting.get("enabled") and vertical_mounting.get("count", 0) >= 4:
            diameter = vertical_mounting.get("diameter_mm", 3.2)
            offset = vertical_mounting.get("offset_from_edges_mm", 6.0)
            hole_depth = vert_t + 2
            hole_locations = [
                Location((-vert_w / 2 + offset, vertical_y, base_t + offset), (90, 0, 0)),
                Location((vert_w / 2 - offset, vertical_y, base_t + offset), (90, 0, 0)),
                Location((-vert_w / 2 + offset, vertical_y, base_t + vert_h - offset), (90, 0, 0)),
                Location((vert_w / 2 - offset, vertical_y, base_t + vert_h - offset), (90, 0, 0)),
            ]
            with Locations(*hole_locations):
                Cylinder(radius=diameter / 2, height=hole_depth, mode=Mode.SUBTRACT)

    return model.part


def export_model(model, output_dir):
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    export_step(model, output / "model.step")
    export_stl(model, output / "model.stl")


if __name__ == "__main__":
    model = generate_model(PARAMETERS)
    export_model(model, "./exports")
'''

