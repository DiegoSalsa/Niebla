# SPDX-License-Identifier: MIT
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "services"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QMimeData
from PySide6.QtGui import QGuiApplication, QImage

import clipboard
import niebla_core as core
from spotlight import match, normalize, root_id

APP = QGuiApplication.instance() or QGuiApplication([])
TEST_CODE = "const success = true;\nreturn success;"
TEST_TEXT = "Un recordatorio público para la reunión."

class ClipboardTest(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        tmp = Path(self.directory.name)
        locations = patch.multiple(core, NIEBLA=tmp/"config", XDG_RUNTIME=tmp/"session", STATE=tmp/"state")
        locations.start()
        self.addCleanup(locations.stop)
        self.store = clipboard.Clipboard()

    def test_clipboard_flow(self):
        APP.clipboard().setText(TEST_TEXT)
        self.store.capture()
        APP.clipboard().setText(TEST_CODE)
        self.store.capture()
        self.assertEqual(self.store.search("success", False)[0]["kind"], "code")
        self.assertEqual(len(self.store.search("", False)), 2)
        item = self.store.search("recordatorio", False)[0]
        self.store.star(item["id"])
        self.assertEqual(self.store.search("", True)[0]["id"], item["id"])
        self.store.copy(item["id"])
        self.assertEqual(APP.clipboard().text(), TEST_TEXT)
        self.store.capture()
        self.assertEqual(len(self.store.items), 2)
        self.store.option("persist", True)
        self.assertTrue(self.store.durable.is_file())
        self.assertFalse(self.store.session.exists())
        reread = clipboard.Clipboard()
        self.assertEqual(reread.search("", True)[0]["id"], item["id"])
        reread.remove(item["id"])
        reread.clear()
        self.assertEqual(clipboard.Clipboard().items, [])
        reread.option("enabled", False)
        self.assertFalse(reread.durable.exists())
        reread.capture()
        self.assertEqual(reread.items, [])

    def test_image_preview_and_copy(self):
        image = QImage(18, 11, QImage.Format.Format_RGB32)
        image.fill(0xFF442277)
        APP.clipboard().setImage(image)
        self.store.capture()
        result, = self.store.search("imagen", False)
        self.assertTrue(result["image"].startswith("data:image/png"))
        self.store.copy(result["id"])
        self.assertEqual(APP.clipboard().image().width(), 18)
        self.assertEqual(APP.clipboard().image().height(), 11)

    def test_sensitive_filter_blocks_mime_and_unmarked_patterns(self):
        mime = QMimeData()
        mime.setText(TEST_TEXT)
        mime.setData("x-kde-passwordManagerHint", b"secret")
        APP.clipboard().setMimeData(mime)
        self.store.capture()
        for sample in ("authorization: bearer exampletest123456", "api_key=dummy",
                       "https://test:myfakepassword@example.invalid", "124377", "Strong!Test8", "ghp_01234567890dummy"):
            self.assertTrue(clipboard.deny_text(sample))
            APP.clipboard().setText(sample)
            self.store.capture()
        self.assertEqual(self.store.items, [])
        self.assertFalse(self.store.session.exists())

class ProfileTest(unittest.TestCase):
    def test_patch_config_and_validation(self):
        with TemporaryDirectory() as temp, patch.object(core, "NIEBLA", Path(temp)):
            core.save_profile("desarrollo", "tiling", False)
            core.save_profile("desarrollo", "schedule", "dusk")
            profile = core.profiles()["desarrollo"]
            self.assertFalse(profile["tiling"])
            self.assertEqual(profile["schedule"], "dusk")
            self.assertEqual(profile["energy"], "balanced")
            with self.assertRaises(ValueError):
                core.save_profile("desarrollo", "tiling", "false")
            with self.assertRaises(ValueError):
                core.save_profile("desarrollo", "energy", "unsupported")
            with self.assertRaises(ValueError):
                core.save_profile("desarrollo", "schedule", "unsupported")

class RunnerTest(unittest.TestCase):
    def test_routing(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp)/"Proyecto Álamo"
            folder.mkdir()
            (folder / ".git").mkdir()
            with patch.object(core, "project_paths", return_value=[folder]):
                project, = match("proyecto alamo")
                repository, = match("repo alamo")
                self.assertEqual(project[0], f"project:{root_id(folder)}")
                self.assertEqual(repository[0], f"repository:{root_id(folder)}")
                self.assertEqual(match("perfil concentración")[0][0], "profile:concentracion")
                self.assertEqual(match("portapapeles")[0][0], "clipboard")
                self.assertEqual(match("7 + 8"), [])
                self.assertEqual(normalize(" ÁLAMO "), "alamo")

if __name__ == "__main__":
    unittest.main()
