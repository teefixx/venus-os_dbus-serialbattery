"""Offline serial and Venus contract checks. No system bus or hardware."""

import runpy
import sys
from pathlib import Path
from struct import pack
from unittest.mock import MagicMock, Mock, patch

import pytest
import utils
from bms.daly import Daly, detect_daly
from dbushelper import DbusHelper


def battery():
    return Daly("mock", 9600, b"@")


def test_daly_only():
    with patch("bms.daly.Daly") as device, patch("bms.daly.sleep"):
        device.return_value.test_connection.return_value = False
        assert detect_daly("mock") is None
        assert [c.args for c in device.call_args_list] == [("mock", 9600, b"@"), ("mock", 9600, b"\x80")] * 3


def test_registration():
    h = object.__new__(DbusHelper)
    h.battery = b = battery()
    b.custom_field = "test"
    b.capacity = 100
    b.request_data = Mock(return_value=pack(">bb??bhx", 16, 2, True, True, 0, 3))
    assert b.read_status_data(None)
    h.setup_instance = Mock(return_value=True)
    h._dbusservice = MagicMock()
    h.instance = h.callback_value_reset_soc_to = h.bms_cable_alarm = 0
    h.settings = {"CustomName": "Test"}
    h._dbusname = h.bms_id = "mock"
    with patch.object(utils, "BATTERY_CELL_DATA_FORMAT", 1):
        assert h.setup_vedbus()
    h._dbusservice.add_path.assert_any_call("/ProductId", 0xBA77)
    paths = {c.args[0]: c.kwargs for c in h._dbusservice.add_path.call_args_list}
    required = set("""/Capacity /ConsumedAmphours /CustomName /Dc/0/Current /Dc/0/Power /Dc/0/Temperature
        /Dc/0/Voltage /DeviceName /History/ChargeCycles /InstalledCapacity /Io/AllowToCharge /Io/AllowToDischarge
        /Settings/ResetSocTo /Settings/ResetSocToApply /Soc /System/MaxCellVoltage /System/MaxVoltageCellId
        /System/MinCellVoltage /System/MinVoltageCellId /Voltages/Diff""".split())
    required.update(f"/Voltages/Cell{i}" for i in range(1, 17))
    assert len(required) == 36 and required <= paths.keys()
    for path in ("/CustomName", "/Settings/ResetSocTo", "/Settings/ResetSocToApply"):
        assert paths[path]["writeable"] and callable(paths[path]["onchangecallback"])
    for key in b.diagnostics:
        assert paths["/Diagnostics/" + key]["writeable"] is False


def test_loss_and_recovery():
    h = object.__new__(DbusHelper)
    h.battery = b = MagicMock(online=True, state=9, error_code_last_reset_check=0, diagnostics={})
    b.get_min_cell_voltage.return_value = b.get_max_cell_voltage.return_value = None
    b.temperature_1 = b.temperature_2 = b.temperature_3 = b.temperature_4 = b.temperature_mos = None
    h.error = dict(cleared=True, count=0, timestamp_first=None, timestamp_last=None)
    h.cell_voltages_good = h.disconnect_threshold = None
    h.publish_dbus = Mock()
    h._dbusservice = {}
    loop = Mock()
    with patch("dbushelper.monotonic") as clock, patch.object(utils, "BLOCK_ON_DISCONNECT", False):
        for t, ok, online in [(0, False, 1), (1, True, 1), (12, False, 1), (13, False, 1), (22, False, 0), (23, True, 1), (26, False, 1), (86, False, 0)]:
            clock.return_value = t
            b.refresh_data.return_value = ok
            h.publish_battery(loop)
            assert h._dbusservice["/Connected"] == online
            assert loop.quit.call_count == int(t == 86)
    assert h._dbusservice["/Alarms/BmsCable"] == 2


def simulated():
    b = battery()
    for name in ("soc_data", "fed_data", "cell_voltage_range_data", "alarm_data", "temperature_range_data", "cells_volts"):
        setattr(b, "read_" + name, Mock(return_value=True))
    return b


def test_poll_budget():
    b = simulated()
    with patch("bms.daly.open_serial_port") as port, patch("bms.daly.monotonic") as clock:
        for tick in range(60):
            clock.return_value = tick
            assert b.refresh_data()
        assert port.call_count == 1
        assert b.read_cells_volts.call_count == b.read_alarm_data.call_count == 60
        assert b.diagnostics["SuccessfulPolls"] == 60
        b.disconnect()
        port.return_value.close.assert_called_once()


def test_reopen():
    b = simulated()
    b.read_soc_data.side_effect = [False, False, False, True, OSError(), True]
    with patch("bms.daly.open_serial_port") as port:
        assert [b.refresh_data() for _ in range(6)] == [False] * 3 + [True, False, True]
        assert port.call_count == 3
        assert b.diagnostics["Reconnects"] == 2
        assert b.diagnostics["FailedPolls"] == 4
        assert b.diagnostics["ConsecutiveFailures"] == 0


