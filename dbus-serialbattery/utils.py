# -*- coding: utf-8 -*-
# Standard library imports
import configparser
import json
import logging
import logging.handlers
import re
import sys
from pathlib import Path
from struct import Struct
from time import sleep
from typing import List, Any, Callable, Optional, Union

# Third-party imports
import serial
import time

# CONSTANTS
DRIVER_VERSION: str = "2.1.20260729dev"
"""
current version of the driver
"""

logging.basicConfig()
logger = logging.getLogger("SerialBattery")

PATH_CONFIG_DEFAULT: str = "config.default.ini"
PATH_CONFIG_USER: str = "config.ini"

config = configparser.ConfigParser()
path = Path(__file__).parents[0]
default_config_file_path = str(path.joinpath(PATH_CONFIG_DEFAULT).absolute())
custom_config_file_path = str(path.joinpath(PATH_CONFIG_USER).absolute())
try:
    config.read([default_config_file_path, custom_config_file_path])

    # Ensure the [DEFAULT] section exists and is uppercase
    if "DEFAULT" not in config:
        logger.error(f'The custom config file "{custom_config_file_path}" is missing the [DEFAULT] section.')
        logger.error("Make sure the first line of the file is exactly (case-sensitive): [DEFAULT]")
        sleep(60)
        sys.exit(1)

except configparser.MissingSectionHeaderError as error_message:
    logger.error(f'Error reading "{custom_config_file_path}"')
    logger.error("Make sure the first line is exactly: [DEFAULT]")
    logger.error(f"{error_message}\n")
    sleep(60)
    sys.exit(1)

# Map config logging levels to logging module levels
LOGGING_LEVELS = {
    "ERROR": logging.ERROR,
    "WARNING": logging.WARNING,
    "INFO": logging.INFO,
    "DEBUG": logging.DEBUG,
}

# Set logging level from config file
logger.setLevel(LOGGING_LEVELS.get(config["DEFAULT"].get("LOGGING").upper()))

# List to store config errors
# This is needed else the errors are not instantly visible
errors_in_config = []

# Check if there are any options in the custom config file that are not in the default config file
default_config = configparser.ConfigParser()
custom_config = configparser.ConfigParser()
# Ensure that option names are treated as case-sensitive
default_config.optionxform = str
custom_config.optionxform = str
# Read the default and custom config files
default_config.read(default_config_file_path)
custom_config.read(custom_config_file_path)

