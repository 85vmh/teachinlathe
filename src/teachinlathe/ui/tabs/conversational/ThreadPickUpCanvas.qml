// ThreadPickUpCanvas.qml — what picking up a thread looks like, drawn large:
// the end of a screw - a plain shank, then the thread to its chamfered end,
// its roots rounded - and the tip of a threading insert, rounded to match,
// that comes in to the fourth groove, part of the way in, feels for one flank and
// the other and settles between them - the groove red while the tip is off its
// middle, green over it - where the operator puts the tool's tip
// before Done. Played over and over while it shows and ``playing``. An OD thread's material
// over the grooves, the insert coming up from below; an ID thread's turned
// upside down. Only a picture: no pan, no zoom, nothing taken from the
// operation but OD / ID.
import QtQuick
import QtQuick.Shapes
import theme

Item {
    id: root

    // whether the thread is internal: the drawing turned upside down
    property bool internal: false
    // where the crest line is, of the height: the material on one side of
    // it, the insert on the other
    property real crestRatio: 0.5
    // the tool the thread is picked up with, its number in a circle on the
    // insert; 0: none
    property int toolNo: 0
    // whether the animation plays: the insert out where it starts while not,
    // and the animation from its start each time it does again
    property bool playing: true
    // the inserts' colour (ToolBox), the material's and its outline's
    property color insertColor: "#e5a93b"
    property color materialColor: Theme.surfaceSunken
    property color threadColor: "#455a64"

    // the grooves on the left of the middle one, and how far in the insert's
    // tip is, of the groove's depth
    readonly property int groovesLeft: 3
    readonly property real tipDepthFraction: 0.5

    // the thread's form: flanks at 30° to the radius (60° between them), a
    // flat crest this much of the pitch, the root rounded - and the insert's
    // tip rounded as much, so that it fits the groove at its full depth
    readonly property real tanHalfAngle: Math.tan(30 * Math.PI / 180)
    readonly property real crestFraction: 0.18
    readonly property real rootRadiusFraction: 0.1

    // the pitch on screen: three grooves and a bit of plain shank left of the
    // middle one, three and the chamfer right of it, across the width; never so
    // big the insert leaves the height
    readonly property real pitch: Math.max(1, Math.min(width / (2 * groovesLeft + 2.1), height * 0.22))
    readonly property real rootRadius: pitch * rootRadiusFraction
    // the flanks' sharp V, how deep from the crest to where they would meet
    readonly property real sharpDepth: pitch * (1 - crestFraction) / (2 * tanHalfAngle)
    // the round root's centre below the crest, and the groove's depth
    readonly property real rootCentreDepth: sharpDepth - 2 * rootRadius   // r / sin 30°
    readonly property real depth: rootCentreDepth + rootRadius
    // the crest line: the part's surface, the insert's side of it
    readonly property real crestY: height * crestRatio
    // +1: the material down the screen (ID), -1: up it (OD)
    readonly property real intoMaterial: internal ? 1 : -1
    // the middle groove: a little shank and three grooves left of it
    readonly property real centreX: (groovesLeft + 0.65) * pitch

    // where the thread starts (the shank's end), the chamfer at the part's
    // end - at 45°, from the middle of the crest after the third groove right
    // of the middle one to a little deeper than the root - and its face
    readonly property real threadStartX: centreX - (groovesLeft + 0.5) * pitch
    readonly property real chamferDepth: depth * 1.15
    readonly property real chamferStartX: centreX + (groovesLeft + 0.5) * pitch
    readonly property real faceX: chamferStartX + chamferDepth

    // How deep the part's outline is at ``x``, from the crest into the
    // material: the thread's groove there (none along the shank) or the
    // chamfer, whichever is deeper.
    function depthAt(x) {
        var d = 0
        if (x >= threadStartX) {
            var u = Math.abs(x - centreX - Math.round((x - centreX) / pitch) * pitch)
            var tangent = rootRadius * Math.cos(30 * Math.PI / 180)
            d = u < tangent ? rootCentreDepth + Math.sqrt(rootRadius * rootRadius - u * u)
                            : Math.max(0, sharpDepth - u / tanHalfAngle)
        }
        if (x > chamferStartX) d = Math.max(d, x - chamferStartX)
        return d
    }

    // the part's outline from the left edge to its face, a point a pixel,
    // then up the face to the edge
    readonly property var outline: {
        var pts = []
        for (var x = 0; x < faceX; x += 1)
            pts.push(Qt.point(x, crestY + intoMaterial * depthAt(x)))
        pts.push(Qt.point(faceX, crestY + intoMaterial * chamferDepth))
        pts.push(Qt.point(faceX, internal ? height : 0))
        return pts
    }
    // the middle groove alone, from where its flank leaves the crest to where
    // the other comes back to it, a point a pixel: what lights up as the
    // insert's tip finds it - its outline open, its fill closed along the crest
    readonly property real middleGrooveHalfWidth: sharpDepth * tanHalfAngle
    readonly property var middleGroove: {
        var pts = []
        var from = centreX - middleGrooveHalfWidth, to = centreX + middleGrooveHalfWidth
        for (var x = from; x < to; x += 1)
            pts.push(Qt.point(x, crestY + intoMaterial * depthAt(x)))
        pts.push(Qt.point(to, crestY))
        return pts
    }
    readonly property var middleGrooveArea: middleGroove.concat([middleGroove[0]])
    // the material: the outline closed along the edge back to where it starts
    readonly property var material: outline.concat([Qt.point(0, internal ? height : 0), outline[0]])

    // the insert, drawn in its own box (insertBox) - its tip rounded as the
    // root is, its flanks at the thread's angle, its body away from the
    // material - and put where its tip is by the box's x / y alone, so moving
    // it draws nothing again
    readonly property real tipDepthY: crestY + intoMaterial * depth * tipDepthFraction
    readonly property real insertLength: depth * 2.6
    readonly property real insertHalfBack: insertLength * tanHalfAngle
    // round the outline in its box, for its stroke
    readonly property real insertMargin: 2
    readonly property real insertBoxHeight: insertLength - rootRadius + 2 * insertMargin
    // where in its box the tip is: the top middle (OD), the bottom middle (ID)
    readonly property point tipInBox: Qt.point(insertMargin + insertHalfBack,
                                               internal ? insertBoxHeight - insertMargin : insertMargin)
    readonly property var insertOutline: {
        // drawn tip up, from where its flanks would meet (0, 0): the tip's
        // arc round (0, 2r) between its tangents at ±60°, then the flanks to
        // the back; then put in the box, turned upside down for ID
        var r = rootRadius, pts = []
        for (var t = -60; t <= 60; t += 5) {
            var a = t * Math.PI / 180
            pts.push(Qt.point(r * Math.sin(a), 2 * r - r * Math.cos(a)))
        }
        pts.push(Qt.point(insertHalfBack, insertLength))
        pts.push(Qt.point(-insertHalfBack, insertLength))
        pts.push(pts[0])
        var dx = insertMargin + insertHalfBack, dy = insertMargin - r
        return pts.map(function(p) {
            var y = p.y + dy
            return Qt.point(p.x + dx, internal ? insertBoxHeight - y : y)
        })
    }
    // how far the tip can go to either side in the groove at its depth before
    // its flank touches the groove's: the insert is the groove's shape, its
    // flanks parallel to the groove's, as far out as it is short of the root
    readonly property real flankPlay: (1 - tipDepthFraction) * depth * tanHalfAngle
    // Where it starts, away from the material: its back this far in from the
    // edge, as the boxes over the picture are - so as far out as it goes (ID:
    // under the tool box, which is over it).
    property real edgePadding: Theme.spacing
    readonly property real startTipY: internal ? edgePadding + tipInBox.y
                                               : height - edgePadding - (insertBoxHeight - tipInBox.y)
    readonly property real approachDistance: Math.max(0, Math.abs(startTipY - tipDepthY))

    // view state: animation - where the tip is in the animation, as a
    // fraction of the play to the right flank (-1: touching the left one) and
    // of the approach still to go (1: out where it starts, 0: in)
    property real side: 0.3
    property real approach: 1

    // The middle groove's colour as the tip moves: none while the tip is
    // out, red once it is in - as it comes in - but off the middle, green over
    // the middle.
    readonly property real middleTolerance: 0.12
    readonly property color offMiddleColor: Theme.danger
    readonly property color onMiddleColor: Theme.success
    // where the tip is shown: where the animation has it while it plays,
    // out where it starts while not
    readonly property real shownSide: playing ? side : startSide
    readonly property real shownApproach: playing ? approach : 1
    readonly property real startSide: 0.3

    // the insert on its way in, or in: from when the approach starts
    readonly property bool infeedStarted: shownApproach < 1
    // the tip past the crest line, into the groove: from partway through
    // the approach on
    readonly property bool tipIn: depth * tipDepthFraction - shownApproach * approachDistance > 0
    readonly property color grooveColor: !tipIn ? "transparent"
        : Math.abs(shownSide) <= middleTolerance ? onMiddleColor : offMiddleColor

    readonly property real tipX: centreX + shownSide * flankPlay
    readonly property real tipY: tipDepthY - intoMaterial * shownApproach * approachDistance

    // The picture and its animation, made again when it turns OD / ID or
    // changes size: drawn afresh - a Shape whose path changes can keep what it
    // drew before (Qt 6.4) - and the animation from its start.
    Repeater {
        model: [{ internal: root.internal, width: Math.round(root.width), height: Math.round(root.height) }]
        delegate: Item {
            width: root.width
            height: root.height

            // in, feeling for one flank and the other, settled between them for a
            // while, then again from the start; from the start too each time it
            // plays again
            SequentialAnimation {
                running: root.playing && root.visible && root.width > 0
                loops: Animation.Infinite
                // out, a little off the middle
                PropertyAction { target: root; property: "approach"; value: 1 }
                PropertyAction { target: root; property: "side"; value: root.startSide }
                PauseAnimation { duration: 400 }
                // in to the groove, part of the way down
                NumberAnimation { target: root; property: "approach"; to: 0; duration: 1200; easing.type: Easing.OutCubic }
                PauseAnimation { duration: 300 }
                // to the left flank, to the right one
                NumberAnimation { target: root; property: "side"; to: -1; duration: 700; easing.type: Easing.InOutQuad }
                PauseAnimation { duration: 250 }
                NumberAnimation { target: root; property: "side"; to: 1; duration: 1000; easing.type: Easing.InOutQuad }
                PauseAnimation { duration: 250 }
                // between them: green, for a while
                NumberAnimation { target: root; property: "side"; to: 0; duration: 600; easing.type: Easing.InOutQuad }
                PauseAnimation { duration: 3000 }
            }

            Shape {
                anchors.fill: parent
                // smooth edges (Qt 6.4 has no curve renderer): drawn once into a
                // multisampled layer
                layer.enabled: true
                layer.samples: 4

                ShapePath {
                    fillColor: root.materialColor
                    strokeColor: "transparent"
                    PathPolyline { path: root.material }
                }
                ShapePath {
                    fillColor: "transparent"
                    strokeColor: root.threadColor
                    strokeWidth: 3
                    joinStyle: ShapePath.RoundJoin
                    PathPolyline { path: root.outline }
                }
            }

            // the middle groove lit up: filled lightly, its flanks and root over the
            // thread's outline - not across the crest. Always shown, transparent while
            // the tip is out: a Shape hidden as its path changes may not draw it
            // again when shown (Qt 6.4)
            Shape {
                anchors.fill: parent
                layer.enabled: true
                layer.samples: 4

                ShapePath {
                    fillColor: Qt.rgba(root.grooveColor.r, root.grooveColor.g, root.grooveColor.b,
                                       root.tipIn ? 0.3 : 0)
                    strokeColor: "transparent"
                    PathPolyline { path: root.middleGrooveArea }
                }
                ShapePath {
                    fillColor: "transparent"
                    strokeColor: root.grooveColor
                    strokeWidth: 4
                    joinStyle: ShapePath.RoundJoin
                    capStyle: ShapePath.RoundCap
                    PathPolyline { path: root.middleGroove }
                }
            }

            Shape {
                id: insertBox
                x: root.tipX - root.tipInBox.x
                y: root.tipY - root.tipInBox.y
                width: 2 * (root.insertHalfBack + root.insertMargin)
                height: root.insertBoxHeight
                // smooth edges (Qt 6.4 has no curve renderer): drawn once into a
                // multisampled layer
                layer.enabled: true
                layer.samples: 4

                ShapePath {
                    fillColor: root.insertColor
                    strokeColor: Qt.darker(root.insertColor, 1.6)
                    strokeWidth: 2
                    joinStyle: ShapePath.MiterJoin
                    PathPolyline { path: root.insertOutline }
                }

                // its number, in a circle on its body
                Rectangle {
                    visible: root.toolNo > 0
                    readonly property real along: root.insertLength * 0.62
                    width: root.insertLength * 0.36
                    height: width
                    radius: width / 2
                    x: root.tipInBox.x - width / 2
                    y: root.tipInBox.y - root.intoMaterial * along - height / 2
                    color: "transparent"
                    border.color: "black"
                    border.width: 2
                    Text {
                        anchors.centerIn: parent
                        text: "T" + root.toolNo
                        color: "black"
                        font.pixelSize: Math.max(10, parent.width * 0.38)
                        font.bold: true
                    }
                }
            }
        }
    }
}
