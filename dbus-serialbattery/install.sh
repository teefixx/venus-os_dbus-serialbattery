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



if [[ "${1:-}" != --tfx-menu-archive ]]; then
    echo
    echo "*** Welcome to the dbus-serialbattery installer (mr-manuel + TFX by teefixx)! ***"
    echo
fi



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
if plugin.get("name") != "dbus_serialbattery":
    raise SystemExit("Unexpected GUI v2 plugin name")
resource = base64.b64decode(plugin["resource"], validate=True)
if not resource.startswith(b"qres") or "dbus_serialbattery".encode("utf-16-be") not in resource:
    raise SystemExit("Invalid GUI v2 Qt resource")
pages = {"": "general", "CellVoltages": "cell_voltages", "Settings": "settings"}
entries = [entry for entry in plugin["integrations"]
           if entry.get("type") == 2 and str(entry.get("productId")).lower() == "0xba77"]
if len(plugin["integrations"]) != len(pages):
    raise SystemExit("Missing or invalid GUI v2 page registration count")
for suffix, title in pages.items():
    page = "PageBatteryDbusSerialbattery" + suffix + ".qml"
    titles = [entry.get("title") for entry in entries if entry.get("url") == "qrc:/dbus_serialbattery/" + page]
    if titles != ["dbus_serialbattery_" + title + "_title"] or page.encode("utf-16-be") not in resource:
        raise SystemExit("Missing or invalid GUI v2 page registration: " + page)
staged.write_bytes(raw)
staged.chmod(0o644)
TFX_GUI
}

readonly TFX_APP=/data/apps/dbus-serialbattery-tfx TFX_PROFILE=daly-rs485

