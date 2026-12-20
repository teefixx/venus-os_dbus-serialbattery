############################################################################
#                                                                          #
#    Copyright (C) 2024 by macGH                                           #
#                                                                          #
#    For LICENSE see LICENSE file of                                       #
#    https://github.com/mr-manuel/venus-os_dbus-serialbattery              #
#                                                                          #
############################################################################

# NOTES
# This part is maintained by https://github.com/MacGH23

# Reading BMS via dbus-serialbattery
# Re-used
# https://github.com/mr-manuel/venus-os_dbus-serialbattery
# to make this class
# TFX supports serial Daly only.
# Use at your own risk !
#
# The return is a list of data.
# Depending on the cellcount, the list is longer or shorter
# Check first item for cellcount !
# Cellcount: Nr
# CellVolt1 to CellVolt[nr] in *1000 notation -> 3200 = 3,2V
# ....
# Temperature_Fet in °C
# Temperature_1   in °C
# temperature_2   in °C
# BatVolt in *100 notation -> 2380 = 23,80V
# Current in *100 notation -> 1300 = 13,00A; positive = DisCharge current, negative = Charge current
# SOC     in % (0..100)
#
# Version history
# macGH 20.08.2024  Version 0.1.0
# macGH 06.12.2024  Version 0.2.0: Update to newest serialbattery code

######################################################################################
# Explanations (see also standalone_serialbattery_test.py for an example)
######################################################################################

######################################################################################
# def __init__(self, devpath, driverOption, devadr, loglevel):
#
# devpath
# Add the /dev/tty device here, mostly .../dev/ttyUSB0, if empty default path /dev/ttyUSB0 is used
#
# driverOption
# 0 for serial Daly. devadr is unused.
#
# loglevel
# Enter Loglevel 0,10,20,30,40,50
# CRITICAL   50
# ERROR      40
# WARNING    30
# INFO       20
# DEBUG      10
# NOTSET      0
######################################################################################


import sys
import logging
from time import sleep


from standalone_helper import DbusHelper
from utils import (
    BATTERY_ADDRESSES,
    BMS_TYPE,
)

from bms.daly import detect_daly


class standalone_serialbattery:
    def __init__(self, devpath, driverOption, devadr, loglevel):
        # init with default
        self.devpath = "/dev/ttyUSB0"  # just try if is is the common devpath
        self.loglevel = 20  # just use info as default
        self.driveroption = driverOption
        self.devadr = devadr

        if devpath != "":
            self.devpath = devpath
        if loglevel != "":
            self.loglevel = loglevel

        logging.debug("Init bms class")
        self.cells = [0] * 24
        self.battery = {}
        self.helper = {}
        self.BatIds = []

    def bms_open(self):
        if self.driveroption != 0 or any(name != "Daly" for name in BMS_TYPE):
            raise ValueError("TFX supports serial Daly only (driverOption=0)")
        sleep(1)
        for address in BATTERY_ADDRESSES or [None]:
            device = detect_daly(self.devpath, address)
            if device is not None:
                device.keep_open = len(BATTERY_ADDRESSES) <= 1
                self.battery[address or 0] = device

        # check if at least one BMS was found
        battery_found = False

        for key_address in self.battery:
            if self.battery[key_address] is not None:
                battery_found = True

        if not battery_found:
            logging.error(
                ">>> No battery connection at " + self.devpath + (" and this Modbus addresses: " + ", ".join(BATTERY_ADDRESSES) if BATTERY_ADDRESSES else "")
            )
            raise Exception("BMS DEVICE NOT FOUND")

        for key_address in self.battery:
            self.helper[key_address] = DbusHelper(self.battery[key_address], key_address)
            self.BatIds.append(key_address)

        # print log at this point, else not all data is correctly populated
        # self.battery.log_settings()
        return self.BatIds

    def bms_close(self):
        for device in self.battery.values():
            device.disconnect()

    #############################################################################
    # Read Write operation function
    def bms_read(self, BatId=0):
        Status = []

        try:
            # Read all command
            logging.debug("Reading BMS")
            self.helper[BatId].publish_battery(True)

            # Cellcount
            # Cellvoltage
            # temperature_FET
            # temperature_1
            # temperature_2
            # temperature_3
            # temperature_4
            # total voltage
            # current
            # soc

            logging.debug("Analyse BMS")
            self.cell_count = self.helper[BatId].battery.cell_count
            Status.append(self.cell_count)

            # Voltages in 1000 -> 3590 = 3.590V
            for i in range(self.cell_count):
                voltage = int(self.helper[BatId].battery.get_cell_voltage(i) * 1000)
                Status.append(voltage)
                self.cells[i] = voltage

            self.temperature_fet = self.helper[BatId].battery.temperature_mos
            self.temperature_1 = self.helper[BatId].battery.temperature_1
            self.temperature_2 = self.helper[BatId].battery.temperature_2
            self.temperature_3 = self.helper[BatId].battery.temperature_3
            self.temperature_4 = self.helper[BatId].battery.temperature_4
            if self.temperature_fet is None:
                self.temperature_fet = 0
            if self.temperature_1 is None:
                self.temperature_1 = 0
            if self.temperature_2 is None:
                self.temperature_2 = 0
            if self.temperature_3 is None:
                self.temperature_3 = 0
            if self.temperature_4 is None:
                self.temperature_4 = 0
            Status.append(self.temperature_fet)
            Status.append(self.temperature_1)
            Status.append(self.temperature_2)
            Status.append(self.temperature_3)
            Status.append(self.temperature_4)

            # Battery voltage in 100 -> 25,81 = 2581
            self.voltage = int(self.helper[BatId].battery.voltage * 100)
            Status.append(self.voltage)

            # Current in 100 -> 9,4A = 940; + = charge; - = discharge
            self.act_current = int(self.helper[BatId].battery.current * 100)
            Status.append(self.act_current)

            # Remaining capacity, %
            self.soc = self.helper[BatId].battery.soc
            Status.append(self.soc)

        except Exception as e:
            (
                exception_type,
                exception_object,
                exception_traceback,
            ) = sys.exc_info()
            file = exception_traceback.tb_frame.f_code.co_filename
            line = exception_traceback.tb_lineno
            logging.error("Non blocking exception occurred: " + f"{repr(exception_object)} of type {exception_type} in {file} line #{line}")
            # Ignore any malfunction test_function()
            logging.error("Error during reading BMS")
            logging.error(str(e))

        return Status
