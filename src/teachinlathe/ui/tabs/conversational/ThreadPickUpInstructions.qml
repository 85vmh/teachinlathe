// ThreadPickUpInstructions.qml — what to do on a Thread Repair's first page:
// "Pickup the existing thread", then why the thread cannot be picked up now
// (in red, a caption under it) or, when it can, the two steps - the first
// green from when the insert starts in, the second red or green as the
// groove is.
// It shows what it is given.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import theme
import TeachInLathe

ColumnLayout {
    id: root

    // the Thread Repair's editor: its pickUpRefusal and the tools' numbers
    required property var editor
    // the picture's: the insert on its way in, its tip in the groove, and
    // the groove's colour then (ThreadPickUpCanvas)
    property bool infeedStarted: false
    property bool tipIn: false
    property color grooveColor: "transparent"

    readonly property bool canPickUp: editor.pickUpRefusal === ThreadPickUp.CanPickUp
    readonly property string mounted: editor.loadedToolNo > 0 ? "T" + editor.loadedToolNo : "no tool"
    // why it cannot be picked up, and the caption under it ("" for none)
    readonly property string reason: {
        switch (editor.pickUpRefusal) {
        case ThreadPickUp.NoTool:
            return editor.loadedToolNo > 0 && !editor.loadedToolIsThreading
                ? "The current mounted tool " + mounted + " is not a threading tool"
                : "Select the threading tool"
        case ThreadPickUp.WrongTool:
            return "The current mounted tool is " + mounted + ", please load T" + editor.operationToolNo
        case ThreadPickUp.SpindleTurning: return "Stop the spindle"
        case ThreadPickUp.AngleNotReferenced: return "The spindle angle is not referenced"
        default: return ""
        }
    }
    readonly property string caption: {
        switch (editor.pickUpRefusal) {
        case ThreadPickUp.NoTool:
        case ThreadPickUp.WrongTool: return "The thread must be picked up with the tool that cuts it"
        case ThreadPickUp.AngleNotReferenced: return "Turn the spindle once, its index has not been seen yet"
        default: return ""
        }
    }
    // the steps' colours: the first green from when the insert starts in, the
    // second the groove's once the tip is in it
    readonly property color firstStepColor: infeedStarted ? Theme.success : Theme.foregroundStrong
    readonly property color secondStepColor: tipIn ? grooveColor : Theme.foregroundStrong

    spacing: Theme.spacingSmall

    Label {
        Layout.alignment: Qt.AlignHCenter
        Layout.bottomMargin: Theme.spacingLarge
        text: "Pickup the existing thread"
        font.pixelSize: Theme.fontPromptTitle
        font.bold: true
        color: Theme.foregroundStrong
    }

    // why it cannot be picked up
    Label {
        Layout.fillWidth: true
        visible: !root.canPickUp
        horizontalAlignment: Text.AlignHCenter
        text: root.reason
        wrapMode: Text.WordWrap
        color: Theme.danger
        font.pixelSize: Theme.fontLarge
        font.bold: true
    }
    Label {
        Layout.fillWidth: true
        visible: !root.canPickUp && root.caption.length > 0
        horizontalAlignment: Text.AlignHCenter
        text: root.caption
        wrapMode: Text.WordWrap
        color: Theme.foregroundMuted
        font.pixelSize: Theme.fontBody
    }

    // the steps, once it can be: a block as wide as its longest line - no
    // wider than this - in the middle under the title, the lines left-aligned
    // in it
    ColumnLayout {
        visible: root.canPickUp
        Layout.alignment: Qt.AlignHCenter
        Layout.maximumWidth: root.width
        spacing: Theme.spacingSmall

        Repeater {
            model: [
                { text: "Using <b>small increments</b>, jog the tip of the tool into an existing thread groove.",
                  color: root.firstStepColor },
                { text: "Jog Left \u2194 Right until the tool tip is in the middle of the thread groove.",
                  color: root.secondStepColor }
            ]
            delegate: RowLayout {
                required property var modelData
                Layout.alignment: Qt.AlignLeft
                spacing: Theme.spacingSmall
                Label {
                    id: bullet
                    Layout.alignment: Qt.AlignTop
                    text: "\u2022"
                    font.pixelSize: Theme.fontLarge
                    color: modelData.color
                }
                Label {
                    // its own width, wrapped only past the block's
                    Layout.maximumWidth: root.width - bullet.implicitWidth - Theme.spacingSmall
                    text: modelData.text
                    textFormat: Text.StyledText
                    wrapMode: Text.WordWrap
                    font.pixelSize: Theme.fontLarge
                    color: modelData.color
                }
            }
        }
    }
}
