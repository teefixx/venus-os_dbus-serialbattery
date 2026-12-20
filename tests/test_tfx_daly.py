"""Serial Daly regressions without a live BMS or system bus."""

from struct import pack
from unittest import TestCase
from unittest.mock import Mock, patch

import utils
from bms.daly import Daly
from dbushelper import DbusHelper, _CachedDbusProxy


class TestDalyCells(TestCase):
    def test_cells_exist_before_first_poll(self):
        battery = Daly("mock", 9600, b"@")
        battery.request_data = Mock(return_value=pack(">bb??bhx", 16, 2, True, True, 0, 3))
        self.assertTrue(battery.read_status_data(None))
        self.assertEqual(len(battery.cells), 16)
        self.assertTrue(all(not cell.balance for cell in battery.cells))
        first = battery.cells[0]
        self.assertTrue(battery.read_status_data(None))
        self.assertIs(first, battery.cells[0])


class TestDalyReset(TestCase):
    def setUp(self):
        self.battery = Daly("mock", 9600, b"@")
        self.helper = object.__new__(DbusHelper)
        self.helper.battery = self.battery
        self.helper.callback_value_reset_soc_to = 100
        self.service = {}
        self.helper._dbusservice = _CachedDbusProxy(self.service)
        self.helper._dbusservice["/Settings/ResetSocToApply"] = 0
        self.stage = self.helper.callback_soc_reset_to
        self.apply = self.helper.callback_soc_reset_to_apply
        calc = patch.object(utils, "SOC_CALCULATION", False)
        calc.start()
        self.addCleanup(calc.stop)
        idle = patch("gi.repository.GLib.idle_add")
        self.idle = idle.start()
        self.addCleanup(idle.stop)

    def test_snapshot_rearm_and_serial_frame(self):
        for value in ("75.5", 0, 100, 100):
            self.assertTrue(self.stage("", value))
            self.assertIsNone(self.battery.soc_to_set)
            self.assertTrue(self.apply("", "1"))
            self.service["/Settings/ResetSocToApply"] = 1
            self.assertFalse(self.idle.call_args[0][0]())
            self.assertEqual(self.service["/Settings/ResetSocToApply"], 0)
            self.assertTrue(self.stage("", 42))
            self.assertFalse(self.apply("", 1))
            self.assertEqual(self.battery.soc_to_set, float(value))
            serial = Mock()
            self.battery.read_sentence = Mock(return_value=bytes([1]))
            self.assertTrue(self.battery.write_soc_and_datetime(serial))
            frame = serial.write.call_args[0][0]
            self.assertEqual(int.from_bytes(frame[10:12], "big"), int(float(value) * 10))
            self.assertFalse(self.battery.write_soc_and_datetime(serial))
            serial.write.assert_called_once()

    def test_invalid_inputs_and_noop(self):
        for value in (None, "bad", "nan", -1, 101, float("inf")):
            self.assertFalse(self.stage("", value))
            self.assertFalse(self.battery.callback_soc_reset_to("", value))
            self.assertFalse(self.apply("", value))
        self.assertFalse(self.apply("", 2))
        self.assertTrue(self.apply("", 0))
        self.assertIsNone(self.battery.soc_to_set)
        self.idle.assert_not_called()

    def test_calculated_soc_does_not_write_to_bms(self):
        with patch.object(utils, "SOC_CALCULATION", True):
            self.assertTrue(self.stage("", 50))
            self.assertTrue(self.apply("", 1))
            self.assertEqual(self.battery.soc_calc, 50)
            self.assertIsNone(self.battery.soc_to_set)
