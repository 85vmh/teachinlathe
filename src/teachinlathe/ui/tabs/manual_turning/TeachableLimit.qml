import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import common.touchable_input
import theme
import common
import TeachInLathe

// A limit to teach or type, and turn on: its border says its status - and
// flashes red while the axis is on it (LimitFrame).
LimitFrame {
    id: root

    //: What it limits, in its button: "X-", "Tailstock".
    property string limitName: ""
    property string value: "--none--"
    property string settingName: ""
    property string description: ""
    property int status: LimitStatus.DISABLED
    property bool toggleEnabled: false
    property bool teachEnabled: true
    //: Whether the limit can be used at all: a tool limit only with the
    //: current loaded tool's offset on its axis (TeachInLatheDroViewModel).
    property bool available: true
    property int inputWidth: 110
    property int buttonHeight: 48
    property int contentMargin: 8
    property int sectionSpacing: 8

    signal teachClicked()
    signal toggleClicked()
    signal openNumPadRequested(Item field)
    signal committed(real value)

    readonly property color disabledColor: "#323232"
    readonly property color enabledColor: Theme.accentStrong
    readonly property color pendingColor: Theme.warning
    readonly property bool limitDisabled: status === LimitStatus.DISABLED
    //: The button: what tapping it does - or that it waits for the axis to
    //: come back inside the limit.
    readonly property string limitActionText: limitDisabled ? "Enable " + limitName + " Limit"
        : status === LimitStatus.PENDING ? "Pending..."
        : "Disable " + limitName + " Limit"
    function formatLimitValue(v) {
        if (v === null || v === undefined || v === "" || v === "--none--") {
            return (v === null || v === undefined) ? "" : String(v)
        }
        var numberValue = Number(String(v).trim())
        return isNaN(numberValue) ? String(v) : numberValue.toFixed(3)
    }

    // as narrow as the value row - the field, then the TeachIn button - or
    // the toggle's text, whichever is wider
    width: Math.max(teachRow.implicitWidth, toggleButton.implicitWidth) + contentMargin * 2
    height: contentMargin * 2 + buttonHeight * 2 + sectionSpacing * 2 + 1
    enabled: available
    opacity: available ? 1.0 : 0.4
    reached: status === LimitStatus.REACHED
    normalBorderColor: limitDisabled ? disabledColor
                       : status === LimitStatus.PENDING ? pendingColor : enabledColor
    normalBorderWidth: limitDisabled ? 1 : 3

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: root.contentMargin
        spacing: 0

        Button {
            id: toggleButton
            Layout.fillWidth: true
            Layout.preferredHeight: root.buttonHeight
            text: root.limitActionText
            enabled: root.toggleEnabled
            font.pixelSize: Theme.fontBody
            onClicked: root.toggleClicked()
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.topMargin: root.sectionSpacing
            Layout.bottomMargin: root.sectionSpacing
            height: Theme.hairline
            color: Theme.outline
        }

        RowLayout {
            id: teachRow
            Layout.fillWidth: true
            spacing: Theme.spacingSmall

            NumpadField {
                id: limitInput
                Layout.fillWidth: true
                Layout.preferredWidth: root.inputWidth
                enabled: root.limitDisabled
                // the view model's value, always: a value typed in and one
                // taught both come back through it - assigning the field's
                // value here would cut it off, and TeachIn would no longer
                // show over a typed value
                value: root.value
                settingName: root.settingName
                description: root.description
                hAlign: Text.AlignRight
                formatter: root.formatLimitValue
                parser: function(s) { return String(s) }
                onOpenRequested: function(field) { root.openNumPadRequested(field) }
                onValueCommitted: function(value) {
                    root.committed(Number(value))
                }
            }

            TeachInButton {
                enabled: root.teachEnabled && root.limitDisabled
                onClicked: root.teachClicked()
            }
        }
    }

}
