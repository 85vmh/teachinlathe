"""The workholdings for QML: Machine Settings' list (WorkholdingPane), one row
per workholding, the current one marked, and the current one alone for
Manual Turning's limits card (WorkholdingLimitCard); what the operator does
to them is handed to the use case."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from PyQt6.QtCore import QObject, pyqtProperty, pyqtSignal, pyqtSlot

from teachinlathe.machine.logic.workholding_use_case import WorkholdingUseCase, workholding_use_case
from teachinlathe.machine.model.workholding import NAME_MAX_LENGTH, Workholding
from teachinlathe.ui.common.dataclass_list_model import DataclassListModel

#: A stop angle where there is none.
NO_STOP_ANGLE = "--none--"


def stop_angle_text(w: Workholding) -> str:
    """Its stop angle as shown: whole degrees, or NO_STOP_ANGLE."""
    return NO_STOP_ANGLE if w.stop_angle is None else f"{round(w.stop_angle) % 360}°"


@dataclass(frozen=True)
class WorkholdingRow:
    workholdingId: int
    name: str
    maxRpm: int
    zMinus: float
    stopAngleText: str
    removable: bool
    isCurrent: bool

    @staticmethod
    def of(w: Workholding, current_id: int) -> "WorkholdingRow":
        return WorkholdingRow(w.id, w.name, w.max_rpm, w.z_minus, stop_angle_text(w),
                              w.removable, w.id == current_id)


class WorkholdingViewModel(QObject):
    currentChanged = pyqtSignal()
    spindleRunningChanged = pyqtSignal()

    def __init__(self, use_case: Optional[WorkholdingUseCase] = None,
                 parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._use_case = workholding_use_case() if use_case is None else use_case
        self._model = DataclassListModel(WorkholdingRow, self)
        self._use_case.changed.connect(self._refresh)
        self._use_case.spindleRunningChanged.connect(self.spindleRunningChanged)
        self._refresh()

    def _refresh(self) -> None:
        data = self._use_case.workholdings
        self._model.setRows([WorkholdingRow.of(w, data.current_id) for w in data.items])
        self.currentChanged.emit()

    # ── the list ────────────────────────────────────────────────────────

    @pyqtProperty(QObject, constant=True)
    def model(self):
        return self._model

    @pyqtProperty('QStringList', notify=currentChanged)
    def names(self):
        """Every workholding's name, in the list's order: the dropdown's."""
        return [w.name for w in self._use_case.workholdings.items]

    @pyqtProperty(int, constant=True)
    def machineMaxRpm(self):
        return self._use_case.machine_max_rpm

    @pyqtProperty(int, constant=True)
    def nameMaxLength(self):
        return NAME_MAX_LENGTH

    # ── the current one ─────────────────────────────────────────────────

    @pyqtProperty(int, notify=currentChanged)
    def currentIndex(self):
        return self._use_case.workholdings.current_index

    @pyqtProperty(float, notify=currentChanged)
    def currentZMinus(self):
        return self._use_case.current.z_minus

    @pyqtProperty(int, notify=currentChanged)
    def currentMaxRpm(self):
        return self._use_case.current.max_rpm

    @pyqtProperty(bool, notify=currentChanged)
    def currentHasStopAngle(self):
        return self._use_case.current.stop_angle is not None

    @pyqtProperty(str, notify=currentChanged)
    def currentStopAngleText(self):
        return stop_angle_text(self._use_case.current)

    @pyqtProperty(bool, notify=currentChanged)
    def currentOrientOnStop(self):
        return self._use_case.current.orients_on_stop

    @pyqtProperty(bool, notify=spindleRunningChanged)
    def spindleRunning(self):
        """While it turns, neither the workholding nor its oriented stop can
        be changed."""
        return self._use_case.spindle_running

    # ── what the operator does ──────────────────────────────────────────

    @pyqtSlot(result=int)
    def add(self):
        return self._use_case.add()

    @pyqtSlot(int)
    def remove(self, workholding_id):
        self._use_case.remove(workholding_id)

    @pyqtSlot(int)
    def select(self, workholding_id):
        self._use_case.select(workholding_id)

    @pyqtSlot(int)
    def selectAt(self, index):
        """The one at *index* in the list (``names``) made current."""
        items = self._use_case.workholdings.items
        if 0 <= index < len(items):
            self._use_case.select(items[index].id)

    @pyqtSlot(int, str)
    def rename(self, workholding_id, name):
        self._use_case.rename(workholding_id, name)

    @pyqtSlot(int, int)
    def setMaxRpm(self, workholding_id, rpm):
        self._use_case.set_max_rpm(workholding_id, rpm)

    @pyqtSlot(bool)
    def setCurrentOrientOnStop(self, on):
        self._use_case.set_orient_on_stop(self._use_case.current.id, on)

    @pyqtSlot(int)
    def teachZMinus(self, workholding_id):
        self._use_case.teach_z_minus(workholding_id)

    @pyqtSlot(int)
    def teachStopAngle(self, workholding_id):
        self._use_case.teach_stop_angle(workholding_id)
