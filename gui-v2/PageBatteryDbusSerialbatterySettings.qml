import QtQuick
import Victron.GuiPlugins

PluginDevicePage {
    id: root
    title: qsTrId("dbus_serialbattery_settings_title")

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
        PluginListSwitch {
            text: qsTrId("dbus_serialbattery_settings_force_charging_off")
            dataItem.uid: root.serviceUid + "/Settings/ForceChargingOff"
        }
        PluginListSwitch {
            text: qsTrId("dbus_serialbattery_settings_force_discharging_off")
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
            text: "Apply SoC"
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
