import QtQuick
import QtQuick.Layouts
import theme
import "ToolTitles.js" as ToolTitles

// One turning tool, as a card:
//
//       ┌──────────┐
//       │ [insert] │  C(80°) 06xx04
//   #1  │          │  Front:   95°      Radius:  0.4 mm
//       │          │  Back:     5°
//       └──────────┘
//
// The drawing is as tall as the card, less a thin padding; the designation
// is as far from the card's top as the drawing is. The ISO designation is
// coloured by part: shape blue, size in the insert's own colour, the
// thickness plain, the nose radius green, as the tip radius is. The tip
// angle is not repeated: the shape in the title says it, C(80°).
Rectangle {
    id: root

    property var view: null            // TurningToolView
    signal tapped()

    //: Height of the insert drawing, in pixels; the card is this plus its padding.
    property real thumbnailSize: 120
    //: Space between the card's edge and what is on it, in pixels.
    property real padding: 8
    //: Distance from the card's top to the designation's, and from the
    //: card's bottom to the figures', in pixels: the same as the drawing's.
    property real titleTop: padding

    //: Debug: outline the figures grid and each of its cells.
    property bool showGridBorders: false
    //: Experiment: the figures grid's four columns all one width.
    property bool equalColumns: true

    readonly property color radiusColor: Theme.success

    function deg(v) { return Number(Number(v).toFixed(2)) + "°" }
    function mm(v) { return Number(Number(v).toFixed(3)) + " mm" }

    implicitHeight: Math.max(thumbnailSize + 2 * padding,
                             2 * titleTop + title.implicitHeight + divider.anchors.topMargin
                             + divider.height + Theme.spacingSmall + figures.implicitHeight)

    radius: Theme.radius
    color: area.pressed ? Theme.hover : Theme.surface
    border.width: Theme.hairline
    border.color: Theme.outline

    MouseArea {
        id: area
        anchors.fill: parent
        onClicked: root.tapped()
    }

    Row {
        anchors.fill: parent
        anchors.margins: root.padding
        spacing: Theme.spacingSmall

        // ── The tool's id, before its drawing ───────────────────────────
        // As wide as a two-digit id whatever its own, so "#1" and "#13"
        // leave the figures the same width and every card's grid lines up.
        Text {
            id: toolId
            anchors.verticalCenter: parent.verticalCenter
            width: Math.max(implicitWidth, idWidth.advanceWidth)
            text: root.view ? "#" + root.view.cuttingToolId : ""
            color: Theme.foreground
            font.pixelSize: Theme.fontBody
            font.bold: true

            TextMetrics {
                id: idWidth
                font: toolId.font
                text: "#00"
            }
        }

        // ── The drawing, the card's full height ─────────────────────────
        InsertThumbnail {
            id: thumbnail
            view: root.view
            size: parent.height
            padding: 10
        }

        // ── The designation at the top, its figures right under it ──────
        Item {
            width: parent.width - toolId.width - thumbnail.width - 2 * parent.spacing
            height: parent.height

            Text {
                id: title
                // titleTop below the card's top.
                anchors.top: parent.top
                anchors.topMargin: root.titleTop - root.padding
                width: parent.width
                elide: Text.ElideRight
                textFormat: Text.StyledText
                text: ToolTitles.richTitle(root.view, Theme)
                color: Theme.foreground
                font.pixelSize: Theme.fontLarge
                font.bold: true
            }

            TitleDivider {
                id: divider
                anchors.top: title.bottom
                width: parent.width
            }

            // ── The spindle direction, in the bottom right corner ───────
            SpindleDirectionIcon {
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                clockwise: root.view ? root.view.clockwise : null
            }

            // Angles in the first two columns, the tip radius in the last
            // two, a rule between them; labels left-aligned, values right-aligned. The
            // last column takes what width is left, so the grid spans the card.
            //
            //   Front:   95°  │  Radius:  0.4 mm      (a round insert: Ø its diameter)
            //   Back:     5°  │
            Rectangle {
                anchors.fill: figures
                visible: root.showGridBorders
                color: "transparent"
                border.width: 1
                border.color: Theme.danger
            }

            GridLayout {
                id: figures
                // right under the title
                anchors.top: divider.bottom
                anchors.topMargin: Theme.spacingSmall
                width: parent.width
                columns: 4
                rowSpacing: 8
                columnSpacing: 12

                // One column's width when they are all equal: what is left
                // after the gaps.
                readonly property real equalWidth:
                    (width - 3 * columnSpacing) / columns

                component Figure: Text {
                    color: Theme.foreground
                    font.pixelSize: Theme.fontBody
                    Layout.preferredWidth: root.equalColumns ? figures.equalWidth : -1
                    Layout.maximumWidth: root.equalColumns ? figures.equalWidth : Number.POSITIVE_INFINITY

                    Rectangle {
                        anchors.fill: parent
                        visible: root.showGridBorders
                        color: "transparent"
                        border.width: 1
                        border.color: Theme.accent
                    }
                }

                Figure { text: "Front:" }
                Figure {
                    Layout.alignment: Qt.AlignRight
                    horizontalAlignment: Text.AlignRight
                    text: root.view ? root.deg(root.view.frontAngle) : ""
                }
                // a round insert has a diameter where the others have a nose radius
                Figure {
                    id: radiusLabel
                    color: root.radiusColor
                    text: !root.view ? "" : root.view.isRound ? "Ø" : "Radius:"
                }
                Figure {
                    Layout.fillWidth: true
                    elide: Text.ElideRight
                    horizontalAlignment: Text.AlignRight
                    color: root.radiusColor
                    text: !root.view ? ""
                          : root.mm(root.view.isRound ? root.view.ic : root.view.noseRadiusMm)
                }

                Figure { text: "Back:" }
                Figure {
                    Layout.alignment: Qt.AlignRight
                    horizontalAlignment: Text.AlignRight
                    text: root.view ? root.deg(root.view.backAngle) : ""
                }
                Figure {}
                Figure {}
            }

            // The rule between the angles and the radius, in the middle of
            // the gap - drawn over the grid, so every gap stays one width.
            Rectangle {
                x: figures.x + radiusLabel.x - figures.columnSpacing / 2
                anchors.top: figures.top
                anchors.bottom: figures.bottom
                width: Theme.hairline
                color: Theme.outline
            }
        }
    }
}
