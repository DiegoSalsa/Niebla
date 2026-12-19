# SPDX-License-Identifier: MIT
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "services"))
from niebla_codex_resume import project_chats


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
