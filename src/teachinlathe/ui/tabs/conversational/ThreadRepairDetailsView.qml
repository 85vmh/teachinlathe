// ThreadRepairDetailsView.qml — a Thread Repair, as a stack of two pages
// (its editor's page, a ThreadPickUp.Page): ThreadPickUp, where the thread
// already cut is picked up - the tool, OD / ID, what the machine shows now and
// Done (ThreadPickUpView) - and then how it is cut, G33 Threading's page
// (G33ThreadingVisualDetailsView) with the thread picked up in place of the
// tool and the infeed radial. Which shows is the editor's.
import QtQuick
import QtQuick.Layouts
import TeachInLathe

Item {
    id: root
    anchors.fill: parent

    // The view model of the operation this edits (ThreadRepairEditorViewModel)
    required property var editor

    signal openNumPadRequested(var field)

    StackLayout {
        anchors.fill: parent
        currentIndex: root.editor.page === ThreadPickUp.Threading ? 1 : 0

        // ThreadPickUp
        Item {
            ThreadPickUpView {
                editor: root.editor
            }
        }

        // how it is cut
        Item {
            G33ThreadingVisualDetailsView {
                editor: root.editor
                onOpenNumPadRequested: function(field) { root.openNumPadRequested(field) }
            }
        }
    }
}
