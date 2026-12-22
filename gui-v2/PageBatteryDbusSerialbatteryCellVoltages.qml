import QtQuick
import Victron.GuiPlugins

PluginDevicePage {
    id: root
    title: qsTrId("dbus_serialbattery_cell_voltages_title")

    PluginDataItem { id: cells; uid: root.serviceUid + "/System/NrOfCellsPerBattery" }
    PluginDataItem { id: total; uid: root.serviceUid + "/Voltages/Sum" }
    readonly property int count: cells.valid ? Math.max(0, Number(cells.value)) : 0
    readonly property real mean: count && total.valid ? Number(total.value) / count : NaN


    // Follow the GX theme where the palette is exposed by the firmware.
    readonly property var paletteApi: typeof PluginPalette !== "undefined" ? PluginPalette : null
    readonly property color surface: paletteApi ? paletteApi.color_background_primary : "#151515"
    readonly property color primary: paletteApi ? paletteApi.color_font_primary : "#ffffff"
    readonly property color secondary: paletteApi ? paletteApi.color_font_secondary : "#aaaaaa"
    readonly property color critical: paletteApi ? paletteApi.color_critical : "#ef6461"
    readonly property int labelWidth: Math.round(width * 0.19)
    readonly property int gap: 4

    component Caption: Text {
        color: root.primary
        verticalAlignment: Text.AlignVCenter
        horizontalAlignment: Text.AlignHCenter
        font.pixelSize: 22
        fontSizeMode: Text.Fit
        minimumPixelSize: 9
    }

    PluginDataItem { id: low; uid: root.serviceUid + "/System/MinCellVoltage" }
    PluginDataItem { id: high; uid: root.serviceUid + "/System/MaxCellVoltage" }
    PluginDataItem { id: spread; uid: root.serviceUid + "/Voltages/Diff" }

    readonly property int rows: Math.ceil(count / 4) + 1
    readonly property int rowHeight: Math.max(52, Math.floor((height + gap) / Math.max(5, rows)) - gap)

    Flickable {
        anchors.fill: parent
        clip: true
        contentHeight: root.rows * (root.rowHeight + root.gap) - root.gap
        boundsBehavior: Flickable.StopAtBounds
        interactive: contentHeight > height

        Repeater {
            model: root.rows
            delegate: Rectangle {
                id: row
                required property int index
                readonly property int first: 4 * (index - 1) + 1
                readonly property int columns: index === 0 ? 5 : 4
                width: root.width
                height: root.rowHeight
                y: index * (height + root.gap)
                color: root.surface
                radius: 7

                Caption {
                    x: 10
                    width: root.labelWidth - 14
                    height: parent.height
                    horizontalAlignment: Text.AlignLeft
                    font.pixelSize: 18
                    text: row.index === 0 ? qsTrId("dbus_serialbattery_overview")
                        : qsTrId("dbus_serialbattery_cell_voltages_cells").arg(row.first).arg(Math.min(root.count, row.first + 3))
                }

                Repeater {
                    model: row.index === 0 ? 5 : Math.min(4, root.count - row.first + 1)
                    delegate: Item {
                        id: slot
                        required property int index
                        width: (row.width - root.labelWidth) / row.columns
                        height: row.height
                        x: root.labelWidth + index * width
                        PluginDataItem {
                            id: cellItem
                            uid: row.index === 0 ? "" : root.serviceUid + "/Voltages/Cell" + (row.first + slot.index)
                        }
                        readonly property real reading: {
                            if (row.index > 0) return cellItem.valid ? Number(cellItem.value) : NaN
                            if (index === 1) return root.mean
                            const source = [total, total, low, high, spread][index]
                            return source.valid ? Number(source.value) : NaN
                        }
                        readonly property real delta: reading - root.mean
                        Caption {
                            width: parent.width - 2
                            height: parent.height * 0.55
                            verticalAlignment: Text.AlignBottom
                            text: isFinite(slot.reading) ? slot.reading.toFixed(row.index === 0 && slot.index === 0 ? 2 : 3) + " V" : "—"
                        }
                        Caption {
                            width: parent.width - 2
                            y: parent.height * 0.55
                            height: parent.height - y
                            verticalAlignment: Text.AlignTop
                            font.pixelSize: 15
                            text: {
                                if (row.index === 0) return [qsTrId("dbus_serialbattery_cell_voltages_sum"),
                                    "Ø " + qsTrId("dbus_serialbattery_cell_voltages_mean"),
                                    qsTrId("dbus_serialbattery_cell_voltages_min"),
                                    qsTrId("dbus_serialbattery_cell_voltages_max"),
                                    qsTrId("dbus_serialbattery_cell_voltages_diff")][slot.index]
                                if (!isFinite(slot.delta)) return ""
                                const diff = Number(slot.delta.toFixed(3))
                                return "Ø " + (diff > 0 ? "+" : "") + diff.toFixed(3) + " V"
                            }
                            color: row.index === 0 || !isFinite(slot.delta) ? root.secondary
                                : slot.delta > root.mean * 0.05 ? root.critical
                                : slot.delta < -root.mean * 0.05 ? "#4396df" : root.secondary
                        }
                    }
                }
            }
        }
    }
}
