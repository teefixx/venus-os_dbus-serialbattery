#!/bin/bash
set -e
app=/data/apps/dbus-serialbattery-tfx
source "$app/functions.sh"
owned=()
for service in /service/dbus-serialbattery.tty*; do
    [[ -d "$service" ]] || continue
    [[ "${service##*/}" =~ ^dbus-serialbattery[.]tty(USB|S|AMA|ACM)[0-9]+$ ]] || exit 1
    if [[ -L "$service" ]]; then
        [[ "$(readlink -f "$service")" == "$(readlink -f /var/volatile/services)/${service##*/}" ]] || exit 1
    fi
    [[ ! -L "$service/log" && ! -L "$service/log/run" && ! -L "$service/run" ]] || exit 1
    cmp "$app/service/run" "$service/run"
    cmp "$app/service/log/run" "$service/log/run"
    owned+=("$service")
done
stop_supervised() {
    svc -d "$1"
    for ((attempt=0; attempt<15; attempt++)); do
        if svstat "$1" | grep -q ': down '; then return 0; fi
        sleep 1
    done
    echo "Unable to stop $1. Keeping logs." >&2
    return 1
}
if [[ -f /data/rc.local ]]; then
    sed -i '\|^bash /data/apps/dbus-serialbattery-tfx/enable\.sh |d' /data/rc.local
fi
rm -f /data/conf/serial-starter.d/dbus-serialbattery.conf
for service in "${owned[@]}"; do
    stop_supervised "$service"
    stop_supervised "$service/log"
done
bash "$app/custom-gui-uninstall.sh"
removeOverlay dbus-serialbattery
echo "SerialBattery disabled."