# Accept known upstream keys in existing config.ini files without loading their values.
_IGNORED_KEYS = frozenset(
    """
AUTO_RESET_SOC BLUETOOTH_BMS BLUETOOTH_FORCE_RESET_BLE_STACK BLUETOOTH_USE_POLLING BLUETOOTH_USE_USB
CAN_PORT CCCM_CV_ENABLE CCCM_SOC_ENABLE CCCM_T_ENABLE CCCM_T_MOSFET_ENABLE CCL_RECOVERY_HOLD_SEC
CCL_RECOVERY_RATE_A_PER_SEC CELL_VOLTAGES_WHILE_CHARGING CELL_VOLTAGES_WHILE_DISCHARGING
CHARGE_CURRENT_RECOVERY_THRESHOLD_PERCENT CHARGE_MODE CURRENT_MEASURED_BY_USER CURRENT_REPORTED_BY_BMS CVCM_ENABLE
CVL_CONTROLLER_MODE CVL_ICONTROLLER_FACTOR CVL_RECALCULATION_EVERY CVL_RECALCULATION_ON_MAX_PERCENTAGE_CHANGE
CVL_RECOVERY_HOLD_SEC CVL_RECOVERY_RATE_V_PER_SEC DCCM_CV_ENABLE DCCM_SOC_ENABLE DCCM_T_ENABLE DCCM_T_MOSFET_ENABLE
DCL_RECOVERY_HOLD_SEC DCL_RECOVERY_RATE_A_PER_SEC DISCHARGE_CURRENT_RECOVERY_THRESHOLD_PERCENT
EXTERNAL_SENSOR_DBUS_DEVICE EXTERNAL_SENSOR_DBUS_PATH_CURRENT EXTERNAL_SENSOR_DBUS_PATH_SOC FLOAT_CELL_VOLTAGE
GREENMETER_ADDRESS GUI_PARAMETERS_SHOW_ADDITIONAL_INFO HISTORY_ENABLE LIPRO_CELL_COUNT LIPRO_END_ADDRESS
LIPRO_START_ADDRESS MAX_BATTERY_CHARGE_CURRENT MAX_BATTERY_DISCHARGE_CURRENT MAX_CHARGE_CURRENT_CV_FRACTION
MAX_CHARGE_CURRENT_SOC_FRACTION MAX_CHARGE_CURRENT_T_FRACTION MAX_CHARGE_CURRENT_T_MOSFET_FRACTION
MAX_DISCHARGE_CURRENT_CV_FRACTION MAX_DISCHARGE_CURRENT_SOC_FRACTION MAX_DISCHARGE_CURRENT_T_FRACTION
MAX_DISCHARGE_CURRENT_T_MOSFET_FRACTION MIDPOINT_ENABLE MOSFET_TEMPERATURES_WHILE_CHARGING
MOSFET_TEMPERATURES_WHILE_DISCHARGING MQTT_BROKER_ADDRESS MQTT_BROKER_PORT MQTT_PASSWORD MQTT_TLS_ENABLED
MQTT_TLS_INSECURE MQTT_TLS_PATH_TO_CA MQTT_TOPIC MQTT_USERNAME SOC_CALCULATION SOC_LOW_ALARM SOC_LOW_WARNING
SOC_RESET_AFTER_DAYS SOC_RESET_CELL_VOLTAGE SOC_WHILE_CHARGING SOC_WHILE_DISCHARGING SWITCH_TO_BULK_CELL_VOLTAGE_DIFF
SWITCH_TO_BULK_SOC_THRESHOLD SWITCH_TO_FLOAT_CELL_VOLTAGE_DEVIATION SWITCH_TO_FLOAT_CELL_VOLTAGE_DIFF
SWITCH_TO_FLOAT_WAIT_FOR_SEC TELEMETRY TEMPERATURES_WHILE_CHARGING TEMPERATURES_WHILE_DISCHARGING TEMPERATURE_1_ADJUST
TEMPERATURE_2_ADJUST TEMPERATURE_3_ADJUST TEMPERATURE_3_NAME TEMPERATURE_4_ADJUST TEMPERATURE_4_NAME
TEMPERATURE_MOS_ADJUST TEMPERATURE_SOURCE_BATTERY TIME_TO_GO_ENABLE TIME_TO_SOC_INC_FROM TIME_TO_SOC_POINTS
TIME_TO_SOC_RECALCULATE_EVERY TIME_TO_SOC_VALUE_TYPE UBMS_CAN_MODULE_PARALLEL UBMS_CAN_MODULE_SERIES
UP16S_REQUIRE_DIRECT_CONNECTION USE_BMS_DVCC_VALUES VOLTAGE_DROP
""".split()
)
for section in custom_config.sections() + ["DEFAULT"]:
    if section not in default_config.sections() + ["DEFAULT"]:
        errors_in_config.append(f'Section "{section}" in config.ini is not valid.')
    else:
        for option in custom_config[section]:
            if option not in default_config[section] and option not in _IGNORED_KEYS:
                errors_in_config.append(f'Option "{option}" in config.ini is not valid.')

# Free up memory
del default_config, custom_config, section

# Check if option variable was set and if yes, free it
if "option" in locals():
    del option


# --------- Helper Functions ---------
def get_bool_from_config(group: str, option: str) -> bool:
    """
    Get a boolean value from the config file.

    :param group: Group in the config file
    :param option: Option in the config file
    :return: Boolean value
    """
    return config[group].get(option, "False").lower() == "true"


def get_float_from_config(group: str, option: str, default_value: float = 0) -> float:
    """
    Get a float value from the config file.

    :param group: Group in the config file
    :param option: Option in the config file
    :return: Float value
    """
    value = config[group].get(option, default_value)
    if value == "":
        return default_value
    try:
        return float(value)
    except ValueError:
        errors_in_config.append(f"Invalid value '{value}' for option '{option}' in group '{group}'.")
        return default_value


def get_int_from_config(group: str, option: str, default_value: int = 0) -> int:
    """
    Get an integer value from the config file.

    :param group: Group in the config file
    :param option: Option in the config file
    :return: Integer value
    """
    value = config[group].get(option, default_value)
    if value == "":
        return default_value
    try:
        return int(value)
    except ValueError:
        errors_in_config.append(f"Invalid value '{value}' for option '{option}' in group '{group}'.")
        return default_value


