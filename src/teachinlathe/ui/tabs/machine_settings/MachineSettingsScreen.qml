import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import theme
import TeachInLathe
import common

// The Machine Settings tab. Replaces the .ui's settingsTab.
Rectangle {
    id: root

    required property var viewModel
    required property var workholdingViewModel
    // The title bar's area (AppShell.titleBarArea): the pages' tabs, in place
    // of a title.
    property Item titleBar: null

    color: Theme.surfaceAlt

    // the pages, in the order of their tabs
    readonly property int machinePage: 0
    readonly property int performancePage: 1

    // view state: the page shown - the machine's settings, or Performance
    // Diagnostics
    property int page: machinePage

    SegmentedTabs {
        id: pages
        parent: root.titleBar
        visible: root.titleBar !== null && root.visible
        anchors.centerIn: parent
        width: 420
        labels: ["Machine", "Performance"]
        currentIndex: root.page
        onActivated: function(index) { root.page = index }
    }

    // made only while it is shown: its charts draw nothing otherwise
    Loader {
        anchors.fill: parent
        active: root.page === root.performancePage
        source: "DiagnosticsPage.qml"
    }

    // The Machine page: the workholdings down the left, the settings beside them.
    WorkholdingPane {
        id: workholdings
        anchors.left: parent.left
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        width: 300
        visible: root.page === root.machinePage
        viewModel: root.workholdingViewModel
    }

    Flickable {
        anchors.left: workholdings.right
        anchors.leftMargin: Theme.paneGap
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        contentHeight: content.implicitHeight + 48
        clip: true
        visible: root.page === root.machinePage

        ColumnLayout {
            id: content
            width: parent.width
            anchors.margins: 24
            anchors.left: parent.left
            anchors.right: parent.right
            spacing: 20

            GroupPanel {
                title: "Touchscreen"
                Layout.fillWidth: true

                content: ColumnLayout {
                    ModelCheckBox {
                        text: "Hide pointer"
                        checked: TouchFeedback.hidePointer
                        onToggledTo: function(on) { TouchFeedback.hidePointer = on }
                    }
                    ModelCheckBox {
                        text: "Show touches"
                        checked: TouchFeedback.showTouches
                        onToggledTo: function(on) { TouchFeedback.showTouches = on }
                    }
                    ModelCheckBox {
                        text: "Show ± as separate keys"
                        checked: NumpadDialogViewModel.separateSignKeys
                        onToggledTo: function(on) { NumpadDialogViewModel.separateSignKeys = on }
                    }
                }
            }

            GroupPanel {
                title: "Manual Turning"
                Layout.fillWidth: true

                content: ColumnLayout {
                    ModelCheckBox {
                        text: "ChipBreak available on power feeding"
                        checked: root.viewModel.chipbreakAvailable
                        onToggledTo: function(on) { root.viewModel.chipbreakAvailable = on }
                    }
                }
            }

            GroupPanel {
                title: "Debugging Tools"
                Layout.fillWidth: true
                content: ToolsRow { viewModel: root.viewModel }
            }
        }
    }
}
