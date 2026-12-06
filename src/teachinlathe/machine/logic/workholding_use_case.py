"""The workholdings: which there are, which is current, and what is done to
them - added, removed, edited, taught from where the machine stands.

The current one's Z-minus is the chuck limit the machine is held to:
``chuckLimitChanged`` says what it is whenever it may have changed. Its
oriented stop is put on the HAL component's spindle.orient-on-stop and
spindle.orient-angle pins (attach_hal). While the spindle turns
(spindle.is-on) neither the current workholding nor its oriented stop can be
changed.
"""

from __future__ import annotations

import logging
from typing import Optional

from PyQt6.QtCore import QObject, pyqtSignal

from teachinlathe.core.ini_repository import IniRepository, ini_repository
from teachinlathe.core.lathe_hal_component import TeachInLatheComponent as Pins
from teachinlathe.core.positions_repository import Positions
from teachinlathe.machine.model.workholding import (
    NAME_MAX_LENGTH, SPINDLE_NOSE_ID, Workholding, Workholdings, spindle_nose, with_spindle_nose,
)
from teachinlathe.machine.store.workholdings_file import FILE_NAME, WorkholdingsFile

log = logging.getLogger(__name__)

#: A full turn, degrees: stop angles are kept within one.
FULL_TURN = 360.0


