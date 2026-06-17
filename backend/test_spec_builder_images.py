import json
import unittest
from unittest.mock import patch

from schemas import ManufacturingConfig
from spec_builder import CAD_ASSISTANT_FEW_SHOTS, LLMSpecBuilder, SpecBuilderError


class FakeProvider:
    warnings = []

    def __init__(self, response):
        self.response = response
        self.images = None
        self.prompt = None

    def complete(self, prompt, images=None):
        self.prompt = prompt
        self.images = images
        return json.dumps(self.response)


class LLMSpecBuilderImageTests(unittest.TestCase):
    def test_images_and_few_shots_are_sent_to_provider(self):
        provider = FakeProvider(
            {
                "intent": "new_design",
                "design_spec": {
                    "part_type": "electronics_enclosure",
                    "requirements": {
                        "outer_size_mm": [80, 50, 25],
                        "wall_thickness_mm": 2,
                        "corner_radius_mm": 3,
                        "lid": {"enabled": True, "thickness_mm": 2},
                        "screw_bosses": {"enabled": False},
                        "mounting_holes": {"enabled": False},
                        "cutouts": [],
                    },
                },
                "spec_edits": None,
                "build123d_code": None,
                "question": None,
                "assumptions": ["Image used as shape reference."],
                "uncertainties": ["Depth requires confirmation."],
            }
        )
        with patch("spec_builder.provider_from_environment", return_value=provider):
            spec = LLMSpecBuilder().build(
                "Make a similar enclosure.",
                ManufacturingConfig(),
                images=["/tmp/reference.png"],
            )
        self.assertEqual(provider.images, ["/tmp/reference.png"])
        self.assertIn("Example 5", provider.prompt)
        self.assertIn(CAD_ASSISTANT_FEW_SHOTS.strip()[:40], provider.prompt)
        self.assertEqual(spec["part_type"], "electronics_enclosure")
        self.assertEqual(spec["assumptions"], ["Image used as shape reference."])
        self.assertEqual(spec["source_mode"], "llm")
        self.assertIn("reference_hints", spec)

    def test_legacy_direct_spec_response_remains_supported(self):
        provider = FakeProvider(
            {
                "part_type": "pcb_mounting_plate",
                "requirements": {
                    "board_size_mm": [70, 40],
                    "thickness_mm": 3,
                    "corner_radius_mm": 2,
                    "mounting_holes": {"enabled": False},
                },
                "assumptions": [],
                "uncertainties": [],
            }
        )
        with patch("spec_builder.provider_from_environment", return_value=provider):
            spec = LLMSpecBuilder().build("Make a PCB plate.", ManufacturingConfig())
        self.assertEqual(spec["part_type"], "pcb_mounting_plate")

    def test_unknown_template_requirement_field_is_rejected(self):
        provider = FakeProvider(
            {
                "intent": "new_design",
                "design_spec": {
                    "part_type": "electronics_enclosure",
                    "requirements": {
                        "outer_size_mm": [80, 50, 25],
                        "wall_thickness_mm": 2,
                        "mystery_pixel_scale": 123,
                    },
                },
                "assumptions": [],
                "uncertainties": [],
            }
        )
        with patch("spec_builder.provider_from_environment", return_value=provider):
            with self.assertRaises(SpecBuilderError):
                LLMSpecBuilder().build("Make a case.", ManufacturingConfig())


if __name__ == "__main__":
    unittest.main()
