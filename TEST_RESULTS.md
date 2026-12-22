# TFX verification

Code revision 759044e9585ee164af83bdcab69d4f23f1cac778 on macOS with Python 3.14 and pytest 9.2.0.

Run `python -m pytest` from the repository root with pytest and pyserial installed. All 128 tests passed, including four in tests/test_tfx_daly.py.

- Detect cells before the first voltage poll and preserve them on repeated detection.
- Validate the staged target, delayed rearm, repeated requests, pending request protection and the serial frame for 75.5%, 0% and 100%.
- Reject invalid inputs and ignore trigger zero.
- Keep calculated SoC separate from the hardware command.

D-Bus, GLib scheduling and the serial interface were simulated. Hardware acceptance, concurrent clients and live GUI operation have not been tested. This is a development build.

## Serial Daly runtime verification

Revision 29a9acdba5de39608a5772d1673c34ff11d945a7 passed all 138 tests on Python 3.14 with pyserial. Black 25.1.0 and Flake8 7.5.0 passed for the six changed Python files.

tests/test_tfx_runtime.py exercises Daly-only detection, 36 standard D-Bus paths including three write callbacks, missing extrema, intermittent and sustained failures, recovery, fragmented and corrupt replies, invalid SoC retry, duplicate cell frames, serial reopen, absent hardware, incomplete identification and timer overruns.

For 60 simulated successful one-second cycles on a dedicated port the test measured one open, 12 balance requests and 60 cell and alarm reads each. The prior loop opened once and requested balance once per cycle. This excludes detection and uses simulated serial methods. No CPU, RAM or long-term hardware reliability measurements were made.

Before deployment verify actual serial timing, port recovery, D-Bus values and alarm transitions on isolated hardware. No production installation or GUI changes.

## In-place installer fdbabcd6c80cd522475985f0721dcddb62ab269b

Bash syntax and 14 isolated scenarios passed. The scenarios covered menu 7 success, cancellation, quit, missing config, failed download, damaged archive, rejected configuration, failed backup comparison, invalid cells, wrong instance after each of the two restarts separately, missing successful polls, --tfx and a full archive assembled from the fork with the new installer.

The test harness redirected filesystem paths to temporary directories, simulated curl, svc and D-Bus, and shortened wait times. The full archive case ran the driver's configuration validation with platform stubs. Checks included backup contents, protected files, restart order, failed activation rollback and temporary directory cleanup. No live activation was performed with this installer.

## Automatic installer 9d52b0fa259303376f02fceff07129575d9f6999

Bash syntax and 15 isolated scenarios passed. The tests covered clean setup, cancellation, incomplete and legacy installs, failed download, stale registration, incomplete overlay support, failed mount, failed registration with cleanup, old firmware, existing overlay via --tfx, one 8-cell service, two 16-cell services, rollback after second restart failure and a full staged package.

The harness used temporary paths, real package configuration validation with platform stubs, simulated download, mount state and activation, simulated D-Bus and supervisor responses, and shortened polling deadlines. It checked installation files, template permissions, preservation of existing settings, update backups and service order. A real first boot, physical serial discovery and firmware upgrade remain untested.

## GUI v2 first installation fe5388eb2b83c04fa76ba794aa6960d8e54dae5e

All 150 tests passed on Python 3.14. Bash syntax passed for install.sh, and Black and Flake8 passed for tests/test_tfx_gui_install.py.

The 12 new tests exercise menu 7 and --tfx in temporary directories with simulated firmware, mount state, download, supervisor and D-Bus. They cover v3.80~20, v3.80~21, v3.80 and v3.90~19, malformed resources, missing product integration, a conflicting plugin, late failure cleanup, matching plugin reuse on success and failure, and updates with customized or disabled GUI. Update checks include bytes, inode and modification time of protected files.

An additional isolated v3.90~19 check used the full staged package and driver config validation with platform stubs. No live installation, on-device GUI rendering, web rendering or firmware reboot was tested.

## Serial-only package e845c738660bd8dd81d6369c4f02ec00b54c6bd2

