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

    //% "dbus-serialbattery - General"
    title: qsTrId("dbus_serialbattery_general_title")

    readonly property bool german: Qt.uiLanguage.toLowerCase().startsWith("de")
    PluginDataItem { id: currentItem; uid: root.serviceUid + "/Dc/0/Current" }
    PluginDataItem { id: voltageItem; uid: root.serviceUid + "/Dc/0/Voltage" }
    PluginDataItem { id: currentAvgItem; uid: root.serviceUid + "/CurrentAvg" }
    PluginDataItem { id: cellSumItem; uid: root.serviceUid + "/Voltages/Sum" }
    PluginDataItem { id: cellMinItem; uid: root.serviceUid + "/System/MinCellVoltage" }
    PluginDataItem { id: cellMaxItem; uid: root.serviceUid + "/System/MaxCellVoltage" }
    PluginDataItem { id: socItem; uid: root.serviceUid + "/Soc" }
    PluginDataItem { id: temperatureItem; uid: root.serviceUid + "/Dc/0/Temperature" }
    PluginDataItem { id: temperatureMosItem; uid: root.serviceUid + "/System/MOSTemperature" }
    PluginDataItem { id: temperature1Item; uid: root.serviceUid + "/System/Temperature1" }
    PluginDataItem { id: temperature1NameItem; uid: root.serviceUid + "/System/Temperature1Name" }
    PluginDataItem { id: temperature2Item; uid: root.serviceUid + "/System/Temperature2" }
    PluginDataItem { id: temperature2NameItem; uid: root.serviceUid + "/System/Temperature2Name" }
    PluginDataItem { id: temperature3Item; uid: root.serviceUid + "/System/Temperature3" }
    PluginDataItem { id: temperature3NameItem; uid: root.serviceUid + "/System/Temperature3Name" }
    PluginDataItem { id: temperature4Item; uid: root.serviceUid + "/System/Temperature4" }
    PluginDataItem { id: temperature4NameItem; uid: root.serviceUid + "/System/Temperature4Name" }
    PluginDataItem { id: allowToChargeItem; uid: root.serviceUid + "/Io/AllowToCharge" }
    PluginDataItem { id: allowToDischargeItem; uid: root.serviceUid + "/Io/AllowToDischarge" }

    PluginDataItem { id: highAlarm; uid: root.serviceUid + "/Alarms/HighCellVoltage" }
    PluginDataItem { id: lowAlarm; uid: root.serviceUid + "/Alarms/LowCellVoltage" }
    PluginDataItem { id: socAlarm; uid: root.serviceUid + "/Alarms/LowSoc" }
    PluginLabel { id: overviewTitleLabel; visible: false; text: qsTrId("dbus_serialbattery_overview") }
    PluginLabel { id: temperaturesTitleLabel; visible: false; text: qsTrId("dbus_serialbattery_general_temperatures") }
    PluginLabel { id: allowToTitleLabel; visible: false; text: qsTrId("dbus_serialbattery_general_allow_to") }
    readonly property real overviewLabelWidth: Math.max(overviewTitleLabel.implicitWidth, temperaturesTitleLabel.implicitWidth, allowToTitleLabel.implicitWidth)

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

    component Temperature: Column {
        id: temp
        required property var sensor
        required property string caption
        width: temperatures.columnWidth
        Row {
            anchors.horizontalCenter: parent.horizontalCenter
            PluginLabel { fontSize: 22; text: temp.sensor.valid ? Number(temp.sensor.value).toFixed(1) : "--" }
            PluginLabel { fontSize: 22; text: "°C"; color: PluginPalette.color_font_secondary }
        }
        Caption { text: temp.caption }
    }
    component Permission: Column {
        id: permission
        required property var sourceItem
        required property string caption
        width: permissions.columnWidth
        PluginLabel {
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            fontSize: 22
            text: !permission.sourceItem.valid ? "--" : permission.sourceItem.value ? PluginWords.yes : PluginWords.no
            color: permission.sourceItem.valid && !permission.sourceItem.value ? "#BF4845" : PluginPalette.color_font_primary
        }
        Caption { text: permission.caption }
    }

    Repeater {
        id: alarms
        model: [
            ["Bms Cable", "/Alarms/BmsCable"],
            ["High Voltage", "/Alarms/HighVoltage"],
            ["Low Voltage", "/Alarms/LowVoltage"],
            ["High Cell Voltage", "/Alarms/HighCellVoltage"],
            ["Low Cell Voltage", "/Alarms/LowCellVoltage"],
            ["Cell Imbalance", "/Alarms/CellImbalance"],
            ["High Internal Temperature", "/Alarms/HighInternalTemperature"],
            ["Battery Temperature Sensor", "/Alarms/BatteryTemperatureSensor"],
            ["Internal Failure", "/Alarms/InternalFailure"],
            ["Low Soc", "/Alarms/LowSoc"],
            ["High Charge Current", "/Alarms/HighChargeCurrent"],
            ["High Discharge Current", "/Alarms/HighDischargeCurrent"],
            ["High Charge Temperature", "/Alarms/HighChargeTemperature"],
            ["Low Charge Temperature", "/Alarms/LowChargeTemperature"],
            ["High Temperature", "/Alarms/HighTemperature"],
            ["Low Temperature", "/Alarms/LowTemperature"]
        ]
        delegate: Item {
            required property var modelData
            id: alarmSlot
            PluginDataItem { id: alarm; uid: root.serviceUid + alarmSlot.modelData[1] }
            readonly property int level: alarm.valid ? Number(alarm.value) : -1
        }
    }
    readonly property var status: {
        const active = []
        let missing = false
        let worst = 0
        for (let i = 0; i < alarms.count; ++i) {
            const item = alarms.itemAt(i)
            if (!item || item.level < 0) { missing = true; continue }
            if (item.level > 0) active.push((item.level === 1 ? "Warning: " : "Alarm: ") + item.modelData[0])
            worst = Math.max(worst, item.level)
        }
        if (missing || !alarms.count) active.push((root.german ? "Daten fehlen" : "Data incomplete"))
        active.sort()
        return [active.join(", "), worst]
    }

    PluginItemListView {
        MetricRow {
            id: overview
            heading: overviewTitleLabel.text
            wideColumns: 6
            narrowColumns: 3
            Column {
                width: overview.columnWidth
                Reading {
                    value: currentItem.valid ? currentItem.value : NaN
                    unit: PluginUnit.Amp
                    decimals: 2
                }
                Caption { text: PluginWords.current_amps }
            }
            Column {
                width: overview.columnWidth
                Reading {
                    value: currentAvgItem.valid ? currentAvgItem.value : NaN
                    unit: PluginUnit.Amp
                    decimals: 2
                }
                Caption { text: qsTrId("dbus_serialbattery_general_current_avg") }
            }
            Column {
                width: overview.columnWidth
                Reading {
                    value: cellSumItem.valid ? cellSumItem.value : voltageItem.valid ? voltageItem.value : NaN
                    unit: PluginUnit.Volt_DC
                    decimals: 2
                }
                Caption { text: PluginWords.voltage }
            }
            Column {
                width: overview.columnWidth
                Reading {
                    value: cellMaxItem.valid ? cellMaxItem.value : NaN
                    unit: PluginUnit.Volt_DC
                    decimals: 3
                    valueColor: highAlarm.valid && highAlarm.value > 0 ? "#BF4845" : PluginPalette.color_font_primary
                }
                Caption { text: qsTrId("dbus_serialbattery_general_cell_max") }
            }
            Column {
                width: overview.columnWidth
                Reading {
                    value: cellMinItem.valid ? cellMinItem.value : NaN
                    unit: PluginUnit.Volt_DC
                    decimals: 3
                    valueColor: lowAlarm.valid && lowAlarm.value > 0 ? "#BF4845" : PluginPalette.color_font_primary
                }
                Caption { text: qsTrId("dbus_serialbattery_general_cell_min") }
            }
            Column {
                width: overview.columnWidth
                Reading {
                    value: socItem.valid ? socItem.value : NaN
                    unit: PluginUnit.Percentage
                    decimals: 3
                    valueColor: socAlarm.valid && socAlarm.value > 0 ? "#BF4845" : PluginPalette.color_font_primary
                }
                Caption { text: qsTrId("dbus_serialbattery_general_soc") }
            }
        }
        MetricRow {
            id: temperatures
            heading: temperaturesTitleLabel.text
            wideColumns: 6
            narrowColumns: 3
            Temperature { sensor: temperatureItem; caption: PluginWords.battery }
            Temperature { sensor: temperatureMosItem; caption: qsTrId("dbus_serialbattery_general_mosfet") }
            Temperature {
                sensor: temperature1Item
                caption: temperature1NameItem.valid && temperature1NameItem.value ? temperature1NameItem.value : qsTrId("dbus_serialbattery_general_temp1")
            }
            Temperature {
                sensor: temperature2Item
                caption: temperature2NameItem.valid && temperature2NameItem.value ? temperature2NameItem.value : qsTrId("dbus_serialbattery_general_temp2")
            }
            Temperature {
                sensor: temperature3Item
                caption: temperature3NameItem.valid && temperature3NameItem.value ? temperature3NameItem.value : qsTrId("dbus_serialbattery_general_temp3")
            }
            Temperature {
                sensor: temperature4Item
                caption: temperature4NameItem.valid && temperature4NameItem.value ? temperature4NameItem.value : qsTrId("dbus_serialbattery_general_temp4")
            }
        }
        MetricRow {
            id: permissions
            preferredVisible: allowToChargeItem.valid || allowToDischargeItem.valid
            heading: allowToTitleLabel.text
            wideColumns: 2
            narrowColumns: 2
            Permission { sourceItem: allowToChargeItem; caption: qsTrId("dbus_serialbattery_general_charge") }
            Permission { sourceItem: allowToDischargeItem; caption: qsTrId("dbus_serialbattery_general_discharge") }
        }
        PluginListSetting {
            text: PluginWords.alarms
            preferredVisible: root.status[0].length > 0
            PluginLabel {
                width: Math.max(120, root.width * 0.60)
                wrapMode: Text.WordWrap
                horizontalAlignment: Text.AlignRight
                text: root.status[0]
                color: root.status[1] >= 2 ? PluginPalette.color_critical : PluginPalette.color_warning
            }
        }
        MetricRow {
            id: battery
            heading: PluginWords.battery
            wideColumns: 5
            narrowColumns: 2
            Column {
                width: battery.columnWidth
                Reading { dataItem.uid: root.serviceUid + "/Dc/0/Power"; unit: PluginUnit.Watt; decimals: 1 }
                Caption { text: PluginWords.power_watts }
            }
            Column {
                width: battery.columnWidth
                Reading { dataItem.uid: root.serviceUid + "/Capacity"; unit: PluginUnit.AmpHour; decimals: 1 }
                Caption { text: (root.german ? "Verbleibend" : "Remaining") }
            }
            Column {
                width: battery.columnWidth
                Reading { dataItem.uid: root.serviceUid + "/InstalledCapacity"; unit: PluginUnit.AmpHour; decimals: 1 }
                Caption { text: (root.german ? "Nennkapazität" : "Installed") }
            }
            Column {
                width: battery.columnWidth
                Reading { dataItem.uid: root.serviceUid + "/ConsumedAmphours"; unit: PluginUnit.AmpHour; decimals: 1 }
                Caption { text: (root.german ? "Verbraucht" : "Consumed") }
            }
            Column {
                width: battery.columnWidth
                Reading { dataItem.uid: root.serviceUid + "/History/ChargeCycles"; unit: PluginUnit.None; decimals: 0 }
                Caption { text: (root.german ? "Zyklen" : "Cycles") }
            }
        }
        PluginSettingsListHeader { text: qsTrId("dbus_serialbattery_general_support") }
        PluginListButton {
            text: qsTrId("dbus_serialbattery_general_how_to_troubleshoot")
            secondaryText: (root.german ? "Link öffnen ↗" : "Open link ↗")
            writeAccessLevel: PluginAccessLevel.User
            onClicked: Qt.openUrlExternally("https://mr-manuel.github.io/venus-os_dbus-serialbattery_docs/troubleshoot/")
        }
        PluginListButton {
            text: qsTrId("dbus_serialbattery_general_faq")
            secondaryText: (root.german ? "Link öffnen ↗" : "Open link ↗")
            writeAccessLevel: PluginAccessLevel.User
            onClicked: Qt.openUrlExternally("https://mr-manuel.github.io/venus-os_dbus-serialbattery_docs/faq/")
        }
        PluginListButton {
            text: qsTrId("dbus_serialbattery_general_github")
            secondaryText: (root.german ? "Link öffnen ↗" : "Open link ↗")
            writeAccessLevel: PluginAccessLevel.User
            onClicked: Qt.openUrlExternally("https://github.com/mr-manuel/venus-os_dbus-serialbattery/")
        }
    }
}
