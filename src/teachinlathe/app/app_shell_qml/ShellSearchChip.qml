import QtQuick
import theme

// What a list is searched by, in the title bar in place of its search
// button: a rounded chip, the search icon, the text, an X. A tap on it opens
// the search again (clicked); on the X, clears it (cleared).
Rectangle {
    id: root

    property string text: ""
    property url iconSource: ""
    property url clearIconSource: ""
    //: The widest the chip gets; a longer text is cut short (…).
    property int maxWidth: 360

    signal clicked()
    signal cleared()

    implicitHeight: Theme.buttonHeight
    implicitWidth: Math.min(maxWidth, height / 2 + icon.width + Theme.spacingSmall
                            + label.implicitWidth + Theme.spacingSmall + clearButton.width)
    radius: height / 2
    color: chipArea.pressed ? Theme.accentSoft : Theme.surface
    border.width: 2
    border.color: Theme.accent

    MouseArea {
        id: chipArea
        anchors.fill: parent
        onClicked: root.clicked()
    }

    Image {
        id: icon
        anchors.left: parent.left
        anchors.leftMargin: root.height / 4
        anchors.verticalCenter: parent.verticalCenter
        width: root.height * 0.5
        height: width
        source: root.iconSource
        sourceSize.width: 2 * width
        sourceSize.height: 2 * height
        fillMode: Image.PreserveAspectFit
        smooth: true
    }

    Text {
        id: label
        anchors.left: icon.right
        anchors.leftMargin: Theme.spacingSmall
        anchors.right: clearButton.left
        anchors.verticalCenter: parent.verticalCenter
        text: root.text
        color: Theme.foregroundStrong
        font.pixelSize: 16
        font.bold: true
        elide: Text.ElideRight
    }

    // the X: a round button as high as the chip, so it is easy to hit
    Rectangle {
        id: clearButton
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        width: root.height
        height: root.height
        radius: height / 2
        color: clearArea.pressed ? Theme.accentSoft : "transparent"

        Image {
            anchors.centerIn: parent
            width: root.height * 0.45
            height: width
            source: root.clearIconSource
            sourceSize.width: 2 * width
            sourceSize.height: 2 * height
            fillMode: Image.PreserveAspectFit
            smooth: true
        }

        MouseArea {
            id: clearArea
            anchors.fill: parent
            onClicked: root.cleared()
        }
    }
}
