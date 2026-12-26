// ThreadPickUpDoneButton.qml — Done, on a Thread Repair's first page: the
// thread picked up where the tool's tip and the spindle are, and on to how it
// is cut. Off while it cannot be picked up (the editor's pickUpRefusal).
import QtQuick
import QtQuick.Controls
import theme
import TeachInLathe

Button {
    id: root

    // the Thread Repair's editor: its pickUpRefusal and pickUp
    required property var editor

    enabled: editor.pickUpRefusal === ThreadPickUp.CanPickUp
    implicitWidth: 180
    implicitHeight: Theme.buttonHeightTouch
    text: "Done"
    font.pixelSize: Theme.fontLarge
    font.bold: true
    onClicked: root.editor.pickUp()
    background: Rectangle {
        radius: Theme.radius
        color: !root.enabled ? Theme.outlineDisabled : root.down ? Theme.accentStrong : Theme.accent
    }
    contentItem: Text {
        text: root.text
        font: root.font
        color: Theme.foregroundOnAccent
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
    }
}
