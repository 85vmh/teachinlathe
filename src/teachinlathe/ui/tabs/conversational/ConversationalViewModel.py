"""The Conversational tab's view model.

What is on screen - the list of programs, the program open in the editor,
the operation selected in it, the profile editor that may be over it - and
the header the app shell shows for each. What is done to a program is
ConversationalUseCase's.

Which screens are open is ``screens``, bottom to top:

    programs -> program -> profileEditor
                        -> radialProfileEditor
                        -> dxfImport -> profileEditor

ConversationalTabRoot.qml keeps a StackView in step with it, binds the
screens to the properties here and connects their signals to the slots.
The selected operation's editor has a view model of its own, ``editor``
(OperationEditorViewModel.py). Nothing here holds a QML item.
"""

import logging
import os
import time

from PyQt6 import sip
from PyQt6.QtCore import QObject, QTimer, pyqtProperty, pyqtSignal, pyqtSlot

from teachinlathe.conversational.logic.conversational_use_case import ConversationalUseCase
from teachinlathe.conversational.logic.plan_worker import BackgroundPlanner
from teachinlathe.conversational.gcode.gcode_builder import GcodeRefused, ToolsNotReady
from teachinlathe.conversational.model.data_types import ImportDxfProfile, Program
from teachinlathe.conversational.model.program_commands import name_taken
from teachinlathe.core.positions_bridge import PositionsBridge
from teachinlathe.core.settings_repository import GCODE_PROGRESS_DELAY_MS, settings_repository
from teachinlathe.machine.logic.workholding_use_case import current_max_rpm
from teachinlathe.ui.common.images import image_url
from teachinlathe.ui.common.touchable_input.numpad_dialog_viewmodel import NumpadDialogViewModel
from teachinlathe.ui.tabs.conversational.OperationEditorViewModel import (
    EMPTY_PREVIEW, DefineProfileEditorViewModel, editor_for, qml_preview, to_py,
)
from teachinlathe.ui.tabs.conversational.ProgramListModel import OperationListModel, ProgramListModel
from teachinlathe.ui.tabs.conversational.qml_adapter import (
    build_selected_program_summary, expanded_profile_payload, groove_outline_payload, operation_rows,
)
from teachinlathe.ui.tabs.programs.backplot import tool_source
from teachinlathe.ui.tabs.programs.filesystemview import FileSystemLocation, FileSystemViewModel, LocationType
from teachinlathe.ui.tabs.programs.filesystemview.data_types import SYNCTHING_DRAWINGS, USB_STICK
from teachinlathe.ui.tabs.tool_library.ManualToolsViewModel import TouchedOffToolsModel
from teachinlathe.diagnostics.model import operations
from teachinlathe.diagnostics.model.spans import timed

LOG = logging.getLogger(__name__)

#: The toast for a program name another program has.
NAME_TAKEN = "This program name already exists!"

PROGRAMS = "programs"
PROGRAM = "program"
PROFILE_EDITOR = "profileEditor"
RADIAL_PROFILE_EDITOR = "radialProfileEditor"
DXF_IMPORT = "dxfImport"
# Shown over the program, full screen but for the title bar.
EDITOR_SCREENS = (PROFILE_EDITOR, RADIAL_PROFILE_EDITOR, DXF_IMPORT)

# The generation progress dialog, once shown (after the
# GCODE_PROGRESS_DELAY_MS setting), stays up at least this long, so it is seen.
GCODE_PROGRESS_MIN_MS = 300


