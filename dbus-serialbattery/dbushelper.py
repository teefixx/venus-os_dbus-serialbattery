# -*- coding: utf-8 -*-
import sys
import os
import platform
import dbus
import traceback
from time import monotonic, sleep, time
from utils import logger
import utils
from xml.etree import ElementTree
import json

# add path to velib_python
sys.path.insert(1, os.path.join(os.path.dirname(__file__), "ext", "velib_python"))
from vedbus import VeDbusService  # noqa: E402
from settingsdevice import SettingsDevice  # noqa: E402

# Bus name Victron's settings daemon publishes on the system bus (D-Bus calls this a
# "well-known" name: a fixed string both sides use, unlike unique :1.xx connection names).
# Every DbusHelper uses this same peer; get_bus() caches one BusConnection for it (#402).
# Each battery's VeDbusService uses a different name (_dbusname) and its own connection (#410).
VICTRON_SETTINGS_DBUS_NAME = "com.victronenergy.settings"
# Interface name each path in the settings service exposes in D-Bus introspection XML.
# Distinct from VICTRON_SETTINGS_DBUS_NAME (the service/bus well-known name, lowercase 's').
VICTRON_SETTINGS_IFACE_NAME = "com.victronenergy.Settings"

_SENTINEL = object()


class _CachedDbusProxy:
    """Thin proxy around VeDbusService that suppresses redundant D-Bus writes.

    Every ``__setitem__`` call on a ``VeDbusService`` triggers a D-Bus
    property-change signal even when the value has not changed.  On a
    resource-constrained device (e.g. Cerbo GX) the resulting IPC
    overhead is significant: each battery instance publishes ~100
    properties every poll cycle.

    This proxy keeps a lightweight in-process cache and only forwards
    the write to the real service when the new value differs from the
    last written one, eliminating the majority of D-Bus traffic while
    remaining fully transparent for reads and method calls.
    """

    __slots__ = ("_svc", "_cache")

    def __init__(self, svc):
        self._svc = svc
        self._cache: dict = {}

    def __setitem__(self, path, value):
        prev = self._cache.get(path, _SENTINEL)
        if prev is not value and prev != value:
            self._cache[path] = value
            self._svc[path] = value

    def __getitem__(self, path):
        return self._svc[path]

    def __getattr__(self, name):
        return getattr(self._svc, name)


class SystemBus(dbus.bus.BusConnection):
    def __new__(cls):
        return dbus.bus.BusConnection.__new__(cls, dbus.bus.BusConnection.TYPE_SYSTEM)


class SessionBus(dbus.bus.BusConnection):
    def __new__(cls):
        return dbus.bus.BusConnection.__new__(cls, dbus.bus.BusConnection.TYPE_SESSION)


# Cached bus connection shared by dbus service call sites in this process.
#
# BusConnection objects created with DBusGMainLoop as the default main loop
# are pinned in memory by C-level GLib watch/timeout references that Python's
# GC cannot reach.  Without caching, every get_bus() call leaks a connection
# to the D-Bus daemon, eventually exhausting the per-UID connection limit.
_bus_instances = {}


def get_bus(dbus_name: str) -> dbus.bus.BusConnection:
    """Return a shared bus connection for the given cache key, creating it if needed.

    ``dbus_name`` is the dict key in ``_bus_instances`` and must be the same fixed bus name
    this code uses to reach the corresponding peer on D-Bus (freedesktop D-Bus spec:
    ``well-known name``). Two cases:

    * ``VICTRON_SETTINGS_DBUS_NAME`` — Victron exposes one settings service under this name;
      all batteries are clients of that single peer, so all settings I/O in this process
      correctly reuses one cached ``BusConnection``.
    * Each ``DbusHelper``'s ``_dbusname`` — must be **unique per battery** this process
      exports (port plus BMS address suffix when needed). That name must **not** be shared
      across batteries: each ``VeDbusService`` needs its own ``BusConnection`` or object-path
      registration on ``'/'`` collides (see #410).

    Note: VeDbusService registers D-Bus object paths (such as '/') and requires a unique bus connection per service instance.
    If multiple VeDbusService objects share the same connection, they will conflict when registering the same object path.
    By using the service name as the key, each service gets its own dedicated connection, allowing multiple services to run
    in the same process without interfering with each other's D-Bus registrations.
    """
    if dbus_name not in _bus_instances or not _bus_instances[dbus_name].get_is_connected():
        _bus_instances[dbus_name] = SessionBus() if "DBUS_SESSION_BUS_ADDRESS" in os.environ else SystemBus()
    return _bus_instances[dbus_name]


