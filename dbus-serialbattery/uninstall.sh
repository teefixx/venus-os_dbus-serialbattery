#!/bin/bash

# remove comment for easier troubleshooting
#set -x

# disable driver
bash /data/apps/dbus-serialbattery-tfx/disable.sh || exit 1



read -r -p "Do you want to delete the install and configuration files in \"/data/apps/dbus-serialbattery-tfx\" and the stopped service logs? If unsure, just press enter. [y/N] " response
echo
response=${response,,} # tolower
if [[ $response =~ ^([yY][eE][sS]|[yY])$ ]]; then
    # Do not unlink files held by multilog. Limit removal to verified stopped services.
    for service in /service/dbus-serialbattery.tty*; do
        [[ -d "$service" && ! -L "$service/log" ]] || continue
        [[ "${service##*/}" =~ ^dbus-serialbattery[.]tty(USB|S|AMA|ACM)[0-9]+$ ]] || continue
        cmp -s /data/apps/dbus-serialbattery-tfx/service/log/run "$service/log/run" || continue
        svstat "$service" | grep -q ': down ' || continue
        svstat "$service/log" | grep -q ': down ' || continue
        dir="/var/log/${service##*/}"
        if [[ -d "$dir" && ! -L "$dir" ]]; then rm -rf "$dir" || exit 1; fi
    done
    # remove dbus-serialbattery folder
    rm -rf /data/apps/dbus-serialbattery-tfx


    echo "The folder \"/data/apps/dbus-serialbattery-tfx\" was removed."
    echo
fi


echo "Disabling or removing the overlay-fs app could cause other apps to stop working correctly. Please ensure that no other app is using it."

read -r -p "Do you want to disable the overlay-fs app? If unsure, just press enter. [y/N] " response
echo
response=${response,,} # tolower
if [[ $response =~ ^([yY][eE][sS]|[yY])$ ]]; then
    # remove dbus-serialbattery overlay-fs
    bash /data/apps/overlay-fs/uninstall.sh
fi



echo "The dbus-serialbattery driver was uninstalled. Please reboot."
echo