# A first download may already occupy the final path. Reject links, partial
# installations and unexpected entries (including hidden files).
tfx_menu_only() (
    local dir=$1
    [[ -d "$dir" && ! -L "$dir" && -f "$dir/install.sh" && ! -L "$dir/install.sh" ]] || return 1
    shopt -s dotglob nullglob
    local -a entries=("$dir"/*)
    [[ ${#entries[@]} == 1 ]] &&
        grep -Fxq "readonly TFX_APP=$TFX_APP TFX_PROFILE=$TFX_PROFILE" "$dir/install.sh" &&
        grep -Fxq '# TFX menu handoff v1' "$dir/install.sh"
)

# Updates always retain the active configuration. Never guess from dated backups.
tfx_config_source() {
    local old=/data/apps/dbus-serialbattery
    if [[ -e "$TFX_APP" || -L "$TFX_APP" ]] && ! tfx_menu_only "$TFX_APP"; then
        echo "$TFX_APP/config.ini"
    elif [[ -n "${1:-}" ]]; then
        printf '%s\n' "$1"
    elif [[ -e "$old/config.ini" || -L "$old/config.ini" || -L "$old" ]]; then
        echo "$old/config.ini"
    fi
}

# Reserve a private, dated sibling without reusing a previous backup.
tfx_backup_dir() {
    local base path n=1
    base="$TFX_APP.$(date +%Y-%m-%d)" || return 1
    path=$base
    while ! mkdir -m 700 "$path" 2>/dev/null; do
        if [[ ! -e "$path" && ! -L "$path" ]]; then
            echo "Cannot create backup directory $path" >&2
            return 1
        fi
        n=$((n + 1))
        path="$base.$n"
    done
    echo "$path"
}

# A deinstallation can leave the old launcher in the persistent overlay.
# Accept only the packaged pair with exactly the old application path.
tfx_check_orphan_template() {
    python3 -B - "$1" "$2" "$TFX_APP" <<'TFX_TEMPLATE'
import os
from pathlib import Path
import sys

template, service, app = map(Path, sys.argv[1:])
old = Path("/data/apps/dbus-serialbattery")
launcher = (service / "run").read_bytes()
target = bytes(app / "start-serialbattery.sh")
expected = launcher.replace(target, bytes(old / "start-serialbattery.sh"))


def matches(directory, names):
    return not directory.is_symlink() and directory.is_dir() and {p.name for p in directory.iterdir()} == names


def script(path, content):
    return not path.is_symlink() and path.is_file() and os.access(path, os.X_OK) and path.read_bytes() == content


if (old.exists() or old.is_symlink() or launcher.count(target) != 1
        or not matches(template, {"run", "log"}) or not matches(template / "log", {"run"})
        or not (script(template / "run", expected) or script(template / "run", launcher))
        or not script(template / "log/run", (service / "log/run").read_bytes())):
    raise SystemExit(f"Conflicting SerialBattery service template at {template}. Preserving existing files.")
TFX_TEMPLATE
}

# Stage on the target filesystem so replacement and rollback are atomic.
tfx_replace_launcher() (
    set -e
    local tmp
    tmp=$(mktemp "$1/.tfx-run.XXXXXX") || exit 1
    trap 'rm -f "$tmp"' EXIT
    cp -p "$2" "$tmp" && cmp "$2" "$tmp" && mv -f "$tmp" "$1/run"
)

# Keep supervise sockets, FIFOs and Venus service links intact.
tfx_runtime_inventory() {
    python3 -B - "$1" "$TFX_APP" <<'TFX_RUNTIME'
import hashlib
import os
from pathlib import Path
import re
import sys

service, app = map(Path, sys.argv[1:])
old = Path("/data/apps/dbus-serialbattery")
launcher = (service / "run").read_bytes()
target = bytes(app / "start-serialbattery.sh")
legacy = launcher.replace(target, bytes(old / "start-serialbattery.sh"))
logger = (service / "log/run").read_bytes()
volatile = Path("/var/volatile/services")
for entry in sorted(Path("/service").glob("dbus-serialbattery.*")):
    folder = entry.resolve()
    run = folder / "run"
    log = folder / "log/run"
    if (not re.fullmatch(r"dbus-serialbattery[.]tty(?:USB|ACM|AMA|S)[0-9]+", entry.name)
            or (entry.is_symlink() and folder != volatile.resolve() / entry.name)
            or old.exists() or old.is_symlink() or launcher.count(target) != 1
            or log.parent.is_symlink()
            or any(f.is_symlink() or not f.is_file() or not os.access(f, os.X_OK) for f in (run, log))
            or run.read_bytes() not in (launcher, legacy) or log.read_bytes() != logger):
        raise SystemExit(f"Unrecognized SerialBattery service at {entry}. Preserving files.")
    print(folder, folder.stat().st_ino, hashlib.sha256(run.read_bytes()).hexdigest(), sep="\t")
TFX_RUNTIME
}

tfx_service_state() {
    local status
    status=$(svstat "$1") || return 1
    case "${status#*: }" in
        up\ *) echo up ;;
        down\ *) echo down ;;
        *) echo "Unknown service status: $status" >&2; return 1 ;;
    esac
}

# The bundled overlay helper handles the serial template at early boot.

tfx_first_install() (
    set -e
    local source=$1 app=$2 work=$3 cfg=$4
    local templates=/opt/victronenergy/service-templates
    local template="$templates/dbus-serialbattery"
    local conf=/data/conf/serial-starter.d/dbus-serialbattery.conf
    local overlay=/data/apps/overlay-fs
    local item
    for item in "$app" "$conf"; do
        if [[ "$item" == "$app" ]] && tfx_menu_only "$app"; then continue; fi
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
    local gui_dir="$enabled/dbus_serialbattery/gui-v2"
    local plugin="$gui_dir/dbus_serialbattery.json"
    local gui_mode=unsupported
    local gui_entry="$enabled/dbus_serialbattery" old_gui=/data/apps/dbus-serialbattery
    local stale_gui=0 detached_gui=0
    if (( venus_version >= $(versionStringToNumber "v3.80~21") )); then
        if [[ -e "$enabled/dbus-serialbattery/gui-v2/dbus-serialbattery.json" ]]; then
            echo "Previous GUI plugin is still enabled. Remove it with its own uninstaller first." >&2
            exit 1
        fi
        tfx_stage_gui_v2 "$source/qml/plugin/v3.80_21.json" "$work/plugin.json"
        for item in "$enabled" "$gui_entry" "$enabled/dbus-serialbattery" "$gui_dir" "$plugin"; do
            if [[ "$item" == "$gui_entry" && -L "$item" && ! -e "$old_gui" && ! -L "$old_gui" ]] &&
                [[ "$(readlink "$item")" == "$old_gui" ]]; then
                stale_gui=1
                continue
            fi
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
    if [[ -e "$template" || -L "$template" ]]; then
        tfx_check_orphan_template "$template" "$source/service"
    fi
    tfx_runtime_inventory "$source/service" > "$work/runtime"
    # Save pre-existing boot/overlay settings before invoking the shared helper.
    local saved
    saved=$(tfx_backup_dir)
    echo "First installation settings backup: $saved"
    if [[ -n "$cfg" ]]; then
        mkdir "$saved/imported"
        cp -p "$source/config.ini" "$saved/imported/config.ini"
        cmp -s "$cfg" "$saved/imported/config.ini" || exit 1
    fi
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
    # Mounting the overlay can reveal a launcher invisible during preflight.
    local orphan=0 replaced=0
    if [[ -e "$template" || -L "$template" ]]; then
        tfx_check_orphan_template "$template" "$source/service"
        cp -a "$template" "$saved/service-template"
        tfx_check_orphan_template "$saved/service-template" "$source/service"
        echo "Verified and backed up orphaned SerialBattery template in $saved/service-template"
        orphan=1
    fi
    for item in "$app" "$conf"; do
        if [[ "$item" == "$app" ]] && tfx_menu_only "$app"; then continue; fi
        if [[ -e "$item" || -L "$item" ]]; then
            echo "SerialBattery registration appeared during setup: $item. Stopping." >&2
            exit 1
        fi
    done
    local dir inode digest state n
    local -a existing=() running=() changed=()
    tfx_runtime_inventory "$source/service" > "$work/recheck"
    cmp "$work/runtime" "$work/recheck"
    while IFS=$'\t' read -r dir inode digest; do
        item="$saved/services/${dir##*/}"
        mkdir -p "$item/log"
        cp -p "$dir/run" "$item/run"
        cp -p "$dir/log/run" "$item/log/run"
        cmp "$item/run" "$dir/run"
        cmp "$item/log/run" "$dir/log/run"
        state=$(tfx_service_state "$dir")
        echo "$state" > "$item/state"
        existing+=("$dir")
    done < "$work/runtime"
    mkdir -p "$(dirname "$conf")"
    chmod 755 "$source" "$source"/*.sh "$source"/*.py "$source/service" "$source/service/log" "$source/service/run" "$source/service/log/run"
    printf '%s\n' 'service   sbattery    dbus-serialbattery' \
        'alias     default     gps:vedirect:sbattery' \
        'alias     rs485       cgwacs:fzsonick:imt:modbus:sbattery' > "$work/serial.conf"
    # Publish the discovery entry last. Never remove pre-existing paths.
    local placed=0 created=0 menu_saved=0
    local -a made_dirs=()
    cleanup_first() {
        local dir
        for dir in "${changed[@]}"; do
            if [[ -L "$dir" || -L "$dir/run" ]] || ! cmp -s "$app/service/run" "$dir/run" ||
                ! tfx_replace_launcher "$dir" "$saved/services/${dir##*/}/run"; then
                echo "Check $dir/run against backup in $saved/services." >&2
            fi
        done
        for dir in "${running[@]}"; do
            cmp -s "$dir/run" "$saved/services/${dir##*/}/run" && svc -u "$dir" || echo "Check $dir manually." >&2
        done
        if [[ "$gui_mode" == install && "$plugin" -ef "$work/plugin.json" ]]; then
            rm -f "$plugin"
        fi
        for dir in "${made_dirs[@]}"; do rmdir "$dir" 2>/dev/null || true; done
        if (( detached_gui )); then
            python3 -B -c 'import os, sys; os.symlink(sys.argv[1], sys.argv[2])' "$old_gui" "$gui_entry" ||
                echo "Check $gui_entry manually. Original target saved in $saved/gui-link-target." >&2
        fi
        if (( replaced )); then
            if ! cmp -s "$app/service/run" "$template/run" || ! tfx_replace_launcher "$template" "$saved/service-template/run"; then
                echo "Check $template/run manually. Original saved in $saved/service-template." >&2
            fi
        fi
        if [[ $created == 1 ]]; then rm -f "$template/run" "$template/log/run"; rmdir "$template/log" "$template" 2>/dev/null || true; fi
        if [[ $placed == 1 ]]; then mv "$app" "$source"; fi
        if (( menu_saved )) && [[ ! -e "$app" && ! -L "$app" ]]; then
            mv "$saved/menu" "$app"
        fi
    }
    trap cleanup_first EXIT
    if [[ -n "$cfg" ]] && ! cmp -s "$cfg" "$source/config.ini"; then
        echo "Configuration changed during setup. Retry installation." >&2
        exit 1
    fi
    if [[ -e "$app" || -L "$app" ]]; then
        tfx_menu_only "$app" || { echo "Unexpected driver directory contents." >&2; exit 1; }
        mv "$app" "$saved/menu"
        menu_saved=1
        tfx_menu_only "$saved/menu" || exit 1
    fi
    python3 -B -c 'import os, sys; os.rename(sys.argv[1], sys.argv[2])' "$source" "$app"
    placed=1
    if (( orphan )); then
        tfx_check_orphan_template "$template" "$app/service"
        tfx_replace_launcher "$template" "$app/service/run"
        replaced=1
    else
        mkdir "$template"
        created=1
        mkdir "$template/log"
        cp -p "$app/service/run" "$template/run"
        cp -p "$app/service/log/run" "$template/log/run"
    fi
    test -x "$template/run" && test -x "$template/log/run" || exit 1
    if [[ "$gui_mode" == install ]]; then
        if (( stale_gui )); then
            # Only detach the exact dangling legacy link. Never follow it.
            python3 -B - "$gui_entry" "$old_gui" "$saved/gui-link-target" <<'TFX_LINK'
