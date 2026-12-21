import QtQuick
import Victron.GuiPlugins

PluginDevicePage {
    id: root
    title: qsTrId("dbus_serialbattery_general_title")

    PluginModelListView {
        model: [
            ["State of charge", "/Soc", "%", 1],
            ["Voltage", "/Dc/0/Voltage", "V", 2],
            ["Current", "/Dc/0/Current", "A", 2],
            ["Average current", "/CurrentAvg", "A", 2],
            ["Power", "/Dc/0/Power", "W", 1],
            ["Remaining capacity", "/Capacity", "Ah", 1],
            ["Installed capacity", "/InstalledCapacity", "Ah", 1],
            ["Consumed", "/ConsumedAmphours", "Ah", 1],
            ["Cycles", "/History/ChargeCycles", "", 0],
            ["Battery", "/Dc/0/Temperature", "°C", 1],
            ["Temperature 1", "/System/Temperature1", "°C", 1],
            ["Temperature 2", "/System/Temperature2", "°C", 1],
            ["MOSFET", "/System/MOSTemperature", "°C", 1],
            ["Allow charging", "/Io/AllowToCharge", "allow"],
            ["Allow discharging", "/Io/AllowToDischarge", "allow"],
            ["Bms Cable", "/Alarms/BmsCable", "alarm"],
            ["High Voltage", "/Alarms/HighVoltage", "alarm"],
            ["Low Voltage", "/Alarms/LowVoltage", "alarm"],
            ["High Cell Voltage", "/Alarms/HighCellVoltage", "alarm"],
            ["Low Cell Voltage", "/Alarms/LowCellVoltage", "alarm"],
            ["Cell Imbalance", "/Alarms/CellImbalance", "alarm"],
            ["High Internal Temperature", "/Alarms/HighInternalTemperature", "alarm"],
            ["Battery Temperature Sensor", "/Alarms/BatteryTemperatureSensor", "alarm"],
            ["Internal Failure", "/Alarms/InternalFailure", "alarm"],
            ["Low Soc", "/Alarms/LowSoc", "alarm"],
            ["High Charge Current", "/Alarms/HighChargeCurrent", "alarm"],
            ["High Discharge Current", "/Alarms/HighDischargeCurrent", "alarm"],
            ["High Charge Temperature", "/Alarms/HighChargeTemperature", "alarm"],
            ["Low Charge Temperature", "/Alarms/LowChargeTemperature", "alarm"],
            ["High Temperature", "/Alarms/HighTemperature", "alarm"],
            ["Low Temperature", "/Alarms/LowTemperature", "alarm"]
        ]
        delegate: PluginListText {
            required property var modelData
            text: modelData[0]
            dataItem.uid: root.serviceUid + modelData[1]
            secondaryText: {
                if (!dataItem.valid) return "—"
                const value = Number(dataItem.value)
                if (modelData[2] === "alarm") return ["OK", "Warning", "Alarm"][value] ?? "—"
                if (modelData[2] === "allow") return ["No", "Yes"][value] ?? "—"
                return isFinite(value) ? value.toFixed(modelData[3]) + " " + modelData[2] : "—"
            }
        }
    }
}
