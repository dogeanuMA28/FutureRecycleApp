import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: root
    property var stateData: ({})
    signal collectionRequested(string stationId, string material)
    signal stationRequested(string stationId)
    signal maintenanceRequested()
    readonly property var alerts: stateData.alerts || []
    readonly property int unacknowledged: alerts.filter(function(a){return !a.acknowledged}).length

    ListView {
        id: alertList
        anchors.fill: parent
        clip: true
        spacing: 18
        model: ListModel { id: alertRows }
        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

        function updateAlerts() {
            var wasAtTop = atYBeginning
            var first = indexAt(1, contentY)
            if (first < 0)
                first = indexAt(1, contentY + spacing)
            var anchor = itemAtIndex(first)
            var offset = anchor ? contentY - anchor.y : 0
            var wanted = new Set(root.alerts.map(function(alert) { return alert.id }))
            var anchorId = ""
            if (anchor) {
                // If the visible row clears, prefer the row just below it.
                for (var i = 0; i < alertRows.count; i++) {
                    var nearby = first + i < alertRows.count ? first + i
                                 : alertRows.count - i - 1
                    var id = alertRows.get(nearby).id
                    if (wanted.has(id)) {
                        anchorId = id
                        break
                    }
                }
            }

            for (var oldIndex = alertRows.count - 1; oldIndex >= 0; oldIndex--) {
                if (!wanted.has(alertRows.get(oldIndex).id))
                    alertRows.remove(oldIndex)
            }
            var anchorIndex = -1
            for (var index = 0; index < root.alerts.length; index++) {
                var alert = root.alerts[index]
                var existing = index
                while (existing < alertRows.count && alertRows.get(existing).id !== alert.id)
                    existing++
                if (existing === alertRows.count) {
                    alertRows.insert(index, alert)
                } else {
                    if (existing !== index)
                        alertRows.move(existing, index, 1)
                    var row = alertRows.get(index)
                    if (Object.keys(alert).some(function(key) { return row[key] !== alert[key] }))
                        alertRows.set(index, alert)
                }
                if (alert.id === anchorId)
                    anchorIndex = index
            }

            forceLayout()
            if (wasAtTop) {
                positionViewAtBeginning()
            } else if (anchorIndex >= 0) {
                positionViewAtIndex(anchorIndex, ListView.Beginning)
                var updatedAnchor = itemAtIndex(anchorIndex)
                if (updatedAnchor)
                    contentY = Math.max(originY, Math.min(updatedAnchor.y + offset,
                                        originY + contentHeight - height))
            }
        }

        Component.onCompleted: updateAlerts()
        Connections {
            target: root
            function onAlertsChanged() { alertList.updateAlerts() }
        }

        header: ColumnLayout {
            width: ListView.view.width - 16
            spacing: 18
            RowLayout {
                Layout.fillWidth: true
                Column {
                    spacing: 5
                    Text { text: "Alerts & Notifications"; font.pixelSize: 24; font.bold: true; color: "#F8FAFC" }
                    Text { text: "Actionable issues derived from your station network"; font.pixelSize: 12; color: "#91A5BA" }
                }
                Item { Layout.fillWidth: true }
                Rectangle {
                    width: 148; height: 34; radius: 17; color: root.unacknowledged > 0 ? "#453A26" : "#173B30"
                    Text { anchors.centerIn: parent; text: root.unacknowledged + " NEED ATTENTION"; color: root.unacknowledged ? "#FCD34D" : "#6EE7B7"; font.pixelSize: 10; font.bold: true }
                }
            }
            GridLayout {
                Layout.fillWidth: true; columns: 3; columnSpacing: 12
                MetricCard { label: "ACTIVE ALERTS"; amount: root.alerts.length.toString(); note: "Open conditions"; accent: "#FBBF24" }
                MetricCard { label: "UNACKNOWLEDGED"; amount: root.unacknowledged.toString(); note: "Still needing review"; accent: "#FB7185" }
                MetricCard { label: "ACKNOWLEDGED"; amount: (root.alerts.length - root.unacknowledged).toString(); note: "Remain until resolved"; accent: "#34D399" }
            }
            Rectangle {
                Layout.fillWidth: true; Layout.preferredHeight: 70
                radius: 12; color: "#1B2A34"; border.color: "#304555"
                RowLayout {
                    anchors.fill: parent; anchors.margins: 17; spacing: 14
                    Text { text: "!"; font.pixelSize: 27; font.bold: true; color: "#FBBF24" }
                    Text {
                        Layout.fillWidth: true; wrapMode: Text.WordWrap; font.pixelSize: 12; color: "#C3D0DE"
                        text: "Alerts are generated automatically. Acknowledging an alert marks it as seen; completing a pickup, resolving a ticket, or restoring a station clears the underlying warning."
                    }
                }
            }
            Item { Layout.preferredHeight: 18 }
        }

        delegate: Rectangle {
            id: alertCard
            required property var model
            width: ListView.view.width - 16; height: 134
            radius: 14; color: model.acknowledged ? "#151F29" : "#1C2730"
            border.color: model.acknowledged ? "#304050" : model.severity === "High" ? "#6E5141" : "#62563A"
            ColumnLayout {
                anchors.fill: parent; anchors.margins: 17; spacing: 8
                RowLayout {
                    Layout.fillWidth: true; spacing: 9
                    Text { text: alertCard.model.severity === "High" ? "●" : "!"; color: alertCard.model.severity === "High" ? "#FB7185" : "#FBBF24"; font.pixelSize: 18; font.bold: true }
                    Text { text: alertCard.model.title; color: "#F1F5F9"; font.pixelSize: 15; font.bold: true; Layout.fillWidth: true; elide: Text.ElideRight }
                    Text { text: alertCard.model.acknowledged ? "ACKNOWLEDGED" : alertCard.model.severity.toUpperCase(); color: alertCard.model.acknowledged ? "#94A3B8" : "#FBBF24"; font.pixelSize: 10; font.bold: true }
                }
                Text { text: alertCard.model.stationId + " · " + alertCard.model.stationName + "  /  " + alertCard.model.detail; color: "#9BAFC2"; font.pixelSize: 12; Layout.fillWidth: true; elide: Text.ElideRight }
                RowLayout {
                    Layout.fillWidth: true; spacing: 9
                    Text { text: alertCard.model.type === "fill" ? "CAPACITY ALERT" : alertCard.model.type === "ticket" ? "SERVICE ISSUE" : "STATION STATUS"; color: "#71869B"; font.pixelSize: 10; font.bold: true; Layout.fillWidth: true }
                    ActionButton {
                        visible: !alertCard.model.acknowledged
                        text: "Acknowledge"; tone: "neutral"; implicitWidth: 116
                        onClicked: backend.acknowledgeAlert(alertCard.model.id)
                    }
                    ActionButton {
                        text: alertCard.model.type === "fill" ? "Request Pickup" : alertCard.model.type === "ticket" ? "View Tickets" : "View Station"
                        implicitWidth: 143
                        onClicked: {
                            if (alertCard.model.type === "fill") root.collectionRequested(alertCard.model.stationId, alertCard.model.material)
                            else if (alertCard.model.type === "ticket") root.maintenanceRequested()
                            else root.stationRequested(alertCard.model.stationId)
                        }
                    }
                }
            }
        }

        footer: ColumnLayout {
            width: ListView.view.width - 16
            spacing: 18
            Item { Layout.preferredHeight: 18 }
            Rectangle {
                visible: root.alerts.length === 0
                Layout.fillWidth: true; Layout.preferredHeight: 175
                color: "#173B30"; border.color: "#276148"; radius: 15
                Column {
                    anchors.centerIn: parent; spacing: 12
                    Text { text: "✓"; color: "#6EE7B7"; font.pixelSize: 36; anchors.horizontalCenter: parent.horizontalCenter }
                    Text { text: "All clear — no active alerts"; color: "#E8FFF4"; font.pixelSize: 17; font.bold: true; anchors.horizontalCenter: parent.horizontalCenter }
                    Text { text: "Your network is operating within normal thresholds."; color: "#9BD8B8"; font.pixelSize: 12; anchors.horizontalCenter: parent.horizontalCenter }
                }
            }
            Item { Layout.preferredHeight: 28 }
        }
    }
}
