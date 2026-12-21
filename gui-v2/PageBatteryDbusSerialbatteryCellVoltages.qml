import QtQuick
import Victron.GuiPlugins

PluginDevicePage {
    id: root
    title: qsTrId("dbus_serialbattery_cell_voltages_title")

    PluginDataItem { id: cells; uid: root.serviceUid + "/System/NrOfCellsPerBattery" }
    PluginDataItem { id: total; uid: root.serviceUid + "/Voltages/Sum" }
    readonly property int count: cells.valid ? Math.max(0, Number(cells.value)) : 0
    readonly property real mean: count && total.valid ? Number(total.value) / count : NaN

    PluginModelListView {
        model: root.count + 5
        delegate: PluginListText {
            required property int index
            text: index < 5 ? [qsTrId("dbus_serialbattery_cell_voltages_sum"),
                               qsTrId("dbus_serialbattery_cell_voltages_mean"),
                               qsTrId("dbus_serialbattery_cell_voltages_min"),
                               qsTrId("dbus_serialbattery_cell_voltages_max"),
                               qsTrId("dbus_serialbattery_cell_voltages_diff")][index] : "Cell " + (index - 4)
            dataItem.uid: root.serviceUid + (index < 5
                ? ["/Voltages/Sum", "/Voltages/Sum", "/System/MinCellVoltage", "/System/MaxCellVoltage", "/Voltages/Diff"][index]
                : "/Voltages/Cell" + (index - 4))
            secondaryText: {
                if (!dataItem.valid) return "—"
                const value = index === 1 ? root.mean : Number(dataItem.value)
                if (!isFinite(value)) return "—"
                const delta = Math.round((value - root.mean) * 1000)
                const suffix = index >= 5 && isFinite(delta) ? "   " + (delta > 0 ? "+" : "") + delta + " mV" : ""
                return value.toFixed(3) + " V" + suffix
            }
        }
    }
}