ALARMS = {
    "HighVoltage": "high_voltage",
    "LowVoltage": "low_voltage",
    "HighCellVoltage": "high_cell_voltage",
    "LowCellVoltage": "low_cell_voltage",
    "CellImbalance": "cell_imbalance",
    "HighInternalTemperature": "high_internal_temperature",
    "BatteryTemperatureSensor": "battery_temperature_sensor",
    "InternalFailure": "internal_failure",
    "LowSoc": "low_soc",
    "HighChargeCurrent": "high_charge_current",
    "HighDischargeCurrent": "high_discharge_current",
    "HighChargeTemperature": "high_charge_temperature",
    "LowChargeTemperature": "low_charge_temperature",
    "HighTemperature": "high_temperature",
    "LowTemperature": "low_temperature",
}

UNAVAILABLE_PATHS = (
    "/Info/BatteryLowVoltage",
    "/Info/MaxChargeVoltage",
    "/Info/MaxChargeCellVoltage",
    "/Info/MaxChargeCurrent",
    "/Info/MaxDischargeCurrent",
    "/TimeToGo",
    "/Dc/0/MidVoltage",
    "/Dc/0/MidVoltageDeviation",
)


class DbusHelper:
    """
    This class is used to handle all the dbus communication.
    """

    EMPTY_DICT = {}

    def __init__(self, battery, bms_address=None):
        self.battery = battery
        self.instance: int = 1
        self.settings = None
        self.error: dict = {"cleared": True, "count": 0, "timestamp_first": None, "timestamp_last": None}
        self.cell_voltages_good: bool = None
        self.disconnect_threshold: int = None
        self.bms_cable_alarm: int = 0
        self._dbusname: str = (
            "com.victronenergy.battery."
            + self.battery.port[self.battery.port.rfind("/") + 1 :]
            + ("__" + str(bms_address) if bms_address is not None and bms_address != 0 else "")
        )
        self._dbusservice = _CachedDbusProxy(VeDbusService(self._dbusname, get_bus(self._dbusname), register=False))
        self.bms_id: str = (
            "".join(
                # remove all non alphanumeric characters except underscore from the identifier
                c if c.isalnum() else "_"
                for c in self.battery.unique_identifier()
            )
            if not utils.USE_PORT_AS_UNIQUE_ID
            else utils.generate_unique_identifier(self.battery.port, self.battery.address)
        )

        self.path_battery: str = None
        self.last_seen_saved_last_time = int(time())
        self.callback_value_reset_soc_to: float = 100
        """
        Stores the last value written to the dbus path /Settings/ResetSocTo.
        This is used to detect changes and ensure that the apply callback
        (for /Settings/ResetSocToApply) can trigger even if the same SOC value
        is set multiple times in a row. Without this, setting the same value
        repeatedly would not invoke the callback, preventing repeated SoC resets.
        """

    def create_pid_file(self) -> bool:
        """
        Create a pid file for the driver with the device instance as file name suffix.
        Keep the file locked for the entire script runtime, to prevent another instance from running with
        the same device instance. This is achieved by maintaining a reference to the "pid_file" object for
        the entire script runtime storing "pid_file" as an instance variable "self.pid_file".

        :return: True if the pid file was created successfully, False if the file is already locked.
        """
        # only used for this function
        import fcntl

        # path to the PID file
        pid_file_path = f"/var/tmp/dbus-serialbattery_{self.instance}.pid"

        try:
            # open file in append mode to not flush content, if the file is locked
            self.pid_file = open(pid_file_path, "a")

            # try to lock the file
            fcntl.flock(self.pid_file, fcntl.LOCK_EX | fcntl.LOCK_NB)

        # fail, if the file is already locked
        except OSError:
            logger.error("** DRIVER STOPPED! Another battery with the same serial number/unique identifier " + f'"{self.bms_id}" found! **')
            logger.error("Please check that the batteries have unique identifiers.")

            logger.error("To see which battery already uses this serial number/unique identifier check " + f'this file "{pid_file_path}"')
            logger.error("")
            logger.error("If you can't change any data in your BMS then set USE_PORT_AS_UNIQUE_ID = True in the config.ini file.")

            if hasattr(self, "pid_file"):
                self.pid_file.close()
            sleep(60)
            return False

        except Exception:
            (
                exception_type,
                exception_object,
                exception_traceback,
            ) = sys.exc_info()
            file = exception_traceback.tb_frame.f_code.co_filename
            line = exception_traceback.tb_lineno
            logger.error(f"Exception occurred: {repr(exception_object)} of type {exception_type} in {file} line #{line}")

        # Seek to the beginning of the file
        self.pid_file.seek(0)
        # Truncate the file to 0 bytes
        self.pid_file.truncate()
        # Write content to file
        self.pid_file.write(f"{self._dbusname}:{os.getpid()}\n")
        # Flush the file buffer
        self.pid_file.flush()

        # Ensure the changes are written to the disk
        # os.fsync(self.pid_file.fileno())

        logger.debug(f"PID file created successfully: {pid_file_path}")

        return True

    def setup_instance(self) -> bool:
        """
        Sets up the instance of the battery by checking if it was already connected once.
        If the battery was already connected, it retrieves the instance from the dbus settings and
        updates the last seen time.
        If the battery was not connected before, it creates the settings and sets the instance to the
        next available one.

        :return: True if the instance was set up successfully, False if the instance could not be set up.
        """

        custom_name = self.battery.custom_name()
        device_instance = "1"
        device_instances_used = []
        found_bms = False
        self.path_battery = "/Settings/Devices/serialbattery" + "_" + str(self.bms_id).upper()

        # prepare settings class
        self.settings = SettingsDevice(get_bus(VICTRON_SETTINGS_DBUS_NAME), self.EMPTY_DICT, self.handle_changed_setting)
        logger.debug("setup_instance(): SettingsDevice")

        # get all the settings from the dbus
        settings_from_dbus = self.get_settings_with_values(
            get_bus(VICTRON_SETTINGS_DBUS_NAME),
            VICTRON_SETTINGS_DBUS_NAME,
            "/Settings/Devices",
        )
        logger.debug("setup_instance(): get_settings_with_values")
        newest_last_seen = 0

        # loop through devices in dbus settings
        if "Settings" in settings_from_dbus and "Devices" in settings_from_dbus["Settings"]:
            for key, value in settings_from_dbus["Settings"]["Devices"].items():
                # check if it's a serialbattery
                if "serialbattery" in key:
                    # check used device instances
                    if "ClassAndVrmInstance" in value:
                        device_instances_used.append(value["ClassAndVrmInstance"][value["ClassAndVrmInstance"].rfind(":") + 1 :])

                    # check the unique identifier, if the battery was already connected once
                    # if so, get the last saved data
                    if "UniqueIdentifier" in value and value["UniqueIdentifier"] == self.bms_id:

                        # check if the battery has ClassAndVrmInstance set
                        temp_instance = "Unknown"
                        if "ClassAndVrmInstance" in value and value["ClassAndVrmInstance"] != "":
                            temp_instance = int(value["ClassAndVrmInstance"][value["ClassAndVrmInstance"].rfind(":") + 1 :])
                            logger.info(f"Found previously identified battery with DeviceInstance: {temp_instance}")

                        # compare last seen timestamp
                        device_last_seen = int(value["LastSeen"]) if "LastSeen" in value and value["LastSeen"] != "" else 0

                        if device_last_seen < newest_last_seen:
                            logger.info(f"--> Ignoring DeviceInstance {temp_instance} (Older instance)")
                            continue

                        # take data if it is the newest timestamp
                        newest_last_seen = device_last_seen
                        found_bms = True

                        if temp_instance != "Unknown":
                            device_instance = temp_instance
                            logger.info(f"--> Loading values from DeviceInstance: {device_instance} (Newer instance)")

                        if value.get("CustomName"):
                            custom_name = value["CustomName"]

        if not found_bms:
            while str(device_instance) in device_instances_used:
                device_instance = int(device_instance) + 1

        class_and_vrm_instance = "battery:" + str(device_instance)

        # Prepare settings and write them to the Victron settings service (VICTRON_SETTINGS_DBUS_NAME).
        settings = {
            "ClassAndVrmInstance": [
                self.path_battery + "/ClassAndVrmInstance",
                class_and_vrm_instance,
                0,
                0,
            ],
            "CustomName": [
                self.path_battery + "/CustomName",
                custom_name,
                0,
                0,
            ],
            "LastSeen": [
                self.path_battery + "/LastSeen",
                int(time()),
                0,
                0,
            ],
            "UniqueIdentifier": [
                self.path_battery + "/UniqueIdentifier",
                self.bms_id,
                0,
                0,
            ],
        }

        # update last seen
        if found_bms:
            self.set_settings(
                get_bus(VICTRON_SETTINGS_DBUS_NAME),
                VICTRON_SETTINGS_DBUS_NAME,
                self.path_battery,
                "LastSeen",
                int(time()),
            )

        self.settings.addSettings(settings)
        self.battery.role, self.instance = self.get_role_instance()
        logger.info(f"Use DeviceInstance: {self.instance}")

        logger.debug(f"Found DeviceInstances: {device_instances_used}")

        # create pid file
        if not self.create_pid_file():
            return False

        return True

    def get_role_instance(self) -> tuple:
        """
        Get the role and instance from the settings.

        :return: Tuple with role and instance.
        """
        val = self.settings["ClassAndVrmInstance"].split(":")
        logger.debug(f"Use DeviceInstance: {int(val[1])}")
        return val[0], int(val[1])

    def handle_changed_setting(self, setting, oldvalue, newvalue) -> None:
        """
        Handle the changed settings from dbus.

        :param setting: The setting that was changed.
        :param oldvalue: The old value of the setting.
        :param newvalue: The new value of the setting.
        """
        if setting == "ClassAndVrmInstance":
            old_instance = self.instance
            self.battery.role, self.instance = self.get_role_instance()
            if old_instance != self.instance:
                logger.info(f"Changed to DeviceInstance: {self.instance}")
            return
        if setting == "CustomName":
            if oldvalue != newvalue:
                logger.info(f"Changed to CustomName: {newvalue}")
            return

    # this function is called when the battery is initiated
    def setup_vedbus(self) -> bool:
        """
        Set up dbus service and device instance and notify of all the attributes we intend to update.
        This is only called once when a battery is initiated.

        :return: True if the setup was successful, False if the setup failed.
        """
        if not self.setup_instance():
            return False

        logger.info(f"Use dbus ServiceName: {self._dbusname}")

        # Create the management objects, as specified in the ccgx dbus-api document
        self._dbusservice.add_path("/Mgmt/ProcessName", __file__)
        self._dbusservice.add_path("/Mgmt/ProcessVersion", "Python " + platform.python_version())
        self._dbusservice.add_path("/Mgmt/Connection", self.battery.connection_name())

        # Create the mandatory objects
        self._dbusservice.add_path("/DeviceInstance", self.instance)
        # this product ID was reserved by Victron Energy for the dbus-serialbattery driver
        self._dbusservice.add_path("/ProductId", 0xBA77)
        self._dbusservice.add_path("/ProductName", self.battery.product_name())
        self._dbusservice.add_path("/FirmwareVersion", str(utils.DRIVER_VERSION))
        self._dbusservice.add_path("/HardwareVersion", self.battery.hardware_version)
        self._dbusservice.add_path("/Connected", int(bool(self.battery.online)))
        self._dbusservice.add_path(
            "/CustomName",
            self.settings["CustomName"],
            writeable=True,
            onchangecallback=self.callback_custom_name,
        )
        self._dbusservice.add_path("/Serial", self.bms_id)
        self._dbusservice.add_path("/DeviceName", self.battery.custom_field)

        self._dbusservice.add_path("/Manufacturer", self.battery.type)
        self._dbusservice.add_path("/Family", self.battery.hardware_version)

        self._dbusservice.add_path("/InstalledCapacity", self.battery.capacity)
        self._dbusservice.add_path("/System/NrOfCellsPerBattery", self.battery.cell_count)
        self._dbusservice.add_path("/Settings/HasSettings", 1)
        self._dbusservice.add_path("/Settings/HasTemperature", 1)
        for path, value in self.measurements().items():
            self._dbusservice.add_path(path, value, writeable=False)

        # Keep existing subscribers attached. No estimate or numeric default is available.
        for path in UNAVAILABLE_PATHS:
            self._dbusservice.add_path(path, None, writeable=False)

        if utils.PUBLISH_CONFIG_VALUES:
            utils.publish_config_variables(self._dbusservice)

        for setting, default, handler in (
            ("ForceChargingOff", 0, self.battery.callback_charging_force_off),
            ("ForceDischargingOff", 0, self.battery.callback_discharging_force_off),
            ("ResetSocTo", self.callback_value_reset_soc_to, self.callback_soc_reset_to),
            ("ResetSocToApply", 0, self.callback_soc_reset_to_apply),
        ):
            self._dbusservice.add_path("/Settings/" + setting, default, writeable=True, onchangecallback=handler)

        self._dbusservice.add_path("/JsonData", None, writeable=False)

        for key, value in getattr(self.battery, "diagnostics", {}).items():
            self._dbusservice.add_path("/Diagnostics/" + key, value, writeable=False)

        # register VeDbusService after all paths where added
        # https://github.com/victronenergy/velib_python/commit/494f9aef38f46d6cfcddd8b1242336a0a3a79563
        # https://github.com/victronenergy/velib_python/commit/88a183d099ea5c60139e4d7494f9044e2dedd2d4
        self._dbusservice.register()

        return True

    def publish_battery(self, loop) -> None:
        """
        Publishes the battery data to dbus.
        This is called every battery.poll_interval milli second as set up per battery type to read and update the data
        or as callback when data is received for some battery types.

        :param loop: The main loop of the driver.
        """
        RETRY_CYCLE_SHORT_COUNT = 10
        RETRY_CYCLE_LONG_COUNT = 60
        recovery_failed = False

        try:
            # Call the battery's refresh_data function
            _refresh_start = time()
            result = self.battery.refresh_data()
            self.battery.last_refresh_duration = time() - _refresh_start
            utils.capture_decoded_data(self.battery.port, self.battery.last_refresh_duration, result, self.battery)

            if result:
                # A successful cycle ends a continuous outage immediately.
                # Historical errors belong in diagnostics, not the safety timer.
                if self.error["count"]:
                    if not self.error["cleared"]:
                        logger.info("Battery reconnected")
                    self.error.update(cleared=True, count=0, timestamp_first=None, timestamp_last=None)
                    self.bms_cable_alarm = 0
                    self.cell_voltages_good = None
                    self.disconnect_threshold = None
                self.battery.online = True
                self.battery.connection_info = "Connected"

                # Manage battery error code reset
                # Check if the error code should be reset every hour
                if self.battery.error_code_last_reset_check < int(time()) - 3600:
                    # Check if the error code should be reset
                    self.battery.manage_error_code_reset()
                    # Update the last check time
                    self.battery.error_code_last_reset_check = int(time())

                # Manage battery state, if not set to error (10)
                # change state from initializing to running, if there is no error
                if self.battery.state == 0:
                    self.battery.state = 9

            else:
                now = monotonic()
                if self.error["count"] == 0:
                    self.error["timestamp_first"] = now

                self.error["count"] += 1
                self.error["timestamp_last"] = now

                # show errors only if there are more than 1
                if self.error["count"] > 1:
                    time_since_first_error = int(now - self.error["timestamp_first"])
                    low = self.battery.get_min_cell_voltage()
                    high = self.battery.get_max_cell_voltage()
                    # Never grant an extended grace period for missing or inconsistent data.
                    # Values are cleared at the offline transition. Preserve the last
                    # validated range for the existing reconnect timeout only.
                    if self.error["cleared"] or low is not None or high is not None:
                        valid = (
                            low is not None and high is not None and utils.BLOCK_ON_DISCONNECT_VOLTAGE_MIN < low <= high < utils.BLOCK_ON_DISCONNECT_VOLTAGE_MAX
                        )
                        self.cell_voltages_good = valid and self.cell_voltages_good is not False

                    # set disconnect threshold time
                    if self.disconnect_threshold is None:
                        self.disconnect_threshold = RETRY_CYCLE_LONG_COUNT if utils.BLOCK_ON_DISCONNECT else utils.BLOCK_ON_DISCONNECT_TIMEOUT_MINUTES * 60

                    # if the battery did not update in 10 second, it's assumed to be offline
                    if time_since_first_error >= RETRY_CYCLE_SHORT_COUNT:

                        if self.error["cleared"]:
                            # set battery offline
                            self.battery.online = False
                            self.error["cleared"] = False

                            # reset the battery values
                            logger.error(">>> ERROR: Battery does not respond, init/reset values <<<")
                            logger.error(
                                f"    BLOCK_ON_DISCONNECT is {'enabled' if utils.BLOCK_ON_DISCONNECT else 'disabled'}. "
                                + f"Exit in {self.disconnect_threshold} seconds if recovery does not occur."
                            )

                            logger.error("Last Daly cell voltage range: %s to %s V", low, high)
                            self.battery.init_values()

                    # set connection info
                    remaining = self.disconnect_threshold - time_since_first_error
                    self.battery.connection_info = f"Lost for {time_since_first_error} s. Restart in {remaining} s."

                    # set BMS cable alarm to warning
                    self.bms_cable_alarm = (
                        1
                        if self.error["timestamp_last"] is not None
                        and self.error["timestamp_first"] is not None
                        and 60 < self.error["timestamp_last"] - self.error["timestamp_first"]
                        else 0
                    )

                    # Exit if recovery time exceeded and
                    # if BLOCK_ON_DISCONNECT is enabled or cell voltages are unsafe
                    if time_since_first_error >= RETRY_CYCLE_LONG_COUNT and (utils.BLOCK_ON_DISCONNECT or not self.cell_voltages_good):
                        recovery_failed = True
                    # Exit if extended recovery time exceeded
                    # This is only possible if cell voltages are good and BLOCK_ON_DISCONNECT is disabled else it would have exited earlier
                    elif time_since_first_error >= self.disconnect_threshold:
                        recovery_failed = True

            # publish all the data from the battery object to dbus
            self._dbusservice["/Connected"] = int(bool(self.battery.online))
            for key, value in getattr(self.battery, "diagnostics", {}).items():
                self._dbusservice["/Diagnostics/" + key] = value
            self.publish_dbus()

            # check if recovery failed and exit the loop to restart the driver
            # do this after publishing to dbus to set the alert from warning to error state
            if recovery_failed:
                # set BMS cable alarm to error before exiting
                self._dbusservice["/Alarms/BmsCable"] = 2
                logger.error(f">>> Battery did not recover in {time_since_first_error} s. Exit driver...")
                loop.quit()

        except Exception:
            traceback.print_exc()
            loop.quit()

    def measurements(self):
        """Publish Daly data and derived readings for Node-RED and GUI v2."""
        b = self.battery
        online = bool(b.online)
        values = {
            "/State": b.state,
            "/ErrorCode": b.error_code,
            "/ConnectionInformation": b.connection_info,
            "/Alarms/BmsCable": self.bms_cable_alarm if utils.BMS_CABLE_ALARM else 0,
            "/System/NrOfModulesOnline": int(online),
            "/System/NrOfModulesOffline": int(not online),
            "/Soc": b.soc,
            "/Capacity": b.capacity_remain,
            "/ConsumedAmphours": -abs(round(b.capacity - b.capacity_remain, 3)) if b.capacity is not None and b.capacity_remain is not None else None,
            "/History/ChargeCycles": b.charge_cycles,
            "/Dc/0/Voltage": b.voltage,
            "/CurrentAvg": b.current_average(),
            "/Dc/0/Current": round(b.current, 2) if b.current is not None else None,
            "/Dc/0/Power": round(b.voltage * b.current, 2) if b.voltage is not None and b.current is not None else None,
            "/Dc/0/Temperature": b.temperature_2,
            "/System/MOSTemperature": b.temperature_mos,
            "/System/Temperature1": b.temperature_1,
            "/System/Temperature2": b.temperature_2,
            "/System/Temperature1Name": utils.TEMPERATURE_1_NAME,
            "/System/Temperature2Name": utils.TEMPERATURE_2_NAME,
            "/System/MinCellTemperature": b.temperature_1,
            "/System/MaxCellTemperature": b.temperature_2,
            "/System/MinTemperatureCellId": b.temperature_min_id,
            "/System/MaxTemperatureCellId": b.temperature_max_id,
            "/System/MinCellVoltage": b.cell_min_voltage,
            "/System/MaxCellVoltage": b.cell_max_voltage,
            "/System/MinVoltageCellId": f"C{b.cell_min_no}" if b.cell_min_no is not None else None,
            "/System/MaxVoltageCellId": f"C{b.cell_max_no}" if b.cell_max_no is not None else None,
        }
        for direction, fet in (("Charge", b.charge_fet), ("Discharge", b.discharge_fet)):
            allowed = online and fet is True and b.state != 10
            values["/Io/AllowTo" + direction] = int(allowed)
            values["/System/NrOfModulesBlocking" + direction] = int(not allowed)
        for name, field in ALARMS.items():
            values["/Alarms/" + name] = getattr(b.protection, field)
        fmt = utils.BATTERY_CELL_DATA_FORMAT
        if fmt:
            low, high = b.cell_min_voltage, b.cell_max_voltage
            prefix = "/Cell" if fmt & 2 else "/Voltages"
            # The driver commits only complete, validated sets of cell voltages.
            complete = b.cell_count and len(b.cells) == b.cell_count and all(cell.voltage is not None for cell in b.cells)
            values[prefix + "/Sum"] = round(sum(cell.voltage for cell in b.cells), 3) if complete else None
            values[prefix + "/Diff"] = round(high - low, 3) if high is not None and low is not None else None
            for number, cell in enumerate(b.cells, 1):
                path = f"/Cell/{number}/Volts" if fmt & 2 else f"/Voltages/Cell{number}"
                values[path] = cell.voltage
                if fmt & 1:
                    values[f"/Balances/Cell{number}"] = int(cell.balance) if cell.balance is not None else None
        return values

    def publish_dbus(self):
        for path, value in self.measurements().items():
            self._dbusservice[path] = value

        if int(time()) - self.last_seen_saved_last_time >= 60 * 60 * 24:
            self.set_settings(
                get_bus(VICTRON_SETTINGS_DBUS_NAME),
                VICTRON_SETTINGS_DBUS_NAME,
                self.path_battery,
                "LastSeen",
                int(time()),
            )
            self.last_seen_saved_last_time = int(time())

        # get all paths from the dbus service
        if utils.PUBLISH_BATTERY_DATA_AS_JSON:
            all_items = self._dbusservice._dbusnodes["/"].GetItems()

            # Convert dbus data types to python native data types
            all_items = {key: self.dbus_to_python(value["Value"]) for key, value in all_items.items()}

            # Filter out unwanted keys
            filtered_data = {key: value for key, value in all_items.items() if not key.startswith("/Settings") and key != "/JsonData"}

            # Set empty lists to empty string
            filtered_data = {key: "" if value == [] else value for key, value in filtered_data.items()}

            # Convert all '' values to None (so they are exported as null in JSON)
            filtered_data = {key: (None if value == "" else value) for key, value in filtered_data.items()}

            cascaded_data_json = json.dumps(self.cascade_data(filtered_data))

            # publish the data to the JsonData path
            self._dbusservice["/JsonData"] = cascaded_data_json

    def dbus_to_python(self, data) -> any:
        """
        convert dbus data types to python native data types

        :param data: The data to convert.
        :return: The converted data.
        """
        if isinstance(data, dbus.String):
            data = str(data)
        elif isinstance(data, dbus.Boolean):
            data = bool(data)
        elif isinstance(data, dbus.Int64):
            data = int(data)
        elif isinstance(data, dbus.Double):
            data = float(data)
        elif isinstance(data, dbus.Array):
            data = [self.dbus_to_python(value) for value in data]
        elif isinstance(data, dbus.Dictionary):
            new_data = dict()
            for key in data.keys():
                new_data[self.dbus_to_python(key)] = self.dbus_to_python(data[key])
            data = new_data
        return data

    def cascade_data(self, data) -> dict:
        """
        Cascade the data to a nested dictionary structure.

        :param data: The data to cascade.
        :return: The cascaded data.
        """
        cascaded = {}
        for key, value in data.items():
            parts = key.strip("/").split("/")
            d = cascaded
            for part in parts[:-1]:
                if part not in d:
                    d[part] = {}
                d = d[part]
            d[parts[-1]] = value
        return cascaded

    def get_settings_with_values(self, bus, service: str, object_path: str, recursive: bool = True) -> dict:
        """
        Get all settings with values from dbus.

        :param bus: The dbus object.
        :param service: The service name.
        :param object_path: The object path.
        :param recursive: If True, it will get all settings with values recursively.
        :return: A dictionary with all settings and values.
        """
        # print(object_path)
        obj = bus.get_object(service, object_path)
        iface = dbus.Interface(obj, "org.freedesktop.DBus.Introspectable")
        xml_string = iface.Introspect()
        # print(xml_string)
        result = {}
        for child in ElementTree.fromstring(xml_string):
            if child.tag == "node" and recursive:
                if object_path == "/":
                    object_path = ""
                new_path = "/".join((object_path, child.attrib["name"]))
                # result.update(get_settings_with_values(bus, service, new_path))
                result_sub = self.get_settings_with_values(bus, service, new_path)
                self.merge_dicts(result, result_sub)
            elif child.tag == "interface":
                if child.attrib["name"] == VICTRON_SETTINGS_IFACE_NAME:
                    settings_iface = dbus.Interface(obj, "com.victronenergy.BusItem")
                    method = settings_iface.get_dbus_method("GetValue")
                    try:
                        value = method()
                        if type(value) is not dbus.Dictionary:
                            # result[object_path] = str(value)
                            self.merge_dicts(
                                result,
                                self.create_nested_dict(object_path, str(value)),
                            )
                            # print(f"{object_path}: {value}")
                        if not recursive:
                            return value
                    except dbus.exceptions.DBusException as e:
                        # set error code, to show in the GUI that something is wrong
                        self.battery.manage_error_code(8)

                        logger.error(f"get_settings_with_values(): Failed to get value: {e}")

        return result

    def set_settings(self, bus, service: str, object_path: str, setting_name: str, value) -> bool:
        """
        Set a setting with a value to dbus.

        :param bus: The dbus object.
        :param service: The service name.
        :param object_path: The object path.
        :param setting_name: The setting name.
        :param value: The value to set.
        :return: True if the setting was set, otherwise False.
        """
        # check if value is None
        if value is None:
            return False

        obj = bus.get_object(service, object_path + "/" + setting_name)
        # iface = dbus.Interface(obj, "org.freedesktop.DBus.Introspectable")
        # xml_string = iface.Introspect()
        # print(xml_string)
        settings_iface = dbus.Interface(obj, "com.victronenergy.BusItem")
        method = settings_iface.get_dbus_method("SetValue")
        try:
            logger.debug(f"Setted setting {object_path}/{setting_name} to {value}")
            return True if method(value) == 0 else False
        except dbus.exceptions.DBusException as e:
            # set error code, to show in the GUI that something is wrong
            self.battery.manage_error_code(8)

            logger.error(f"Failed to set setting: {e}")

    def create_nested_dict(self, path, value) -> dict:
        """
        Creates a nested dictionary from a given path and value.

        This function takes a string path, splits it by "/", and creates a nested dictionary structure
        where each part of the path becomes a key in the dictionary. The final part of the path is
        assigned the provided value.

        :param path: A string representing the path, with parts separated by "/".
        :param value: The value to assign to the final key in the nested dictionary.
        :return: A nested dictionary representing the path and value.
        """
        keys = path.strip("/").split("/")
        result = current = {}
        for key in keys[:-1]:
            current[key] = {}
            current = current[key]
        current[keys[-1]] = value
        return result

    def merge_dicts(self, dict1, dict2) -> None:
        """
        Merges dict2 into dict1 recursively.

        This function takes two dictionaries and merges dict2 into dict1. If a key exists in both dictionaries
        and the corresponding values are also dictionaries, it merges those dictionaries recursively. Otherwise,
        it overwrites the value in dict1 with the value from dict2.

        :param dict1: The dictionary to merge into.
        :param dict2: The dictionary to merge from.
        :return: None
        """
        for key in dict2:
            if key in dict1 and isinstance(dict1[key], dict) and isinstance(dict2[key], dict):
                self.merge_dicts(dict1[key], dict2[key])
            else:
                dict1[key] = dict2[key]

    def callback_custom_name(self, path, value) -> str:
        """
        Callback function to set a custom name for the battery.

        This function sets a custom name for the battery by updating the settings on the D-Bus.
        It logs the result of the operation and returns the new value if the operation was successful,
        otherwise it returns None.

        :param path: The D-Bus path where the custom name should be set.
        :param value: The custom name to set.
        :return: The custom name if the operation was successful, otherwise None.
        """
        result = self.set_settings(
            get_bus(VICTRON_SETTINGS_DBUS_NAME),
            VICTRON_SETTINGS_DBUS_NAME,
            self.path_battery,
            "CustomName",
            value,
        )
        logger.debug(f'CustomName changed to "{value}" for {self.path_battery}: {result}')
        # Return truthy on success: VeDbusService.SetValue checks the callback
        # return in boolean context, so returning ``value`` would reject empty
        # strings (user clearing the field) even though set_settings persisted
        # them. See ext/velib_python/vedbus.py:578.
        return True if result else None

    def callback_soc_reset_to(self, path, value) -> bool:
        """Stage a percentage without sending a command to the BMS."""
        try:
            target = float(value)
        except (TypeError, ValueError, OverflowError):
            return False
        if not 0 <= target <= 100:
            return False
        self.callback_value_reset_soc_to = target
        return True

    def callback_soc_reset_to_apply(self, path, value) -> bool:
        """Snapshot the staged value only on an explicit Apply."""
        from gi.repository import GLib

        try:
            trigger = float(value)
        except (TypeError, ValueError, OverflowError):
            return False
        if trigger == 0:
            return True
        if trigger != 1:
            return False

        # Older configurations could redirect Apply to a local-only counter.
        # Never reinterpret such a request as a hardware write.
        if utils.get_bool_from_config("DEFAULT", "SOC_CALCULATION"):
            logger.warning("ResetSocToApply blocked by legacy local SOC_CALCULATION setting")
            return False
        target = self.callback_value_reset_soc_to
        if not 0 <= target <= 100:
            return False
        try:
            if not self.battery.callback_soc_reset_to(path, target):
                return False
        except Exception:
            logger.exception("SoC reset request failed")
            return False

        def rearm():
            # SetValue stores the trigger after this callback returns. Bypass
            # the proxy cache because external writes do not update it.
            try:
                service = getattr(self._dbusservice, "_svc", self._dbusservice)
                service["/Settings/ResetSocToApply"] = 0
            except Exception:
                logger.exception("Could not re-arm ResetSocToApply")
            return False

        GLib.idle_add(rearm)
        return True

    # save current battery states to dbus