import os
from pathlib import Path
import sys

entry, old, record = map(Path, sys.argv[1:])
if entry.parent.is_symlink() or os.path.lexists(old) or os.readlink(entry) != str(old):
    raise SystemExit("GUI v2 link changed during setup. Preserving it.")
with record.open("x") as stream:
    stream.write(str(old) + "\n")
entry.unlink()
TFX_LINK
            detached_gui=1
            echo "Saved obsolete GUI v2 link target in $saved/gui-link-target"
        fi
        # Expose the complete application to the enabled-directory watcher in one rename.
        [[ ! -L "$enabled" && ! -L "$enabled/dbus_serialbattery" && ! -L "$gui_dir" ]] || exit 1
        if [[ ! -d "$enabled" ]]; then
            mkdir -m 755 "$enabled"
            made_dirs+=("$enabled")
        fi
        if [[ ! -d "$enabled/dbus_serialbattery" ]]; then
            mkdir -m 755 "$work/gui-app" "$work/gui-app/gui-v2"
            python3 -B -c 'import os, sys; os.link(sys.argv[1], sys.argv[2]); os.rename(sys.argv[3], sys.argv[4])' \
                "$work/plugin.json" "$work/gui-app/gui-v2/dbus_serialbattery.json" "$work/gui-app" "$enabled/dbus_serialbattery"
            made_dirs=("$gui_dir" "$enabled/dbus_serialbattery" "${made_dirs[@]}")
        else
            if [[ ! -d "$gui_dir" ]]; then
                mkdir -m 755 "$gui_dir"
                made_dirs=("$gui_dir" "${made_dirs[@]}")
            fi
            python3 -B -c 'import os, sys; os.link(sys.argv[1], sys.argv[2])' "$work/plugin.json" "$plugin"
        fi
    fi
    if [[ "$gui_mode" != unsupported ]]; then
        cmp "$app/qml/plugin/v3.80_21.json" "$plugin"
    fi
    tfx_runtime_inventory "$app/service" > "$work/recheck"
    cmp "$work/runtime" "$work/recheck"
    for dir in "${existing[@]}"; do
        item="$saved/services/${dir##*/}"
        state=$(tfx_service_state "$dir")
        if [[ "$state" == up ]]; then
            running+=("$dir")
            svc -d "$dir"
            for ((n=0; n<15; n++)); do
                state=$(tfx_service_state "$dir")
                if [[ "$state" == down ]]; then break; fi
                sleep 1
            done
            [[ "$state" == down ]] || { echo "Service still running: $dir" >&2; exit 1; }
        fi
        [[ ! -L "$dir" && ! -L "$dir/run" ]] || exit 1
        cmp "$item/run" "$dir/run"
        tfx_replace_launcher "$dir" "$app/service/run"
        changed+=("$dir")
        echo "Replaced ${dir##*/} launcher. Backup: $item"
    done
    ln "$work/serial.conf" "$conf"
    trap - EXIT
    if [[ "$gui_mode" != unsupported ]]; then
        touch -c "$enabled/dbus_serialbattery" || echo "Check GUI v2 plugin reload." >&2
        echo "GUI v2 plugin registered for General, Cell Voltages and Settings."
    fi
    echo "TFX installed for serial discovery."
    echo "No charge limits are provided. Check external control before use."
    # Registration is committed. Never tear down files beneath a running service.
    local status=0
    bash "$app/restart.sh" --discover || status=$?
    if (( status != 0 && status != 3 )); then
        echo "TFX installed but startup failed. Inspect serial-starter before retrying discovery." >&2
        exit "$status"
    fi
)

