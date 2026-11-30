// NumpadField.qml
import QtQuick
import QtQuick.Controls
import theme

TextField {
    id: root

    // -------- Public API --------
    property string settingName: ""
    // Optional dialog title override. If set, the SmartNumpad dialog uses this
    // instead of the description coming from numpad_settings.json.
    property string description: ""
    // what the field shows: bound to the model, never set by the field
    // itself - a commit reports the value (valueCommitted), the model takes
    // it, and the field shows what the model then says
    property var    value: null
    property var    metadata: ({})
    property var    formatter: function(v) {
        return (v === null || v === undefined || v === "") ? "" : String(v)
    }
    property var    parser: function(s) {
        var x = parseFloat(s); return isNaN(x) ? null : x
    }
    property var    validatorObject: null
    property bool   seedNumpadFromValue: false

    // control vizual reutilizabil
    property int    hAlign: Text.AlignRight     // aliniere text
    property int    fontPixelSize: 20           // mărimea textului din input
    property string placeholder: ""             // dacă vrei placeholder

    signal openRequested(Item field, string settingName, var currentValue, var meta)
    signal valueCommitted(var value)

    // Guard
    // view state: the numpad open on this field
    property bool numpadActive: false

    // Comportament
    readOnly: true
    activeFocusOnPress: false
    focus: false
    cursorDelegate: null
    selectByMouse: false

    // Vizual
    implicitHeight: Theme.inputHeight
    horizontalAlignment: hAlign
    verticalAlignment: Text.AlignVCenter
    font.pixelSize: fontPixelSize
    placeholderText: placeholder
    color: "transparent"
    selectedTextColor: "transparent"
    selectionColor: "transparent"
    // the placeholder is drawn by displayText below, not by the TextField
    placeholderTextColor: "transparent"

    Item {
        id: contentClip
        anchors.fill: parent
        anchors.leftMargin: 8
        anchors.rightMargin: 8
        clip: true

        readonly property bool textOverflows: displayText.paintedWidth > width

        Text {
            id: displayText
            anchors.fill: parent
            text: root.text.length > 0 ? root.text : root.placeholderText
            color: root.text.length > 0 ? Theme.foregroundStrong : Theme.foregroundFaint
            font: root.font
            horizontalAlignment: contentClip.textOverflows ? Text.AlignLeft : root.hAlign
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideNone
            clip: true
        }

        Rectangle {
            anchors.top: parent.top
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            width: 24
            visible: root.text.length > 0 && contentClip.textOverflows
            gradient: Gradient {
                orientation: Gradient.Horizontal
                GradientStop { position: 0.0; color: "transparent" }
                GradientStop { position: 1.0; color: Theme.surface }
            }
        }
    }

    // what it shows: the model's value, as the formatter has it - a binding,
    // so it follows the value and anything the formatter reads
    text: formatter(value)
    onActiveFocusChanged: if (activeFocus) Qt.inputMethod.hide()

    // Background
    background: Rectangle {
        radius: 2
        border.width: (root.numpadActive || root.activeFocus) ? 2 : 1
        border.color: (root.numpadActive || root.activeFocus) ? Theme.focusBorder : Theme.outline
        color: Theme.surface
    }

    // Open numpad
    TapHandler {
        acceptedButtons: Qt.LeftButton
        enabled: !root.numpadActive
        onTapped: {
            root.forceActiveFocus()
            root.numpadActive = true
            var meta = Object.assign({}, root.metadata, {
                fieldFontPx: root.fontPixelSize,
                align: root.hAlign,
                description: root.description
            })
            root.openRequested(root, root.settingName, root.value, meta)
        }
        onPressedChanged: if (pressed) Qt.inputMethod.hide()
    }

    function commit(v) {
        if (validatorObject && validatorObject.validate) {
            var s = String(v), pos = 0
            var st = validatorObject.validate(s, pos)
            if (st !== Validator.Acceptable && st !== 2) return false
        }
        // never ``value = v`` nor ``text = ...``: that would cut the field
        // off from its model
        valueCommitted(v)
        return true
    }

    function defocus() {
        root.focus = false
        root.numpadActive = false
    }

    function setTextAndParse(s) {
        var v = parser(s)
        if (v !== null) commit(v)
    }
}
