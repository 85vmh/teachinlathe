// ValueDropdown.qml — a dropdown of values (``model``), the one at
// ``selectedIndex`` shown, each shown by ``textOf``, as wide as the widest
// of them and the arrow: a ModelComboBox, so it only asks for a change
// (``picked``) and shows what the model has.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import theme
import common

ModelComboBox {
    id: choice
    property var textOf: function(v) { return String(v) }
    Layout.preferredHeight: Theme.inputHeight
    font.pixelSize: Theme.fontBody
    displayText: currentIndex < 0 ? "" : textOf(model[currentIndex])
    implicitWidth: leftPadding + contentItem.leftPadding + Math.ceil(widestText) + contentItem.rightPadding
                   + rightPadding
    // the widest of its values, as shown
    readonly property real widestText: {
        var widest = 0, values = model || []
        for (var i = 0; i < values.length; i++)
            widest = Math.max(widest, metrics.advanceWidth(textOf(values[i])))
        return widest
    }
    FontMetrics { id: metrics; font: choice.font }
    delegate: ItemDelegate {
        required property var modelData
        required property int index
        width: choice.width
        height: Theme.inputHeight
        text: choice.textOf(modelData)
        font: choice.font
        highlighted: choice.highlightedIndex === index
    }
}
