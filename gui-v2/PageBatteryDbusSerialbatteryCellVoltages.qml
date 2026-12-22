/*
** Copyright (C) 2025 Victron Energy B.V.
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

    //% "dbus-serialbattery - Cell Voltages"
    title: qsTrId("dbus_serialbattery_cell_voltages_title")

    PluginDataItem { id: cellVoltageSum; uid: root.serviceUid + "/Voltages/Sum" }
    PluginDataItem { id: cellVoltageDiff; uid: root.serviceUid + "/Voltages/Diff" }
    PluginDataItem { id: cellVoltageMin; uid: root.serviceUid + "/System/MinCellVoltage" }
    PluginDataItem { id: cellVoltageMax; uid: root.serviceUid + "/System/MaxCellVoltage" }

    PluginDataItem { id: cells; uid: root.serviceUid + "/System/NrOfCellsPerBattery" }
    readonly property int cellCount: cells.valid ? Math.max(0, Math.min(32, Number(cells.value))) : 0
    readonly property real cellVoltagesMean: cellCount && cellVoltageSum.valid ? Number(cellVoltageSum.value) / cellCount : NaN
    readonly property real cellVoltageDiffThreshold: isNaN(cellVoltagesMean) ? NaN : cellVoltagesMean * 0.05

    PluginLabel { id: overviewTitleLabel; visible: false; text: qsTrId("dbus_serialbattery_overview") }
    PluginLabel { id: cellLabelMeasure; visible: false; text: qsTrId("dbus_serialbattery_cell_voltages_cells").arg(29).arg(32) }
    readonly property real overviewLabelWidth: Math.max(overviewTitleLabel.implicitWidth, cellLabelMeasure.implicitWidth)

    // Upstream Flow widths and measured title column. The public list wrapper
    // supplies the theme background, page margins, focus and scrolling.
    readonly property int gap: width >= 960 ? 16 : 12
    component Caption: Text {
        width: parent.width
        horizontalAlignment: Text.AlignHCenter
        font.family: PluginPalette.font_family
        font.pixelSize: 16
        fontSizeMode: Text.HorizontalFit
        minimumPixelSize: 12
        height: 20
        verticalAlignment: Text.AlignVCenter
        color: PluginPalette.color_font_secondary
        elide: Text.ElideRight
    }
    component Reading: PluginQuantityLabel {
        width: parent.width
        horizontalAlignment: Text.AlignHCenter
        fontSize: 22
    }
    component MetricRow: PluginListSetting {
        id: group
        required property string heading
        required property int wideColumns
        required property int narrowColumns
        default property alias fields: contentRowOverview.data
        readonly property real available: contentRowOverview.width
        readonly property int columns: available <= 0 || (available - root.gap * (wideColumns - 1)) / wideColumns >= 80
                                      ? wideColumns : narrowColumns
        readonly property real columnWidth: Math.max(0, Math.floor((available - root.gap * (columns - 1)) / columns))
        content: Item {
            width: parent ? parent.width : 0
            readonly property bool stacked: width < root.overviewLabelWidth + root.gap + group.narrowColumns * 80 + (group.narrowColumns - 1) * root.gap
            // The upstream list uses half the usual vertical padding.
            height: Math.max(titleLabel.implicitHeight, contentRowOverview.implicitHeight) + (stacked ? titleLabel.implicitHeight : 0) - root.gap
            PluginLabel {
                id: titleLabel
                text: group.heading
                width: parent.stacked ? parent.width : root.overviewLabelWidth
                y: parent.stacked ? -root.gap / 2 : (parent.height - height) / 2
                elide: Text.ElideRight
            }
            Flow {
                id: contentRowOverview
                x: parent.stacked ? 0 : root.overviewLabelWidth + root.gap
                width: Math.max(0, parent.width - x)
                y: (parent.stacked ? titleLabel.implicitHeight : 0) - root.gap / 2
                spacing: root.gap
            }
        }
    }

    component CellRow: MetricRow {
        id: cellListItem
        required property int firstCell
        preferredVisible: root.cellCount >= firstCell
        heading: qsTrId("dbus_serialbattery_cell_voltages_cells").arg(firstCell).arg(firstCell + 3)
        wideColumns: 4
        narrowColumns: 2
        Repeater {
            model: cellListItem.preferredVisible ? 4 : 0
            delegate: Column {
                id: slot
                required property int index
                width: cellListItem.columnWidth
                readonly property int cell: cellListItem.firstCell + index
                readonly property bool present: cell <= root.cellCount
                readonly property real voltage: present && cellVoltageRef.valid ? Number(cellVoltageRef.value) : NaN
                readonly property real cellVoltageMeanDiff: voltage - root.cellVoltagesMean
                PluginDataItem {
                    id: cellVoltageRef
                    uid: slot.present ? root.serviceUid + "/Voltages/Cell" + slot.cell : ""
                }
                Reading {
                    value: slot.voltage
                    unit: PluginUnit.Volt_DC
                    decimals: 3
                    opacity: slot.present ? 1 : 0
                    valueColor: !cellVoltageMin.valid || !cellVoltageMax.valid || cellVoltageMin.value === cellVoltageMax.value
                                ? PluginPalette.color_font_primary
                                : slot.voltage === cellVoltageMin.value ? PluginPalette.color_info
                                : slot.voltage === cellVoltageMax.value ? PluginPalette.color_critical : PluginPalette.color_font_primary
                }
                Caption {
                    text: isNaN(slot.cellVoltageMeanDiff) ? "" : "Ø " + (slot.cellVoltageMeanDiff > 0 ? "+" : "") + slot.cellVoltageMeanDiff.toFixed(3) + " V"
                    color: slot.cellVoltageMeanDiff > root.cellVoltageDiffThreshold ? PluginPalette.color_critical
                           : slot.cellVoltageMeanDiff < -root.cellVoltageDiffThreshold ? PluginPalette.color_info : PluginPalette.color_font_secondary
                }
            }
        }
    }

    PluginItemListView {
        MetricRow {
            id: overview
            heading: overviewTitleLabel.text
            wideColumns: 5
            narrowColumns: 2
            Column {
                width: overview.columnWidth
                Reading {
                    value: cellVoltageSum.valid ? cellVoltageSum.value : NaN
                    unit: PluginUnit.Volt_DC
                    decimals: 2
                }
                Caption { text: qsTrId("dbus_serialbattery_cell_voltages_sum") }
            }
            Column {
                width: overview.columnWidth
                Reading {
                    value: root.cellVoltagesMean
                    unit: PluginUnit.Volt_DC
                    decimals: 3
                }
                Caption { text: "Ø " + qsTrId("dbus_serialbattery_cell_voltages_mean") }
            }
            Column {
                width: overview.columnWidth
                Reading {
                    value: cellVoltageMin.valid ? cellVoltageMin.value : NaN
                    unit: PluginUnit.Volt_DC
                    decimals: 3
                }
                Caption { text: qsTrId("dbus_serialbattery_cell_voltages_min") }
            }
            Column {
                width: overview.columnWidth
                Reading {
                    value: cellVoltageMax.valid ? cellVoltageMax.value : NaN
                    unit: PluginUnit.Volt_DC
                    decimals: 3
                }
                Caption { text: qsTrId("dbus_serialbattery_cell_voltages_max") }
            }
            Column {
                width: overview.columnWidth
                Reading {
                    value: cellVoltageDiff.valid ? cellVoltageDiff.value : NaN
                    unit: PluginUnit.Volt_DC
                    decimals: 3
                }
                Caption { text: qsTrId("dbus_serialbattery_cell_voltages_diff") }
            }
        }
        CellRow { firstCell: 1 }
        CellRow { firstCell: 5 }
        CellRow { firstCell: 9 }
        CellRow { firstCell: 13 }
        CellRow { firstCell: 17 }
        CellRow { firstCell: 21 }
        CellRow { firstCell: 25 }
        CellRow { firstCell: 29 }
    }
}
