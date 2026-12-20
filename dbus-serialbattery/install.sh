#!/bin/bash

# remove comment for easier troubleshooting
#set -x

# this file has also to work for older driver versions
# else it won't work to install an older version


# check if /data/apps path exists
if [ ! -d "/data/apps" ]; then
    mkdir -p /data/apps
fi

freeSpace=$(df -m /data/apps | awk 'NR==2 {print $4}')
function check_upstream_space {
    if [[ ! "$freeSpace" =~ ^[0-9]+$ ]] || (( freeSpace < 70 )); then
        echo "ERROR: At least 70 MB required on /data for the selected upstream package." >&2
        exit 1
    fi
}

function backup_config {
    # backup config.ini
    # driver >= v2.0.0
    if [ -f "/data/apps/dbus-serialbattery/config.ini" ]; then
        mv /data/apps/dbus-serialbattery/config.ini /data/apps/dbus-serialbattery_config.ini.backup
        echo "Config.ini backed up to /data/apps/dbus-serialbattery_config.ini.backup"
    # driver < v2.0.0
    elif [ -f "/data/etc/dbus-serialbattery/config.ini" ]; then
        mv /data/etc/dbus-serialbattery/config.ini /data/etc/dbus-serialbattery_config.ini.backup
        echo "Config.ini backed up to /data/etc/dbus-serialbattery_config.ini.backup"
    fi
}

function restore_config {
    # restore config.ini
    # installation of driver >= v2.0.0
    if [ -f "/data/apps/dbus-serialbattery_config.ini.backup" ]; then
        # restore to driver >= v2.0.0 (normal update)
        if [ -d "/data/apps/dbus-serialbattery" ]; then
            mv /data/apps/dbus-serialbattery_config.ini.backup /data/apps/dbus-serialbattery/config.ini
            echo "Config.ini restored to /data/apps/dbus-serialbattery/config.ini"
        # restore to driver < v2.0.0 (downgrade)
        elif [ -d "/data/etc/dbus-serialbattery" ]; then
            mv /data/apps/dbus-serialbattery_config.ini.backup /data/etc/dbus-serialbattery/config.ini
            echo "Config.ini restored to /data/etc/dbus-serialbattery/config.ini"
        fi
    # installation of driver < v2.0.0
    elif [ -f "/data/etc/dbus-serialbattery_config.ini.backup" ]; then
        # restore to driver >= v2.0.0 (upgrade)
        if [ -d "/data/apps/dbus-serialbattery" ]; then
            mv /data/etc/dbus-serialbattery_config.ini.backup /data/apps/dbus-serialbattery/config.ini
            echo "Config.ini restored to /data/apps/dbus-serialbattery/config.ini"
        # restore to driver < v2.0.0 (normal update)
        elif [ -d "/data/etc/dbus-serialbattery" ]; then
            mv /data/etc/dbus-serialbattery_config.ini.backup /data/etc/dbus-serialbattery/config.ini
            echo "Config.ini restored to /data/etc/dbus-serialbattery/config.ini"
        fi
    fi
}



echo
echo "*** Welcome to the dbus-serialbattery installer (mr-manuel + TFX by teefixx)! ***"
echo



# First install only. Register the packaged GUI v2 plugin without touching
# GUI v1, system QML, the web build or running GUI services.
tfx_stage_gui_v2() {
    python3 -B - "$1" "$2" <<'TFX_GUI'
import base64
import json
from pathlib import Path
import sys

source, staged = map(Path, sys.argv[1:])
raw = source.read_bytes()
plugin = json.loads(raw)
if plugin.get("name") != "dbus-serialbattery":
    raise SystemExit("Unexpected GUI v2 plugin name")
resource = base64.b64decode(plugin["resource"], validate=True)
if not resource.startswith(b"qres"):
    raise SystemExit("Invalid GUI v2 Qt resource")
urls = {entry.get("url") for entry in plugin["integrations"]
        if entry.get("type") == 2 and str(entry.get("productId")).lower() == "0xba77"}
for suffix in ("", "CellVoltages", "Settings", "TimeToSoc"):
    page = "PageBatteryDbusSerialbattery" + suffix + ".qml"
    if "qrc:/dbus-serialbattery/" + page not in urls or page.encode("utf-16-be") not in resource:
        raise SystemExit("Missing GUI v2 page: " + page)
staged.write_bytes(raw)
staged.chmod(0o644)
TFX_GUI
}

# The bundled overlay helper handles the serial template at early boot.

