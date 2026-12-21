#!/bin/bash
# TFX serial-only activation for manual use and existing Venus OS boot hooks.
set -e
app=/data/apps/dbus-serialbattery-tfx
source "$app/functions.sh"
templates=/opt/victronenergy/service-templates
if (( $(versionStringToNumber "$(head -n 1 /opt/victronenergy/version)") < $(versionStringToNumber v2.90) )); then
    echo "Minimum Venus OS version is v2.90." >&2
    exit 1
fi
if [[ ! -f "$app/config.ini" ]]; then
    printf '%s\n' '[DEFAULT]' 'BMS_TYPE = Daly' '; Fallback in Ah per battery if Daly 0x50 fails. Blank disables it.' 'BATTERY_CAPACITY = 280' 'GUI_INSTALL_CUSTOMIZATIONS = True' > "$app/config.ini"
fi
grep -q 'exec multilog' "$app/service/log/run"
chmod +x "$app/start-serialbattery.sh" "$app/service/run" "$app/service/log/run"
checkOverlay dbus-serialbattery "$templates"
mkdir -p "$templates/dbus-serialbattery/log"
for f in run log/run; do
    cmp -s "$app/service/$f" "$templates/dbus-serialbattery/$f" || cp -p "$app/service/$f" "$templates/dbus-serialbattery/$f"
done
conf=/data/conf/serial-starter.d/dbus-serialbattery.conf
if grep -Eiq '^[[:space:]]*SERIAL_STARTER_ENABLED[[:space:]]*=[[:space:]]*false[[:space:]]*$' "$app/config.ini"; then
    rm -f "$conf"
elif [[ ! -e "$conf" ]]; then
    mkdir -p "$(dirname "$conf")"
    printf '%s\n' 'service   sbattery    dbus-serialbattery' \
        'alias     default     gps:vedirect:sbattery' \
        'alias     rs485       cgwacs:fzsonick:imt:modbus:sbattery' > "$conf"
fi
# The service overlay and serial registration persist. Leave the live GUI alone on boot.
if [[ "${1:-}" != --boot ]]; then
    if ! grep -Eiq '^[[:space:]]*GUI_INSTALL_CUSTOMIZATIONS[[:space:]]*=[[:space:]]*false[[:space:]]*$' "$app/config.ini"; then
        bash "$app/custom-gui-install.sh"
    fi
    for service in /service/dbus-serialbattery.tty*; do
        if [[ -d "$service" ]]; then svc -u "$service"; fi
    done
fi
