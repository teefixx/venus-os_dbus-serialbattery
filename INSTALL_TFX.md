# TFX on Venus OS

Development branch `tfx-custom`. Review the revision before installing. Plan for battery service interruptions. Use a root shell on Venus OS with Bash, curl, tar and at least 160 MB free on /data. Legacy /data/etc installations require separate migration.

## Install or update

```bash
curl -fsSL https://raw.githubusercontent.com/teefixx/venus-os_dbus-serialbattery/tfx-custom/dbus-serialbattery/install.sh -o /tmp/install-tfx.sh &&
bash /tmp/install-tfx.sh
```

Select **7 – TFX** and confirm with **y**. Choice 8 quits. Options 1–6 install other packages and can overwrite the TFX changes. For an unattended installation use `bash /tmp/install-tfx.sh --tfx` after a successful download.

The installer fetches the latest TFX branch, checks the staged files, preserves config.ini, the local gui-v2 directory and detection cache, and moves the previous driver into a unique hidden backup directory. Record the printed backup path. The original enable.sh runs and follows your GUI settings. No D-Bus settings are intentionally cleared.

Check both battery services, cell readings and custom settings after activation. An exit code of zero cannot confirm hardware communication.

## Recovery

On an explicit enable.sh failure the installer attempts to restore and enable the previous driver. This does not undo every system change made by enable.sh. For manual recovery replace the placeholder with the printed backup directory, then run from a root shell during a maintenance window.

```bash
(
  set -e
  cd /data/apps
  previous=/data/apps/.tfx-backup.XXXXXX/dbus-serialbattery
  test -s "$previous/enable.sh"
  saved=$(mktemp -d /data/apps/.tfx-replaced.XXXXXX)
  mv dbus-serialbattery "$saved/"
  mv "$previous" dbus-serialbattery || { mv "$saved/dbus-serialbattery" .; exit 1; }
  bash dbus-serialbattery/enable.sh
)
```

Installer revision 666b420 was checked with bash -n and the published archive in an isolated filesystem. Menu selection, quit, cancellation, update, failed download, damaged archive, replacement protection and recovery on failed activation were tested with simulated service activation. Live Venus OS activation remains untested.
