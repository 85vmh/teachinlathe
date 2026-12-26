// ThreadPickedUpBox.qml — a Thread Repair's thread, picked up, over its
// canvas where the tool box is on the page it was picked up on: "Thread
// Picked Up with T3", in the tool box's colours; tapped (clicked), back to
// that page.
import QtQuick
import QtQuick.Layouts
import theme

CanvasBox {
    id: root

    // the tool it was picked up with
    property int toolNo: 0
    // as tall as the row it is lined up with - the canvas's view buttons
    property real rowHeight: 0
    // the tool box's colour (ToolBox)
    property color insertColor: "#e5a93b"
    readonly property real fillStrength: 0.4

    accent: insertColor
    color: Qt.tint(Theme.surface, Qt.rgba(insertColor.r, insertColor.g, insertColor.b, fillStrength))
    height: Math.max(implicitHeight, rowHeight)

    Text {
        Layout.preferredHeight: root.rowHeight > 0 ? root.rowHeight - 2 * Theme.spacing : -1
        verticalAlignment: Text.AlignVCenter
        textFormat: Text.StyledText
        font.pixelSize: Theme.fontLarge
        color: Theme.foregroundStrong
        text: "<b>Thread Picked Up</b> with <b>T" + root.toolNo + "</b>"
    }
}
