// ThreadPickUpView.qml — a Thread Repair's first page, ThreadPickUp - its
// Speeds and Feeds and Pause to Inspect are the second page's: a picture of
// picking the thread up (ThreadPickUpCanvas) with the tool it is picked up
// with over it (top, middle; tapped, to choose it), OD / ID on the right,
// what to do - or why the thread cannot be picked up now - over the
// material, where the tool's tip and the spindle are now (bottom left) and
// Done, which picks the thread up there (bottom right). It keeps nothing of
// its own: all it shows is its editor's.
import QtQuick
import theme
import TeachInLathe

Item {
    id: root
    anchors.fill: parent

    // The view model of the operation this edits (ThreadRepairEditorViewModel)
    required property var editor
    readonly property var op: editor.operation
    // "OD" | "ID"
    readonly property string location: op.location === "ID" ? "ID" : "OD"
    readonly property bool internal: location === "ID"

    CanvasCard {
        anchors.fill: parent

        Item {
            id: area
            anchors.fill: parent
            clip: true

            // all of the card, the boxes over it: an OD thread's material
            // up to the top, under the tool; an ID thread's down to the
            // bottom, under where the tip and the spindle are
            ThreadPickUpCanvas {
                id: drawing
                anchors.fill: parent
                internal: root.internal
                crestRatio: root.internal ? 0.6 : 0.4
                toolNo: root.editor.operationToolNo
                // once the spindle's angle means something and the tool
                // the thread is picked up with is the one loaded
                playing: root.editor.angleReferenced && root.editor.operationToolNo > 0
                         && root.editor.loadedToolNo === root.editor.operationToolNo
            }

            // what to do, over the material in the middle: between the
            // tool and the grooves (OD), the grooves and the bottom row -
            // where the tip and the spindle are, Done (ID)
            ThreadPickUpInstructions {
                readonly property real spanTop: root.internal ? drawing.crestY + drawing.depth
                                                              : toolBox.y + toolBox.height
                readonly property real spanBottom: root.internal ? Math.min(machineBox.y, doneButton.y)
                                                                 : drawing.crestY - drawing.depth
                // ID: between the bottom row's boxes, whichever is wider, on both
                // sides; OD: under the top row, nothing beside it
                width: root.internal
                    ? area.width - 2 * (Math.max(machineBox.width, doneButton.width) + 2 * Theme.spacing)
                    : Math.min(area.width - 2 * Theme.margin, 1000)
                x: (area.width - width) / 2
                y: spanTop + Math.max(0, (spanBottom - spanTop - implicitHeight) / 2)
                editor: root.editor
                infeedStarted: drawing.playing && drawing.infeedStarted
                tipIn: drawing.tipIn
                grooveColor: drawing.grooveColor
            }

            // the tool it is picked up with - the one it cuts with
            OperationToolBox {
                id: toolBox
                editor: root.editor
                pickerWidth: root.width
                x: (area.width - width) / 2
                y: Theme.spacing
            }

            ThreadLocationBox {
                x: area.width - width - Theme.spacing
                y: Theme.spacing
                location: root.location
                onLocationEdited: function(value) { root.editor.edit({ location: value }) }
            }

            // where the tool's tip and the spindle are now: what Done keeps
            ThreadPickUpMachineBox {
                id: machineBox
                editor: root.editor
                x: Theme.spacing
                y: area.height - height - Theme.spacing
            }

            // Done: the thread picked up there - bottom right
            ThreadPickUpDoneButton {
                id: doneButton
                editor: root.editor
                x: area.width - width - Theme.spacing
                y: area.height - height - Theme.spacing
            }
        }
    }
}