All 83 tests in the reduced suite passed on Python 3.14. The previous 150 included 70 tests for retired drivers. Three new cases cover the package contents, successful migration with modified and linked files, and preservation of old files on restart failure. Shell syntax, Black and Flake8 checks passed on the changed scripts and Python files.

A separate isolated migration used the complete ed5b7b6 driver, the reduced package, platform stubs and two simulated services. Both restarts passed in order. The first run removed 374 known files (62.73 MiB) and kept the verified backup. A second run removed zero files. A clean install using the full reduced package also passed. No live Venus OS update, hardware communication or CPU and RAM measurement was performed for this revision.

## Routine installer ea37af5c4e163115823039ee627e3b0ff16f59aa

All 83 tests passed on Python 3.14.6. Bash syntax, Black and Flake8 checks passed for the changed installer and test module. The isolated tests exercise new installations and updates with no migration file, including GUI registration on first installation and preservation of existing settings, GUI files and Node-RED flows. Two simulated Daly services restarted in sequence. An injected failure on the second restart restored the changed driver file and restarted services in reverse order. The previous backup and local files survived both scenarios. This installer revision was tested offline only.

## Dedicated TFX directory 37c25bb3df0947de36c0a9f151ebb3cda38fb30c

All 89 tests passed on Python 3.14.6. Bash syntax, Black and Flake8 checks passed. The tests used temporary paths and simulated D-Bus and supervisor services. Coverage included new setup, the directory move with two services, boot entries and launcher copies, same-day backup numbering, another in-place update, rollback on the second restart, conflicting directories, linked launchers and an unknown previous driver. The local archive test exercised --tfx-local and --local with a simulated initial configuration and a protected existing configuration. Physical USB boot, firmware restart and production installation were not tested.

## Independent setup 3aa8d1c6bffe79f8c84e8f51025a7a8a24a4f052

All 91 tests passed on Python 3.14.6. Bash syntax, Black and Flake8 checks passed. Isolated menu and local archive tests verified that the former directory and its files retained their contents, inodes and modification times during installation and update. The new configuration and dated backup contained no imported settings or private modules. Other cases covered conflicting boot entries, services and templates, a linked destination, a foreign launcher during update, two-service rollback and GUI preservation. No production installation or hardware tests were performed.


## Direct RS485 driver 83713b3d8c31cf7ca6134702c73c526ae538cd6c

All 94 tests passed on Python 3.14.6. Black, Flake8 and Bash syntax checks passed. Tests include a complete simulated 16-cell poll with framed replies, unfiltered signed current changes, independently reported cell extremes, remaining Ah, temperatures, alarm bits, unavailable values, disconnect permissions, explicit MOS and SoC writes, the legacy local reset guard and installer rollback including battery.py. A separate import and settings test used platform stubs for two device instances and ignored old calculated SoC and history entries.

The tests did not use physical RS485 devices or the live Venus system. No verification of Node-RED logic, DVCC behavior, GUI rendering, CPU or RAM consumption on hardware is implied.

## Daly readings, capacity fallback and GUI registration

All 119 tests passed with Python 3.14.6 and pytest 9.2.0 through commit f18f0d636cd00becf8c9e99f72b849382b6bbbce. Bash syntax checks for install.sh and enable.sh, Black and Flake8 passed.

