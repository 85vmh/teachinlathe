// NumpadKeypad.qml — the numeric keypad of the numpad dialogs: the value
// typed so far beside ← and Clear, a divider, the digits with the sign and
// ".", and Input under them, which sends ``accepted`` with the value. The sign
// is one "±" key, Input the keypad's width under the digits; or, with
// ``separateSignKeys``, a "-" key, and a "+" key beside Input on a row of
// their own.
//
// resetTo(value, formatter) starts it on a value, selected: the first key
// typed replaces it. SmartNumpadDialog has it in its numpad mode; the
// touch-off dialog (TouchOffDialog) has it alone. Its keys have a fixed size,
// so its implicitHeight is the height it needs, shown or not. The computer's
// keyboard types into it while it has the focus - given it by its dialog
// (NumpadPopup.keyboardItem) or when it is shown - never while hidden.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import theme
import common

ColumnLayout {
    id: root

    // view state: what is being typed, until committed
    property string buffer: ""
    // the value it was started on, as yet untouched: a key replaces it
    // view state: the typed text selected, to be replaced
    property bool   bufferSelected: false
    // "int": no decimal point
    property string valueType: ""
    // the sign as "-" and "+", not "±": the setting (NumpadDialogViewModel's)
    property bool separateSignKeys: false

    // the value typed, and ← and Clear beside it, as tall
    readonly property int displayHeight: 60
    // the keys under the divider; Input as tall beside "+", lower alone
    readonly property int keyWidth: 100
    readonly property int keyHeight: 80
    readonly property int inputHeight: 70
    readonly property int buttonSpacing: 24
    // the digits' three columns, end to end: what a dialog makes the keypad
    // as wide as
    readonly property int keysWidth: 3 * keyWidth + 2 * buttonSpacing

    // what can be typed now: a decimal point (none for an int, one at most),
    // and Input (a number, not "-" or "." alone)
    readonly property bool canTypePoint: valueType !== "int" && (bufferSelected || buffer.indexOf(".") === -1)
    readonly property bool canAccept: buffer.length > 0 && buffer !== "-" && buffer !== "."

    signal accepted(string value)

    // A key of the computer's keyboard, as the keypad's own: the digits (the
    // number pad's too), "." or "," for the point, "-" the sign (as the "-"
    // key, or "±"), "+" the value positive, Backspace,
    // Delete clearing, Enter as Input. True when it was one of those.
    function _handleKey(event) {
        var text = event.text
        if (text.length === 1 && text >= "0" && text <= "9") { _appendToken(text); return true }
        if (text === "." || text === ",") { if (canTypePoint) _appendToken("."); return true }
        if (text === "-") { _minusKey(); return true }
        if (text === "+") { _makePositive(); return true }
        switch (event.key) {
        case Qt.Key_Backspace: _backspace(); return true
        case Qt.Key_Delete: _clearBuffer(); return true
        case Qt.Key_Return:
        case Qt.Key_Enter: if (canAccept) accepted(buffer); return true
        }
        return false
    }

    spacing: buttonSpacing

    // not while hidden, though it kept the focus from when it was last shown
    Keys.onPressed: function(event) { event.accepted = root.visible && root._handleKey(event) }
    // shown in an open dialog - SmartNumpadDialog's "Other values...": typed into
    onVisibleChanged: if (visible) forceActiveFocus()

    // Starts on ``value`` - as ``formatter`` writes it, if given - selected;
    // on nothing when there is none, or it is 0.
    function resetTo(value, formatter) {
        var text = ""
        if (value !== null && value !== undefined && value !== "") {
            text = formatter ? String(formatter(value)) : String(value)
            var number = Number(text)
            if (!isFinite(number) || number === 0) text = ""
        }
        root.buffer = text
        root.bufferSelected = text.length > 0
    }

    function _appendToken(token) {
        if (root.bufferSelected) {
            root.buffer = token === "." ? "0." : String(token)
            root.bufferSelected = false
            return
        }
        root.buffer += String(token)
    }

    function _backspace() {
        if (root.bufferSelected) {
            root.buffer = ""
            root.bufferSelected = false
            return
        }
        root.buffer = root.buffer.slice(0, -1)
    }

    function _clearBuffer() {
        root.buffer = ""
        root.bufferSelected = false
    }

    // "-": the value negative - or, with nothing typed, a "-" to type it after
    function _makeNegative() {
        if (root.buffer.length === 0) {
            root.buffer = "-"
            root.bufferSelected = false
            return
        }
        if (root.buffer.charAt(0) !== "-")
            root.buffer = "-" + root.buffer
    }

    // "±": the sign the other way - or, with nothing typed, a "-"
    function _toggleSign() {
        if (root.buffer.charAt(0) === "-")
            _makePositive()
        else
            _makeNegative()
    }

    // the key left of 0, "-" or "±"
    function _minusKey() {
        if (root.separateSignKeys)
            _makeNegative()
        else
            _toggleSign()
    }

    // "+": the value positive
    function _makePositive() {
        if (root.buffer.charAt(0) === "-")
            root.buffer = root.buffer.slice(1)
    }

    // a key with an icon - and its text after it, if it has one - the two
    // together in the middle of the key
    component IconKey: NumpadButton {
        id: iconKey
        property url iconSource
        // px, as drawn: the icons' marks as tall as each other
        property int iconHeight: 24
        // its text's, the colour its icon is drawn in
        property color textColor: Theme.foreground
        contentItem: Item {
            Row {
                anchors.centerIn: parent
                spacing: 10
                // greyed out with the key
                opacity: iconKey.enabled ? 1 : 0.35

                Image {
                    anchors.verticalCenter: parent.verticalCenter
                    source: iconKey.iconSource
                    sourceSize.height: iconKey.iconHeight
                    fillMode: Image.PreserveAspectFit
                }
                Text {
                    visible: iconKey.text !== ""
                    anchors.verticalCenter: parent.verticalCenter
                    text: iconKey.text
                    font: iconKey.font
                    color: iconKey.textColor
                }
            }
        }
    }

    // a key of the digits' grid
    component GridKey: NumpadButton {
        width: root.keyWidth
        height: root.keyHeight
    }

    // the key that sends the value
    component InputKey: IconKey {
        text: "Input"
        iconSource: Images.url("numpad_input.svg")
        iconHeight: 32
        // green: the main action, as Cycle Start is
        keyColor: Theme.primary
        keyPressedColor: Theme.primaryPressed
        keyDisabledColor: Theme.primaryDisabled
        keyBorderColor: Theme.primaryPressed
        textColor: "white"
        enabled: root.canAccept
        onClicked: root.accepted(root.buffer)
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: root.buttonSpacing

        Label {
            Layout.fillWidth: true
            Layout.preferredHeight: root.displayHeight
            text: root.buffer
            horizontalAlignment: Text.AlignRight
            verticalAlignment: Text.AlignVCenter
            padding: 10
            font.pixelSize: 24
            font.family: "Noto Sans Mono"
            color: root.bufferSelected ? Theme.surface : "#141414"
            background: Rectangle {
                color: root.bufferSelected ? Theme.focusBorder : Theme.surfaceSunken
                border.color: root.bufferSelected ? "#1d4ed8" : "#77767b"
                radius: 5
            }
        }
        IconKey {
            Layout.preferredWidth: 60
            Layout.preferredHeight: root.displayHeight
            iconSource: Images.url("numpad_backspace.svg")
            // its arrow fills 38 of the icon's 52 px
            iconHeight: 32
            onClicked: root._backspace()
        }
        IconKey {
            Layout.preferredWidth: 80
            Layout.preferredHeight: root.displayHeight
            iconSource: Images.url("numpad_clear.svg")
            // red: it throws the value away
            keyColor: Theme.danger
            keyPressedColor: Theme.dangerPressed
            keyBorderColor: Theme.dangerPressed
            onClicked: root._clearBuffer()
        }
    }

    // between the value and the digits
    Rectangle {
        Layout.fillWidth: true
        Layout.preferredHeight: 1
        color: Theme.outline
    }

    // a Grid, not a GridLayout: its keys all as wide, whatever their text;
    // in the middle of the keypad
    Grid {
        Layout.alignment: Qt.AlignHCenter
        Layout.preferredWidth: root.keysWidth
        Layout.preferredHeight: 4 * root.keyHeight + 3 * root.buttonSpacing
        columns: 3
        columnSpacing: root.buttonSpacing
        rowSpacing: root.buttonSpacing

        Repeater {
            model: ["7", "8", "9", "4", "5", "6", "1", "2", "3"]
            delegate: GridKey {
                text: modelData
                onClicked: root._appendToken(modelData)
            }
        }

        GridKey {
            // the minus sign, as wide as "+"
            text: root.separateSignKeys ? "−" : "±"
            onClicked: root._minusKey()
        }
        GridKey {
            text: "0"
            onClicked: root._appendToken("0")
        }
        GridKey {
            text: "."
            // An int setting takes no decimals.
            enabled: root.canTypePoint
            onClicked: root._appendToken(".")
        }
    }

    // "+" under "-", Input under 0 and "." - as wide as the two
    Row {
        visible: root.separateSignKeys
        Layout.alignment: Qt.AlignHCenter
        spacing: root.buttonSpacing

        GridKey {
            text: "+"
            onClicked: root._makePositive()
        }
        InputKey {
            width: 2 * root.keyWidth + root.buttonSpacing
            height: root.keyHeight
        }
    }

    // under the digits, as wide as their three columns
    InputKey {
        visible: !root.separateSignKeys
        Layout.alignment: Qt.AlignHCenter
        Layout.preferredWidth: root.keysWidth
        Layout.preferredHeight: root.inputHeight
    }
}