def get_list_from_config(group: str, option: str, mapper: Callable[[Any], Any] = lambda v: v) -> List[Any]:
    """
    Get a string with comma-separated values from the config file and return a list of values.

    :param group: Group in the config file
    :param option: Option in the config file
    :param mapper: Function to map the values to the correct type
    :return: List of values
    """
    try:
        raw_list = config[group].get(option).split(",")
        return [mapper(item.strip()) for item in raw_list if item.strip()]
    except KeyError:
        logger.error(f"Missing config option '{option}' in group '{group}'")
        errors_in_config.append(f"Missing config option '{option}' in group '{group}'")
        return []
    except ValueError:
        errors_in_config.append(f"Invalid value '{mapper}' for option '{option}' in group '{group}'.")
        return []


def check_config_issue(condition: bool, message: str):
    """
    Check a condition and append a message to the errors_in_config list if the condition is True.

    :param condition: The condition to check
    :param message: The message to append if the condition is True
    """
    if condition:
        errors_in_config.append(f"{message}")


# Voltage thresholds apply only to serial validation and outage handling.
MIN_CELL_VOLTAGE: float = get_float_from_config("DEFAULT", "MIN_CELL_VOLTAGE")
MAX_CELL_VOLTAGE: float = get_float_from_config("DEFAULT", "MAX_CELL_VOLTAGE")
BATTERY_ADDRESSES: list = get_list_from_config("DEFAULT", "BATTERY_ADDRESSES", str)

# --------- BMS Disconnect Behavior ---------
BLOCK_ON_DISCONNECT: bool = get_bool_from_config("DEFAULT", "BLOCK_ON_DISCONNECT")
BLOCK_ON_DISCONNECT_TIMEOUT_MINUTES: int = get_int_from_config("DEFAULT", "BLOCK_ON_DISCONNECT_TIMEOUT_MINUTES")
BLOCK_ON_DISCONNECT_VOLTAGE_MIN: float = get_float_from_config("DEFAULT", "BLOCK_ON_DISCONNECT_VOLTAGE_MIN")
BLOCK_ON_DISCONNECT_VOLTAGE_MAX: float = get_float_from_config("DEFAULT", "BLOCK_ON_DISCONNECT_VOLTAGE_MAX")

# make some checks for most common misconfigurations
if not BLOCK_ON_DISCONNECT:
    if BLOCK_ON_DISCONNECT_VOLTAGE_MIN < MIN_CELL_VOLTAGE:
        check_config_issue(
            True,
            f"BLOCK_ON_DISCONNECT_VOLTAGE_MIN ({BLOCK_ON_DISCONNECT_VOLTAGE_MIN} V) is less than MIN_CELL_VOLTAGE ({MIN_CELL_VOLTAGE} V). "
            "To ensure that the driver still works correctly, BLOCK_ON_DISCONNECT_VOLTAGE_MIN was set to MIN_CELL_VOLTAGE. Please check the configuration.",
        )
        BLOCK_ON_DISCONNECT_VOLTAGE_MIN = MIN_CELL_VOLTAGE

    if BLOCK_ON_DISCONNECT_VOLTAGE_MAX > MAX_CELL_VOLTAGE:
        check_config_issue(
            True,
            f"BLOCK_ON_DISCONNECT_VOLTAGE_MAX ({BLOCK_ON_DISCONNECT_VOLTAGE_MAX} V) is greater than MAX_CELL_VOLTAGE ({MAX_CELL_VOLTAGE} V). "
            "To ensure that the driver still works correctly, BLOCK_ON_DISCONNECT_VOLTAGE_MAX was set to MAX_CELL_VOLTAGE. Please check the configuration.",
        )
        BLOCK_ON_DISCONNECT_VOLTAGE_MAX = MAX_CELL_VOLTAGE

    if BLOCK_ON_DISCONNECT_VOLTAGE_MIN >= BLOCK_ON_DISCONNECT_VOLTAGE_MAX:
        check_config_issue(
            True,
            f"BLOCK_ON_DISCONNECT_VOLTAGE_MIN ({BLOCK_ON_DISCONNECT_VOLTAGE_MIN} V) "
            f"is greater or equal to BLOCK_ON_DISCONNECT_VOLTAGE_MAX ({BLOCK_ON_DISCONNECT_VOLTAGE_MAX} V). "
            "For safety reasons BLOCK_ON_DISCONNECT was set to True. Please check the configuration.",
        )
        BLOCK_ON_DISCONNECT = True