tfx_first_install() (
    set -e
    local source=$1 app=$2 work=$3
    local templates=/opt/victronenergy/service-templates
    local template="$templates/dbus-serialbattery"
    local conf=/data/conf/serial-starter.d/dbus-serialbattery.conf
    local overlay=/data/apps/overlay-fs
    local item
    for item in "$app" "$template" "$conf" /service/dbus-serialbattery.* /data/apps/dbus-serialbattery_config.ini.backup; do
        if [[ -e "$item" || -L "$item" ]]; then
            echo "Existing SerialBattery files or services found: $item. Check before installing." >&2
            exit 1
        fi
    done
    if [[ ! -d "$templates" || ! -s /opt/victronenergy/serial-starter/run-service.sh ]]; then
        echo "Venus OS serial-starter is required." >&2
        exit 1
    fi
    for item in functions.sh service/run service/log/run start-serialbattery.sh bms/daly.py battery.py dbushelper.py utils.py config.default.ini; do
        test -s "$source/$item" || { echo "Incomplete package: $item" >&2; exit 1; }
    done
    source "$source/functions.sh"
    local venus_version
    venus_version=$(versionStringToNumber "$(head -n 1 /opt/victronenergy/version)")
    if (( venus_version < $(versionStringToNumber v2.90) )); then
        echo "Venus OS v2.90 or later required." >&2
        exit 1
    fi
    local enabled=/data/apps/enabled
    local gui_dir="$enabled/dbus-serialbattery/gui-v2"
    local plugin="$gui_dir/dbus-serialbattery.json"
    local gui_mode=unsupported
    if (( venus_version >= $(versionStringToNumber "v3.80~21") )); then
        tfx_stage_gui_v2 "$source/qml/plugin/v3.80_21.json" "$work/plugin.json"
        for item in "$enabled" "$enabled/dbus-serialbattery" "$gui_dir" "$plugin"; do
            if [[ -L "$item" ]]; then
                echo "Check existing GUI v2 symbolic link: $item" >&2
                exit 1
            fi
        done
        gui_mode=install
        if [[ -e "$plugin" ]]; then
            if [[ ! -f "$plugin" ]] || ! cmp -s "$work/plugin.json" "$plugin"; then
                echo "Existing GUI v2 plugin differs. Preserving $plugin and stopping setup." >&2
                exit 1
            fi
            gui_mode=reuse
        fi
    else
        echo "GUI v2 plugin requires Venus OS v3.80~21 or later. Installing serial support only." >&2
    fi
    # Save pre-existing boot/overlay settings before invoking the shared helper.
    local saved
    saved=$(mktemp -d /data/tfx-setup-XXXXXX)
    echo "First installation settings backup: $saved"
    for item in /data/rcS.local "$overlay/overlay-fs.conf"; do
        if [[ -f "$item" ]]; then cp -p "$item" "$saved/"; fi
    done
    umask 022
    if [[ ! -e "$overlay" && ! -L "$overlay" ]]; then
        # Stage the packaged dependency locally, without rsync or a second download.
        local helper="$work/overlay-fs"
        cp -a "$source/ext/venus-os_overlay-fs/overlay-fs" "$helper"
        cp "$helper/overlay-fs.conf.sample" "$helper/overlay-fs.conf"
        chmod 755 "$helper" "$helper"/*.sh
        mv "$helper" "$overlay"
    fi
    test -f "$overlay/overlay-fs.conf"
    checkOverlay dbus-serialbattery "$templates"
    # The helper can return success even when the mount failed.
    if ! awk -v path="$templates/" '$3 == "overlay" && index(path, $2 "/") == 1 {ok=1} END {exit !ok}' /proc/mounts; then
        echo "Service template overlay unavailable. Check $overlay and $saved before retrying." >&2
        exit 1
    fi
    # An existing overlay can reveal a previous installation.
    [[ ! -e "$template" && ! -L "$template" ]] || exit 1
    mkdir -p "$(dirname "$conf")"
    chmod 755 "$source" "$source"/*.sh "$source"/*.py "$source/service" "$source/service/log" "$source/service/run" "$source/service/log/run"
    printf '%s\n' 'service   sbattery    dbus-serialbattery' \
        'alias     default     gps:vedirect:sbattery' \
        'alias     rs485       cgwacs:fzsonick:imt:modbus:sbattery' > "$work/serial.conf"
    # Publish the discovery entry last. Never remove pre-existing paths.
    local placed=0 created=0
    local -a made_dirs=()
    cleanup_first() {
        local dir
        if [[ "$gui_mode" == install && "$plugin" -ef "$work/plugin.json" ]]; then
            rm -f "$plugin"
        fi
        for dir in "${made_dirs[@]}"; do rmdir "$dir" 2>/dev/null || true; done
        if [[ $created == 1 ]]; then rm -f "$template/run" "$template/log/run"; rmdir "$template/log" "$template" 2>/dev/null || true; fi
        if [[ $placed == 1 ]]; then mv "$app" "$source"; fi
    }
    trap cleanup_first EXIT
    mv "$source" "$app"
    placed=1
    mkdir "$template"
    created=1
    mkdir "$template/log"
    cp -p "$app/service/run" "$template/run"
    cp -p "$app/service/log/run" "$template/log/run"
    test -x "$template/run" && test -x "$template/log/run" || exit 1
    if [[ "$gui_mode" == install ]]; then
        for item in "$enabled" "$enabled/dbus-serialbattery" "$gui_dir"; do
            if [[ ! -d "$item" ]]; then
                mkdir "$item"
                made_dirs=("$item" "${made_dirs[@]}")
            fi
        done
        # Publish complete JSON atomically on /data, without replacing a local plugin.
        python3 -B -c 'import os, sys; os.link(sys.argv[1], sys.argv[2])' "$work/plugin.json" "$plugin"
    fi
    if [[ "$gui_mode" != unsupported ]]; then
        cmp "$app/qml/plugin/v3.80_21.json" "$plugin"
    fi
    ln "$work/serial.conf" "$conf"
    trap - EXIT
    if [[ "$gui_mode" != unsupported ]]; then
        echo "GUI v2 plugin registered for General, Cell Voltages, Settings and Time to SoC."
    fi
    echo "TFX installed for serial discovery. No live battery check yet."
    echo "Review battery limits in config.ini before use. Connect the Daly adapter after setup."
    echo "If serial-starter has not loaded the entry, use the next scheduled Venus OS restart."
)

# Keep TFX out of the upstream download and destructive replacement paths.
install_tfx() (
    set -e
    umask 077
    local app=/data/apps/dbus-serialbattery
    local work source backup
    local url=https://codeload.github.com/teefixx/venus-os_dbus-serialbattery/tar.gz/refs/heads/tfx-custom
    local first=0
    if [[ -L "$app" || -e /data/etc/dbus-serialbattery || -e /opt/victronenergy/dbus-serialbattery ]]; then
        echo "Check legacy or linked installations first." >&2
        exit 1
    elif [[ ! -e "$app" ]]; then
        first=1
    elif [[ ! -f "$app/config.ini" ]]; then
        echo "Incomplete installation. Restore config.ini before updating." >&2
        exit 1
    fi
    if [[ ! "$freeSpace" =~ ^[0-9]+$ ]] || (( freeSpace < 16 )); then
        echo "TFX needs at least 16 MB free on /data plus space for a full backup." >&2
        exit 1
    fi
    command -v svc >/dev/null
    work=$(mktemp -d /data/apps/.tfx-install.XXXXXX)
    trap 'rm -rf "$work"' EXIT
    echo "Downloading teefixx/tfx-custom..."
    curl -fSL --retry 2 --connect-timeout 20 --max-time 180 "$url" -o "$work/tfx.tar.gz"
    tar -xzf "$work/tfx.tar.gz" -C "$work" venus-os_dbus-serialbattery-tfx-custom/dbus-serialbattery
    source="$work/venus-os_dbus-serialbattery-tfx-custom/dbus-serialbattery"
    for script in install enable disable restart uninstall custom-gui-install custom-gui-uninstall; do
        bash -n "$source/$script.sh"
    done
    test -s "$source/tfx-legacy.sha256"
    grep -q "^install_tfx()" "$source/install.sh"
    if (( first )); then
        printf '%s\n' '[DEFAULT]' 'BMS_TYPE = Daly' 'GUI_INSTALL_CUSTOMIZATIONS = True' > "$source/config.ini"
    else
        cp "$app/config.ini" "$source/config.ini"
    fi
    (cd "$source" && python3 -B -c 'import runpy
m = runpy.run_path("dbus-serialbattery.py")
if any(t != "Daly" for t in m["BMS_TYPE"]) or not m["validate_config_values"]():
    raise SystemExit("Invalid serial Daly configuration")')
    if (( first )); then
        rm "$source/tfx-legacy.sha256"
        tfx_first_install "$source" "$app" "$work"
        exit 0
    fi
    local current_size
    current_size=$(du -sk "$app" | awk 'NR==1 {print int($1/1024)+1}')
    if [[ ! "$current_size" =~ ^[0-9]+$ ]] || (( freeSpace < current_size + 16 )); then
        echo "Not enough space for the backup and update." >&2
        exit 1
    fi
    backup=$(mktemp -d "/data/tfx-backup-$(date +%Y%m%d-%H%M%S)-XXXXXX")
    cp -a "$app" "$backup/"
    diff -qr "$app" "$backup/dbus-serialbattery"
    echo "Verified backup: $backup/dbus-serialbattery"
    python3 -B - "$app" "$source" "$backup/dbus-serialbattery" <<'TFX_UPDATE'
import fcntl
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import dbus

app, source, backup = map(Path, sys.argv[1:])
lock = os.open(app, os.O_RDONLY)
fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
files = "bms/daly.py config.default.ini dbus-serialbattery.py dbushelper.py install.sh utils.py".split()
# The migration inventory comes from the previous TFX tree, not the live system.
# Unknown files, local changes, links, GUI files and configuration are never swept.
def digest(path):
    sha = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(131072), b""):
            sha.update(chunk)
    return sha.hexdigest()


helpers = set("enable.sh disable.sh restart.sh uninstall.sh custom-gui-install.sh custom-gui-uninstall.sh".split())
obsolete = set("standalone_README.md standalone_helper.py standalone_serialbattery.py standalone_serialbattery_test.py aiobmsble_scan_batteries.py utils_can.py utils_ble.py".split())
inventory = {}
for line in (source / "tfx-legacy.sha256").read_text().splitlines():
    expected, name = line.split("  ", 1)
    rel = Path(name)
    if (str(rel) != name or rel.is_absolute() or ".." in rel.parts or name in files or name in inventory
            or not (name in helpers or name in obsolete or name.startswith(("bms/", "ext/")))):
        raise ValueError("Invalid migration path: " + name)
    inventory[name] = expected

if not helpers.issubset(inventory):
    raise ValueError("Incomplete migration inventory")
pending = []
keep_web = False
for name, expected in inventory.items():
    live, saved, incoming = app / name, backup / name, source / name
    if not live.exists() and not live.is_symlink():
        continue
    regular = all(p.is_file() and p.resolve() == p for p in (live, saved))
    if name in helpers and regular and live.read_bytes() == incoming.read_bytes():
        continue
    if not regular or digest(live) != expected or digest(saved) != expected:
        print("Preserving non-standard file:", name)
        if name in ("enable.sh", "custom-gui-install.sh"):
            keep_web = True
        continue
    if name in helpers:
        files.append(name)
    elif not incoming.exists():
        pending.append(name)


def prune():
    count = size = 0
    parents = set()
    for name in pending:
        if keep_web and name.startswith("ext/venus-os_dbus-serialbattery_gui-v2/"):
            continue
        path = app / name
        try:
            if path.resolve() != path or not path.is_file() or digest(path) != inventory[name]:
                print("Preserving changed file:", name)
                continue
            length = path.stat().st_size
            path.unlink()
            count += 1
            size += length
            parent = path.parent
            while parent != app:
                parents.add(parent)
                parent = parent.parent
        except OSError as exc:
            print("Cleanup skipped:", name, exc)
    for parent in sorted(parents, key=lambda p: len(p.parts), reverse=True):
        try:
            parent.rmdir()  # Only empty directories left by this migration.
        except OSError:
            pass
    print("Removed %d obsolete files (%.2f MiB). Verified backup retained." % (count, size / 1048576))


for root in (app, source, backup):
    if (root / "bms").is_symlink():
        raise SystemExit("Unexpected bms symlink")
    for name in files:
        p = root / name
        if p.is_symlink() or not p.is_file() or not p.stat().st_size:
            raise SystemExit("Missing or unsafe file: " + str(p))
        if root == source and p.suffix == ".py":
            compile(p.read_bytes(), str(p), "exec")

bus = dbus.SystemBus()
services = sorted(Path("/service").glob("dbus-serialbattery.ttyUSB[0-9]*"))
if not services:
    raise SystemExit("No active USB Daly services. Check serial discovery before updating.")


def snapshot(service):
    name = "com.victronenergy.battery." + service.name.split(".")[-1]
    owner = bus.get_name_owner(name)
    data = dbus.Interface(bus.get_object(owner, "/"), "com.victronenergy.BusItem").GetItems(timeout=4)
    return owner, {str(k): v["Value"] for k, v in data.items()}


def healthy(values, instance):
    count = cell_counts[instance]
    return (values.get("/DeviceInstance") == instance and values.get("/Connected") == 1
            and values.get("/Alarms/BmsCable") == 0 and "Daly" in str(values.get("/ProductName"))
            and isinstance(values.get("/Soc"), (int, float)) and 0 <= values["/Soc"] <= 100
            and float(values["/Dc/0/Voltage"]) > 0
            and values.get("/System/NrOfCellsPerBattery") == count
            and all(float(values["/Voltages/Cell%d" % i]) > 0 for i in range(1, count + 1)))


instances = {}
cell_counts = {}
for service in services:
    _, values = snapshot(service)
    instance = int(values["/DeviceInstance"])
    cell_counts[instance] = int(values["/System/NrOfCellsPerBattery"])
    if cell_counts[instance] < 1 or not healthy(values, instance) or instance in instances.values():
        raise SystemExit("Check Daly service before updating: " + service.name)
    instances[service] = instance


def restart(service, diagnostics):
    try:
        old = bus.get_name_owner("com.victronenergy.battery." + service.name.split(".")[-1])
    except dbus.DBusException:
        old = None
    print("Restarting", service.name, flush=True)
    subprocess.run(["svc", "-t", str(service)], check=True, timeout=10)
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        time.sleep(2)
        try:
            owner, values = snapshot(service)
            if owner != old and healthy(values, instances[service]):
                if diagnostics and (values["/Diagnostics/SuccessfulPolls"] < 3 or values["/Diagnostics/ConsecutiveFailures"] != 0):
                    continue
                print("Online:", service.name, flush=True)
                return
        except (dbus.DBusException, KeyError, ValueError, TypeError):
            continue
    raise RuntimeError("No healthy replacement service: " + service.name)


def replace(root, name):
    dest = app / name
    with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as handle:
        temp = Path(handle.name)
    try:
        shutil.copyfile(root / name, temp)
        meta = (backup / name).stat()
        os.chown(temp, meta.st_uid, meta.st_gid)
        temp.chmod(meta.st_mode & 0o777)
        os.replace(temp, dest)
    finally:
        if temp.exists():
            temp.unlink()


def verify(root, names):
    for name in names:
        if (app / name).read_bytes() != (root / name).read_bytes():
            raise RuntimeError("File mismatch: " + name)


verify(backup, files + ["config.ini"])
verify(source, ["config.ini"])
changed = []
started = []
try:
    for name in files:
        if (app / name).read_bytes() != (source / name).read_bytes():
            changed.append(name)
            replace(source, name)
    verify(source, files + ["config.ini"])
    for service in services:
        for other in services:
            if other != service and not healthy(snapshot(other)[1], instances[other]):
                raise RuntimeError("Other Daly is offline")
        started.append(service)
        restart(service, True)
    for service in services:
        if not healthy(snapshot(service)[1], instances[service]):
            raise RuntimeError("Final health check failed")
    verify(source, files + ["config.ini"])
except BaseException:
    print("Restoring driver files from", backup, flush=True)
    for name in reversed(changed):
        replace(backup, name)
    verify(backup, files)
    for service in reversed(started):
        restart(service, False)
    raise
# No obsolete files are removed until all restarts and verification have passed.
prune()
TFX_UPDATE
    echo "Installed teefixx/tfx-custom. All detected Daly services online."
)

# check command line arguments
if [ -z "$1" ]; then

    # fetch version numbers for different versions
    echo -n "Fetch available version numbers..."

    # mr-manuel stable
    latest_release_mrmanuel_stable=$(curl -s https://api.github.com/repos/mr-manuel/venus-os_dbus-serialbattery/releases/latest | sed -nE 's/.*"tag_name": "([^"]+)".*/\1/p')

    # mr-manuel beta
    latest_release_mrmanuel_beta=$(curl -s https://api.github.com/repos/mr-manuel/venus-os_dbus-serialbattery/releases | sed -nE 's/.*"tag_name": "([^"]+(rc|beta))".*/\1/p' | head -n 1)

    # mr-manuel master branch
    latest_release_mrmanuel_nightly=$(curl -s https://raw.githubusercontent.com/mr-manuel/venus-os_dbus-serialbattery/master/dbus-serialbattery/utils.py | grep DRIVER_VERSION | awk -F'"' '{print "v" $2}')

    # done
    echo " done."



    # show current installed version
    # driver >= v2.0.0
    if [ -f "/data/apps/dbus-serialbattery/utils.py" ]; then
        current_version=$(grep DRIVER_VERSION /data/apps/dbus-serialbattery/utils.py | awk -F'"' '{print $2}')
        echo
        echo "** Currently installed version: v$current_version **"
    # driver < v2.0.0
    elif [ -f "/data/etc/dbus-serialbattery/utils.py" ]; then
        current_version=$(grep DRIVER_VERSION /data/etc/dbus-serialbattery/utils.py | awk -F'"' '{print $2}')
        echo
        echo "** Currently installed version: v$current_version **"
    fi



    echo
    PS3=$'\n1-5: upstream/URL, 6: local, 7: TFX, 8: quit. Select a number: '

    # create list of versions
    version_list=(
        "stable release \"$latest_release_mrmanuel_stable\" (stable, most up to date)"
        "beta build \"$latest_release_mrmanuel_beta\" (no errors after 72 h runtime, long time testing needed)"
        "nightly build \"$latest_release_mrmanuel_nightly\" (newest features and fixes, bugs possible)"
        "specific branch (specific feature testing)"
        "specific version"
        "local tar file"
        "TFX - teefixx/tfx-custom (automatic install or update)"
        "quit"
    )

    select version in "${version_list[@]}"
    do
        case $version in
            "stable release \"$latest_release_mrmanuel_stable\" (stable, most up to date)")
                break
                ;;
            "beta build \"$latest_release_mrmanuel_beta\" (no errors after 72 h runtime, long time testing needed)")
                break
                ;;
            "nightly build \"$latest_release_mrmanuel_nightly\" (newest features and fixes, bugs possible)")
                break
                ;;
            "specific branch (specific feature testing)")
                break
                ;;
            "specific version")
                break
                ;;
            "local tar file")
                break
                ;;
            "TFX - teefixx/tfx-custom (automatic install or update)")
                if [[ -e /data/apps/dbus-serialbattery ]]; then
                    echo "Back up, update and restart Daly services one at a time, then remove verified legacy files."
                else
                    echo "First install with serial discovery, service overlay and GUI v2 plugin on supported firmware. Check battery limits before connecting."
                fi
                read -r -p "Continue with TFX? [y/N] " answer || exit 1
                [[ "$answer" == [Yy] ]] || exit 0
                version=tfx
                break
                ;;
            "quit")
                exit 0
                ;;
            *)
                echo "> Invalid option: $REPLY. Please enter a number!"
                ;;
        esac
    done

    echo "> Selected: $version"
    echo ""

    if [ "$version" = "stable release \"$latest_release_mrmanuel_stable\" (stable, most up to date)" ]; then
        version="stable"
    elif [ "$version" = "beta build \"$latest_release_mrmanuel_beta\" (no errors after 72 h runtime, long time testing needed)" ]; then
        version="beta"
    elif [ "$version" = "nightly build \"$latest_release_mrmanuel_nightly\" (newest features and fixes, bugs possible)" ]; then
        version="nightly"
    elif [ "$version" = "specific branch (specific feature testing)" ]; then
        version="specific_branch"
    elif [ "$version" = "specific version" ]; then
        version="specific_version"
    elif [ "$version" = "local tar file" ]; then
        version="local"
    fi

