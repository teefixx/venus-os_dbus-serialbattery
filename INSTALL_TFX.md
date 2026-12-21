# TFX serial Daly installation and updates

Menu 7 and `--tfx` detect whether the driver exists. No prior SerialBattery installation is needed. Use a maintenance window.

## Run the current installer

**Download the current installer before running menu 7.** Older local copies use the former installation path. Run a fresh download from outside the driver directory. Use a root shell with Bash, Python 3, dbus-python, svc, curl, tar and enough space for staging and a full backup on /data (allow 16 MiB plus the size of the installed driver for option 7).

```bash
installer=$(mktemp /tmp/install-tfx.XXXXXX) &&
curl -fsSL https://raw.githubusercontent.com/teefixx/venus-os_dbus-serialbattery/tfx-custom/dbus-serialbattery/install.sh -o "$installer" &&
bash "$installer"
```

Select **7** and confirm with **y**. Option 8 quits. Options 1–5 select other packages. Option 6 recognizes a TFX local archive. Non-TFX installation is blocked while the new TFX directory exists. The same automatic procedure runs without prompting with `bash "$installer" --tfx` after a successful download.

## Installation and backup locations

The active directory is `/data/apps/dbus-serialbattery-tfx`. Backups are separate directories under `/data/apps/`. The first backup of the day is named `dbus-serialbattery-tfx.YYYY-MM-DD` using the date on Venus OS. Additional backups use `.2`, `.3` and so on. Existing backups stay where they are. Keep the path printed by the installer.

On the first update from `/data/apps/dbus-serialbattery`, menu 7 recognizes a previous TFX installer, verifies a full backup and renames the existing directory. No second driver is installed. The installer adjusts the path in local helpers, service launchers, the persistent template and the boot entry in `/data/rc.local` if present. It saves the external files it changes under `.tfx-paths/` inside that day's backup. Service names, D-Bus identities and the enabled GUI plugin path remain unchanged. If both application paths exist, either is a symbolic link or the previous driver is unrecognized, setup stops for inspection.

TFX USB releases use the same installer via `--tfx-local` with `/tmp/venus-data.tar.gz`. A USB config.ini can supply the initial configuration. An update retains the installed configuration.

## Clean Venus OS system

The installer downloads tfx-custom, creates a minimal config.ini for serial Daly and validates the driver. It requires the Venus OS serial-starter infrastructure and checks the upstream minimum version v2.90. This minimum alone does not establish compatibility with every firmware. If needed, the bundled overlay-fs helper is installed locally. Its startup configuration persists the service template overlay via /data/rcS.local. Existing boot and overlay settings are copied to the dated backup directory before setup. Shared overlay changes can remain if setup fails. Check the mount and saved settings before retrying.

The installer registers the service template and the serial-starter discovery rule. It does not require connected batteries, restart the shared serial-starter or reboot the system. Review the battery-specific limits in config.default.ini and put appropriate overrides in config.ini before connecting a battery. No private settings are copied from another system. Node-RED is left alone. If serial-starter has not loaded the rule, use the next planned restart. Confirm actual communication using the D-Bus readings and /Diagnostics/SuccessfulPolls. Successful registration alone cannot confirm communication.

### GUI v2 pages on first installation

A new config.ini sets `GUI_INSTALL_CUSTOMIZATIONS = True`. On Venus OS v3.80~21 and later the installer registers the packaged plugin at `/data/apps/enabled/dbus-serialbattery/gui-v2/dbus-serialbattery.json`. It verifies the Qt resource and the four battery integrations for product ID 0xBA77 before publishing the file. A matching file is reused. A conflicting plugin or symbolic link stops setup without overwriting it. A failed serial registration removes only a newly published plugin. Older firmware gets serial support with a warning, without legacy GUI overlays.

After connection, check General, Cell Voltages, Settings and Time to SoC on the battery page in the local GUI v2 and the web interface. The installer does not replace system QML or the web build, and does not restart the GUI. Registration and display are separate checks.

Existing legacy paths, stale registration files or incomplete installations require inspection. The installer will not treat them as a clean system.

## Existing installation

An update requires at least one healthy serial Daly ttyUSB service with individual cell voltages on /Voltages/CellN. The installer checks each device instance and reported cell count, then restarts the detected services one at a time. During a single-device update the only service is temporarily unavailable.

The installer downloads the latest tfx-custom branch. It checks the staged driver with a private copy of config.ini, copies the existing contents directly into the dated backup directory and compares the backup before replacing files. Record the printed backup path. Retain enough space for each subsequent backup.

The in-place update covers bms/daly.py, config.default.ini, dbus-serialbattery.py, dbushelper.py, utils.py and install.sh. After the initial path change, local scripts stay in place. Previous backups are preserved. The update does not search for or delete obsolete files.

Updates never register, repair, replace or remove the plugin, even if it is absent or disabled. The live config.ini, QML, GUI plugins, Node-RED and detection cache are left in place. No enable.sh, overlay setup or GUI installation runs. Review the list before merging upstream dependencies outside this set.

Each restart waits up to 120 seconds for a new D-Bus owner, the original device instance, valid measurements, clear cable alarm, at least three successful polls and no current failure. Check cell readings and diagnostic counters afterwards.

## Recovery

On a handled update failure the installer restores replaced files, reverts any directory move and external path edits, and attempts to restart affected services in reverse order. If recovery is interrupted or a service remains offline, keep the verified backup, inspect the service logs and restore the replaced files from the printed backup directory. Preserve permissions and restart one affected service at a time, checking communication before continuing. Power loss or an unresponsive service can require manual recovery. The installer does not change Node-RED flows, but a service interruption can trigger existing automation.


For manual recovery after an interrupted directory move, check which directory is active before starting any service. Restore the saved driver contents at their original location, keeping the backup intact. Exclude the hidden `.tfx-paths` folder from the driver. Its `dbus-serialbattery.run` is the saved template for `/opt/victronenergy/service-templates/dbus-serialbattery/run`. Each `dbus-serialbattery.ttyUSBn.run` belongs to the matching `/service/dbus-serialbattery.ttyUSBn/run`. Compare the saved rc.local with /data/rc.local and restore only the driver references, preserving unrelated changes.
