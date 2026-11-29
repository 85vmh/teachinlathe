from __future__ import annotations

from PyQt6.QtCore import QObject, pyqtProperty, pyqtSignal

from teachinlathe.core.lathe_hal_component import TeachInLatheComponent
from teachinlathe.core.tool_library_repository import tool_library_repository
from teachinlathe.ui.tabs.tool_library.tool_library_models import view_of


class ProgramsToolChangeViewModel(QObject):
    """What the tool change dialog shows: the tool asked for (iocontrol's
    tool-change / tool-prep-number). The change is confirmed in HAL
    (program_state, on Cycle Start), not by the app."""

    stateChanged = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._requested = False
        self._tool_no = 0
        self._tool_view = None
        self._component = TeachInLatheComponent()
        self._tool_library = tool_library_repository()
        self._tool_library.toolsChanged.connect(self._on_tools_changed)
        self._bind_hal()
        self._read_initial_hal_state()
        self._refresh_tool_view()

    @pyqtProperty(bool, notify=stateChanged)
    def requested(self):
        return self._requested

    @pyqtProperty(int, notify=stateChanged)
    def toolNo(self):
        return self._tool_no

    @pyqtProperty(str, notify=stateChanged)
    def toolNoText(self):
        return f"T{self._tool_no}" if self._tool_no > 0 else "T?"

    # The tool mounted in the holder asked for, as the Manual Turning list
    # names it (ToolTitles.listTitle): its view, None for an empty holder.
    @pyqtProperty(QObject, notify=stateChanged)
    def toolView(self):
        return self._tool_view

    @pyqtProperty(str, notify=stateChanged)
    def toolComment(self):
        tool = self._tool_library.tool_in(self._tool_no)
        return tool.comment if tool is not None else ""

    def _refresh_tool_view(self):
        old = self._tool_view
        self._tool_view = view_of(self._tool_library.tool_in(self._tool_no), self)
        if old is not None:
            old.deleteLater()

    def _on_tools_changed(self):
        self._refresh_tool_view()
        self.stateChanged.emit()

    def _bind_hal(self):
        comp = self._component.comp
        comp.addListener(TeachInLatheComponent.PinToolChangeRequest, self._on_requested_changed)
        comp.addListener(TeachInLatheComponent.PinToolChangeToolNo, self._on_tool_no_changed)

    def _read_initial_hal_state(self):
        comp = self._component.comp
        self._requested = bool(comp.getPin(TeachInLatheComponent.PinToolChangeRequest).value)
        self._tool_no = int(comp.getPin(TeachInLatheComponent.PinToolChangeToolNo).value or 0)

    def _on_requested_changed(self, value):
        self._requested = bool(value)
        self.stateChanged.emit()

    def _on_tool_no_changed(self, value):
        self._tool_no = int(value or 0)
        self._refresh_tool_view()
        self.stateChanged.emit()