# --------- BMS Cable Alarm ---------
BMS_CABLE_ALARM: bool = get_bool_from_config("DEFAULT", "BMS_CABLE_ALARM")
# --------- Additional settings ---------
# Applied only when both attempts to read Daly rated capacity fail.
BATTERY_CAPACITY: Optional[float] = None
if config["DEFAULT"].get("BATTERY_CAPACITY", "").strip():
    capacity_ah = get_float_from_config("DEFAULT", "BATTERY_CAPACITY")
    if 0 < capacity_ah <= 5000:
        BATTERY_CAPACITY = capacity_ah
    else:
        errors_in_config.append("BATTERY_CAPACITY must be blank or greater than 0 and at most 5000 Ah.")
    del capacity_ah

BMS_TYPE: List[str] = get_list_from_config("DEFAULT", "BMS_TYPE", str)
EXCLUDED_DEVICES: List[str] = get_list_from_config("DEFAULT", "EXCLUDED_DEVICES", str)
POLL_INTERVAL: Union[float, None] = float(config["DEFAULT"]["POLL_INTERVAL"]) * 1000 if config["DEFAULT"]["POLL_INTERVAL"] else None
"""
Poll interval in milliseconds
"""
PUBLISH_CONFIG_VALUES: bool = get_bool_from_config("DEFAULT", "PUBLISH_CONFIG_VALUES")
PUBLISH_BATTERY_DATA_AS_JSON: bool = get_bool_from_config("DEFAULT", "PUBLISH_BATTERY_DATA_AS_JSON")
BATTERY_CELL_DATA_FORMAT: int = get_int_from_config("DEFAULT", "BATTERY_CELL_DATA_FORMAT")
TEMPERATURE_1_NAME: str = config["DEFAULT"]["TEMPERATURE_1_NAME"]
TEMPERATURE_2_NAME: str = config["DEFAULT"]["TEMPERATURE_2_NAME"]
USE_PORT_AS_UNIQUE_ID: bool = get_bool_from_config("DEFAULT", "USE_PORT_AS_UNIQUE_ID")
INVERT_CURRENT_MEASUREMENT: int = get_int_from_config("DEFAULT", "INVERT_CURRENT_MEASUREMENT")

# --------- Raw BMS data capture (for troubleshooting) ---------
CAPTURE_RAW_DATA: bool = get_bool_from_config("DEFAULT", "BMS_CAPTURE_RAW_DATA")
CAPTURE_RAW_DATA_MAX_SIZE_MB: int = get_int_from_config("DEFAULT", "BMS_CAPTURE_RAW_DATA_MAX_SIZE_MB", 5)
CAPTURE_RAW_DATA_BACKUP_COUNT: int = get_int_from_config("DEFAULT", "BMS_CAPTURE_RAW_DATA_BACKUP_COUNT", 3)


check_config_issue(INVERT_CURRENT_MEASUREMENT not in (-1, 1), "Current polarity must be 1 or -1.")
check_config_issue(not 0 < MIN_CELL_VOLTAGE < MAX_CELL_VOLTAGE, "Invalid cell validation range.")
check_config_issue(BATTERY_CELL_DATA_FORMAT not in range(4), "Invalid cell data format.")
check_config_issue(POLL_INTERVAL is not None and not 0 < POLL_INTERVAL < float("inf"), "Invalid polling interval.")


def bytearray_to_string(data: bytearray) -> str:
    """
    Convert a bytearray to a string.

    :param data: Data to convert
    :return: Converted string
    """
    return "".join(f"\\x{byte:02x}" for byte in data)


def get_connection_error_message(battery_online: bool, suffix: str = None) -> None:
    """
    This method is used to check if the connection to the BMS is successful.
    It returns True if the connection is successful, otherwise False.
    It also handles the error logging if the connection is lost.

    :parambattery_online: Boolean indicating if the battery is online
    :param suffix: Optional suffix to add to the error message
    :return: True if the connection is successful, otherwise False
    """
    if battery_online is None:
        logger.info("  |- No battery recognized")
        return

    if battery_online:
        logger.error(">>> No response from battery. Connection lost or battery not recognized. Check cabeling!" + (" " + suffix if suffix else ""))
        return


def generate_unique_identifier(port: str, address) -> str:
    """
    Generate a unique identifier for the battery based on the port and address.

    :param port: Serial port
    :param address: Battery address
    :return: Unique identifier
    """
    return str(port).replace("/dev/", "") + "__" + (bytearray_to_string(address).replace("\\", "0") if address is not None else "0x01")


# --------- Raw BMS data capture (for troubleshooting) ---------
_capture_loggers: dict = {}
_capture_last_time: dict = {}
_capture_dir = path.joinpath("capture")


