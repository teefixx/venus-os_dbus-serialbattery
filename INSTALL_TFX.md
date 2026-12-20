# In-place TFX update on Venus OS

Menu 7 and `--tfx` update an existing installation with two running serial Daly services, each reporting 16 cells. This path cannot bootstrap a deleted driver or repair an offline service. Restore the previous working installation first in those cases. Use a maintenance window. Each battery service will be temporarily unavailable.

## Run the current installer

An older local install.sh may still run enable.sh. Download the new script before the first update. Use a root shell with Bash, Python 3, dbus-python, svc, curl, tar and enough space for staging and a full backup on /data (minimum free space check 160 MiB).

```bash
installer=$(mktemp /tmp/install-tfx.XXXXXX) &&
curl -fsSL https://raw.githubusercontent.com/teefixx/venus-os_dbus-serialbattery/tfx-custom/dbus-serialbattery/install.sh -o "$installer" &&
bash "$installer"
```

Select **7** and confirm with **y**. Option 8 quits. Options 1–6 follow other installation paths and can replace TFX. The same in-place procedure runs without prompting with `bash "$installer" --tfx` after a successful download.

The installer downloads the latest tfx-custom branch. It checks the staged driver with a private copy of config.ini, copies the existing directory to /data/tfx-backup-*/dbus-serialbattery and compares the backup before replacing files. Record the printed backup path. Retain enough space for each subsequent backup.

Only changed files from the following list are replaced. The list includes the upstream JK module for source compatibility. Runtime detection remains serial Daly only.

- bms/daly.py and bms/jkbms_pb.py
- config.default.ini
- dbus-serialbattery.py, dbushelper.py, standalone_serialbattery.py and utils.py
- install.sh

The live config.ini, QML, GUI plugins, Node-RED and detection cache are left in place. No enable.sh, overlay setup or GUI installation runs. Review the list before merging upstream dependencies outside this set.

Each restart waits up to 120 seconds for a new D-Bus owner, the original device instance, valid measurements, clear cable alarm, at least three successful polls and no current failure. Check cell readings and diagnostic counters afterwards.

## Recovery

On a handled update failure the installer restores replaced files and attempts to restart affected services in reverse order. If recovery is interrupted or a service remains offline, keep the verified backup, inspect the service logs and restore only the listed files from the printed backup directory. Preserve permissions and restart one affected service at a time, checking communication before continuing. Power loss or an unresponsive service can require manual recovery. The installer does not change Node-RED flows, but a service interruption can trigger existing automation.