def test_frames():
    b = battery()
    ser = Mock(port="mock")
    ser.read_until.return_value = b"\xa5"
    data = bytes([1, 144, 8]) + bytes(8)
    frame = data + bytes([(165 + sum(data)) & 255])
    ser.read.side_effect = [frame[:2], frame[2:], data + b"\0", bytes(12)]
    assert b.read_sentence(ser, b"\x90") == bytes(8)
    assert not b.read_sentence(ser, b"\x90")
    assert not b.read_sentence(ser, b"\x90")
    ser.read_until.return_value = b""
    assert not b.read_sentence(ser, b"\x90", timeout=0)
    assert [b.diagnostics[k] for k in ("Timeouts", "InvalidFrames", "ChecksumErrors")] == [1, 1, 1]


def test_retry_and_atomic_cells():
    b = battery()
    b.request_data = Mock(side_effect=[pack(">hhhh", 512, 0, 30000, n) for n in (1100, 750)])
    assert b.read_soc_data(None) and b.soc == 75
    b.cells = [Mock(voltage=3.2) for _ in range(4)]
    b.cell_count = 4
    b.request_data = Mock(return_value=pack(">Bhhhx", 1, 3300, 3300, 3300) * 2)
    assert not b.read_cells_volts(None)
    assert all(c.voltage == 3.2 for c in b.cells)


def test_one_shot():
    with patch.object(sys.modules["dbus.mainloop.glib"], "DBusGMainLoop", create=True):
        main = runpy.run_path(str(Path(__file__).parents[1] / "dbus-serialbattery/dbus-serialbattery.py"))
    poll = main["poll_battery"]
    with patch.dict(poll.__globals__, monotonic=Mock(side_effect=[0, 0.25, 1, 3])), patch.object(main["GLib"], "timeout_add") as timer:
        for delay in (750, 50):
            assert poll(Mock(), {0: Mock()}, 1000) is False
            assert timer.call_args.args[0] == delay
        assert timer.call_count == 2


def test_no_fallback_identity_without_capacity(monkeypatch):
    monkeypatch.setattr("bms.daly.BATTERY_CAPACITY", None)
    b = battery()
    b.request_data = Mock(return_value=False)
    assert not b.get_settings(None)
    b.custom_field = "test"
    assert b.get_settings(None)
    assert b.unique_identifier() == "test"


def test_unavailable_port():
    b = battery()
    with patch.object(utils.serial, "Serial", side_effect=utils.serial.SerialException("missing")) as port:
        assert not b.refresh_data()
        assert port.call_count == 1
        assert b.diagnostics["FailedPolls"] == 1


def test_serial_poll_and_16_cells_with_node_red_values():
    b = battery()
    b.custom_field = "test"
    b.request_data = Mock(return_value=pack(">II", 100000, 3300))
    assert b.read_capacity(None)
    b.request_data.assert_called_once_with(None, bytes([0x50]))
    b.request_data = Mock(return_value=pack(">BB??BHx", 16, 2, True, True, 0, 101))
    assert b.read_status_data(None)
    del b.request_data
    h = DbusHelper(b)
    h._dbusservice = {}
    loop = Mock()
    payloads = [
        (0x90, pack(">HHHH", 530, 0, 30125, 854)),
        (0x93, pack(">B??BI", 1, True, True, 0, 78990)),
        (0x91, pack(">HBHBxx", 3321, 10, 3301, 5)),
        (0x98, bytes(8)),
        (0x92, pack(">BBBBxxxx", 67, 2, 61, 1)),
    ]
    for i in range(6):
        payloads.append((0x95, pack(">BHHHx", i + 1, 3301 + i, 3302 + i, 3303 + i)))
    replies = []
    for command, data in payloads:
        raw = bytes([1, command, 8]) + data
        replies.append(raw + bytes([(165 + sum(raw)) & 255]))
    with patch("bms.daly.open_serial_port") as port, patch("bms.daly.sleep"):
        ser = port.return_value
        ser.read_until.return_value = b"\xa5"
        ser.read.side_effect = replies
        h.publish_battery(loop)
        assert [call.args[0][2] for call in ser.write.call_args_list] == [0x90, 0x93, 0x91, 0x98, 0x92, 0x95]
        loop.quit.assert_not_called()
    data = h._dbusservice
    assert data["/Connected"] == 1 and data["/Dc/0/Current"] == -12.5
    assert data["/Capacity"] == 78.99 and data["/Soc"] == 85.4
    assert data["/ConsumedAmphours"] == -21.01
    assert data["/Dc/0/Power"] == -662.5
    assert data["/Voltages/Diff"] == 0.020
    assert data["/Voltages/Sum"] == 52.866
    assert data["/CurrentAvg"] == -12.5
    assert data["/System/MaxVoltageCellId"] == "C10"
    assert data["/Voltages/Cell16"] == 3.306 and len([p for p in data if p.startswith("/Voltages/Cell")]) == 16
    assert data["/Diagnostics/SuccessfulPolls"] == 1


