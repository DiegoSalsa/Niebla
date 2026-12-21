from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

SERVICES = Path(__file__).resolve().parents[1] / "services"
sys.path.insert(0, str(SERVICES))
spec = spec_from_file_location("niebla_sistema", SERVICES / "niebla-sistema.py")
system = module_from_spec(spec)
spec.loader.exec_module(system)


class SystemBatteryTest(unittest.TestCase):
    def setUp(self):
        self.bridge = system.Bridge.__new__(system.Bridge)
        self.bridge.system = Mock()
        self.bridge.user = Mock()
        self.bridge.state = {}
        self.bridge.timer_end = 0
        self.bridge.report = Mock()
        self.bridge.publish = Mock()

    def refresh(self, display_device, on_battery):
        properties = {system.BAT: display_device, system.UP: {"OnBattery": on_battery}}
        self.bridge.get_all = Mock(side_effect=lambda _bus, endpoint: properties.get(endpoint, {}))
        with patch.object(system, "shell", return_value="Volume: 0.5"):
            self.bridge.refresh()
        return self.bridge.state

    def test_desktop_does_not_publish_battery_values(self):
        for display in (
            {},
            {"IsPresent": False, "Type": 0, "Percentage": 0.0},
            {"IsPresent": True, "Type": 3, "Percentage": 80.0},
        ):
            with self.subTest(display=display):
                state = self.refresh(display, True)
                self.assertFalse(state["hasBattery"])
                self.assertIsNone(state["battery"])
                self.assertIsNone(state["onBattery"])
        self.bridge.report.assert_not_called()

    def test_real_empty_battery_is_reported(self):
        state = self.refresh({"IsPresent": True, "Type": 2, "Percentage": 0.0, "State": 3}, True)
        self.assertTrue(state["hasBattery"])
        self.assertEqual(state["battery"], 0)
        self.assertTrue(state["onBattery"])

    def test_cable_changes_still_report_when_a_battery_is_present(self):
        display = {"IsPresent": True, "Type": 2, "Percentage": 61.0, "State": 1}
        self.refresh(display, False)
        state = self.refresh({**display, "State": 2}, True)
        self.assertFalse(state["charging"])
        self.bridge.report.assert_called_once_with("Cargador desconectado", "61 % de batería", "power")

        self.bridge.report.reset_mock()
        self.refresh({"IsPresent": False, "Type": 0, "Percentage": 0.0}, False)
        self.bridge.report.assert_not_called()
