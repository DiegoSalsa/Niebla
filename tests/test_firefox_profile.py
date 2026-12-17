# SPDX-License-Identifier: MIT
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

spec = spec_from_file_location("niebla_firefox_profile", Path(__file__).resolve().parents[1] / "firefox/profile.py")
profile = module_from_spec(spec)
spec.loader.exec_module(profile)

class FirefoxProfileTest(unittest.TestCase):
    def test_closed_profile_uses_installation_default(self):
        with TemporaryDirectory() as temp, patch.dict(profile.os.environ, {"XDG_CONFIG_HOME": temp}):
            root = Path(temp) / "mozilla/firefox"
            root.mkdir(parents=True)
            preferred = root / "current"
            preferred.mkdir()
            (root / "older").mkdir()
            (root / "profiles.ini").write_text(
                "[Profile0]\nName=Release\nIsRelative=1\nPath=current\n"
                "[Profile1]\nName=Other\nIsRelative=1\nPath=older\nDefault=1\n"
                "[Install111]\nDefault=current\nLocked=1\n"
            )
            self.assertEqual(profile.active_profile(), preferred)

if __name__ == "__main__":
    unittest.main()
