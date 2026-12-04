import QtQuick
import theme

// The line under a tool card's title, across it: anchored by the card to the
// title's bottom, this far under it.
Rectangle {
    anchors.topMargin: Theme.spacingSmall / 2
    height: Theme.hairline
    color: Theme.separator
}
