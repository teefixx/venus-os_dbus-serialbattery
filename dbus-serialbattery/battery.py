"""Daly values decoded from the serial bus, with no battery model or charge controller."""

from collections import deque
from dataclasses import dataclass
from time import monotonic, time

import utils
from utils import logger


class Protection(object):
    """
    This class holds warning and alarm states for different types of checks.
    The alarm name in the GUI is the same as the variable name.

    They are of type integer

    2 = alarm
    1 = warning
    0 = ok, everything is fine
    """

    ALARM = 2
    WARNING = 1
    OK = 0

    def __init__(self):
        # current values
        self.high_voltage: int = None
        self.low_voltage: int = None
        self.high_cell_voltage: int = None
        self.low_cell_voltage: int = None
        self.cell_imbalance: int = None
        self.high_internal_temperature: int = None
        self.battery_temperature_sensor: int = None
        self.internal_failure: int = None
        self.low_soc: int = None
        self.high_charge_current: int = None
        self.high_discharge_current: int = None
        self.high_charge_temperature: int = None
        self.low_charge_temperature: int = None
        self.high_temperature: int = None
        self.low_temperature: int = None


@dataclass
class Cell:
    balance: bool = None
    voltage: float = None


class Battery:
    def __init__(self, port, baud, address):
        self.port = port
        self.baud_rate = baud
        self.address = address
        self.role = "battery"
        self.online = None
        self.connection_info = "Initializing..."
        self.hardware_version = self.production = self.custom_field = None
        self.cell_count = self.capacity = self.charge_cycles = None
        self.cells = []
        self.state = 0
        self.error_code = None
        self.error_code_last_reset_check = 0
        self.error_timestamps = []
        self.init_values()

    def init_values(self):
        self.voltage = self.current = self.soc = self.capacity_remain = None
        self._current_samples = deque()
        self.charge_fet = self.discharge_fet = None
        self.cell_min_no = self.cell_max_no = None
        self.cell_min_voltage = self.cell_max_voltage = None
        self.temperature_1 = self.temperature_2 = self.temperature_mos = None
        self.temperature_min_id = self.temperature_max_id = None
        self.protection = Protection()
        for cell in self.cells:
            cell.voltage = cell.balance = None

    def _expire_samples(self, now):
        while self._current_samples and self._current_samples[0][0] <= now - 30:
            self._current_samples.popleft()

    def record_current(self, current):
        """Count each valid signed sample once, before smoothing the main display."""
        now = monotonic()
        self._expire_samples(now)
        self._current_samples.append((now, current))
        self.current = current if self.current is None else 0.1 * current + 0.9 * self.current

    def current_average(self):
        """Arithmetic mean over the last 30 seconds, independent of polling interval."""
        self._expire_samples(monotonic())
        if not self._current_samples:
            return None
        return round(sum(value for _, value in self._current_samples) / len(self._current_samples), 2)

    def get_min_cell_voltage(self):
        return self.cell_min_voltage

    def get_max_cell_voltage(self):
        return self.cell_max_voltage

    def connection_name(self) -> str:
        """
        Shown in the GUI under `Device -> Connection`

        :return: the connection name
        """
        return "Serial " + self.port + ("__" + utils.bytearray_to_string(self.address).replace("\\", "0") if self.address is not None else "")

    def custom_name(self) -> str:
        """
        Shown in the GUI under `Device -> Name`. Empty by default so the GUI
        falls back to ProductName (which is dynamic per boot). User-typed
        names from the GUI are persisted by dbushelper.callback_custom_name
        and override this default.

        :return: the custom name (empty unless a subclass overrides)
        """
        return ""

    def product_name(self) -> str:
        """
        Shown in the GUI under `Device -> Product`. Combines the BMS unique
        identifier and the serial-port basename so the label stays
        informative across USB renumbering. Subclasses can override if the
        port is not a /dev path (e.g. BLE, MQTT).

        :return: the product name
        """
        uid = self.unique_identifier()
        iface = self.port.rsplit("/", 1)[-1] if self.port else ""
        return f"SerialBattery {uid} @ {iface} ({self.type})"

    def validate_data(self) -> bool:
        """
        Used to validate the data received from the BMS.
        If the data is in the thresholds return True,
        else return False since it's very probably not a BMS
        """
        if self.capacity is not None and (self.capacity < 0 or self.capacity > 5000):
            logger.warning(f"Data validation failed: Capacity outside of thresholds (from 0 to 5000): {self.capacity}")
            return False
        if self.current is not None and abs(self.current) > 1000:
            logger.warning(f"Data validation failed: Current outside of thresholds (from -1000 to 1000): {self.current}")
            return False
        if self.voltage is not None and (self.voltage < 0 or self.voltage > 100):
            logger.warning(f"Data validation failed: Voltage outside of thresholds (form 0 to 100): {self.voltage}")
            return False
        if self.soc is not None and (self.soc < 0 or self.soc > 100):
            logger.warning(f"Data validation failed: SoC outside of thresholds (from 0 to 100): {self.soc}")
            return False

        return True

    def manage_error_code(self, error_code: int = 8) -> None:
        """
        This method is used to process errors.
        It sets the error code after 180 errors within 3 hours.

        :param error_code: The error code to display
        """
        self.error_timestamps.append(int(time()))

        # only keep last 180 errors
        if len(self.error_timestamps) > 180:
            # remove first element
            self.error_timestamps.pop(0)

        # check if
        #     there are more or equal to 180 errors
        #     the first error in the list is within the last 3 hours
        #     the error code is different from the current error
        if len(self.error_timestamps) >= 180 and int(time()) - self.error_timestamps[0] <= (60 * 60 * 3) and self.error_code != error_code:
            # set error code
            self.error_code = error_code

    def manage_error_code_reset(self) -> None:
        """
        This method is used to reset the error code.
        """
        # check if
        #     there are more or equal to 180 errors
        #     the first error in the list is not within the last 3 hours
        #     the error code is not already None
        if len(self.error_timestamps) >= 180 and int(time()) - self.error_timestamps[0] > (60 * 60 * 3) and self.error_code is not None:
            self.error_code = None
