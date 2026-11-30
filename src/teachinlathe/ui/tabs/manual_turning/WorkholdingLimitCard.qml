import QtQuick
import QtQuick.Layouts
import common
import theme

// The current workholding, in place of the chuck limit:
//
//   ┌─────────────────────────┐
//   │ [ Bison 6 Jaws       ▾] │   every workholding: picking one makes it current
//   │ ─────────────────────── │
//   │ Z− Limit         50.324 │   its Z− - the chuck limit the machine is held to;
//   │                         │   flashing red, with the border, while Z is on it (LimitFrame)
//   │ Max RPM            3000 │
//   │ ─────────────────────── │
//   │ [● Stop at [236°]      ] │   the oriented stop, on or off (LedToggleButton);
//   └─────────────────────────┘   disabled without an angle ("Stop at [--none--]")
//                                 (Max RPM and the stop: not on the machine limits map)
//
// While the spindle turns neither the workholding nor the stop can be changed.
//
// Edited on Machine Settings' Workholding list; here it is only chosen.
LimitFrame {
    id: root

    required property var viewModel
    property int buttonHeight: 48
    property int contentMargin: 8
    property int sectionSpacing: 8
    //: Max RPM and the oriented stop under the limit - not on the machine limits
    //: map (MachineLimitsView), where only the limit counts.
    property bool showSpindle: true
    //: Between the rows under the divider.
    readonly property int rowSpacing: Theme.spacingSmall

    implicitWidth: 220
    implicitHeight: content.implicitHeight + 2 * contentMargin

    component Divider: Rectangle {
        Layout.fillWidth: true
        Layout.topMargin: root.sectionSpacing
        Layout.bottomMargin: root.sectionSpacing
        height: Theme.hairline
        color: Theme.outline
    }

    component InfoRow: RowLayout {
        property string label: ""
        property string value: ""
        property color valueColor: Theme.foregroundStrong
        Layout.fillWidth: true
        spacing: Theme.spacingSmall
        Text {
            Layout.fillWidth: true
            text: parent.label
            color: Theme.foreground
            font.pixelSize: Theme.fontLarge
            elide: Text.ElideRight
        }
        Text {
            text: parent.value
            color: parent.valueColor
            font.pixelSize: Theme.fontLarge
            horizontalAlignment: Text.AlignRight
        }
    }

    ColumnLayout {
        id: content
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.margins: root.contentMargin
        spacing: 0

        // no other workholding while the spindle turns
        Dropdown {
            enabled: !root.viewModel.spindleRunning
            Layout.fillWidth: true
            Layout.preferredHeight: root.buttonHeight
            font.pixelSize: Theme.fontBody
            font.bold: true
            model: root.viewModel.names
            selectedIndex: root.viewModel.currentIndex
            onPicked: function(index) { root.viewModel.selectAt(index) }
        }

        Divider {}

        InfoRow {
            label: "Z− Limit"
            value: Number(root.viewModel.currentZMinus).toFixed(3)
            valueColor: root.mix(Theme.foregroundStrong, root.reachedColor, root.flash)
        }
        InfoRow {
            visible: root.showSpindle
            Layout.topMargin: root.rowSpacing
            label: "Max RPM"
            value: String(root.viewModel.currentMaxRpm)
        }
        Divider { visible: root.showSpindle }

        // The oriented stop: lit, the spindle stops at the angle. Only with
        // an angle to stop at, and not while the spindle turns.
        LedToggleButton {
            visible: root.showSpindle
            Layout.fillWidth: true
            text: "Stop at [" + root.viewModel.currentStopAngleText + "]"
            checked: root.viewModel.currentOrientOnStop
            enabled: root.viewModel.currentHasStopAngle && !root.viewModel.spindleRunning
            onClicked: root.viewModel.setCurrentOrientOnStop(!checked)
        }
    }
}
