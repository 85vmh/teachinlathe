"""QML's OptionalStop (``OptionalStop.ONCE``, ...), registered by AppWindow:
what the Optional Stop (M1) button shows."""

from PyQt6.QtCore import QObject, pyqtEnum

from teachinlathe.programs.model.optional_stop import OptionalStop


class OptionalStopType(QObject):
    Mode = pyqtEnum(OptionalStop)
