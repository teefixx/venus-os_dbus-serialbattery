# TFX changes

Base [99833373ff](https://github.com/mr-manuel/venus-os_dbus-serialbattery/commit/99833373ffcf442e61800805393c1118db093bdf). The original installation matches the relevant code at 81974f52c outside the patched regions. Its exact original commit could not be independently proven.

## Serial Daly cells

[d53931b](https://github.com/teefixx/venus-os_dbus-serialbattery/commit/d53931bd8785065f38302b46062e4581a9925dc9) creates the cell array in bms/daly.py during detection. Waiting for the first voltage poll left D-Bus without cell paths. Preserve existing cell objects when the count is unchanged. Initialise balancing as inactive until measured, as proposed in upstream PR #545.

## SoC reset

[759044e](https://github.com/teefixx/venus-os_dbus-serialbattery/commit/759044e9585ee164af83bdcab69d4f23f1cac778) fixes shared callbacks in dbushelper.py and the serial Daly queue in bms/daly.py. Upstream passed the trigger instead of the target and returned a false status to D-Bus. Both fixes are still needed at this base.

Write /Settings/ResetSocTo (0–100), wait for successful completion and verify the value before writing 1 to /Settings/ResetSocToApply. Use a single writer. Apply snapshots the current target. The trigger returns to zero after acceptance, not hardware confirmation. A pending serial request rejects another apply. Verify the resulting SoC before issuing another command.

With SOC_CALCULATION enabled, Apply changes the calculated SoC only. Serial Daly no longer resets on entry to float even if AUTO_RESET_SOC is enabled. Other drivers retain their own automatic reset policies. Site-specific controls remain in the private config.ini. GUI and installer files are unchanged.
