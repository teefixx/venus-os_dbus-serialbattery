"""Daly RS485 field mapping, including deliberately inconsistent measurement sets."""

from struct import pack
from unittest.mock import Mock, patch

import pytest

from bms.daly import Daly
from dbushelper import DbusHelper, UNAVAILABLE_PATHS


class Bus(dict):
    def __init__(self):
        self.writable = set()

    def add_path(self, name, value, **options):
        assert name not in self
        self[name] = value
        if options.get("writeable"):
            self.writable.add(name)

    def register(self):
        pass


def registered():
    device = Daly("/dev/ttyUSB0", 9600, b"@")
    device.custom_field = "serial"
    device.request_data = Mock(return_value=pack(">BB??BHx", 3, 2, True, True, 0, 123))
    assert device.read_status_data(None)
    helper = DbusHelper(device)
    helper.setup_instance = Mock(return_value=True)
    helper.settings = {"CustomName": "Test"}
    helper._dbusservice = Bus()
    assert helper.setup_vedbus()
    return helper, device, helper._dbusservice


def test_direct_fields_with_no_derived_values():
    helper, b, bus = registered()
    frames = {
        b.command_soc: pack(">HHHH", 102, 0, 29875, 760),
        b.command_fet: pack(">B??BI", 0, True, False, 0, 45234),
        b.command_minmax_cell_volts: pack(">HBHBxx", 3456, 1, 3012, 2),
        b.command_minmax_temperature: pack(">BBBBxxxx", 71, 5, 53, 3),
        b.command_alarm: bytes([48, 2, 128, 0, 0, 0, 0, 0]),
        b.command_cell_balance: pack(">Q", 1 << 48),
        b.command_cell_volts: pack(">BHHHx", 1, 3210, 3207, 3232),
    }
    b.request_data.side_effect = lambda ser, cmd, **kw: frames[cmd]
    loop = Mock()
    with patch("bms.daly.open_serial_port") as port:
        helper.publish_battery(loop)
        assert bus["/Soc"] == 76 and bus["/Capacity"] == 45.234
        assert bus["/Dc/0/Voltage"] == 10.2 and bus["/Dc/0/Current"] == 12.5
        assert bus["/Dc/0/Temperature"] == 31
        assert bus["/System/MinCellTemperature"] == 13 and bus["/System/MaxCellTemperature"] == 31
        assert bus["/System/MinTemperatureCellId"] == 3 and bus["/System/MaxTemperatureCellId"] == 5
        assert bus["/History/ChargeCycles"] == 123
        assert bus["/System/MinCellVoltage"] == 3.012 and bus["/System/MinVoltageCellId"] == "C2"
        assert bus["/System/MaxCellVoltage"] == 3.456 and bus["/System/MaxVoltageCellId"] == "C1"
        assert bus["/Voltages/Cell1"] == 3.210 and bus["/Balances/Cell1"] == 1
        assert bus["/Io/AllowToCharge"] == 1 and bus["/Io/AllowToDischarge"] == 0
        assert bus["/Alarms/LowSoc"] == bus["/Alarms/HighVoltage"] == bus["/Alarms/HighChargeTemperature"] == 2
        frames[b.command_soc] = pack(">HHHH", 103, 0, 33000, 415)
        helper.publish_battery(loop)
        assert bus["/Dc/0/Current"] == -300 and bus["/Soc"] == 41.5
        assert bus["/Diagnostics/SuccessfulPolls"] == 2
        for path in (*UNAVAILABLE_PATHS, "/Voltages/Diff", "/Voltages/Sum"):
            assert bus[path] is None and path not in bus.writable
        assert bus.writable == {
            "/CustomName",
            "/Settings/ResetSocTo",
            "/Settings/ResetSocToApply",
            "/Settings/ForceChargingOff",
            "/Settings/ForceDischargingOff",
        }
        port.return_value.write.assert_not_called()
        loop.quit.assert_not_called()


def test_no_capacity_or_cell_estimates():
    helper, b, bus = registered()
    b.request_data.return_value = bytes(8)
    assert not b.read_capacity(None) and b.capacity is None
    b.soc = 75
    b.cells[0].voltage = 3.3
    helper.publish_dbus()
    assert bus["/Capacity"] is None and bus["/System/MaxCellVoltage"] is None
    assert bus["/Dc/0/Temperature"] is None


@pytest.mark.parametrize("charge,opcode", [(True, 0xDA), (False, 0xD9)])
def test_explicit_mos_write_uses_detected_address(charge, opcode):
    b = Daly("mock", 9600, b"\x80")
    ser = Mock()
    b.read_sentence = Mock(return_value=b"\x00")
    assert not b.write_charge_discharge_mos(ser)
    command = b.callback_charging_force_off if charge else b.callback_discharging_force_off
    assert command("", 1)
    assert b.write_charge_discharge_mos(ser)
    assert not b.write_charge_discharge_mos(ser)
    ser.write.assert_called_once()
    message = ser.write.call_args.args[0]
    assert message[:5] == bytes([0xA5, 0x80, opcode, 8, 0])
    assert message[12] == sum(message[:12]) & 255


def test_offline_withdraws_permissions():
    helper, b, bus = registered()
    b.online = b.charge_fet = b.discharge_fet = True
    helper.publish_dbus()
    assert bus["/Io/AllowToCharge"] == bus["/Io/AllowToDischarge"] == 1
    b.online = False
    b.init_values()
    helper.publish_dbus()
    assert bus["/Io/AllowToCharge"] == bus["/Io/AllowToDischarge"] == 0
