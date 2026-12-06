"""Starting TeachInLathe: the arguments, the Qt application, the window.
``teachinlathe.main`` calls it; the environment it needs is set by the
package's __init__, before anything here is imported."""

import argparse
import faulthandler
import logging
import os
import signal
import sys

from PyQt6.QtCore import QTimer
from PyQt6.QtGui import QGuiApplication, QSurfaceFormat
from PyQt6.QtQuick import QQuickWindow, QSGRendererInterface

from teachinlathe import __doc__ as PACKAGE_DOC, __version__
from teachinlathe.app.app_identity import APPLICATION_DISPLAY_NAME, APPLICATION_ID
from teachinlathe.app.logging_setup import LOG_FILE_NAME, configure_console, log_to_file

log = logging.getLogger(__name__)

#: Where a crash (a segfault in Qt, an abort) writes every thread's Python
#: stack, in [TeachInLathe] LOGS: LinuxCNC's terminal shows only
#: "Segmentation fault".
CRASH_FILE_NAME = "teachinlathe_crash.log"
_crash_file = None


def _report_crashes(path):
    global _crash_file
    try:
        _crash_file = open(path, "a", buffering=1)
        faulthandler.enable(file=_crash_file, all_threads=True)
    except OSError as exc:
        log.warning("crashes will not be traced to %s: %s", path, exc)


def _log_uncaught(exc_type, exc, tb):
    """An exception nothing caught - out of a slot, a timer, a QML call -
    logged (CRITICAL: the Events list shows it) instead of the app aborted.
    PyQt6 aborts on one only while sys.excepthook is Python's own; aborted,
    the display took LinuxCNC down with it, whatever the machine was doing."""
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc, tb)
        return
    log.critical("uncaught exception, the app keeps running", exc_info=(exc_type, exc, tb))


def install_exception_hook():
    sys.excepthook = _log_uncaught


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        prog='teachinlathe', description=PACKAGE_DOC.splitlines()[0])
    parser.add_argument('--ini', metavar='PATH',
                        help='the LinuxCNC INI file (default: $INI_FILE_NAME)')
    parser.add_argument('--log-level', default='DEBUG',
                        choices=['DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL'],
                        help='how much to log (default: DEBUG)')
    parser.add_argument('--log-file', metavar='PATH',
                        help='where to log (default: teachinlathe.log in the INI\'s [TeachInLathe] LOGS)')
    parser.add_argument('--fullscreen', action='store_true',
                        help='start full screen rather than maximised')
    parser.add_argument('--version', action='version',
                        version='%(prog)s ' + __version__)
    # LinuxCNC appends its own arguments to the DISPLAY line; ignore what we
    # do not recognise rather than refusing to start because of it.
    args, unknown = parser.parse_known_args(argv)
    if unknown:
        log.debug("ignoring unrecognised arguments: %s", " ".join(unknown))
    return args