- [7d93815](https://github.com/teefixx/venus-os_dbus-serialbattery/commit/7d9381597a904f921079a5abb97c3d5c264a2a84) covers 36 Node-RED paths, a simulated 16-cell poll, signed current filtering, power, consumed Ah, voltage spread and missing inputs.
- [cb73f79](https://github.com/teefixx/venus-os_dbus-serialbattery/commit/cb73f79bddd0d3401efa4e1acd06e6cb8edccb88) covers rated capacity priority, retry, invalid replies, a user value, the 280 Ah default, disabling the fallback and preserving installed configuration.
- [f18f0d6](https://github.com/teefixx/venus-os_dbus-serialbattery/commit/f18f0d636cd00becf8c9e99f72b849382b6bbbce) checks D-Bus product ID 0xBA77 and the bundled plugin in temporary installations using menu 7, --tfx and a local archive. Tests reject each missing page, an incorrect title, a duplicate, a wrong product ID and a corrupt resource. They cover existing plugins, late failure cleanup, update preservation and rollback with two simulated services.

No live Venus OS installation, GUI rendering, physical RS485 or Node-RED flow test was performed. A registered Time to SoC page does not imply available forecasts.

## Cell sum, average current and Daly alarms

All 142 tests passed through [2129cb9](https://github.com/teefixx/venus-os_dbus-serialbattery/commit/2129cb9f14793cfd6956bf5fd8d0cf991c9bf5f3) with Python 3.14.6 and pytest 9.2.0. Black 25.1.0 and Flake8 passed on the driver and TFX test files.

- [3092b09](https://github.com/teefixx/venus-os_dbus-serialbattery/commit/3092b0981f92f9ce0641abb07971ed7c4b9e53e3) covers missing, invalid and complete cell frames, three formats, 16 active cells with padding, irregular sampling, signed values, expiry, repeated publication, independent devices and offline reset. The simulated 16-cell cycle issued the same seven commands including balancing.
- [2129cb9](https://github.com/teefixx/venus-os_dbus-serialbattery/commit/2129cb9f14793cfd6956bf5fd8d0cf991c9bf5f3) exercises isolated warning and alarm bits, simultaneous levels, single-bit hardware faults, polarity inversion, unrelated flags, missing and malformed frames, clearing and offline reset. All 16 published alarm paths including BmsCable match bindings in the packaged GUI v2 General page.

Tests used simulated serial and D-Bus data. No production changes, physical alarm triggering, GUI rendering or live temperature verification were performed.

## Daly MOSFET temperature

All 152 tests passed on [87aefb2](https://github.com/teefixx/venus-os_dbus-serialbattery/commit/87aefb2f5afce1fca437d03a243ab1d65fd58f92) with Python 3.14.6 and pytest 9.2.0. The baseline passed 142 tests. Black 25.1.0 and Flake8 7.5.0 passed on all four changed Python files.

- tests/test_dbushelper_temperature.py covers read-only registration, raw zero, limits, negative and zero temperatures, independent devices, 0x92 separation, offline clearing, sensor faults and recovery.
- A simulated 41-poll run issued eight optional requests and nine balance requests. Missing, malformed and mismatched 0x94 replies kept the primary polls successful. Separate checks cover a delayed primary poll, checksum rejection, timeout diagnostics and recovery with a valid serial response.
- Offline replay of two recorded 0x94 and 0x92 response pairs produced distinct MOS and battery readings with matching cycle counts. Inspection of the packaged Qt resource confirmed the General page reads `/System/MOSTemperature` as Celsius.

The tests used simulated serial ports and D-Bus. Live timing, rendering and the firmware-specific sensor identity remain unverified. No production deployment was performed.

## Orphaned service template on first installation

[bfdcb5f](https://github.com/teefixx/venus-os_dbus-serialbattery/commit/bfdcb5f174cadf0f706c2c108d020b8c829b875a) passed 164 offline tests, Bash syntax validation and Black and Flake8 checks on tests/test_tfx_gui_install.py. The original installer failed the four new acceptance and rollback scenarios. The corrected version passed those scenarios with the template already visible and with the simulated overlay revealing it during setup. Eight additional cases reject a previous app directory, custom launcher, altered logger, extra file, symlink, active service, existing discovery rule or service appearing during setup. The checks also cover preserving a separate config.ini and avoiding service restarts.

The packaged launcher with the previous path and the unchanged logger passed a separate byte comparison. No live mount, installation or hardware test of the fix was performed.

## Automatic first start and Daly-only restart

[150d109](https://github.com/teefixx/venus-os_dbus-serialbattery/commit/150d109245c0eff5f3f706a5b974241d4098f11e) includes [f4e2589](https://github.com/teefixx/venus-os_dbus-serialbattery/commit/f4e25896454d9461aecb010a0f7becb4852cdb86) and [57817da](https://github.com/teefixx/venus-os_dbus-serialbattery/commit/57817dabe719e7f442ec9ee2034f86746f3b6060). All 173 offline pytest cases passed on Python 3.14, including simulated first installation, two-port restart, unchanged supervisor PID or D-Bus owner, wrong instance, timeout, missing ports, foreign launcher, update and rollback. The serial replay expects no 0x97 request. Tests still cover cell voltages, the cell difference alarm, temperature and controls. Earlier balance request counts above describe historical builds.

Bash syntax checks passed. The changed Python files passed Black 25.1.0 and Flake8. Qt parsed all four QML files. The Qt resource loaded locally and the four pages and eight translation catalogues matched the source bytes. No live installation, shared service restart, display rendering or MQTT delivery test of this revision was performed.

## Existing services during first installation

Revision c6e508ac66094dca67f3cc75ea25ce7bd86e9833 passed all 179 tests, bash syntax checking for install.sh and flake8 for tests/test_tfx_gui_install.py. Six additional simulated cases cover a running linked service and a stopped directory, registration rollback, an altered launcher, a link outside the Venus service tree, unknown supervisor status and a modified logger. Service control and D-Bus were simulated. Actual serial discovery and readings on hardware remain unverified for this revision.

## Previous configuration and dangling GUI link

Revision 7a086066105fdb003d82353718af9254f9645269 passed 185 tests. The installer tests cover exact copies, active configuration priority, unrelated loose files, explicit USB settings, invalid input and backups. A synthetic configuration also loaded correctly with the actual utils.py parser.

Revision 81ab33bbd28200d207f3ecbfa3f0e3d84f0fadd3 passed 190 tests. The five added cases cover a dangling legacy link with two stopped services, rollback, a foreign target, a live target and a changed target. Bash syntax, Black and Flake8 passed for the relevant files. These are isolated tests with simulated service control and D-Bus. No installation or hardware startup was performed.


## Supervised startup, logging and upstream GUI v2 registration

Code through 9170a102f32af70cdda76831eef947acb5ab4a63. All 206 pytest cases passed, including simulated supervised service recovery, stale and stopped loggers, port conflicts, failed restarts, uninstall sequencing, GUI migration, customized registrations and conflicts. Bash syntax checks passed for driver shell scripts. Black and Flake8 passed for tests/test_tfx_gui_install.py.

Qt 6.12.1 registered the bundled resource, opened all four QML files under :/dbus-serialbattery/ and loaded eight translation catalogs. This validates resource access. Physical serial traffic, the installed Venus OS supervisor, local rendering and web rendering still require verification after deployment.

## GUI v2 identifier regression

Code through dcb4d5d40d03becf82d154278528431753548986. The previous web client log confirmed rejection of the hyphenated name after MQTT delivery. The earlier Qt resource test alone could not detect this failure.

206 pytest cases passed, including identifier validation, migration from the rejected package with empty and missing target directories, conflicts, symlinks, customized files and rollback. Bash syntax, Black and Flake8 passed for the changed scripts and tests. Qt 6.12.1 registered the corrected RCC and read four QML pages and eight translations. These checks do not confirm display or browser rendering after deployment.

## PluginDevicePage port

Code through 5795192bbecdba69bad585feee9f1e14a000e1ec. Reproduced the missing DeviceListPluginPage error by opening all four entries in the installed web GUI before the change. Victron's plugin compiler identified API 1.0 for the new pages. Qt 6.12.1 created all four components from the built resource twice using the upstream PluginPage and PluginDevicePage QML, simulated service properties, mock widgets and data items. General exposed 31 entries and Cell Voltages exposed 21 for a simulated 16-cell device. Eight catalogs loaded. No writes to real devices.

209 tests passed after correcting the rollback fixture to include the port used to inject the failure. All nine migration cases passed separately. An additional simulated update used the byte-exact old underscore package with two mock services and verified the backup and both installed copies. Bash syntax and Python formatting/lint checks passed. On-device rendering, real controls and web rendering of the new package still need verification.

## Compact GUI 1.3

Code through a69c3ef7f58adb49394e7487a304a84541c3b9fe. The final suite passed 211 tests after replacing the original four-page assumption with the requested three-page contract. Shell syntax, Black and Flake8 passed for changed scripts. A separate option 7 simulation with two services and the exact 1.2 JSON verified the backup and both updated copies.

Qt 6.12.1 rendered both compact pages from the packaged RCC using Victron's PluginPage and PluginDevicePage with simulated PluginDataItem values. At 738 by 410 content pixels, all 16 cells and the five summary values fit together. General displayed five rows. Tested English and German catalogs, missing values and a high voltage alarm. Some captions remain English. Physical display and web client verification require deployment.

## Option 7 handoff

dcc9dffb3f158100ed99530784c72ce5a352ded5 passed 220 pytest cases, Bash syntax, Black and Flake8. Nine focused cases covered executing a distinct packaged installer in a single archive download, network failure, corrupt archive, missing script, wrong profile, syntax errors, incompatible menu, cancellation and child error propagation. The temporary Venus layout used simulated downloads, services and D-Bus. No production deployment was performed.

## Driver directory installer

Commit 752026d25699e105237d1f8c72ccaf2cb59cae19 passed 227 tests in the isolated suite. Installer checks included first install with only the menu, update with configuration and menu backup, cancellation, recovery after registration failure, hidden files, links and unrelated content. Bash syntax and Python formatting and lint checks passed. The initial download block from INSTALL_TFX.md was also exercised with mocked downloads and services for first installation and update. Both left the packaged install.sh in the driver directory and created no /data/install.sh. No live Venus OS installation or hardware test was performed.

## Sequential rediscovery and Daly startup identity

Tested 55b55d78328ec07221804cef9826609dc653d5de and 732b1b220e60a613a802cdf85a1fe5254388c575 together. The final isolated run passed all 239 tests on Python 3.14. Bash syntax checks passed for install.sh and restart.sh. Black and flake8 passed for changed Python files.

The missing identity and delayed rediscovery tests both failed against 5bb89af8c68880a358ebe5f6e28ac6f712b96801 before the fix. New coverage includes incomplete and unordered frames, retry with a real code and fallback capacity, a blank code with verified date and rated capacity, explicit port identification, changed D-Bus instance or serial, missing rule, stopped discovery and supervised rollback. Simulated discovery delays and D-Bus changes exercise the update deadline without real waiting. A forced driver start during the supervised update fails the test.

No Venus OS access, hardware test or production deployment was performed for this revision. Actual firmware probe scheduling and physical RS485 responses remain unverified.

## GUI 1.4 based on mr-manuel 99833373

Commit c1cb6e7fe3d81b99a7205acf6ba4e20542806d17 passed all 242 isolated pytest tests. Bash syntax, Black and flake8 passed for the changed scripts and tests. Repacking with PySide6 Essentials 6.12.1 reproduced the same JSON byte for byte. A separate menu 7 simulation used the actual stock 1.3 JSON from b973fdf10c0ff004ce6c7272fa8c4dcbbf0e0e03 for both installed copies. Both reached 1.4, previous-gui.json matched 1.3 and config.ini remained unchanged.

The packaged Qt resource was registered offscreen and its three QML URLs opened with English and German translation catalogs at widths 380, 800 and 1024. The harness used Victron GUI v2 7b52486bf89bbf353b4d7aa225a231dbe9afde27 page bases and list-setting layout with local substitutes for device data, theme, controls and host internals. Landscape previews at 800 pixels showed all 16 simulated cell readings in four rows plus the overview. An additional 18-cell example exercised a partially filled row and a simulated low SoC alarm. No QML errors were reported in the final smoke tests.

No live Venus OS, physical display, FlashMQ, web console, VRM, external link handling or hardware writes were tested. Platform fonts, translations and spacing may differ from the mock and upstream screenshots.
