import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import theme
import common
import common.touchable_input
import tabs.tool_library
import tabs.conversational

// The workholdings, one card each, as the Tool Library's holders are listed:
//
//   ┌──────────────────────────────┐
//   │ #1           [Rohm 3 jaws  ] │
//   │ Max RPM      [3000]          │
//   │ G53 Z− Limit      120.000 [T]│
//   │ Stop angle            90° [T]│   (--none-- while not set)
//   └──────────────────────────────┘
//
// Tapping a card makes it the current workholding (selected, as the current
// loaded tool's holder is): its Z− is the chuck limit the machine is held to.
// Only the current one can be edited: the others' fields and teach buttons
// are disabled. The teach buttons take Z from where it stands (machine
// coordinates) and the stop angle from where the spindle stands - both only
// shown, never typed. Max RPM opens the spindle RPM dialog with its
// predefined speeds, held to the machine's, not the current workholding's. Swiped
// left, a card slides over a Delete that removes it - all but the spindle
// nose and the current one (another is chosen first). The "+" adds one.
ToolLibraryPane {
    id: root

    required property var viewModel

    //: The card swiped open to its Delete, or null.
    // view state: the row swiped open
    property var openSwipeRow: null

    readonly property int cardPadding: Theme.spacingSmall
    readonly property int labelWidth: 104
    //: As Manual Turning's inputs (NumpadField's own size there).
    readonly property int inputFontSize: 20
    //: As Manual Turning's Set RPM field (ManualValueRow).
    readonly property int rpmFieldWidth: 78

    title: "Workholding"

    // a field's name, in the first column
    component FieldLabel: Text {
        Layout.preferredWidth: root.labelWidth
        color: Theme.foreground
        font.pixelSize: Theme.fontBody
    }
    // a value only taught - not typed: beside its TeachIn
    component TaughtValue: Text {
        Layout.fillWidth: true
        color: Theme.foregroundStrong
        font.pixelSize: root.inputFontSize
        font.bold: true
        horizontalAlignment: Text.AlignRight
    }

    headerActionsRightMargin: Theme.spacingSmall + Theme.spacing
    headerActions: [
        OperationIconTextButton {
            width: Theme.buttonHeight
            iconSource: Images.url("add_icon.svg")
            compact: true
            tint: Theme.success
            color: Theme.surface
            buttonHeight: Theme.buttonHeight
            iconSize: 28
            onClicked: root.viewModel.add()
        }
    ]

    QwertyKeyboardDialog { id: keyboard }
    SmartNumpadDialog { id: numpad }

    Flickable {
        id: flick
        anchors.fill: parent
        anchors.margins: Theme.spacingSmall
        contentHeight: cards.height
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar {}
        onMovementStarted: root.openSwipeRow = null

        Column {
            id: cards
            width: flick.width
            spacing: Theme.spacingSmall

            Repeater {
                model: root.viewModel.model

                delegate: SwipeRow {
                    id: card
                    width: cards.width
                    height: fields.implicitHeight + 2 * root.cardPadding
                    contentRadius: Theme.radius
                    contentColor: model.isCurrent ? Theme.selection : Theme.surface
                    contentBorderColor: model.isCurrent ? Theme.accent : Theme.outline
                    contentBorderWidth: model.isCurrent ? 2 : Theme.hairline

                    // Read here: inside the fields' handlers `model` is theirs.
                    readonly property int workholdingId: model.workholdingId
                    // only the current one is edited and taught
                    readonly property bool isCurrent: model.isCurrent

                    // the current one stays: another is chosen first
                    swipeEnabled: model.removable && !model.isCurrent
                    duplicateEnabled: false
                    actionGap: 4
                    actionRadius: Theme.radius
                    swipeSide: root.openSwipeRow === card ? 1 : 0
                    onSwipeOpened: root.openSwipeRow = card
                    onSwipeClosed: if (root.openSwipeRow === card) root.openSwipeRow = null
                    onDeleteRequested: {
                        root.openSwipeRow = null
                        root.viewModel.remove(card.workholdingId)
                    }

                    // Under the fields: a tap beside them selects it.
                    MouseArea {
                        anchors.fill: parent
                        onClicked: {
                            root.openSwipeRow = null
                            root.viewModel.select(card.workholdingId)
                        }
                    }

                    GridLayout {
                        id: fields
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.top: parent.top
                        anchors.margins: root.cardPadding
                        columns: 3
                        columnSpacing: Theme.spacingSmall
                        rowSpacing: Theme.spacingLarge

                        // ── #ID and the name ───────────────────────────
                        Text {
                            Layout.preferredWidth: root.labelWidth
                            text: "#" + model.workholdingId
                            color: Theme.foreground
                            font.pixelSize: Theme.fontLarge
                            font.bold: true
                        }
                        KeyboardField {
                            enabled: card.isCurrent
                            opacity: enabled ? 1.0 : 0.5
                            Layout.fillWidth: true
                            Layout.columnSpan: 2
                            Layout.preferredHeight: Theme.inputHeight
                            fontPixelSize: root.inputFontSize
                            titleText: "Workholding name"
                            maximumLength: root.viewModel.nameMaxLength
                            text: model.name
                            onOpenRequested: function(field) { keyboard.openFor(field, titleText) }
                            onValueCommitted: function(value) {
                                root.viewModel.rename(card.workholdingId, value)
                            }
                        }

                        // ── Max RPM ────────────────────────────────────
                        FieldLabel { text: "Max RPM" }
                        NumpadField {
                            id: rpmField
                            enabled: card.isCurrent
                            opacity: enabled ? 1.0 : 0.5
                            // as Manual Turning's Set RPM: its width, its
                            // dialog with the predefined speeds
                            Layout.preferredWidth: root.rpmFieldWidth
                            Layout.columnSpan: 2
                            settingName: "workholding.max_rpm"
                            hAlign: Text.AlignHCenter
                            fontPixelSize: root.inputFontSize
                            description: "Max RPM (up to " + root.viewModel.machineMaxRpm + ")"
                            value: model.maxRpm
                            formatter: function(v) { return v === null || v === undefined ? "" : String(Math.round(v)) }
                            onOpenRequested: function(field, settingName) {
                                numpad.openFor(rpmField, settingName, description)
                            }
                            onValueCommitted: function(v) {
                                root.viewModel.setMaxRpm(card.workholdingId, Math.round(Number(v)))
                            }
                        }

                        // ── G53 Z− Limit ───────────────────────────────
                        FieldLabel { text: "G53 Z− Limit" }
                        TaughtValue { text: Number(model.zMinus).toFixed(3) }
                        TeachInButton {
                            enabled: card.isCurrent
                            onClicked: root.viewModel.teachZMinus(card.workholdingId)
                        }

                        // ── Stop angle: shown, taught - not typed ─────
                        FieldLabel { text: "Stop angle" }
                        TaughtValue { text: model.stopAngleText }
                        TeachInButton {
                            enabled: card.isCurrent
                            onClicked: root.viewModel.teachStopAngle(card.workholdingId)
                        }
                    }
                }
            }
        }
    }

    ScrollFades {
        anchors.fill: flick
        flickable: flick
    }
}
