// ThreadTaperBox.qml — a G33 thread's entry and exit tapers, laid over the
// profile canvas, as G76's L and E: over a taper the tool goes the whole
// thread height in (entry) or out (exit), still synchronized with the
// spindle. Each is None, a slope at one of the angles offered to the Z axis
// (45°: as long as the thread is high), or one to five turns of the lead.
// It shows what it is given and reports each edit as a patch of that taper.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import theme
import TeachInLathe

CanvasBox {
    id: root

    // each {mode: a ThreadCut.Taper, turns, angle}, as the operation has it
    property var entryTaper: ({})
    property var exitTaper: ({})

    signal entryTaperEdited(var patch)
    signal exitTaperEdited(var patch)

    // the modes offered, in the order the box lists them, and their names
    readonly property var modes: [ThreadCut.NoTaper, ThreadCut.Angle, ThreadCut.Turns]
    readonly property var modeNames: ["None", "Angle", "Turns"]
    // the slopes offered, degrees to the Z axis: 60° short and steep, 15°
    // long and gentle - 45° as long as the thread is high
    readonly property var angles: [15, 30, 45, 60]
    // the turns offered
    readonly property var turns: [1, 2, 3, 4, 5]

    // a taper's mode, a ThreadCut.Taper: none when it says none
    function modeOf(taper) {
        return taper && taper.mode !== undefined ? Number(taper.mode) : ThreadCut.NoTaper
    }

    // one taper's row in the grid: its label, its mode, and its angle or its turns
    component TaperLabel: Label { font.pixelSize: Theme.fontBody }
    component TaperMode: ValueDropdown {
        property var taper: ({})
        readonly property int mode: root.modeOf(taper)
        signal edited(var patch)
        model: root.modeNames
        selectedIndex: root.modes.indexOf(mode)
        onPicked: function(index) { edited({ mode: root.modes[index] }) }
    }
    component TaperLength: RowLayout {
        id: length
        property var taper: ({})
        readonly property int mode: root.modeOf(taper)
        signal edited(var patch)
        spacing: 0
        // none shown for a value not offered (an older operation's)
        ValueDropdown {
            visible: length.mode === ThreadCut.Angle
            model: root.angles
            textOf: function(v) { return v + "°" }
            selectedIndex: root.angles.indexOf(Number(length.taper.angle))
            onPicked: function(index) { length.edited({ angle: root.angles[index] }) }
        }
        ValueDropdown {
            visible: length.mode === ThreadCut.Turns
            model: root.turns
            selectedIndex: root.turns.indexOf(Number(length.taper.turns))
            onPicked: function(index) { length.edited({ turns: root.turns[index] }) }
        }
    }

    GridLayout {
        columns: 3
        columnSpacing: Theme.spacing
        rowSpacing: 20

        TaperLabel { text: "Entry Taper" }
        TaperMode {
            taper: root.entryTaper
            onEdited: function(patch) { root.entryTaperEdited(patch) }
        }
        TaperLength {
            taper: root.entryTaper
            onEdited: function(patch) { root.entryTaperEdited(patch) }
        }

        TaperLabel { text: "Exit Taper" }
        TaperMode {
            taper: root.exitTaper
            onEdited: function(patch) { root.exitTaperEdited(patch) }
        }
        TaperLength {
            taper: root.exitTaper
            onEdited: function(patch) { root.exitTaperEdited(patch) }
        }
    }
}
