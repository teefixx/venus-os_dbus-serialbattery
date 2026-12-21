#!/bin/bash

# executed after archive extraction on USB install
# see https://github.com/victronenergy/meta-victronenergy/blob/15fa33c3e5430f7c08a688dc02171f5be9a81c84/meta-venus/recipes-core/initscripts/files/update-data.sh#L43


# import functions
source "$(dirname $0)/functions.sh"



# Use the same dated backups and update procedure as menu 7.
for dir in /media/*; do
    if [[ -f "$dir/venus-data.tar.gz" ]]; then
        cp -f "$dir/venus-data.tar.gz" /tmp/venus-data.tar.gz || exit 1
        config=
        if [[ ! -e /data/apps/dbus-serialbattery-tfx && ! -e /data/apps/dbus-serialbattery && -f "$dir/config.ini" ]]; then
            config="$dir/config.ini"
        fi
        bash /data/dbus-serialbattery/install.sh --tfx-local "$config" >> "$dir/venus-data_install.log" 2>&1 || exit 1
        if [[ -n "$config" ]]; then
            mv "$config" "$dir/config_installed.ini" || exit 1
        fi
        mv "$dir/venus-data.tar.gz" "$dir/venus-data_installed.tar.gz" || exit 1
        rm -rf /data/dbus-serialbattery
        break
    fi
done

# Show notification to user
# Install finish!
# dbus-serialbatt
notify "Install finish!dbus-serialbatt" --count 2
sleep 60

# Enable character display
enableCharacterDisplay
