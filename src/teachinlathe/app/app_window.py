"""The application window: one QML scene, and what it is built from.

A single QQuickView loads AppRoot.qml, every screen is an item in that one
scene, and the backplot renders into the scene graph through
LatheBackplotItem. What this file does is compose: build the view models QML
binds to, publish them, load the scene and connect the tabs to each other.
The machine itself is behind the view models, in each feature's use case.
"""

import logging
import os

from PyQt6.QtCore import QObject, Qt, QUrl
from PyQt6.QtGui import QColor
from PyQt6.QtQml import qmlRegisterSingletonInstance, qmlRegisterUncreatableType
from PyQt6.QtQuick import QQuickView

from teachinlathe.app.application import Application
from teachinlathe.app.app_state import AppState
from teachinlathe.app.app_identity import APPLICATION_DISPLAY_NAME
from teachinlathe.app.touch_feedback import TouchFeedback
from teachinlathe.app.app_shell_qml import AppShellBridge
from teachinlathe.app.events_view_model import EventsViewModel
from teachinlathe.ui.tabs.programs.backplot import register_qml_types as register_backplot_type
from teachinlathe.ui.tabs.conversational.ConversationalViewModel import ConversationalViewModel
from teachinlathe.machine.logic.workholding_use_case import current_max_rpm
from teachinlathe.ui.tabs.machine_settings.WorkholdingViewModel import WorkholdingViewModel
from teachinlathe.ui.tabs.machine_settings.MachineViewModel import MachineViewModel
from teachinlathe.ui.tabs.manual_turning.ManualTabViewModel import ManualTabViewModel
from teachinlathe.ui.common.touchable_input.numpad_dialog_viewmodel import NumpadDialogViewModel
from teachinlathe.app import APP_QML_IMPORT_DIR
from teachinlathe.ui import QML_IMPORT_DIR
from teachinlathe.ui.tabs.programs.ProgramsViewModel import ProgramsViewModel
from teachinlathe.ui.tabs.tool_library.ToolsTabViewModel import ToolsTabViewModel

LOG = logging.getLogger(__name__)

QML_DIR = os.path.dirname(os.path.abspath(__file__))

#: The QML module the view models are singletons of.
QML_MODULE = "TeachInLathe"