def _capture_id(port: Any) -> str:
    """
    Turn a port/address (e.g. "/dev/ttyUSB0", a BLE MAC, a CAN interface name) into a filesystem-safe id.

    :param port: Port, address or other connection identifier of the BMS
    :return: Filesystem-safe id
    """
    return re.sub(r"[^A-Za-z0-9_.-]", "_", str(port)) or "unknown"


def _get_capture_logger(capture_id: str) -> logging.Logger:
    """
    Get (or lazily create) the rotating JSON Lines logger used to capture raw/decoded data for one BMS.

    :param capture_id: Filesystem-safe id, see _capture_id()
    :return: Logger writing to capture/<capture_id>.jsonl
    """
    if capture_id not in _capture_loggers:
        cap_logger = logging.getLogger(f"SerialBattery.capture.{capture_id}")
        cap_logger.setLevel(logging.INFO)
        cap_logger.propagate = False
        if not cap_logger.handlers:
            _capture_dir.mkdir(exist_ok=True)
            handler = logging.handlers.RotatingFileHandler(
                str(_capture_dir.joinpath(f"{capture_id}.jsonl")),
                maxBytes=CAPTURE_RAW_DATA_MAX_SIZE_MB * 1024 * 1024,
                backupCount=CAPTURE_RAW_DATA_BACKUP_COUNT,
            )
            handler.setFormatter(logging.Formatter("%(message)s"))
            cap_logger.addHandler(handler)
        _capture_loggers[capture_id] = cap_logger
    return _capture_loggers[capture_id]


