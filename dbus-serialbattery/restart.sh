#!/bin/bash
set -e
for service in /service/dbus-serialbattery.tty*; do
    if [[ -d "$service" ]]; then svc -t "$service"; fi
done
