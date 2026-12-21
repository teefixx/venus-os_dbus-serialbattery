#!/bin/bash
# Manual registration on systems with the GUI v2 plugin API.
set -e
app=/data/apps/dbus-serialbattery-tfx
source "$app/functions.sh"
if (( $(versionStringToNumber "$(head -n 1 /opt/victronenergy/version)") < $(versionStringToNumber "v3.80~21") )); then
    echo "GUI v2 plugin API unavailable." >&2
    exit 0
fi
plugin=/data/apps/enabled/dbus-serialbattery/gui-v2/dbus-serialbattery.json
for path in /data/apps/enabled /data/apps/enabled/dbus-serialbattery "$(dirname "$plugin")"; do
    [[ ! -L "$path" ]] || exit 1
done
if [[ -e "$plugin" || -L "$plugin" ]]; then
    echo "Preserving existing GUI v2 plugin."
    exit 0
fi
if [[ -e /data/apps/enabled/dbus_serialbattery/gui-v2/dbus_serialbattery.json ]]; then
    echo "Previous GUI plugin is still enabled." >&2
    exit 1
fi
umask 022
mkdir -p "$(dirname "$plugin")"
install -m 644 "$app/qml/plugin/v3.80_21.json" "$plugin"
touch -c /data/apps/enabled/dbus-serialbattery