def _capture_serialize(value: Any) -> Any:
    """
    Recursively reduce a value to something JSON serializable for the capture log.
    Objects that look like battery.Cell (duck-typed via .voltage/.balance) are unwrapped to a dict,
    everything else that isn't a plain primitive/list/dict is replaced by its type name so that
    non-serializable internals (serial ports, BLE clients, ...) never break the capture.

    :param value: Value to serialize
    :return: JSON-serializable representation of the value
    """
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, (bytes, bytearray)):
        return value.hex()
    if hasattr(value, "voltage") and hasattr(value, "balance"):
        return {"voltage": value.voltage, "balance": value.balance}
    if isinstance(value, dict):
        return {str(k): _capture_serialize(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_capture_serialize(v) for v in value]
    return f"<{type(value).__name__}>"


def capture_raw_data(port: Any, direction: str, data: Any) -> None:
    """
    Append a raw tx/rx record to the capture log for this BMS connection, if BMS_CAPTURE_RAW_DATA is enabled.
    No-op (and virtually free) when disabled.

    :param port: Port, address or other connection identifier of the BMS
    :param direction: "tx" for data sent to the BMS, "rx" for data received from it
    :param data: Raw bytes (or any other request/response payload, e.g. Modbus registers or a CAN frame)
    """
    if not CAPTURE_RAW_DATA or not data:
        return
    try:
        record = {
            "t": time.time(),
            "dir": direction,
            "raw": data.hex() if isinstance(data, (bytes, bytearray)) else _capture_serialize(data),
        }
        _get_capture_logger(_capture_id(port)).info(json.dumps(record))
    except Exception:
        logger.exception("capture_raw_data exception")


def capture_decoded_data(port: Any, duration: float, success: bool, battery_obj: object) -> None:
    """
    Append a decoded-data + timing record to the capture log for this BMS connection, if
    BMS_CAPTURE_RAW_DATA is enabled. No-op (and virtually free) when disabled.

    :param port: Port, address or other connection identifier of the BMS
    :param duration: How long the refresh_data() call took, in seconds
    :param success: Whether refresh_data() reported success
    :param battery_obj: The battery instance to snapshot (its __dict__ is serialized)
    """
    if not CAPTURE_RAW_DATA:
        return
    try:
        capture_id = _capture_id(port)
        now = time.time()
        dt_since_last = now - _capture_last_time.get(capture_id, now)
        _capture_last_time[capture_id] = now
        record = {
            "t": now,
            "dir": "decoded",
            "dt_since_last": round(dt_since_last, 3),
            "duration_ms": round(duration * 1000, 1),
            "success": success,
            "decoded": _capture_serialize(vars(battery_obj)),
        }
        _get_capture_logger(capture_id).info(json.dumps(record))
    except Exception:
        logger.exception("capture_decoded_data exception")


def open_serial_port(port: str, baud: int, *, polling: bool = False) -> Union[serial.Serial, None]:
    """
    Open a serial port.

    :param port: Serial port
    :param baud: Baud rate
    :return: Opened serial port or None if failed
    """
    tries = 1 if polling else 3
    while tries > 0:
        try:
            return serial.Serial(port, baudrate=baud, timeout=0.1)
        except serial.SerialException as e:
            if not polling:
                logger.error(e)
            tries -= 1
    return None


def read_serialport_data(
    ser: serial.Serial,
    request: bytearray,
    timeout_seconds: float,
    extra_length: int,
    payload_length_pos: int,
    payload_length_size: str = "B",
    length_fixed: Optional[int] = None,
) -> Optional[bytearray]:
    """
    Serial port read helper that fixes some shortcomings of read_serialport_data_deprecated() and is more reliable.

    :param ser: Serial port
    :param request: Data to send
    :param timeout_seconds: Maximum time to wait for data
    :param extra_length: Length of everything else that's not counted in the payload length value contained at payload_length_pos. For example it's
      most likely the checksum and the header including the payload length field itself.
    :param payload_length_pos: Position of the payload length field in the packet
    :param payload_length_size: Size of the payload length field, e.g. "B", "H", "I", "L"
    :param length_fixed: Total fixed length of the data to read. If set, all other length arguments are ignored. If not set, length will be read from the data
    :return: Data read from the serial port or None on error
    """

    try:
        ser.reset_input_buffer()
        ser.write(request)
        capture_raw_data(ser.port, "tx", request)

        length_struct = Struct(">" + payload_length_size)
        if length_fixed is None:
            bytes_needed = payload_length_pos + length_struct.size
            payload_length = None
        else:
            bytes_needed = length_fixed
            payload_length = length_fixed

        data = bytearray()
        deadline = time.monotonic() + timeout_seconds
        while time.monotonic() < deadline:
            chunk = ser.read(max(1, ser.in_waiting))
            if chunk:
                data.extend(chunk)

            # Parse length once we have enough bytes
            if payload_length is None and len(data) >= bytes_needed:
                payload_length = length_struct.unpack_from(data, payload_length_pos)[0]
                # Update bytes needed for the complete message
                bytes_needed = payload_length + extra_length

            # Check if we have the complete message
            if payload_length is not None and len(data) >= bytes_needed:
                capture_raw_data(ser.port, "rx", data)
                return data

            # Sleep to prevent busy-waiting
            sleep(0.01)

        # Timeout occurred
        return None

    except Exception:
        logger.exception("read_serialport_data exception")
        return None


def validate_config_values() -> bool:
    """
    Validate the config values and log any issues.
    Has to be called in a function, otherwise the error messages are not instantly visible.

    :return: True if there are no errors else False
    """
    # Add empty line for better readability
    if len(errors_in_config) > 0:
        logger.error("")
        logger.error("*** CONFIG ISSUES DETECTED ***")

    # loop through all errors and log them
    for error in errors_in_config:
        logger.error("- " + error)

    # return True if there are no errors
    if len(errors_in_config) == 0:
        return True
    else:
        logger.error("The driver may not behave as expected due to the above issues.")
        logger.error(">>> Please check the CHANGELOG.md for option changes and the config.default.ini for all available options!")
        logger.error("")
        return False


def publish_config_variables(dbusservice) -> None:
    """
    Publish the config variables to the dbus path "/Info/Config/"

    :param dbusservice: DBus service
    """
    for variable, value in locals_copy.items():
        if variable.startswith("__"):
            continue
        if isinstance(value, float) or isinstance(value, int) or isinstance(value, str) or isinstance(value, List):
            dbusservice.add_path(f"/Info/Config/{variable}", value)


def get_venus_os_version() -> str:
    """
    Get the Venus OS version.

    :return: Venus OS version, e.g. v3.60
    """
    with open("/opt/victronenergy/version", "r") as f:
        return f.readline().strip()


def get_venus_os_image_type() -> str:
    """
    Get the Venus OS image type

    :return: Venus OS image type: normal or large
    """
    with open("/etc/venus/image-type", "r") as f:
        return f.readline().strip()


def get_venus_os_device_type() -> str:
    """
    Get the Venus OS device type.

    :return: Venus OS device type, e.g. Venus GX, Cerbo GX, etc.
    """
    with open("/sys/firmware/devicetree/base/model", "r") as f:
        return f.readline().strip()


# Save the local variables to publish them wtih publish_config_variables() to the dbus
# only if PUBLISH_CONFIG_VALUES is set to True
if PUBLISH_CONFIG_VALUES:
    locals_copy = locals().copy()
