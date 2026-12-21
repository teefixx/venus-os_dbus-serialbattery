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


def registered(mos_raw=0):
    device = Daly("/dev/ttyUSB0", 9600, b"@")
    device.custom_field = "serial"
    device.request_data = Mock(return_value=pack(">BB??BHB", 3, 2, True, True, 0, 123, mos_raw))
    assert device.read_status_data(None)
    helper = DbusHelper(device)
    helper.setup_instance = Mock(return_value=True)
    helper.settings = {"CustomName": "Test"}
    helper._dbusservice = Bus()
    assert helper.setup_vedbus()
    return helper, device, helper._dbusservice


def test_daly_fields_and_node_red_values():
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
        assert bus["/Dc/0/Power"] == 127.5
        assert bus["/Voltages/Diff"] == 0.444
        assert bus["/ConsumedAmphours"] is None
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
        assert bus["/Dc/0/Current"] == -18.75 and bus["/Soc"] == 41.5
        assert bus["/Dc/0/Power"] == -193.12
        assert bus["/Diagnostics/SuccessfulPolls"] == 2
        assert bus["/Voltages/Sum"] == 9.649
        assert bus["/CurrentAvg"] == -143.75
        for path in UNAVAILABLE_PATHS:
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


@pytest.mark.parametrize("fmt, path", [(1, "/Voltages/Diff"), (2, "/Cell/Diff"), (3, "/Cell/Diff")])
def test_zero_readings_and_missing_inputs(monkeypatch, fmt, path):
    monkeypatch.setattr("utils.BATTERY_CELL_DATA_FORMAT", fmt)
    h, b, bus = registered()
    b.voltage, b.current = 53.2, 0.0
    b.cell_min_voltage = b.cell_max_voltage = 3.32
    b.capacity = b.capacity_remain = 280.0
    h.publish_dbus()
    assert bus[path] == bus["/ConsumedAmphours"] == bus["/Dc/0/Power"] == 0
    b.capacity_remain = 0.0
    h.publish_dbus()
    assert bus["/ConsumedAmphours"] == -280
    b.capacity_remain = 280.001
    h.publish_dbus()
    assert bus["/ConsumedAmphours"] == -0.001
    b.init_values()
    h.publish_dbus()
    assert all(bus[key] is None for key in (path, "/ConsumedAmphours", "/Dc/0/Power", "/Dc/0/Current"))


def test_smoothing_is_per_device_and_survives_invalid_frames():
    h, b, bus = registered()
    other = Daly("/dev/ttyUSB1", 9600, b"@")

    def sample(device, current):
        device.request_data = Mock(return_value=pack(">HHHH", 532, 0, 30000 - 10 * current, 750))
        assert device.read_soc_data(None)

    sample(b, -20)
    sample(other, 40)
    h.publish_dbus()
    assert bus["/Dc/0/Power"] == -1064
    b.request_data.return_value = bytes(8)
    assert not b.read_soc_data(None)
    assert b.current == -20
    sample(b, 0)
    assert b.current == -18 and other.current == 40
    sample(b, 0)
    assert b.current == pytest.approx(-16.2)
    b.init_values()
    sample(b, 23)
    assert b.current == 23


def test_capacity_retry_only_at_discovery():
    b = Daly("mock", 9600, b"@")
    b.request_data = Mock(side_effect=[False, pack(">II", 280000, 3300), False])
    assert b.get_settings(None)
    assert b.capacity == 280
    assert [call.args[1] for call in b.request_data.call_args_list] == [bytes([0x50]), bytes([0x50]), bytes([0x53])]


@pytest.mark.parametrize("reply", [False, bytes(8), b"bad", pack(">II", 5000001, 3200)])
@pytest.mark.parametrize("fallback", [280, 314.5, None])
def test_capacity_fallback_for_node_red(monkeypatch, reply, fallback):
    monkeypatch.setattr("bms.daly.BATTERY_CAPACITY", fallback)
    b = Daly("mock", 9600, b"@")
    b.custom_field = "serial"
    b.request_data = Mock(side_effect=[reply, reply, False])
    assert b.get_settings(None)
    assert b.capacity == fallback
    b.capacity_remain = 230
    h = DbusHelper(b)
    h.setup_instance = Mock(return_value=True)
    h.settings = {"CustomName": "Test"}
    h._dbusservice = Bus()
    assert h.setup_vedbus()
    assert h._dbusservice["/InstalledCapacity"] == fallback
    assert h._dbusservice["/ConsumedAmphours"] == (230 - fallback if fallback is not None else None)


