# TFX serial Daly installation and updates

Menu 7 and `--tfx` detect whether the driver exists. No prior SerialBattery installation is needed. Use a maintenance window.

## Direct Daly data

**Check dependent flows and external charge control before deploying this revision.** It provides no calculated charge voltage or current limits. A successful communication test does not validate external control. Do not interpret unavailable values as permission to charge or discharge.

| D-Bus paths | Meaning |
| --- | --- |
| `/Soc`, `/Dc/0/Voltage`, `/Dc/0/Current` | Daly SoC in percent, voltage in V and smoothed current in A. The first valid sample after startup or an offline reset seeds the filter. Each subsequent valid sample contributes 10% and the previous filtered current contributes 90%. |
| `/Capacity`, `/InstalledCapacity`, `/History/ChargeCycles` | Remaining Ah from Daly 0x93, rated Ah from 0x50 or the configured fallback, and cycle count. |
| `/Dc/0/Power` | Voltage times smoothed current, rounded to 0.01 W. |
| `/ConsumedAmphours` | Negative absolute difference between rated and remaining Ah, rounded to 0.001 Ah. |
| `/Voltages/Diff` | Maximum minus minimum cell voltage reported by Daly 0x91, rounded to 0.001 V in the default format. |
| `/Voltages/CellN` | Individual voltage in the default format. This profile omits 0x97 and all balancer flags. The voltage difference alarm still comes from 0x98. |
| `/System/MinCellVoltage`, `/System/MaxCellVoltage` and corresponding cell IDs | The reported Daly range and IDs, independent of the individual cell frame. |
| `/Dc/0/Temperature` | Maximum temperature from Daly. Minimum and maximum values and sensor IDs are also available under `/System`. |
| `/System/MOSTemperature` | Optional MOSFET temperature in °C from Daly 0x94 for the GUI v2 General page. See the firmware caveat below. |
| `/Io/AllowToCharge`, `/Io/AllowToDischarge` | Reported FET flags, blocked if offline or in configuration error. These are not current limits. |
| `/Info/MaxChargeVoltage`, `/Info/MaxChargeCellVoltage`, `/Info/BatteryLowVoltage`, `/Info/MaxChargeCurrent`, `/Info/MaxDischargeCurrent` | Unavailable. No driver-generated DVCC setpoints. |
| `/Voltages/Sum` | Sum in V of the last complete, validated cell set from 0x95, rounded to 0.001 V. Formats 2 and 3 use `/Cell/Sum`. |
| `/CurrentAvg` | Arithmetic mean in A of valid signed 0x90 readings in the past 30 seconds, rounded to 0.01 A before publishing. |
| `/TimeToGo` and midpoint values | Unavailable. Treat invalid D-Bus values as missing. |

The driver no longer produces history estimates, time-to-SoC values or average poll duration. Identity, device names, the default one-second poll, serial diagnostics, alarm decoding and reconnection checks remain. The driver sends no telemetry uploads.

The explicit write interface retains `/Settings/ForceChargingOff`, `/Settings/ForceDischargingOff`, `/Settings/ResetSocTo` and `/Settings/ResetSocToApply`. Apply queues a hardware write. A legacy `SOC_CALCULATION = True` setting blocks Apply so a previously local operation cannot write to the BMS. Other retired calculation settings are ignored. No automatic reset occurs.

## GUI readings and alarms

