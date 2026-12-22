# SPDX-License-Identifier: MIT
import importlib.util
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services"))
import niebla_core as core
import niebla_memory as memory

spec = importlib.util.spec_from_file_location("niebla_installer", ROOT / "install.py")
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


class MemoryTest(unittest.TestCase):
    def test_link_preserves_the_effective_override_and_is_idempotent(self):
        with TemporaryDirectory() as temp:
            directory = Path(temp)
            home = directory / "codex"
            home.mkdir()
            guidance = directory / "AGENTS.md"
            guidance.write_text("Regla central.\n")
            override = home / "AGENTS.override.md"
            override.write_text("Instrucción del perfil.\n")
            memory.link(home, guidance)
            once = override.read_text()
            memory.link(home, guidance)
            self.assertEqual(override.read_text(), once)
            self.assertTrue(once.startswith("Instrucción del perfil."))
            self.assertIn(str(guidance), once)
            self.assertFalse((home / "AGENTS.md").exists())

    def test_private_backup_and_exact_restore_keep_profile_links(self):
        with TemporaryDirectory() as temp:
            directory = Path(temp)
            with patch.object(core, "NIEBLA", directory / "config"), \
                 patch.object(core, "DATA", directory / "data"), \
                 patch.object(installer, "BACKUPS", directory / "backups"), \
                 patch.object(installer, "managed", return_value=[]):
                profiles = core.DATA / "puro-accounts" / "profiles"
                homes = [profiles / profile_id / "codex" for profile_id in ("a" * 32, "b" * 32)]
                for home in homes:
                    home.mkdir(parents=True)
                memory.setup()
                guidance = memory.location() / "AGENTS.md"
                guidance.write_text("Antes.\n")
                snapshot = installer.backup()
                guidance.write_text("Después.\n")
                (memory.location() / "nueva.md").write_text("Más reciente.\n")
                installer.restore_memory(snapshot)
                self.assertFalse((memory.location() / "nueva.md").exists())
                self.assertEqual(len(list(installer.BACKUPS.iterdir())), 2)
                for home in homes:
                    self.assertEqual((home / "AGENTS.md").read_text(), "Antes.\n")
                self.assertEqual(guidance.stat().st_mode & 0o777, 0o600)
                self.assertEqual(memory.location().stat().st_mode & 0o777, 0o700)
