#!/bin/bash
# Only remove our own unmodified plugin on an explicit disable.
set -e
plugin=/data/apps/enabled/dbus_serialbattery/gui-v2/dbus_serialbattery.json
if [[ -f "$plugin" && ! -L "$plugin" ]] && cmp -s /data/apps/dbus-serialbattery-tfx/qml/plugin/v3.80_21.json "$plugin"; then
    rm -f "$plugin"
fi
