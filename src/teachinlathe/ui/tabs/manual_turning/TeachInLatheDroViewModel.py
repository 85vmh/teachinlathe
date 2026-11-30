import logging
import math
from typing import Optional

from PyQt6.QtCore import QObject, pyqtEnum, pyqtProperty, pyqtSignal, pyqtSlot
from teachinlathe.core.command_repository import command_repository, issue_mdi
from teachinlathe.core.status_repository import status_repository
from teachinlathe.core.tool_library_repository import tool_library_repository

from teachinlathe.core.positions_repository import Axis, Positions
from teachinlathe.core.predefined_positions_repository import predefined_positions
from teachinlathe.core.lathe_hal_component import TeachInLatheComponent
from teachinlathe.manual.logic.machine_limits import MachineLimitsHandler
from teachinlathe.manual.model.limits import (
    LATHE_AXES, TOOL_LIMITS, LimitKind, LimitState, LimitStatus,
)
from teachinlathe.tooling.model.data_types import ZOffsetPlace

log = logging.getLogger(__name__)


class LimitStatusType(QObject):
    """QML's LimitStatus (``LimitStatus.REACHED``, ...), registered by
    AppWindow."""

    Status = pyqtEnum(LimitStatus)


class LimitKindType(QObject):
    """QML's LimitKind (``LimitKind.X_MINUS``, ...), registered by AppWindow:
    which limit a slot is for."""

    Kind = pyqtEnum(LimitKind)


