"""Application logging.

Modules ask for their logger the plain way::

    import logging
    log = logging.getLogger(__name__)

and ``main()`` attaches the handlers to the ``teachinlathe`` logger that all of
those sit under: the console's first (:func:`configure_console`), and the log
file's once the INI has said where it goes (:func:`log_to_file`, in
``[TeachInLathe] LOGS``).

Two things here are not decoration:

* **The level is set on the package logger, not left to root.** Root defaults
  to WARNING, and a logger with no level of its own inherits it, so every
  ``log.info`` would be dropped before any handler saw it.
* **Propagation is left on**, so records still reach root and the Events
  list's handler there (``events.logic.events_use_case.EventsLogHandler``,
  WARNING and above).
"""

from __future__ import annotations

import logging
import os
import sys

#: Every logger in the application sits under this one.
ROOT_LOGGER_NAME = "teachinlathe"

#: The log file's name, in [TeachInLathe] LOGS.
LOG_FILE_NAME = "teachinlathe.log"

WARNING_CONSOLE_FORMAT = "[%(name)s][%(levelname)s]  %(message)s"
ERROR_CONSOLE_FORMAT = WARNING_CONSOLE_FORMAT + " (%(filename)s:%(lineno)d)"
FILE_FORMAT = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"

#: ANSI colours per level, used only when stderr is a terminal.
LEVEL_COLOURS = {
    logging.DEBUG: "\033[36m",      # cyan
    logging.INFO: "\033[32m",       # green
    logging.WARNING: "\033[33m",    # yellow
    logging.ERROR: "\033[31m",      # red
    logging.CRITICAL: "\033[1;31m",  # bold red
}
RESET = "\033[0m"


class ColouredFormatter(logging.Formatter):
    """Console formatter that tints the level name."""

    def format(self, record: logging.LogRecord) -> str:
        colour = LEVEL_COLOURS.get(record.levelno, "")
        original = record.levelname
        if colour:
            record.levelname = "{}{}{}".format(colour, original, RESET)
        try:
            return super().format(record)
        finally:
            record.levelname = original


class ConsoleFormatter(logging.Formatter):
    """Keep routine console output short and reserve source locations for errors."""

    def __init__(self, use_colours: bool):
        # The selected formatter is per-record so concurrent logging calls do
        # not mutate a shared Formatter's format string.
        super().__init__()
        self._use_colours = use_colours

    def format(self, record: logging.LogRecord) -> str:
        if record.levelno <= logging.INFO:
            message = logging.Formatter("%(message)s").format(record)
            colour = LEVEL_COLOURS.get(record.levelno, LEVEL_COLOURS[logging.INFO])
            return "{}{}{}".format(colour, message, RESET) if self._use_colours else message

        fmt = ERROR_CONSOLE_FORMAT if record.levelno >= logging.ERROR else WARNING_CONSOLE_FORMAT
        formatter = ColouredFormatter(fmt) if self._use_colours else logging.Formatter(fmt)
        return formatter.format(record)


def configure_console(level: str = "INFO") -> logging.Logger:
    """The console handler: all that logs before the INI says where the log
    file goes, and all a helper process logs (the planning worker, whose
    stderr is the application's - the application's log file is left alone).
    Safe to call again: the handler is added once, a second call only sets
    the level."""
    log = logging.getLogger(ROOT_LOGGER_NAME)
    log.setLevel(_level_from_name(level))
    if getattr(log, "_teachinlathe_configured", False):
        return log
    console = logging.StreamHandler()
    console.setLevel(logging.DEBUG)
    console.setFormatter(ConsoleFormatter(_stderr_is_a_terminal()))
    log.addHandler(console)
    log._teachinlathe_configured = True
    return log


def log_to_file(path: str) -> None:
    """The log file's handler, beside the console's: once only."""
    log = logging.getLogger(ROOT_LOGGER_NAME)
    if any(isinstance(h, logging.FileHandler) for h in log.handlers):
        return
    path = os.path.expanduser(path)
    try:
        # Truncated per run: a log that only covers the
        # session being debugged is the one worth reading.
        handler = logging.FileHandler(path, mode="w")
        handler.setLevel(logging.DEBUG)
        handler.setFormatter(logging.Formatter(FILE_FORMAT))
        log.addHandler(handler)
    except OSError:
        log.warning("could not open log file '%s'; logging to the console only",
                    path, exc_info=True)
        return
    log.debug("logging to %s", path)


def set_level(level: str) -> None:
    """Change the application-wide log level."""
    logging.getLogger(ROOT_LOGGER_NAME).setLevel(_level_from_name(level))


def _level_from_name(name: str) -> int:
    if isinstance(name, int):
        return name
    resolved = logging.getLevelName(str(name).upper())
    if not isinstance(resolved, int):
        raise ValueError("not a log level: {!r}".format(name))
    return resolved


def _stderr_is_a_terminal() -> bool:
    try:
        return bool(sys.stderr.isatty())
    except (AttributeError, ValueError):
        return False
