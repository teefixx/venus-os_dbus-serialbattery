/*
** Copyright (C) 2023 Victron Energy B.V.
** Adapted from mr-manuel/venus-os_dbus-serialbattery 99833373 (TFX Daly, GuiPlugins 1.0).
** This code is based on Victron Energy code
Victron Energy OS license v1

Copyright (c) 2023 Victron Energy

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, add a copyright notice to the modified Software, and to permit
persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

The notice “This code is based on Victron Energy code” shall be included in all
copies or substantial portions of the Software.

The Software and its modifications are only used in systems where the core of the system
consists of Victron Energy components, such as Victron Energy inverter/chargers, Victron
Energy solar chargers, and other Victron Energy power conversion products.

USE OF THE SOFTWARE AND ITS MODIFICATIONS WITH SYSTEMS WHOSE CORE IS NOT
VICTRON ENERGY PRODUCTS IS EXPRESSLY NOT AUTHORIZED.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
*/

import QtQuick
import Victron.GuiPlugins

PluginDevicePage {
    id: root

    //% "dbus-serialbattery - Settings"
    title: qsTrId("dbus_serialbattery_settings_title")


    readonly property bool german: Qt.uiLanguage.toLowerCase().startsWith("de")
    function ioText(commonId, fallbackId) {
        const translated = qsTrId(commonId)
        return translated === commonId ? qsTrId("dbus_serialbattery_general_allow_to") + " " + qsTrId(fallbackId) : translated
    }

    PluginDataItem { id: applyItem; uid: root.serviceUid + "/Settings/ResetSocToApply" }
    PluginConfirmationDialog {
        id: confirmReset
        property real requested: -1
        title: qsTrId("dbus_serialbattery_settings_reset_soc_to")
        description: root.deviceName + " — " + requested + " %?"
        onAccepted: {
            if (reset.interactive && reset.checkWriteAccessLevel() && Number(target.dataItem.value) === requested)
                applyItem.setValue(1)
        }
    }

    PluginItemListView {
        PluginSettingsListHeader { text: qsTrId("dbus_serialbattery_settings_io") }
        PluginListText {
            text: root.ioText("common_words_allow_to_charge", "dbus_serialbattery_general_charge")
            dataItem.uid: root.serviceUid + "/Io/AllowToCharge"
            preferredVisible: dataItem.valid
            secondaryText: dataItem.value ? PluginWords.yes : PluginWords.no
        }
        PluginListText {
            text: root.ioText("common_words_allow_to_discharge", "dbus_serialbattery_general_discharge")
            dataItem.uid: root.serviceUid + "/Io/AllowToDischarge"
            preferredVisible: dataItem.valid
            secondaryText: dataItem.value ? PluginWords.yes : PluginWords.no
        }
        PluginSettingsListHeader { text: qsTrId("dbus_serialbattery_settings_settings") }
        PluginListSwitch {
            text: qsTrId("dbus_serialbattery_settings_force_charging_off")
            preferredVisible: dataItem.valid
            dataItem.uid: root.serviceUid + "/Settings/ForceChargingOff"
        }
        PluginListSwitch {
            text: qsTrId("dbus_serialbattery_settings_force_discharging_off")
            preferredVisible: dataItem.valid
            dataItem.uid: root.serviceUid + "/Settings/ForceDischargingOff"
        }
        PluginListSlider {
            id: target
            text: qsTrId("dbus_serialbattery_settings_reset_soc_to")
            dataItem.uid: root.serviceUid + "/Settings/ResetSocTo"
            from: 0
            to: 100
            stepSize: 1
        }
        PluginListButton {
            id: reset
            text: (root.german ? "SoC übernehmen" : "Apply SoC")
            secondaryText: target.dataItem.valid ? target.dataItem.value + " %" : "—"
            interactive: applyItem.valid && Number(applyItem.value) === 0 && target.dataItem.valid
                         && Number(target.dataItem.value) >= 0 && Number(target.dataItem.value) <= 100
            onClicked: {
                confirmReset.requested = Number(target.dataItem.value)
                confirmReset.open()
            }
        }
    }
}