def test_old_calculation_keys_do_not_load_algorithms(tmp_path):
    import shutil

    for name in ("config.default.ini", "utils.py"):
        shutil.copy(Path(utils.__file__).parent / name, tmp_path)
    (tmp_path / "config.ini").write_text("[DEFAULT]\nCVCM_ENABLE = True\nCCCM_SOC_ENABLE = True\nHISTORY_ENABLE = True\nTIME_TO_SOC_POINTS = 10,20\n")
    config = runpy.run_path(str(tmp_path / "utils.py"))
    assert config["validate_config_values"]()
    assert not {"CVCM_ENABLE", "CCCM_SOC_ENABLE", "HISTORY_ENABLE", "TIME_TO_SOC_POINTS", "calc_linear_relationship"}.intersection(config)


def test_capacity_config(tmp_path):
    import shutil

    for name in ("config.default.ini", "utils.py"):
        shutil.copy(Path(utils.__file__).parent / name, tmp_path)
    for entry, expected, valid in [
        ("", 280.0, True),
        ("BATTERY_CAPACITY = 314.5", 314.5, True),
        ("BATTERY_CAPACITY =", None, True),
        ("BATTERY_CAPACITY = 0", None, False),
        ("BATTERY_CAPACITY = -1", None, False),
        ("BATTERY_CAPACITY = 5001", None, False),
        ("BATTERY_CAPACITY = nan", None, False),
        ("BATTERY_CAPACITY = inf", None, False),
        ("BATTERY_CAPACITY = invalid", None, False),
    ]:
        (tmp_path / "config.ini").write_text("[DEFAULT]\n" + entry + "\n")
        config = runpy.run_path(str(tmp_path / "utils.py"))
        assert config["validate_config_values"]() is valid
        assert config["BATTERY_CAPACITY"] == expected


def code_frames(code):
    raw = code.ljust(35, b"\0")
    return b"".join(bytes([i + 1]) + raw[7 * i : 7 * i + 7] for i in range(5))


def test_no_registration_for_incomplete_identity(monkeypatch):
    monkeypatch.setattr("bms.daly.BATTERY_CAPACITY", 99)
    with patch("bms.daly.open_serial_port", return_value=MagicMock()), patch("bms.daly.sleep"), patch.object(
        Daly, "read_status_data", return_value=True
    ), patch.object(Daly, "read_soc_data", return_value=True), patch.object(Daly, "request_data", return_value=False) as request:
        assert detect_daly("mock", "0x40") is None
        assert request.call_count == 9
    for bad in (False, b"short", bytes(40), code_frames(b"\xff"), code_frames(b"BAD")[:32] + code_frames(b"BAD")[:8]):
        b = battery()
        b.request_data = Mock(return_value=bad)
        assert not b.read_battery_code(None)
        assert not b.custom_field


def test_daly_identity_retry_and_capacity_fallback(monkeypatch):
    monkeypatch.setattr("bms.daly.BATTERY_CAPACITY", 99)
    with patch("bms.daly.open_serial_port", return_value=MagicMock()), patch("bms.daly.sleep"), patch.object(
        Daly, "read_status_data", return_value=True
    ), patch.object(Daly, "read_soc_data", return_value=True), patch.object(
        Daly, "request_data", side_effect=[False] * 4 + [code_frames(b"PACK TWO"), False, False, False]
    ):
        b = detect_daly("mock", "0x40")
        assert b.unique_identifier() == "PACK_TWO"
        assert b.capacity == 99


def test_blank_serial_requires_valid_date_and_measured_capacity(monkeypatch):
    monkeypatch.setattr("bms.daly.BATTERY_CAPACITY", 99)
    valid = pack(">5B3x", 0, 0, 24, 2, 29)
    rated = pack(">II", 280000, 3200)
    for capacity, date in [(False, False), (False, valid), (rated, False), (rated, bytes(8)), (rated, pack(">5B3x", 0, 0, 23, 2, 29)), (rated, valid)]:
        b = battery()
        b.request_data = Mock(side_effect=[code_frames(b"")] * 3 + ([capacity] if capacity else [False, False]) + [date])
        assert b.read_battery_code(None)
        if capacity and date == valid:
            assert b.get_settings(None)
            assert b.unique_identifier() == "20240229_280"
        else:
            assert not b.get_settings(None)
            with pytest.raises(ValueError):
                b.unique_identifier()


def test_explicit_port_identity(monkeypatch):
    monkeypatch.setattr("bms.daly.USE_PORT_AS_UNIQUE_ID", True)
    b = battery()
    b.request_data = Mock(return_value=False)
    assert b.read_battery_code(None) and b.get_settings(None)
    assert b.unique_identifier() == utils.generate_unique_identifier(b.port, b.address)
