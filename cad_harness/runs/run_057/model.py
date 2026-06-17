"""Generated build123d simple L bracket model."""

from pathlib import Path

from build123d import *


PARAMETERS = {'project_name': 'simple_bracket',
 'unit': 'mm',
 'part_type': 'simple_bracket',
 'requirements': {'base_size_mm': [50.0, 30.0, 4.0],
                  'vertical_size_mm': [50.0, 40.0, 4.0],
                  'thickness_mm': 4.0,
                  'corner_radius_mm': 2.0,
                  'mounting_holes': {'enabled': False,
                                     'screw': 'M3',
                                     'count': 0,
                                     'diameter_mm': 3.2,
                                     'offset_from_edges_mm': 6.0},
                  'base_mounting_holes': {'enabled': False,
                                          'screw': 'M3',
                                          'count': 0,
                                          'diameter_mm': 3.2,
                                          'offset_from_edges_mm': 6.0},
                  'vertical_mounting_holes': {'enabled': False,
                                              'screw': 'M3',
                                              'count': 0,
                                              'diameter_mm': 3.2,
                                              'offset_from_edges_mm': 6.0}},
 'constraints': {'manufacturing': 'FDM_3D_printing', 'avoid_supports': True},
 'source_mode': 'text',
 'assumptions': [],
 'uncertainties': [],
 'reference_hints': {},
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
    base_mounting = req.get("base_mounting_holes", {})
    vertical_mounting = req.get("vertical_mounting_holes", {})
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
