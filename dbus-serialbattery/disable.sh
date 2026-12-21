#!/bin/bash
set -e
app=/data/apps/dbus-serialbattery-tfx
source "$app/functions.sh"
if [[ -f /data/rc.local ]]; then
    sed -i '\|^bash /data/apps/dbus-serialbattery-tfx/enable\.sh |d' /data/rc.local
fi
rm -f /data/conf/serial-starter.d/dbus-serialbattery.conf
for service in /service/dbus-serialbattery.tty*; do
    if [[ -d "$service" ]]; then svc -d "$service"; fi
done
bash "$app/custom-gui-uninstall.sh"
removeOverlay dbus-serialbattery
echo "SerialBattery disabled."