tfx_download_archive() {
    local url=https://codeload.github.com/teefixx/venus-os_dbus-serialbattery/tar.gz/refs/heads/tfx-custom
    echo "Downloading installer and driver from teefixx/tfx-custom..."
    curl -q -fsSL --proto '=https' --proto-redir '=https' --retry 2 --connect-timeout 20 --max-time 180 "$url" -o "$1"
}

# Stable entry point for option 7. Run the installer and driver from one branch snapshot.
tfx_latest_menu() (
    set -e
    umask 077
    local stage archive installer="" made_dir=0
    [[ ! -L "$TFX_APP" ]] || { echo "Refusing a linked TFX directory." >&2; exit 1; }
    stage=$(mktemp -d /data/apps/.tfx-menu.XXXXXX)
    cleanup_menu() {
        if [[ -n "$installer" ]]; then rm -f "$installer"; fi
        if (( made_dir )); then rmdir "$TFX_APP" 2>/dev/null || true; fi
        rm -rf "$stage"
    }
    trap cleanup_menu EXIT
    archive="$stage/tfx.tar.gz"
    tfx_download_archive "$archive" || { echo "TFX download failed. Installation cancelled." >&2; exit 1; }
    if [[ ! -e "$TFX_APP" ]]; then
        mkdir "$TFX_APP"
        made_dir=1
    fi
    [[ -d "$TFX_APP" && ! -L "$TFX_APP" ]] || exit 1
    installer=$(mktemp "$TFX_APP/.install.sh.XXXXXX")
    tar -xOzf "$archive" venus-os_dbus-serialbattery-tfx-custom/dbus-serialbattery/install.sh > "$installer" ||
        { echo "Cannot extract TFX installer." >&2; exit 1; }
    if ! grep -Fxq "readonly TFX_APP=$TFX_APP TFX_PROFILE=$TFX_PROFILE" "$installer" ||
       ! grep -Fxq '# TFX menu handoff v1' "$installer" || ! bash -n "$installer"; then
        echo "Invalid or incompatible TFX installer. Installation cancelled." >&2
        exit 1
    fi
    # Keep stdin for confirmation. Unlink the temporary copy before taking
    # the backup so the running install.sh is only replaced on a real update.
    exec 3< "$installer"
    rm -f "$installer"
    installer=""
    if (( made_dir )); then
        rmdir "$TFX_APP"
        made_dir=0
    fi
    bash /dev/fd/3 --tfx-menu-archive "$archive"
)

