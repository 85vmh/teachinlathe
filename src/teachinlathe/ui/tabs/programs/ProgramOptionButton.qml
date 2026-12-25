import QtQuick
import theme

// A program option beside S / F / T (ProgramsToolFeedSpeed): its name, on up
// to two lines, and under it how it is - OFF greyed out, ON in green, ONCE in
// blue -, with a lamp at its start lit in the same colour. A tap reports ``tapped``; with ``holdable``, holding it for
// ``holdMs`` fills its background from left to right (from ``holdDelayMs`` on,
// so a tap shows nothing) and reports ``held``
// (no tap then). Without ``holdable`` a long press is a tap too.
Rectangle {
    id: root

    property alias title: titleLabel.text
    property bool on: false
    // on for the next M1 only: ONCE (Optional Stop)
    property bool once: false
    property bool holdable: false
    property int holdMs: 1000
    // how long a press is a tap before the fill shows
    property int holdDelayMs: 250

    signal tapped()
    signal held()

    readonly property color offColor: Theme.foregroundFaint
    readonly property color onColor: Theme.primaryBorder
    readonly property color onceColor: Theme.accent

    // the lamp: a pill standing at the start, in the middle of the height
    readonly property int ledMargin: 12
    readonly property int ledWidth: 8
    readonly property int ledHeight: 36
    readonly property color ledColor: !root.enabled ? "#d5dbe4"
                                      : root.once ? root.onceColor : root.on ? root.onColor : "#b9c3d1"
    // the text's room: right of the lamp
    readonly property real textLeft: ledMargin + ledWidth + ledMargin

    implicitWidth: textLeft + Math.max(titleLabel.implicitWidth, stateLabel.implicitWidth) + 2 * ledMargin
    implicitHeight: column.implicitHeight + Theme.spacingSmall
    radius: Theme.radius
    color: !enabled ? Theme.surfaceSunken : (mouse.pressed ? Theme.accentSoft : Theme.hover)
    // as the S / F / T boxes'
    border.width: Theme.hairline
    border.color: Theme.outline
    opacity: enabled ? 1.0 : 0.75
    clip: true

    // the long press under way: the background filled as far as it has got
    Rectangle {
        id: holdFill
        // view state: how far the long press has got, 0 to 1 (holdAnimation)
        property real progress: 0
        anchors.left: parent.left
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        width: parent.width * progress
        radius: root.radius
        visible: mouse.pressed && root.holdable
        color: Qt.rgba(46 / 255, 154 / 255, 80 / 255, 0.35)   // onColor, faded
    }

    // the fill starts only after holdDelayMs, so a tap shows none of it; it
    // still ends at holdMs, as the press becomes a hold
    SequentialAnimation {
        id: holdAnimation
        running: mouse.pressed && root.holdable && root.enabled
        PropertyAction { target: holdFill; property: "progress"; value: 0 }
        PauseAnimation { duration: root.holdDelayMs }
        NumberAnimation {
            target: holdFill
            property: "progress"
            from: 0
            to: 1
            duration: root.holdMs - root.holdDelayMs
        }
    }

    Rectangle {
        id: led
        x: root.ledMargin
        anchors.verticalCenter: parent.verticalCenter
        width: root.ledWidth
        height: root.ledHeight
        radius: width / 2
        color: root.ledColor
        border.width: Theme.hairline
        border.color: Qt.darker(root.ledColor, 1.25)
    }

    Column {
        id: column
        // in the middle of the room right of the lamp
        x: root.textLeft + Math.round((root.width - root.textLeft - root.ledMargin - width) / 2)
        anchors.verticalCenter: parent.verticalCenter
        spacing: Theme.spacingSmall

        Text {
            id: titleLabel
            anchors.horizontalCenter: parent.horizontalCenter
            horizontalAlignment: Text.AlignHCenter
            color: root.enabled ? Theme.foreground : "#8c97a8"
            font.pixelSize: 14
            font.bold: true
            maximumLineCount: 2
            lineHeight: 0.95
        }

        Text {
            id: stateLabel
            anchors.horizontalCenter: parent.horizontalCenter
            text: root.once ? "ONCE" : root.on ? "ON" : "OFF"
            color: !root.enabled ? "#8c97a8"
                   : root.once ? root.onceColor : root.on ? root.onColor : root.offColor
            font.pixelSize: 15
            font.bold: true
        }
    }

    MouseArea {
        id: mouse
        anchors.fill: parent
        enabled: root.enabled
        pressAndHoldInterval: root.holdMs
        onClicked: root.tapped()
        // Qt sends no click after a press and hold
        onPressAndHold: root.holdable ? root.held() : root.tapped()
    }
}