class AppWindow(QObject):
    """Owns the QML scene and everything behind it."""

    def __init__(self, application: Application, parent=None):
        super().__init__(parent)
        self.application = application

        self.appRoot = None

        self.appState = AppState(self)
        self.latheComponent = application.hal

        # The view exists first: the view models register themselves on its
        # engine's root context as they are built.
        self._createView()
        self._buildViewModels()
        self._wireDiagnostics()
        self._registerSingletons()
        self._loadScene()
        self._connectScreens()

        workholding = self.application.workholding.current
        LOG.info("current workholding: %s", workholding.name)
        self.onChuckLimitChanged(workholding.z_minus)

    # ── construction ────────────────────────────────────────────────────────

    def _buildViewModels(self):
        """Everything QML binds to, built before the scene is loaded."""
        # First: the tabs are handed it, for full screen, toasts and tab switches.
        self.appShellBridge = AppShellBridge(self.appState, parent=self)
        self.eventsViewModel = EventsViewModel(self.appShellBridge, self.appState.navigationStore,
                                               self.application.events, self)

        self.manualTabViewModel = ManualTabViewModel(self)
        self.toolsTabViewModel = ToolsTabViewModel(self.appShellBridge, self)
        # The numpad the Manual and Tool Library screens open: it remembers
        # the last value entered for each setting.
        self.numpadDialogViewModel = NumpadDialogViewModel(self, rpm_cap=current_max_rpm)

        self.machineViewModel = MachineViewModel(self)
        self.workholdingViewModel = WorkholdingViewModel(self.application.workholding, self)
        self.application.workholding.chuckLimitChanged.connect(self.onChuckLimitChanged)

        self.programsViewModel = ProgramsViewModel(self.appShellBridge, self.appState.navigationStore, self)
        self.conversationalViewModel = ConversationalViewModel(self.appShellBridge, self)

        # The two tabs hand programs to each other.
        self.conversationalViewModel.gcodeGenerated.connect(self.showGeneratedProgram)
        self.programsViewModel.editConversationalProgramRequested.connect(
            self.editConversationalProgramFromJson)

        for tab_id, controller in (
            ("manual", self.manualTabViewModel),
            ("tools", self.toolsTabViewModel),
            ("conversational", self.conversationalViewModel),
            ("programs", self.programsViewModel),
        ):
            self.appShellBridge.addFeatureController(tab_id, controller)

    def _wireDiagnostics(self):
        """The diagnostics (the Application's service) and what they watch
        here: the Performance panel's view model and its chart type, the
        machine's backplot, and - in the "detailed" mode - the window's
        frames."""
        from teachinlathe.core.ini_repository import ini_repository
        from teachinlathe.core.settings_repository import settings_repository
        from teachinlathe.diagnostics.logic.quick_frames import QuickFrameTimer
        from teachinlathe.diagnostics.model.modes import ProfilingMode
        from teachinlathe.programs.model.backplot_lifecycle import (DIAGNOSTICS_NAME, GAUGE_UNITS,
                                                                    TRAIL_LIMIT_STATE)
        from teachinlathe.ui.tabs.machine_settings.DiagnosticsViewModel import DiagnosticsViewModel
        from teachinlathe.ui.tabs.machine_settings.diagnostics_chart import register_qml_types
        from teachinlathe.ui.tabs.programs.backplot.plot_source import trail as backplot_trail

        diagnostics = self.application.diagnostics
        self.diagnosticsViewModel = DiagnosticsViewModel(
            diagnostics, settings_repository(),
            ini_repository().diagnostics_dir, self)
        register_qml_types()

        # what the diagnostics read of the machine's backplot, as each bucket closes
        backplot = self.programsViewModel.backplot_lifecycle
        diagnostics.add_gauges(DIAGNOSTICS_NAME, backplot.gauges, GAUGE_UNITS)
        diagnostics.add_state(DIAGNOSTICS_NAME, backplot.state)
        diagnostics.add_state(TRAIL_LIMIT_STATE, lambda: {
            "logger_capacity_points": backplot_trail.LOGGER_CAPACITY_POINTS,
            "flush_drops_points": backplot_trail.LOGGER_FLUSH_POINTS,
            "logger_interval_s": backplot_trail.LOGGER_INTERVAL_S,
            "configurable": False})

        # the window's whole Qt Quick frame, timed - connected in "detailed" only
        self._quickFrames = QuickFrameTimer(self.view, parent=self)
        self._quickFrames.set_enabled(diagnostics.mode is ProfilingMode.DETAILED)
        diagnostics.modeChanged.connect(
            lambda mode: self._quickFrames.set_enabled(mode == ProfilingMode.DETAILED.value))

    def _createView(self):
        register_backplot_type()

        self.view = QQuickView()
        self.view.setTitle(APPLICATION_DISPLAY_NAME)
        self.view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
        self.view.setColor(QColor("#efefef"))
        self.view.setFlag(Qt.WindowType.FramelessWindowHint)
        self.touchFeedback = TouchFeedback(self.view, parent=self)

        # Every QML directory is a module named after its path from one of
        # these - `import theme`, `import tabs.conversational`,
        # `import app_shell_qml` - whatever directory the importing file is in.
        self.view.engine().addImportPath(QML_IMPORT_DIR)
        self.view.engine().addImportPath(APP_QML_IMPORT_DIR)

    def _registerSingletons(self):
        """What the screens bind to, as singletons of the TeachInLathe module:
        `import TeachInLathe`, then `ProgramsViewModel.running`, say."""
        for name, instance in (
            ("TouchFeedback", self.touchFeedback),
            ("NavigationStore", self.appState.navigationStore),
            ("AppShellBridge", self.appShellBridge),
            ("EventsViewModel", self.eventsViewModel),
            ("ManualTabViewModel", self.manualTabViewModel),
            ("ToolsTabViewModel", self.toolsTabViewModel),
            ("ConversationalViewModel", self.conversationalViewModel),
            ("ProgramsViewModel", self.programsViewModel),
            ("MachineViewModel", self.machineViewModel),
            ("WorkholdingViewModel", self.workholdingViewModel),
            ("DiagnosticsViewModel", self.diagnosticsViewModel),
            # Used by more than one tab: the numpad the Manual and Tool Library
            # screens open, and the machine's position for the Teach buttons.
            ("NumpadDialogViewModel", self.numpadDialogViewModel),
            ("PositionsBridge", self.conversationalViewModel.positionsBridge),
        ):
            qmlRegisterSingletonInstance(QML_MODULE, 1, 0, name, instance)
        # Types only for their enums (ToolCard.Moved, PauseToInspect.G30, ...): the editors make ToolCards.
        from teachinlathe.ui.tabs.conversational.OperationEditorViewModel import (
            PauseToInspect, ThreadCut, ThreadPickUp, ToolCard)
        qmlRegisterUncreatableType(ToolCard, QML_MODULE, 1, 0, "an operation's editor makes it", "ToolCard")
        from teachinlathe.ui.tabs.tool_library.card_kind import CardKind
        qmlRegisterUncreatableType(CardKind, QML_MODULE, 1, 0, "a tool view's card is one", "CardKind")
        from teachinlathe.ui.tabs.manual_turning.TeachInLatheDroViewModel import LimitKindType, LimitStatusType
        qmlRegisterUncreatableType(LimitStatusType, QML_MODULE, 1, 0, "a limit's status is one",
                                   "LimitStatus")
        qmlRegisterUncreatableType(LimitKindType, QML_MODULE, 1, 0, "a limit is one", "LimitKind")
        qmlRegisterUncreatableType(PauseToInspect, QML_MODULE, 1, 0, "M1Parameters.qml uses its enum",
                                   "PauseToInspect")
        qmlRegisterUncreatableType(ThreadCut, QML_MODULE, 1, 0, "the G33 Threading editor uses its enums",
                                   "ThreadCut")
        qmlRegisterUncreatableType(ThreadPickUp, QML_MODULE, 1, 0, "the Thread Repair editor uses its enums",
                                   "ThreadPickUp")
        from teachinlathe.ui.tabs.programs.optional_stop_type import OptionalStopType
        qmlRegisterUncreatableType(OptionalStopType, QML_MODULE, 1, 0, "the Optional Stop button uses its enum",
                                   "OptionalStop")

    def _loadScene(self):
        self.view.setSource(QUrl.fromLocalFile(os.path.join(QML_DIR, "AppRoot.qml")))
        for error in self.view.errors():
            LOG.error("QML error: %s", error.toString())

        self.appRoot = self.view.rootObject()
        if self.appRoot is None:
            raise RuntimeError("AppRoot.qml failed to load")

    def _connectScreens(self):
        # QML follows navigationStore; this is what else has to follow it.
        self.appState.navigationStore.currentTabChanged.connect(self.onMainTabChanged)
        self.onMainTabChanged()

    # ── window ──────────────────────────────────────────────────────────────

    def showMaximized(self):
        self.view.showMaximized()

    def showFullScreen(self):
        self.view.showFullScreen()

    def close(self):
        self.view.close()

    def onChuckLimitChanged(self, z_minus_limit):
        self.manualTabViewModel.dro.setChuckLimit(float(z_minus_limit))

    def onMainTabChanged(self):
        """The active tab changed - QML follows navigationStore, this is what
        has to happen on the machine side when it does."""
        tab_id = self.appState.navigationStore.currentTab or "manual"
        self.manualTabViewModel.dro.limitsHandler.setChuckLimitsActive(tab_id != "settings")
        LOG.debug("switched to %s", tab_id)

    def showGeneratedProgram(self, ngc_path: str):
        if not ngc_path:
            return
        try:
            self.appState.activateTab("programs")
            self.programsViewModel.showFileInGeneratedPrograms(ngc_path)
        except Exception as e:
            LOG.error("showGeneratedProgram failed: %s", e)

    def editConversationalProgramFromJson(self, json_path: str):
        if not json_path or not os.path.isfile(json_path):
            return
        try:
            # Opened while the tab is still out of sight, so it is there when
            # the tab comes up rather than sliding in after it.
            self.conversationalViewModel.openProgramFile(os.path.abspath(json_path))
            self.appState.activateTab("conversational")
        except Exception as e:
            LOG.error("editConversationalProgramFromJson failed: %s", e)