def main(argv=None):
    args = parse_args(argv)
    # the console now; the log file once the INI has said where it goes
    configure_console(level=args.log_level)
    install_exception_hook()

    if args.ini:
        os.environ['INI_FILE_NAME'] = os.path.abspath(args.ini)
    if not os.environ.get('INI_FILE_NAME'):
        log.error("no INI file: pass --ini or set INI_FILE_NAME")
        return 2
    os.environ.setdefault('CONFIG_DIR', os.path.dirname(os.environ['INI_FILE_NAME']))

    # The folders of [TeachInLathe]: none may be missing from the INI.
    from teachinlathe.app.folders import prepare_folders
    from teachinlathe.core.ini_repository import ini_repository
    ini = ini_repository()
    if prepare_folders(ini) is not None:
        return 1
    log_to_file(args.log_file or os.path.join(ini.logs_dir, LOG_FILE_NAME))
    _report_crashes(os.path.join(ini.logs_dir, CRASH_FILE_NAME))

    log.info("starting %s %s with %s", APPLICATION_DISPLAY_NAME, __version__, os.environ['INI_FILE_NAME'])

    QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.OpenGL)
    app = QGuiApplication(sys.argv if argv is None else [sys.argv[0]])

    # The surface the preview renderer needs - OpenGL 3.3 core, or GLES 3.1
    # where there is no desktop core profile. Asking qt5_graphics for it keeps
    # this in step with the renderer rather than guessing. It has to be set
    # after the application exists, because answering it creates a throwaway
    # GL context, and before any window is created, because that is when the
    # format is read.
    try:
        from qt5_graphics import Lcnc_3dGraphics, preview_surface_format
        QSurfaceFormat.setDefaultFormat(
            preview_surface_format(Lcnc_3dGraphics._desktop_core_available()))
    except Exception as exc:
        log.warning("could not set the preview surface format: %s", exc)
    app.setApplicationName(APPLICATION_DISPLAY_NAME)
    app.setApplicationDisplayName(APPLICATION_DISPLAY_NAME)
    app.setApplicationVersion(__version__)
    app.setDesktopFileName(APPLICATION_ID)

    # Ctrl-C and `kill` should close the window, not tear the process down
    # under a running event loop: shutting down cleanly is what unloads the
    # HAL component, and a component that outlives its process blocks the
    # next start. The timer exists only so the interpreter gets a slice in
    # which to run the handler; Qt would otherwise sit in select().
    stopping = []

    def shutdown(signum, _frame):
        log.info("caught %s, closing", signal.Signals(signum).name)
        stopping.append(signum)
        # quit() does nothing before exec() has been reached, so a signal
        # during start-up would otherwise be swallowed and the window would
        # come up anyway. The flag is checked below.
        app.quit()

    def install_signal_handlers():
        for sig in (signal.SIGINT, signal.SIGTERM):
            signal.signal(sig, shutdown)

    install_signal_handlers()

    wake = QTimer()
    wake.start(200)
    wake.timeout.connect(lambda: None)

    from teachinlathe.app.application import Application

    if stopping:
        log.info("interrupted while starting up")
        return 0

    application = Application()
    # Imported only now: some screen modules reach for the HAL component as
    # they load, and it is the application's to create.
    from teachinlathe.app.app_window import AppWindow
    window = AppWindow(application)

    # Again, on purpose. Creating a HAL component replaces the SIGTERM
    # handler with the one that raises KeyboardInterrupt - LinuxCNC's binding
    # does that so a userspace component dies when told to - and the
    # application creates ours. Left alone, `kill` would tear the process down mid-loop
    # and leave the HAL component registered, blocking the next start.
    install_signal_handlers()

    if args.fullscreen:
        window.showFullScreen()
    else:
        window.showMaximized()

    if stopping:
        log.info("interrupted while starting up")
        return 0

    # The window's HAL component is ready by now; the post-GUI HAL files wire
    # to its pins. Queued so they run once the loop is up and the window is on
    # screen, as Axis and QtVCP do.
    def load_postgui():
        from teachinlathe.app.postgui import run_postgui
        error = run_postgui()
        if error:
            log.error("%s", error)
            app.exit(1)

    QTimer.singleShot(0, load_postgui)

    try:
        status = app.exec()
    except KeyboardInterrupt:
        # Only reachable if the interpreter takes the signal between the
        # handler running and the loop noticing; exiting quietly is the whole
        # point of handling it.
        log.info("interrupted")
        status = 0

    # Leave without unwinding. PyQt6 6.4 crashes tearing down a QQuickView
    # that holds a QQuickFramebufferObject - reproducible with an item that
    # draws nothing - and a crash here would leave the HAL component
    # registered, which blocks the next start. Everything that has to happen
    # on the way out has happened by now: the component unloads when its
    # process ends, and the event loop is over.
    log.info("exiting with status %s", status)
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(status)


if __name__ == '__main__':
    sys.exit(main())
