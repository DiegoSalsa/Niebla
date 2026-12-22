# SPDX-License-Identifier: MIT
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

SERVICES = Path(__file__).resolve().parents[1] / "services"
sys.path.insert(0, str(SERVICES))
import niebla_core as core
import niebla_features as features

spec = importlib.util.spec_from_file_location("project_launcher", SERVICES / "niebla-proyectos.py")
launcher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(launcher)


class ProjectsTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name)
        self.config = self.home / ".config/niebla"
        self.data = self.home / ".local/share/niebla"
        self.state = self.home / ".local/state/niebla"
        self.config.mkdir(parents=True)
        self.data.mkdir(parents=True)
        self.first = self.home / "Escritorio/Proyectos PuroCode"
        self.second = self.home / "Escritorio/Personales"
        self.web = self.first / "Web"
        self.niebla = self.second / "Niebla"
        self.manual = self.home / "Registrado"
        self.web.mkdir(parents=True)
        self.niebla.mkdir(parents=True)
        self.manual.mkdir()
        (self.web / "package.json").write_text("{}")
        (self.niebla / ".git").mkdir()
        (self.config / "local.json").write_text(json.dumps({
            "project_root": str(self.first), "project_roots": [str(self.second)],
        }))
        (self.data / "proyectos.json").write_text(json.dumps([str(self.manual), str(self.web)]))
        self.addCleanup(patch.stopall)
        patch.multiple(features, HOME=self.home, CONFIG=self.config, DATA=self.data, STATE=self.state).start()
        patch.multiple(core, HOME=self.home, NIEBLA=self.config, DATA=self.data.parent).start()

    def test_same_projects_in_panel_spotlight_and_launcher(self):
        expected = [self.niebla, self.manual, self.web]
        with patch.object(features, "listening_sockets", return_value={}):
            self.assertEqual([Path(row["path"]) for row in features.projects()["entries"]], expected)
        self.assertEqual(core.project_paths(), expected)
        self.assertEqual(launcher.projects(), list(map(str, expected)))

    def test_external_service_is_linked_to_its_registered_project(self):
        nested = self.web / "frontend"
        nested.mkdir()
        process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(10)"], cwd=nested)
        try:
            with patch.object(features, "listening_sockets", return_value={process.pid: {3000, 3001}}):
                entries = features.projects()["entries"]
            self.assertEqual(entries[0]["path"], str(self.web))
            self.assertEqual(entries[0]["ports"], [3000, 3001])
            self.assertEqual(len(entries), 3)
        finally:
            process.terminate()
            process.wait(timeout=5)

    def test_launcher_finds_service_in_nested_app(self):
        frontend = self.niebla / "frontend"
        frontend.mkdir()
        (frontend / "package.json").write_text('{"scripts": {"dev": "vite"}}')
        self.assertEqual(launcher.services(self.niebla), [("frontend · npm run dev", ["npm", "run", "dev"], frontend)])


if __name__ == "__main__":
    unittest.main()
