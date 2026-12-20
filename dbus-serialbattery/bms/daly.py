# -*- coding: utf-8 -*-

# Notes
# Updated by https://github.com/transistorgit

from battery import Battery, Cell
from utils import (
    bytearray_to_string,
    get_connection_error_message,
    open_serial_port,
    logger,
    SOC_CALCULATION,
    BATTERY_CAPACITY,
    INVERT_CURRENT_MEASUREMENT,
    MIN_CELL_VOLTAGE,
    capture_raw_data,
)
from struct import unpack_from, pack_into
from time import monotonic, sleep
from datetime import datetime
from re import sub
import sys


def detect_daly(port, address=None):
    """Probe only the configured address or the two standard Daly addresses."""
    addresses = [bytes.fromhex(address.replace("0x", ""))] if address else [bytes([64]), bytes([128])]
    for attempt in range(3):
        for candidate in addresses:
            if len(candidate) != 1:
                raise ValueError("Daly requires a single-byte address")
            device = Daly(port, 9600, candidate)
            if device.test_connection() and device.validate_data():
                return device
        if attempt < 2:
            sleep(0.5)
    return None


class Daly(Battery):
    def __init__(self, port, baud, address):
        super(Daly, self).__init__(port, baud, address)
        self.charger_connected = None
        self.load_connected = None
        self.address = address
        self.cell_min_voltage = None
        self.cell_max_voltage = None
        self.cell_min_no = None
        self.cell_max_no = None
        self.poll_interval = 1000
        self.type = self.BATTERYTYPE
        self.has_settings = True
        self.soc_reset_to = 0
        self.soc_to_set = None
        self.runtime = 0  # TROUBLESHOOTING for no reply errors
        self.trigger_force_disable_discharge = None
        self.trigger_force_disable_charge = None
        self.keep_open = True
        self._serial = None
        self._last_success = None
        self._total_seconds = 0.0
        self._opened = False
        self.diagnostics = dict(
            SuccessfulPolls=0,
            FailedPolls=0,
            ConsecutiveFailures=0,
            InvalidFrames=0,
            Timeouts=0,
            ChecksumErrors=0,
            Reconnects=0,
            LastSuccessAgeSeconds=-1,
            LastSuccessDurationMs=-1,
            AveragePollMs=0,
        )
        self._next_balance = 0.0
        self._failed_cycles = 0
        # list of available callbacks, in order to display the buttons in the GUI
        self.callbacks_available = [
            "callback_charging_force_off",
            "callback_discharging_force_off",
            "callback_soc_reset_to",
        ]
        self.history.exclude_values_to_calculate = ["charge_cycles"]

    # command bytes [StartFlag=A5][Address=40][Command=94][DataLength=8][8x fill bytes][checksum]
    # use 0xAA (or 0x55) as fill bytes to allow the daly's "weak" uart to sync better
    # this reduces read errors dramatically
    command_base = b"\xa5\x40\x94\x08\xaa\xaa\xaa\xaa\xaa\xaa\xaa\xaa\x00"
    command_set_soc = b"\x21"
    command_rated_params = b"\x50"
    command_batt_details = b"\x53"
    command_batt_code = b"\x57"
    command_soc = b"\x90"
    command_minmax_cell_volts = b"\x91"  # no reply
    command_minmax_temperature = b"\x92"  # no reply
    command_fet = b"\x93"  # no reply
    command_status = b"\x94"
    command_cell_volts = b"\x95"
    command_temperature = b"\x96"
    command_cell_balance = b"\x97"  # no reply
    command_alarm = b"\x98"  # no reply
    command_disable_discharge_mos = b"\xd9"
    command_disable_charge_mos = b"\xda"

    BATTERYTYPE = "Daly"
    LENGTH_CHECK = 1
    LENGTH_POS = 3
    CURRENT_ZERO_CONSTANT = 30000
    TEMP_ZERO_CONSTANT = 40

    def test_connection(self):
        """
        call a function that will connect to the battery, send a command and retrieve the result.
        The result or call should be unique to this BMS. Battery name or version, etc.
        Return True if success, False for failure
        """
        result = False
        try:
            port = open_serial_port(self.port, self.baud_rate)
            if port is None:
                return False
            with port as ser:
                result = self.read_status_data(ser)
                # get first data to show in startup log, only if result is true
                result = result and self.read_soc_data(ser)
                result = result and self.read_battery_code(ser)
                result = result and self.get_settings(ser)

        except Exception:
            (
                exception_type,
                exception_object,
                exception_traceback,
            ) = sys.exc_info()
            file = exception_traceback.tb_frame.f_code.co_filename
            line = exception_traceback.tb_lineno
            logger.error(f"Exception occurred: {repr(exception_object)} of type {exception_type} in {file} line #{line}")
            result = False

        # give the user a feedback that no BMS was found
        if not result:
            get_connection_error_message(self.online)

        return result

    def get_settings(self, ser):
        self.read_capacity(ser)
        self.read_production_date(ser)
        # Without a serial code the inherited identifier needs a numeric capacity.
        # Retry detection instead of registering an invented identity.
        return bool(self.custom_field) or self.capacity is not None

    def disconnect(self):
        port, self._serial = self._serial, None
        self._next_balance = 0.0
        if port is not None:
            try:
                port.close()
            except OSError:
                logger.debug("Daly port already gone")

    def refresh_data(self):
        started = monotonic()
        stats = self.diagnostics
        success = False
        try:
            if self._serial is None:
                self._serial = open_serial_port(self.port, self.baud_rate, polling=True)
                if self._serial is None:
                    return False
                self._serial.write_timeout = 0.5
                if self.keep_open and self._opened:
                    stats["Reconnects"] += 1
                self._opened = True
            ser = self._serial
            # Always poll alarms, permissions and all Node-RED measurements.
            success = self.read_soc_data(ser)
            success = self.read_fed_data(ser) and success
            success = self.read_cell_voltage_range_data(ser) and success
            success = self.read_alarm_data(ser) and success
            success = self.read_temperature_range_data(ser) and success
            if monotonic() >= self._next_balance:
                if self.read_balance_state(ser):
                    self._next_balance = monotonic() + 5.0
                else:
                    success = False
            success = self.read_cells_volts(ser) and success
            if success:
                self.write_soc_and_datetime(ser)
            # Preserve explicit MOS control even on partial measurement failures.
            self.write_charge_discharge_mos(ser)
            return success
        except OSError:
            success = False
            self.disconnect()
            return False
        finally:
            now = monotonic()
            elapsed = now - started
            self._total_seconds += elapsed
            stats["SuccessfulPolls" if success else "FailedPolls"] += 1
            total = stats["SuccessfulPolls"] + stats["FailedPolls"]
            stats["AveragePollMs"] = round(self._total_seconds * 1000 / total)
            if success:
                self._last_success = now
                stats["LastSuccessDurationMs"] = round(elapsed * 1000)
                self._failed_cycles = 0
            else:
                # Never replay a command after losing contact with a device.
                if self.soc_to_set is not None or self.trigger_force_disable_charge is not None or self.trigger_force_disable_discharge is not None:
                    logger.warning("Discarding pending Daly commands after communication failure")
                self.soc_to_set = self.trigger_force_disable_charge = self.trigger_force_disable_discharge = None
                self._failed_cycles += 1
                if self._failed_cycles == 1 or self._failed_cycles % 60 == 0:
                    logger.warning("Daly poll failed on %s (%d consecutive)", self.port, self._failed_cycles)
            stats["ConsecutiveFailures"] = self._failed_cycles
            if self._last_success is not None:
                stats["LastSuccessAgeSeconds"] = int(now - self._last_success)
            if not self.keep_open or (self._failed_cycles and self._failed_cycles % 3 == 0):
                self.disconnect()

    def read_status_data(self, ser):
        read_tries = 1

        # try to read data 3 times
        while read_tries <= 3:
            read_tries += 1
            status_data = self.request_data(ser, self.command_status)
            # check if connection success
            if status_data is False:
                logger.debug("No data received in read_status_data()")
                continue

            try:
                (
                    cell_count,
                    temperature_sensors,
                    self.charger_connected,
                    self.load_connected,
                    state,
                    self.history.charge_cycles,
                ) = unpack_from(">bb??bhx", status_data)
            except Exception:
                return False

            if cell_count > 0:
                self.cell_count = cell_count
                # D-Bus registers cell paths before the first voltage poll.
                if len(self.cells) != self.cell_count:
                    self.cells = [Cell(False) for _ in range(self.cell_count)]

                self.hardware_version = "DalyBMS " + str(self.cell_count) + "S" + (" (" + self.production + ")" if self.production else "")

                logger.debug(self.hardware_version)

                return True

        return False

    def read_soc_data(self, ser):

        for _ in range(3):
            data = self.request_data(ser, self.command_soc)
            if data is False:
                continue
            voltage, _, current, soc = unpack_from(">hhhh", data)
            voltage /= 10
            current = (current - self.CURRENT_ZERO_CONSTANT) / -10 * INVERT_CURRENT_MEASUREMENT
            soc /= 10
            if not (8 <= voltage <= 70 and abs(current) < 1000 and 0 <= soc <= 100):
                continue
            # Only commit a complete valid sample, including the smoothing state.
            self.voltage = voltage
            self.current = 0.1 * current + 0.9 * (self.current or 0)
            self.soc = soc
            return True
        return False

    def read_alarm_data(self, ser):
        alarm_data = self.request_data(ser, self.command_alarm)
        # check if connection success
        if alarm_data is False:
            logger.warning("No data received in read_alarm_data()")
            return False

        (
            al_volt,
            al_temp,
            al_crnt_soc,
            al_diff,
            al_mos,
            al_misc1,
            al_misc2,
            al_fault,
        ) = unpack_from(">bbbbbbbb", alarm_data)

        if al_volt & 48:
            # High voltage levels - Alarm
            self.protection.high_voltage = 2
        elif al_volt & 15:
            # High voltage Warning levels - Pre-alarm
            self.protection.high_voltage = 1
        else:
            self.protection.high_voltage = 0

        if al_volt & 128:
            # Low voltage level - Alarm
            self.protection.low_voltage = 2
        elif al_volt & 64:
            # Low voltage Warning level - Pre-alarm
            self.protection.low_voltage = 1
        else:
            self.protection.low_voltage = 0

        if al_temp & 2:
            # High charge temp - Alarm
            self.protection.high_charge_temperature = 2
        elif al_temp & 1:
            # High charge temp - Pre-alarm
            self.protection.high_charge_temperature = 1
        else:
            self.protection.high_charge_temperature = 0

        if al_temp & 8:
            # Low charge temp - Alarm
            self.protection.low_charge_temperature = 2
        elif al_temp & 4:
            # Low charge temp - Pre-alarm
            self.protection.low_charge_temperature = 1
        else:
            self.protection.low_charge_temperature = 0

        if al_temp & 32:
            # High discharge temp - Alarm
            self.protection.high_temperature = 2
        elif al_temp & 16:
            # High discharge temp - Pre-alarm
            self.protection.high_temperature = 1
        else:
            self.protection.high_temperature = 0

        if al_temp & 128:
            # Low discharge temp - Alarm
            self.protection.low_temperature = 2
        elif al_temp & 64:
            # Low discharge temp - Pre-alarm
            self.protection.low_temperature = 1
        else:
            self.protection.low_temperature = 0

        # When INVERT_CURRENT_MEASUREMENT == -1 the BMS's charge/discharge
        # polarity is swapped relative to the driver's convention, so the
        # alarm bits must be mapped accordingly.
        if INVERT_CURRENT_MEASUREMENT == -1:
            charge_alarm_bit, charge_prealarm_bit = 8, 4
            discharge_alarm_bit, discharge_prealarm_bit = 2, 1
        else:
            charge_alarm_bit, charge_prealarm_bit = 2, 1
            discharge_alarm_bit, discharge_prealarm_bit = 8, 4

        if al_crnt_soc & charge_alarm_bit:
            # High charge current - Alarm
            self.protection.high_charge_current = 2
        elif al_crnt_soc & charge_prealarm_bit:
            # High charge current - Pre-alarm
            self.protection.high_charge_current = 1
        else:
            self.protection.high_charge_current = 0

        if al_crnt_soc & discharge_alarm_bit:
            # High discharge current - Alarm
            self.protection.high_discharge_current = 2
        elif al_crnt_soc & discharge_prealarm_bit:
            # High discharge current - Pre-alarm
            self.protection.high_discharge_current = 1
        else:
            self.protection.high_discharge_current = 0

        if not SOC_CALCULATION:
            if al_crnt_soc & 128:
                # Low SoC - Alarm
                self.protection.low_soc = 2
            elif al_crnt_soc & 64:
                # Low SoC Warning level - Pre-alarm
                self.protection.low_soc = 1
            else:
                self.protection.low_soc = 0

        return True

    def read_cells_volts(self, ser):
        if not self.cell_count or len(self.cells) != self.cell_count:
            return False
        count = (self.cell_count + 2) // 3
        data = self.request_data(ser, self.command_cell_volts, sentences_to_receive=count)
        if data is False or len(data) != count * 8:
            return False
        # Reject missing, duplicate and out-of-range frames before modifying any cell.
        values = {}
        for offset in range(0, len(data), 8):
            frame, a, b, c = unpack_from(">Bhhh", data, offset)
            if not 1 <= frame <= count or frame in values:
                return False
            values[frame] = (a, b, c)
        volts = [values[i // 3 + 1][i % 3] / 1000 for i in range(self.cell_count)]
        if any(v < MIN_CELL_VOLTAGE / 2 for v in volts):
            return False
        for cell, voltage in zip(self.cells, volts):
            cell.voltage = voltage
        return True

    def read_cell_voltage_range_data(self, ser):
        minmax_data = self.request_data(ser, self.command_minmax_cell_volts)
        # check if connection success
        if minmax_data is False:
            logger.debug("No data received in read_cell_voltage_range_data()")
            return False

        (
            cell_max_voltage,
            self.cell_max_no,
            cell_min_voltage,
            self.cell_min_no,
        ) = unpack_from(">hbhb", minmax_data)
        # Daly cells numbers are 1 based and not 0 based
        self.cell_min_no -= 1
        self.cell_max_no -= 1
        # Voltage is returned in mV
        self.cell_max_voltage = cell_max_voltage / 1000
        self.cell_min_voltage = cell_min_voltage / 1000
        return True

    def read_balance_state(self, ser):
        balance_data = self.request_data(ser, self.command_cell_balance)
        # check if connection success
        if balance_data is False:
            logger.debug("No data received in read_balance_state()")
            return False

        bitdata = unpack_from(">Q", balance_data)[0]

        mask = 1 << 48
        for i in range(len(self.cells)):
            self.cells[i].balance = True if bitdata & mask else False
            mask >>= 1

        return True

    def read_temperature_range_data(self, ser):
        minmax_data = self.request_data(ser, self.command_minmax_temperature)
        # check if connection success
        if minmax_data is False:
            logger.debug("No data received in read_temperature_range_data()")
            return False

        max_temp, max_no, min_temp, min_no = unpack_from(">bbbb", minmax_data)
        self.temperature_1 = min_temp - self.TEMP_ZERO_CONSTANT
        self.temperature_2 = max_temp - self.TEMP_ZERO_CONSTANT
        return True

    def read_fed_data(self, ser):
        fed_data = self.request_data(ser, self.command_fet)
        # check if connection success
        if fed_data is False:
            logger.debug("No data received in read_fed_data()")
            return False

        (
            status,
            self.charge_fet,
            self.discharge_fet,
            bms_cycles,
            capacity_remain,
        ) = unpack_from(">b??BL", fed_data)
        self.capacity_remain = capacity_remain / 1000
        return True

    def read_capacity(self, ser):
        capa_data = self.request_data(ser, self.command_rated_params)
        # check if connection success
        if capa_data is False:
            logger.debug("No data received in read_capacity()")
            return False

        capacity, cell_volt = unpack_from(">LL", capa_data)

        if capacity is not None and capacity > 0:
            self.capacity = capacity / 1000
            return True
        else:
            self.capacity = BATTERY_CAPACITY
            return False

    def read_production_date(self, ser):
        production = self.request_data(ser, self.command_batt_details)
        # check if connection success
        if production is False:
            logger.debug("No data received in read_production_date()")
            return False

        _, _, year, month, day = unpack_from(">BBBBB", production)
        self.production = f"{year + 2000}{month:02d}{day:02d}"
        return True

    def read_battery_code(self, ser):
        read_tries = 1

        # try to read data 3 times
        while read_tries <= 3:
            read_tries += 1
            data = self.request_data(ser, self.command_batt_code, sentences_to_receive=5)

            if data is False:
                logger.debug("No data received in read_battery_code()")
                continue

            battery_code = ""
            # logger.warning("data " + bytearray_to_string(cells_volts_data))

            for i in range(5):
                nr, part = unpack_from(">B7s", data, i * 8)

                if nr != i + 1:
                    logger.debug("bad battery code index")  # use string anyhow, just warn

                battery_code += part.decode("utf-8")

            if battery_code != "":
                self.custom_field = sub(
                    " +",
                    " ",
                    (battery_code.replace("\x00", " ").strip()),
                )
                if self.custom_field:
                    return True

        return True

    def unique_identifier(self) -> str:
        """
        Used to identify a BMS when multiple BMS are connected
        """
        if self.custom_field is not None and self.custom_field != "":
            return self.custom_field.replace(" ", "_")
        else:
            return str(self.production) + "_" + str(int(self.capacity))

    def callback_soc_reset_to(self, path, value):
        # Only an explicit Apply can queue a serial Daly reset in this fork.
        if self.soc_to_set is not None:
            logger.warning("Daly SoC reset still pending")
            return False
        try:
            value = float(value)
        except (TypeError, ValueError, OverflowError):
            return False
        if not 0 <= value <= 100:
            return False

        self.soc_reset_to = value
        self.soc_to_set = value
        return True

    def write_soc_and_datetime(self, ser):
        if self.soc_to_set is None:
            return False

        # wait shortly, else the Daly is not ready and throws a lot of no reply errors
        # if you see a lot of errors, try to increase in steps of 0.005
        sleep(0.020)

        cmd = bytearray(13)
        now = datetime.now()

        pack_into(
            ">BBBBBBBBBBH",
            cmd,
            0,
            0xA5,
            self.address[0],
            self.command_set_soc[0],
            8,
            now.year - 2000,
            now.month,
            now.day,
            now.hour,
            now.minute,
            now.second,
            int(self.soc_to_set * 10),
        )
        cmd[12] = sum(cmd[:12]) & 0xFF

        logger.info(f"write soc {self.soc_to_set}%")
        self.soc_to_set = None  # Reset value, so we will set it only once

        ser.flushOutput()
        ser.flushInput()
        ser.write(cmd)

        reply = self.read_sentence(ser, self.command_set_soc)
        if reply is False or reply[0] != 1:
            logger.error("write soc failed")
        return True

    def callback_charging_force_off(self, path, value):
        if value is None:
            return False

        if value == 0:
            self.trigger_force_disable_charge = False
            return True

        if value == 1:
            self.trigger_force_disable_charge = True
            return True

        return False

    def callback_discharging_force_off(self, path, value):
        if value is None:
            return False

        if value == 0:
            self.trigger_force_disable_discharge = False
            return True

        if value == 1:
            self.trigger_force_disable_discharge = True
            return True

        return False

    def write_charge_discharge_mos(self, ser):
        if self.trigger_force_disable_charge is None and self.trigger_force_disable_discharge is None:
            return False

        # wait shortly, else the Daly is not ready and throws a lot of no reply errors
        # if you see a lot of errors, try to increase in steps of 0.005
        sleep(0.020)

        cmd = bytearray(self.command_base)

        if self.trigger_force_disable_charge is not None:
            cmd[2] = self.command_disable_charge_mos[0]
            cmd[4] = 0 if self.trigger_force_disable_charge else 1
            cmd[12] = sum(cmd[:12]) & 0xFF
            logger.info(f"write force disable charging: {'true' if self.trigger_force_disable_charge else 'false'}")
            self.trigger_force_disable_charge = None
            ser.flushOutput()
            ser.flushInput()
            ser.write(cmd)

            reply = self.read_sentence(ser, self.command_disable_charge_mos)
            if reply is False or reply[0] != cmd[4]:
                logger.error("write force disable charge/discharge failed")
                return False

        if self.trigger_force_disable_discharge is not None:
            cmd[2] = self.command_disable_discharge_mos[0]
            cmd[4] = 0 if self.trigger_force_disable_discharge else 1
            cmd[12] = sum(cmd[:12]) & 0xFF
            logger.info(f"write force disable discharging: {'true' if self.trigger_force_disable_discharge else 'false'}")
            self.trigger_force_disable_discharge = None
            ser.flushOutput()
            ser.flushInput()
            ser.write(cmd)

            reply = self.read_sentence(ser, self.command_disable_discharge_mos)
            if reply is False or reply[0] != cmd[4]:
                logger.error("write force disable charge/discharge failed")
                return False
        return True

    def generate_command(self, command):
        buffer = bytearray(self.command_base)
        buffer[1] = self.address[0]  # default: Board No 1 = 0x40; Board No 2 = 0x41, ....
        buffer[2] = command[0]
        buffer[12] = sum(buffer[:12]) & 0xFF  # checksum calc
        return buffer

    def request_data(self, ser, command, sentences_to_receive=1):
        # wait shortly, else the Daly is not ready and throws a lot of no reply errors
        # if you see a lot of errors, try to increase in steps of 0.005
        sleep(0.020)

        self.runtime = 0
        time_start = monotonic()
        ser.flushOutput()
        ser.flushInput()
        cmd_bytes = self.generate_command(command)
        ser.write(cmd_bytes)
        capture_raw_data(ser.port, "tx", cmd_bytes)

        reply = bytearray()
        for i in range(sentences_to_receive):
            next = self.read_sentence(ser, command)
            if not next:
                logger.debug(f"request_data: bad reply no. {i}")
                return False
            reply += next
        self.runtime = monotonic() - time_start
        return reply

    def read_sentence(self, ser, expected_reply, timeout=0.5):
        """read one 13 byte sentence from daly smart bms.
        return false if less than 13 bytes received in timeout secs, or frame errors occurred
        return received datasection as bytearray else
        """
        deadline = monotonic() + timeout
        while not ser.read_until(b"\xa5", size=64).endswith(b"\xa5"):
            if monotonic() >= deadline:
                self.diagnostics["Timeouts"] += 1
                return False
        reply = bytearray(b"\xa5")
        while len(reply) < 13:
            if monotonic() >= deadline:
                self.diagnostics["Timeouts"] += 1
                return False
            reply.extend(ser.read(13 - len(reply)))
        capture_raw_data(ser.port, "rx", reply)
        try:
            _, id, cmd, length = unpack_from(">BBBB", reply)
        except Exception:
            return False

        # logger.info(f"reply: {bytearray_to_string(reply)}")  # debug

        if (63 + id) != self.address[0] or length != 8 or cmd != expected_reply[0]:
            self.diagnostics["InvalidFrames"] += 1
            logger.debug(f"read_sentence {bytearray_to_string(expected_reply)}: wrong header")
            return False

        chk = unpack_from(">B", reply, 12)[0]
        if sum(reply[:12]) & 0xFF != chk:
            self.diagnostics["ChecksumErrors"] += 1
            logger.debug(f"read_sentence {bytearray_to_string(expected_reply)}: wrong checksum")
            return False

        return reply[4:12]