Plugin 1.4 adapts General, Cell Voltages and Settings from [mr-manuel 99833373](https://github.com/mr-manuel/venus-os_dbus-serialbattery/blob/99833373ffcf442e61800805393c1118db093bdf/dbus-serialbattery/qml/plugin/v3.80_21.json) to Victron.GuiPlugins. The upstream private page type is unavailable on the target plugin API. General uses six overview columns and six temperature slots on wide screens. Unavailable sensors show a placeholder. Temperature values use °C. Support links depend on the client being able to open external URLs.

Cell Voltages shows up to 32 cells, four per row in landscape. The overview includes the mean and the captions show signed differences from it. Distinct minimum and maximum voltages use the theme's blue and red highlights. These colors indicate extremes, not balancing activity. Narrow windows wrap the values onto more lines. Settings shows the reported charge and discharge permissions above the two force-off controls. Selecting a target SoC still requires a separate confirmed Apply action.

General groups the live values. Like upstream, Voltage prefers the sum of the cells and falls back to pack voltage. Active alarms are listed together. Cell Voltages shows the sum, mean, extremes, spread and individual readings for the default /Voltages format. The pack voltage at `/Dc/0/Voltage` and the power calculation still use 0x90. The current average uses samples before smoothing and starts with the first valid sample. Failed reads add no samples. Each BMS has its own window. An offline reset clears the window and the cell sum. The cell sum and current average require no additional serial requests or settings.

The driver uses [Daly UART/485 protocol 0x98](https://www.electronicscomp.com/image/catalog/Daly-UART_485-Communications-Protocol-V1.21-1.pdf#page=6) for the following additional read-only paths. Byte and bit indices start at zero.

| Path | Source |
| --- | --- |
| `/Alarms/HighCellVoltage` | Byte 0 bits 0 and 1 |
| `/Alarms/LowCellVoltage` | Byte 0 bits 2 and 3 |
| `/Alarms/CellImbalance` | Byte 3 bits 0 and 1 |
| `/Alarms/HighInternalTemperature` | Byte 4 bits 0 or 1, charge or discharge MOS overtemperature |
| `/Alarms/BatteryTemperatureSensor` | Byte 5 bit 2, cell temperature sensor fault |
| `/Alarms/InternalFailure` | Byte 4 mask 0xFC, byte 5 mask 0xFB or byte 6 mask 0x03, covering MOS sensor and switch faults, BMS electronics, communications and measurement failures |

For two-level conditions, 1 means warning and 2 means alarm. Level 2 takes precedence. Active binary faults report 2. A valid clear bit pattern reports 0. A missing or malformed frame leaves the previous state intact until a valid update or offline reset. Pack voltage warnings and alarms use byte 0 bits 4–7 independently of cell voltage. Check downstream flows that previously relied on HighVoltage for cell warnings. BmsCable still tracks driver connectivity only.

### MOSFET temperature on the General page

The read-only path `/System/MOSTemperature` uses the last payload byte of 0x94 (byte 7, frame index 11) minus 40 °C. This follows an [independent protocol analysis](https://github.com/antonkostryukov/daly-bms-protocol). [Daly UART/485 v1.21](https://www.electronicscomp.com/image/catalog/Daly-UART_485-Communications-Protocol-V1.21-1.pdf#page=5) marks this field as reserved. A plausible reading alone cannot identify the sensor. Compare it with the MOS reading in the Daly app at several operating points on each firmware. Use this field for display only. The battery maximum on `/Dc/0/Temperature` still comes from 0x92 and the independent MOS overtemperature alarm from 0x98.

Discovery provides the first sample. Each BMS then gets at most one extra 0x94 request every five seconds, after regular readings and commands, when at least 350 ms remain in its poll interval. The optional request has a 150 ms response deadline and no retries. A timeout or checksum error increments the corresponding diagnostic counter without failing an otherwise successful poll. The default one-second schedule stays in place.

The value becomes unavailable on a missed or invalid refresh, a cell count mismatch, a MOS sensor fault or an offline reset. The driver treats raw zero as padding and rejects results above 125 °C as a plausibility filter. The next valid sample restores the reading. No GUI reinstall or configuration change is needed for the bundled General page.

## Rated capacity fallback

For each battery the driver reads the first four bytes of Daly 0x50 in mAh at discovery and converts them to Ah. It retries a missing or invalid reply once. If both reads fail, the driver logs a warning and uses the shared per-battery value from `/data/apps/dbus-serialbattery-tfx/config.ini`. This adds no queries to the one-second poll. The fallback never substitutes for remaining capacity. Derived values with missing inputs stay unavailable.

A new configuration includes the following setting. Edit the existing DEFAULT section to change it.

```ini
[DEFAULT]
BATTERY_CAPACITY = 280
```

The default of 280 Ah applies to each BMS independently. Confirm it matches the battery label before use. A valid BMS value always takes priority. Updates preserve config.ini and a missing key inherits 280 from config.default.ini. Acceptable values are greater than zero and at most 5000 Ah. An explicitly empty value disables the fallback. The fallback can supply capacity after a reliable identification. The driver never combines a missing production date with a configured capacity to invent a new battery identity.

### Identification at startup

Daly discovery retries the five-frame 0x57 battery code up to three times per probe. Missing, truncated, unordered or undecodable replies fail identification and the normal probe loop can retry. A complete blank code requires a valid 0x53 production date and measured 0x50 rated capacity. Devices without 0x57 support may therefore fail detection. Explicit port identification (USE_PORT_AS_UNIQUE_ID = True) remains supported. Do not switch identity modes to work around a transient error because this can change D-Bus assignments.

## Download and start the menu in the driver directory

The menu is /data/apps/dbus-serialbattery-tfx/install.sh. Use a root shell with Bash, /dev/fd, Python 3, dbus-python, svc, svstat, curl, tar and space for staging and a full backup on /data. Run these commands from outside the driver directory for a first installation or when upgrading an older menu.

```bash
(
    set -e
    app=/data/apps/dbus-serialbattery-tfx
    test ! -L "$app"
    mkdir -p "$app"
    file=$(mktemp "$app/.install.sh.XXXXXX")
    trap 'rm -f "$file"' EXIT
    curl -q -fsSL https://raw.githubusercontent.com/teefixx/venus-os_dbus-serialbattery/tfx-custom/dbus-serialbattery/install.sh -o "$file"
    bash -n "$file"
    grep -Fxq '# TFX menu handoff v1' "$file"
    if [ -e "$app/install.sh" ] || [ -L "$app/install.sh" ]; then
        # Leave the installed menu intact until the normal backup and update.
        exec 3< "$file"
        rm -f "$file"
        bash /dev/fd/3
    else
        chmod 755 "$file"
        mv "$file" "$app/install.sh"
        bash "$app/install.sh"
    fi
)
```

For subsequent updates use the installed menu directly.

```bash
bash /data/apps/dbus-serialbattery-tfx/install.sh
```

Select **7** and review the prompt before confirming with **y**. The menu downloads one tfx-custom archive via HTTPS and extracts its new installer to a private temporary file inside the driver directory. It checks the profile, handoff marker and Bash syntax. It opens that file and removes its temporary name before running it through /dev/fd/3, leaving the terminal available for confirmation. The driver and installer come from the same snapshot. Archive staging and dated backups stay under /data/apps. The installed menu is updated with the driver. The updater leaves old standalone menu files elsewhere alone. Failed downloads or invalid installers stop the operation. The downloaded code runs as root, so use a trusted branch.

Only menu 7 performs this handoff. Option 8 quits. Options 1–5 select other packages. Option 6 recognizes a local TFX archive. Non-TFX installation is blocked while the TFX directory exists. The noninteractive --tfx option uses the caller's installer logic so use a current script for that mode. USB installations continue to use their supplied files.

## Installation and backup locations

The active directory is `/data/apps/dbus-serialbattery-tfx`. Backups are separate directories under `/data/apps/`. The first backup of the day is named `dbus-serialbattery-tfx.YYYY-MM-DD` using the date on Venus OS. Additional backups use `.2`, `.3` and so on. Existing backups stay where they are. Keep the path printed by the installer.

Menu 7 treats a missing driver directory or a directory containing only a regular TFX handoff installer as a first installation. It preserves that initial menu in the dated backup under menu/install.sh and restores it on handled registration failure. Extra files, hidden files and links disqualify a menu-only directory. An existing driver still requires its active config.ini. An inactive `/data/apps/dbus-serialbattery` directory can stay in place. The TFX installer leaves this directory in place and copies only its config.ini on first installation.

The two drivers share serial service names. Old boot entries, conflicting discovery rules and unknown service scripts still block setup.

After uninstall, option 7 automatically replaces verified SerialBattery launchers left under `/service` for numbered ttyUSB, ttyACM, ttyAMA and ttyS ports. It accepts directories and Venus links to the same service name under `/var/volatile/services`. Both executable scripts must match the package, allowing the previous app path in the launcher. Each dated backup includes `services/<name>/run`, `log/run` and the observed state. Keep this backup until every expected port is online.

The installer stops running matches before replacing their launchers and preserves supervisor state files and service links. If registration fails it attempts to restore changed scripts and resume previously running services. After registration, serial-starter manages discovery. Check each online port before relying on battery data. Startup failure leaves the installation available for diagnosis.

### First install after uninstalling the previous driver

An old service template can reappear when overlay-fs mounts the service directory. If setup stopped after the overlay helper printed `done.`, run the saved menu and select option 7 again. Check for the final `TFX installed for serial discovery` message. This confirms registration only.

The installer accepts a leftover template only when the old app path is absent, the service and discovery checks pass, and the two regular executable scripts match the package exactly apart from the previous launcher path. Extra files, symlinks or modified scripts stop setup. The dated settings backup includes `service-template/run` and `service-template/log/run`. Only the launcher is replaced. On a handled failure the installer attempts to put the original launcher back. Shared overlay settings can remain active.

### Configuration selection

Menu 7 shows the selected file before confirmation. On first installation it copies the previous driver’s `/data/apps/dbus-serialbattery/config.ini` byte for byte into `/data/apps/dbus-serialbattery-tfx/config.ini` and saves a verified copy under `imported/config.ini` in the dated backup. The previous installation remains untouched. Existing boot, service and plugin conflict checks still apply.

If no previous file exists, first installation uses Daly defaults. The installer does not search for loose configuration files or select dated backups. Empty, linked, malformed or incompatible source files stop setup. Check the [DEFAULT] section and the validation message before retrying.

Updates retain the active TFX file in place, even when the previous installation has a different configuration. The installer verifies the active file against the staged and backed-up copies. Restore a missing active configuration before updating.

TFX USB releases use the same installer via `--tfx-local` with `/tmp/venus-data.tar.gz`. An explicitly supplied USB config.ini takes priority over the previous driver during first installation. An update retains the installed configuration.

## Clean Venus OS system

The installer downloads tfx-custom, stages the selected configuration and validates the driver. It requires the Venus OS serial-starter infrastructure and checks the upstream minimum version v2.90. This minimum alone does not establish compatibility with every firmware. If needed, the bundled overlay-fs helper is installed locally. Its startup configuration persists the service template overlay via /data/rcS.local. Existing boot and overlay settings are copied to the dated backup directory before setup. Shared overlay changes can remain if setup fails. Check the mount and saved settings before retrying.

**First installation starts discovery immediately.** Check external control and the intended current direction before confirming. The default multiplier is +1. Save personal settings outside the install directory before uninstalling. If necessary, keep the batteries disconnected until the active configuration is correct.

Once registration succeeds the installer calls `restart.sh --discover`. This restarts the shared serial-starter once to load its rules. Serial discovery can pause briefly. Existing USB controllers, GUI, FlashMQ and Node-RED are left alone. A stopped serial-starter or a failed restart produces an error and leaves the installed files intact. The script checks the supervisor PID and monitors D-Bus for about two minutes. Compare the printed online ports and device instances with the expected hardware. An unattached battery may never produce a service. If none is confirmed, the installer warns and retains the registration for later attachment. The standalone discovery command returns 3 in that case.

Existing supervised TFX services can remain down after reinstallation. First-install discovery checks the service and logger before recovering an idle, stopped driver. Updates and normal restarts leave driver startup to serial-starter. If discovery cannot recover a stopped service, check the supervisor and port logs before retrying. A stopped logger starts first. A multilog process writing to a deleted or replaced current file is restarted and checked against the live file. Inspect /var/log/dbus-serialbattery.ttyUSB*/current on Venus OS. Uninstallation waits for verified drivers and loggers to stop before optional log removal.

### Restart the driver after changing config.ini

```bash
bash /data/apps/dbus-serialbattery-tfx/restart.sh
```

This stops identified Daly services one at a time with svc -d and waits for serial-starter to probe and start each port. It checks the discovery rule and running supervisor first. It checks the launcher and D-Bus identity, then waits for a different owner, the same instance, valid voltage and state of charge, a clear cable alarm, three successful polls and no consecutive failures. If a restart fails, the remaining ports stay untouched. This command does not restart shared discovery. If no service exists, check the wiring, serial-starter logs and registered configuration first.

### GUI v2 pages on first installation

The pages require Victron.GuiPlugins 1.0 with PluginDevicePage. The installer firmware threshold below controls registration only. It does not guarantee that older GUI builds support this API. Open General and Cell Voltages on each battery after updating. Reload the browser first. Verify Settings without changing controls. The slider stages a target, and only confirming Apply requests a reset. Some row labels are English. Existing translated page titles remain available.

The generated default config.ini sets `GUI_INSTALL_CUSTOMIZATIONS = True`. On Venus OS v3.80~21 and later the installer registers the packaged plugin at `/data/apps/enabled/dbus_serialbattery/gui-v2/dbus_serialbattery.json`. Before registration it checks the Qt resource for each QML filename and requires exactly one matching page URL and title key per page for product ID 0xBA77. It compares the installed file with the bundled plugin before enabling serial discovery. A matching file is reused. A conflicting plugin or unexpected symbolic link stops setup. The only exception is a dangling `/data/apps/enabled/dbus_serialbattery` link pointing exactly to the missing `/data/apps/dbus-serialbattery`. Option 7 rechecks this target, records it in `gui-link-target` in the dated backup, detaches the link and creates a real plugin directory. A handled registration failure attempts to restore the previous link. Live or changed links are preserved. A failed serial registration removes only a newly published plugin. Older firmware gets serial support with a warning, without legacy GUI overlays.

The folder, filename, plugin name and Qt resource prefix all use dbus_serialbattery. GUI v2 rejects a hyphen in the plugin identifier. The driver directory and service names retain their hyphens. Translation keys retain underscores. A new plugin directory is staged with its contents before publication so a scan can see the complete plugin. Reload the web client after installation. Open the individual Daly entries with product ID 0xBA77 in the device list. After connection, check General, Cell Voltages and Settings on the battery page in the local GUI v2 and the web interface. The installer does not replace system QML or the web build, and does not restart the GUI. Registration and display are separate checks.

Existing legacy paths, stale registration files or incomplete installations require inspection. The installer will not treat them as a clean system.

## Existing installation

Updates require the service template and USB launchers to reference the TFX directory. An update requires at least one healthy serial Daly ttyUSB service with individual cell voltages on /Voltages/CellN. The installer checks each device instance and reported cell count, then restarts the detected services one at a time. During a single-device update the only service is temporarily unavailable.

The installer downloads the latest tfx-custom branch. It checks the staged driver with a private copy of config.ini, copies the existing contents directly into the dated backup directory and compares the backup before replacing files. Record the printed backup path. Retain enough space for each subsequent backup.

The in-place update covers battery.py, bms/daly.py, config.default.ini, dbus-serialbattery.py, dbushelper.py, utils.py, restart.sh and install.sh. Known stock disable, uninstall and GUI helper scripts can also be updated. Customized helpers stay in place. Previous backups are preserved. The update does not search for or delete obsolete files.

Run the saved menu and choose 7. The update preserves config.ini, Node-RED and the detection cache. It leaves absent and customized plugins alone. For stock plugins 1.1, 1.2 and 1.3 with the underscore identifier, the installer verifies both the enabled JSON and the embedded resource against the exact previous digest. After both service checks it backs up the enabled JSON as previous-gui.json and replaces it atomically. To restore this version use the same underscore path for the saved JSON and the corresponding embedded resource from the backup. A separate migration handles the older hyphenated plugin. Both the enabled dbus-serialbattery.json and bundled qml/plugin/v3.80_21.json must match the known previous SHA-256. A conflicting destination blocks migration. After service checks the installer publishes the compatible dbus_serialbattery registration and saves the previous enabled file as previous-gui.json in the dated backup. The previous embedded resource is also in the backup. For manual recovery of that version, restore the matching driver and embedded resource, remove only the newly installed stock registration and restore previous-gui.json at /data/apps/enabled/dbus-serialbattery/gui-v2/dbus-serialbattery.json. Reload the web interface and check both individual battery entries on both displays.

Each update restart waits up to 120 seconds for serial-starter to return a new D-Bus owner, the original /Serial and /DeviceInstance, valid measurements, clear cable alarm, at least three successful polls and no current failure. Check cell readings and diagnostic counters afterwards. Neither update nor rollback forces svc -u on the battery during the scan. If rediscovery fails, examine /var/log/serial-starter/current and the affected battery log. The files can be restored while the service is still unavailable.

## Recovery

On a handled update failure the installer restores replaced files and attempts to restart affected services in reverse order. If recovery is interrupted or a service remains offline, keep the verified backup, inspect the service logs and restore the replaced files from the printed backup directory. Preserve permissions and restart one affected service at a time, checking communication before continuing. Power loss or an unresponsive service can require manual recovery. The installer does not change Node-RED flows, but a service interruption can trigger existing automation.