elif [ "$1" = "--tfx" ]; then
    version=tfx

elif [ "$1" = "--stable" ]; then
    version="stable"

elif [ "$1" = "--beta" ]; then
    version="beta"

elif [ "$1" = "--nightly" ]; then
    version="nightly"

elif [ "$1" = "--local" ]; then
    version="local"

else
    echo
    echo "No valid command line argument given. Possible arguments are:"
    echo "  --tfx      Install teefixx/tfx-custom"
    echo "  --stable   Install the latest stable release from mr-manuel's repo"
    echo "  --beta     Install the latest beta release from mr-manuel's repo"
    echo "  --nightly  Install the latest nightly build from mr-manuel's repo"
    echo "  --local    Install a local tar file from \"/tmp/venus-data.tar.gz\""
    echo
    exit 1
fi



if [[ "$version" == tfx ]]; then
    install_tfx
    exit $?
fi
[[ -n "$version" ]] || exit 1
check_upstream_space
if [[ -f /data/apps/dbus-serialbattery/TFX_INSTALLED ]] || grep -qs "^install_tfx()" /data/apps/dbus-serialbattery/install.sh; then
    read -r -p "This replaces TFX with a non-TFX package. Type REPLACE to continue: " answer || exit 1
    [[ "$answer" == REPLACE ]] || exit 1
