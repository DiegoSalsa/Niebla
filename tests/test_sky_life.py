# SPDX-License-Identifier: MIT
import os
from pathlib import Path
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QUrl
from PySide6.QtGui import QGuiApplication, QVector2D
from PySide6.QtQml import QQmlComponent, QQmlEngine


APP = QGuiApplication.instance() or QGuiApplication([])
SKY = Path(__file__).resolve().parents[1] / "plasma/local.niebla.horas/contents/ui/SkyLife.qml"


class SkyLifeTest(unittest.TestCase):
    def setUp(self):
        self.engine = QQmlEngine()
        self.component = QQmlComponent(self.engine, QUrl.fromLocalFile(str(SKY)))
        self.sky = self.component.createWithInitialProperties({
            "seconds": 0.0,
            "width": 1920.0,
            "height": 1080.0,
            "imageScale": QVector2D(1.0, 1.0),
            "dayLight": 1.0,
            "nightLight": 0.0,
        })
        self.assertIsNotNone(self.sky, "\n".join(error.toString() for error in self.component.errors()))

    def test_day_and_night_select_different_events(self):
        self.sky.setProperty("seconds", 2.7)
        APP.processEvents()
        self.assertGreater(self.sky.property("flightProgress"), 0)
        self.assertEqual(self.sky.property("meteorProgress"), 0)

        self.sky.setProperty("dayLight", 0.0)
        self.sky.setProperty("nightLight", 1.0)
        APP.processEvents()
        self.assertEqual(self.sky.property("flightProgress"), 0)
        self.assertGreater(self.sky.property("meteorProgress"), 0)

    def test_quiet_intervals_and_twilight(self):
        self.sky.setProperty("seconds", 20.0)
        APP.processEvents()
        self.assertEqual(self.sky.property("flightProgress"), 0)
        self.assertEqual(self.sky.property("meteorProgress"), 0)

        self.sky.setProperty("seconds", 2.7)
        self.sky.setProperty("dayLight", 0.5)
        self.sky.setProperty("nightLight", 0.5)
        APP.processEvents()
        self.assertEqual(self.sky.property("flightProgress"), 0)
        self.assertEqual(self.sky.property("meteorProgress"), 0)


if __name__ == "__main__":
    unittest.main()
