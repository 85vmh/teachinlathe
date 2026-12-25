// ModelComboBox.qml — a ComboBox that shows what its model says, and only
// asks for a change: ``selectedIndex`` is bound by its user to the model, a
// pick reports ``picked``, and the box follows once the model has it. A
// plain ComboBox sets its own currentIndex on a pick, which cuts a binding
// on it off (see the "View holds no state" rules in CLAUDE.md): here
// currentIndex is bound to selectedIndex again after each pick. Use it, not
// ComboBox. Its arrow is 24 px wide on the right, not the style's 40 - a tap
// anywhere on the box opens it, not only on the arrow - and its text is
// centred in what the arrow leaves.
import QtQuick
import QtQuick.Controls
import theme

ComboBox {
    id: control
    // the item the model has chosen
    property int selectedIndex: -1
    // the item picked, asked for
    signal picked(int index)

    // how much room the arrow takes, on the right
    readonly property int arrowWidth: 24

    rightPadding: arrowWidth
    // the style's arrow, drawn in 24 px
    indicator.width: arrowWidth
    // the text, centred between the box's left edge and the arrow
    contentItem: Text {
        leftPadding: Theme.spacingSmall
        rightPadding: Theme.spacingSmall
        text: control.displayText
        font: control.font
        color: Theme.foregroundStrong
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }

    currentIndex: selectedIndex
    onActivated: function(index) {
        control.picked(index)
        // the pick set currentIndex itself: back to the model's
        control.currentIndex = Qt.binding(function() { return control.selectedIndex })
    }
}