def test_rated_capacity_wins_on_first_try(monkeypatch):
    monkeypatch.setattr("bms.daly.BATTERY_CAPACITY", 280)
    b = Daly("mock", 9600, b"@")
    b.request_data = Mock(side_effect=[pack(">II", 304250, 3200), False])
    assert b.get_settings(None)
    assert b.capacity == 304.25
    assert [call.args[1] for call in b.request_data.call_args_list] == [bytes([0x50]), bytes([0x53])]


@pytest.mark.parametrize("fmt, prefix", [(1, "/Voltages"), (2, "/Cell"), (3, "/Cell")])
def test_cell_sum_requires_complete_set(monkeypatch, fmt, prefix):
    monkeypatch.setattr("utils.BATTERY_CELL_DATA_FORMAT", fmt)
    h, b, bus = registered()
    path = prefix + "/Sum"
    assert path not in bus.writable and bus[path] is None
    b.cells[0].voltage = 3.22
    h.publish_dbus()
    assert bus[path] is None
    b.request_data.return_value = pack(">BHHHx", 1, 3301, 3207, 3199)
    assert b.read_cells_volts(None)
    h.publish_dbus()
    assert bus[path] == 9.707
    b.request_data.return_value = pack(">BHHHx", 1, 3401, 0, 3456)
    assert not b.read_cells_volts(None)
    h.publish_dbus()
    assert bus[path] == 9.707
    b.init_values()
    h.publish_dbus()
    assert bus[path] is None


def test_current_average_uses_valid_samples_in_last_30_seconds():
    h, b, bus = registered()
    other = Daly("other", 9600, b"@")
    assert bus["/CurrentAvg"] is None and "/CurrentAvg" not in bus.writable

    def sample(amps):
        b.request_data.return_value = pack(">HHHH", 530, 0, 30000 - 10 * amps, 500)
        assert b.read_soc_data(None)
        h.publish_dbus()

    with patch("battery.monotonic") as clock:
        clock.return_value = 0
        sample(-30)
        assert bus["/CurrentAvg"] == -30
        other.record_current(100)
        clock.return_value = 5
        sample(0)
        assert bus["/CurrentAvg"] == -15 and bus["/Dc/0/Current"] == -27
        assert other.current_average() == 100
        clock.return_value = 10
        b.request_data.return_value = bytes(8)
        assert not b.read_soc_data(None)
        h.publish_dbus()
        assert bus["/CurrentAvg"] == -15
        clock.return_value = 29.9
        sample(30)
        assert bus["/CurrentAvg"] == 0
        clock.return_value = 30
        h.publish_dbus()
        assert bus["/CurrentAvg"] == 15
        clock.return_value = 61
        h.publish_dbus()
        assert bus["/CurrentAvg"] is None
        sample(10)
        b.init_values()
        h.publish_dbus()
        assert bus["/CurrentAvg"] is None
        sample(-2)
        assert bus["/CurrentAvg"] == -2


# (byte offset, warning bit, corresponding GUI alarm). The next bit is level 2.
@pytest.mark.parametrize(
    "offset,bit,name",
    [
        (0, 0, "HighCellVoltage"),
        (0, 2, "LowCellVoltage"),
        (0, 4, "HighVoltage"),
        (0, 6, "LowVoltage"),
        (1, 0, "HighChargeTemperature"),
        (1, 2, "LowChargeTemperature"),
        (1, 4, "HighTemperature"),
        (1, 6, "LowTemperature"),
        (2, 0, "HighChargeCurrent"),
        (2, 2, "HighDischargeCurrent"),
        (2, 6, "LowSoc"),
        (3, 0, "CellImbalance"),
    ],
)
def test_alarm_pairs(offset, bit, name):
    h, b, bus = registered()
    path = "/Alarms/" + name
    assert bus[path] is None and path not in bus.writable
    for bits, expected in [(1, 1), (2, 2), (3, 2), (0, 0)]:
        frame = bytearray(8)
        frame[offset] = bits << bit
        b.request_data.return_value = frame
        assert b.read_alarm_data(None)
        b.request_data.assert_called_with(None, bytes([0x98]))
        h.publish_dbus()
        assert bus[path] == expected
        assert not any(v for k, v in bus.items() if k.startswith("/Alarms/") and k != path)


