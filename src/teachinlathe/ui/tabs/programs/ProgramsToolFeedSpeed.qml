import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import tabs.programs.program_loaded
import common
import theme
import TeachInLathe

// Sits between the top bar and the backplot. Shows, each in its own box, the
// spindle state, the movement speed and the current / upcoming tool.
// Calculations live in the view model; this component only displays
// formatted values.
Item {
    id: root

    required property var viewModel
    property var actions: null
    property var simulationViewModel: null
    property bool simulation: false
    readonly property bool moving: viewModel.state === "running" || viewModel.state === "held"

    // --- Metrics -----------------------------------------------------------
    property int inputHeight: 40
    property int cssInputHeight: 30
    property int cssSpacing: 6
    property int boxPadding: Theme.spacingSmall
    property int boxHorizontalPadding: 16
    property int labelWidth: 80
    property int valueBoxWidth: 100
    property int unitsWidth: 72
    property int optionSpacing: 28
    // the program options: as wide as each other, twice the boxes' spacing
    // between them and at the right
    readonly property real optionWidth: Math.max(optionalStopButton.implicitWidth, skipBlocksButton.implicitWidth)
    readonly property int optionGap: 2 * Theme.paneGap
    property int toolBoxWidth: 236
    property int toolColumnWidth: 58
    property int toolTimerArrowSpacing: 0
    property int toolArrowHorizontalPadding: 4
    // Every box is as tall as the spindle's in CSS mode, the tallest content
    // (the RPM and the surface speed, one over the other).
    readonly property int boxHeight: 2 * root.cssInputHeight + root.cssSpacing + 2 * root.boxPadding

    implicitHeight: root.boxHeight
    implicitWidth: boxesRow.implicitWidth

    // One of the boxes: the card styling around its contents. Its border
    // flashes red as a reached limit's (LimitFrame) while ``reached``.
    component Box: LimitFrame {
        id: box
        default property alias content: contentRow.data
        //: its contents in the middle rather than at the left - the tool's,
        //: with no next tool
        property bool centerContent: false
        Layout.preferredHeight: root.boxHeight
        Layout.preferredWidth: contentRow.implicitWidth + 2 * root.boxHorizontalPadding
        color: Theme.surfaceAlt   // as the Manual Turning DRO's boxes
        normalBorderColor: Theme.outline
        normalBorderWidth: Theme.hairline

        RowLayout {
            id: contentRow
            anchors.verticalCenter: parent.verticalCenter
            x: box.centerContent ? Math.round((box.width - width) / 2) : root.boxHorizontalPadding
            spacing: Theme.spacingSmall
        }
    }

    RowLayout {
        id: boxesRow
        anchors.fill: parent
        // as the DRO is from the S box (ProgramsTabRoot.gap)
        spacing: Theme.paneGap

        // ---- Spindle ------------------------------------------------------
        Box {
            RowLayout {
                Layout.preferredWidth: root.labelWidth
                Layout.preferredHeight: Theme.buttonHeight
                spacing: 0

                Text {
                    Layout.fillWidth: true
                    text: "S"
                    color: Theme.foreground
                    font.pixelSize: 40
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                }

                Text {
                    Layout.alignment: Qt.AlignLeft | Qt.AlignBottom
                    text: "[" + root.viewModel.spindleOverridePercent + "%]"
                    color: Theme.foregroundSubtle
                    font.pixelSize: Theme.fontSmall
                    font.bold: true
                }
            }

            // RPM mode — single box, same height as the feed box.
            RowLayout {
                Layout.alignment: Qt.AlignVCenter
                visible: !(root.viewModel.spindleIsCss)
                spacing: Theme.spacingSmall

                OutlinedValue {
                    Layout.preferredWidth: root.valueBoxWidth
                    Layout.preferredHeight: root.inputHeight
                    fontSize: 25
                    text: root.viewModel.spindleRpmText
                }

                Text {
                    Layout.preferredWidth: root.unitsWidth
                    text: "RPM"
                    color: Theme.foregroundSubtle
                    font.pixelSize: Theme.fontTitle
                    verticalAlignment: Text.AlignVCenter
                }
            }

            // CSS mode — two shorter boxes (RPM + surface speed), tighter spacing.
            ColumnLayout {
                Layout.alignment: Qt.AlignVCenter
                visible: root.viewModel.spindleIsCss
                spacing: root.cssSpacing

                RowLayout {
                    spacing: Theme.spacingSmall

                    OutlinedValue {
                        Layout.preferredWidth: root.valueBoxWidth
                        Layout.preferredHeight: root.cssInputHeight
                        fontSize: 18
                        text: root.viewModel.spindleRpmText
                    }

                    Text {
                        Layout.preferredWidth: root.unitsWidth
                        text: "RPM"
                        color: Theme.foregroundSubtle
                        font.pixelSize: Theme.fontBody
                        verticalAlignment: Text.AlignVCenter
                    }
                }

                RowLayout {
                    spacing: Theme.spacingSmall

                    OutlinedValue {
                        Layout.preferredWidth: root.valueBoxWidth
                        Layout.preferredHeight: root.cssInputHeight
                        fontSize: 18
                        text: root.viewModel.cssValueText
                    }

                    Text {
                        Layout.preferredWidth: root.unitsWidth
                        text: "m/min"
                        color: Theme.foregroundSubtle
                        font.pixelSize: Theme.fontBody
                        verticalAlignment: Text.AlignVCenter
                    }
                }
            }
        }

        // ---- Movement: Feed / Rapid ---------------------------------------
        Box {
            id: movementBox
            // the override at 0%: nothing moves - the box and the 0% flash red
            reached: root.viewModel.movementOverrideStopped
            RowLayout {
                Layout.preferredWidth: root.labelWidth
                Layout.preferredHeight: Theme.buttonHeight
                spacing: 0

                Text {
                    Layout.fillWidth: true
                    text: root.viewModel.movementLetter
                    color: Theme.foreground
                    font.pixelSize: 40
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                }

                Text {
                    Layout.alignment: Qt.AlignRight | Qt.AlignBottom
                    text: "[" + root.viewModel.movementOverridePercent + "%]"
                    // red as the border flashes (LimitFrame.flash), at 0%
                    color: movementBox.mix(Theme.foregroundSubtle, movementBox.reachedColor, movementBox.flash)
                    font.pixelSize: Theme.fontSmall
                    font.bold: true
                }
            }

            OutlinedValue {
                Layout.preferredWidth: root.valueBoxWidth
                Layout.preferredHeight: root.inputHeight
                Layout.alignment: Qt.AlignVCenter
                fontSize: 25
                text: root.viewModel.movementValueText
            }

            Text {
                Layout.preferredWidth: root.unitsWidth
                text: root.viewModel.movementUnitsText
                color: Theme.foregroundSubtle
                font.pixelSize: Theme.fontTitle
                verticalAlignment: Text.AlignVCenter
            }
        }

        // ---- Tool: current and next, with the time until the next tool change.
        Box {
            Layout.preferredWidth: root.toolBoxWidth
            // Current alone, with no tool after it: in the middle of the box
            centerContent: !root.viewModel.hasNextTool

            ColumnLayout {
                Layout.preferredWidth: root.toolColumnWidth
                Layout.minimumWidth: root.toolColumnWidth
                Layout.maximumWidth: root.toolColumnWidth
                Layout.alignment: Qt.AlignVCenter | Qt.AlignLeft
                spacing: 8

                Text {
                    Layout.fillWidth: true
                    text: "Current"
                    color: Theme.foregroundSubtle
                    font.pixelSize: Theme.fontBody
                    horizontalAlignment: Text.AlignHCenter
                }

                Text {
                    Layout.fillWidth: true
                    text: root.viewModel.currentLoadedToolText
                    color: Theme.foreground
                    font.pixelSize: 26
                    horizontalAlignment: Text.AlignHCenter
                }
            }

            Item {
                Layout.fillWidth: true
                Layout.minimumWidth: 56
                Layout.preferredWidth: 80
                Layout.preferredHeight: 50
                visible: root.viewModel.hasNextTool

                Text {
                    anchors.horizontalCenter: parent.horizontalCenter
                    anchors.bottom: toolArrow.top
                    anchors.bottomMargin: root.toolTimerArrowSpacing
                    visible: text !== ""
                    text: root.viewModel.nextToolTimeText
                    color: Theme.foreground
                    font.pixelSize: Theme.fontSmall
                    font.family: "monospace"
                }

                Canvas {
                    id: toolArrow
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.leftMargin: root.toolArrowHorizontalPadding
                    anchors.rightMargin: root.toolArrowHorizontalPadding
                    anchors.verticalCenter: parent.verticalCenter
                    anchors.verticalCenterOffset: 16
                    height: 16
                    implicitWidth: 80
                    onWidthChanged: requestPaint()
                    onPaint: {
                        var ctx = getContext("2d")
                        var middle = height / 2
                        var tip = width - 2
                        ctx.clearRect(0, 0, width, height)
                        ctx.strokeStyle = Theme.foregroundSubtle
                        ctx.lineWidth = 2
                        ctx.lineCap = "round"
                        ctx.lineJoin = "round"
                        ctx.beginPath()
                        ctx.moveTo(1, middle)
                        ctx.lineTo(tip, middle)
                        ctx.lineTo(tip - 7, middle - 6)
                        ctx.moveTo(tip, middle)
                        ctx.lineTo(tip - 7, middle + 6)
                        ctx.stroke()
                    }
                }
            }

            ColumnLayout {
                Layout.preferredWidth: root.toolColumnWidth
                Layout.minimumWidth: root.toolColumnWidth
                Layout.maximumWidth: root.toolColumnWidth
                Layout.alignment: Qt.AlignVCenter | Qt.AlignRight
                visible: root.viewModel.hasNextTool
                spacing: 8

                Text {
                    Layout.fillWidth: true
                    text: "Next"
                    color: Theme.foregroundSubtle
                    font.pixelSize: Theme.fontBody
                    horizontalAlignment: Text.AlignHCenter
                }

                Text {
                    Layout.fillWidth: true
                    text: root.viewModel.nextToolText
                    color: Theme.foreground
                    font.pixelSize: 26
                    horizontalAlignment: Text.AlignHCenter
                }
            }
        }

        // Program options live beside S/F/T in both modes. They no longer
        // consume a separate bar below the code viewer.
        Item { Layout.fillWidth: true }

        // Optional Stop: a tap OFF / ONCE (on for the next M1), a hold ON
        ProgramOptionButton {
            id: optionalStopButton
            readonly property int mode: root.simulation
                                        ? (root.simulationViewModel ? root.simulationViewModel.optionalStopMode
                                                                    : OptionalStop.OFF)
                                        : (root.actions ? root.actions.optionalStopMode : OptionalStop.OFF)
            // as tall as the S / F / T boxes
            Layout.preferredHeight: root.boxHeight
            Layout.preferredWidth: root.optionWidth
            Layout.leftMargin: root.optionSpacing
            title: "Optional\nStop (M1)"
            holdable: true
            on: mode === OptionalStop.ON
            once: mode === OptionalStop.ONCE
            enabled: root.simulation
                     ? !!root.simulationViewModel && !root.moving && !root.simulationViewModel.loading
                     : !!root.actions && root.actions.optionalStopAction.enabled
            onTapped: root.simulation ? root.simulationViewModel.tapOptionalStop() : root.actions.tapOptionalStop()
            onHeld: root.simulation ? root.simulationViewModel.holdOptionalStop() : root.actions.holdOptionalStop()
        }

        ProgramOptionButton {
            id: skipBlocksButton
            // as tall as the S / F / T boxes
            Layout.preferredHeight: root.boxHeight
            Layout.preferredWidth: root.optionWidth
            // with the row's spacing, optionGap between the two; optionGap at the right
            Layout.leftMargin: root.optionGap - boxesRow.spacing
            Layout.rightMargin: root.optionGap
            title: "Skip [/]\nBlocks"
            enabled: root.simulation
                     ? !!root.simulationViewModel && !root.moving && !root.simulationViewModel.loading
                     : !!root.actions && root.actions.blockDeleteAction.enabled
            on: root.simulation
                ? !!root.simulationViewModel && root.simulationViewModel.blockDelete
                : !!root.actions && root.actions.blockDeleteAction.checked
            onTapped: {
                if (root.simulation)
                    root.simulationViewModel.setBlockDelete(!on)
                else
                    root.actions.setBlockDeleteEnabled(!on)
            }
        }

    }
}