class WorkholdingUseCase(QObject):
    changed = pyqtSignal()
    spindleRunningChanged = pyqtSignal(bool)
    #: The current workholding's Z-minus, machine coordinates.
    chuckLimitChanged = pyqtSignal(float)

    def __init__(self, ini: Optional[IniRepository] = None, store: Optional[WorkholdingsFile] = None,
                 positions: Optional[Positions] = None, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._ini = ini_repository() if ini is None else ini
        self._store = store or WorkholdingsFile(self._ini.internal_config_file(FILE_NAME))
        self._positions = positions
        # the HAL component's pins, once attached (attach_hal)
        self._comp = None
        self._spindle_running = False
        self._data = self._load()

    # ── the machine ─────────────────────────────────────────────────────

    def attach_hal(self, hal: Pins) -> None:
        """Drive the oriented stop pins of *hal*, follow whether the spindle
        turns and read its angle for teaching."""
        self._comp = hal.comp
        self._comp.addListener(Pins.PinSpindleIsOn, self._on_spindle_running)
        self._on_spindle_running(self._comp.getPin(Pins.PinSpindleIsOn).value)
        self._write_pins()

    @property
    def spindle_running(self) -> bool:
        return self._spindle_running

    def _on_spindle_running(self, value) -> None:
        running = bool(value)
        if running != self._spindle_running:
            self._spindle_running = running
            self.spindleRunningChanged.emit(running)

    def _write_pins(self) -> None:
        if self._comp is None:
            return
        current = self._data.current
        self._comp.getPin(Pins.PinSpindleOrientAngle).value = float(current.stop_angle or 0.0)
        self._comp.getPin(Pins.PinSpindleOrientOnStop).value = current.orients_on_stop

    def _positions_repo(self) -> Positions:
        # Built on first use: the status channel has to exist by then.
        if self._positions is None:
            self._positions = Positions()
        return self._positions

    @property
    def machine_max_rpm(self) -> int:
        return self._ini.spindle_max_rpm

    @property
    def machine_z_minus(self) -> float:
        limits = self._ini.axis_limits("Z")
        return float(limits.min) if limits else 0.0

    def _within_z(self, z: float) -> float:
        """*z* held within the machine's Z travel (G53): a limit outside it
        could never be reached."""
        limits = self._ini.axis_limits("Z")
        if limits is None:
            return z
        return min(max(z, float(limits.min)), float(limits.max))

    # ── what there is ───────────────────────────────────────────────────

    @property
    def workholdings(self) -> Workholdings:
        return self._data

    @property
    def current(self) -> Workholding:
        return self._data.current

    def _load(self) -> Workholdings:
        nose = spindle_nose(self.machine_max_rpm, self.machine_z_minus)
        stored = self._store.load()
        if stored is None:
            log.info("no workholdings stored: the spindle nose only")
            data = with_spindle_nose([], SPINDLE_NOSE_ID, nose)
            self._store.save(data)
            return data
        items, current_id = stored
        return with_spindle_nose(items, current_id, nose)

    def _set(self, data: Workholdings) -> None:
        if data == self._data:
            return
        limit_before = self._data.current.z_minus
        self._data = data
        self._store.save(data)
        self._write_pins()
        self.changed.emit()
        if data.current.z_minus != limit_before:
            self.chuckLimitChanged.emit(data.current.z_minus)

    def _change(self, workholding_id: int, **fields) -> None:
        if self._data.find(workholding_id) is None:
            log.warning("no workholding #%d", workholding_id)
            return
        self._set(self._data.changed(workholding_id, **fields))

    # ── what is done to them ────────────────────────────────────────────

    def add(self) -> int:
        new_id = self._data.next_id()
        self._set(self._data.added(Workholding(new_id, f"Workholding {new_id}",
                                               self.machine_max_rpm, self.machine_z_minus)))
        log.info("workholding #%d added", new_id)
        return new_id

    def remove(self, workholding_id: int) -> None:
        """Remove it - not the spindle nose, nor the current one: another is
        chosen first."""
        if workholding_id == SPINDLE_NOSE_ID:
            log.warning("the spindle nose cannot be removed")
            return
        if workholding_id == self._data.current_id:
            log.warning("the current workholding cannot be removed: choose another first")
            return
        self._set(self._data.removed(workholding_id))
        log.info("workholding #%d removed", workholding_id)

    def select(self, workholding_id: int) -> None:
        if self._spindle_running:
            log.warning("the workholding cannot be changed while the spindle turns")
            return
        if self._data.find(workholding_id) is None:
            log.warning("no workholding #%d", workholding_id)
            return
        self._set(self._data.selected(workholding_id))
        log.info("current workholding: %s", self._data.current.name)

    def rename(self, workholding_id: int, name: str) -> None:
        name = name.strip()[:NAME_MAX_LENGTH]
        if name:
            self._change(workholding_id, name=name)

    def set_max_rpm(self, workholding_id: int, rpm: int) -> None:
        """Its Max RPM - positive, and no more than the machine's."""
        if rpm > 0:
            self._change(workholding_id, max_rpm=min(int(rpm), self.machine_max_rpm))

    def set_z_minus(self, workholding_id: int, z: float) -> None:
        """Its Z-minus, machine coordinates, within the machine's Z travel."""
        self._change(workholding_id, z_minus=self._within_z(float(z)))

    def set_orient_on_stop(self, workholding_id: int, on: bool) -> None:
        """Whether it stops the spindle oriented - only with a stop angle, and
        not while the spindle turns."""
        workholding = self._data.find(workholding_id)
        if workholding is None:
            log.warning("no workholding #%d", workholding_id)
            return
        if self._spindle_running:
            log.warning("the oriented stop cannot be changed while the spindle turns")
            return
        if on and workholding.stop_angle is None:
            log.warning("workholding #%d has no stop angle to orient to", workholding_id)
            return
        self._set(self._data.changed(workholding_id, orient_on_stop=on))
        log.info("%s: oriented stop %s", workholding.name, "on" if on else "off")

    def teach_z_minus(self, workholding_id: int) -> None:
        """Its Z-minus from where Z stands, in machine coordinates."""
        self.set_z_minus(workholding_id, self._positions_repo().teachInZ(machineCoordinate=True))

    def teach_stop_angle(self, workholding_id: int) -> None:
        """Its stop angle from where the spindle stands."""
        if self._comp is None:
            log.warning("no spindle angle to teach: the HAL component is not attached")
            return
        angle = float(self._comp.getPin(Pins.PinSpindleOrientation).value) % FULL_TURN
        self._change(workholding_id, stop_angle=angle)


_INSTANCE: Optional[WorkholdingUseCase] = None


def workholding_use_case() -> WorkholdingUseCase:
    """The shared WorkholdingUseCase, over the workholdings file in [TeachInLathe] INTERNAL_CONFIGS."""
    global _INSTANCE
    if _INSTANCE is None:
        _INSTANCE = WorkholdingUseCase()
    return _INSTANCE


def current_max_rpm() -> int:
    """The most the spindle may turn at with the current workholding."""
    return workholding_use_case().current.max_rpm
