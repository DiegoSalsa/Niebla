# SPDX-License-Identifier: MIT
from datetime import datetime, timezone
import io
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QDateTime, QObject, QUrl
from PySide6.QtGui import QGuiApplication, QVector2D
from PySide6.QtQml import QQmlComponent, QQmlEngine

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services"))
import niebla_features as features

APP = QGuiApplication.instance() or QGuiApplication([])


class AtmosphereTest(unittest.TestCase):
    def test_phase_conditions(self):
        engine = QQmlEngine()
        component = QQmlComponent(engine, QUrl.fromLocalFile(str(ROOT / "plasma/local.niebla.horas/contents/ui/Atmosphere.qml")))
        new_moon = datetime(2000, 1, 6, 18, 14, tzinfo=timezone.utc).timestamp()
        scene = component.createWithInitialProperties({
            "seconds": 0.0, "imageScale": QVector2D(1, 1), "localTime": QDateTime.fromSecsSinceEpoch(int(new_moon)),
            "twilight": 0.0, "darkness": 1.0, "dawn": 0.0, "rain": 0.0, "cloud": 0.0,
            "fog": False, "latitudeSouth": True, "moving": True, "width": 1920, "height": 1080,
        })
        self.assertIsNotNone(scene, "\n".join(error.toString() for error in component.errors()))
        self.assertAlmostEqual(scene.property("illumination"), 0)
        scene.setProperty("localTime", QDateTime.fromSecsSinceEpoch(int(new_moon + 29.530588853 * 86400 / 2)))
        self.assertGreater(scene.property("illumination"), 0.99)
        scene.setProperty("darkness", 0.0)
        scene.setProperty("dawn", 0.8)
        self.assertAlmostEqual(scene.property("lights"), 0)
        self.assertGreater(scene.property("fogStrength"), 0)
        scene.setProperty("seconds", 90.0)
        APP.processEvents()
        plane = scene.findChild(QObject, "plane")
        self.assertTrue(plane.property("active"))
        scene.setProperty("moving", False)
        self.assertFalse(plane.property("active"))


class WeatherTest(unittest.TestCase):
    def test_rounded_local_settings(self):
        with TemporaryDirectory() as folder, patch.object(features, "CONFIG", Path(folder)):
            self.assertIsNone(features.weather_settings())
            (Path(folder) / "weather.json").write_text(
                '{"enabled":true,"latitude":-36.7145,"longitude":-73.1141,"city":"Bahía"}')
            self.assertEqual(features.weather_settings(), (-36.7, -73.1, "Bahía"))

    def test_forecast_interprets_rain_and_offline(self):
        payload = {"current": {"temperature_2m": 15.8, "weather_code": 51, "cloud_cover": 95, "rain": 0, "showers": 0},
                   "daily": {"time": ["2026-12-18"],"weather_code": [51], "temperature_2m_min": [14.8],
                             "temperature_2m_max": [18.1], "precipitation_probability_max": [75]}}
        with patch.object(features, "urlopen", return_value=io.BytesIO(json.dumps(payload).encode())) as request:
            report = features.forecast((-36.7, -73.1, "Bahía"))
        self.assertEqual(report["status"], "ready")
        self.assertEqual(report["temperature"], 16)
        self.assertGreater(report["rain"], 0)
        self.assertEqual(report["days"][0]["probability"], 75)
        self.assertNotIn("Bahía", request.call_args[0][0])
        with patch.object(features, "urlopen", side_effect=OSError):
            self.assertEqual(features.forecast((-36.7, -73.1, "Bahía"))["status"], "offline")
