import QtQuick
import Victron.GuiPlugins

PluginDevicePage {
    id: root
    title: qsTrId("dbus_serialbattery_time_to_soc_title")

    PluginItemListView {
        PluginListText {
            text: "State of charge"
            dataItem.uid: root.serviceUid + "/Soc"
            secondaryText: dataItem.valid ? dataItem.value + " %" : "—"
        }
        PluginListText {
            text: "Average current"
            dataItem.uid: root.serviceUid + "/CurrentAvg"
            secondaryText: dataItem.valid ? Number(dataItem.value).toFixed(2) + " A" : "—"
        }
        PluginListText {
            text: "Time to SoC"
            secondaryText: "No estimate from Daly"
        }
    }
}
