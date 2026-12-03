import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Dialog {
    id: root
    title: "Fleet Simulation"
    modal: true
    anchors.centerIn: parent
    width: Math.min(parent.width - 24, 1020)
    height: Math.min(parent.height - 24, 640)
    padding: 18

    property var scenarioData: ({})
    property int stepIndex: 0
    readonly property var frames: scenarioData.frames || []
    readonly property var current: frames[stepIndex] || ({})
    readonly property bool hasNext: stepIndex + 1 < frames.length

    function selectScenario() {
        playback.stop()
        stepIndex = 0
        scenarioData = fleetSimulation.scenario(chooser.currentText)
    }

    function nextStep() {
        if (hasNext)
            stepIndex++
        if (!hasNext)
            playback.stop()
    }

    onOpened: selectScenario()
    onClosed: playback.stop()

    Timer {
        id: playback
        interval: 1800
        repeat: true
        onTriggered: root.nextStep()
    }

    background: Rectangle { color: "#161F29"; border.color: "#40566B"; radius: 14 }
    header: RowLayout {
        spacing: 8
        Text {
            Layout.fillWidth: true
            Layout.leftMargin: 18
            text: root.title
            color: "#F8FAFC"; font.pixelSize: 22; font.bold: true
        }
        ActionButton {
            Layout.margins: 10
            text: "Close"; tone: "neutral"
            onClicked: root.close()
        }
    }

    contentItem: ColumnLayout {
        spacing: 10

        RowLayout {
            Layout.fillWidth: true
            ComboBox {
                id: chooser
                Layout.fillWidth: true
                model: ["Truck Capacity", "Road Closure", "Event-Day Demand", "Truck Breakdown"]
                onActivated: root.selectScenario()
            }
            ActionButton {
                text: "Restart"; tone: "neutral"
                onClicked: root.selectScenario()
            }
            ActionButton {
                text: playback.running ? "Pause" : "Play"
                enabled: root.hasNext
                onClicked: {
                    if (playback.running)
                        playback.stop()
                    else
                        playback.start()
                }
            }
            ActionButton {
                text: "Next Step"; tone: "neutral"; enabled: root.hasNext
                onClicked: {
                    playback.stop()
                    root.nextStep()
                }
            }
        }

        Text {
            Layout.fillWidth: true
            text: "Step " + (root.stepIndex + 1) + " of " + root.frames.length + " · " + (root.current.event || "")
            color: "#F8FAFC"; font.bold: true; font.pixelSize: 15
            wrapMode: Text.WordWrap
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 14

            Rectangle {
                id: streetMap
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.preferredWidth: 520
                radius: 10
                color: "#152733"
                border.color: "#314652"
                clip: true
                readonly property var nodes: root.scenarioData.nodes || []

                function point(name) {
                    var node = nodes.find(function(item) { return item.name === name })
                    if (!node)
                        return Qt.point(0, 0)
                    return Qt.point(width * (0.17 + node.x * 0.33), height * (0.19 + node.y * 0.3))
                }

                function alongRoute(edge) {
                    var path = root.current.path || []
                    for (var i = 1; i < path.length; ++i) {
                        if ((path[i - 1] === edge[0] && path[i] === edge[1])
                                || (path[i - 1] === edge[1] && path[i] === edge[0]))
                            return true
                    }
                    return false
                }

                Repeater {
                    model: root.scenarioData.roads || []
                    Rectangle {
                        required property var modelData
                        readonly property point start: streetMap.point(modelData[0])
                        readonly property point end: streetMap.point(modelData[1])
                        readonly property bool closed: (root.current.closed || []).join("|") === modelData.join("|")
                        readonly property bool activeRoad: streetMap.alongRoute(modelData)
                        x: start.x
                        y: start.y - height / 2
                        width: Math.hypot(end.x - start.x, end.y - start.y)
                        height: activeRoad || closed ? 5 : 2
                        rotation: Math.atan2(end.y - start.y, end.x - start.x) * 180 / Math.PI
                        transformOrigin: Item.Left
                        color: closed ? "#FB7185" : activeRoad ? "#60A5FA" : "#526675"
                    }
                }

                Repeater {
                    model: streetMap.nodes
                    Item {
                        id: stop
                        required property var modelData
                        x: streetMap.point(modelData.name).x
                        y: streetMap.point(modelData.name).y
                        readonly property var trucks: root.current.trucks || ({})
                        readonly property string truckNames: Object.keys(trucks).filter(function(name) {
                            return stop.trucks[name] === stop.modelData.name
                        }).join(", ")

                        Rectangle {
                            x: -5; y: -5; width: 10; height: 10; radius: 5
                            color: stop.modelData.stop ? "#34D399" : "#8CA3B4"
                        }
                        Text {
                            y: 8; anchors.horizontalCenter: parent.horizontalCenter
                            text: stop.modelData.name
                            color: "#E2E8F0"; font.pixelSize: 11; font.bold: stop.modelData.stop
                        }
                        Text {
                            y: -27; anchors.horizontalCenter: parent.horizontalCenter
                            visible: stop.truckNames.length > 0
                            text: "Truck " + stop.truckNames
                            color: "#FBBF24"; font.pixelSize: 11; font.bold: true
                        }
                    }
                }

                Text {
                    anchors.bottom: parent.bottom
                    anchors.horizontalCenter: parent.horizontalCenter
                    anchors.bottomMargin: 12
                    text: "Simulated streets · Blue route · Red closure"
                    color: "#AFC2D0"; font.pixelSize: 11
                }
            }

            ScrollView {
                Layout.preferredWidth: 310
                Layout.minimumWidth: 180
                Layout.fillHeight: true
                clip: true
                contentWidth: availableWidth

                ColumnLayout {
                    width: parent.width
                    spacing: 8
                    Repeater {
                        model: root.current.details || []
                        Text {
                            required property string modelData
                            Layout.fillWidth: true
                            text: modelData
                            color: "#93C5FD"; font.pixelSize: 12; wrapMode: Text.WordWrap
                        }
                    }
                    Text { text: "Pickup status"; color: "#F8FAFC"; font.bold: true }
                    Repeater {
                        model: root.current.jobs || []
                        Text {
                            required property var modelData
                            Layout.fillWidth: true
                            text: modelData.station + " · " + modelData.status
                            color: "#D2DEE9"; font.pixelSize: 12; wrapMode: Text.WordWrap
                        }
                    }
                    Text {
                        visible: root.stepIndex > 0
                        text: "Earlier events"; color: "#F8FAFC"; font.bold: true
                    }
                    Repeater {
                        model: root.frames.slice(0, root.stepIndex)
                        Text {
                            required property var modelData
                            Layout.fillWidth: true
                            text: modelData.event
                            color: "#A4B7C8"; font.pixelSize: 11; wrapMode: Text.WordWrap
                        }
                    }
                }
            }
        }

        Text {
            Layout.fillWidth: true
            text: "Fleet runs use sample trucks, pickups, and tickets for repeatable demos."
            color: "#A4B7C8"; font.pixelSize: 11; wrapMode: Text.WordWrap
        }
    }
}
