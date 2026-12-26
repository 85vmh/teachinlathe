"""The view model behind each operation's editor in the Conversational tab.

One per operation type that has an editor, made by ConversationalViewModel
for the operation selected in the program (``editor_for``). It holds what the
editor shows - the operation, as ``operation`` - and what the editor asks:
the program's stock, the tool in by then, a preview of the cut. ``edit``
sends a change to the tab, which applies it and saves the program.

An editor is made for one operation of the program. Selecting another
operation, or coming back to this one, makes a new one.

The operation in the program - what its JSON file holds - is the editor's one
source of truth: ``operation`` is read from it again each time the program
changes, and ``edit`` applies a change to it, which the tab saves. A view
shows only what ``operation`` says and keeps nothing of its own.
"""

import dataclasses
from enum import Enum

from PyQt6.QtCore import QObject, QTimer, pyqtEnum, pyqtProperty, pyqtSignal, pyqtSlot

from teachinlathe.conversational.logic.program_tools import Scope as ProgramToolScope
from teachinlathe.conversational.logic.program_tools import ToolStatus
from teachinlathe.conversational.logic.thread_pick_up import PickUpRefusal
from teachinlathe.conversational.model import profile_editing
from teachinlathe.conversational.model.data_types import (
    DIAGONAL_ANGLE_RANGE, MAX_PASSES_COUNT, InspectPosition, PredefinedPosition, ProfilingType, TaperLength,
    ThreadForm, ThreadInfeed, ToolClearance)
from teachinlathe.conversational.gcode.g33_threading_pass_planner import roughing_pass_count

EMPTY_PREVIEW = {"profile": [], "offset": [], "feeds": [], "rapids": []}


#: The preview fields whose name in QML is not their own in camelCase.
_QML_NAMES = {"pass_no": "pass", "from_x": "from", "to_x": "to"}


def _qml_name(name):
    if name in _QML_NAMES:
        return _QML_NAMES[name]
    first, *rest = name.split("_")
    return first + "".join(part.capitalize() for part in rest)


def _qml_value(value):
    """A preview's value as QML takes it: a dataclass an object of its fields
    by their QML names - those None left out, but at the top - a tuple a
    list, an Enum its value."""
    if dataclasses.is_dataclass(value):
        return {_qml_name(f.name): _qml_value(getattr(value, f.name)) for f in dataclasses.fields(value)
                if getattr(value, f.name) is not None}
    if isinstance(value, (tuple, list)):
        return [_qml_value(item) for item in value]
    if isinstance(value, Enum):
        return value.value
    return value


def qml_preview(preview):
    """An operation's preview (OperationPreview, or one of the kinds of it
    an operation has: ProfileRoughingPreview, GrooveRoughingPreview, ...) as
    the canvases take it: an object of its fields by their QML names -
    profile, offset, feeds, rapids, warnings, error, and the kind's own
    (restOffered, startDiameter, ...). The one place a preview is made into
    what QML reads."""
    return {_qml_name(f.name): _qml_value(getattr(preview, f.name)) for f in dataclasses.fields(preview)}