@pytest.mark.parametrize(
    "offset,mask,name",
    [
        (4, 0x03, "HighInternalTemperature"),
        (4, 0xFC, "InternalFailure"),
        (5, 0x04, "BatteryTemperatureSensor"),
        (5, 0xFB, "InternalFailure"),
        (6, 0x03, "InternalFailure"),
    ],
)
def test_binary_hardware_faults(offset, mask, name):
    h, b, bus = registered()
    path = "/Alarms/" + name
    for bit in range(8):
        if mask & (1 << bit):
            frame = bytearray(8)
            frame[offset] = 1 << bit
            b.request_data.return_value = frame
            assert b.read_alarm_data(None)
            h.publish_dbus()
            assert bus[path] == 2
            assert not any(v for k, v in bus.items() if k.startswith("/Alarms/") and k != path)
    b.request_data.return_value = bytes(8)
    assert b.read_alarm_data(None)
    h.publish_dbus()
    assert bus[path] == 0


def test_simultaneous_alarms_invalid_frame_and_offline_reset():
    h, b, bus = registered()
    b.request_data.return_value = bytes([0x12, 0, 0, 1, 2, 0x0C, 0, 0])
    assert b.read_alarm_data(None)
    h.publish_dbus()
    paths = {k: v for k, v in bus.items() if k.startswith("/Alarms/") and k != "/Alarms/BmsCable"}
    assert len(paths) == 15
    assert paths["/Alarms/HighCellVoltage"] == 2 and paths["/Alarms/HighVoltage"] == 1
    assert paths["/Alarms/CellImbalance"] == 1
    assert paths["/Alarms/BatteryTemperatureSensor"] == paths["/Alarms/InternalFailure"] == paths["/Alarms/HighInternalTemperature"] == 2
    for reply in [False, bytes(7), bytes(9)]:
        b.request_data.return_value = reply
        assert not b.read_alarm_data(None)
        h.publish_dbus()
        assert all(bus[k] == v for k, v in paths.items())
    b.init_values()
    h.publish_dbus()
    assert all(bus[k] is None for k in paths)


def test_unrelated_flags_and_polarity(monkeypatch):
    h, b, bus = registered()
    monkeypatch.setattr("bms.daly.INVERT_CURRENT_MEASUREMENT", -1)
    b.request_data.return_value = bytes([0, 0, 0x39, 0xFC, 0, 0, 0xFC, 0xFF])
    assert b.read_alarm_data(None)
    h.publish_dbus()
    alarms = {k: v for k, v in bus.items() if k.startswith("/Alarms/") and v}
    assert alarms == {"/Alarms/HighChargeCurrent": 2, "/Alarms/HighDischargeCurrent": 1}


@pytest.mark.parametrize("raw,expected", [(0, None), (255, None), (166, None), (165, 125), (35, -5), (40, 0), (64, 24), (65, 25)])
def test_mos_temperature_at_registration(raw, expected):
    h, b, bus = registered(raw)
    path = "/System/MOSTemperature"
    assert bus[path] == expected and path not in bus.writable
    assert bus["/History/ChargeCycles"] == 123
    b.request_data.return_value = pack(">BBBBxxxx", 61, 1, 59, 2)
    assert b.read_temperature_range_data(None)
    h.publish_dbus()
    assert bus[path] == expected
    assert bus["/Dc/0/Temperature"] == 21 and bus["/System/MinCellTemperature"] == 19
    b.init_values()
    h.publish_dbus()
    assert bus[path] is None


