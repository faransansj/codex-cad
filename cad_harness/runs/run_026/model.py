"""Generated build123d PCB mounting plate model."""

from pathlib import Path

from build123d import *


PARAMETERS = {'project_name': 'pcb_mounting_plate',
 'unit': 'mm',
 'part_type': 'pcb_mounting_plate',
 'requirements': {'outer_size_mm': [60.0, 40.0, 3.0],
                  'board_size_mm': [60.0, 40.0],
                  'thickness_mm': 3.0,
                  'corner_radius_mm': 2.0,
                  'mounting_holes': {'enabled': False,
                                     'screw': 'M3',
                                     'count': 0,
                                     'diameter_mm': 3.2,
                                     'offset_from_edges_mm': 5.0}},
 'constraints': {'manufacturing': 'FDM_3D_printing', 'avoid_supports': True},
 'assumptions': [],
 'uncertainties': [],
 'spec_builder': {'mode': 'rule_based',
                  'provider': None,
                  'validated': True,
                  'fallback_used': False}}
MANUFACTURING_CONFIG = {'printer_profile': {'printer_name': 'Bambu Lab P1P',
                     'technology': 'FDM',
                     'build_volume_mm': [256.0, 256.0, 256.0],
                     'nozzle_diameter_mm': 0.4,
                     'layer_height_mm': 0.2,
                     'material': 'PLA'},
 'manufacturing_rules': {'min_wall_thickness_mm': 1.2,
                         'recommended_wall_thickness_mm': 2.0,
                         'hole_clearance_mm': 0.2,
                         'fit_clearance_mm': 0.3,
                         'overhang_limit_deg': 45.0},
 'hardware_defaults': {'default_screw': 'M3',
                       'm2_clearance_hole_mm': 2.4,
                       'm2_insert_hole_mm': 3.2,
                       'm2_boss_outer_diameter_mm': 5.0,
                       'm25_clearance_hole_mm': 2.9,
                       'm25_insert_hole_mm': 3.8,
                       'm25_boss_outer_diameter_mm': 6.0,
                       'm3_clearance_hole_mm': 3.2,
                       'm3_insert_hole_mm': 4.2,
                       'm3_boss_outer_diameter_mm': 7.0,
                       'm4_clearance_hole_mm': 4.3,
                       'm4_insert_hole_mm': 5.6,
                       'm4_boss_outer_diameter_mm': 9.0,
                       'use_heat_set_inserts': False}}


def generate_model(params):
    req = params["requirements"]
    width, depth, thickness = req["outer_size_mm"]
    corner_radius = min(req.get("corner_radius_mm", 0), width / 3, depth / 3, thickness / 2)
    mounting = req.get("mounting_holes", {})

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