def to_py(obj):
    """Convert QJSValue / nested JS structures to Python dict/list."""
    try:
        if hasattr(obj, "toVariant"):
            obj = obj.toVariant()
    except Exception:
        pass
    if isinstance(obj, dict):
        return {k: to_py(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [to_py(x) for x in obj]
    return obj


class PauseToInspect(QObject):
    """Where Pause to Inspect stops, as M1Parameters.qml has it
    (``PauseToInspect.G28``, ``PauseToInspect.InPlace``): the operation an
    editor shows has its m1_parameters' inspect_position one of these
    (for_qml), and what the editor saves has it the domain's
    InspectPosition again (from_qml)."""

    @pyqtEnum
    class Position(Enum):
        G28 = 0
        G30 = 1
        InPlace = 2

    _POSITIONS = {InspectPosition.G28: Position.G28, InspectPosition.G30: Position.G30,
                  InspectPosition.IN_PLACE: Position.InPlace}
    _INSPECT = {position.value: inspect for inspect, position in _POSITIONS.items()}

    @classmethod
    def _with_position(cls, operation, position_of):
        m1 = operation.get("m1_parameters") if isinstance(operation, dict) else None
        if not isinstance(m1, dict) or m1.get("inspect_position") is None:
            return operation
        return {**operation, "m1_parameters": {**m1, "inspect_position": position_of(m1["inspect_position"])}}

    @classmethod
    def for_qml(cls, operation):
        """``operation``, as its dict, with its inspect position QML's."""
        return cls._with_position(operation, lambda raw: cls._POSITIONS[InspectPosition(raw)].value)

    @classmethod
    def from_qml(cls, payload):
        """What an editor saves, with its inspect position the domain's."""
        return cls._with_position(payload, lambda value: cls._INSPECT[int(value)])


class ThreadCut(QObject):
    """How a G33 thread is cut, as its editor's cards have it
    (``ThreadCut.ConstantDepth``, ``ThreadCut.Turns``): the operation a G33
    editor shows has its infeed and its tapers' modes these (for_qml), and
    what it saves has them the domain's ThreadInfeed and TaperLength again
    (from_qml)."""

    @pyqtEnum
    class Infeed(Enum):
        ConstantArea = 0
        ConstantDepth = 1

    @pyqtEnum
    class Taper(Enum):
        NoTaper = 0
        Turns = 1
        Angle = 2

    _INFEEDS = {ThreadInfeed.CONSTANT_AREA: Infeed.ConstantArea, ThreadInfeed.CONSTANT_DEPTH: Infeed.ConstantDepth}
    _TAPERS = {TaperLength.NONE: Taper.NoTaper, TaperLength.TURNS: Taper.Turns, TaperLength.ANGLE: Taper.Angle}
    _TAPER_KEYS = ("entry_taper", "exit_taper")

    @classmethod
    def _mapped(cls, operation, infeed_of, taper_of):
        if not isinstance(operation, dict):
            return operation
        out = dict(operation)
        if out.get("infeed") is not None:
            out["infeed"] = infeed_of(out["infeed"])
        for key in cls._TAPER_KEYS:
            taper = out.get(key)
            if isinstance(taper, dict) and taper.get("mode") is not None:
                out[key] = {**taper, "mode": taper_of(taper["mode"])}
        return out

    @classmethod
    def for_qml(cls, operation):
        """``operation``, as its dict, with its infeed and tapers QML's."""
        return cls._mapped(operation, lambda raw: cls._INFEEDS[ThreadInfeed.of(raw)].value,
                           lambda raw: cls._TAPERS[TaperLength(raw)].value)

    @classmethod
    def from_qml(cls, payload):
        """What a G33 editor saves, with its infeed and tapers the domain's."""
        infeeds = {qml.value: domain for domain, qml in cls._INFEEDS.items()}
        tapers = {qml.value: domain for domain, qml in cls._TAPERS.items()}
        return cls._mapped(payload, lambda value: infeeds[int(value)].value,
                           lambda value: tapers[int(value)].value)


class ThreadPickUp(QObject):
    """A Thread Repair editor's pages (``ThreadPickUp.PickUp``: where the
    thread is picked up, ``ThreadPickUp.Threading``: how it is cut) and why
    its thread cannot be picked up now (``ThreadPickUp.NoTool``, ...;
    ``ThreadPickUp.CanPickUp`` when it can)."""

    @pyqtEnum
    class Page(Enum):
        PickUp = 0
        Threading = 1

    @pyqtEnum
    class Refusal(Enum):
        CanPickUp = 0
        NoTool = 1
        WrongTool = 2
        SpindleTurning = 3
        AngleNotReferenced = 4

    _REFUSALS = {
        None: Refusal.CanPickUp,
        PickUpRefusal.NO_TOOL: Refusal.NoTool,
        PickUpRefusal.WRONG_TOOL: Refusal.WrongTool,
        PickUpRefusal.SPINDLE_TURNING: Refusal.SpindleTurning,
        PickUpRefusal.ANGLE_NOT_REFERENCED: Refusal.AngleNotReferenced,
    }

    @classmethod
    def refusal_for_qml(cls, refusal) -> int:
        return cls._REFUSALS[refusal].value


#: ``preview`` not made since the operation last changed.
_NOT_MADE = object()


class OperationEditorViewModel(QObject):
    #: The operation type its edits are applied as (ConversationalUseCase._updaters).
    update_type = ""

    #: The operation in the program changed: ``operation`` (and ``opIndex``) say what it is now.
    operationChanged = pyqtSignal()

    def __init__(self, tab, program, index, operation, parent=None):
        super().__init__(parent)
        self._tab = tab
        self._use_case = tab.use_case
        self._program = program
        self._index = index
        self._operation = operation
        # the operation itself, which stays this editor's wherever it moves to
        self._op = self._use_case.operation(program, index) if index >= 0 else None
        self._preview = _NOT_MADE
        tab.programChanged.connect(self._follow_program)

    def _current_index(self):
        """Where the operation is in the program now; -1 for the header, None
        once it is gone."""
        if self._op is None:
            return self._index
        return next((i for i, op in enumerate(self._program.operations) if op is self._op), None)

    def shows(self, program, index):
        """Whether this is the editor of the header (-1) or the operation at
        ``index`` of ``program``."""
        if program is not self._program:
            return False
        if index < 0:
            return self._op is None
        return self._op is not None and self._op is self._use_case.operation(program, index)

    def _follow_program(self):
        """The program changed: the operation read again from it."""
        index = self._current_index()
        if index is None:
            return
        operation = self._use_case.details_payload(self._program, index)
        if not operation:
            return
        self._index, self._operation = index, operation
        self._preview = _NOT_MADE
        self.operationChanged.emit()

    @pyqtProperty(str, constant=True)
    def operationType(self):
        return str(self._operation.get("type", "")) if self._index >= 0 else "header"

    @pyqtProperty(int, notify=operationChanged)
    def opIndex(self):
        return self._index

    @pyqtProperty("QVariant", notify=operationChanged)
    def operation(self):
        """The operation, as the program has it now: all a view shows of it."""
        return self._for_qml(PauseToInspect.for_qml(self._operation))

    def _for_qml(self, operation):
        """The operation as this editor's view has it: its enums QML's."""
        return operation

    def _from_qml(self, patch):
        """What this editor's view saves, its enums the domain's again."""
        return patch

    @pyqtSlot("QVariant")
    def edit(self, patch):
        """Change the operation by ``patch``: only the fields it names, in the
        operation's own shape (``{"drilling_parameters": {"z_end": -15}}``).
        The program is saved, and ``operation`` follows."""
        index = self._current_index()
        if index is None or index < 0:
            return
        self._tab.update_operation(self.update_type, index, self._from_qml(PauseToInspect.from_qml(to_py(patch))))

    @pyqtProperty(QObject, constant=True)
    def touchedOffTools(self):
        """Every holder with a tool and both offsets set: the ones a program
        can change to, for the tool pickers."""
        return self._tab.touched_off_tools

    @pyqtProperty("QVariant", notify=operationChanged)
    def preview(self):
        """What the operation cuts, as its canvas draws it (``_make_preview``),
        made once each time it changes; None for one with no preview."""
        if self._preview is _NOT_MADE:
            self._preview = self._make_preview()
        return self._preview

    def _make_preview(self):
        return None

    def _preview_of(self, build):
        """The preview ``build`` makes of the operation, or an empty one with
        the error (the tab's preview)."""
        return self._tab.preview(build, dict(self._operation))


class HeaderEditorViewModel(OperationEditorViewModel):
    """The program's header: ``operation`` is the program, as its dict."""

    @pyqtSlot("QVariant")
    def edit(self, patch):
        """Change the header by ``patch``: only the fields it names, in the
        header's own shape (``{"workpiece": {"stock_length": 80}}``)."""
        self._tab.update_header(to_py(patch))

    @pyqtSlot(str, result=bool)
    def nameFree(self, name):
        """Whether the program may be called ``name``: not when another
        program is."""
        return self._tab.program_name_free(name)

    @pyqtSlot()
    def tellNameTaken(self):
        """A name typed that another program has: a toast says so."""
        self._tab.tell_name_taken()


class ToolCard(QObject):
    """An operation's tool as its editor shows it: the holder ``toolNo`` (0
    with none chosen), the cutting tool as the Tool Library's card draws it -
    ``view``, a TurningToolView, ..., whose ``card`` says which card - where
    the tool change to it goes, and whether the Tool Library still has it as
    it was chosen (``status``): but when Ok, ``view`` is the tool as it was
    chosen.
    ``suggestedToolNo``: the holder the tool picker starts on - where the tool
    is now - 0 for none; ``users``: how many operations cut with this tool
    from this one down, it included.

    Its enums are QML's (``ToolCard.Moved``, ``ToolCard.ThisAndBelow``,
    ``ToolCard.G30``); position_of and scope_of make them the domain's."""

    @pyqtEnum
    class Status(Enum):
        NoTool = 0
        Ok = 1
        Moved = 2
        Changed = 3
        Missing = 4
        Unfit = 5

    @pyqtEnum
    class Scope(Enum):
        """Which operations a tool chosen for one is for: that one, it and
        those below cutting with its tool, or every one cutting with it."""
        ThisOperation = 0
        ThisAndBelow = 1
        AllOperations = 2

    @pyqtEnum
    class ChangePosition(Enum):
        """Where the machine goes to change the tool."""
        G28 = 0
        G30 = 1

    _STATUS = {ToolStatus.NONE: Status.NoTool, ToolStatus.OK: Status.Ok, ToolStatus.MOVED: Status.Moved,
               ToolStatus.CHANGED: Status.Changed, ToolStatus.MISSING: Status.Missing,
               ToolStatus.UNFIT: Status.Unfit}
    _POSITIONS = {PredefinedPosition.G28: ChangePosition.G28, PredefinedPosition.G30: ChangePosition.G30}
    _SCOPES = {Scope.ThisOperation: ProgramToolScope.THIS, Scope.ThisAndBelow: ProgramToolScope.BELOW,
               Scope.AllOperations: ProgramToolScope.ALL}

    def __init__(self, tool_no=0, view=None, toolchange_position=PredefinedPosition.G28,
                 status=ToolStatus.NONE, suggested_tool_no=0, users=0, parent=None):
        super().__init__(parent)
        self._tool_no = tool_no
        self._view = view
        self._position = self._POSITIONS[toolchange_position]
        self._status = self._STATUS[status]
        self._suggested_tool_no = suggested_tool_no
        self._users = users

    @classmethod
    def position_of(cls, value: int) -> PredefinedPosition:
        """The domain's PredefinedPosition of a ChangePosition from QML."""
        wanted = cls.ChangePosition(value)
        return next(p for p, q in cls._POSITIONS.items() if q is wanted)

    @classmethod
    def scope_of(cls, value: int) -> ProgramToolScope:
        """program_tools' Scope of a Scope from QML."""
        return cls._SCOPES[cls.Scope(value)]

    @pyqtProperty(bool, constant=True)
    def hasTool(self):
        return self._tool_no > 0

    @pyqtProperty(int, constant=True)
    def toolNo(self):
        return self._tool_no

    @pyqtProperty(QObject, constant=True)
    def view(self):
        return self._view

    @pyqtProperty(int, constant=True)
    def toolchangePosition(self):
        """A ChangePosition."""
        return self._position.value

    @pyqtProperty(int, constant=True)
    def status(self):
        """A Status."""
        return self._status.value

    @pyqtProperty(int, constant=True)
    def suggestedToolNo(self):
        return self._suggested_tool_no

    @pyqtProperty(int, constant=True)
    def users(self):
        return self._users


class ToolOperationEditorViewModel(OperationEditorViewModel):
    """An operation drawn on the stock with the tool that cuts it, which the
    editor can change."""

    #: What it shows from the program changed: the operation, or what is around it.
    toolOperationChanged = pyqtSignal()
    #: The holders whose tool the operation can cut with may have changed:
    #: the Tool Library did, or the operation (an OD profile become ID).
    suitableToolNosChanged = pyqtSignal()

    def __init__(self, tab, program, index, operation, parent=None):
        super().__init__(tab, program, index, operation, parent)
        self.operationChanged.connect(self.toolOperationChanged)
        # the operation changed - say from OD to ID - and with it what can cut it
        self.operationChanged.connect(self.suitableToolNosChanged)
        self._tool_card = None
        from teachinlathe.core.tool_library_repository import tool_library_repository
        tool_library_repository().toolsChanged.connect(self.suitableToolNosChanged)
        if self.planned_preview:
            self._start_planned_preview()

    @pyqtProperty(int, constant=True)
    def maxPassesCount(self):
        """The most passes a contour or a finish takes its stock off in."""
        return MAX_PASSES_COUNT

    # ── a preview the planning worker works out ─────────────────────────────
    #: Set by the editors whose preview takes the planning worker (Turning,
    #: Profile Roughing): ``plannedPreview`` is then asked for as the editor is
    #: made and each time the operation changes, and follows the answer.
    planned_preview = False

    #: A preview asked of the tab (request_roughing_preview), once worked out.
    previewReady = pyqtSignal("QVariant")
    plannedPreviewChanged = pyqtSignal()

    #: How long the operation stays unchanged before its preview is asked for:
    #: a quick run of edits - or an operation only passed over in the list -
    #: asks once, or not at all.
    PLANNED_PREVIEW_DELAY_MS = 150

    def _start_planned_preview(self):
        #: what the last request went in with: an answer for an older one is
        #: not passed on
        self.wanted_preview = None
        self._planned_preview = None
        self.previewReady.connect(self._take_planned_preview)
        # the editor's own: gone with it, so an editor left asks nothing
        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(self.PLANNED_PREVIEW_DELAY_MS)
        self._preview_timer.timeout.connect(self._ask_planned_preview)
        self.operationChanged.connect(self._preview_timer.start)
        self._preview_timer.start()

    def stop_planned_preview(self):
        """No preview asked for any more: the editor is no longer shown."""
        if self.planned_preview:
            self._preview_timer.stop()

    def _ask_planned_preview(self):
        index = self._current_index()
        if index is not None and index >= 0:
            self._tab.request_roughing_preview(self, index, self._operation)

    def _take_planned_preview(self, preview):
        self._planned_preview = preview
        self.plannedPreviewChanged.emit()

    @pyqtProperty("QVariant", notify=plannedPreviewChanged)
    def plannedPreview(self):
        """What the operation cuts, as the planning worker worked it out:
        None until the first answer."""
        return self._planned_preview if self.planned_preview else None

    @pyqtProperty("QVariantList", notify=suitableToolNosChanged)
    def suitableToolNos(self):
        """The T numbers whose tool the operation can cut with: the only
        ones its tool picker shows."""
        return self._use_case.suitable_tool_nos(self._program, self._index)

    @pyqtProperty("QVariant", notify=toolOperationChanged)
    def workpiece(self):
        """The program header's stock, as its dict, or {}."""
        return self._use_case.workpiece(self._program)

    @pyqtProperty(str, notify=toolOperationChanged)
    def toolChangePositionText(self):
        """Where M6 takes the tool, for the tool picker to show: "Default
        Position [X: 75.000 Z: 200.000]" - the INI's - or "Custom Position
        [...]" - the one set on the Manual Turning tab."""
        x, z, custom = self._use_case.tool_change_position()
        where = "Custom Position" if custom else "Default Position"
        if x is None or z is None:
            return f"{where} [not set]"
        return f"{where} [X: {x:.3f} Z: {z:.3f}]"

    @pyqtProperty(QObject, constant=True)
    def toolCard(self):
        """The operation's tool, as its ToolCard."""
        if self._tool_card is None:
            self._tool_card = self._make_tool_card()
        return self._tool_card

    def _make_tool_card(self):
        from teachinlathe.tooling.model.data_types import CuttingTool
        from teachinlathe.ui.tabs.programs.backplot import tool_source
        from teachinlathe.ui.tabs.tool_library.tool_library_models import view_of
        entry = self._use_case.tool_entry(self._program, self._index)
        if entry is None:
            return ToolCard(parent=self)
        result = self._use_case.tool_check(self._program, self._index)
        if result.status is ToolStatus.OK:
            tool = tool_source.tool_in(int(entry.tool_holder_id))
        else:
            try:
                tool = CuttingTool.from_json(entry.snapshot.get("cutting_tool") or {})
            except Exception:
                tool = None
        # The view lives as long as this editor: QML holds only a reference.
        view = view_of(tool, self)
        return ToolCard(tool_no=int(entry.tool_holder_id), view=view,
                        toolchange_position=entry.toolchange_position, status=result.status,
                        # not one it cannot cut with
                        suggested_tool_no=0 if result.status is ToolStatus.UNFIT else int(result.tool_holder_id),
                        users=self._use_case.tool_users_below(self._program, self._index), parent=self)

    @pyqtSlot(int, int, int)
    def useTool(self, tool_no, toolchange_position, scope):
        """Cut with the tool in holder ``tool_no``, changed to at
        ``toolchange_position`` (a ToolCard.ChangePosition), for ``scope``'s
        operations (a ToolCard.Scope). The editor is made again, with it."""
        self._tab.use_tool(self._index, tool_no, ToolCard.position_of(toolchange_position),
                           ToolCard.scope_of(scope))


def _tool_start(x_start, z_start, clearance, is_id: bool = False) -> dict:
    """Where the tool is placed before it starts and after it is done,
    {x (a diameter), z}: P1 - ``x_start``, ``z_start`` - with ``clearance``,
    an operation's ``tool_clearance`` dict, off it (ToolClearance.point_off)."""
    x, z = ToolClearance.from_dict(clearance).point_off(float(x_start or 0), float(z_start or 0), is_id)
    return {"x": x, "z": z}


class FacingEditorViewModel(ToolOperationEditorViewModel):
    update_type = "facing"

    #: Where the tool starts changed: the operation.
    toolStartChanged = pyqtSignal()

    def __init__(self, tab, program, index, operation, parent=None):
        super().__init__(tab, program, index, operation, parent)
        self.operationChanged.connect(self.toolStartChanged)

    @pyqtProperty("QVariant", notify=toolStartChanged)
    def toolStart(self):
        """Where the tool is placed before it starts and after it is done,
        {x (a diameter), z}: P1 with the tool clearance off it."""
        geometry = self._operation.get("geometry_parameters") or {}
        cutting = self._operation.get("cutting_parameters") or {}
        return _tool_start(geometry.get("x_start"), geometry.get("z_start"), cutting.get("tool_clearance"))

    def _make_preview(self):
        """What facing cuts."""
        return self._preview_of(lambda op: qml_preview(self._use_case.facing_preview(op)))

    # Shared by every Facing of the program: kept by the tab.
    def _get_canvas_mirror(self):
        return self._tab.facingMirror

    def _set_canvas_mirror(self, on):
        self._tab.facingMirror = on

    canvasMirror = pyqtProperty(bool, _get_canvas_mirror, _set_canvas_mirror)


class TurningEditorViewModel(ToolOperationEditorViewModel):
    update_type = "turning"
    planned_preview = True

    #: What it shows from the program changed: the operation, or what is around it.
    turningChanged = pyqtSignal()

    def __init__(self, tab, program, index, operation, parent=None):
        super().__init__(tab, program, index, operation, parent)
        self.operationChanged.connect(self.turningChanged)

    @pyqtProperty(bool, notify=turningChanged)
    def hasFinishingOperation(self):
        parent_order = int(self._operation.get("order", 0))
        return any(getattr(op, "type", "") == "turningFinish"
                   and int(getattr(op, "parentOrder", 0)) == parent_order
                   for op in getattr(self._program, "operations", []))

    @pyqtSlot()
    def addTurningFinish(self):
        self._tab.add_turning_finish(self._index)

    @pyqtProperty("QVariant", notify=turningChanged)
    def inlineProfile(self):
        """The OD profile the turning cuts, for the canvas and the stock cut out."""
        from teachinlathe.conversational.gcode.operations.profiling.operation_input import inline_turning_profile
        from teachinlathe.conversational.model.data_types import Operation
        if self._operation.get("type") != "turning":
            return {}
        profile = inline_turning_profile(Operation.from_dict(dict(self._operation)))
        return {
            "profile_type": profile.profile_type.value,
            "profile_primitives": [primitive.to_dict() for primitive in profile.profile_primitives],
        }

    @pyqtProperty("QVariant", notify=turningChanged)
    def toolStart(self):
        """Where the tool is placed before it starts and after it is done,
        {x (a diameter), z}: P1 with the tool clearance off it."""
        geometry = self._operation.get("geometry_parameters") or {}
        cutting = self._operation.get("cutting_parameters") or {}
        return _tool_start(geometry.get("x_start"), geometry.get("z_start"), cutting.get("tool_clearance"))


def _stock_inherited(editor) -> bool:
    """Whether the initial stock of ``editor``'s Profile Contour or
    Turning-Finish is inherited: kept to the stock to leave of the operation
    it follows (ConversationalUseCase.inherited_stock_source), there being
    one."""
    if not editor._operation.get("initial_stock_inherited", True):
        return False
    index = editor._current_index()
    return index is not None and editor._use_case.inherited_stock_source(editor._program, index) is not None


class TurningFinishEditorViewModel(ToolOperationEditorViewModel):
    update_type = "turningFinish"

    #: What it shows from the program changed: the operation, or what is around it.
    turningFinishChanged = pyqtSignal()

    def __init__(self, tab, program, index, operation, parent=None):
        super().__init__(tab, program, index, operation, parent)
        self.operationChanged.connect(self.turningFinishChanged)

    def _parent_turning(self):
        """The Turning it finishes, as its G-code has it (finish_parent)."""
        from teachinlathe.conversational.gcode.operations.profiling.operation_input import finish_parent
        index = self._current_index()
        return finish_parent(self._program.operations[:index], self._op) if index is not None else None

    @pyqtProperty("QVariant", notify=turningFinishChanged)
    def parentProfile(self):
        """The embedded OD profile this finish operation follows, for its canvas."""
        parent = self._parent_turning()
        if parent is None:
            return {}
        from teachinlathe.conversational.gcode.operations.profiling.operation_input import inline_turning_profile
        profile = inline_turning_profile(parent)
        return {
            "profile_type": profile.profile_type.value,
            "profile_primitives": [primitive.to_dict() for primitive in profile.profile_primitives],
        }

    @pyqtProperty("QVariant", notify=turningFinishChanged)
    def workpiece(self):
        workpiece = self._use_case.workpiece(self._program)
        parent = self._parent_turning()
        if parent is None:
            return workpiece
        geometry = parent.geometryParameters
        has_header_stock = float(workpiece.get("external_diameter", 0) or 0) > 0 and \
            float(workpiece.get("stock_length", 0) or 0) > 0
        if not has_header_stock and geometry.xStart > 0 and geometry.zStart > geometry.zEnd:
            workpiece["external_diameter"] = geometry.xStart
            workpiece["stock_length"] = max(10.0, max(0.0, -geometry.zEnd) + 10.0)
        if geometry.xStart > 0 and geometry.zStart > geometry.zEnd:
            workpiece["face_z"] = max(0.0, float(workpiece.get("face_z", 0) or 0), geometry.zStart)
            workpiece["break_after_profile"] = True
            workpiece.pop("break_after_z", None)
            workpiece.pop("break_after_setback", None)
        return workpiece

    @pyqtProperty(bool, notify=turningFinishChanged)
    def stockInherited(self):
        """Whether its initial stock is the stock to leave of the Turning it
        finishes - kept to it until it is edited."""
        return _stock_inherited(self)

    @pyqtProperty("QVariant", notify=turningFinishChanged)
    def toolStart(self):
        """Where the tool is placed before it starts and after each pass,
        {x (a diameter), z}: P1 with the tool clearance off it."""
        op = self._operation
        return _tool_start(op.get("p1_x"), op.get("p1_z"), op.get("tool_clearance"))

    @pyqtProperty(bool, notify=turningFinishChanged)
    def undercutAvailable(self):
        from teachinlathe.conversational.model.data_types import BlendType
        parent = self._parent_turning()
        return bool(parent and parent.geometryParameters.shoulderBlend.blend_type is BlendType.NONE)

    def _make_preview(self):
        return self._preview_of(
            lambda op: qml_preview(self._use_case.profile_contour_preview(self._program, self._index, op)))


class ProfileFollowingEditorViewModel(ToolOperationEditorViewModel):
    """Profile Roughing and Profile Contour: they cut the profile they name
    (``profiling_parameters.profile_id``), one of the Define Profiles above."""

    #: What it shows from the program changed: the operation, or what is around it.
    profileFollowingChanged = pyqtSignal()

    def __init__(self, tab, program, index, operation, parent=None):
        super().__init__(tab, program, index, operation, parent)
        self.operationChanged.connect(self.profileFollowingChanged)

    @property
    def _profile_id(self) -> int:
        return int((self._operation.get("profiling_parameters") or {}).get("profile_id") or 0)

    @pyqtProperty("QVariant", notify=profileFollowingChanged)
    def profile(self):
        """The Define Profile it cuts, as its details payload, or {} when
        there is none of its id above."""
        return self._use_case.profile_before(self._program, self._index, self._profile_id)

    @pyqtProperty("QVariantList", notify=profileFollowingChanged)
    def profileIds(self):
        """The ids of the Define Profiles above, in the program's order: the
        profiles it can cut."""
        return [int(p.profile_id) for p in self._use_case.profiles_before(self._program, self._index)]

    def _tool_start_of(self, clearance, strategy_key: str) -> dict:
        """Where the tool is placed before it starts and after it is done,
        {x (a diameter), z}: P1 with ``clearance`` off it - toward the axis
        for an ID profile: its profile's type, or the one its strategy
        (``strategy_key``) keeps when there is no profile."""
        params = self._operation.get("profiling_parameters") or {}
        kind = (self.profile or {}).get("profile_type") \
            or (self._operation.get(strategy_key) or {}).get("profiling_type", ProfilingType.OD)
        return _tool_start(params.get("x_start"), params.get("z_start"), clearance,
                           ProfilingType(kind) is ProfilingType.ID)


class ProfileRoughingEditorViewModel(ProfileFollowingEditorViewModel):
    update_type = "profileRoughing"
    # the plan takes up to a second: worked out in the planning worker, and
    # the screen goes on meanwhile
    planned_preview = True

    #: Where the tool starts changed: the operation, or the profile above it.
    toolStartChanged = pyqtSignal()

    def __init__(self, tab, program, index, operation, parent=None):
        super().__init__(tab, program, index, operation, parent)
        self.operationChanged.connect(self.toolStartChanged)

    @pyqtProperty("QVariant", notify=toolStartChanged)
    def toolStart(self):
        """Where the tool is placed before it starts and after it is done,
        {x (a diameter), z}: P1 with the tool clearance off it."""
        cutting = self._operation.get("cutting_parameters") or {}
        return self._tool_start_of(cutting.get("tool_clearance"), "profile_roughing_strategy")

    @pyqtProperty("QVariantList", constant=True)
    def diagonalAngleRange(self):
        """The angles the diagonal passes may run at, [lowest, highest], in
        degrees from the Z axis."""
        return list(DIAGONAL_ANGLE_RANGE)

    @pyqtSlot()
    def addRestRoughing(self):
        """For what this roughing leaves: a copy of this roughing on rest
        material, with no tool yet - opened."""
        self._tab.add_rest_roughing(self._index)

    @pyqtProperty(bool, notify=toolStartChanged)
    def hasProfileContour(self):
        """Whether what this roughing leaves already has a Profile Contour."""
        return self._index is not None and self._use_case.has_profile_contour(self._program, self._index)

    @pyqtSlot()
    def addProfileContour(self):
        """For what this roughing leaves: a Profile Contour on its profile, from
        its P1, with its stock to leave - opened."""
        self._tab.add_profile_contour(self._index)


class ProfileContourEditorViewModel(ProfileFollowingEditorViewModel):
    update_type = "profileContour"

    #: Whether its initial stock is inherited changed: the operation, or the
    #: operations above it.
    stockInheritedChanged = pyqtSignal()
    #: Where the tool starts changed: the operation, or the profile above it.
    toolStartChanged = pyqtSignal()

    def __init__(self, tab, program, index, operation, parent=None):
        super().__init__(tab, program, index, operation, parent)
        self.operationChanged.connect(self.stockInheritedChanged)
        self.operationChanged.connect(self.toolStartChanged)

    @pyqtProperty("QVariant", notify=toolStartChanged)
    def toolStart(self):
        """Where the tool is placed before it starts and after each pass,
        {x (a diameter), z}: P1 with the tool clearance off it."""
        return self._tool_start_of(self._operation.get("tool_clearance"), "profile_contour_strategy")

    @pyqtProperty(bool, notify=stockInheritedChanged)
    def stockInherited(self):
        """Whether its initial stock is the stock to leave of the Profile
        Roughing above it on its profile - kept to it until it is edited."""
        return _stock_inherited(self)

    def _make_preview(self):
        return self._preview_of(
            lambda op: qml_preview(self._use_case.profile_contour_preview(self._program, self._index, op)))


class DrillingEditorViewModel(ToolOperationEditorViewModel):
    update_type = "drilling"

    def __init__(self, tab, program, index, operation, parent=None):
        super().__init__(tab, program, index, operation, parent)
        from teachinlathe.tooling.model.data_types import DrillingTool
        from teachinlathe.ui.tabs.tool_library.DrillingToolView import DrillingToolView
        tool = self._use_case.tool_of(program, index)
        # lives as long as this editor: QML holds only a reference
        self._drill = (DrillingToolView(tool, self)
                       if isinstance(tool, DrillingTool) and tool.diameter > 0 else None)

    def _make_preview(self):
        """What drilling cuts: a feed each peck."""
        return self._preview_of(lambda op: qml_preview(self._use_case.drilling_preview(op)))

    @pyqtProperty(QObject, constant=True)
    def drill(self):
        """The drill it cuts with, as the Tool Library shows it (a
        DrillingToolView); None with no drill - or one not as chosen, or of
        no diameter."""
        return self._drill


class TappingEditorViewModel(ToolOperationEditorViewModel):
    update_type = "tapping"

    def __init__(self, tab, program, index, operation, parent=None):
        super().__init__(tab, program, index, operation, parent)
        from teachinlathe.tooling.model.data_types import TappingTool
        from teachinlathe.ui.tabs.tool_library.TappingToolView import TappingToolView
        tool = self._use_case.tool_of(program, index)
        # lives as long as this editor: QML holds only a reference
        self._tap = (TappingToolView(tool, self)
                     if isinstance(tool, TappingTool) and tool.diameter > 0 and tool.pitch > 0 else None)

    @pyqtProperty(QObject, constant=True)
    def tap(self):
        """The tap it cuts with, as the Tool Library shows it (a
        TappingToolView); None with no tap - or one not as chosen, or of no
        diameter or pitch."""
        return self._tap


class PartingEditorViewModel(ToolOperationEditorViewModel):
    update_type = "parting"

    def _make_preview(self):
        """What parting cuts: its edge break and feeds."""
        return self._preview_of(lambda op: qml_preview(self._use_case.parting_preview(op)))


class G33ThreadingEditorViewModel(ToolOperationEditorViewModel):
    """G33 Threading: its infeed and tapers QML's ThreadCut enums."""
    update_type = "g33Threading"

    passesChanged = pyqtSignal()

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.operationChanged.connect(self.passesChanged)

    def _for_qml(self, operation):
        return ThreadCut.for_qml(operation)

    def _from_qml(self, patch):
        return ThreadCut.from_qml(patch)

    @pyqtProperty(bool, constant=True)
    def isRepair(self):
        """Whether it is a Thread Repair's editor."""
        return False

    @pyqtProperty("QVariant", notify=passesChanged)
    def taperLengths(self):
        """The tapers' lengths along Z, {entry, exit}: 0 for none, or while
        the thread's depth is not set or a taper's angle is wrong."""
        op = self._op
        if op is None:
            return {"entry": 0.0, "exit": 0.0}
        lengths = {}
        for name, taper in (("entry", op.entry_taper), ("exit", op.exit_taper)):
            try:
                lengths[name] = taper.length(op.final_radial_depth, op.lead) if op.final_radial_depth > 0 else 0.0
            except ValueError:
                lengths[name] = 0.0
        return lengths

    @pyqtProperty(int, notify=passesChanged)
    def passCount(self):
        """How many passes cut the thread, each start, spring passes not
        counted; 0 while its depth or First Pass is not set."""
        op = self._op
        if op is None:
            return 0
        return roughing_pass_count(op.final_radial_depth, float(op.initial_doc), op.infeed)

    @pyqtSlot(float)
    def editPitch(self, pitch):
        """The pitch, and the calculated diameter with it."""
        self.edit({"pitch": pitch, **self._op.calculated_diameter(pitch)})

    @pyqtSlot()
    def calculateDiameter(self):
        """The calculated diameter, from the one taught in and the pitch."""
        patch = self._op.calculated_diameter()
        if patch:
            self.edit(patch)

    @pyqtSlot(str, result=float)
    def threadAngle(self, form):
        """The included angle of a thread form's flanks, degrees - metric's
        60 when the form is unknown."""
        try:
            return ThreadForm(str(form or "").lower()).angle
        except ValueError:
            return ThreadForm.METRIC.angle


class ThreadRepairEditorViewModel(G33ThreadingEditorViewModel):
    """Thread Repair: a G33 thread cut again in the groove it was picked up
    in. Two pages (``page``, a ThreadPickUp.Page): where the thread is picked
    up - Done (``pickUp``) keeps where the tool's tip and the spindle stand -
    and how it is cut, G33 Threading's cards. It opens on the first while
    the thread is not picked up."""
    update_type = "threadRepair"

    pageChanged = pyqtSignal()
    #: where the thread was picked up, or the tool it is cut with, changed
    referenceChanged = pyqtSignal()
    #: what the machine shows changed: the tip's Z, the spindle's angle,
    #: whether it is referenced or turns, the current loaded tool
    machineChanged = pyqtSignal()

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.operationChanged.connect(self.referenceChanged)
        op = self._op
        self._page = ThreadPickUp.Page.Threading if getattr(op, "reference", None) is not None \
            else ThreadPickUp.Page.PickUp
        self._machine = None
        try:
            self._use_case.notify_spindle(self._on_machine)
            self._use_case.positions().notify(self._on_machine)
            self._use_case.loaded_tool_signal().connect(self._on_machine)
            # a tool chosen changes why it cannot be picked up
            self.operationChanged.connect(self._on_machine)
            self._machine_ok = True
        except Exception:
            # no machine (HAL) to pick a thread up on
            self._machine_ok = False
        self._machine = self._machine_now()

    def _machine_now(self):
        if not self._machine_ok:
            return (0.0, 0.0, False, ThreadPickUp.Refusal.AngleNotReferenced.value, 0, False)
        index = self._current_index()
        refusal = self._use_case.pick_up_refusal(self._program, index) if index is not None and index >= 0 \
            else PickUpRefusal.NO_TOOL
        loaded_no, loaded_threading = self._use_case.loaded_tool()
        return (round(self._use_case.positions().teachInZ(), 3), round(self._use_case.spindle_angle(), 1),
                self._use_case.spindle_angle_referenced(), ThreadPickUp.refusal_for_qml(refusal), loaded_no, loaded_threading)

    def _on_machine(self, *_):
        machine = self._machine_now()
        if machine != self._machine:
            self._machine = machine
            self.machineChanged.emit()

    @pyqtProperty(bool, constant=True)
    def isRepair(self):
        return True

    @pyqtProperty(int, notify=pageChanged)
    def page(self):
        """The page shown: a ThreadPickUp.Page."""
        return self._page.value

    @pyqtSlot()
    def showPickUp(self):
        """Back to where the thread is picked up; what it was picked up at
        stays until it is picked up again."""
        if self._page is not ThreadPickUp.Page.PickUp:
            self._page = ThreadPickUp.Page.PickUp
            self.pageChanged.emit()

    @pyqtSlot()
    def pickUp(self):
        """Done: the thread picked up where the tool's tip and the spindle
        stand now, and on to how it is cut - unless it cannot be (pickUpRefusal)."""
        index = self._current_index()
        if index is None or index < 0 or not self._machine_ok:
            return
        result = self._use_case.pick_up_thread(self._program, index)
        if isinstance(result, PickUpRefusal):
            self._on_machine()
            return
        self.edit({"reference": result.to_dict()})
        self._page = ThreadPickUp.Page.Threading
        self.pageChanged.emit()

    @pyqtProperty(float, notify=machineChanged)
    def liveZ(self):
        """Where the tool's tip is along Z now, work coordinates."""
        return self._machine[0]

    @pyqtProperty(float, notify=machineChanged)
    def spindleAngle(self):
        """The spindle's angle past its index now, degrees."""
        return self._machine[1]

    @pyqtProperty(bool, notify=machineChanged)
    def angleReferenced(self):
        """Whether the spindle's index has been seen: its angle means something."""
        return self._machine[2]

    @pyqtProperty(int, notify=machineChanged)
    def pickUpRefusal(self):
        """Why the thread cannot be picked up now: a ThreadPickUp.Refusal,
        CanPickUp when it can."""
        return self._machine[3]

    @pyqtProperty(int, notify=machineChanged)
    def loadedToolNo(self):
        """The T number of the current loaded tool, 0 for none."""
        return self._machine[4]

    @pyqtProperty(bool, notify=machineChanged)
    def loadedToolIsThreading(self):
        """Whether the current loaded tool is a threading tool."""
        return self._machine[5]

    @pyqtProperty(int, notify=referenceChanged)
    def operationToolNo(self):
        """The T number of the tool the operation cuts with, 0 with none."""
        index = self._current_index()
        entry = self._use_case.tool_entry(self._program, index) if index is not None and index >= 0 else None
        return int(entry.tool_holder_id) if entry is not None else 0

    @pyqtProperty("QVariant", notify=referenceChanged)
    def reference(self):
        """Where the thread was picked up, {z, spindle_angle, tool_no}; None
        while it was not."""
        op = self._op
        reference = getattr(op, "reference", None)
        return reference.to_dict() if reference is not None else None


class PositionAtEditorViewModel(OperationEditorViewModel):
    update_type = "positionAt"


class KnurlingEditorViewModel(OperationEditorViewModel):
    update_type = "knurling"


class ProfilingEditorViewModel(OperationEditorViewModel):
    update_type = "profiling"

    @pyqtSlot()
    def addFinish(self):
        """A finishing pass right after this one."""
        self._tab.add_profiling_finish(self._index)


class GrooveEditorViewModel(ToolOperationEditorViewModel):
    """Groove Roughing, BiDirectional Grooving and Groove Finishing: they cut
    a radial profile above, and show what they would cut (the use case's
    groove_preview)."""

    @pyqtSlot(int, result="QVariant")
    def radialProfile(self, profile_id):
        """The Define Radial Profile ``profile_id`` above - the last one with
        none - as its details payload, or {}."""
        return self._use_case.radial_profile_before(self._program, self._index, profile_id)

    def _make_preview(self):
        """What it cuts."""
        return self._preview_of(
            lambda op: qml_preview(self._use_case.groove_preview(self._program, self._index, op)))


class GrooveRoughingEditorViewModel(GrooveEditorViewModel):
    update_type = "grooveRoughing"


class GrooveBidirectionalEditorViewModel(GrooveEditorViewModel):
    update_type = "grooveBidirectional"


class GrooveFinishingEditorViewModel(GrooveEditorViewModel):
    update_type = "grooveFinishing"


class DefineProfileEditorViewModel(OperationEditorViewModel):
    """A profile drawn by hand or read from a drawing: its summary in the
    details pane and the full screen editor."""
    update_type = "defineProfile"

    #: What it shows from the program changed: the operation, or what is around it.
    defineProfileChanged = pyqtSignal()
    #: OD or ID to be chosen again (``chooseProfileType``), for the profile
    #: with this id, which is now this ("od" / "id").
    profileTypeChoiceRequested = pyqtSignal(int, str, arguments=["profileId", "profileType"])

    def __init__(self, tab, program, index, operation, parent=None):
        super().__init__(tab, program, index, operation, parent)
        self.operationChanged.connect(self.defineProfileChanged)

    @pyqtProperty("QVariant", notify=defineProfileChanged)
    def workpiece(self):
        return self._use_case.workpiece(self._program)

    @pyqtProperty(str, notify=defineProfileChanged)
    def editorTitle(self):
        """The profile editor's title: the operation as it is now (its OD or
        ID can change on it)."""
        if self._op is None:
            return ""
        return f"Op#{self._op.order} {self._op.display_name()}"

    @pyqtProperty(bool, notify=defineProfileChanged)
    def profileTypeChangeable(self):
        """Whether OD or ID can be chosen again: an imported profile's alone -
        a drawn one is made OD or ID, and stays."""
        return self._op is not None and self._op.PROFILE_TYPE_CHANGEABLE

    @pyqtSlot()
    def chooseProfileType(self):
        """OD or ID asked to be chosen again: profileTypeChoiceRequested."""
        if self.profileTypeChangeable:
            self.profileTypeChoiceRequested.emit(int(self._op.profile_id), self._op.profile_type.value)

    @pyqtSlot()
    def openEditor(self):
        self._tab.open_profile_editor(self._index)

    # ── what the profile editor does to the primitives (profile_editing) ────

    def _primitives(self):
        return list(self._operation.get("profile_primitives") or [])

    def _edit_primitives(self, primitives):
        self.edit({"profile_primitives": primitives})

    @pyqtSlot(int, "QVariant")
    def updatePrimitive(self, index, primitive):
        """The primitive at ``index`` as its card edited it."""
        self._edit_primitives(profile_editing.with_primitive(self._primitives(), index, to_py(primitive)))

    @pyqtSlot(int, str)
    def addBlend(self, index, blend_type):
        """A ``blend_type`` blend at the end of the primitive at ``index``."""
        self._edit_primitives(profile_editing.with_blend(self._primitives(), index, blend_type))

    @pyqtSlot(int, str, result=int)
    def insertPrimitive(self, index, kind):
        """A new ``kind`` primitive at ``index``, starting where the one
        before it ends: where it went."""
        primitives, at = profile_editing.with_new_primitive(
            self._primitives(), index, kind, str(self._operation.get("profile_type") or "od"))
        self._edit_primitives(primitives)
        return at

    @pyqtSlot(int, result=int)
    def deletePrimitive(self, index):
        """The primitive at ``index`` gone: the one to select after, -1 for none."""
        primitives, selected = profile_editing.without_primitive(self._primitives(), index)
        self._edit_primitives(primitives)
        return selected

    @pyqtSlot("QVariant")
    def setPrimitives(self, primitives):
        """All the primitives, as the canvas changed them (a run's diameter)."""
        self._edit_primitives(profile_editing.renumbered(to_py(primitives) or []))


class DefineRadialProfileEditorViewModel(OperationEditorViewModel):
    update_type = "defineRadialProfile"

    @pyqtSlot()
    def openEditor(self):
        self._tab.open_radial_profile_editor(self._index)

    # ── what the radial profile editor does to the primitives ───────────────

    def _primitives(self):
        return list(self._operation.get("profile_primitives") or [])

    def _edit_primitives(self, primitives):
        self.edit({"profile_primitives": primitives})

    @pyqtSlot(int, "QVariant")
    def updatePrimitive(self, index, primitive):
        """The primitive at ``index`` as its card edited it."""
        self._edit_primitives(profile_editing.with_radial_primitive(self._primitives(), index, to_py(primitive)))

    @pyqtSlot(str, result=int)
    def addPrimitive(self, kind):
        """A new ``kind`` primitive ("groove", "repeat") last: where it went."""
        primitives, at = profile_editing.with_new_radial_primitive(self._primitives(), kind)
        self._edit_primitives(primitives)
        return at

    @pyqtSlot(int, result=int)
    def deletePrimitive(self, index):
        """The primitive at ``index`` gone: the one to select after, -1 for none."""
        primitives, selected = profile_editing.without_radial_primitive(self._primitives(), index)
        self._edit_primitives(primitives)
        return selected


# The editor for each operation type.
EDITORS = {
    "positionAt": PositionAtEditorViewModel,
    "facing": FacingEditorViewModel,
    "turning": TurningEditorViewModel,
    "turningFinish": TurningFinishEditorViewModel,
    "knurling": KnurlingEditorViewModel,
    "profiling": ProfilingEditorViewModel,
    "profileRoughing": ProfileRoughingEditorViewModel,
    "profileContour": ProfileContourEditorViewModel,
    "grooveRoughing": GrooveRoughingEditorViewModel,
    "grooveBidirectional": GrooveBidirectionalEditorViewModel,
    "grooveFinishing": GrooveFinishingEditorViewModel,
    "defineProfile": DefineProfileEditorViewModel,
    "importDxfProfile": DefineProfileEditorViewModel,
    "defineRadialProfile": DefineRadialProfileEditorViewModel,
    "drilling": DrillingEditorViewModel,
    "g33Threading": G33ThreadingEditorViewModel,
    "threadRepair": ThreadRepairEditorViewModel,
    "parting": PartingEditorViewModel,
    "tapping": TappingEditorViewModel,
}


def editor_for(tab, program, index, operation, parent=None):
    """The editor for the header (index -1) or the operation at ``index``,
    or None for a type without one."""
    if index < 0:
        return HeaderEditorViewModel(tab, program, index, operation, parent)
    editor_class = EDITORS.get(operation.get("type", ""))
    return editor_class(tab, program, index, operation, parent) if editor_class else None
