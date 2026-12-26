// ThreadPickUpMachineBox.qml — where a Thread Repair's thread would be picked
// up now, over its canvas: the tool's tip along Z and the spindle's angle
// past its index - or that the index has not been seen yet, so the angle
// means nothing. What Done keeps.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import theme

CanvasBox {
    id: root

    // the Thread Repair's editor: its liveZ, spindleAngle and angleReferenced
    required property var editor

    accent: "#6a1b9a"

    GridLayout {
        columns: 2
        columnSpacing: Theme.spacing
        rowSpacing: Theme.spacingSmall

        Label { text: "Z"; color: root.accent; font.pixelSize: Theme.fontBody }
        Label {
            Layout.alignment: Qt.AlignRight
            text: Number(root.editor.liveZ).toFixed(3)
            font.pixelSize: Theme.fontLarge; font.bold: true
        }
        Label { text: "Spindle"; color: root.accent; font.pixelSize: Theme.fontBody }
        Label {
            Layout.alignment: Qt.AlignRight
            text: root.editor.angleReferenced ? Number(root.editor.spindleAngle).toFixed(1) + "°" : "not referenced"
            color: root.editor.angleReferenced ? Theme.foregroundStrong : Theme.danger
            font.pixelSize: Theme.fontLarge; font.bold: true
        }
    }
}
