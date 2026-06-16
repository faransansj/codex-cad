import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import chat_service


class FakeProvider:
    warnings = []

    def __init__(self, response):
        self.response = response

    def complete(self, prompt, images=None):
        return json.dumps(self.response)


def request(message="Make an enclosure", active_run_id=None):
    return SimpleNamespace(
        session_id="session_001",
        message=message,
        images=[],
        active_run_id=active_run_id,
    )


class ChatServiceTests(unittest.TestCase):
    def test_new_design_persists_messages_and_run_reference(self):
        decision = {
            "intent": "new_design",
            "design_spec": {
                "part_type": "electronics_enclosure",
                "requirements": {"outer_size_mm": [80, 50, 25]},
            },
            "spec_edits": None,
            "question": None,
            "assumptions": [],
            "uncertainties": [],
        }
        with tempfile.TemporaryDirectory() as root:
            session_root = Path(root) / "sessions"
            with (
                patch.object(chat_service, "SESSIONS_ROOT", session_root),
                patch.object(chat_service, "provider_from_environment", return_value=FakeProvider(decision)),
                patch.object(chat_service, "load_config", return_value={}),
                patch.object(
                    chat_service,
                    "create_run_from_spec",
                    return_value={"run_id": "run_100"},
                ),
                patch.object(chat_service, "read_run", return_value={"run_id": "run_100"}),
            ):
                response = chat_service.process_chat(request())
            messages = json.loads(
                (session_root / "session_001" / "messages.json").read_text(encoding="utf-8")
            )["messages"]
            self.assertEqual(response["message"]["run_id"], "run_100")
            self.assertEqual([item["role"] for item in messages], ["user", "assistant"])
            self.assertEqual(messages[-1]["run_id"], "run_100")

    def test_question_turn_does_not_create_run(self):
        decision = {
            "intent": "question",
            "design_spec": None,
            "spec_edits": None,
            "question": "What width should it be?",
            "assumptions": [],
            "uncertainties": ["Width unknown"],
        }
        with tempfile.TemporaryDirectory() as root:
            with (
                patch.object(chat_service, "SESSIONS_ROOT", Path(root) / "sessions"),
                patch.object(chat_service, "provider_from_environment", return_value=FakeProvider(decision)),
                patch.object(chat_service, "create_run_from_spec") as create_run,
            ):
                response = chat_service.process_chat(request())
            self.assertIsNone(response["message"]["run_id"])
            create_run.assert_not_called()

    def test_edit_turn_references_source_and_new_run(self):
        decision = {
            "intent": "edit",
            "design_spec": None,
            "spec_edits": [{"path": "requirements.wall_thickness_mm", "value": 2.4}],
            "question": None,
            "assumptions": [],
            "uncertainties": [],
        }
        source = {
            "run_id": "run_010",
            "design_spec": {
                "part_type": "electronics_enclosure",
                "requirements": {
                    "outer_size_mm": [80, 50, 25],
                    "wall_thickness_mm": 2.0,
                },
            },
            "manufacturing_config": {},
            "prompt": "case",
        }
        with tempfile.TemporaryDirectory() as root:
            source_dir = Path(root) / "run_010"
            source_dir.mkdir()
            (source_dir / "design_spec.json").write_text(json.dumps(source["design_spec"]))
            target_dir = Path(root) / "run_011"
            target_dir.mkdir()
            with (
                patch.object(chat_service, "SESSIONS_ROOT", Path(root) / "sessions"),
                patch.object(chat_service, "provider_from_environment", return_value=FakeProvider(decision)),
                patch.object(chat_service, "_read_active_run", return_value=source),
                patch.object(chat_service, "get_run_dir", side_effect=[source_dir, target_dir]),
                patch.object(
                    chat_service,
                    "create_run_from_spec",
                    return_value={"run_id": "run_011"},
                ),
                patch.object(chat_service, "read_run", return_value={"run_id": "run_011"}),
                patch.object(chat_service.RunComparator, "compare", return_value={"summary": "changed"}),
                patch.object(
                    chat_service.RunComparator,
                    "save_to_target",
                    return_value=target_dir / "comparisons" / "run_010_to_run_011.json",
                ),
            ):
                response = chat_service.process_chat(
                    request("벽 두께를 2.4mm로", active_run_id="run_010")
                )
            self.assertEqual(response["message"]["source_run_id"], "run_010")
            self.assertEqual(response["message"]["run_id"], "run_011")


if __name__ == "__main__":
    unittest.main()