fi

## stable release (mr-manuel, most up to date)
if [ "$version" = "stable" ]; then
    # download stable release
    echo "Downloading stable release from mr-manuel's repo..."
    echo ""
    curl -s https://api.github.com/repos/mr-manuel/venus-os_dbus-serialbattery/releases/latest | sed -nE 's/.*"browser_download_url": "([^"]+)".*/\1/p' | wget -O /tmp/venus-data.tar.gz -i -
    # check if the download was successful
    if [ $? -ne 0 ]; then
        echo "ERROR: Error during downloading the TAR file. Please try again."
        exit 1
    fi
    echo ""
fi

## beta release (mr-manuel, most up to date)
if [ "$version" = "beta" ]; then
    # download beta release
    echo "Downloading beta release from mr-manuel's repo..."
    echo ""
    curl -s https://api.github.com/repos/mr-manuel/venus-os_dbus-serialbattery/releases/tags/$latest_release_mrmanuel_beta | sed -nE 's/.*"browser_download_url": "([^"]+)".*/\1/p' | wget -O /tmp/venus-data.tar.gz -i -
    # check if the download was successful
    if [ $? -ne 0 ]; then
        echo "ERROR: Error during downloading the TAR file. Please try again."
        exit 1
    fi
    echo ""
fi

## specific version
if [ "$version" = "specific_version" ]; then
    # read the url
    read -r -p "Enter the url of the \"venus-data.tar.gz\" you want to install: " tar_url
    echo ""
    echo "Downloading specific version from $tar_url..."
    echo ""
    wget -O /tmp/venus-data.tar.gz "$tar_url"
    if [ $? -ne 0 ]; then
        echo "ERROR: Error during downloading the TAR file. Please check, if the URL is correct."
        exit 1
    fi
    echo ""
