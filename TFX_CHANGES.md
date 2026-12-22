# TFX changes

Base [99833373ff](https://github.com/mr-manuel/venus-os_dbus-serialbattery/commit/99833373ffcf442e61800805393c1118db093bdf). The original installation matches the relevant code at 81974f52c outside the patched regions. Its exact original commit could not be independently proven.

## Serial Daly cells

[d53931b](https://github.com/teefixx/venus-os_dbus-serialbattery/commit/d53931bd8785065f38302b46062e4581a9925dc9) creates the cell array in bms/daly.py during detection. Waiting for the first voltage poll left D-Bus without cell paths. Preserve existing cell objects when the count is unchanged. Initialise balancing as inactive until measured, as proposed in upstream PR #545.

## SoC reset

[759044e](https://github.com/teefixx/venus-os_dbus-serialbattery/commit/759044e9585ee164af83bdcab69d4f23f1cac778) fixes shared callbacks in dbushelper.py and the serial Daly queue in bms/daly.py. Upstream passed the trigger instead of the target and returned a false status to D-Bus. Both fixes are still needed at this base.

Write /Settings/ResetSocTo (0–100), wait for successful completion and verify the value before writing 1 to /Settings/ResetSocToApply. Use a single writer. Apply snapshots the current target. The trigger returns to zero after acceptance, not hardware confirmation. A pending serial request rejects another apply. Verify the resulting SoC before issuing another command.

The direct RS485 revision blocks Apply if an old configuration still enables SOC_CALCULATION. Serial Daly no longer resets on entry to float even if AUTO_RESET_SOC is enabled. Other drivers retain their own automatic reset policies. Site-specific controls remain in the private config.ini. GUI and installer files are unchanged.

## Serial Daly runtime

1. [e044645](https://github.com/teefixx/venus-os_dbus-serialbattery/commit/e0446456b3b74d1dd0261b7d2f4b579082595800) fixes a disconnect exception in dbushelper.py when cell limits are unavailable. A complete poll resets the outage clock. Missing or unsafe extrema preclude extended recovery. The offline transition remains at 10 seconds, with normal restart after 60 seconds for unsafe or unknown extrema. A genuine outage can still trigger a Venus alarm.
2. [010b311](https://github.com/teefixx/venus-os_dbus-serialbattery/commit/010b311ad5ddd7f62e357037d275055468b59847) restricts dbus-serialbattery.py and standalone_serialbattery.py to serial Daly at 9600 baud. Use BMS_TYPE = Daly or an empty list. Other explicit types are rejected, including CAN and BLE. The other upstream modules remain for future merges. bms/daly.py keeps one handle per dedicated port, closes on I/O failure or every third consecutive failed poll and validates complete cell batches. Multiple addresses share the port by opening per poll. A one-shot GLib timer leaves at least 50 ms between runs. Balancing is requested at most once per five seconds after success. All other regular measurements retain their configured cadence subject to serial delays. An unsuccessful read cycle discards pending SoC commands to avoid delayed writes. Verify the resulting SoC before issuing another command.
3. [29a9acd](https://github.com/teefixx/venus-os_dbus-serialbattery/commit/29a9acdba5de39608a5772d1673c34ff11d945a7) adds per-process read-only /Diagnostics counters in dbushelper.py and bms/daly.py. SuccessfulPolls and FailedPolls count cycles. ConsecutiveFailures resets on success. Timeouts, InvalidFrames (header mismatch) and ChecksumErrors count transport events including detection. Reconnects counts dedicated port reopens, not confirmed recovery. AveragePollMs includes failed attempts. LastSuccessDurationMs and LastSuccessAgeSeconds start at -1. utils.py limits runtime opens to one attempt per cycle. The driver logs the first and every 60th consecutive poll failure.

These changes are specific to the TFX serial profile. Review the upstream poll loop, protocol checks and disconnect handling before each merge. See TEST_RESULTS.md for offline coverage.

## In-place Daly updates

[fdbabcd](https://github.com/teefixx/venus-os_dbus-serialbattery/commit/fdbabcd6c80cd522475985f0721dcddb62ab269b) changes menu 7 and --tfx in dbus-serialbattery/install.sh. The previous directory swap and enable.sh could reinstall GUI components and restart unrelated services. The new path preserves the installation, verifies a full backup and replaces only allowlisted files. It restarts both Daly services sequentially with D-Bus checks and attempts rollback on failure. This TFX-specific update requires a working dual Daly installation. Recheck the file list on upstream merges. See INSTALL_TFX.md and TEST_RESULTS.md.

## Automatic installation mode

[9d52b0f](https://github.com/teefixx/venus-os_dbus-serialbattery/commit/9d52b0fa259303376f02fceff07129575d9f6999) removes the existing-installation prerequisite in dbus-serialbattery/install.sh. Menu 7 and --tfx share one entry point. On clean systems the installer registers serial discovery with the packaged overlay helper and upstream service template. Existing systems keep the verified backup and sequential update procedure. Device and cell counts are discovered instead of requiring exactly two 16-cell devices. Check the registration rules against upstream enable.sh during future merges. See INSTALL_TFX.md and TEST_RESULTS.md.

## GUI v2 on first installation

[fe5388e](https://github.com/teefixx/venus-os_dbus-serialbattery/commit/fe5388eb2b83c04fa76ba794aa6960d8e54dae5e) fixes the serial-only first install in dbus-serialbattery/install.sh. A clean installation enables customizations and registers the bundled plugin on firmware supporting the GUI v2 API. It uses the same version threshold and destination as upstream custom-gui-install.sh without invoking legacy GUI setup. Existing installations retain their local plugin, QML and configuration. Review the version threshold, resource format, page names and destination on upstream merges. Regression tests are in tests/test_tfx_gui_install.py.

## Serial Daly package consolidation

[e845c73](https://github.com/teefixx/venus-os_dbus-serialbattery/commit/e845c738660bd8dd81d6369c4f02ec00b54c6bd2) removes unrelated BMS protocols, standalone entry points, BLE, CAN, MQTT and Modbus libraries, old GUI builds and unrelated test fixtures from tfx-custom. The bundled GUI v2 plugin, Victron D-Bus modules, overlay support, serial service, release hooks, licensing and original history remain. The installer and management scripts no longer depend on the removed packages. Configuration keys remain accepted for compatibility with existing config.ini files. The serial Daly polling code and DVCC calculations are unchanged.

## Routine installation and updates

[ea37af5](https://github.com/teefixx/venus-os_dbus-serialbattery/commit/ea37af5c4e163115823039ee627e3b0ff16f59aa) removes the one-time file inventory and pruning logic from dbus-serialbattery/install.sh. Menu 7 and --tfx now handle first installation and in-place updates without depending on historical package contents. Updates retain verified backups, sequential Daly restarts and recovery. Review the six update paths in INSTALL_TFX.md whenever upstream changes dependencies. See TEST_RESULTS.md for the two-service regression tests.

## TFX paths and backup names

[37c25bb](https://github.com/teefixx/venus-os_dbus-serialbattery/commit/37c25bb3df0947de36c0a9f151ebb3cda38fb30c) gives the driver a dedicated directory at `/data/apps/dbus-serialbattery-tfx`. Earlier TFX versions shared the upstream directory name and created separate backup trees under /data. This revision introduced dated backups and a directory move. The move has since been removed. The service launcher, shell helpers and USB hook use the TFX paths. The active GUI registration and serial service names remain unchanged. On upstream merges review install.sh, service/run, start-serialbattery.sh, the management helpers and rc/post-hook.sh together. See INSTALL_TFX.md for rollback and TEST_RESULTS.md for coverage.

## Independent TFX setup

[3aa8d1c](https://github.com/teefixx/venus-os_dbus-serialbattery/commit/3aa8d1c6bffe79f8c84e8f51025a7a8a24a4f052) removes directory migration and launcher rewrites from dbus-serialbattery/install.sh. The online installer and rc/post-hook.sh base setup decisions on the dedicated TFX directory. The previous package check rejects the new installer format before an older migration script can move files. Preserve this separation on upstream merges. Service names still overlap, so the installer checks for conflicting registrations. See INSTALL_TFX.md and TEST_RESULTS.md.


## Direct RS485 measurements and explicit writes

[83713b3](https://github.com/teefixx/venus-os_dbus-serialbattery/commit/83713b3d8c31cf7ca6134702c73c526ae538cd6c) removes local battery calculations from battery.py, dbushelper.py and dbus-serialbattery.py. The previous model could substitute estimates and smooth measurements even when Daly supplied data. bms/daly.py now passes through the current sample and uses reported cell extrema and temperature sensor IDs. MOS commands use the detected address. utils.py and config.default.ini retain transport and interface settings. The release workflow drops the obsolete telemetry edit. install.sh updates battery.py alongside the other driver files and checks the profile before deployment.

Review this separation when merging upstream. Keep serial conversion, data validation, explicit controls, and connection monitoring. See INSTALL_TFX.md for unavailable D-Bus paths and TEST_RESULTS.md for coverage.

## Node-RED readings and GUI v2 setup

[7d93815](https://github.com/teefixx/venus-os_dbus-serialbattery/commit/7d9381597a904f921079a5abb97c3d5c264a2a84) restores current smoothing in bms/daly.py and three derived D-Bus values in dbushelper.py that became unavailable in the direct RS485 revision. The filter starts with the first valid reading. Power uses the filtered current. Consumed Ah and cell spread use the reported capacities and extrema. Keep these calculations isolated from charging policy and preserve the polling interval during upstream merges.

[cb73f79](https://github.com/teefixx/venus-os_dbus-serialbattery/commit/cb73f79bddd0d3401efa4e1acd06e6cb8edccb88) handles missing rated capacity frames during Daly discovery. bms/daly.py retries 0x50 once before using the per-battery BATTERY_CAPACITY setting. utils.py validates the value. config.default.ini, enable.sh and install.sh provide a configurable default of 280 Ah. This remains necessary for devices that omit rated capacity. Keep reported remaining capacity independent.

[f18f0d6](https://github.com/teefixx/venus-os_dbus-serialbattery/commit/f18f0d636cd00becf8c9e99f72b849382b6bbbce) tightens first-install checks in install.sh. A set of URLs could hide duplicate registrations or incorrect titles. Verify the four page registrations against the bundled Qt resource and the driver product ID. When merging upstream GUI changes, check the title keys, QML names and plugin format together. See TEST_RESULTS.md for coverage.

## Additional GUI v2 measurements and alarms

[3092b09](https://github.com/teefixx/venus-os_dbus-serialbattery/commit/3092b0981f92f9ce0641abb07971ed7c4b9e53e3) replaces empty cell sum and current average fields in dbushelper.py. battery.py tracks a 30-second window per BMS. bms/daly.py records a sample once per valid 0x90 reply before smoothing. Keep the GUI sum separate from the measured pack voltage and check for duplicate averaging on upstream merges.

[2129cb9](https://github.com/teefixx/venus-os_dbus-serialbattery/commit/2129cb9f14793cfd6956bf5fd8d0cf991c9bf5f3) separates pack voltage alarms from cell voltage in bms/daly.py. Earlier code treated the low nibble as a pack voltage warning and both high pack voltage levels as alarms. battery.py and dbushelper.py now expose six additional 0x98 conditions. Preserve individual levels and independent paths when merging upstream. See INSTALL_TFX.md for bit assignments and TEST_RESULTS.md for coverage.

## Daly MOSFET temperature

[87aefb2](https://github.com/teefixx/venus-os_dbus-serialbattery/commit/87aefb2f5afce1fca437d03a243ab1d65fd58f92) supplies the existing GUI v2 General binding `/System/MOSTemperature`. Previously bms/daly.py discarded the last byte of the discovery reply and never refreshed 0x94. The new optional read follows the regular poll and leaves the registered cell array, charging permissions and cycle counter intact. battery.py clears the reading on offline reset and dbushelper.py publishes it read-only. No QML or installer change is required.

When merging upstream, check whether the target firmware uses this byte and whether status is already polled. Keep a single bounded request, preserve the independent 0x92 readings and retain invalid values for missing data. See INSTALL_TFX.md for limitations and TEST_RESULTS.md for offline coverage.

## First installation after removing the old driver

[bfdcb5f](https://github.com/teefixx/venus-os_dbus-serialbattery/commit/bfdcb5f174cadf0f706c2c108d020b8c829b875a) handles an orphaned launcher in dbus-serialbattery/install.sh. Mounting a persistent service overlay could reveal a previously invisible template, causing a silent exit and preventing retries. The installer now recognizes the exact previous launcher and logger, backs them up, replaces only the launcher and attempts rollback on failure. Keep the preflight and post-mount safeguards together during upstream merges. If the packaged service scripts change, review the strict comparison before supporting other versions.

## Daly without balancing and first-start behaviour

- [57817da](https://github.com/teefixx/venus-os_dbus-serialbattery/commit/57817dabe719e7f442ec9ee2034f86746f3b6060) removes 0x97, the cell balance field, capture output and D-Bus balance paths from bms/daly.py, battery.py, utils.py and dbushelper.py. A missing optional hardware feature could previously fail a whole poll. Keep the 0x98 cell difference alarm and the normal cell data when merging upstream.
- [f4e2589](https://github.com/teefixx/venus-os_dbus-serialbattery/commit/f4e25896454d9461aecb010a0f7becb4852cdb86) aligns the GUI v2 registration and Qt namespace with the underscore name requested by FlashMQ. The previous package used a hyphen. The repacked four pages omit balance controls, status and subscriptions. Review the name and resource prefix together on future plugin updates. Normal driver updates preserve GUI files.
- [150d109](https://github.com/teefixx/venus-os_dbus-serialbattery/commit/150d109245c0eff5f3f706a5b974241d4098f11e) changes install.sh and restart.sh. Serial-starter reads its rules at startup. The first install now restarts that supervisor once after registration and checks for actual Daly readings. Normal manual restarts check one TFX port at a time. Do not merge upstream global process termination or Bluetooth/CAN restarts into this serial-only profile.

## Reinstallation with supervised services

Commit c6e508ac66094dca67f3cc75ea25ce7bd86e9833 changes option 7 in dbus-serialbattery/install.sh. Uninstall can leave supervised service directories until reboot. Their presence used to block first installation. Verify the complete set before replacing launchers, save scripts and state, preserve supervisor files and recover on registration failure. This TFX-specific behavior depends on the packaged launcher and logger. Recheck both during upstream synchronization. See tests/test_tfx_gui_install.py and INSTALL_TFX.md.

## TFX configuration selection and GUI registration

- 7a086066105fdb003d82353718af9254f9645269 updates dbus-serialbattery/install.sh and tests/test_tfx_gui_install.py. First installation previously ignored the previous driver's configuration. Import and back up that file when present. Updates validate and keep the active TFX settings. Keep these rules when merging upstream installer changes.
- 81ab33bbd28200d207f3ecbfa3f0e3d84f0fadd3 updates the same files. A dangling legacy GUI activation link blocked first installation. Record and replace only that exact obsolete link with a real plugin directory. Keep the guard for other links and restore the old link on registration failure. This handles the legacy layout without changing upstream or the QML resources.


## Supervised startup, logging and upstream GUI v2 registration

Compared against mr-manuel master at 99833373ffcf442e61800805393c1118db093bdf.

- be44b3d0d4ac590540b81ea1abf58a7b1fda2ee6 restores stopped supervised services and detects multilog writing to a deleted file. install.sh and restart.sh use svc down/up with per-device checks. disable.sh and uninstall.sh stop verified loggers before optional cleanup. This keeps the upstream supervisor workflow scoped to identified services.
- 91faea7c53f0e29439968b58ebf2ad9fa0173921 restores the upstream plugin name and Qt resource directory in qml/plugin/v3.80_21.json and both GUI helpers while retaining the TFX pages.
- 9170a102f32af70cdda76831eef947acb5ab4a63 prevents a scan of an empty new plugin directory in install.sh and adds guarded migration of the previous stock plugin. See INSTALL_TFX.md for backup and recovery. Regression tests are in tests/test_tfx_gui_install.py.

## GUI v2 plugin name compatibility

The web client received all MQTT chunks but rejected the upstream-style hyphenated name before loading QML. This supersedes the earlier recommendation to use the upstream identifier. Keep the upstream service names and the TFX GUI content.

- 8a6f74f187651337591060305accbbc1c5860290 restores dbus_serialbattery in the resource, URLs and both GUI helpers. The enabled directory and filename match for FlashMQ.
- dcb4d5d40d03becf82d154278528431753548986 updates install.sh and tests/test_tfx_gui_install.py. Only the exact previous hyphenated TFX registration and matching bundled resource qualify for migration. Publish complete missing subtrees before retiring the old registration. See INSTALL_TFX.md for backup and recovery.

## Port device pages to the public GUI v2 plugin module

All four menus registered but failed on open because DeviceListPluginPage was unavailable. The GUI reads each QML component on navigation. Resource lookup and translations alone did not test component creation.

- 617e4a9a8093374900f50062097772631526333b provides the four editable gui-v2 sources and the matching bundled resource. Follows VictronEnergy/gui-v2 at 7b52486bf89bbf353b4d7aa225a231dbe9afde27 (PluginDevicePage, serviceUid and PluginDataItem). Retain this port while upstream uses the older page API. The driver and its write callbacks are unchanged.
- 5795192bbecdba69bad585feee9f1e14a000e1ec extends install.sh and the migration tests to update a matching stock plugin in place. Customized GUI files remain protected. See INSTALL_TFX.md.

To rebuild run python3 gui-v2/build.py with PySide6 Essentials 6.12.1. It retains the bundled translations. Record the resulting SHA-256 as current_gui in install.sh and account for the previous stock version when changing the package.

## Compact pages in plugin 1.3

- 10bf1dd3f943440f4dc7cb285d92dc55dded59bd updates gui-v2/PageBatteryDbusSerialbattery.qml and the CellVoltages page, removes TimeToSoc and rebuilds the resource with gui-v2/build.py. The former vertical lists required scrolling on a 7-inch landscape display. The summary and four-cell rows follow mr-manuel master 99833373ffcf442e61800805393c1118db093bdf using the public PluginDevicePage API. Preserve Daly capacity and power data, show active alarms together and omit unsupported balancing, heating and DVCC controls. General prefers the cell sum for displayed voltage with pack voltage as fallback. Stored D-Bus values are unchanged.
- a69c3ef7f58adb49394e7487a304a84541c3b9fe updates install.sh and tests/test_tfx_gui_install.py for exactly three integrations, including Settings, and matching stock upgrades from versions 1.1 and 1.2. See INSTALL_TFX.md for recovery. The earlier section on four device pages describes version 1.2.

## Option 7 installer handoff

dcc9dffb3f158100ed99530784c72ce5a352ded5 changes dbus-serialbattery/install.sh and tests/test_tfx_gui_install.py. Older menu copies used local GUI migration rules against newer packages. Option 7 now hands control to the packaged install.sh using --tfx-menu-archive with the already downloaded branch archive. Keep the TFX profile line, handoff v1 marker and argument compatible so saved menus can still start a newer installer. The current installer owns confirmation, backup, migration and service checks. The menu uses the same package delegation principle as upstream enable.sh without changing the TFX service lifecycle. Local archives and the upstream choices keep their existing paths.

## Installer location

Commit 752026d25699e105237d1f8c72ccaf2cb59cae19 changes dbus-serialbattery/install.sh and tests/test_tfx_gui_install.py. The old download instructions placed the menu outside the application. Putting it inside the application previously blocked first installation because the destination already existed. TFX option 7 now accepts a directory containing just the recognized installer, saves that menu during the directory swap and restores it on rollback. It stages the downloaded menu inside the driver directory and opens it before unlinking the temporary name. This keeps the installed menu available until the normal backup and update. The special handling applies to the TFX destination and option 7 only. Upstream options are unchanged. See INSTALL_TFX.md for the initial download and TEST_RESULTS.md for coverage.

## Daly identity and supervised restarts

- 55b55d78328ec07221804cef9826609dc653d5de changes dbus-serialbattery/bms/daly.py. Missing code frames could previously produce a D-Bus identity built from an absent date and the configured fallback. Reject incomplete identification at detection, validate five frames and calendar dates, and retain explicit port identification. A recognized battery can still use the capacity fallback. Covered by tests/test_tfx_runtime.py and tests/test_dbushelper_temperature.py.
- 732b1b220e60a613a802cdf85a1fe5254388c575 changes dbus-serialbattery/install.sh and restart.sh. A manual start could open a port while Venus was scanning other protocols. Let the existing serial-starter complete the scan after each stop, including rollback. Check service availability, device instance and serial identity before accepting a replacement. Report the last failed condition on timeout. Covered by tests/test_tfx_gui_install.py.
- These changes address TFX rolling updates and Daly-only discovery. Keep them when merging upstream until equivalent behavior has been verified. No changes to the shared Venus service, GUI resources, user configuration, polling interval or Node-RED are required by this change. See INSTALL_TFX.md for identification requirements and recovery.

## GUI v2 detail pages 1.4

[c1cb6e7f](https://github.com/teefixx/venus-os_dbus-serialbattery/commit/c1cb6e7fe3d81b99a7205acf6ba4e20542806d17) ports the three supported QML pages from the upstream master resource at 99833373ffcf442e61800805393c1118db093bdf. The earlier TFX version drew its own rectangles and assigned fixed proportions to labels. General and Cell Voltages now use Victron list settings, native quantities, measured titles, and upstream Flow sizing with integer widths to avoid rounding an extra item onto another line. Settings restores the IO and Settings groups while retaining TFX confirmation and access checks.

The three gui-v2/PageBatteryDbusSerialbattery*.qml files retain the original copyright notices. The public plugin API is still required because DeviceListPluginPage was unavailable. Cell colors use voltage extrema because the Daly profile has no balance status. General retains the extra power and capacity group, handles active Daly alarms and omits unsupported limits and heaters. Time to SoC is excluded. Revisit the adapter when upstream ships equivalent public components.

gui-v2/build.py generates the 1.4 resource in dbus-serialbattery/qml/plugin/v3.80_21.json. dbus-serialbattery/install.sh upgrades an unmodified 1.3 pair as well as earlier supported versions. tests/test_tfx_gui_install.py checks the package checksum, structure, update, custom plugin preservation and rollback. See TEST_RESULTS.md for Qt test scope.
