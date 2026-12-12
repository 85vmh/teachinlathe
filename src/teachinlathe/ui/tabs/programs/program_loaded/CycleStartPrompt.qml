import QtQuick
import QtQuick.Controls
import theme

// "Program Loaded - Press Cycle Start to begin": a toast in the middle of the
// window, a quarter of its height up from the bottom, while the loaded program
// waits for the machine's Cycle Start button - nothing on the screen stands in
// for it. Not modal: the screen goes on taking touches round it. Its type is
// the run prompts' (Tool Change). "Cycle Start" is green, going from one green
// to the other with ``lit`` - the machine's cycle-start LED, which blinks when
// the machine wants it pressed.
Popup {
    id: root

    required property bool lit

    readonly property color unlitColor: "#16a34a"
    readonly property color litColor: "#4ade80"

    parent: Overlay.overlay
    x: parent ? (parent.width - width) / 2 : 0
    y: parent ? parent.height * 0.75 - height / 2 : 0
    modal: false
    focus: false
    closePolicy: Popup.NoAutoClose
    padding: 24
    leftPadding: 50
    rightPadding: 50

    background: Rectangle {
        radius: Theme.radiusLarge
        color: "#cc303030"
    }

    contentItem: Column {
        spacing: Theme.spacingLarge

        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            text: "Program Loaded"
            color: Theme.surface
            font.pixelSize: Theme.fontPromptTitle
            font.bold: true
        }

        Row {
            anchors.horizontalCenter: parent.horizontalCenter

            Text {
                text: "Press "
                color: Theme.surface
                font.pixelSize: Theme.fontPromptLine
            }
            Text {
                text: "Cycle Start"
                // as the LED is, at once: its pattern (a double blink) is
                // pulses of 100 ms
                color: root.lit ? root.litColor : root.unlitColor
                font.pixelSize: Theme.fontPromptLine
                font.bold: true
            }
            Text {
                text: " to begin"
                color: Theme.surface
                font.pixelSize: Theme.fontPromptLine
            }
        }
    }
}
