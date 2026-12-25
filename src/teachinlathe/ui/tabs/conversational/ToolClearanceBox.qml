// ToolClearanceBox.qml — an operation's tool clearance, X and Z, laid over
// the profile canvas: where the tool goes to at a rapid before it starts and
// comes out to - off P1, X on the radius. Reports each edit as a patch of
// the operation's "tool_clearance" ({x: v} or {z: v}).
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import common.touchable_input
import theme

CanvasBox {
    id: root

    property color clearanceColor: Theme.foreground
    property real xValue: 0.0
    property real zValue: 0.0
    // the numpad settings' prefix: "<prefix>.tool_clearance_x" / "_z"
    property string settingPrefix: ""
    // the label column's width, so boxes stacked together line up
    property real labelWidth: Math.max(xLabel.implicitWidth, zLabel.implicitWidth)

    signal clearanceEdited(var patch)
    signal openNumPadRequested(var field)

    title: "Tool Clearance"
    accent: clearanceColor

    DoubleValidator { id: validator; bottom: 0; notation: DoubleValidator.StandardNotation }

    GridLayout {
        columns: 3
        columnSpacing: Theme.spacing
        rowSpacing: Theme.spacingSmall

        Label {
            id: xLabel
            Layout.preferredWidth: root.labelWidth
            horizontalAlignment: Text.AlignRight
            text: "X"
            color: root.clearanceColor
            font.pixelSize: Theme.fontBody
        }
        NumpadField {
            Layout.preferredWidth: 100
            settingName: root.settingPrefix + ".tool_clearance_x"
            description: "Tool Clearance X (on the radius)"
            validatorObject: validator
            value: root.xValue
            formatter: function (v) { return (v == null) ? "" : Number(v).toFixed(3) }
            hAlign: Text.AlignRight
            onOpenRequested: function(field) { root.openNumPadRequested(field) }
            onValueCommitted: function(value) { root.clearanceEdited({ x: Number(value) }) }
        }
        Label { text: "(mm)"; font.pixelSize: Theme.fontBody }

        Label {
            id: zLabel
            Layout.preferredWidth: root.labelWidth
            horizontalAlignment: Text.AlignRight
            text: "Z"
            color: root.clearanceColor
            font.pixelSize: Theme.fontBody
        }
        NumpadField {
            Layout.preferredWidth: 100
            settingName: root.settingPrefix + ".tool_clearance_z"
            description: "Tool Clearance Z"
            validatorObject: validator
            value: root.zValue
            formatter: function (v) { return (v == null) ? "" : Number(v).toFixed(3) }
            hAlign: Text.AlignRight
            onOpenRequested: function(field) { root.openNumPadRequested(field) }
            onValueCommitted: function(value) { root.clearanceEdited({ z: Number(value) }) }
        }
        Label { text: "(mm)"; font.pixelSize: Theme.fontBody }
    }
}
