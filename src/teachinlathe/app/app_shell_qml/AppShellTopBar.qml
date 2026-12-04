import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import theme
import TeachInLathe

Rectangle {
    id: root
    color: Theme.surfaceAlt
    border.color: Theme.separator
    border.width: 0

    readonly property var leftActions: AppShellBridge.leftActions
    readonly property var rightActions: AppShellBridge.rightActions
    readonly property string titleText: AppShellBridge.title
    // a tap on the title does this, where the screen has it (▾ after it)
    readonly property string titleAction: AppShellBridge.titleAction
    readonly property alias customArea: customArea

    Rectangle {
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        height: Theme.hairline
        color: Theme.separator
    }

    RowLayout {
        anchors.left: parent.left
        anchors.leftMargin: Theme.titleBarMargin
        anchors.verticalCenter: parent.verticalCenter
        height: parent.height - 20
        spacing: 10

        Repeater {
            model: root.leftActions
            delegate: ShellActionButton {
                text: modelData.text || ""
                iconSource: modelData.icon || ""
                enabled: modelData.enabled !== false
                secondary: modelData.id === "back" || modelData.id === "edit_program"
                onClicked: AppShellBridge.triggerHeaderAction(modelData.id || "")
            }
        }
    }

    Text {
        anchors.centerIn: parent
        width: Math.min(parent.width * 0.42, 720)
        text: root.titleAction ? root.titleText + "  \u25BE" : root.titleText
        color: titleArea.pressed ? Theme.accent : Theme.foreground
        font.pixelSize: 23
        font.bold: true
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight

        MouseArea {
            id: titleArea
            anchors.centerIn: parent
            width: Math.min(parent.width, parent.contentWidth + 2 * Theme.spacing)
            height: root.height
            enabled: root.titleAction !== ""
            onClicked: AppShellBridge.triggerHeaderAction(root.titleAction)
        }
    }

    RowLayout {
        anchors.right: parent.right
        anchors.rightMargin: Theme.titleBarMargin
        anchors.verticalCenter: parent.verticalCenter
        height: parent.height - 20
        layoutDirection: Qt.RightToLeft
        spacing: 10

        // an action is a button, or - with chipText - a chip: what a list is
        // searched by, its X taking clearId. With spacedFromPrevious, it stands
        // twice as far from the action on its right.
        Repeater {
            model: root.rightActions
            delegate: Loader {
                id: actionLoader
                readonly property var action: modelData
                Layout.preferredHeight: Theme.buttonHeight
                Layout.rightMargin: action.spacedFromPrevious ? parent.spacing : 0
                sourceComponent: action.chipText ? chipComponent : buttonComponent

                Component {
                    id: buttonComponent
                    ShellActionButton {
                        readonly property var action: actionLoader.action
                        text: action.text || ""
                        iconSource: action.icon || ""
                        leadingIcon: action.leadingIcon || ""
                        leadingText: action.leadingText || ""
                        enabled: action.enabled !== false
                        checked: !!action.checked
                        checkable: !!action.checked
                        active: !!action.active
                        onClicked: AppShellBridge.triggerHeaderAction(action.id || "")
                    }
                }

                Component {
                    id: chipComponent
                    ShellSearchChip {
                        readonly property var action: actionLoader.action
                        text: action.chipText
                        iconSource: action.chipIcon || ""
                        clearIconSource: action.clearIcon || ""
                        onClicked: AppShellBridge.triggerHeaderAction(action.id || "")
                        onCleared: AppShellBridge.triggerHeaderAction(action.clearId || "")
                    }
                }
            }
        }
    }

    // What a screen puts in the bar beside the actions - a label over a box
    // of its own, a choice to make there: items parented to this, laid out
    // by the screen (AppShell.titleBarArea).
    Item {
        id: customArea
        anchors.fill: parent
    }
}