class TeachInLatheDroViewModel(QObject):
    touchOffValueInputRequested = pyqtSignal(str)
    droChanged = pyqtSignal()
    limitsChanged = pyqtSignal()
    actionRejected = pyqtSignal(str)
    setDatumValueInputRequested = pyqtSignal()
    #: The work offset in use, or whether it can be changed, changed.
    workOffsetChanged = pyqtSignal()
    #: Something the operator is told in a toast, not a refusal.
    noticeShown = pyqtSignal(str)
    #: Whether M6, G28 or G30 is set changed.
    predefinedPositionsChanged = pyqtSignal()
    #: The current loaded tool, or whether its offsets are set, changed.
    toolStateChanged = pyqtSignal()
    #: The current loaded tool, or what it is, changed: its drawing.
    toolDrawingChanged = pyqtSignal()

    #: The work offsets the operator can choose, as a program's header has
    #: them (HeaderDetailsView): G54 is stat.g5x_index 1.
    WORK_OFFSETS = ("G54", "G55", "G56", "G57", "G58", "G59")

    #: A limit's value while it has none.
    LIMIT_NONE = "--none--"

    def __init__(self, parent=None, tool_library=None):
        super().__init__(parent)
        self._tool_library = tool_library_repository() if tool_library is None else tool_library
        # the current loaded tool's drawing, and the tool it was built for
        self._tool_outline = None
        self._tool_outline_key = None
        self.limitsHandler = MachineLimitsHandler()
        self.latheComponent = TeachInLatheComponent()
        self.setDefaultMachineLimits(self.limitsHandler.getDefaultMachineLimits())
        self.latheComponent.comp.addListener(TeachInLatheComponent.PinJoystickIsFeeding, self.onJoystickFeedingChanged)

        self.status = status_repository()
        self.positions = Positions()

        self._mm_fmt = '%10.3f'
        self._in_fmt = '%9.4f'
        self._fmt = self._mm_fmt
        self._units = "mm"
        self.isDiameterMode = True
        self.previousMachineLimits = None
        self.currentMachineLimits = None
        self.currentXAbsValue = 0
        self.currentZAbsValue = 0
        # the machine coordinates, X on the radius: where the axes are, the
        # work offset and the tool offset aside
        self.currentXMachineValue = 0
        self.currentZMachineValue = 0
        self.isXAbs = True
        self.lastXAbsValue = 0
        self.isZAbs = True
        self.lastZAbsValue = 0
        self._x_primary_value = "+0000.000"
        self._x_secondary_value = "+0000.000"
        self._x_secondary_visible = False
        self._z_primary_value = "+0000.000"
        self._z_secondary_value = "+0000.000"
        self._z_secondary_visible = False
        self._is_feeding = bool(self.latheComponent.comp.getPin(TeachInLatheComponent.PinJoystickIsFeeding).value)
        # the work offset asked for and not in use yet: told once it is
        self._work_offset_asked = None

        # each limit's value, status and whether it can be turned on
        self.limits = {kind: LimitState() for kind in LimitKind}
        # the current workholding's Z-minus, machine coordinates (setChuckLimit),
        # and whether Z is on it while it is the Z- limit in use
        self._chuck_limit: Optional[float] = None
        self._chuck_reached = False

        self.status.program_units.notify(self.updateUnits, 'string')
        self.status.g5x_index.notify(self._on_work_offset)
        self._predefined = predefined_positions()
        self._predefined.changed.connect(self.predefinedPositionsChanged)
        self._predefined.changed.connect(self.limitsChanged)
        # G28's and G30's positions, kept here: the machine is compared with
        # them at every DRO update (atG28, atG30)
        self._predefined.changed.connect(self._keep_move_targets)
        self._keep_move_targets()
        # the current loaded tool's offsets: set on each axis, or not
        self._tool_set = {axis: False for axis in LATHE_AXES}
        self._tool_library.toolsChanged.connect(self._on_tool_state)
        self._tool_library.currentLoadedToolChanged.connect(self._on_tool_state)
        self._tool_library.touchedOff.connect(self._on_tool_state)
        self._on_tool_state()
        # each axis's offset the tool limits were last put on the machine with
        self._offsets = self._current_offsets()
        self.positions.notify(self._follow_offsets)
        self.positions.notify(self.updateValues)
        self.positions.notify(self.onAbsPositionUpdated)
        self.limitsHandler.onLimitsChanged.connect(self.onMachineLimitsChanged)

        self.updateUnits()
        self.updateValues()

    @pyqtProperty(str, notify=droChanged)
    def xPrimaryValue(self):
        return self._x_primary_value

    @pyqtProperty(str, notify=droChanged)
    def xSecondaryValue(self):
        return self._x_secondary_value

    # Whether each axis shows its absolute position (else relative): what
    # the ABS/REL toggle lights.
    @pyqtProperty(bool, notify=droChanged)
    def xIsAbs(self):
        return self.isXAbs

    @pyqtProperty(bool, notify=droChanged)
    def zIsAbs(self):
        return self.isZAbs

    @pyqtProperty(bool, notify=droChanged)
    def xSecondaryVisible(self):
        return self._x_secondary_visible

    @pyqtProperty(str, notify=droChanged)
    def xMachineValue(self):
        """X in machine coordinates, on the radius."""
        return self._fmt % self.currentXMachineValue

    @pyqtProperty(str, notify=droChanged)
    def zMachineValue(self):
        """Z in machine coordinates."""
        return self._fmt % self.currentZMachineValue

    @pyqtProperty(str, notify=droChanged)
    def zPrimaryValue(self):
        return self._z_primary_value

    @pyqtProperty(str, notify=droChanged)
    def zSecondaryValue(self):
        return self._z_secondary_value

    @pyqtProperty(bool, notify=droChanged)
    def zSecondaryVisible(self):
        return self._z_secondary_visible

    @pyqtProperty(str, notify=droChanged)
    def units(self):
        return self._units

    def _value_text(self, kind: LimitKind) -> str:
        value = self.limits[kind].value
        return self.LIMIT_NONE if value is None else self._format_limit(value)

    # One property per limit for QML; the class body's signal is passed in,
    # its functions not seeing the names around them.
    def _value_property(kind, changed=limitsChanged):
        return pyqtProperty(str, lambda self: self._value_text(kind), notify=changed)

    def _status_property(kind, changed=limitsChanged):
        return pyqtProperty(int, lambda self: self.limits[kind].status.value, notify=changed)

    def _toggle_enabled_property(kind, changed=limitsChanged):
        return pyqtProperty(bool, lambda self: self.limits[kind].toggle_enabled, notify=changed)

    xMinusValue = _value_property(LimitKind.X_MINUS)
    xPlusValue = _value_property(LimitKind.X_PLUS)
    zMinusValue = _value_property(LimitKind.Z_MINUS)
    zPlusValue = _value_property(LimitKind.Z_PLUS)
    tailstockValue = _value_property(LimitKind.TAILSTOCK)

    xMinusStatus = _status_property(LimitKind.X_MINUS)
    xPlusStatus = _status_property(LimitKind.X_PLUS)
    zMinusStatus = _status_property(LimitKind.Z_MINUS)
    zPlusStatus = _status_property(LimitKind.Z_PLUS)
    tailstockStatus = _status_property(LimitKind.TAILSTOCK)
    chuckReached = pyqtProperty(bool, lambda self: self._chuck_reached, notify=limitsChanged)

    xMinusToggleEnabled = _toggle_enabled_property(LimitKind.X_MINUS)
    xPlusToggleEnabled = _toggle_enabled_property(LimitKind.X_PLUS)
    zMinusToggleEnabled = _toggle_enabled_property(LimitKind.Z_MINUS)
    zPlusToggleEnabled = _toggle_enabled_property(LimitKind.Z_PLUS)
    tailstockToggleEnabled = _toggle_enabled_property(LimitKind.TAILSTOCK)

    del _value_property, _status_property, _toggle_enabled_property

    def setDefaultMachineLimits(self, limits):
        self.latheComponent.comp.getPin(TeachInLatheComponent.PinAxisLimitXMin).value = limits.x_min_limit
        self.latheComponent.comp.getPin(TeachInLatheComponent.PinAxisLimitXMax).value = limits.x_max_limit
        self.latheComponent.comp.getPin(TeachInLatheComponent.PinAxisLimitZMin).value = limits.z_min_limit
        self.latheComponent.comp.getPin(TeachInLatheComponent.PinAxisLimitZMax).value = limits.z_max_limit

    def setChuckLimit(self, value: float):
        self._chuck_limit = float(value)
        self.limitsHandler.setChuckLimit(self._chuck_limit)
        self.limitsChanged.emit()

    def _format_limit(self, value):
        return self._fmt % float(value)

    def _rounded(self, value) -> float:
        """*value* as the screen has it - to its digits: what a limit is set to."""
        return float(self._format_limit(value))

    @pyqtSlot()
    def xPrimaryClicked(self):
        if not self._can_run_primary_click():
            return
        self.touchOffValueInputRequested.emit("x")

    @pyqtSlot()
    def zPrimaryClicked(self):
        if not self._can_run_primary_click():
            return
        self.touchOffValueInputRequested.emit("z")

    @pyqtSlot(str, "QVariant", str)
    def touchOff(self, axis, value, place=""):
        """A blade's Z: ``place`` is which of its points it was taken with -
        "-1", "0" or "1" - chosen in the touch-off dialog; empty for every
        other tool and axis (tool_library_repository.touch_off)."""
        z_offset_place = ZOffsetPlace(place) if place else None
        self._tool_library.touch_off(str(axis), value, z_offset_place)

    @pyqtSlot(int)
    def teachLimit(self, kind):
        kind = LimitKind(kind)
        if not self._limit_available(kind):
            return
        self._set_value(kind, self._teach_value(kind))

    def _teach_value(self, kind: LimitKind) -> float:
        if kind is LimitKind.TAILSTOCK:
            # the tailstock is the machine's, whatever the tool: where the
            # axis is, G53, no offset
            return self.positions.teachInZ(machineCoordinate=True)
        if kind.axis is Axis.X:
            factor = 2.0 if self.isDiameterMode else 1.0
            return factor * self.positions.teachInX()
        return self.positions.teachInZ()

    @pyqtSlot(int, float)
    def commitLimit(self, kind, value):
        if math.isfinite(value):
            self._set_value(LimitKind(kind), value)

    def _set_value(self, kind: LimitKind, value: float) -> None:
        limit = self.limits[kind]
        limit.value = self._rounded(value)
        limit.toggle_enabled = True
        self.limitsChanged.emit()

    @pyqtSlot(int)
    def toggleLimit(self, kind):
        kind = LimitKind(kind)
        if not self._limit_available(kind) or self.limits[kind].value is None:
            return
        if kind.is_tool_limit:
            self._toggle_tool_limit(kind)
        else:
            self.tailstockLimitToggle()

    def _toggle_status(self, kind: LimitKind) -> None:
        limit = self.limits[kind]
        limit.status = LimitStatus.PENDING if limit.status is LimitStatus.DISABLED else LimitStatus.DISABLED
        self.limitsChanged.emit()

    #: What of a tool limit's value is its axis's: X's are diameters, the
    #: axis goes by the radius.
    AXIS_FACTOR = {Axis.X: 0.5, Axis.Z: 1.0}

    def _current_offsets(self):
        return {Axis.X: self.positions.getXPosition().offset,
                Axis.Z: self.positions.getZPosition().offset}

    def _tool_limit_on_machine(self, kind: LimitKind) -> float:
        """Where a tool limit, set in the current loaded tool's coordinates,
        is on the machine: the axis's offset (work offset, G92, tool) plus it."""
        axis = kind.axis
        return self._offsets[axis] + self.AXIS_FACTOR[axis] * self.limits[kind].value

    def _toggle_tool_limit(self, kind: LimitKind) -> None:
        self._toggle_status(kind)
        self._offsets = self._current_offsets()
        self.limitsHandler.setToolLimit(kind, self._tool_limit_on_machine(kind))
        self.limitsHandler.setToolLimitActive(kind, self.limits[kind].on)

    def _follow_offsets(self, pos=None):
        """The tool limits are in the coordinates of the current loaded tool:
        Z -10 stops each tool at its own -10. Where that is on the machine
        moves with the axis's offset - another tool, a touch-off, another
        work offset - so a limit in use is put on the machine again whenever
        its axis's offset changes. Pending, not enabled, until the axis is on
        the right side of it again: only then is the pin written
        (onAbsPositionUpdated). The tailstock is the machine's, and stays."""
        offsets = self._current_offsets()
        moved = {axis for axis in offsets if abs(offsets[axis] - self._offsets[axis]) >= 1e-9}
        if not moved:
            return
        self._offsets = offsets
        following = {}
        for axis in moved:
            for kind in TOOL_LIMITS[axis]:
                limit = self.limits[kind]
                if limit.on:
                    limit.status = LimitStatus.PENDING
                    following[kind] = self._tool_limit_on_machine(kind)
        if following:
            log.debug("offsets now %s: limits follow to %s", offsets, following)
            self.limitsHandler.moveToolLimits(following)

    def tailstockLimitToggle(self):
        tailstock = self.limits[LimitKind.TAILSTOCK]
        self._toggle_status(LimitKind.TAILSTOCK)
        self.limitsHandler.setTailstockLimit(tailstock.value)
        self.limitsHandler.setTailstockLimitActive(tailstock.on)

    def updateUnits(self, units=None):
        if units is None:
            units = str(self.status.program_units)
        self._fmt = self._in_fmt if units == 'in' else self._mm_fmt
        self._units = units
        self.droChanged.emit()
        self.updateDro()

    def updateValues(self, pos=None):
        x, z = self.positions.getXPosition(), self.positions.getZPosition()
        self.currentXAbsValue = x.g5xPosition
        self.currentZAbsValue = z.g5xPosition
        self.currentXMachineValue = x.machinePosition
        self.currentZMachineValue = z.machinePosition
        self.updateDro()

    @pyqtSlot()
    def xZeroClicked(self):
        if not self._tool_set[Axis.X]:
            return
        self.isXAbs = False
        self.lastXAbsValue = self.currentXAbsValue
        self.updateDro()

    @pyqtSlot()
    def zZeroClicked(self):
        if not self._tool_set[Axis.Z]:
            return
        self.isZAbs = False
        self.lastZAbsValue = self.currentZAbsValue
        self.updateDro()

    @pyqtSlot()
    def xAbsRelClicked(self):
        if not self._tool_set[Axis.X]:
            return
        self.isXAbs = not self.isXAbs
        if self.isXAbs:
            self.lastXAbsValue = 0
        self.updateDro()

    @pyqtSlot()
    def zAbsRelClicked(self):
        if not self._tool_set[Axis.Z]:
            return
        self.isZAbs = not self.isZAbs
        if self.isZAbs:
            self.lastZAbsValue = 0
        self.updateDro()

    @pyqtSlot()
    def zSetDatumClicked(self):
        """The datum's value asked for, in the touch-off dialog."""
        if not self._can_set_datum():
            return
        self.setDatumValueInputRequested.emit()

    @pyqtSlot("QVariant", str)
    def zSetDatumValueSelected(self, value, place=""):
        """The datum set where the current loaded tool is, at ``value``. A
        blade's ``place`` as touchOff's: used if it has no Z offset yet."""
        if not self._can_set_datum():
            return
        try:
            datum_value = float(value)
        except Exception:
            return
        if not self._tool_set[Axis.Z]:
            # A tool with no Z offset yet: this point is its Z - the offset
            # taken here, the tool reading the value here - as touching off
            # Z at it and setting the datum there would. The datum stays.
            if not self._tool_library.current_loaded_tool:
                self.actionRejected.emit("No tool loaded to set the datum with")
                return
            self.touchOff("z", datum_value, place)
            return
        issue_mdi(f"G10 L20 P{self._current_g5x_index()} Z{datum_value:.3f}")

    def _can_run_primary_click(self):
        if self._is_feeding:
            self.actionRejected.emit("Changing tool offsets not allowed when power feeding")
            return False
        return True

    def _can_set_datum(self):
        if self._is_feeding:
            self.actionRejected.emit("SetDatum not allowed when power feeding")
            return False
        return True

    def onJoystickFeedingChanged(self, value):
        self._is_feeding = bool(value)
        self.workOffsetChanged.emit()

    # ── the predefined positions: whether each is set ─────────────────────

    @pyqtProperty(bool, notify=predefinedPositionsChanged)
    def toolChangeSet(self):
        """M6: a tool change position set, not the INI's (predefined_positions_repository)."""
        return self._predefined.tool_change_set

    @pyqtProperty(bool, notify=predefinedPositionsChanged)
    def g28Set(self):
        return self._predefined.g28_set

    @pyqtProperty(bool, notify=predefinedPositionsChanged)
    def g30Set(self):
        return self._predefined.g30_set

    # ── setting them, on the back of the limits panel ─────────────────────

    @pyqtProperty("QVariant", notify=toolDrawingChanged)
    def currentToolOutline(self):
        """The current loaded tool as the backplot draws it, flat, in mm from
        its tip (X a radius): {loop, rings, lines}, each point [x, z]; null
        with no tool, or one the Tool Library cannot describe."""
        from teachinlathe.ui.tabs.programs.backplot import tool_source
        from teachinlathe.ui.tabs.programs.backplot.actors.insert_tool import plane_outline
        tool_no = self._tool_library.current_loaded_tool
        drawing = tool_source.describe(tool_no, repository=self._tool_library) if tool_no else None
        key = (tool_no, drawing)
        if key != self._tool_outline_key:
            outline = plane_outline(drawing) if drawing is not None else None
            if outline is not None:
                outline = {name: ([list(p) for p in value] if name == "loop"
                                  else [[list(p) for p in line] for line in value])
                           for name, value in outline.items()}
            self._tool_outline, self._tool_outline_key = outline, key
        return self._tool_outline

    @pyqtProperty("QVariant", notify=droChanged)
    def workOffsetOrigin(self):
        """Where the work offset in use (G54...) has its zero, machine
        coordinates (G53, X a radius): its offsets and G92's - as AXIS draws
        it, the same whatever the tool. Its name too."""
        stat = self.status.stat
        x = stat.g5x_offset[0] + stat.g92_offset[0]
        z = stat.g5x_offset[2] + stat.g92_offset[2]
        return {"x": float(x), "z": float(z), "name": self.workOffsetName}

    @pyqtProperty("QVariant", notify=droChanged)
    def toolTipPosition(self):
        """Where the current loaded tool's tip is, machine coordinates (G53,
        X a radius): the machine position - the point a tool without offsets
        has its tip on - less the tool offset in use, as AXIS draws the tool."""
        offset = self.status.stat.tool_offset
        return {"x": float(self.currentXMachineValue) - offset[0],
                "z": float(self.currentZMachineValue) - offset[2]}

    @pyqtProperty(float, notify=droChanged)
    def machineXValue(self):
        """The machine position X, G53 - a radius - as a number: where the
        drawing's cross is."""
        return float(self.currentXMachineValue)

    @pyqtProperty(float, notify=droChanged)
    def machineZValue(self):
        return float(self.currentZMachineValue)

    @pyqtSlot()
    def teachToolChange(self):
        """The tool change position (M6) where the machine is now (G53)."""
        self._predefined.set_tool_change(x=float(self.currentXMachineValue), z=float(self.currentZMachineValue))
        self.noticeShown.emit("M6 position set to the machine position")

    @pyqtSlot()
    def teachG28(self):
        """G28 where the machine is now: G28.1."""
        self._teach_position("G28.1", "G28")

    @pyqtSlot()
    def teachG30(self):
        self._teach_position("G30.1", "G30")

    #: how near the machine has to be to G28 or G30, on each axis, to be at it:
    #: a little over the jitter of an actual position (positions_repository
    #: reports the actual one when the INI asks)
    AT_POSITION_TOLERANCE = 0.005

    def _keep_move_targets(self):
        self._move_targets = {
            "G28": self._predefined.g28_position() if self._predefined.g28_set else None,
            "G30": self._predefined.g30_position() if self._predefined.g30_set else None,
        }
        self.droChanged.emit()

    def _at(self, name):
        target = self._move_targets.get(name)
        if target is None:
            return False
        x, z = target
        return (abs(float(self.currentXMachineValue) - x) <= self.AT_POSITION_TOLERANCE
                and abs(float(self.currentZMachineValue) - z) <= self.AT_POSITION_TOLERANCE)

    @pyqtProperty(bool, notify=droChanged)
    def atG28(self):
        """The machine is at G28 (machine coordinates): moving there would
        do nothing - its Move to button is off."""
        return self._at("G28")

    @pyqtProperty(bool, notify=droChanged)
    def atG30(self):
        return self._at("G30")

    @pyqtSlot()
    def moveToG28(self):
        """Moves to the G28 position: G28 (the Machine Limits view's
        SafetyButton, held for its time)."""
        self._move_to("G28")

    @pyqtSlot()
    def moveToG30(self):
        self._move_to("G30")

    def _move_to(self, name):
        if self._is_feeding:
            self.actionRejected.emit(f"Moving to {name} not allowed when power feeding")
            return
        ready, why = command_repository().can_issue_mdi()
        if not ready:
            self.actionRejected.emit(why)
            return
        if issue_mdi(name):
            self.noticeShown.emit(f"Moving to {name}")
        else:
            self.actionRejected.emit(f"Could not move to {name}")

    def _teach_position(self, command, name):
        if self._is_feeding:
            self.actionRejected.emit(f"Setting {name} not allowed when power feeding")
            return
        ready, why = command_repository().can_issue_mdi()
        if not ready:
            self.actionRejected.emit(why)
            return
        if issue_mdi(command):
            self.noticeShown.emit(f"{name} set to the machine position")

    # ── the current loaded tool: whether its offsets are set ──────────────

    @pyqtProperty(bool, notify=toolStateChanged)
    def xToolSet(self):
        """The current loaded tool has its X offset: its X coordinate means
        something - else none is shown, and its X tool limits are off."""
        return self._tool_set[Axis.X]

    @pyqtProperty(bool, notify=toolStateChanged)
    def zToolSet(self):
        return self._tool_set[Axis.Z]

    def _limit_available(self, kind: LimitKind) -> bool:
        """A tool limit only with the tool's offset on its axis; the machine's
        always."""
        return self._tool_set[kind.axis] if kind.is_tool_limit else True

    def _on_tool_state(self, *_args):
        self._tool_outline_key = None
        self.toolDrawingChanged.emit()
        holder = self._tool_library.current_holder
        has_tool = holder is not None and holder.has_tool
        state = {Axis.X: has_tool and holder.x_touched, Axis.Z: has_tool and holder.z_touched}
        if state == self._tool_set:
            return
        self._tool_set = state
        for axis, is_set in state.items():
            if is_set:
                continue
            # nothing relative to a coordinate there is none of
            if axis is Axis.X:
                self.isXAbs, self.lastXAbsValue = True, 0
            else:
                self.isZAbs, self.lastZAbsValue = True, 0
            # and no tool limit left on, kept to an offset the tool has not
            for kind in TOOL_LIMITS[axis]:
                if self.limits[kind].on:
                    self._turn_off_tool_limit(kind)
        self.toolStateChanged.emit()
        self.limitsChanged.emit()
        self.updateDro()

    def _turn_off_tool_limit(self, kind: LimitKind) -> None:
        self.limits[kind].status = LimitStatus.DISABLED
        self.limitsHandler.setToolLimitActive(kind, False)

    # ── the machine limits, as drawn on the back of the limits panel ──────

    @pyqtProperty("QVariant", notify=limitsChanged)
    def machineLimitsMap(self):
        """What the machine limits' drawing shows, machine coordinates (G53,
        X a radius): ``travel`` {xMin, xMax, zMin, zMax} - the INI's axis
        limits -, ``home`` {x, z} - where homing leaves the axes, the INI's
        HOME -, ``tailstock`` its limit's Z (null with none) and whether it
        is on, ``chuck`` the chuck limit's Z - its card's, 0 until it is set
        (``chuckSet``) -, and
        ``positions`` [{name, x, z, set}] - M6 (the tool change position), G28, G30."""
        from teachinlathe.core.ini_repository import ini_repository
        travel = self.limitsHandler.getDefaultMachineLimits()
        tailstock = self.limits[LimitKind.TAILSTOCK]
        chuck = self._chuck_limit
        tc_x, tc_z, _custom = self._predefined.tool_change_position()
        positions = [{"name": "M6", "x": tc_x, "z": tc_z, "set": self._predefined.tool_change_set}]
        for name, (x, z), is_set in (("G28", self._predefined.g28_position(), self._predefined.g28_set),
                                     ("G30", self._predefined.g30_position(), self._predefined.g30_set)):
            positions.append({"name": name, "x": x, "z": z, "set": is_set})
        return {
            "travel": {"xMin": travel.x_min_limit, "xMax": travel.x_max_limit,
                       "zMin": travel.z_min_limit, "zMax": travel.z_max_limit},
            "home": {"x": ini_repository().axis_home("x"), "z": ini_repository().axis_home("z")},
            "tailstock": tailstock.value,
            "tailstockOn": tailstock.on,
            "chuck": chuck if chuck is not None else 0.0,
            "chuckSet": chuck is not None,
            "positions": [p for p in positions if p["x"] is not None and p["z"] is not None],
        }

    # ── the work offset (G54...) the tool coordinates are in ──────────────

    @pyqtProperty(str, notify=workOffsetChanged)
    def workOffsetName(self):
        """The work offset in use: "G54" ... - "G59.3" past the ones offered."""
        from teachinlathe.machine.model.work_offsets import work_offset_name
        return work_offset_name(self._current_g5x_index())

    @pyqtProperty("QStringList", constant=True)
    def workOffsets(self):
        return list(self.WORK_OFFSETS)

    @pyqtProperty(bool, notify=workOffsetChanged)
    def workOffsetSelectable(self):
        """Whether another can be chosen: not while feeding - no MDI then."""
        return not self._is_feeding

    @pyqtSlot(str)
    def selectWorkOffset(self, name):
        """Put work offset ``name`` ("G55"...) in use, by MDI; the operator is
        told once it is (noticeShown)."""
        if name not in self.WORK_OFFSETS or name == self.workOffsetName:
            return
        if self._is_feeding:
            self.actionRejected.emit("Changing the work coordinate system not allowed when power feeding")
            return
        ready, why = command_repository().can_issue_mdi()
        if not ready:
            self.actionRejected.emit(why)
            return
        self._work_offset_asked = name
        if not issue_mdi(name):
            self._work_offset_asked = None
            self.actionRejected.emit(f"Could not change the work coordinate system to {name}")

    def _on_work_offset(self, *_args):
        self.workOffsetChanged.emit()
        if self._work_offset_asked is not None and self.workOffsetName == self._work_offset_asked:
            self._work_offset_asked = None
            self.noticeShown.emit(f"Work Coordinate System changed to {self.workOffsetName}")

    def _current_g5x_index(self):
        try:
            return int(self.status.stat.g5x_index)
        except Exception:
            pass
        try:
            return int(self.status.g5x_index.value)
        except Exception:
            return 1

    def updateDro(self):
        factor = 2.0 if self.isDiameterMode else 1.0
        if self.isXAbs:
            self._x_primary_value = self._fmt % (factor * self.currentXAbsValue)
            self._x_secondary_visible = False
        else:
            self._x_primary_value = self._fmt % (factor * (self.currentXAbsValue - self.lastXAbsValue))
            self._x_secondary_value = self._fmt % (factor * self.currentXAbsValue)
            self._x_secondary_visible = True

        if self.isZAbs:
            self._z_primary_value = self._fmt % self.currentZAbsValue
            self._z_secondary_visible = False
        else:
            self._z_primary_value = self._fmt % (self.currentZAbsValue - self.lastZAbsValue)
            self._z_secondary_value = self._fmt % self.currentZAbsValue
            self._z_secondary_visible = True
        self.droChanged.emit()

    def onMachineLimitsChanged(self, machine_limits):
        self.currentMachineLimits = machine_limits
        self.onAbsPositionUpdated()

    #: Each limit pin, once: the axis it is on, which side of the axis it
    #: bounds (+1 the upper, -1 the lower), the computed limit it takes
    #: (MachineLimits' field) and the limits that set it.
    LIMIT_PINS = (
        (TeachInLatheComponent.PinAxisLimitXMin, Axis.X, -1, "x_min_limit", (LimitKind.X_MINUS,)),
        (TeachInLatheComponent.PinAxisLimitXMax, Axis.X, +1, "x_max_limit", (LimitKind.X_PLUS,)),
        (TeachInLatheComponent.PinAxisLimitZMin, Axis.Z, -1, "z_min_limit", (LimitKind.Z_MINUS,)),
        (TeachInLatheComponent.PinAxisLimitZMax, Axis.Z, +1, "z_max_limit",
         (LimitKind.Z_PLUS, LimitKind.TAILSTOCK)),
    )
    #: How near a limit the axis counts as on it (REACHED).
    LIMIT_REACHED_TOLERANCE = 0.005

    def _is_chuck_reached(self, z: float) -> bool:
        """Whether Z is on the workholding's limit (the chuck's) while it is
        the Z- limit in use - not a tool limit past it."""
        chuck = self._chuck_limit
        if chuck is None:
            return False
        in_use = abs(self.currentMachineLimits.z_min_limit - chuck) < 1e-9
        return in_use and z - chuck < self.LIMIT_REACHED_TOLERANCE

    def onAbsPositionUpdated(self, pos=None):
        """Put the computed limits on the machine, each pin from here alone.

        A limit is written to its pin only while the axis is inside it, or
        when it moves away from the axis (a limit given up, or widened). One
        written with the axis already past it - by as little as a taught
        value's rounding - puts LinuxCNC on a soft limit: an error, and the
        handwheels stop, both ways (control.c skips axis_handle_jogwheels).
        So a limit the axis is past stays pending, the pin keeping what it
        had, until the axis comes back inside it.
        """
        if self.currentMachineLimits is None:
            return
        statuses = {kind: limit.status for kind, limit in self.limits.items()}
        position = {Axis.X: self.positions.getXPosition().machinePosition,
                    Axis.Z: self.positions.getZPosition().machinePosition}

        for pin_name, axis, side, field, kinds in self.LIMIT_PINS:
            limit = getattr(self.currentMachineLimits, field)
            pin = self.latheComponent.comp.getPin(pin_name)
            at = position[axis]
            inside = (at <= limit) if side > 0 else (at >= limit)
            widened = (limit >= pin.value) if side > 0 else (limit <= pin.value)
            if inside or widened:
                if pin.value != limit:
                    pin.value = limit
                reached = abs(at - limit) < self.LIMIT_REACHED_TOLERANCE
                in_use = LimitStatus.REACHED if reached else LimitStatus.ENABLED
            else:
                in_use = LimitStatus.PENDING
            for kind in kinds:
                if self.limits[kind].on:
                    self.limits[kind].status = in_use

        chuck_reached = self._is_chuck_reached(position[Axis.Z])
        chuck_changed = chuck_reached != self._chuck_reached
        self._chuck_reached = chuck_reached

        # every position update comes here: the screen is told only of a change
        changed = any(limit.status is not statuses[kind] for kind, limit in self.limits.items())
        if chuck_changed or changed or self.previousMachineLimits is not self.currentMachineLimits:
            self.previousMachineLimits = self.currentMachineLimits
            self.limitsChanged.emit()
