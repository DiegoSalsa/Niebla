# SPDX-License-Identifier: MIT
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "services"))

from niebla_codex import CodexActivity, IDLE_LIMIT


def record(kind, **payload):
    return json.dumps({"type": kind, "payload": payload}) + "\n"


def event(kind, turn="turn", **payload):
    return record("event_msg", type=kind, turn_id=turn, **payload)


class CodexActivityTest(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.directory = root / "2026/10/01"
        self.directory.mkdir(parents=True)
        self.path = self.directory / "rollout-first.jsonl"
        self.activity = CodexActivity(root)

    def append(self, entry):
        with self.path.open("a", encoding="utf-8") as stream:
            stream.write(entry)

    def test_active_turn_shows_only_chat_progress_and_clears_on_completion(self):
        self.append(event("task_started", root_turn_id="turn"))
        self.append(record("turn_context", turn_id="turn", cwd="/private/work/Niebla"))
        self.append(event("item_completed", item={"type": "UserMessage", "content": [{"text": "Private prompt"}]}))
        self.append(event("item_completed", item={"type": "Reasoning", "content": [{"text": "Private reasoning"}]}))
        self.append(event("item_completed", item={"type": "AgentMessage", "phase": "commentary",
                                                  "content": [{"text": "Probando la Isla"}]}))
        active = {"items": [{"project": "Niebla", "detail": "Probando la Isla"}]}
        self.assertEqual(self.activity.read(), active)
        self.append(event("item_completed", item={"type": "AgentMessage", "phase": "final_answer",
                                                  "content": [{"text": "Final answer"}]}))
        self.append(event("task_complete", turn="earlier"))
        self.assertEqual(self.activity.read(), active)
        self.append(event("task_complete"))
        self.assertEqual(self.activity.read(), {"items": []})

    def test_partial_events_and_concurrent_turns(self):
        start = event("task_started")
        self.append(start[:-3])
        self.assertEqual(self.activity.read(), {"items": []})
        self.append(start[-3:])
        (self.directory / "rollout-second.jsonl").write_text(event("task_started", turn="second"))
        self.assertEqual(len(self.activity.read()["items"]), 2)
        self.append(event("turn_aborted"))
        self.assertEqual(len(self.activity.read()["items"]), 1)

    def test_expired_and_nested_turns(self):
        self.append(event("task_started", root_turn_id="parent"))
        self.assertEqual(self.activity.read(), {"items": []})
        self.append(event("task_started"))
        self.assertEqual(len(self.activity.read()["items"]), 1)
        expired = time.time() - IDLE_LIMIT - 1
        os.utime(self.path, (expired, expired))
        self.assertEqual(self.activity.read(), {"items": []})
