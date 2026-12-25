import QtQuick
import theme

// The box of a limit - a tool limit, the tailstock's, the workholding's, the
// Programs screen's feed at a 0% override (ProgramsToolFeedSpeed).
// While the axis is on it (reached) its border flashes: from the border it
// has otherwise to the reached one - red, thick, glowing round the box - and
// back, a whole flash in flashDurationMs, for as long as it stays there.
Rectangle {
    id: root

    property bool reached: false
    //: The border while it is not reached.
    property color normalBorderColor: Theme.outline
    property int normalBorderWidth: 1
    readonly property color reachedColor: Theme.limitReached
    readonly property int reachedBorderWidth: 3
    //: The reached glow: rings round the box, each glowRingWidth wide and
    //: fainter than the one inside it.
    readonly property int glowRings: 2
    readonly property int glowRingWidth: 2
    readonly property real glowOpacity: 0.45
    //: A whole flash: to the reached border and back.
    readonly property int flashDurationMs: 300

    // view state: the flash animation's phase, 0 the normal border, 1 the reached one
    property real flashPhase: 0
    readonly property real flash: reached ? flashPhase : 0

    //: *a* blended towards *b*, *t* of the way (0..1).
    function mix(a, b, t) {
        return Qt.rgba(a.r + (b.r - a.r) * t, a.g + (b.g - a.g) * t,
                       a.b + (b.b - a.b) * t, a.a + (b.a - a.a) * t)
    }

    radius: Theme.radius
    color: Theme.surfaceSunken
    border.color: mix(normalBorderColor, reachedColor, flash)
    border.width: normalBorderWidth + (reachedBorderWidth - normalBorderWidth) * flash

    // the glow, behind the box, as bright as the flash is far
    Repeater {
        model: root.glowRings
        delegate: Rectangle {
            required property int index
            readonly property int out: (index + 1) * root.glowRingWidth
            visible: root.flash > 0
            z: -1
            anchors.fill: parent
            anchors.margins: -out
            radius: root.radius + out
            color: "transparent"
            border.color: root.reachedColor
            border.width: root.glowRingWidth
            opacity: root.flash * root.glowOpacity * (1 - index / root.glowRings)
        }
    }

    SequentialAnimation {
        running: root.reached
        loops: Animation.Infinite
        NumberAnimation {
            target: root; property: "flashPhase"
            from: 0; to: 1; duration: root.flashDurationMs / 2; easing.type: Easing.InOutQuad
        }
        NumberAnimation {
            target: root; property: "flashPhase"
            from: 1; to: 0; duration: root.flashDurationMs / 2; easing.type: Easing.InOutQuad
        }
    }
}
