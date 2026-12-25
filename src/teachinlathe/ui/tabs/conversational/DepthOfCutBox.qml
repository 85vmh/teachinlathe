// DepthOfCutBox.qml — the depth of cut (Ap), laid over the profile canvas,
// labelled in the colour the toolpath draws cuts in.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import common.touchable_input
import theme

CanvasBox {
    id: root
    property real doc: 0.0
    // the toolpath's colour for cuts
    property color docColor: Theme.foreground

    accent: docColor

    signal docEdited(real value)
    signal openNumPadRequested(var field)

    DoubleValidator { id: dblVal; bottom: 0; notation: DoubleValidator.StandardNotation }

    GridLayout {
        columns: 3
        columnSpacing: Theme.spacing
        rowSpacing: 20

        Label { text: "Ap"; color: root.docColor; font.pixelSize: Theme.fontBody; font.bold: true }
        NumpadField {
            Layout.preferredWidth: 100
            settingName: "cutting.doc"
            validatorObject: dblVal
            value: root.doc
            formatter: function (v) { return (v == null) ? "" : Number(v).toFixed(3) }
            hAlign: Text.AlignRight
            onOpenRequested: function(field) { root.openNumPadRequested(field) }
            onValueCommitted: function(value) { root.docEdited(Number(value)) }
        }
        Label { text: "(mm)"; font.pixelSize: Theme.fontBody }
    }
}
