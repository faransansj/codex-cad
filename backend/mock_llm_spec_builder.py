import json
import sys


def main() -> None:
    _ = sys.stdin.read()
    print(
        json.dumps(
            {
                "part_type": "electronics_enclosure",
                "requirements": {
                    "outer_size_mm": [82.0, 52.0, 26.0],
                    "wall_thickness_mm": 2.0,
                    "corner_radius_mm": 3.0,
                    "lid": {"enabled": True, "thickness_mm": 2.0, "clearance_mm": 0.3},
                    "screw_bosses": {
                        "enabled": True,
                        "outer_diameter_mm": 7.0,
                        "hole_diameter_mm": 3.2,
                        "height_mm": 8.0,
                    },
                    "mounting_holes": {
                        "enabled": True,
                        "diameter_mm": 3.2,
                        "offset_from_edges_mm": [8.0, 8.0],
                    },
                    "cutouts": [
                        {
                            "type": "usb_c",
                            "face": "front",
                            "size_mm": [12.0, 6.0],
                            "offset_mm": [0.0, 6.0],
                        }
                    ],
                },
                "assumptions": ["USB-C cutout uses a placeholder size and should be confirmed."],
                "uncertainties": [
                    {
                        "field": "requirements.cutouts[0].size_mm",
                        "reason": "Prompt requested USB-C but did not provide exact connector dimensions.",
                        "requires_user_confirmation": True,
                    }
                ],
            }
        )
    )


if __name__ == "__main__":
    main()
