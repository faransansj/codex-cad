import pprint
from typing import Any


def generate_model_code(design_spec: dict[str, Any], manufacturing_config: dict[str, Any]) -> str:
    params_literal = pprint.pformat(design_spec, sort_dicts=False, width=100)
    config_literal = pprint.pformat(manufacturing_config, sort_dicts=False, width=100)
    return f'''"""Generated build123d PCB mounting plate model."""

from pathlib import Path

from build123d import *


PARAMETERS = {params_literal}
MANUFACTURING_CONFIG = {config_literal}


def generate_model(params):
    req = params["requirements"]
    width, depth, thickness = req["outer_size_mm"]
    corner_radius = min(req.get("corner_radius_mm", 0), width / 3, depth / 3, thickness / 2)
    mounting = req.get("mounting_holes", {{}})

    with BuildPart() as model:
        Box(width, depth, thickness)

        if corner_radius > 0:
            try:
                fillet(model.edges().filter_by(Axis.Z), radius=corner_radius)
            except Exception:
                pass

        if mounting.get("enabled") and mounting.get("count", 0) >= 4:
            diameter = mounting.get("diameter_mm", 3.2)
            offset = mounting.get("offset_from_edges_mm", 5.0)
            hole_depth = thickness + 2
            hole_locations = [
                (-width / 2 + offset, -depth / 2 + offset, 0),
                (width / 2 - offset, -depth / 2 + offset, 0),
                (-width / 2 + offset, depth / 2 - offset, 0),
                (width / 2 - offset, depth / 2 - offset, 0),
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