fi

## local tar file
if [ "$version" = "local" ]; then
    echo "Make sure the file is available at \"/tmp/venus-data.tar.gz\"."
    echo
fi


# backup config.ini
backup_config


## extract the tar file
if [ "$version" = "stable" ] || [ "$version" = "beta" ] || [ "$version" = "specific_version" ] || [ "$version" = "local" ]; then

    # check if the tar file exists
    if [ ! -f "/tmp/venus-data.tar.gz" ]; then
        echo "ERROR: There is no file in \"/tmp/venus-data.tar.gz\""
        # restore config.ini
        restore_config
        exit 1
    fi

    # extract archive
    # driver >= v2.0.0
    if tar -tf /tmp/venus-data.tar.gz | grep -q '^dbus-serialbattery/'; then
        tar -zxf /tmp/venus-data.tar.gz -C /tmp --wildcards 'dbus-serialbattery/*'
    # driver < v2.0.0
    elif tar -tf /tmp/venus-data.tar.gz | grep -q '^etc/'; then
        tar -zxf /tmp/venus-data.tar.gz -C /tmp --wildcards 'etc/*'
    else
        echo "ERROR: TAR file does not contain expected data. Check the file and try again."
        # restore config.ini
        restore_config
        exit 1
    fi

    # check if the extraction was successful
    if [ $? -ne 0 ]; then
        echo "ERROR: Error during extracting the TAR file. Check the file and try again."
        # restore config.ini
        restore_config
        exit 1
    fi

    # remove old driver
    # driver >= v2.0.0
    if [ -d "/data/apps/dbus-serialbattery" ]; then
        rm -rf /data/apps/dbus-serialbattery
    fi
    # driver < v2.0.0
    if [ -d "/data/etc/dbus-serialbattery" ]; then
        rm -rf /data/etc/dbus-serialbattery
    fi

    # move driver to the correct location
    # driver >= v2.0.0
    if [ -d "/tmp/dbus-serialbattery" ]; then
        mv /tmp/dbus-serialbattery /data/apps/dbus-serialbattery
    # driver < v2.0.0
    elif [ -d "/tmp/etc/dbus-serialbattery" ]; then
        mv /tmp/etc/dbus-serialbattery /data/etc/dbus-serialbattery
        rmdir /tmp/etc
    else
        echo "ERROR: Something went wrong during moving the files from the temporary TAR location to the final location. Please try again."
        exit 1
    fi

    # cleanup
    rm /tmp/venus-data.tar.gz
    if [ -d "/tmp/etc" ]; then
        rm -rf /tmp/etc
    fi

