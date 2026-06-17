import json
import unittest
from unittest.mock import patch

from decomposition import (
    create_decomposition_run,
    image_only_spec_or_decomposition,
    validate_decomposition,
)
from schemas import ManufacturingConfig


VALID_DECOMPOSITION = {
    "object_class": "test_object",
    "route": "freeform",
    "part_type_hint": None,
    "overall": {
        "bbox_ratio": [4.0, 1.0, 1.0],
        "symmetry": "bilateral_x",
        "anchor": {
            "axis": "x",
            "default_mm": 40,
            "needs_user_confirmation": True,
            "reason": "No scale in image; 40mm default for test.",
        },
    },
    "subparts": [
        {
            "name": "body",
            "primitive": "box_filleted",
            "rel_center": [0, 0, 0],
            "rel_size": [0.5, 0.8, 0.8],
            "fillet_mm": 1,
            "attach_to": None,
            "min_overlap_mm": None,
            "features": [],
        },
        {
            "name": "barrel",
            "primitive": "cylinder",
            "rel_center": [0.25, 0, 0],
            "rel_size": [0.5, 0.2, 0.2],
            "attach_to": "body",
            "min_overlap_mm": 2,
            "features": [],
        },
    ],
    "assumptions": ["Cylinder stays round."],
    "uncertainties": ["Depth estimated."],
}


class FakeProvider:
    warnings = []

    def __init__(self, response: str):
        self.response = response
        self.images = None

    def complete(self, prompt, images=None):
        self.images = images
        return self.response


class RepairProvider:
    warnings = []

    def __init__(self, responses):
        self.responses = list(responses)
        self.prompts = []

    def complete(self, prompt, images=None):
        self.prompts.append(prompt)
        return self.responses.pop(0)


class DecompositionTests(unittest.TestCase):
    def test_invalid_json_uses_rule_based_fallback(self):
        provider = FakeProvider("not json")
        with patch("decomposition.provider_from_environment", return_value=provider):
            mode, payload, artifacts = image_only_spec_or_decomposition(
                "",
                ["/tmp/reference.png"],
                ManufacturingConfig(),
            )
        self.assertEqual(mode, "template")
        self.assertTrue(artifacts["fallback_used"])
        self.assertEqual(payload["part_type"], "electronics_enclosure")

    def test_unknown_primitive_is_rejected(self):
        bad = json.loads(json.dumps(VALID_DECOMPOSITION))
        bad["subparts"][1]["primitive"] = "cube_stack"
        with self.assertRaises(ValueError):
            validate_decomposition(bad)

    def test_bad_attachment_is_rejected(self):
        bad = json.loads(json.dumps(VALID_DECOMPOSITION))
        bad["subparts"][1]["attach_to"] = "missing"
        with self.assertRaises(ValueError):
            validate_decomposition(bad)

    def test_duplicate_names_are_rejected(self):
        bad = json.loads(json.dumps(VALID_DECOMPOSITION))
        bad["subparts"][1]["name"] = "body"
        with self.assertRaises(ValueError):
            validate_decomposition(bad)

    def test_zero_size_is_rejected(self):
        bad = json.loads(json.dumps(VALID_DECOMPOSITION))
        bad["subparts"][0]["rel_size"][0] = 0
        with self.assertRaises(ValueError):
            validate_decomposition(bad)

    def test_missing_anchor_confirmation_is_rejected(self):
        bad = json.loads(json.dumps(VALID_DECOMPOSITION))
        del bad["overall"]["anchor"]["needs_user_confirmation"]
        with self.assertRaises(ValueError):
            validate_decomposition(bad)

    def test_too_many_tiny_parts_are_rejected(self):
        bad = json.loads(json.dumps(VALID_DECOMPOSITION))
        for index in range(9):
            bad["subparts"].append(
                {
                    "name": f"tiny_{index}",
                    "primitive": "box",
                    "rel_center": [0, 0, 0],
                    "rel_size": [0.05, 0.05, 0.05],
                    "attach_to": "body",
                    "min_overlap_mm": 1,
                    "features": [],
                }
            )
        with self.assertRaises(ValueError):
            validate_decomposition(bad)

    def test_non_root_overlap_must_be_positive(self):
        bad = json.loads(json.dumps(VALID_DECOMPOSITION))
        bad["subparts"][1]["min_overlap_mm"] = 0
        with self.assertRaises(ValueError):
            validate_decomposition(bad)

    def test_valid_decomposition_generates_connected_smooth_report(self):
        result = create_decomposition_run(VALID_DECOMPOSITION, "test", timeout_seconds=60)
        report = result["validation_report"]
        self.assertEqual(report["status"], "success", report.get("errors"))
        self.assertEqual(report.get("connectivity", {}).get("solid_count"), 1)
        self.assertIn("barrel", report.get("smoothness", {}).get("declared_smooth_parts", []))
        self.assertEqual(report.get("smoothness", {}).get("stl_tessellation"), "high_resolution_requested")

    def test_invalid_decomposition_gets_one_repair_attempt(self):
        repaired = json.dumps(VALID_DECOMPOSITION)
        provider = RepairProvider(["not json", repaired])
        with patch("decomposition.provider_from_environment", return_value=provider):
            decomposition, artifacts = __import__("decomposition").analyze_images(["/tmp/ref.png"])
        self.assertIsNotNone(decomposition)
        self.assertFalse(artifacts["fallback_used"])
        self.assertEqual(len(artifacts["repair_attempts"]), 1)


if __name__ == "__main__":
    unittest.main()
