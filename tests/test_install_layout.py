# SPDX-License-Identifier: MIT
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QJSEngine

import install

APP = QGuiApplication.instance() or QGuiApplication([])


class DesktopLayoutTest(unittest.TestCase):
    def layout(self, width, existing, hide_folder):
        engine = QJSEngine()
        engine.evaluate(r'''
var events = [];
function makePanel(location, alignment, types) {
    return {
        location, alignment,
        items: types.map(type=>({type})),
        widgets() { return this.items; },
        addWidget(type) { const item = {type}; this.items.push(item); return item; }
    };
}
var existingPanels = [
    makePanel("top", "left", ["org.kde.plasma.kickerdash"]),
    makePanel("top", "center", ["local.niebla.isla"]),
    makePanel("top", "right", ["org.kde.plasma.systemtray"]),
    makePanel("bottom", "center", ["org.kde.plasma.icontasks"])
];
function panels() { return existingPanels; }
var desk = {
    screen: 0,
    url: "desktop:/",
    wallpaperPlugin: "org.kde.image",
    items: [],
    readConfig(key) { return this[key]; },
    writeConfig(key, value) { this[key] = value; },
    reloadConfig() { events.push("reload"); },
    widgets() { return this.items; },
    addWidget(type, x, y, width, height) {
        const item = {id: 1, type, x, y, width, height};
        this.items.push(item);
        events.push("add");
        return item;
    }
};
function desktops() { return [desk]; }
''')
        engine.globalObject().setProperty("screenWidth", width)
        engine.evaluate('function screenGeometry() { return {width: screenWidth, height: 1080}; }')
        if existing:
            engine.evaluate('desk.items.push({id: 9, type: "local.niebla.media", x: 600, y: 300});')

        def run(script, **_kwargs):
            result = engine.evaluate("(function() {\n" + script + "\n})()")
            self.assertFalse(result.isError(), result.toString())

        with TemporaryDirectory() as directory, patch.object(install.core, "DATA", Path(directory)), \
                patch.object(install.core, "plasma", side_effect=run):
            install.configure_layout(hide_folder)
            state = json.loads(engine.evaluate("JSON.stringify({desk, events})").toString())
            if hide_folder:
                self.assertEqual(state["desk"]["url"], (Path(directory) / "niebla/desktop-view").as_uri())
                self.assertEqual(list((Path(directory) / "niebla/desktop-view").iterdir()), [])
            return state

    def test_music_widget_is_created_after_reload_at_upper_right(self):
        for screen_width in (1280, 1920):
            with self.subTest(screen_width=screen_width):
                state = self.layout(screen_width, False, True)
                self.assertEqual(state["events"], ["reload", "add"])
                music, = state["desk"]["items"]
                self.assertEqual(screen_width - music["x"] - music["width"], 24)
                self.assertEqual(music["y"], 24)
                self.assertEqual(music["height"], 246)

    def test_existing_widget_remains_in_place(self):
        state = self.layout(1920, True, False)
        self.assertEqual(state["events"], [])
        self.assertEqual(state["desk"]["url"], "desktop:/")
        music, = state["desk"]["items"]
        self.assertEqual((music["id"], music["x"], music["y"]), (9, 600, 300))


class DesktopAppearanceTest(unittest.TestCase):
    def test_releases_legacy_dolphin_color_override(self):
        for scheme in ("NieblaArchivos", "BreezeDark", ""):
            with self.subTest(scheme=scheme), patch.object(install.core, "command"), \
                    patch.object(install.core, "read", side_effect=[scheme, "NieblaCrepusculo"]), \
                    patch.object(install.core, "write") as write:
                install.configure_file_appearance()
                if scheme == "NieblaArchivos":
                    write.assert_called_once_with("dolphinrc", "UiSettings", "ColorScheme")
                else:
                    write.assert_not_called()

    def test_migrates_legacy_niebla_client_decoration_rules(self):
        legacy = {"Description": "Controles de Niebla en Codex", "wmclassmatch": "1",
                  "wmclass": "Chatgpt", "decorationpolicy": "server"}
        groups = {
            "General": {"Order": "legacy-id,niebla-chatgpt-decoration,firefox,user-chatgpt,user-firefox,mismatched-app"},
            "legacy-id": legacy,
            "niebla-chatgpt-decoration": {"wmclass": "chatgpt", "decorationpolicy": "server"},
            "firefox": legacy | {"Description": "Controles de Niebla en Firefox",
                                 "wmclass": "org.mozilla.firefox"},
            "user-chatgpt": legacy | {"Description": "Regla personal"},
            "user-firefox": legacy | {"Description": "Regla personal", "wmclass": "org.mozilla.firefox"},
            "mismatched-app": legacy | {"wmclass": "org.mozilla.firefox"},
        }

        with TemporaryDirectory() as directory, patch.object(install.core, "CONFIG", Path(directory)):
            rules = Path(directory) / "kwinrulesrc"
            rules.touch()
            with patch.object(install.core, "read", side_effect=lambda _, group, key: groups[group].get(key, "")), \
                    patch.object(install.core, "write") as write:
                install.configure_window_decoration()

        self.assertEqual([call.args[1:] for call in write.call_args_list if call.args[0] == rules], [
            ("legacy-id", "decorationpolicy", "client-preference"),
            ("niebla-chatgpt-decoration", "decorationpolicy", "client-preference"),
            ("firefox", "decorationpolicy", "client-preference"),
        ])


if __name__ == "__main__":
    unittest.main()
