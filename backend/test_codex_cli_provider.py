import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from llm_provider import CodexCLIProvider, provider_from_environment


class CodexCLIProviderTests(unittest.TestCase):
    def test_provider_factory_selects_codex_cli(self):
        with patch.dict(os.environ, {"LLM_PROVIDER": "codex_cli"}, clear=False):
            self.assertIsInstance(provider_from_environment(), CodexCLIProvider)

    def test_images_are_forwarded_and_last_message_is_returned(self):
        with tempfile.TemporaryDirectory() as root:
            image = Path(root) / "reference.png"
            image.write_bytes(b"image")

            def fake_run(command, **kwargs):
                output_index = command.index("--output-last-message") + 1
                Path(command[output_index]).write_text('{"intent":"question"}', encoding="utf-8")
                return unittest.mock.Mock(returncode=0, stdout="", stderr="")

            provider = CodexCLIProvider()
            with patch("subprocess.run", side_effect=fake_run) as run:
                result = provider.complete("prompt", images=[str(image)])

            command = run.call_args.args[0]
            self.assertEqual(result, '{"intent":"question"}')
            self.assertIn("--image", command)
            self.assertIn(str(image.resolve()), command)
            self.assertEqual(command[-1], "-")
            self.assertEqual(run.call_args.kwargs["input"], "prompt")


if __name__ == "__main__":
    unittest.main()
