import base64
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from llm_provider import OpenAICompatibleProvider
from reference_analyzer import LLMVisionReferenceAnalyzer


class FakeProvider:
    supports_images = True

    def __init__(self, outputs):
        self.outputs = list(outputs)
        self.calls = []
        self.warnings = []

    def complete(self, prompt, images=None):
        self.calls.append((prompt, images))
        output = self.outputs.pop(0)
        if isinstance(output, Exception):
            raise output
        return output


def valid_analysis():
    return json.dumps(
        {
            "summary": "One enclosure reference analyzed.",
            "references_analyzed": [
                {
                    "reference_id": "ref_001",
                    "status": "analyzed",
                    "detected_features": [
                        {
                            "feature": "enclosure_reference",
                            "confidence": 0.9,
                            "evidence": "Visible box and lid.",
                            "status": "inferred_from_image",
                        }
                    ],
                    "dimension_hints": [
                        {
                            "target": "outer_size_mm",
                            "value": None,
                            "unit": "mm",
                            "status": "requires_user_confirmation",
                            "reason": "No scale.",
                        }
                    ],
                    "warnings": [],
                }
            ],
            "global_hints": {
                "suggested_part_type": "electronics_enclosure",
                "confidence": 0.9,
                "reason": "Visible enclosure.",
            },
            "design_spec_updates": {"safe_to_apply": False, "updates": []},
            "warnings": [],
            "errors": [],
        }
    )


class VisionAnalyzerTests(unittest.TestCase):
    def make_run(self, root):
        run_dir = Path(root)
        (run_dir / "references").mkdir()
        (run_dir / "references" / "case.png").write_bytes(b"\x89PNG\r\n\x1a\nimage")
        (run_dir / "prompt.txt").write_text("Make a similar case.", encoding="utf-8")
        (run_dir / "design_spec.json").write_text(
            json.dumps({"part_type": "electronics_enclosure"}), encoding="utf-8"
        )
        (run_dir / "references.json").write_text(
            json.dumps(
                {
                    "references": [
                        {
                            "id": "ref_001",
                            "filename": "case.png",
                            "stored_path": "references/case.png",
                            "type": "image",
                            "view": "front",
                            "role": "visual_reference",
                            "label": "case",
                        }
                    ]
                }
            ),
            encoding="utf-8",
        )
        return run_dir

    def test_analyzer_sends_images_and_normalizes_response(self):
        with tempfile.TemporaryDirectory() as root:
            run_dir = self.make_run(root)
            provider = FakeProvider([valid_analysis()])
            with patch("reference_analyzer.provider_from_environment", return_value=provider):
                report = LLMVisionReferenceAnalyzer().analyze("run_001", run_dir)
            self.assertEqual(report["analysis_mode"], "llm_vision")
            self.assertEqual(report["references_analyzed"][0]["view"], "front")
            self.assertEqual(len(provider.calls), 1)
            self.assertEqual(provider.calls[0][1], [str(run_dir / "references" / "case.png")])

    def test_invalid_json_retries_then_falls_back(self):
        with tempfile.TemporaryDirectory() as root:
            run_dir = self.make_run(root)
            provider = FakeProvider(["not json", "still not json"])
            with patch("reference_analyzer.provider_from_environment", return_value=provider):
                report = LLMVisionReferenceAnalyzer().analyze("run_001", run_dir)
            self.assertEqual(len(provider.calls), 2)
            self.assertEqual(report["analysis_mode"], "llm_vision_fallback_rule_based")
            self.assertTrue(report["references_analyzed"])
            self.assertEqual(len(report["errors"]), 2)


class OpenAIProviderTests(unittest.TestCase):
    def test_multimodal_payload_contains_base64_data_url(self):
        with tempfile.TemporaryDirectory() as root:
            image_path = Path(root) / "image.png"
            image_path.write_bytes(b"png-data")
            response = unittest.mock.MagicMock()
            response.read.return_value = json.dumps(
                {"choices": [{"message": {"content": "{}"}}]}
            ).encode()
            response.__enter__.return_value = response
            env = {
                "LLM_BASE_URL": "http://example.test/v1",
                "LLM_API_KEY": "key",
                "LLM_MODEL": "vision-model",
            }
            with patch.dict(os.environ, env, clear=False):
                provider = OpenAICompatibleProvider()
                with patch("urllib.request.urlopen", return_value=response) as urlopen:
                    provider.complete("Analyze.", images=[str(image_path)])
            request = urlopen.call_args.args[0]
            payload = json.loads(request.data)
            content = payload["messages"][1]["content"]
            expected = base64.b64encode(b"png-data").decode("ascii")
            self.assertEqual(content[0], {"type": "text", "text": "Analyze."})
            self.assertEqual(content[1]["image_url"]["url"], f"data:image/png;base64,{expected}")


if __name__ == "__main__":
    unittest.main()