fi



## nightly builds
if [ "$version" = "nightly" ] || [ "$version" = "specific_branch" ]; then

    # ask which branch to install
    if [ "$version" = "specific_branch" ]; then

        # fetch branches from Github
        branches=$(curl -s https://api.github.com/repos/mr-manuel/venus-os_dbus-serialbattery/branches | sed -nE 's/.*"name": "([^"]+)".*/\1/p')

        # create a select menu
        echo
        PS3=$'\nSelect the branch you want to install and enter the corresponding number: '

        select branch in $branches
        do
            if [[ -z "$branch" ]]; then
                echo "> Invalid selection. Please try again."
            else
                break
            fi
        done

        echo "> Selected branch: $branch"

    else

        branch="master"

    fi

    # download driver
    echo "Downloading branch \"$branch\" from mr-manuel's repo..."
    echo ""
    wget -O /tmp/$branch.zip https://github.com/mr-manuel/venus-os_dbus-serialbattery/archive/refs/heads/$branch.zip
    # check if the download was successful
    if [ $? -ne 0 ]; then
        echo "ERROR: Error during downloading the ZIP file. Please try again."
        # restore config.ini
        restore_config
        exit 1
    fi
    echo ""

    # extract archive
    # driver >= v2.0.0
    if unzip -l /tmp/$branch.zip | awk '{print $4}' | grep -q "^venus-os_dbus-serialbattery-${branch}/dbus-serialbattery/"; then
        unzip -q /tmp/$branch.zip "venus-os_dbus-serialbattery-${branch}/dbus-serialbattery/*" -d /tmp
    # driver < v2.0.0
    elif unzip -l /tmp/$branch.zip | awk '{print $4}' | grep -q "^venus-os_dbus-serialbattery-${branch}/etc/dbus-serialbattery/"; then
        unzip -q /tmp/$branch.zip "venus-os_dbus-serialbattery-${branch}/etc/dbus-serialbattery/*" -d /tmp
    else
        echo "ERROR: ZIP file does not contain expected data. Check the file and try again."
        # restore config.ini
        restore_config
        exit 1
    fi

    # check if the extraction was successful
    if [ $? -ne 0 ]; then
        echo "ERROR: Error during extracting the ZIP file. Check the file and try again."
        # restore config.ini
        restore_config
        exit 1
    fi

    # remove old driver
    # driver >= v2.0.0
    if [ -d "/data/apps/dbus-serialbattery" ]; then
        rm -rf /data/apps/dbus-serialbattery
    fi
    # driver < v2.0.0
    if [ -d "/data/etc/dbus-serialbattery" ]; then
        rm -rf /data/etc/dbus-serialbattery
    fi

    # move driver to the correct location
    # driver >= v2.0.0
    if [ -d "/tmp/venus-os_dbus-serialbattery-$branch/dbus-serialbattery" ]; then
        mv /tmp/venus-os_dbus-serialbattery-$branch/dbus-serialbattery /data/apps
    # driver < v2.0.0
    elif [ -d "/tmp/venus-os_dbus-serialbattery-$branch/etc/dbus-serialbattery" ]; then
        mv /tmp/venus-os_dbus-serialbattery-$branch/etc/dbus-serialbattery /data/etc
    else
        echo "ERROR: Something went wrong during moving the files from the temporary ZIP location to the final location. Please try again."
        exit 1
    fi

    # cleanup
    rm /tmp/$branch.zip
    rm -rf /tmp/venus-os_dbus-serialbattery-$branch

fi


# fix permissions, owner and group
if [ -d "/data/apps/dbus-serialbattery" ]; then
    chmod +x /data/apps/dbus-serialbattery/*.sh
    chmod +x /data/apps/dbus-serialbattery/*.py
    chmod +x /data/apps/dbus-serialbattery/service/run
    chmod +x /data/apps/dbus-serialbattery/service/log/run

    chown -R root:root /data/apps/dbus-serialbattery
elif [ -d "/data/etc/dbus-serialbattery" ]; then
    chmod +x /data/etc/dbus-serialbattery/*.sh
    chmod +x /data/etc/dbus-serialbattery/*.py
    chmod +x /data/etc/dbus-serialbattery/service/run
    chmod +x /data/etc/dbus-serialbattery/service/log/run

    chown -R root:root /data/etc/dbus-serialbattery
fi



# restore config.ini
restore_config


# check if installed version is >= v2.0.0
if [ -d "/data/apps/dbus-serialbattery" ]; then
    # install overlay-fs if not already installed
    if [ ! -d "/data/apps/overlay-fs" ]; then
        if [ -d "/data/apps/dbus-serialbattery/ext/venus-os_overlay-fs" ]; then
            echo
            echo "Install overlay-fs app..."
            bash /data/apps/dbus-serialbattery/ext/venus-os_overlay-fs/install.sh --copy
        else
            echo "ERROR: overlay-fs app not found. Please install it manually."
        fi
    else
        echo
    fi
fi



# run install script >= v2.0.0
if [ -f "/data/apps/dbus-serialbattery/enable.sh" ]; then
    bash /data/apps/dbus-serialbattery/enable.sh
# run install script >= v1.0.0 and < v2.0.0
elif [ -f "/data/etc/dbus-serialbattery/reinstall-local.sh" ]; then
    bash /data/etc/dbus-serialbattery/reinstall-local.sh
# run install script < v1.0.0
elif [ -f "/data/etc/dbus-serialbattery/reinstalllocal.sh" ]; then
    bash /data/etc/dbus-serialbattery/reinstalllocal.sh
fi