class ConversationalViewModel(QObject):
    headerStateChanged = pyqtSignal()
    screensChanged = pyqtSignal()
    programChanged = pyqtSignal()
    # Its own signal, sent before programChanged: the operation list goes back
    # to the header row whenever its model changes, then to activeOpIndex - so
    # activeOpIndex has to be in place before the list is.
    activeOpIndexChanged = pyqtSignal()
    editorChanged = pyqtSignal()
    facingMirrorChanged = pyqtSignal()
    gcodeGenerationStarted = pyqtSignal()
    gcodeGenerationFinished = pyqtSignal()
    #: not generated: what is wrong with the program's tools, a line each
    gcodeRefused = pyqtSignal(str)
    #: The DXF import screen's drawing, its preview or why it failed changed
    #: (dxfSelectedPath, dxfPreview, dxfError).
    dxfChanged = pyqtSignal()
    # A program's G-code was written, at this path: it is shown in Programs.
    gcodeGenerated = pyqtSignal(str)
    #: The search's keyboard is to be opened (the title bar's search).
    searchRequested = pyqtSignal()
    searchTextChanged = pyqtSignal()

    def __init__(self, shell=None, parent=None, use_case: ConversationalUseCase = None):
        super().__init__(parent)
        self.use_case = ConversationalUseCase() if use_case is None else use_case
        self._shell = shell
        self._screens = [PROGRAMS]
        self._facing_mirror = True
        self._full_screen = False
        self._editor_title = ""
        self._dxf_selected_path = ""
        # what the drawing chosen gives the profile: {ok, error, profileType,
        # primitives, symmetryAmbiguous}
        self._dxf_preview = None
        self._dxf_error = ""
        # how many times 90° counter-clockwise the drawing chosen is turned,
        # where it does not say which is the lathe's axis
        self._dxf_quarter_turns = 0
        # What the import screen imports into: a new Import DXF Profile at
        # _dxf_insert_index - added only once a drawing is read into it, so
        # that leaving the screen without one leaves the program as it was -
        # then that operation, _dxf_op_index, the drawing read into it again.
        self._dxf_insert_index = 0
        self._dxf_op_index = None
        self._editor = None
        # The editor before this one, kept until the next: the screen it was
        # on may still hold it while it moves to the new one.
        self._retired_editor = None
        self.current_program = None
        self.current_op_index = -1
        # what the program list is searched by, once given (Input on the
        # keyboard); while it is being typed the list follows what is typed
        self._search = ""

        self.model = ProgramListModel(self.use_case.load_programs())
        # the open program's operations, kept in step with it (_program_changed)
        self._operations_model = OperationListModel(self)

        # The Profile Roughing previews are worked out in a process of their
        # own (see plan_worker), started now so it is ready by the first one;
        # the last few answers are kept, by all that went into them.
        self._planner = BackgroundPlanner(self)
        self._planner.finished.connect(self._on_plan_finished)
        self._previews = {}
        self._preview_requests = {}     # request id -> (key, editor)
        self._stock_problems = set()    # the operations with a rapid through the stock
        self._problems_request = None
        self._gcode_request = None      # the G-code being generated, by the worker
        self._gcode_progress_shown = None   # when its dialog was shown

        self._numpad_view_model = NumpadDialogViewModel(self, persist=False, rpm_cap=current_max_rpm)
        # The machine's position, for the Teach buttons; app_window publishes it.
        self.positionsBridge = PositionsBridge(self)
        # The tools a program can change to, for the editors' tool pickers.
        self.touched_off_tools = TouchedOffToolsModel(parent=self)

        # A drawing is read where it is - a stick, or what SyncThing brought
        # in - into the profile, and is nothing to it after: none is kept here.
        self._dxf_file_system_view_model = FileSystemViewModel(
            [FileSystemLocation(SYNCTHING_DRAWINGS, self.use_case.syncthing_dxf_dir, LocationType.SYNCTHING,
                                browses_folders=True)],
            self,
            file_extensions=(".dxf",),
            file_filter_label="DXF",
            allow_file_filter_toggle=False,
            # the drawings alone, until the folders are asked for
            show_folders=False,
            prefers_mounted_media=True,
            show_recursive_folder_file_counts=True,
            hides_empty_folders=True,
            drives_tab=USB_STICK,
        )
        self._dxf_file_system_view_model.selectionChanged.connect(self._on_dxf_selection)
        if shell is not None:
            self._dxf_file_system_view_model.unmountReported.connect(shell.showToast)

    # ── what the screens bind to ────────────────────────────────────────────

    @pyqtProperty("QStringList", notify=screensChanged)
    def screens(self):
        return list(self._screens)

    @pyqtProperty(QObject, constant=True)
    def programsModel(self):
        return self.model

    @pyqtProperty(str, notify=searchTextChanged)
    def searchText(self):
        """What the program list is searched by; empty, it shows them all."""
        return self._search

    @pyqtProperty(QObject, constant=True)
    def numpadViewModel(self):
        # Conversational never persists last_value (only the manual tab does).
        return self._numpad_view_model

    @pyqtProperty("QVariant", constant=True)
    def blendDefaults(self):
        """What a blend starts with, by its type (profile_editing.BLEND_DEFAULTS)."""
        from teachinlathe.conversational.model.profile_editing import BLEND_DEFAULTS
        return BLEND_DEFAULTS

    @pyqtProperty(QObject, constant=True)
    def dxfFileSystemViewModel(self):
        """Where the import screen finds drawings: the sticks, SyncThing."""
        return self._dxf_file_system_view_model

    @pyqtProperty(str, notify=dxfChanged)
    def dxfSelectedPath(self):
        """The drawing chosen on the import screen, or ""."""
        return self._dxf_selected_path

    @pyqtProperty("QVariant", notify=dxfChanged)
    def dxfPreview(self):
        """The profile the chosen drawing gives - {ok, error, profileType,
        primitives, symmetryAmbiguous} - or None with none chosen."""
        return self._dxf_preview

    @pyqtProperty(bool, notify=dxfChanged)
    def dxfRotatable(self):
        """Whether the chosen drawing is to be turned (rotateDxf) for the
        lathe's axis: it is symmetric both ways, and does not say which -
        whether or not it gives a profile as it is turned now."""
        return bool(self._dxf_preview and self._dxf_preview.get("symmetryAmbiguous"))

    @pyqtSlot(int)
    def rotateDxf(self, quarter_turns):
        """The chosen drawing turned 90° ``quarter_turns`` times more:
        counter-clockwise (1, left) or clockwise (-1, right)."""
        if not self.dxfRotatable:
            return
        self._dxf_quarter_turns = (self._dxf_quarter_turns + int(quarter_turns)) % 4
        self._preview_dxf()

    @pyqtProperty(str, notify=dxfChanged)
    def dxfError(self):
        """Why the chosen drawing could not be read or imported, or ""."""
        if self._dxf_error:
            return self._dxf_error
        if self._dxf_preview is not None and not self._dxf_preview.get("ok"):
            return str(self._dxf_preview.get("error") or "Could not preview DXF.")
        return ""

    def _on_dxf_selection(self):
        if self._top == DXF_IMPORT:
            self._choose_dxf(self._dxf_file_system_view_model.selectedAbsolutePath)

    def _choose_dxf(self, path):
        """The drawing ``path`` chosen: previewed for the open profile, as it
        is drawn."""
        self._dxf_selected_path = str(path or "")
        self._dxf_quarter_turns = 0
        self._preview_dxf()

    def _preview_dxf(self):
        self._dxf_error = ""
        self._dxf_preview = None
        if self._dxf_selected_path:
            self._dxf_preview = dict(
                self.use_case.preview_dxf_profile(self._dxf_selected_path, self._dxf_quarter_turns),
                profileType=self._dxf_profile_type())
        self.dxfChanged.emit()
        self.headerStateChanged.emit()

    @pyqtProperty("QVariant", notify=programChanged)
    def selectedProgram(self):
        if self.current_program is None:
            return None
        return build_selected_program_summary(self.current_program)

    @pyqtProperty(QObject, constant=True)
    def operationsModel(self):
        """The open program's operations, a row each (OperationListModel)."""
        return self._operations_model

    @property
    def current_op_index(self):
        """The operation selected in the open program: -1 the header."""
        return self._current_op_index

    @current_op_index.setter
    def current_op_index(self, index):
        self._select(index)

    def _select(self, index, fresh=False):
        """Selects the header (-1) or an operation, and the right pane follows:
        the editor is always the selected operation's. The selection and the
        editor change only together, here - an operation added or deleted once
        moved the selection in the list while the editor stayed on the
        operation it had. ``fresh``: a new editor even for the same operation."""
        index = -1 if index is None else int(index)
        if index != getattr(self, "_current_op_index", None):
            self._current_op_index = index
            self.activeOpIndexChanged.emit()
        if fresh or not self._editor_shows_selection():
            self._set_editor(index if self.current_program is not None else None)

    def _editor_shows_selection(self):
        if self._editor is None:
            return self.current_program is None
        return self._editor.shows(self.current_program, self._current_op_index)

    @pyqtProperty(int, notify=activeOpIndexChanged)
    def activeOpIndex(self):
        return self.current_op_index

    @pyqtProperty(QObject, notify=editorChanged)
    def editor(self):
        """The selected operation's editor (or the header's), or None."""
        return self._editor

    # Facing's canvas mirrored or not: on whenever a program is opened, then as
    # the operator leaves it for every Facing of that program.
    def _get_facing_mirror(self):
        return self._facing_mirror

    def _set_facing_mirror(self, on):
        on = bool(on)
        if on != self._facing_mirror:
            self._facing_mirror = on
            self.facingMirrorChanged.emit()

    facingMirror = pyqtProperty(bool, _get_facing_mirror, _set_facing_mirror, notify=facingMirrorChanged)

    # ── the screen stack ────────────────────────────────────────────────────

    @property
    def _top(self):
        return self._screens[-1]

    def _set_screens(self, screens):
        self._screens = list(screens)
        self.screensChanged.emit()
        if self._top != DXF_IMPORT and (self._dxf_selected_path or self._dxf_preview is not None or self._dxf_error):
            self._dxf_selected_path = ""
            self._dxf_preview = None
            self._dxf_error = ""
            self.dxfChanged.emit()
        full_screen = self._top in EDITOR_SCREENS
        if full_screen != self._full_screen and self._shell is not None:
            if full_screen:
                self._shell.enterContentFullScreen()
            else:
                self._shell.exitFullScreen()
        self._full_screen = full_screen
        if self._top == PROGRAM:
            # The program may have changed under the editor that was over it.
            self._program_changed()
            QTimer.singleShot(0, lambda: self.showDetails(self.current_op_index))
        self.headerStateChanged.emit()

    def _push(self, screen):
        self._set_screens(self._screens + [screen])

    def _pop_to(self, screen):
        self._set_screens(self._screens[:self._screens.index(screen) + 1])

    @pyqtSlot()
    def back(self):
        if len(self._screens) > 1:
            self._set_screens(self._screens[:-1])

    def _done(self):
        # A profile read from a drawing goes back past the import screen.
        if self._top == PROFILE_EDITOR and DXF_IMPORT in self._screens:
            self._pop_to(PROGRAM)
        else:
            self.back()

    # ── the app shell's header ──────────────────────────────────────────────

    def getHeaderState(self):
        title_action = ""
        left_actions = []
        right_actions = []
        if self._top in EDITOR_SCREENS:
            profile_editor = self._profile_editor()
            if profile_editor is not None:
                title = profile_editor.editorTitle
                if profile_editor.profileTypeChangeable:
                    title_action = "profile_type"
            else:
                title = "Import DXF Profile" if self._top == DXF_IMPORT else self._editor_title
            left_actions.append({"id": "back", "text": "← Back", "enabled": True})
            if self._top == DXF_IMPORT:
                right_actions.append({"id": "import_dxf", "text": "Import DXF",
                                      "enabled": bool(self._dxf_selected_path)})
            else:
                right_actions.append({"id": "done", "text": "Done", "enabled": True})
        elif self._top == PROGRAM:
            program_name = self.current_program.header.name if self.current_program is not None else ""
            title = f"Editing: {program_name}" if program_name else "Creating New Program"
            left_actions.append({"id": "back", "text": "← Back to Programs", "enabled": True})
            operations = self.current_program.operations if self.current_program is not None else []
            right_actions.append({"id": "build_gcode", "text": "Generate GCode", "enabled": bool(operations),
                                  "leadingIcon": image_url("generate_ngc.svg")})
        else:
            title = "Conversational Programs"
            # "+", as the Tool Library's add buttons have it
            right_actions.append({"id": "create_new", "text": "Create New", "enabled": True, "leadingText": "+"})
            # left of it: the search, or what is searched by as a chip, its X clearing it
            if self._search:
                right_actions.append({"id": "search", "chipText": self._search,
                                      "chipIcon": image_url("search.svg"),
                                      "clearIcon": image_url("close.svg"), "clearId": "clear_search",
                                      "spacedFromPrevious": True})
            else:
                right_actions.append({"id": "search", "icon": image_url("search.svg"), "enabled": True,
                                      "spacedFromPrevious": True})

        return {
            "title": title,
            "title_action": title_action,
            "left_actions": left_actions,
            "right_actions": right_actions,
        }

    def _profile_editor(self):
        """The editor of the profile the profile editor screen is open on, or None."""
        if self._top == PROFILE_EDITOR and isinstance(self._editor, DefineProfileEditorViewModel):
            return self._editor
        return None

    def triggerHeaderAction(self, action_id):
        if action_id == "back":
            self.back()
        elif action_id == "done":
            self._done()
        elif action_id == "import_dxf":
            if self._dxf_selected_path:
                self._import_dxf()
        elif action_id == "profile_type":
            profile_editor = self._profile_editor()
            if profile_editor is not None:
                profile_editor.chooseProfileType()
        elif action_id == "create_new":
            self.addNewProgram()
        elif action_id == "search":
            self.searchRequested.emit()
        elif action_id == "clear_search":
            self.commitSearch("")
        elif action_id == "build_gcode":
            self.generateGcode()

    # ── the program list ────────────────────────────────────────────────────

    @pyqtSlot(str)
    def previewSearch(self, text):
        """The search as it is being typed: the list follows it."""
        self.model.setQuery(text)

    @pyqtSlot(str)
    def commitSearch(self, text):
        """The search given (empty: none), the list showing what it finds."""
        self.model.setQuery(text)
        search = self.model.query
        if search != self._search:
            self._search = search
            self.searchTextChanged.emit()
            self.headerStateChanged.emit()

    @pyqtSlot()
    def cancelSearch(self):
        """The keyboard closed without Input: the search as it was."""
        self.model.setQuery(self._search)

    @pyqtSlot()
    def addNewProgram(self):
        try:
            program = self.use_case.create_program()
        except Exception as e:
            LOG.error("failed to create a program: %s", e)
            return
        # a new program is to be seen in the list, which a search would hide
        self.commitSearch("")
        self.model.appendProgram(program)
        self._open_program(program)

    @pyqtSlot("QVariant")
    def openProgram(self, arg):
        """A program in the list, by its row (or the Program itself)."""
        arg = to_py(arg)
        if isinstance(arg, float) and arg.is_integer():
            arg = int(arg)
        if isinstance(arg, int):
            program = self.model.get(arg)
        elif isinstance(arg, Program):
            program = arg
        else:
            program = None
        if program is None:
            LOG.error("openProgram: program not resolved from %r", arg)
            return
        self._open_program(program)

    def openProgramFile(self, json_path: str):
        """Edit, from the Programs tab: the program behind a generated file -
        its own JSON, which is the program in the list."""
        json_path = os.path.abspath(json_path or "")
        if not json_path or not os.path.isfile(json_path):
            LOG.error("openProgramFile: missing JSON %s", json_path)
            return
        program = next((p for p in self.model.programs()
                        if os.path.abspath(p.filename or "") == json_path), None)
        if program is None:
            # put in the programs folder since the list was read
            try:
                program = self.use_case.load_program_file(json_path)
            except Exception as e:
                LOG.error("openProgramFile: failed to load %s: %s", json_path, e)
                return
            self.model.appendProgram(program)
        self._open_program(program)

    def _open_program(self, program):
        self.current_program = program
        # complete in memory - written with the next change
        self.use_case.complete_operations(program)
        self.current_op_index = self.use_case.last_operation_index(program)
        self._set_facing_mirror(True)
        LOG.info("opening %s, %d operations", program.header.name, len(program.operations))
        # A fresh editor, whatever was open before.
        if self._screens != [PROGRAMS]:
            self._set_screens([PROGRAMS])
        self._push(PROGRAM)

    @pyqtSlot(int)
    def deleteProgram(self, row_index):
        program = self.model.get(row_index)
        if not program:
            return
        try:
            self.use_case.delete_program(program)
        except Exception as e:
            LOG.error("failed to delete the program file: %s", e)
            return

        self.model.removeProgramAt(row_index)
        if self.current_program is program:
            self.current_program = None
            self.current_op_index = -1

    @pyqtSlot(int)
    def duplicateProgram(self, row_index):
        program = self.model.get(row_index)
        if not program:
            return
        existing_names = {candidate.header.name for candidate in self.model.programs()}
        try:
            new_program = self.use_case.duplicate_program(program, existing_names)
        except Exception as e:
            LOG.error("failed to duplicate the program: %s", e)
            return
        self.model.appendProgram(new_program)

    # ── the program open in the editor ──────────────────────────────────────

    def _save_current_program(self):
        prog = self.current_program
        if not prog:
            return
        try:
            filename = self.use_case.save(prog)
            LOG.debug("program written to %s", filename)
        except Exception as e:
            LOG.error("failed to save the program: %s", e)
            return

        self.model.updateProgram(prog)
        self._program_changed()
        self.headerStateChanged.emit()

    def _program_changed(self):
        self.activeOpIndexChanged.emit()
        self._set_operation_rows()
        self.programChanged.emit()
        self._request_stock_problems()

    def _set_operation_rows(self):
        prog = self.current_program
        self._operations_model.setRows(operation_rows(prog, tool_source, self._stock_problems) if prog else [])

    def _request_stock_problems(self):
        """Which operations have a rapid through the stock, for the list: from
        the planning worker, the list marked once it answers."""
        if not self.current_program:
            return
        try:
            job = self.use_case.stock_problems_job(self.current_program)
        except Exception as e:
            LOG.error("stock check failed: %s", e)
            return
        self._problems_request = self._planner.submit("stock-problems", "stock_problems", *job)

    @pyqtSlot(int)
    def showDetails(self, index):
        """The operation list selected the header (-1) or an operation."""
        # The list stays under a profile editor and, as its model changes
        # with every save, selects the header and back: not a selection.
        if self._top in EDITOR_SCREENS:
            return
        self._select(index, fresh=True)

    def _set_editor(self, index):
        operation = None
        if self.current_program is not None and index is not None:
            operation = self.use_case.details_payload(self.current_program, index)
        editor = editor_for(self, self.current_program, index, operation, self) if operation else None
        if self._retired_editor is not None:
            self._retired_editor.deleteLater()
        if self._editor is not None and hasattr(self._editor, "stop_planned_preview"):
            self._editor.stop_planned_preview()
        self._retired_editor, self._editor = self._editor, editor
        self.editorChanged.emit()

    @pyqtSlot()
    def generateGcode(self):
        """Has the planning worker generate the open program's G-code; the
        progress dialog only if that takes longer than the setting says."""
        prog = self.current_program
        if not prog:
            LOG.warning("generate G-code: no program open")
            return
        if self._gcode_request is not None:
            return
        self.use_case.remember_last_operation(prog, self.current_op_index)
        try:
            job = self.use_case.gcode_job(prog)
        except ToolsNotReady as e:
            LOG.warning("G-code not generated: %s", e)
            self.gcodeRefused.emit("\n".join(e.problems))
            return
        except Exception as e:
            LOG.error("G-code generation failed: %s", e)
            return
        request_id = self._planner.submit("gcode", "generate_gcode", *job)
        self._gcode_request = request_id
        self._gcode_progress_shown = None
        QTimer.singleShot(int(settings_repository().get(GCODE_PROGRESS_DELAY_MS)),
                          lambda: self._show_gcode_progress(request_id))

    def _show_gcode_progress(self, request_id):
        if self._gcode_request == request_id:
            self._gcode_progress_shown = time.monotonic()
            self.gcodeGenerationStarted.emit()

    def _on_gcode_generated(self, ok, result):
        self._gcode_request = None
        refused = result if not ok and isinstance(result, GcodeRefused) else None
        if ok:
            LOG.info("G-code generated: %s", result)
        elif refused is not None:
            LOG.warning("G-code not generated: %s", refused)
        else:
            LOG.error("G-code generation failed: %s", result)
        path = result if ok else None

        def outcome():
            if path:
                self.gcodeGenerated.emit(path)
            elif refused is not None:
                self.gcodeRefused.emit("\n".join(refused.problems))
        if self._gcode_progress_shown is None:
            outcome()
            return
        shown_ms = (time.monotonic() - self._gcode_progress_shown) * 1000

        def finish():
            self.gcodeGenerationFinished.emit()
            outcome()
        QTimer.singleShot(max(0, int(GCODE_PROGRESS_MIN_MS - shown_ms)), finish)

    @pyqtSlot(int, bool)
    def setGenerateGcode(self, index, checked):
        if self.use_case.set_generate_gcode(self.current_program, index, checked):
            self.current_op_index = index
            self._save_current_program()

    @pyqtSlot(int, bool)
    def setOptionalBlock(self, index, checked):
        if self.use_case.set_optional_block(self.current_program, index, checked):
            self.current_op_index = index
            self._save_current_program()

    @pyqtSlot(str, int)
    def addOperation(self, op_type, insert_index):
        prog = self.current_program
        if not prog:
            return
        if not self.use_case.is_operation_type(op_type):
            LOG.error("unknown operation type %r", op_type)
            return
        if op_type == ImportDxfProfile.TYPE:
            # added once a drawing is imported, not before
            self._open_dxf_import(insert_index)
            return
        try:
            idx = self.use_case.insert_operation(prog, op_type, insert_index)
        except Exception as e:
            LOG.error("failed to add %r: %s", op_type, e)
            return
        self._operation_added(op_type, idx)

    @pyqtSlot(result=int)
    def nextProfileId(self):
        """The id the next profile added to the program gets."""
        prog = self.current_program
        return self.use_case.next_profile_id(prog) if prog else 1

    @pyqtSlot(str, int)
    def addDefineProfile(self, profile_type, insert_index):
        """A new Define Profile, OD or ID as chosen in its dialog."""
        prog = self.current_program
        if not prog:
            return
        try:
            idx = self.use_case.insert_define_profile(prog, profile_type, insert_index)
        except Exception as e:
            LOG.error("failed to add a %r Define Profile: %s", profile_type, e)
            return
        self._operation_added("defineProfile", idx)

    def _operation_added(self, op_type, idx):
        self.current_op_index = idx
        self._save_current_program()
        # The profiles are drawn as soon as they are added.
        open_editor = {
            "defineProfile": self.open_profile_editor,
            "defineRadialProfile": self.open_radial_profile_editor,
        }.get(op_type)
        if open_editor is not None:
            QTimer.singleShot(0, lambda: open_editor(idx))

    @pyqtSlot(int, int)
    def moveOperation(self, from_index, to_index):
        """Dragged from one place to another; the selection stays on the operation it was on."""
        prog = self.current_program
        if not prog:
            return
        selected = self.use_case.operation(prog, self.current_op_index)
        if not self.use_case.move_operation(prog, from_index, to_index):
            return
        self._reselect(selected)
        self._save_current_program()

    @pyqtSlot(int)
    def deleteOperation(self, index):
        prog = self.current_program
        previous = index - 1
        if not prog or not self.use_case.delete_operation(prog, index):
            return
        # the one above it, or the header for the first
        self.current_op_index = previous
        self._save_current_program()

    @pyqtSlot(int)
    def duplicateOperation(self, index):
        """A copy of the operation, right after it; the selection stays where it was."""
        prog = self.current_program
        if not prog:
            return
        selected = self.use_case.operation(prog, self.current_op_index)
        try:
            self.use_case.duplicate_operation(prog, index)
        except IndexError as e:
            LOG.error("duplicate operation failed: %s", e)
            return
        self._reselect(selected)
        self._save_current_program()

    def _reselect(self, selected):
        """The selection on ``selected`` (an operation, None the header)
        wherever the list has moved it; its editor stays the one it has."""
        ops = self.current_program.operations
        self.current_op_index = next((i for i, op in enumerate(ops) if op is selected), -1)

    # ── what the operation editors ask of the tab ───────────────────────────

    def update_operation(self, op_type, index, payload):
        """An operation's editor changed a value: autosave."""
        if self.current_program is None:
            return
        try:
            updated = self.use_case.edit_operation(self.current_program, op_type, index, to_py(payload) or {})
        except Exception as e:
            LOG.error("%s update failed: %s", op_type, e)
            return
        if updated:
            self._save_current_program()

    def program_name_free(self, name) -> bool:
        """Whether the open program may be called ``name``: not when another
        program is (program_commands.name_taken)."""
        return not name_taken(name, self.model.programs(), self.current_program)

    def tell_name_taken(self):
        """The toast for a name another program has."""
        if self._shell is not None:
            self._shell.showToast(NAME_TAKEN)

    def update_header(self, patch):
        if self.current_program is None:
            return
        try:
            changed = self.use_case.update_header(self.current_program, to_py(patch) or {},
                                                  self.model.programs())
        except Exception as e:
            LOG.error("header update failed: %s", e)
            return
        if not changed:
            LOG.warning("header update refused: another program has the name")
            return
        self._save_current_program()

    def use_tool(self, op_index, tool_no, toolchange_position, scope):
        if self.current_program is None:
            return
        try:
            used = self.use_case.use_tool(self.current_program, op_index, tool_no,
                                          toolchange_position, scope)
        except Exception as e:
            LOG.error("use tool failed: %s", e)
            return
        if not used:
            return
        self._save_current_program()
        # its tool is part of the editor: a new one, with it
        QTimer.singleShot(0, lambda: self.showDetails(op_index))

    def add_rest_roughing(self, index):
        if self.current_program is None:
            return
        try:
            new_index = self.use_case.add_rest_roughing(self.current_program, index)
        except Exception as e:
            LOG.error("add rest roughing failed: %s", e)
            return
        # opened on the new roughing, where its tool is chosen
        self.current_op_index = new_index
        self._save_current_program()

    def add_profile_contour(self, index):
        if self.current_program is None:
            return
        try:
            new_index = self.use_case.add_profile_contour(self.current_program, index)
        except Exception as e:
            LOG.error("add profile contour failed: %s", e)
            return
        # opened on the new contour (it has the roughing's tool)
        self.current_op_index = new_index
        self._save_current_program()

    def add_profiling_finish(self, index):
        prog = self.current_program
        if not prog:
            return
        try:
            self.current_op_index = self.use_case.add_profiling_finish(prog, index)
        except Exception as e:
            LOG.error("add profiling finish failed: %s", e)
            return
        self._save_current_program()

    def add_turning_finish(self, index):
        prog = self.current_program
        if not prog:
            return
        try:
            new_index = self.use_case.add_turning_finish(prog, index)
        except Exception as e:
            LOG.error("add turning finish failed: %s", e)
            return
        self.current_op_index = new_index
        self._save_current_program()

    def request_roughing_preview(self, editor, op_index, op_data):
        """The preview of the Profile Roughing at ``op_index`` with the
        editor's draft, to ``editor.previewReady`` once worked out - at once
        when known, otherwise from the planning worker."""
        try:
            draft = to_py(op_data)
            if not isinstance(draft, dict):
                draft = {}
            if not draft.get("type"):
                draft = {**editor.operation, **draft}
            cut = self.use_case.profile_cut(self.current_program, op_index, draft)
            key = self.use_case.profile_roughing_preview_key(self.current_program, op_index, cut)
        except Exception as e:
            LOG.error("preview failed: %s", e)
            editor.previewReady.emit(dict(EMPTY_PREVIEW, error=str(e)))
            return
        editor.wanted_preview = key
        if key in self._previews:
            editor.previewReady.emit(self._previews[key])
            return
        request_id = self._planner.submit("roughing-preview", "profile_roughing_preview",
                                          *self.use_case.roughing_preview_job(self.current_program, op_index, cut))
        self._preview_requests[request_id] = (key, editor)

    def _on_stock_problems(self, ok, result):
        self._problems_request = None
        if not ok:
            LOG.error("stock check failed: %s", result)
            return
        problems = set(result)
        if problems != self._stock_problems:
            self._stock_problems = problems
            self._set_operation_rows()

    def _on_plan_finished(self, request_id, ok, result):
        with timed(operations.PLANNER_RESULT_CONVERSATIONAL):
            if request_id == self._gcode_request:
                self._on_gcode_generated(ok, result)
                return
            if request_id == self._problems_request:
                self._on_stock_problems(ok, result)
                return
            key, editor = self._preview_requests.pop(request_id, (None, None))
            if key is None:
                return
            if not ok:
                LOG.error("preview failed: %s", result)
                result = dict(EMPTY_PREVIEW, error=str(result))
            else:
                result = qml_preview(result)
                if len(self._previews) >= 16:
                    self._previews.pop(next(iter(self._previews)))
                self._previews[key] = result
            # the editor may be gone - another operation selected - or want a newer one
            if editor is not None and not sip.isdeleted(editor) and editor.wanted_preview == key:
                editor.previewReady.emit(result)

    @staticmethod
    def preview(build, op_data):
        """A cut preview of ``op_data`` - an operation's dict - or an empty one
        with the error."""
        try:
            return build(to_py(op_data) or {})
        except Exception as e:
            LOG.error("preview failed: %s", e)
            return dict(EMPTY_PREVIEW, error=str(e))

    # ── the profile editors ─────────────────────────────────────────────────

    def _open_editor(self, op_index, screen, title=""):
        # The operation as it is now, for the screen about to show it.
        self._select(op_index, fresh=True)
        self._editor_title = title
        self._push(screen)

    def open_profile_editor(self, op_index):
        # its title is the profile's as it is now (getHeaderState)
        self._open_editor(op_index, PROFILE_EDITOR)

    def open_radial_profile_editor(self, op_index):
        op_order = self.use_case.operation_payload(self.current_program, op_index).get("order", "")
        self._open_editor(op_index, RADIAL_PROFILE_EDITOR,
                          f"Define Radial Profile Op #{op_order}" if op_order else "Define Radial Profile")

    @pyqtSlot("QVariant", result="QVariant")
    def grooveOutline(self, primitives):
        """The first groove of a radial profile's ``primitives`` as its
        canvas draws it (qml_adapter.groove_outline_payload)."""
        return groove_outline_payload(to_py(primitives))

    @pyqtSlot("QVariant", result="QVariant")
    def expandedProfile(self, primitives):
        """A Define Profile's ``primitives`` with its grooves expanded, as its
        canvas draws them (qml_adapter.expanded_profile_payload)."""
        return expanded_profile_payload(to_py(primitives))

    def _open_dxf_import(self, insert_index):
        """The import screen, for a new Import DXF Profile at ``insert_index``."""
        self._dxf_insert_index = insert_index
        self._dxf_op_index = None
        self._push(DXF_IMPORT)
        # the stick as it is now: plugged in or swapped since, files added
        self._dxf_file_system_view_model.rescan()
        self._choose_dxf("")

    def _dxf_profile_type(self):
        """OD or ID, as the profile imported into is: a new one's is OD."""
        if self._dxf_op_index is None or self.current_program is None:
            return "od"
        op = self.use_case.operation(self.current_program, self._dxf_op_index)
        return op.profile_type.value if op is not None else "od"

    def _import_dxf(self):
        """The drawing chosen on the import screen, turned as it is shown
        there: read into a new profile - or, back on the screen from its
        editor, into the one it made - then shown in the profile editor."""
        prog = self.current_program
        if prog is None:
            return
        path, turns = self._dxf_selected_path, self._dxf_quarter_turns
        try:
            if self._dxf_op_index is None:
                self._dxf_op_index = self.use_case.add_dxf_profile(prog, self._dxf_insert_index, path, turns)
            elif not self.use_case.import_dxf_profile(prog, self._dxf_op_index, path, turns):
                return
        except Exception as e:
            LOG.error("DXF import failed: %s", e)
            self._dxf_error = str(e)
            self.dxfChanged.emit()
            return
        self.current_op_index = self._dxf_op_index
        self._save_current_program()
        self.open_profile_editor(self._dxf_op_index)
