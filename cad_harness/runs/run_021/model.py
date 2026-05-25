"""Generated build123d electronics enclosure model."""

import shutil
from pathlib import Path

from build123d import *


PARAMETERS = {'project_name': 'electronics_enclosure',
 'unit': 'mm',
 'part_type': 'electronics_enclosure',
 'requirements': {'outer_size_mm': [80.0, 50.0, 25.0],
                  'wall_thickness_mm': 3.0,
                  'corner_radius_mm': 2.0,
                  'mounting_holes': {'enabled': False,
                                     'screw': 'M3',
                                     'count': 0,
                                     'diameter_mm': 3.2,
                                     'offset_from_edges_mm': 6.0},
                  'lid': {'enabled': True, 'thickness_mm': 2.0, 'clearance_mm': 0.3},
                  'screw_bosses': {'enabled': False,
                                   'outer_diameter_mm': 7.0,
                                   'hole_diameter_mm': 3.2,
                                   'height_mm': 8.0},
                  'cutouts': [{'type': 'usb_c',
                               'face': 'front',
                               'size_mm': [12.0, 6.0],
                               'offset_mm': [0.0, 8.0]}]},
 'constraints': {'manufacturing': 'FDM_3D_printing', 'avoid_supports': True},
 'references': [{'id': 'ref_001',
                 'label': 'case_lid_usb_hole_dimension',
                 'view': 'front',
                 'role': 'geometry_reference'}],
 'reference_hints': {'has_references': True,
                     'analysis_file': 'reference_analysis.json',
                     'suggested_features': [{'feature': 'front_view_reference',
                                             'confidence': 1.0,
                                             'source_reference': 'ref_001'},
                                            {'feature': 'role_geometry_reference',
                                             'confidence': 1.0,
                                             'source_reference': 'ref_001'},
                                            {'feature': 'lid_reference',
                                             'confidence': 0.7,
                                             'source_reference': 'ref_001'},
                                            {'feature': 'enclosure_reference',
                                             'confidence': 0.7,
                                             'source_reference': 'ref_001'},
                                            {'feature': 'possible_mounting_holes',
                                             'confidence': 0.7,
                                             'source_reference': 'ref_001'},
                                            {'feature': 'possible_usb_cutout',
                                             'confidence': 0.7,
                                             'source_reference': 'ref_001'},
                                            {'feature': 'possible_dimension_reference',
                                             'confidence': 0.7,
                                             'source_reference': 'ref_001'}],
                     'dimension_uncertainties': [{'target': 'outer_size_mm',
                                                  'reason': 'No reliable scale was provided in the '
                                                            'image metadata.'}]}}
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
    outer_x, outer_y, outer_z = req["outer_size_mm"]
    wall = req["wall_thickness_mm"]
    lid = req.get("lid", {})
    lid_enabled = lid.get("enabled", True)
    lid_thickness = lid.get("thickness_mm", 2.0 if lid_enabled else 0.0)
    lid_clearance = lid.get("clearance_mm", 0.3)
    base_z = max(outer_z - lid_thickness, wall + 1.0)
    corner_radius = min(req.get("corner_radius_mm", 0), outer_x / 3, outer_y / 3, outer_z / 3)
    mounting = req.get("mounting_holes", {})
    bosses = req.get("screw_bosses", {})
    cutouts = req.get("cutouts", [])

    with BuildPart() as base_model:
        with Locations((0, 0, base_z / 2)):
            Box(outer_x, outer_y, base_z)

        if corner_radius > 0:
            try:
                fillet(base_model.edges().filter_by(Axis.Z), radius=min(corner_radius, base_z / 3))
            except Exception:
                # Filleting can fail for very small dimensions; keep the base solid usable.
                pass

        inner_x = max(outer_x - 2 * wall, 0.1)
        inner_y = max(outer_y - 2 * wall, 0.1)
        inner_z = max(base_z - wall, 0.1)
        with Locations((0, 0, wall + inner_z / 2)):
            Box(inner_x, inner_y, inner_z + 0.2, mode=Mode.SUBTRACT)

        hole_locations = []
        if mounting.get("enabled") and mounting.get("count", 0) >= 4:
            offset = mounting.get("offset_from_edges_mm", 6.0)
            hole_locations = [
                (-outer_x / 2 + offset, -outer_y / 2 + offset),
                (outer_x / 2 - offset, -outer_y / 2 + offset),
                (-outer_x / 2 + offset, outer_y / 2 - offset),
                (outer_x / 2 - offset, outer_y / 2 - offset),
            ]

        if hole_locations and bosses.get("enabled", True):
            boss_outer = bosses.get("outer_diameter_mm", 7.0)
            boss_hole = bosses.get("hole_diameter_mm", mounting.get("diameter_mm", 3.2))
            boss_height = min(bosses.get("height_mm", 8.0), max(base_z - wall, 1.0))
            boss_locations = [(x, y, wall + boss_height / 2) for x, y in hole_locations]
            with Locations(*boss_locations):
                Cylinder(radius=boss_outer / 2, height=boss_height, mode=Mode.ADD)
            with Locations(*boss_locations):
                Cylinder(radius=boss_hole / 2, height=boss_height + 1.0, mode=Mode.SUBTRACT)

        for cutout in cutouts:
            if cutout.get("type") == "rectangular" and cutout.get("position") == "front_center":
                cutout_w, cutout_h = cutout.get("size_mm", [12, 6])
                with Locations((0, -outer_y / 2, wall + cutout_h / 2)):
                    Box(cutout_w, wall + 2, cutout_h, mode=Mode.SUBTRACT)

    base = base_model.part

    with BuildPart() as lid_model:
        with Locations((0, 0, base_z + lid_thickness / 2)):
            Box(outer_x, outer_y, lid_thickness)

        if corner_radius > 0:
            try:
                fillet(lid_model.edges().filter_by(Axis.Z), radius=min(corner_radius, lid_thickness / 2))
            except Exception:
                pass

        lip_height = min(2.0, max(lid_thickness, 0.8))
        lip_x = max(outer_x - 2 * wall - 2 * lid_clearance, 0.1)
        lip_y = max(outer_y - 2 * wall - 2 * lid_clearance, 0.1)
        with Locations((0, 0, base_z - lip_height / 2)):
            Box(lip_x, lip_y, lip_height, mode=Mode.ADD)

        if hole_locations:
            diameter = mounting.get("diameter_mm", 3.2)
            lid_hole_locations = [(x, y, base_z + lid_thickness / 2) for x, y in hole_locations]
            with Locations(*lid_hole_locations):
                Cylinder(radius=diameter / 2, height=lid_thickness + lip_height + 2, mode=Mode.SUBTRACT)

    lid_part = lid_model.part

    with BuildPart() as full_model:
        add(base)
        add(lid_part)

    return {
        "full_model": full_model.part,
        "base": base,
        "lid": lid_part,
    }


def export_model(model_parts, output_dir):
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    export_step(model_parts["full_model"], output / "full_model.step")
    export_stl(model_parts["full_model"], output / "full_model.stl")
    export_step(model_parts["base"], output / "base.step")
    export_stl(model_parts["base"], output / "base.stl")
    export_step(model_parts["lid"], output / "lid.step")
    export_stl(model_parts["lid"], output / "lid.stl")
    shutil.copyfile(output / "full_model.step", output / "model.step")
    shutil.copyfile(output / "full_model.stl", output / "model.stl")


if __name__ == "__main__":
    model_parts = generate_model(PARAMETERS)
    export_model(model_parts, "./exports")