def test_optional_mos_poll_and_recovery():
    path = "/System/MOSTemperature"
    with patch("bms.daly.monotonic", return_value=0) as clock, patch("bms.daly.open_serial_port") as port:
        h, b, bus = registered(64)
        cells = b.cells
        other = registered(65)[2]
        for name in ("soc_data", "fed_data", "cell_voltage_range_data", "temperature_range_data", "balance_state", "cells_volts"):
            setattr(b, "read_" + name, Mock(return_value=True))
        alarm = bytearray(8)
        replies = iter([65, False, bytes(7), bytes(9), bytes([4]) + bytes(6) + bytes([63]), 0, 64, 66])
        requests = []

        def read(ser, cmd, **kwargs):
            if cmd == b.command_alarm:
                return alarm
            assert cmd == b.command_status and kwargs == {"timeout": 0.15}
            requests.append(clock.return_value)
            reply = next(replies)
            if type(reply) is int:
                return pack(">BB??BHB", 3, 2, False, False, 0, 999, reply)
            return reply

        b.request_data.side_effect = read
        loop = Mock()
        # Good sample, missing or invalid frames, recovery, MOS sensor faults, recovery.
        expected = [24] * 5 + [25] * 5 + [None] * 25 + [24] + [None] * 4 + [26]
        for tick, value in enumerate(expected):
            clock.return_value = tick
            alarm[4] = {36: 4, 37: 8, 38: 1}.get(tick, 0)
            h.publish_battery(loop)
            loop.quit.assert_not_called()
            assert bus[path] == value
            assert bus["/Diagnostics/SuccessfulPolls"] == tick + 1
            assert bus["/Diagnostics/FailedPolls"] == bus["/Alarms/BmsCable"] == 0
            assert b.cells is cells and b.cell_count == 3 and b.charge_cycles == 123
            assert other[path] == 25
        assert requests == list(range(5, 41, 5))
        assert b.read_balance_state.call_count == 9
        assert port.call_count == 1


def test_mos_refresh_budget_and_bad_checksum():
    with patch("bms.daly.monotonic", return_value=0) as clock, patch("bms.daly.open_serial_port") as port, patch("bms.daly.sleep"):
        h, b, bus = registered(64)
        del b.request_data
        for name in ("soc_data", "fed_data", "cell_voltage_range_data", "alarm_data", "temperature_range_data", "balance_state", "cells_volts"):
            setattr(b, "read_" + name, Mock(return_value=True))
        ser = port.return_value
        ser.read_until.return_value = bytes([0xA5])
        ser.read.return_value = bytes.fromhex("01 94 08 03 02 00 00 00 00 7B 41 00")
        clock.return_value = 5

        def slow_cells(ser):
            clock.return_value = 5.8
            return True

        b.read_cells_volts.side_effect = slow_cells
        assert b.refresh_data()
        ser.write.assert_not_called()
        assert b.temperature_mos is None
        b.read_cells_volts.side_effect = None
        clock.return_value = 6
        h.publish_battery(Mock())
        assert ser.write.call_count == 1 and ser.write.call_args.args[0][2] == 0x94
        assert bus["/System/MOSTemperature"] is None
        assert bus["/Diagnostics/ChecksumErrors"] == 1
        assert bus["/Diagnostics/SuccessfulPolls"] == 2

        def timeout(*args, **kwargs):
            clock.return_value += 0.1
            return b""

        clock.return_value = 11
        ser.read_until.side_effect = timeout
        h.publish_battery(Mock())
        assert ser.write.call_count == 2
        assert bus["/Diagnostics/Timeouts"] == 1 and bus["/Diagnostics/FailedPolls"] == 0
        assert bus["/System/MOSTemperature"] is None

        clock.return_value = 16
        ser.read_until.side_effect = None
        data = bytes.fromhex("01 94 08 03 02 00 00 00 00 7B 41")
        ser.read.return_value = data + bytes([(0xA5 + sum(data)) & 255])
        h.publish_battery(Mock())
        assert ser.write.call_count == 3
        assert bus["/System/MOSTemperature"] == 25 and bus["/Diagnostics/SuccessfulPolls"] == 4
