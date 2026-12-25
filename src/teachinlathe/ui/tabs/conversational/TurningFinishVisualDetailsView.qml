import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import tabs.conversational.profile_canvas
import theme
import "define_radial_profile" as Radial
import common

Item {
    id: root
    anchors.fill: parent
    // The view model of the operation this edits (OperationEditorViewModel.py):
    // the one place what the view shows comes from, and every edit goes to
    required property var editor
    readonly property var op: editor.operation
    readonly property var _undercut: op.undercut_parameters || ({})

    readonly property var workpiece: editor.workpiece || ({})
    readonly property var toolCard: editor.toolCard
    readonly property real p1X: Number(op.p1_x || 0)
    readonly property real p1Z: Number(op.p1_z || 0)
    readonly property var _clearance: op.tool_clearance || ({})
    readonly property real clearanceX: Number(_clearance.x || 0)
    readonly property real clearanceZ: Number(_clearance.z || 0)
    // where the tool stands before and after each pass: P1 plus the tool clearance
    readonly property var _toolStart: editor.toolStart
    readonly property real toolX: Number(_toolStart.x)
    readonly property real toolZ: Number(_toolStart.z)
    readonly property var _st: op.initial_stock_to_leave || ({})
    readonly property real stockRadial: Number(_st.radial || 0)
    readonly property real stockAxial: Number(_st.axial || 0)
    readonly property bool hasStock: stockRadial !== 0 || stockAxial !== 0
    readonly property int passesCount: Number(op.passes_count || 1)
    readonly property string direction: op.finishing_direction || "towards_z_minus"
    readonly property bool addUndercut: !!op.add_undercut
    readonly property real undercutRadius: Number(_undercut.radius === undefined ? 0.4 : _undercut.radius)
    readonly property real undercutDepth: Number(_undercut.depth === undefined ? 0.4 : _undercut.depth)
    readonly property real undercutLength: Number(_undercut.length === undefined ? 2.5 : _undercut.length)

    // the profile of the turning it finishes, with the undercut when it has one
    readonly property var _parentProfile: editor.parentProfile || ({})
    readonly property string profileType: _parentProfile.profile_type || "od"
    readonly property var primitives: {
        var next = JSON.parse(JSON.stringify(_parentProfile.profile_primitives || []))
        if (addUndercut && next.length > 1) {
            next[1].blend = {
                type: "undercut_din509", chamfer_width: 0, fillet_radius: 0,
                undercut_radius: undercutRadius, undercut_depth: undercutDepth,
                undercut_length: undercutLength
            }
        }
        return next
    }

    readonly property var previewData: editor.preview
    signal openNumPadRequested(var field)

    // a change to the undercut: the whole undercut_parameters, as the
    // operation takes them
    function editUndercut(field, value) {
        var u = { radius: undercutRadius, depth: undercutDepth, length: undercutLength }
        u[field] = value
        editor.edit({ undercut_parameters: u })
    }

    function editStock(changes) { editor.edit({ initial_stock_to_leave: changes }) }

    // another operation: the drawing fitted to it
    onEditorChanged: profileCanvas.resetView()

    ColumnLayout {
        anchors.fill: parent
        // no margins: the header's cards on the window's background, then the
        // canvas's box; between them, the gap the left pane has between its cards
        spacing: Theme.spacingSmall

        OperationHeader {
            id: header
            editor: root.editor
            onOpenNumPadRequested: function(field) { root.openNumPadRequested(field) }
        }

        CanvasCard {
            Layout.fillWidth: true
            Layout.fillHeight: true

            ProfileCanvas {
                id: profileCanvas
                anchors.fill: parent
                showAxes: false
                showZeroLine: true
                selectable: false
                mirrorAcrossCenterline: true
                profileLineColor: "#6b7280"
                profileLineWidth: 1.5
                workpiece: root.workpiece
                primitives: root.primitives
                profileType: root.profileType
                // the passes, the last thick with arrows the way it cuts; the
                // initial stock, and its arrow, when there is one
                roughingPreview: root.previewData ? {
                    profile: root.previewData.profile,
                    offset: root.hasStock ? root.previewData.offset : [],
                    feeds: root.previewData.feeds,
                    rapids: root.previewData.rapids
                } : null
                // the stock box where it is on the canvas, scrolled with the cards
                stockToLeaveArrowRect: root.hasStock && stockBox.visible ? {
                    x: fieldsScroll.x + stockBox.x, y: fieldsScroll.y + stockBox.y - fieldsScroll.contentY,
                    width: stockBox.width, height: stockBox.height
                } : null
                fitInsetRight: fieldsScroll.width + tickBand
                fitPadding: 72
                markers: [{ x: root.p1X, z: root.p1Z, color: "#1565c0" }]

                OperationToolBox {
                    editor: root.editor
                    pickerWidth: root.width
                    x: (profileCanvas.width - width) / 2
                    y: 8
                }
                CanvasTool {
                    id: canvasTool
                    inset: profileCanvas.tickBand
                    view: root.toolCard && root.toolCard.view ? root.toolCard.view : null
                    pxPerMm: profileCanvas._scale
                    tipX: profileCanvas._cx(root.toolZ)
                    tipY: profileCanvas._cy(root.toolX)
                }
                fitExtraPositions: {
                    if (!canvasTool.drawn) return []
                    var points = canvasTool.outlineFromTip, result = []
                    for (var i = 0; i < points.length; i++)
                        result.push({ x: root.toolX + 2 * points[i].y, z: root.toolZ + points[i].x })
                    return result
                }
                onFitExtraPositionsChanged: if (!_manualView) _scheduleFit()
                Radial.GroovePointTag {
                    point: 1
                    axes: "XZ"
                    x: profileCanvas._cx(root.p1Z) + 12
                    y: profileCanvas._cy(root.p1X) - height - 12
                }

                Flickable {
                    id: fieldsScroll
                    width: fields.implicitWidth
                    readonly property real edgePadding: profileCanvas.tickBand
                    readonly property real fadeExtent: Theme.scrollFadeHeight * 2
                    height: profileCanvas.height - 2 * edgePadding
                    x: profileCanvas.width - width - edgePadding
                    y: edgePadding
                    contentWidth: width
                    contentHeight: fields.implicitHeight
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                    readonly property var cards: [stockBox, passesBox, directionBox, clearanceBox, p1Box, undercutBox]
                    // view state: the undercut card was just checked, and is
                    // to be scrolled into view once it has grown
                    property bool revealUndercut: false
                    // view state: where the list was scrolled to as the
                    // undercut card was unchecked - it slides from there to
                    // its new end once the card has shrunk; -1 none
                    property real collapseFrom: -1
                    // back from ``from`` - past the end now the content is
                    // shorter - to as far as it now goes
                    function settle(from) {
                        var end = Math.max(0, contentHeight - height)
                        if (from <= end) return
                        contentY = from
                        revealAnimation.to = end
                        revealAnimation.restart()
                    }
                    // scrolled, as little as it takes, so all of ``card`` shows
                    function reveal(card) {
                        var top = card.y, bottom = card.y + card.height
                        var target = contentY
                        if (bottom > contentY + height) target = bottom - height
                        if (top < target) target = top
                        target = Math.max(0, Math.min(target, contentHeight - height))
                        if (target === contentY) return
                        revealAnimation.to = target
                        revealAnimation.restart()
                    }
                    NumberAnimation {
                        id: revealAnimation
                        target: fieldsScroll
                        property: "contentY"
                        duration: 250
                        easing.type: Easing.OutCubic
                    }
                    function cardAtContentY(position) {
                        for (var i = 0; i < cards.length; i++) {
                            var card = cards[i]
                            if (card.visible && card.y < position && card.y + card.height > position)
                                return card
                        }
                        return null
                    }
                    readonly property var topCutCard: contentY > 0 ? cardAtContentY(contentY) : null
                    readonly property var bottomCutCard: contentY + height < contentHeight
                        ? cardAtContentY(contentY + height) : null

                    ColumnLayout {
                        id: fields
                        width: fieldsScroll.width
                        spacing: Theme.spacingSmall
                        // the stock on the part before the first pass: the
                        // Turning's it finishes leaves, or the operator's
                        StockToLeaveBox {
                            id: stockBox
                            Layout.alignment: Qt.AlignRight
                            title: root.editor.stockInherited ? "Inherited stock to leave" : "Initial stock to leave"
                            labelColor: profileCanvas.stockToLeaveColor
                            radial: root.stockRadial
                            axial: root.stockAxial
                            onRadialEdited: function(value) { root.editStock({ radial: value }) }
                            onAxialEdited: function(value) { root.editStock({ axial: value }) }
                            onOpenNumPadRequested: function(field) { root.openNumPadRequested(field) }
                        }
                        // the passes that stock is taken off in
                        PassesCountBox {
                            id: passesBox
                            Layout.alignment: Qt.AlignRight
                            passes: root.passesCount
                            maxPasses: root.editor.maxPassesCount
                            onPassesEdited: function(value) { root.editor.edit({ passes_count: value }) }
                        }
                        TurningFinishDirectionBox {
                            id: directionBox
                            Layout.alignment: Qt.AlignRight
                            direction: root.direction
                            onDirectionEdited: function(value) { root.editor.edit({ finishing_direction: value }) }
                        }
                        ToolClearanceBox {
                            id: clearanceBox
                            Layout.alignment: Qt.AlignRight
                            clearanceColor: profileCanvas.rapidColor
                            settingPrefix: "turning_finish"
                            xValue: root.clearanceX
                            zValue: root.clearanceZ
                            onClearanceEdited: function(patch) { root.editor.edit({ tool_clearance: patch }) }
                            onOpenNumPadRequested: function(field) { root.openNumPadRequested(field) }
                        }
                        TurningPointBox {
                            id: p1Box
                            Layout.alignment: Qt.AlignRight
                            point: 1
                            xValue: root.p1X; zValue: root.p1Z
                            onOpenNumPadRequested: function(field) { root.openNumPadRequested(field) }
                            onFieldEdited: function(axis, value) {
                                root.editor.edit(axis === "x" ? { p1_x: value } : { p1_z: value })
                            }
                        }
                        TurningUndercutBox {
                            id: undercutBox
                            visible: root.editor.undercutAvailable
                            Layout.alignment: Qt.AlignRight
                            added: root.addUndercut
                            radius: root.undercutRadius; depth: root.undercutDepth; length: root.undercutLength
                            onAddedEdited: function(on) {
                                fieldsScroll.revealUndercut = on
                                fieldsScroll.collapseFrom = on ? -1 : fieldsScroll.contentY
                                root.editor.edit({ add_undercut: on })
                            }
                            // grown by the check: into view; shrunk by the
                            // uncheck: slid back to the list's new end
                            onHeightChanged: {
                                if (fieldsScroll.revealUndercut && added) {
                                    fieldsScroll.revealUndercut = false
                                    Qt.callLater(fieldsScroll.reveal, undercutBox)
                                } else if (fieldsScroll.collapseFrom >= 0 && !added) {
                                    var from = fieldsScroll.collapseFrom
                                    fieldsScroll.collapseFrom = -1
                                    Qt.callLater(fieldsScroll.settle, from)
                                }
                            }
                            onOpenNumPadRequested: function(field) { root.openNumPadRequested(field) }
                            onFieldEdited: function(field, value) { root.editUndercut(field, value) }
                        }
                    }
                }

                Rectangle {
                    visible: !!fieldsScroll.topCutCard
                    x: fieldsScroll.x + (fieldsScroll.topCutCard ? fieldsScroll.topCutCard.x : 0)
                    y: fieldsScroll.y
                    width: fieldsScroll.topCutCard ? fieldsScroll.topCutCard.width : 0
                    height: fieldsScroll.topCutCard
                        ? Math.min(fieldsScroll.fadeExtent,
                                   fieldsScroll.topCutCard.y + fieldsScroll.topCutCard.height - fieldsScroll.contentY)
                        : 0
                    gradient: Gradient {
                        orientation: Gradient.Vertical
                        GradientStop { position: 0; color: Theme.surface }
                        GradientStop { position: 1; color: "transparent" }
                    }
                }
                Rectangle {
                    visible: !!fieldsScroll.bottomCutCard
                    x: fieldsScroll.x + (fieldsScroll.bottomCutCard ? fieldsScroll.bottomCutCard.x : 0)
                    width: fieldsScroll.bottomCutCard ? fieldsScroll.bottomCutCard.width : 0
                    height: fieldsScroll.bottomCutCard
                        ? Math.min(fieldsScroll.fadeExtent,
                                   fieldsScroll.contentY + fieldsScroll.height - fieldsScroll.bottomCutCard.y)
                        : 0
                    y: fieldsScroll.y + fieldsScroll.height - height
                    gradient: Gradient {
                        orientation: Gradient.Vertical
                        GradientStop { position: 0; color: "transparent" }
                        GradientStop { position: 1; color: Theme.surface }
                    }
                }
                CanvasViewButtons { canvas: profileCanvas; showMirror: false }
            }
        }
    }
}
