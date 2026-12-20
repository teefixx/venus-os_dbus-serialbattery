#!/usr/bin/python
# -*- coding: utf-8 -*-
import os
import signal
import sys
from time import monotonic, sleep

from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib

from dbushelper import DbusHelper
from utils import (
    BATTERY_ADDRESSES,
    BMS_TYPE,
    DRIVER_VERSION,
    EXCLUDED_DEVICES,
    EXTERNAL_SENSOR_DBUS_DEVICE,
    EXTERNAL_SENSOR_DBUS_PATH_CURRENT,
    EXTERNAL_SENSOR_DBUS_PATH_SOC,
    get_venus_os_version,
    get_venus_os_image_type,
    get_venus_os_device_type,
    logger,
    POLL_INTERVAL,
    validate_config_values,
    CAPTURE_RAW_DATA,
)

from bms.daly import detect_daly

sys.path.insert(1, os.path.join(os.path.dirname(__file__), "ext"))

logger.info("")
logger.info("Starting dbus-serialbattery")

if CAPTURE_RAW_DATA:
    logger.warning("")
    logger.warning("!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!")
    logger.warning("!!! BMS_CAPTURE_RAW_DATA is enabled                   !!!")
    logger.warning("!!! raw and decoded BMS data is being logged to disk. !!!")
    logger.warning("!!! This is recommended only while troubleshooting    !!!")
    logger.warning("!!! disable it again afterwards to avoid unnecessary  !!!")
    logger.warning("!!! flash wear and disk usage.                        !!!")
    logger.warning("!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!")
    logger.warning("")


def poll_battery(loop, helpers, interval_ms):
    """Use one-shot timers. Never spin to catch up after a slow serial cycle."""
    start = monotonic()
    for helper in helpers.values():
        helper.publish_battery(loop)
    elapsed = int((monotonic() - start) * 1000)
    delay = max(50, interval_ms - elapsed)
    GLib.timeout_add(delay, poll_battery, loop, helpers, interval_ms)
    return False


def main():
    battery = {}

    def exit_driver(sig, frame, code=0):
        for device in battery.values():
            if device is not None:
                device.disconnect()
        sys.exit(code)

    signal.signal(signal.SIGINT, exit_driver)
    signal.signal(signal.SIGTERM, exit_driver)

    # show Venus OS version and device type
    logger.info("Venus OS " + get_venus_os_version() + " (" + get_venus_os_image_type() + ") running on " + get_venus_os_device_type())

    # show the version of the driver
    logger.info("dbus-serialbattery v" + str(DRIVER_VERSION))

    port = sys.argv[1] if len(sys.argv) > 1 else ""
    if port in EXCLUDED_DEVICES:
        return
    if not port.startswith("/dev/") or any(name != "Daly" for name in BMS_TYPE):
        logger.error("TFX accepts serial Daly only. Check the port and BMS_TYPE.")
        exit_driver(None, None, 1)
    if not os.access(port, os.R_OK | os.W_OK):
        logger.error("Serial port unavailable: %s", port)
        exit_driver(None, None, 1)

    # Preserve the upstream USB startup delay.
    sleep(16)
    for address in BATTERY_ADDRESSES or [None]:
        device = detect_daly(port, address)
        if device is not None:
            device.keep_open = len(BATTERY_ADDRESSES) <= 1
            battery[address or 0] = device
        else:
            logger.warning("Daly did not respond on %s at %s", port, address)
    if not battery:
        logger.error("No Daly connection at %s", port)
        exit_driver(None, None, 1)

    # Have a mainloop, so we can send/receive asynchronous calls to and from dbus
    DBusGMainLoop(set_as_default=True)
    mainloop = GLib.MainLoop()

    # Get the initial values for the battery used by setup_vedbus
    helper = {}

    for key_address in battery:
        helper[key_address] = DbusHelper(battery[key_address], key_address)
        if not helper[key_address].setup_vedbus():
            logger.error(f">>> Problem with battery set up at {port}" + (" and this bus address: " + ", ".join(BATTERY_ADDRESSES) if BATTERY_ADDRESSES else ""))
            exit_driver(None, None, 1)

        # Calculate the initial values for the battery
        battery[key_address].set_calculated_data()

    interval_ms = max(1, int(POLL_INTERVAL if POLL_INTERVAL is not None else next(iter(battery.values())).poll_interval))
    for device in battery.values():
        device.poll_interval = interval_ms
    logger.info("Daly polling interval: %d ms", interval_ms)
    GLib.timeout_add(interval_ms, poll_battery, mainloop, helper, interval_ms)

    # print log at this point, else not all data is correctly populated
    for key_address in battery:
        battery[key_address].log_settings()

    # check config, if there are any invalid values trigger "settings incorrect" error
    # and set the battery in error state to prevent chargin/discharging
    if not validate_config_values():
        for key_address in battery:
            battery[key_address].state = 10
            battery[key_address].error_code = 119

    # check, if external current sensor should be used
    if EXTERNAL_SENSOR_DBUS_DEVICE is not None and (EXTERNAL_SENSOR_DBUS_PATH_CURRENT is not None or EXTERNAL_SENSOR_DBUS_PATH_SOC is not None):
        for key_address in battery:
            battery[key_address].setup_external_sensor()

    # Run the main loop
    try:
        mainloop.run()
    except KeyboardInterrupt:
        pass
    finally:
        for device in battery.values():
            device.disconnect()


if __name__ == "__main__":
    main()