# Keep TFX out of the upstream download and destructive replacement paths.
install_tfx() (
    set -e
    umask 077
    local -r app=$TFX_APP
    echo "Daly RS485 only. This driver supplies no DVCC setpoints."
    local work source backup
    local first=0
    if [[ -L "$app" || -e /data/etc/dbus-serialbattery || -e /opt/victronenergy/dbus-serialbattery ]]; then
        echo "Check legacy or linked installations first." >&2
        exit 1
    elif grep -Eqs '^[[:space:]]*([^#[:space:]].*)?/data/apps/dbus-serialbattery/enable[.]sh' /data/rc.local /data/rcS.local; then
        echo "Another SerialBattery boot entry is registered. No changes made." >&2
        exit 1
    elif [[ ! -e "$app" ]] || tfx_menu_only "$app"; then
        first=1
    fi
    if (( ! first )) && [[ ! -f "$app/config.ini" || -L "$app/config.ini" ]]; then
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
    if [[ -n "${1:-}" ]]; then
        tar -xzf "$1" -C "$work" dbus-serialbattery
        source="$work/dbus-serialbattery"
    else
        local archive=${3:-}
        if [[ -z "$archive" ]]; then
            archive="$work/tfx.tar.gz"
            tfx_download_archive "$archive"
        fi
        tar -xzf "$archive" -C "$work" venus-os_dbus-serialbattery-tfx-custom/dbus-serialbattery
        source="$work/venus-os_dbus-serialbattery-tfx-custom/dbus-serialbattery"
    fi
    grep -Fxq "readonly TFX_APP=$TFX_APP TFX_PROFILE=$TFX_PROFILE" "$source/install.sh" || { echo "Incompatible TFX package." >&2; exit 1; }
    for script in install enable disable restart uninstall custom-gui-install custom-gui-uninstall; do
        bash -n "$source/$script.sh"
    done
    grep -q "^install_tfx()" "$source/install.sh"
    grep -q -- '--discover' "$source/restart.sh" || { echo "TFX package lacks startup support." >&2; exit 1; }
    local cfg
    cfg=$(tfx_config_source "${2:-}")
    if [[ -L "$source/config.ini" || -e "$source/config.ini" ]]; then
        echo "Unexpected config.ini in TFX package." >&2
        exit 1
    fi
    if [[ -n "$cfg" ]]; then
        if [[ ! -f "$cfg" || ! -s "$cfg" || -L "$cfg" || -L "$(dirname "$cfg")" ]]; then
            echo "Missing, empty or unsafe configuration: $cfg" >&2
            exit 1
        fi
        echo "Using existing configuration: $cfg"
        cp -- "$cfg" "$source/config.ini"
        cmp -s "$cfg" "$source/config.ini" || exit 1
    elif (( first )); then
        echo "No existing configuration found. Using Daly defaults."
        printf '%s\n' '[DEFAULT]' 'BMS_TYPE = Daly' '; Fallback in Ah per battery if Daly 0x50 fails. Blank disables it.' 'BATTERY_CAPACITY = 280' 'GUI_INSTALL_CUSTOMIZATIONS = True' > "$source/config.ini"
    else
        exit 1
    fi
    chmod 600 "$source/config.ini"
    (cd "$source" && python3 -B -c 'import configparser
parser = configparser.ConfigParser()
with open("config.ini") as stream:
    parser.read_file(stream)
if not parser.defaults() or parser.sections():
    raise SystemExit("Expected Daly settings in [DEFAULT] in config.ini")')
    (cd "$source" && python3 -B -c 'import runpy
m = runpy.run_path("dbus-serialbattery.py")
if any(t != "Daly" for t in m["BMS_TYPE"]) or not m["validate_config_values"]():
    raise SystemExit("Invalid serial Daly configuration")')
    if (( first )); then
        if grep -Eiq '^[[:space:]]*SERIAL_STARTER_ENABLED[[:space:]]*=[[:space:]]*(false|no|0|off)[[:space:]]*$' "$source/config.ini"; then
            echo "Automatic installation needs serial discovery enabled in config.ini." >&2
            exit 1
        fi
        tfx_first_install "$source" "$app" "$work" "$cfg"
        exit 0
    fi
    # Never restart a service owned by another installation.
    local launcher
    for launcher in /opt/victronenergy/service-templates/dbus-serialbattery/run /service/dbus-serialbattery.ttyUSB[0-9]*/run; do
        if [[ ! -f "$launcher" ]] || ! grep -Fq "$app/start-serialbattery.sh" "$launcher"; then
            echo "Missing or conflicting SerialBattery launcher: $launcher" >&2
            exit 1
        fi
    done
    local current_size
    current_size=$(du -sk "$app" | awk 'NR==1 {print int($1/1024)+1}')
    if [[ ! "$current_size" =~ ^[0-9]+$ ]] || (( freeSpace < current_size + 16 )); then
        echo "Not enough space for the backup and update." >&2
        exit 1
    fi
    backup=$(tfx_backup_dir)
    cp -a "$app/." "$backup/"
    chmod 700 "$backup"
    diff -qr "$app" "$backup"
    echo "Verified backup: $backup"
    # Use the staged supervisor checks even on the first update from older TFX.
    bash "$source/restart.sh" --prepare
    python3 -B - "$app" "$source" "$backup" <<'TFX_UPDATE'
import fcntl
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import dbus

app, source, backup = map(Path, sys.argv[1:])
lock = os.open(app, os.O_RDONLY)
fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
files = "battery.py bms/daly.py config.default.ini dbus-serialbattery.py dbushelper.py install.sh restart.sh utils.py".split()
disable = app / "disable.sh"
if (not disable.is_symlink() and disable.is_file()
        and hashlib.sha256(disable.read_bytes()).hexdigest() == "bd8e4e987dfe217dc23a2e5d448fc2b3d2a76e0e11a4383a3880642003a3621c"):
    files.append("disable.sh")
uninstaller = app / "uninstall.sh"
if (not uninstaller.is_symlink() and uninstaller.is_file()
        and hashlib.sha256(uninstaller.read_bytes()).hexdigest() == "7ee012edacf98517cb5282e529b58023c1714e584cc8a815fdbaf8c14bb54ef7"):
    files.append("uninstall.sh")

# Upgrade only known, unmodified TFX helpers and the exact former plugin.
for name, digest in {
    "custom-gui-install.sh": "30988721a6ea726d875a4837ffe6c235a3ab94188317fc288a713d22172b3053",
    "custom-gui-uninstall.sh": "968811cf7edcb84da3f0cab515be30bba09f65a1ef1c4ea428d4a11413ecc2de",
}.items():
    path = app / name
    if not path.is_symlink() and path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == digest:
        files.append(name)

enabled = Path("/data/apps/enabled")
old = enabled / "dbus-serialbattery/gui-v2/dbus-serialbattery.json"
new = enabled / "dbus_serialbattery/gui-v2/dbus_serialbattery.json"
resource = "qml/plugin/v3.80_21.json"
previous = "ac1d9aac1ae6c4505718f2c430408403dbf51de553758b50715c5e1d2adbb8a2"


def stock(path, digest):
    return (not any(p.is_symlink() for p in (path, path.parent, path.parent.parent, path.parent.parent.parent))
            and path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == digest)


current_gui = "08d18497c0200852e2684e6da6fb405362cc2db45af4b3cdc0e82e6508321f9d"
stock_versions = (
    "50433bc59d068a86777e0e357325be5a07e476ce514a4b46a8667ff13583bfd3",  # 1.3
    "901c8f0c89af3ee38870b6b29c0473a3edab2981fb99fd24e975a3216d693e10",  # 1.1
    "3820a9b24866918c122076d568673a3d4aa82671e321ecddf17568a05492c008",  # 1.2
)
legacy_gui = next((digest for digest in stock_versions if stock(new, digest) and stock(app / resource, digest)), None)
upgrade_gui = legacy_gui is not None
if upgrade_gui:
    if not stock(source / resource, current_gui) or old.exists() or old.is_symlink():
        raise SystemExit("Unexpected GUI package or conflicting registration")
    files.append(resource)
migrate = stock(old, previous) and stock(app / resource, previous)
if migrate:
    if (not stock(source / resource, current_gui)
            or any(p.is_symlink() for p in (new, new.parent, new.parent.parent)) or new.exists()):
        raise SystemExit("Conflicting GUI v2 registration. Preserving both paths.")
    files.append(resource)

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
    return (values.get("/Serial") == serials[instance]
            and values.get("/DeviceInstance") == instance and values.get("/Connected") == 1
            and values.get("/Alarms/BmsCable") == 0 and "Daly" in str(values.get("/ProductName"))
            and isinstance(values.get("/Soc"), (int, float)) and 0 <= values["/Soc"] <= 100
            and float(values["/Dc/0/Voltage"]) > 0
            and values.get("/System/NrOfCellsPerBattery") == count
            and all(float(values["/Voltages/Cell%d" % i]) > 0 for i in range(1, count + 1)))


instances = {}
cell_counts = {}
serials = {}
for service in services:
    _, values = snapshot(service)
    instance = int(values["/DeviceInstance"])
    serial = values.get("/Serial")
    if not isinstance(serial, str) or not serial.strip() or serial.upper().startswith("NONE_") or serial in serials.values():
        raise SystemExit("Missing, incomplete or duplicate Daly identifier on " + service.name)
    serials[instance] = serial
    cell_counts[instance] = int(values["/System/NrOfCellsPerBattery"])
    if cell_counts[instance] < 1 or not healthy(values, instance) or instance in instances.values():
        raise SystemExit("Check Daly service before updating: " + service.name)
    instances[service] = instance


def restart(service, diagnostics):
    try:
        old = bus.get_name_owner("com.victronenergy.battery." + service.name.split(".")[-1])
    except dbus.DBusException:
        old = None
    starter = Path("/service") / "serial-starter"
    state = subprocess.check_output(["svstat", str(starter)], timeout=4, text=True)
    if not state.split(": ", 1)[-1].startswith("up (pid ") or "want down" in state:
        raise RuntimeError("serial-starter unavailable before restart of " + service.name)
    print("Restarting", service.name, "via serial-starter", flush=True)
    # Venus probes several protocols sequentially. Only serial-starter may reopen the port.
    subprocess.run(["svc", "-d", str(service)], check=True, timeout=5)
    deadline = time.monotonic() + 120
    reason = "no new D-Bus owner"
    while time.monotonic() < deadline:
        time.sleep(2)
        try:
            owner, values = snapshot(service)
            if owner == old:
                continue
            if values.get("/DeviceInstance") != instances[service]:
                reason = f"expected instance {instances[service]}, got {values.get('/DeviceInstance')}"
                continue
            if values.get("/Serial") != serials[instances[service]]:
                reason = "Daly serial identifier changed"
                continue
            reason = "invalid Daly readings or insufficient successful polls"
            if healthy(values, instances[service]):
                if diagnostics and (values["/Diagnostics/SuccessfulPolls"] < 3 or values["/Diagnostics/ConsecutiveFailures"] != 0):
                    continue
                print("Online:", service.name, flush=True)
                return
        except (dbus.DBusException, KeyError, ValueError, TypeError):
            continue
    raise RuntimeError(f"No healthy replacement service: {service.name} ({reason}). Check /var/log/{service.name}/current and serial-starter.")


def replace(dest, contents):
    meta = dest.stat()
    with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as handle:
        temp = Path(handle.name)
    try:
        temp.write_bytes(contents)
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
            replace(app / name, (source / name).read_bytes())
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
    if upgrade_gui:
        if not stock(new, legacy_gui) or not stock(app / resource, current_gui):
            raise RuntimeError("GUI registration changed during update")
        saved = backup / "previous-gui.json"
        with saved.open("xb") as output:
            output.write(new.read_bytes())
        if not stock(saved, legacy_gui) or not stock(new, legacy_gui):
            raise RuntimeError("GUI backup mismatch")
        replace(new, (app / resource).read_bytes())
        if not stock(new, current_gui):
            replace(new, saved.read_bytes())
            raise RuntimeError("GUI verification failed")
        print("Updated stock TFX plugin to 1.4 (Daly pages adapted from mr-manuel)")
    if migrate:
        if not stock(old, previous) or any(p.is_symlink() for p in (new.parent, new.parent.parent)):
            raise RuntimeError("GUI registration changed during update")
        # A previous installation can leave the original directory empty.
        with tempfile.TemporaryDirectory(dir=source) as stage:
            staged = Path(stage) / "dbus_serialbattery.json"
            staged.write_bytes((source / resource).read_bytes())
            staged.chmod(0o644)
            # Publish the entire subtree in one event for GUI v2 directory watchers.
            if not new.parent.exists():
                tree = Path(stage) / "app"
                child = tree / "gui-v2"
                child.mkdir(parents=True)
                tree.chmod(0o755)
                child.chmod(0o755)
                os.link(staged, child / new.name)
                if new.parent.parent.exists():
                    os.rename(child, new.parent)
                else:
                    os.rename(tree, new.parent.parent)
            else:
                os.link(staged, new)
            try:
                if new.read_bytes() != (app / resource).read_bytes() or not stock(old, previous):
                    raise RuntimeError("GUI plugin verification failed")
                os.rename(old, backup / "previous-gui.json")
            except BaseException:
                if new.samefile(staged):
                    new.unlink()
                raise
        for directory in (old.parent, old.parent.parent):
            try:
                directory.rmdir()
            except OSError:
                pass
        print("Migrated stock TFX plugin to", new)
except BaseException:
    print("Restoring driver files from", backup, flush=True)
    for name in reversed(changed):
        replace(app / name, (backup / name).read_bytes())
    verify(backup, files)
    for service in reversed(started):
        restart(service, False)
    raise
if stock(new, current_gui):
    # Notify the GUI watcher on enabled without touching the JSON or restarting shared services.
    try:
        os.utime(new.parent.parent, follow_symlinks=False)
        print("Requested GUI v2 plugin rescan.")
    except OSError as exc:
        print("GUI rescan failed:", exc, file=sys.stderr)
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
    if [[ -f "$TFX_APP/utils.py" ]]; then
        current_version=$(grep DRIVER_VERSION "$TFX_APP/utils.py" | awk -F'"' '{print $2}')
        echo "** Currently installed TFX version: v$current_version **"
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
                tfx_latest_menu
                exit $?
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

# TFX menu handoff v1
elif [[ "$1" == --tfx-menu-archive ]]; then
    [[ $# == 2 && -s "$2" ]] || exit 1
    if [[ -e "$TFX_APP" ]] && ! tfx_menu_only "$TFX_APP"; then
        echo "Back up, upgrade the stock TFX GUI plugin if present and let serial-starter rediscover one Daly at a time."
    else
        echo "New installation in $TFX_APP with serial discovery, service overlay and GUI v2 plugin on supported firmware. Check external control before connecting."
        echo "Verified leftover SerialBattery services will be backed up and replaced. This restarts shared serial-starter once and starts discovery immediately."
    fi
    config_path=$(tfx_config_source)
    if [[ -n "$config_path" ]]; then
        echo "Using existing configuration: $config_path"
    else
        echo "New Daly defaults: current sign +1, fallback 280 Ah."
    fi
    echo "Daly readings with smoothed current, power, consumed Ah and cell spread. No calculated DVCC limits."
    read -r -p "Continue with TFX? [y/N] " answer || exit 1
    [[ "$answer" == [Yy] ]] || exit 0
    echo "> Selected: tfx"
    install_tfx "" "" "$2"
    exit $?

elif [ "$1" = "--tfx" ]; then
    version=tfx

elif [ "$1" = "--stable" ]; then
    version="stable"

elif [ "$1" = "--beta" ]; then
    version="beta"

elif [ "$1" = "--nightly" ]; then
    version="nightly"

elif [ "$1" = "--tfx-local" ]; then
    install_tfx /tmp/venus-data.tar.gz "${2:-}"
    exit $?

elif [ "$1" = "--local" ]; then
    version="local"

else
    echo
    echo "No valid command line argument given. Possible arguments are:"
    echo "  --tfx      Install teefixx/tfx-custom"
    echo "  --tfx-local Install a TFX release from /tmp/venus-data.tar.gz"
    echo "  --stable   Install the latest stable release from mr-manuel's repo"
    echo "  --beta     Install the latest beta release from mr-manuel's repo"
    echo "  --nightly  Install the latest nightly build from mr-manuel's repo"
    echo "  --local    Install a local tar file from \"/tmp/venus-data.tar.gz\""
    echo
    exit 1
fi



if [[ "$version" == local && -f /tmp/venus-data.tar.gz ]]; then
    if tar -xzOf /tmp/venus-data.tar.gz dbus-serialbattery/install.sh 2>/dev/null | grep -q '^install_tfx()'; then
        install_tfx /tmp/venus-data.tar.gz "${2:-}"
        exit $?
    fi
fi
if [[ "$version" == tfx ]]; then
    install_tfx
    exit $?
fi
if [[ -e "$TFX_APP" || -L "$TFX_APP" ]]; then
    echo "TFX is installed at $TFX_APP. Use option 7 to avoid conflicting serial services." >&2
    exit 1
fi
[[ -n "$version" ]] || exit 1
check_upstream_space
if [[ -f /data/apps/dbus-serialbattery/TFX_INSTALLED ]] || grep -qs "^install_tfx()" /data/apps/dbus-serialbattery/install.sh; then
    echo "An existing TFX installation is protected. No changes made." >&2
    exit 1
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
