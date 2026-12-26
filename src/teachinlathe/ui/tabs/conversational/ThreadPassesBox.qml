// ThreadPassesBox.qml — how a G33 thread is cut in passes, laid over the
// profile canvas: the strategy (Radial Infeed down the middle at a constant
// depth, or Flank Infeed at a constant area, its infeed angle - 29° or 29.5° -
// beside it), the first pass's depth (First Pass, with how many passes it makes, as
// the editor's passCount says) and the spring passes. It shows what it is
// given and reports each edit.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import common.touchable_input
import theme
import TeachInLathe

CanvasBox {
    id: root

    property color docColor: accent
    // a ThreadCut.Infeed
    property int   infeed: ThreadCut.ConstantArea
    property real  initialDoc: 0.0
    property real  infeedAngle: 0.0
    property int   springPasses: 0
    // the roughing passes of each start, and the starts
    property int   passCount: 0
    property int   starts: 1
    // only radial, the strategy not to be changed (a Thread Repair's)
    property bool  infeedLocked: false

    readonly property string passCountText: (starts > 1 ? starts + "×" : "") + passCount
                                            + (passCount === 1 ? " pass" : " passes")
    readonly property bool alongFlank: infeed === ThreadCut.ConstantArea

    signal infeedEdited(int value)
    signal initialDocEdited(real value)
    signal infeedAngleEdited(real value)
    signal springPassesEdited(int value)
    signal openNumPadRequested(var field)

    // the strategies offered, in the order the box lists them, and their
    // names: radial, down the middle at a constant depth; along the flank,
    // at the infeed angle, a constant area
    readonly property var infeeds: [ThreadCut.ConstantDepth, ThreadCut.ConstantArea]
    readonly property var infeedNames: ["Radial Infeed", "Flank Infeed"]
    // the infeed angles offered; a left-hand thread's offset goes the other
    // way along Z, which the pass planner works out from Z Start / Z End
    readonly property var infeedAngles: [29.0, 29.5]
    readonly property var infeedAngleTexts: infeedAngles.map(function(a) { return a + "°" })
    // the spring passes offered
    readonly property var springPassCounts: [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
    DoubleValidator { id: docVal; bottom: 0; notation: DoubleValidator.StandardNotation }

    GridLayout {
        Layout.fillWidth: true
        columns: 3
        columnSpacing: Theme.spacing
        // as the other operations' cards have it
        rowSpacing: 20

        Label { id: strategyLabel; text: "Strategy"; font.pixelSize: Theme.fontBody }
        RowLayout {
            Layout.columnSpan: 2
            spacing: Theme.spacing

            ValueDropdown {
                enabled: !root.infeedLocked
                model: root.infeedNames
                selectedIndex: root.infeeds.indexOf(root.infeed)
                onPicked: function(index) { root.infeedEdited(root.infeeds[index]) }
            }
            // the infeed angle, only along the flank
            ValueDropdown {
                id: angleCombo
                visible: root.alongFlank
                model: root.infeedAngleTexts
                // none shown for an angle not offered (an older operation's)
                selectedIndex: root.infeedAngles.indexOf(Number(root.infeedAngle))
                onPicked: function(index) { root.infeedAngleEdited(root.infeedAngles[index]) }
            }
        }

        Label { id: firstPassLabel; text: "First Pass"; color: root.docColor; font.pixelSize: Theme.fontBody }
        // only as wide as it takes for its right edge to be the Spring
        // Passes dropdown's under it, that label as close to the dropdown as
        // labels are to fields
        NumpadField {
            Layout.preferredWidth: Math.max(80, springLabel.implicitWidth + Theme.spacing + springCombo.width
                                                - Math.max(strategyLabel.implicitWidth, firstPassLabel.implicitWidth)
                                                - Theme.spacing)
            settingName: "threading.initial_doc"
            description: "First Pass"
            validatorObject: docVal
            value: root.initialDoc
            formatter: function (v) { return (v == null) ? "" : Number(v).toFixed(3) }
            hAlign: Text.AlignRight
            onOpenRequested: function(field) { root.openNumPadRequested(field) }
            onValueCommitted: function(value) { root.initialDocEdited(Math.abs(Number(value))) }
        }
        // its unit, then how many passes it makes
        RowLayout {
            spacing: Theme.spacing
            Label { text: "(mm/radius)"; font.pixelSize: Theme.fontBody }
            Label { text: "[" + root.passCountText + "]"; font.pixelSize: Theme.fontBody; font.bold: true }
        }

        // the label and the dropdown across the labels' column and the
        // fields': the label as long as it needs, the dropdown - as wide as
        // its widest value - flush with the First Pass field's right edge
        RowLayout {
            Layout.columnSpan: 2
            Layout.fillWidth: true
            spacing: Theme.spacing
            Label { id: springLabel; text: "Spring Passes"; font.pixelSize: Theme.fontBody; Layout.fillWidth: true }
            ValueDropdown {
                id: springCombo
                model: root.springPassCounts
                // none shown for a count not offered (an older operation's)
                selectedIndex: root.springPassCounts.indexOf(root.springPasses)
                onPicked: function(index) { root.springPassesEdited(root.springPassCounts[index]) }
            }
        }
        Item { width: 1; height: 1 }
    }
}
