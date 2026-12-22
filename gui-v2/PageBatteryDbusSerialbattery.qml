import QtQuick
import Victron.GuiPlugins

PluginDevicePage {
    id: root
    title: qsTrId("dbus_serialbattery_general_title")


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

    PluginDataItem { id: total; uid: root.serviceUid + "/Voltages/Sum" }
    PluginDataItem { id: sensor1; uid: root.serviceUid + "/System/Temperature1Name" }
    PluginDataItem { id: sensor2; uid: root.serviceUid + "/System/Temperature2Name" }
    readonly property int rowHeight: Math.max(52, Math.floor((height + gap) / 5) - gap)
    readonly property var groups: [
        [qsTrId("dbus_serialbattery_overview"), [
            ["Current", "/Dc/0/Current", "A", 2],
            [qsTrId("dbus_serialbattery_general_current_avg"), "/CurrentAvg", "A", 2],
            ["Voltage", "/Dc/0/Voltage", "V", 2],
            [qsTrId("dbus_serialbattery_general_cell_max"), "/System/MaxCellVoltage", "V", 3],
            [qsTrId("dbus_serialbattery_general_cell_min"), "/System/MinCellVoltage", "V", 3],
            [qsTrId("dbus_serialbattery_general_soc"), "/Soc", "%", 1]
        ]],
        [qsTrId("dbus_serialbattery_general_temperatures"), [
            ["Battery", "/Dc/0/Temperature", "°C", 1],
            [qsTrId("dbus_serialbattery_general_mosfet"), "/System/MOSTemperature", "°C", 1],
            [sensor1.valid && sensor1.value ? sensor1.value : qsTrId("dbus_serialbattery_general_temp1"), "/System/Temperature1", "°C", 1],
            [sensor2.valid && sensor2.value ? sensor2.value : qsTrId("dbus_serialbattery_general_temp2"), "/System/Temperature2", "°C", 1]
        ]],
        [qsTrId("dbus_serialbattery_general_allow_to"), [
            [qsTrId("dbus_serialbattery_general_charge"), "/Io/AllowToCharge", "allow"],
            [qsTrId("dbus_serialbattery_general_discharge"), "/Io/AllowToDischarge", "allow"]
        ]],
        ["Battery", [
            ["Power", "/Dc/0/Power", "W", 1],
            ["Remaining", "/Capacity", "Ah", 1],
            ["Installed", "/InstalledCapacity", "Ah", 1],
            ["Consumed", "/ConsumedAmphours", "Ah", 1],
            ["Cycles", "/History/ChargeCycles", "", 0]
        ]]
    ]

    Flickable {
        anchors.fill: parent
        clip: true
        contentHeight: alarmRow.y + alarmRow.height
        interactive: contentHeight > height
        boundsBehavior: Flickable.StopAtBounds
        Repeater {
            model: root.groups
            delegate: Rectangle {
                id: row
                required property int index
                required property var modelData
                width: root.width
                height: root.rowHeight
                y: index * (height + root.gap)
                radius: 7
                color: root.surface
                Caption {
                    x: 10
                    width: root.labelWidth - 14
                    height: parent.height
                    horizontalAlignment: Text.AlignLeft
                    font.pixelSize: 18
                    text: row.modelData[0]
                }
                Repeater {
                    model: row.modelData[1]
                    delegate: Item {
                        id: slot
                        required property int index
                        required property var modelData
                        width: (row.width - root.labelWidth) / row.modelData[1].length
                        height: row.height
                        x: root.labelWidth + index * width
                        PluginDataItem { id: metric; uid: root.serviceUid + slot.modelData[1] }
                        readonly property bool permission: modelData[2] === "allow"
                        Caption {
                            width: parent.width - 4
                            height: parent.height * 0.55
                            verticalAlignment: Text.AlignBottom
                            color: slot.permission && metric.valid && Number(metric.value) === 0 ? root.critical : root.primary
                            text: {
                                const field = slot.modelData
                                const item = field[1] === "/Dc/0/Voltage" && total.valid ? total : metric
                                if (!item.valid || !isFinite(Number(item.value))) return "—"
                                if (slot.permission) return ["No", "Yes"][Number(item.value)] ?? "—"
                                return Number(item.value).toFixed(field[3]) + (field[2] ? " " + field[2] : "")
                            }
                        }
                        Caption {
                            width: parent.width - 4
                            y: parent.height * 0.55
                            height: parent.height - y
                            verticalAlignment: Text.AlignTop
                            font.pixelSize: 15
                            color: root.secondary
                            text: slot.modelData[0]
                        }
                    }
                }
            }
        }
        Rectangle {
            id: alarmRow
            width: root.width
            y: root.groups.length * (root.rowHeight + root.gap)
            height: Math.max(root.rowHeight, alarmText.implicitHeight + 12)
            color: root.surface
            radius: 7
            Caption {
                x: 10
                width: root.labelWidth - 14
                height: parent.height
                horizontalAlignment: Text.AlignLeft
                font.pixelSize: 18
                text: "Alarms"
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
            Text {
                id: alarmText
                x: root.labelWidth
                width: parent.width - x - 8
                anchors.verticalCenter: parent.verticalCenter
                wrapMode: Text.WordWrap
                font.pixelSize: 17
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
                    if (missing || !alarms.count) active.push("Data incomplete")
                    return [active.join("   ·   ") || "OK", worst]
                }
                text: status[0]
                color: status[1] >= 2 ? root.critical : status[1] === 1 ? "#efa336" : root.primary
            }
        }
    }
}
