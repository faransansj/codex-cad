import unittest

from freeform.codegen import extract_python_code
from freeform.decomposer import assert_vision_supported, validate_decomposition


class FakeProvider:
    supports_images = True

    def __init__(self, model: str):
        self.model = model
        self.vision_model = model


class FreeformPipelineTests(unittest.TestCase):
    def test_decomposition_validation_orders_dependencies(self):
        decomposition = validate_decomposition(
            {
                "part_name": "clip",
                "overall_bbox_mm": [60, 24, 18],
                "units": "mm",
                "features": [
                    {
                        "id": "f1",
                        "type": "hole",
                        "description": "mounting hole",
                        "parameters": {"diameter_mm": 4, "x_mm": 15},
                        "depends_on": ["f0"],
                    },
                    {
                        "id": "f0",
                        "type": "base_solid",
                        "description": "base",
                        "parameters": {"length_mm": 60, "width_mm": 24, "height_mm": 4},
                        "depends_on": [],
                    },
                ],
                "ambiguities": ["exact fillet not specified"],
                "assumptions": [{"topic": "fillet", "assumed_value": "1 mm", "reason": "printable edge"}],
            }
        )
        self.assertEqual([feature["id"] for feature in decomposition["features"]], ["f0", "f1"])
        self.assertEqual(decomposition["overall_bbox_mm"], [60.0, 24.0, 18.0])

    def test_decomposition_rejects_unknown_dependency(self):
        with self.assertRaises(ValueError):
            validate_decomposition(
                {
                    "part_name": "bad",
                    "overall_bbox_mm": [1, 1, 1],
                    "units": "mm",
                    "features": [
                        {
                            "id": "f0",
                            "type": "base_solid",
                            "description": "",
                            "parameters": {"x_mm": 1},
                            "depends_on": ["missing"],
                        }
                    ],
                    "ambiguities": [],
                    "assumptions": [],
                }
            )

    def test_extract_python_code_prefers_code_block(self):
        self.assertEqual(extract_python_code("```python\nresult = Box(1, 1, 1)\n```"), "result = Box(1, 1, 1)")

    def test_image_input_rejects_text_only_model(self):
        with self.assertRaisesRegex(ValueError, "does not support image input"):
            assert_vision_supported(FakeProvider("gpt-3.5-turbo"), ["/tmp/ref.png"])

    def test_text_only_model_allowed_without_images(self):
        assert_vision_supported(FakeProvider("gpt-3.5-turbo"), [])


if __name__ == "__main__":
    unittest.main()
