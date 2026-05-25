"""Generated build123d electronics enclosure model."""

from pathlib import Path

from build123d import *


PARAMETERS = {'project_name': 'esp32_s3_enclosure',
 'unit': 'mm',
 'part_type': 'electronics_enclosure',
 'requirements': {'outer_size_mm': [80.0, 50.0, 25.0],
                  'wall_thickness_mm': 2.0,
                  'corner_radius_mm': 4.0,
                  'mounting_holes': {'enabled': True,
                                     'screw': 'M3',
                                     'count': 4,
                                     'diameter_mm': 3.2,
                                     'offset_from_edges_mm': 6.0},
                  'cutouts': [{'type': 'rectangular',
                               'name': 'usb_c_front_cutout',
                               'size_mm': [12.0, 6.0],
                               'position': 'front_center'}]},
 'constraints': {'manufacturing': 'FDM_3D_printing', 'avoid_supports': True}}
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
    corner_radius = min(req.get("corner_radius_mm", 0), outer_x / 3, outer_y / 3, outer_z / 3)
    mounting = req.get("mounting_holes", {})
    cutouts = req.get("cutouts", [])

    with BuildPart() as model:
        Box(outer_x, outer_y, outer_z)

        if corner_radius > 0:
            try:
                fillet(model.edges().filter_by(Axis.Z), radius=corner_radius)
            except Exception:
                # Filleting can fail for very small dimensions; keep the base solid usable.
                pass

        inner_x = max(outer_x - 2 * wall, 0.1)
        inner_y = max(outer_y - 2 * wall, 0.1)
        inner_z = max(outer_z - wall, 0.1)
        with Locations((0, 0, wall / 2)):
            Box(inner_x, inner_y, inner_z + 0.2, mode=Mode.SUBTRACT)

        if mounting.get("enabled") and mounting.get("count", 0) >= 4:
            diameter = mounting.get("diameter_mm", 3.2)
            offset = mounting.get("offset_from_edges_mm", 6.0)
            hole_depth = outer_z + 2
            hole_locations = [
                (-outer_x / 2 + offset, -outer_y / 2 + offset, 0),
                (outer_x / 2 - offset, -outer_y / 2 + offset, 0),
                (-outer_x / 2 + offset, outer_y / 2 - offset, 0),
                (outer_x / 2 - offset, outer_y / 2 - offset, 0),
            ]
            with Locations(*hole_locations):
                Cylinder(radius=diameter / 2, height=hole_depth, mode=Mode.SUBTRACT)

        for cutout in cutouts:
            if cutout.get("type") == "rectangular" and cutout.get("position") == "front_center":
                cutout_w, cutout_h = cutout.get("size_mm", [12, 6])
                with Locations((0, -outer_y / 2, 0)):
                    Box(cutout_w, wall + 2, cutout_h, mode=Mode.SUBTRACT)

    return model.part


def export_model(model, output_dir):
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    export_step(model, output / "model.step")
    export_stl(model, output / "model.stl")


if __name__ == "__main__":
    model = generate_model(PARAMETERS)
    export_model(model, "./exports")
