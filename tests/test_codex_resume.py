# SPDX-License-Identifier: MIT
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "services"))
from niebla_codex_resume import ThreadDates, project_chats


class CodexResumeTest(unittest.TestCase):
    def test_matches_a_project_path_and_its_worktrees(self):
        with TemporaryDirectory() as temp:
            directory = Path(temp)
            project = directory / "repo"
            worktree = directory / "otro árbol"
            subprocess.run(["git", "init", "-q", str(project)], check=True)
            subprocess.run(
                ["git", "-c", "user.name=Test", "-c", "user.email=test@example.test",
                 "-C", str(project), "commit", "-q", "--allow-empty", "-m", "Inicial"],
                check=True,
            )
            subprocess.run(["git", "-C", str(project), "worktree", "add", "-q",
                            "--detach", str(worktree)], check=True)
            linked = {"cwd": str(worktree / "subfolder")}
            main = {"cwd": str(project)}
            unrelated = {"cwd": str(directory / "repo-otro")}
            invalid = {"cwd": "repo"}
            self.assertEqual(project_chats(project, [linked, unrelated, main, invalid]), [linked, main])
            self.assertEqual(project_chats(worktree, [linked, main]), [linked, main])
            self.assertEqual(project_chats(worktree / "subfolder", [linked, main]), [linked])

    def test_non_git_project_uses_its_path(self):
        with TemporaryDirectory() as temp:
            project = Path(temp)
            chat = {"cwd": str(project / "subfolder")}
            self.assertEqual(project_chats(project, [chat, {"cwd": str(project.parent)}]), [chat])


    def test_latest_update_wins_across_active_and_archived_pages(self):
        active = {"data": [
            {"id": "active-newer-creation", "createdAt": 30, "updatedAt": 30},
            {"id": "active-older-creation", "createdAt": 10, "updatedAt": 40},
        ]}
        archived = {"data": [
            {"id": "archived-recently-updated", "createdAt": 15, "updatedAt": 50},
            {"id": "archived-without-update", "createdAt": 20},
        ]}
        server = Mock()
        server.request.side_effect = [active, archived]
        history = ThreadDates(server)
        self.assertIs(history.request("thread/list", {"archived": False}), active)
        self.assertIs(history.request("thread/list", {"archived": True}), archived)
        choices = [{"id": thread["id"]} for thread in active["data"] + archived["data"]]
        choices.sort(key=history.recency, reverse=True)
        self.assertEqual([thread["id"] for thread in choices], [
            "archived-recently-updated", "active-older-creation",
            "active-newer-creation", "archived-without-update",
        ])
        self.assertEqual(server.request.call_count, 2)
