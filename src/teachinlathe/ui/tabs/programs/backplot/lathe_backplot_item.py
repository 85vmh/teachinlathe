"""The G-code backplot, as a Qt Quick item rather than a widget.

The preview used to be LinuxCNC's ``Lcnc_3dGraphics`` - a ``QOpenGLWidget`` -
held over a placeholder in the QML scene and moved by hand whenever anything
resized. That was the one thing keeping a QWidget tree in this application.

It is no longer needed. LinuxCNC split the preview renderer out of the widget:
``rs274.glcanon_gl`` draws through shaders against an explicit projection and
model-view, and what ``GlCanonDraw`` still wants from whatever hosts it is
small enough to list - a viewport size, a way to ask for a repaint, and three
no-ops left over from the GTK original. A ``QQuickFramebufferObject`` can
supply all of it, so the renderer draws straight into the scene graph.

``Lcnc_3dGraphics`` is not subclassed here, because subclassing it would drag
in the ``QOpenGLWidget`` it is. Its logic - view handling, preview loading,
the DRO overlay, the many ``get_*`` hooks ``GlCanonDraw`` calls back into - is
grafted onto a plain QObject instead, minus the dozen methods that are purely
the widget's (see ``_WIDGET_ONLY``). Everything else stays upstream's, so this
does not fork the renderer.
"""

import logging
import os
import shutil
import tempfile
import threading
import time

from PyQt6.QtCore import QCoreApplication, QObject, QSize, QTimer, pyqtProperty, pyqtSignal, pyqtSlot
from PyQt6.QtGui import QColor
from PyQt6.QtOpenGL import (QOpenGLFramebufferObject,
                            QOpenGLFramebufferObjectFormat)
from PyQt6.QtQml import qmlRegisterType
from PyQt6.QtQuick import QQuickFramebufferObject

from teachinlathe.core.no_program import NO_PROGRAM
from teachinlathe.diagnostics.model import operations
from teachinlathe.diagnostics.model.spans import timed
from teachinlathe.programs.model import backplot_lifecycle as gauge
from teachinlathe.programs.model.backplot_lifecycle import Cause
from teachinlathe.ui.tabs.programs.backplot import actors, blade_middle, plot_source, tool_source, workpiece
from teachinlathe.ui.tabs.programs.backplot import ortho_view
from teachinlathe.ui.tabs.programs.backplot.excursion_view import ExcursionView
from teachinlathe.ui.tabs.programs.backplot.actors.units import INTERNAL_PER_MM
from teachinlathe.ui.tabs.programs.backplot.touch_gestures import ThreeFingerSwipe
from teachinlathe.ui.tabs.programs.backplot.actors import base as actor_base
from teachinlathe.ui.tabs.programs.backplot.actors import stock as stock_actor
from teachinlathe.ui.tabs.programs.backplot.actors import palette, screen, text

LOG = logging.getLogger(__name__)

#: Whether the plot is mirrored across the centre line - the material left
#: drawn above it. Off when the application starts, then as the operator last
#: left it, for as long as it runs: kept here rather than on the canon, which
#: is rebuilt with the item.
_mirror = True

#: How often the preview looks at the machine, in milliseconds.
#:
#: The tool marker and the live trail only move when this fires, so it is what
#: sets how smooth they look. Each tick costs one linuxcnc status poll (a
#: shared-memory read, negligible); each tick that finds the machine has moved
#: costs a redraw of the preview - about 4 ms of CPU at full screen with a
#: program loaded - and one repaint of the window.
#:
#: 40 ms is 25 updates a second. That was roughly a tenth of one core when
#: this was written; it is nearer a quarter now, because the plot has since
#: grown a grid, a scale, stock, hatching, dashed rapids and an insert, and a
#: frame costs about 10 ms rather than the 4 it used to.
#:
#: **This is the largest single lever on that**, and the cheapest: the cost is
#: linear in the rate, and a tool marker is perfectly readable at half of it.
#: 80 ms is twelve updates a second and half the processor;
#: ``TEACHINLATHE_POLL_MS`` sets it without editing anything, so the trade can
#: be heard on the machine rather than argued about here.
PREVIEW_POLL_INTERVAL_MS = int(
    os.environ.get("TEACHINLATHE_POLL_MS", 40) or 40)



# Mirrors gremlin_widget.py: qt5_graphics reaches for Qt through qtpy, which
# picks PyQt5 unless told otherwise, and two bindings in one process do not
# survive each other. teachinlathe/__init__ pins this already; repeated here
# because this module is importable on its own.
os.environ.setdefault("QT_API", "pyqt6")

try:
    import glnav
    from OpenGL.GL import (GL_COLOR_BUFFER_BIT, GL_DEPTH_BUFFER_BIT,
                           GL_DRAW_FRAMEBUFFER, GL_DRAW_FRAMEBUFFER_BINDING,
                           GL_FALSE, GL_FRAMEBUFFER, GL_MULTISAMPLE,
                           GL_NEAREST, GL_READ_FRAMEBUFFER, GL_SCISSOR_TEST,
                           GL_TRUE, GL_DEPTH_WRITEMASK, glBindFramebuffer,
                           glBlitFramebuffer, glClear, glClearColor,
                           glColorMask, glDepthMask, glDisable, glEnable,
                           glGetBooleanv, glGetIntegerv, glIsEnabled, glViewport)
    from rs274 import glcanon
    from qt5_graphics import Lcnc_3dGraphics
    LIB_GOOD = True
except ImportError as exc:  # pragma: no cover - depends on the LinuxCNC install
    LOG.error("backplot: LinuxCNC preview modules unavailable: %s", exc)
    LIB_GOOD = False


#: Attributes ``Lcnc_3dGraphics.__init__`` sets that this host must set too.
#:
#: The graft takes that class's *methods* and leaves its ``__init__`` behind,
#: because running it would construct the QOpenGLWidget the graft exists to
#: avoid. Anything those methods read as a bare attribute therefore has to be
#: set here instead, and upstream adding one is invisible until the frame that
#: reads it raises - which is every frame, with nothing rendered.
#:
#: ``show_workpiece`` is the one that has already happened, on a LinuxCNC
#: update. ``GlCanonDraw`` reads it through a defensive
#: ``getattr(self, 'show_workpiece', True)``, but qt5_graphics overrides the
#: getter with a bare ``self.show_workpiece``, and that is the one the graft
#: takes. ``workpiece_opacity`` followed the same way, read bare by
#: qt5_graphics' ``get_workpiece_opacity``.
#:
#: ``tests/test_backplot_graft.py`` checks this against upstream, so the next
#: addition fails a test rather than the render loop.
_GRAFT_REQUIRES = frozenset({
    "show_workpiece",
    "workpiece_opacity",
})

#: Set by ``Lcnc_3dGraphics.__init__`` and deliberately not set here, because
#: only its widget-only methods read it - ``_buttonList`` is the mouse button
#: mapping, read by the event handlers in ``_WIDGET_ONLY``.
_GRAFT_IGNORES = frozenset({
    "_buttonList",
})


# Methods of Lcnc_3dGraphics that exist only because it is a QOpenGLWidget.
# Everything not named here is grafted onto the headless host below.
#
# The GL entry points (initializeGL/paintGL/resizeGL) become the renderer's
# job; the event handlers become QML's, forwarded through the slots on
# LatheBackplotItem; winfo_* answer from the FBO instead of the widget
# geometry; and activate/deactivate/swapbuffers/_redraw are the GTK-era
# context dance, which Qt Quick already does for us.
_WIDGET_ONLY = frozenset({
    "__init__",
    "showEvent",
    "initializeGL", "paintGL", "resizeGL",
    "wheelEvent", "mousePressEvent", "mouseReleaseEvent",
    "mouseDoubleClickEvent", "mouseMoveEvent",
    "winfo_width", "winfo_height",
    "minimumSizeHint", "sizeHint",
    "activate", "deactivate", "swapbuffers", "_redraw",
    "set_current_view", "update",
    # Re-declared on the host, because a Signal has to be a class attribute
    # at class-definition time to become a real signal.
    "percentLoaded", "xRotationChanged", "yRotationChanged", "zRotationChanged",
})


def _grafted_namespace():
    """Lcnc_3dGraphics' own attributes, minus the widget-only ones.

    Only the class's own ``__dict__`` is taken - the GlCanonDraw and GlNavBase
    halves of its bases are inherited normally by the host. The two ``super()``
    calls in the class are both in methods that are excluded, so nothing
    grafted here carries a ``__class__`` cell that would look for
    Lcnc_3dGraphics in the host's MRO and not find it.
    """
    return {
        name: value
        for name, value in vars(Lcnc_3dGraphics).items()
        if name not in _WIDGET_ONLY and not name.startswith("__")
    }


if LIB_GOOD:
    _HostBase = type(
        "_HostBase",
        (QObject, glcanon.GlCanonDraw, glnav.GlNavBase),
        _grafted_namespace(),
    )
else:  # pragma: no cover - keeps the module importable without LinuxCNC
    _HostBase = QObject


class LatheBackplotCanon(_HostBase):
    """The preview state and renderer, with no widget under it.

    Holds what ``Lcnc_3dGraphics.__init__`` would have set up - the position
    logger, the INI-derived options, the view defaults - plus this lathe's
    own configuration, which used to live in ``GremlinWidget``.

    What it shows comes from ``source`` (a plot_source.PlotSource): the machine,
    or a simulated run of a program. Its status and its trail are this canon's
    ``stat`` and ``logger``; everything is drawn the same from either.
    """

    percentLoaded = pyqtSignal(int)
    xRotationChanged = pyqtSignal(int)
    yRotationChanged = pyqtSignal(int)
    zRotationChanged = pyqtSignal(int)

    def __init__(self, item, source=None):
        QObject.__init__(self)
        self._item = item
        self.source = source if source is not None else plot_source.MachineSource()
        # The viewport the renderer last built an FBO for. Answered by
        # winfo_width/winfo_height, which is the whole of GlCanonDraw's
        # remaining interest in its host.
        self._vp_width = 1
        self._vp_height = 1
        # Whether this framebuffer's alpha channel has been made opaque. Reset
        # whenever a new one is made - see _seal_alpha.
        self._alpha_sealed = False

        # The static layer: everything up to the live trace, drawn once and
        # copied back each frame. See redraw().
        self._static_fbo = None
        self._static_key = None
        self._static_at = 0.0

        glnav.GlNavBase.__init__(self)

        def C(name):
            alpha = self.colors[name + "_alpha"]
            rgb = self.colors[name]
            return [int(x * 255) for x in rgb + (alpha,)]

        import linuxcnc

        inifile = os.environ.get("INI_FILE_NAME", "/dev/null")

        self.inifile = linuxcnc.ini(inifile)
        self.foam_option = self.inifile.getbool("DISPLAY", "FOAM", fallback=False)
        try:
            trajcoordinates = self.inifile.find(
                "TRAJ", "COORDINATES").lower().replace(" ", "")
        except Exception:
            trajcoordinates = "unknown"
        kinsmodule = self.inifile.find("KINS", "KINEMATICS")

        self.source.start([C(name) for name in plot_source.COLOR_NAMES], self.get_geometry(), self.foam_option)
        stat = self.source.status
        self.logger = self.source.trail
        glcanon.GlCanonDraw.__init__(self, stat, self.logger)
        glcanon.GlCanonDraw.init_glcanondraw(
            self, trajcoordinates=trajcoordinates, kinsmodule=kinsmodule)
        # Lcnc_3dGraphics also owns these after the shared GlCanonDraw setup.
        # Assign them explicitly so the graft keeps that host contract; the
        # shared setup has already read their INI values.
        self.axis_angular = self.axis_angular
        self.axis_wrapped = self.axis_wrapped

        self.display_loaded = False
        self.fingerprint = ()
        self.select_primed = None
        self.lat = 0
        self.minlat = -90
        self.maxlat = 90

        self._current_file = None
        # the loaded program's threads whose lines were taken out of the preview
        self._thread_plan_shown = None
        self.highlight_line = None
        self.program_alpha = False
        self.use_joints_mode = True
        self.use_commanded = True
        self.show_limits = True
        # No dimension lines round the toolpath: the scale round the edge
        # gives the sizes, and they cluttered the part. The fit still reads
        # the extents (extents_info); only their drawing is off.
        self.show_extents_option = False
        self.gcode_properties = None
        self.show_live_plot = True
        self.show_velocity = True
        self.metric_units = True
        self.show_program = True
        self.show_rapids = True
        self.use_relative = True
        self.show_tool = True
        self.show_dtg = True
        self.grid_size = 0.0

        self.show_offsets = False
        self.use_default_controls = True
        self.mouse_btn_mode = 0
        self._mousemoved = False
        self.cancel_rotate = False
        self.use_gradient_background = False
        self.gradient_color1 = (0.0, 0.0, 1.0)
        self.gradient_color2 = (0.0, 0.0, 0.0)
        self.a_axis_wrapped = self.inifile.getbool("AXIS_A", "WRAPPED_ROTARY", fallback=False)
        self.b_axis_wrapped = self.inifile.getbool("AXIS_B", "WRAPPED_ROTARY", fallback=False)
        self.c_axis_wrapped = self.inifile.getbool("AXIS_C", "WRAPPED_ROTARY", fallback=False)

        self._tool_dia = 0
        self.spindle_speed = 0

        live_axis_count = 0
        for i, _name in enumerate("XYZABCUVW"):
            if self.stat.axis_mask & (1 << i) == 0:
                continue
            live_axis_count += 1
        self.num_joints = self.inifile.getint("KINS", "JOINTS", fallback=live_axis_count)

        self.presetViewSettings(v=None, z=0, x=0, y=0, lat=None, lon=None)
        self._presetFlag = False

        self.object = 0
        self.xRot = 0
        self.yRot = 0
        self.zRot = 0

        self.Green = QColor.fromCmykF(0.40, 0.0, 1.0, 0.0)
        self.inhibit_selection = True

        self.dro_in = "% 9.4f"
        self.dro_mm = "% 9.3f"
        self.dro_deg = "% 9.2f"
        self.dro_vel = "Vel:% 6.2f"
        self.dro_vel_mm = "Vel:% 9.2f"
        self.fpr_in = "FPR: %.3f"
        self.fpr_mm = "FPR: % 1.2f"
        self.sf_in = "SFM: %4d"
        self.sf_mm = "SMM: %4d"
        self._fontLarge = 'monospace bold 22'
        self._largeFontState = False
        self._scroll_mode = 0
        self._invertWheelZoom = False
        self.mach_units = 'Metric'

        self._configure_for_lathe()

        # The preview keeps its own clock and its own status handle.
        #
        # Following the runtime store's snapshotChanged instead tied the tool
        # marker to that store's 150 ms timer, which is a visible stagger at
        # constant feed. Upstream's addTimer() is not used either: it is fixed
        # at 100 ms, and the interval belongs to this preview, not to the
        # class it was grafted from.
        #
        # It runs only while the plot is in sight, and the position logger only
        # while a program runs as well: the source's lifecycle says when
        # (programs.model.backplot_lifecycle), through start_poll / stop_poll,
        # start_logger / stop_logger and reset_trail below.
        self._timer = QTimer(self)
        self._timer.setInterval(PREVIEW_POLL_INTERVAL_MS)
        self._timer.timeout.connect(self.poll)

        # for the diagnostics (trail_stats): polls, frames drawn, programs read
        self.poll_count = self.render_count = self.reload_count = 0

        app = QCoreApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self.shutdown)
        self.lifecycle = self.source.lifecycle
        self.lifecycle.set_visible(item.isVisible() and item.window() is not None)
        self.lifecycle.attach(self)

    # ── what the lifecycle drives ───────────────────────────────────────────

    def start_poll(self):
        # The first look at the machine, from the event loop rather than from
        # whatever is running now: the constructor is reached through
        # createRenderer(), inside the render pass. It is also what loads the
        # preview when a program is already on the machine at start-up, since
        # realize() no longer does.
        QTimer.singleShot(0, self.poll)
        self._timer.start()

    def stop_poll(self):
        self._timer.stop()

    def start_logger(self):
        self.source.start_logging(self)

    def stop_logger(self):
        self.source.stop_logging(self)
        self.update()

    def reset_trail(self):
        self.source.reset_trail()
        self._forget_material()
        self.invalidate_static()
        self.update()

    def set_visible(self, visible):
        self.lifecycle.set_visible(visible)

    def _show_missing_program(self, missing, stat):
        """``missing``, the program to show, is not on the disk: the empty
        program drawn in its place, not the toolpath of one that is no more.
        Said once; read again only once another program is to be shown (or
        invalidatePreview), not at every tool change or touch off after."""
        # this tool and origin taken as read: poll does not come back for them
        self._last_preview_tool_signature = self._tool_signature(stat)
        self._last_preview_wcs_signature = self._wcs_signature(stat)
        if missing == NO_PROGRAM:
            LOG.error("the empty program is missing from the installation: %s", NO_PROGRAM)
            self._current_file = missing
            return
        if missing == self._missing_file and self._current_file == missing:
            return
        LOG.warning("the program %s is not on the disk: the plot shows none", missing)
        self._missing_file = missing
        self._reload_preview(NO_PROGRAM, sync_task=False)
        self._current_file = missing

    def trail_stats(self):
        """The trail, for the diagnostics: its points, the logger's limit,
        what it takes, its flushes - and how often the plot polled, drew and
        read its program again, per second since the last time asked."""
        from teachinlathe.ui.tabs.programs.backplot.plot_source.trail import (
            LOGGER_CAPACITY_POINTS, LOGGER_POINT_BYTES)

        trail = self.logger
        npts = int(trail.npts)
        out = {gauge.NPTS: float(npts),
               gauge.POINTS_LIMIT: float(LOGGER_CAPACITY_POINTS),
               gauge.TRAIL_NATIVE_BYTES: float(npts * LOGGER_POINT_BYTES),
               gauge.TRAIL_AUX_BYTES: float(getattr(trail, "nbytes", 0)),
               gauge.FLUSHES: float(getattr(trail, "flushes", 0)),
               gauge.POINTS_DROPPED: float(getattr(trail, "points_dropped", 0)),
               gauge.LOGGERS_MADE: float(getattr(trail, "loggers_made", 0)),
               gauge.LOGGER_THREADS_LEFT: float(getattr(trail, "threads_left_running", 0)),
               gauge.PREVIEW_RELOADS: float(self.reload_count),
               gauge.RENDER_ON_UI_THREAD: float(getattr(self, "render_on_ui_thread", False))}
        now = time.monotonic()
        before = getattr(self, "_rates_at", None)
        counts = (self.poll_count, self.render_count, self.reload_count)
        if before is not None and now > before[0]:
            dt = now - before[0]
            out[gauge.POLLS_PER_S] = (counts[0] - before[1][0]) / dt
            out[gauge.RENDERS_PER_S] = (counts[1] - before[1][1]) / dt
            out[gauge.RELOADS_PER_S] = (counts[2] - before[1][2]) / dt
        self._rates_at = (now, counts)
        return out

    def shutdown(self):
        """The application is closing: no timer, no logger thread left."""
        self.lifecycle.detach(Cause.SHUTDOWN)
        self.source.shutdown()

    # ── this lathe's configuration (was GremlinWidget) ──────────────────────

    def _configure_for_lathe(self):
        # Always a lathe, whatever [DISPLAY]LATHE says; must be set before
        # realize() so set_view_y() picks the XZ plane up.
        self.lathe_option = True
        # Diameter, not radius - standard for a lathe DRO.
        self.show_lathe_radius = False
        # 'y' + is_lathe() -> orthographic XZ, the same view AXIS uses:
        # Z right (spindle axis), X down (diameter growing downwards).
        self.current_view = 'y'
        self._pending_default_view = False
        self._last_preview_tool_signature = None
        # the program last found not on the disk (_show_missing_program)
        self._missing_file = None
        self._last_preview_wcs_signature = None
        # the tool offsets (the TLO button): shown when the operator has them
        # on, or while the run is away at M6, G28 or G30 (_follow_excursion)
        self._tool_change_offsets_wanted = bool(
            getattr(self._item, "_show_tool_change_offsets", False))
        self.show_tool_change_offsets = self._tool_change_offsets_wanted
        self._excursion_view = ExcursionView()
        from teachinlathe.core.predefined_positions_repository import predefined_positions
        self._predefined_positions = predefined_positions()
        self.preset_positions = self._read_preset_positions()
        self._predefined_positions.changed.connect(self._on_predefined_positions_changed)
        #: The work offset the program was read with - (g5x, g92, XY
        #: rotation), machine units - where the stock is drawn: a program
        #: that moves the origin itself (a Facing's new Z0) moves the origin,
        #: not the bar. None before a program is read.
        self.preview_origin = None
        # The program the Programs screen loaded, which is not always the file
        # the interpreter is reading - see poll().
        self._program_file = ''

        # No DRO on the plot: the screen already has one, larger and beside
        # it. enable_dro is the gate on the whole overlay part in the scene,
        # so this removes the readout and its backdrop together, rather than
        # drawing them and hiding them.
        self.enable_dro = False
        self.show_overlay = False
        self._font = 'monospace bold 14'

        # The stock dimensions for the loaded program, read from the
        # conversational header beside it. Empty until a program is loaded,
        # and empty for a file that has no header - see backplot.workpiece.
        #
        # Named "stock" and not "workpiece" deliberately: upstream's canon has
        # a "workpieces" of its own, one letter away, holding the outlines
        # declared by (WORKPIECE,...) comments. Two different things on one
        # object, distinguished by a plural, is a trap to walk into later.
        self.stock = {}

        # The tool in the spindle as the Tool Library has it - a drawing of
        # backplot.tool_source - refreshed on every poll. The insert actor
        # falls back to its own default while this is None.
        self.insert = None
        # the program's lines that a blade cuts a contour along with one of
        # its corners, +1 the right, -1 the left (blade_middle.corner_lines)
        self.blade_corners = {}

        # Mirrored: the material left drawn above the centre line, by
        # actors.remaining. See _mirror - or the source's own (a simulation's).
        self.mirror = _mirror if self.source.mirror is None else self.source.mirror

        # Upstream's own stock outlines, left on. It draws what
        # (WORKPIECE,...) comments in the G-code declare, and the stock actor
        # draws the conversational header - two sources that in practice never
        # both have something to say: this lathe's generated programs carry
        # the header and no comments, and a hand-written file brought in from
        # elsewhere is the other way round. On, that file still gets its
        # stock; off, it would get none.
        #
        # Set here rather than left to its default because the getter that
        # reads it is qt5_graphics', which is a bare attribute read - see
        # _GRAFT_REQUIRES.
        self.show_workpiece = True
        # Upstream's default: those outlines only, without the translucent
        # solid. Same bare-read getter as above.
        self.workpiece_opacity = 0.0

        # Rapids come out of upstream's baked buffer, so that RapidsActor can
        # draw them dashed - which that buffer cannot, having neither a width
        # nor a dash to give. What stays on its fast path is the cutting
        # moves, which are the bulk of a program. See actors/rapids.py.
        self.show_rapids = False

        # GlCanonDraw.colors is a class attribute: updating it in place would
        # repaint every other preview in the process too.
        #
        # The palette is the QML 2D renderer's, so this plot and that one read
        # as the same drawing - see actors/palette.py, which holds the hex each
        # value came from. Upstream's own defaults assume a black background
        # and are unusable here whatever else changes: the tool marker is
        # white and the jog trace yellow.
        #
        # Note the axis pair: **Z is green and X is blue**, which is the QML
        # renderer's choice and the reverse of what this plot used before.
        self.colors = dict(self.colors)
        self.colors.update({
            'back':               palette.BACK,

            # Program preview. One colour for straight and arc feeds alike:
            # the QML renderer drew both in a single 'feed' style, and the
            # distinction is not one an operator reads off the plot.
            #
            # Rapids draw solid. The QML renderer dashed them, but the
            # program's geometry is baked and drawn by upstream's ProgramPart,
            # which has no dash path - see palette.DASH_TRAVERSE.
            'straight_feed':      palette.FEED,
            'arc_feed':           palette.FEED,
            'traverse':           palette.TRAVERSE,

            # Live trace.
            'backplotfeed':       (0.00, 0.55, 0.10),
            'backplotarc':        (0.00, 0.50, 0.40),
            'backplottraverse':   (0.62, 0.62, 0.62),
            'backplotjog':        (0.80, 0.55, 0.00),
            'backplottoolchange': (0.85, 0.35, 0.00),

            # The tool marker. Unused while the insert actor stands in for
            # upstream's ToolPart, which is what drew the cone and the
            # lathetool wedge; kept so turning that replacement off in
            # actors/scene.py gives back something legible rather than white
            # on white.
            'cone':               (0.15, 0.15, 0.15),
            'lathetool':          (0.35, 0.35, 0.35),

            # Axes. The actors read these, so the arrows, letters and ticks
            # all follow the palette.
            'axis_x':             palette.AXIS_X,
            'axis_y':             (0.75, 0.00, 0.00),
            'axis_z':             palette.AXIS_Z,

            # Dimension lines, labels and the machine-limit box.
            'label_ok':           (0.55, 0.15, 0.15),
            'label_limit':        (0.85, 0.00, 0.05),
            'small_origin':       (0.00, 0.50, 0.55),
            'dwell':              (0.80, 0.25, 0.25),
            'grid':               palette.GRID,
        })

        # Still honoured by the current renderer; the cone_tip/base/height
        # overrides that went with it are not - the display-list make_cone()
        # they patched no longer exists in rs274.glcanon.
        self.cone_basesize = 0.4

        # The annotation actors - arrows, letters, origin - over the
        # toolpath and the trace. See actors/scene.py for the whole cast.
        actors.install(self)

    def _read_preset_positions(self):
        """M6, G28 and G30 targets in machine units, as shown in Machine Limits."""
        source = getattr(self, "_predefined_positions", None)
        if source is None:
            return ()
        x, z, _custom = source.tool_change_position()
        positions = [("M6", x, z)]
        positions.extend((name, *point) for name, point in (
            ("G28", source.g28_position()),
            ("G30", source.g30_position()),
        ))
        return tuple((name, float(x), float(z)) for name, x, z in positions
                     if x is not None and z is not None)

    def _on_predefined_positions_changed(self):
        self.preset_positions = self._read_preset_positions()
        self.invalidate_static()
        self.update()

    def set_tool_change_offsets_visible(self, visible):
        """The operator's TLO: turned off while a trip away shows them, off
        for the rest of that trip."""
        visible = bool(visible)
        if not visible:
            self._excursion_view.dismiss_offsets()
        self._tool_change_offsets_wanted = visible
        self._refresh_tool_change_offsets()

    def _refresh_tool_change_offsets(self):
        shown = self._tool_change_offsets_wanted or self._excursion_view.show_offsets
        if shown == self.show_tool_change_offsets:
            return
        self.show_tool_change_offsets = shown
        self.update()
        notify = getattr(self._item, "toolChangeOffsetsChanged", None)
        if notify is not None:
            notify.emit()

    # ── a trip away to M6, G28 or G30 ────────────────────────────────────────

    def _follow_excursion(self):
        """The run's trip away, if it is on one: the tool offsets shown, and
        the view zoomed out to the target and back in as it returns
        (excursion_view)."""
        run = getattr(self._item, "_run", None)
        try:
            moment = run.excursion() if run is not None else None
        except Exception as exc:
            LOG.debug("backplot: no excursion: %s", exc)
            moment = None
        if self.perspective:
            moment = None
        view = self._excursion_view.update(
            moment, (self.distance, self.modelview),
            lambda: self._view_taking_in(moment.target), time.monotonic())
        if view is not None:
            self.distance, self.modelview = view
            self.invalidate_static()
            self.current_view = 'y'
            self.update()
        self._refresh_tool_change_offsets()

    def _view_taking_in(self, target):
        """The view now, zoomed out to take in ``target``'s position (M6,
        G28, G30) and the tool's tip there, as well as the tool now."""
        try:
            machine = self.to_internal_units(self.stat.actual_position)[:3]
            offset = self.to_internal_units(self.stat.tool_offset)[:3]
        except (AttributeError, IndexError, TypeError):
            return None
        points = [(machine[0], 0.0, machine[2]),
                  (machine[0] - offset[0], 0.0, machine[2] - offset[2])]
        for name, x, z in self.preset_positions:
            if name == target:
                at = self.to_internal_units((x, 0.0, z))
                points.append((at[0], 0.0, at[2]))
                points.append((at[0] - offset[0], 0.0, at[2] - offset[2]))
        return ortho_view.fit((self.distance, self.modelview), points,
                              getattr(self, "_vp_width", 1), getattr(self, "_vp_height", 1))

    def view_touched(self):
        """The operator zoomed, panned or fitted the view."""
        self._excursion_view.touched()

    # ── the host contract GlCanonDraw still expects ─────────────────────────

    def set_viewport(self, width, height):
        self._vp_width = max(1, int(width))
        self._vp_height = max(1, int(height))

    def winfo_width(self):
        return self._vp_width

    def winfo_height(self):
        return self._vp_height

    # Qt Quick makes the context current around render() and owns the buffer
    # swap, so the GTK-era context dance is three no-ops.
    def activate(self):
        pass

    def deactivate(self):
        pass

    def swapbuffers(self):
        pass

    def makeCurrent(self):
        pass

    def doneCurrent(self):
        pass

    def update(self, *_args, **_kwargs):
        """Ask for another frame.

        Named ``update`` because glcanon and the grafted Lcnc_3dGraphics
        methods call it expecting QWidget.update(); it schedules a Quick
        repaint instead.
        """
        item = self._item
        if item is not None:
            item.update()

    def _redraw(self):
        self.update()

    def set_current_view(self):
        # Upstream makes the widget's context current first; there is no
        # separate context to make current here.
        if self.current_view not in ('p', 'x', 'y', 'y2', 'z', 'z2'):
            return None
        return getattr(self, 'set_view_%s' % self.current_view)()

    # ── rendering ───────────────────────────────────────────────────────────

    def render_frame(self):
        """Draw one frame into whatever framebuffer is currently bound.

        The body is Lcnc_3dGraphics.paintGL plus the deferred default view
        that GremlinWidget applied there: the view has to be set with the
        context current, because set_view_y() writes the model-view the same
        frame draws from.
        """
        with timed(operations.BACKPLOT_RENDER):
            self.render_count = getattr(self, "render_count", 0) + 1
            # on the UI thread it holds up the event loop; on Qt's render
            # thread, only the sync before it does - the same for every frame
            if getattr(self, "render_on_ui_thread", None) is None:
                self.render_on_ui_thread = threading.current_thread() is threading.main_thread()
            if self._pending_default_view:
                self._pending_default_view = False
                self.current_view = 'y'
                self.set_view_y()
            scissor_enabled = bool(glIsEnabled(GL_SCISSOR_TEST))
            depth_writes = bool(glGetBooleanv(GL_DEPTH_WRITEMASK))
            # Qt Quick may leave a dirty-region scissor active. The backplot uses
            # a persistent framebuffer, so both its clear and every drawing pass
            # must cover the whole item or old tool-marker pixels can survive.
            glDisable(GL_SCISSOR_TEST)
            glDepthMask(GL_TRUE)
            self._set_multisample_baseline()
            self._seal_alpha()
            try:
                # Alpha masked off for the whole frame, so upstream's clear and
                # every draw in it leave the sealed channel alone.
                _set_alpha_writes(False)
                with timed(operations.BACKPLOT_RENDER_REDRAW):
                    if self.perspective:
                        self.redraw_perspective()
                    else:
                        self.redraw_ortho()
            except Exception as exc:
                LOG.error("backplot render failed: %s", exc)
            finally:
                _set_alpha_writes(True)
                glDepthMask(GL_TRUE if depth_writes else GL_FALSE)
                if scissor_enabled:
                    glEnable(GL_SCISSOR_TEST)

    # ── the two layers ──────────────────────────────────────────────────────

    def redraw(self):
        """The frame, in two layers.

        Upstream draws every part on every frame, which it must: the
        framebuffer is cleared first, so there is no such thing as redrawing
        only what moved - the tool marker leaves its old position behind and
        erasing it means drawing back whatever was under it.

        So what does not move is drawn once into a framebuffer of its own and
        copied back at the start of each frame. The split is by position in
        the scene's own parts list, at the live backplot trace: everything
        before it - the grid, the stock as it stands, the rapids, the
        toolpath, the extents, the limits box - is static until the operator
        moves the view, a new program loads or the tool cuts the stock.
        Everything from the trace on is
        drawn as before, because it moves: the trace, the workpiece, the tool
        marker, and the annotation that has to sit over the tool.

        The body above the split is ``GlCanonDraw.redraw``'s, unchanged - bar
        the import. Upstream has ``linuxcnc`` at module scope; this module
        imports it inside each function that needs it, and a body copied from
        there without the import raises on every frame.
        """
        import linuxcnc

        with timed(operations.BACKPLOT_RENDER_CONTEXT):
            s = self.stat
            s.poll()
            linuxcnc.gui_rot_offsets(s.g5x_offset[0] + s.g92_offset[0],
                                     s.g5x_offset[1] + s.g92_offset[1],
                                     s.g5x_offset[2] + s.g92_offset[2])

            ctx = self.frame_context()
        scene = self.scene
        try:
            split = scene.index_of(scene.backplot)
        except (AttributeError, ValueError) as exc:
            LOG.debug("backplot: no split point, drawing whole: %s", exc)
            scene.draw(ctx)
            return

        if not STATIC_LAYER or not self._replay_static(ctx, scene, split):
            # Could not cache it - draw the whole scene as upstream does, so a
            # failure here costs speed and nothing else.
            scene.draw(ctx)
            return
        # The baseline again: on a cached frame nothing else has set it, and
        # upstream guarantees every part is entered from it.
        scene.apply_baseline()
        self._draw_parts(ctx, scene.parts[split:], operations.BACKPLOT_RENDER_PART_PREFIX)

    @staticmethod
    def _draw_parts(ctx, parts, timed_as=None):
        """``Scene.draw``'s loop over a slice of it, gates and scopes intact;
        each part drawn timed as ``timed_as`` and its class's name."""
        for part, gate in parts:
            if gate(ctx):
                if timed_as is None:
                    with part.scope(ctx):
                        part.draw(ctx)
                    continue
                with timed(timed_as + type(part).__name__):
                    with part.scope(ctx):
                        part.draw(ctx)

    def _replay_static(self, ctx, scene, split):
        """Put the static layer on the frame, rebuilding it first if it is
        stale. False if it could not be done at all."""
        target = self._prepare_static(ctx)
        if target is None:
            return False
        key = self._static_signature(ctx)
        now = time.perf_counter()
        if key != self._static_key or now - self._static_at > STATIC_MAX_AGE_S:
            with timed(operations.BACKPLOT_RENDER_STATIC_REBUILD):
                rebuilt = self._render_static(ctx, scene, split, target)
            if not rebuilt:
                return False
            self._static_key = key
            self._static_at = now
        with timed(operations.BACKPLOT_RENDER_STATIC_BLIT):
            return self._blit_static(target)

    def _prepare_static(self, ctx):
        """The layer's own framebuffer, made or remade to match the frame.

        Same samples and depth attachment as the one being drawn into: a blit
        between buffers of different sample counts is not allowed, and the
        depth has to come across with the colour or the parts drawn afterwards
        would depth-test against nothing.
        """
        size = QSize(max(1, int(ctx.width)), max(1, int(ctx.height)))
        if self._static_fbo is not None and self._static_fbo.size() == size:
            return self._static_fbo
        try:
            fmt = QOpenGLFramebufferObjectFormat()
            fmt.setAttachment(
                QOpenGLFramebufferObject.Attachment.CombinedDepthStencil)
            if SAMPLES:
                fmt.setSamples(SAMPLES)
            self._static_fbo = QOpenGLFramebufferObject(size, fmt)
            self._static_key = None
        except Exception as exc:       # pragma: no cover - driver dependent
            LOG.debug("backplot: no static layer: %s", exc)
            self._static_fbo = None
        return self._static_fbo

    def _render_static(self, ctx, scene, split, target):
        """Draw the parts before the trace into ``target``."""
        try:
            previous = int(glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING))
            glBindFramebuffer(GL_FRAMEBUFFER, target.handle())
            glViewport(0, 0, ctx.width, ctx.height)
            # Alpha written for the clear, so this buffer starts opaque, then
            # masked off again for the drawing.
            #
            # The frame masks alpha for its whole length - see _seal_alpha -
            # and this buffer is not the one that was sealed. Cleared under
            # that mask it keeps whatever alpha it was made with, which is
            # nothing, and the blit carries that into the frame: the plot
            # composites premultiplied against the page and disappears
            # completely, with every frame drawn and no error anywhere.
            _set_alpha_writes(True)
            glClearColor(*(self.colors['back'] + (1.0,)))
            glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)
            _set_alpha_writes(False)
            scene.apply_baseline()
            self._draw_parts(ctx, scene.parts[:split], operations.BACKPLOT_RENDER_STATIC_PART_PREFIX)
        except Exception as exc:       # pragma: no cover - driver dependent
            LOG.error("backplot: static layer failed: %s", exc)
            self._static_fbo = None
            return False
        finally:
            try:
                glBindFramebuffer(GL_FRAMEBUFFER, previous)
                glViewport(0, 0, ctx.width, ctx.height)
            except Exception:
                pass
        return True

    def _blit_static(self, target):
        """Copy the layer onto the frame, colour and depth together."""
        try:
            previous = int(glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING))
            width, height = target.size().width(), target.size().height()
            glBindFramebuffer(GL_READ_FRAMEBUFFER, target.handle())
            glBindFramebuffer(GL_DRAW_FRAMEBUFFER, previous)
            glBlitFramebuffer(0, 0, width, height, 0, 0, width, height,
                              GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT,
                              GL_NEAREST)
            glBindFramebuffer(GL_FRAMEBUFFER, previous)
        except Exception as exc:       # pragma: no cover - driver dependent
            LOG.error("backplot: static blit failed: %s", exc)
            self._static_fbo = None
            return False
        return True

    def invalidate_static(self):
        """Drop the cached layer. Cheap, and safe to call at any time."""
        self._static_key = None

    def _static_signature(self, ctx):
        """Everything the static layer is drawn from.

        Compared, not hashed - some of these are lists. Anything left out of
        here leaves a stale picture on screen, which is why ``STATIC_MAX_AGE_S``
        exists as well.

        The material left is in it: the stock under the toolpath is drawn as
        it stands, so the layer is drawn again as the tool cuts it.
        """
        stat = ctx.stat
        left = stock_actor.material_left(self, ctx)
        return (
            (left, left.version) if left is not None else None,
            tuple(getattr(self, "preset_positions", ())),
            getattr(self, "preview_origin", None), bool(getattr(self, "mirror", False)),
            ctx.width, ctx.height,
            self._preview_mvp().tobytes(),
            getattr(ctx.canon, "program_geometry", None),
            ctx.highlight_line,
            tuple(stat.g5x_offset), tuple(stat.g92_offset),
            stat.rotation_xy, tuple(stat.tool_offset), stat.g5x_index,
            ctx.limits, ctx.grid_size, ctx.program_alpha,
            ctx.show_program, ctx.show_rapids, ctx.show_extents,
            ctx.show_limits, ctx.show_relative, ctx.show_workpiece,
            dict(self.stock) if isinstance(self.stock, dict) else self.stock,
            self.insert,
        )

    def _pixel_quantum(self):
        """How far the tool must move to move one pixel, in model units.

        Zero when the frame cannot be measured, which means "do not quantise"
        - a redraw too many is always better than a plot that has stopped
        following the machine.
        """
        try:
            scale = screen.pixels_per_unit(
                _Viewport(self._vp_width, self._vp_height), self._preview_mvp())
        except Exception as exc:       # pragma: no cover - depends on glnav
            LOG.debug("backplot: no scale to quantise against: %s", exc)
            return 0.0
        if scale is None:
            return 0.0
        # The finer of the two axes, so a move visible on either one counts.
        finest = max(scale)
        return 1.0 / finest if finest > 0 else 0.0

    @staticmethod
    def _set_multisample_baseline():
        """Multisampling **off** for the frame, on a multisampled buffer.

        The framebuffer asks for samples (see ``SAMPLES``) because some of
        what is drawn needs them: the insert is a filled outline with a radius
        on it, the origin symbol is a 16-pixel circle, and the tick labels are
        glyph strokes. None of those have whole pixels to land on, and without
        multisampling they staircase.

        The grid, the tick marks and the centreline are the opposite case.
        They are axis-aligned straight lines that do land on whole pixels, and
        multisampling one spreads its coverage over two at partial alpha - so
        it reads thinner and paler than the crisp line it replaced, and
        because the spread depends on where it falls between samples, its
        weight changes as the operator zooms. That is "the lines got thinner
        and the thickness follows the zoom".

        So the frame's baseline is off, and the parts whose geometry is curved
        or diagonal turn it on over their own draw - see ``Actor.MULTISAMPLE``
        and ``base.multisample``. Toggling it is defined on a multisample
        buffer: with MULTISAMPLE disabled, fragments are produced as though
        there were one sample, which is the crisp line back.
        """
        if not LIB_GOOD:
            return
        try:
            glDisable(GL_MULTISAMPLE)
        except Exception as exc:       # pragma: no cover - driver dependent
            LOG.debug("backplot: could not disable multisampling: %s", exc)

    def invalidate_alpha_seal(self):
        """Told by the renderer when a new framebuffer is made."""
        self._alpha_sealed = False

    def _seal_alpha(self):
        """Make the framebuffer opaque, once per framebuffer.

        **This is what made everything transparent disappear.** Upstream's
        redraw clears with ``self.colors['back'] + (0,)`` - alpha zero - and
        every draw then blends source-alpha, so a pixel's alpha ends up at
        whatever was drawn onto it. Opaque geometry leaves 1 and is fine.
        Anything else does not: a line at 0.7 leaves 0.49, and a glyph's
        antialiased edge leaves its coverage.

        Qt composites this framebuffer's texture as **premultiplied**, so an
        alpha below one is read as "this pixel is partly not there" and the
        page behind shows through in proportion. On a white page the
        arithmetic comes out at white exactly: the centreline at 0.7 and the
        grid at 0.5 both vanish, and text keeps only the fully covered core of
        each stroke - which is the whole of why the tick labels read as thin
        however they were drawn.

        A masked clear fixes all three in one call: ``glClear`` honours the
        colour mask, so this writes the alpha channel and nothing else.

        **Once per framebuffer, not once per frame.** A colour-masked clear
        cannot take the driver's fast-clear path, and on a multisampled buffer
        it writes every sample of every pixel - here two and a half million of
        them, which is not something to do twenty-five times a second on a
        panel's integrated graphics. So the channel is sealed when the
        framebuffer is new and then masked off for the rest of the frame,
        which leaves it sealed: see ``_set_alpha_writes``.
        """
        if not LIB_GOOD or self._alpha_sealed:
            return
        try:
            glColorMask(GL_FALSE, GL_FALSE, GL_FALSE, GL_TRUE)
            glClearColor(0.0, 0.0, 0.0, 1.0)
            glClear(GL_COLOR_BUFFER_BIT)
            self._alpha_sealed = True
        except Exception as exc:       # pragma: no cover - driver dependent
            LOG.debug("backplot: could not seal the alpha channel: %s", exc)
        finally:
            try:
                glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE)
            except Exception:
                pass

    @staticmethod
    def _report_line_weights():
        """What the lines on this plot actually come out at, once per context.

        Written down because there is no way to read it off the screen and
        three separate things decide it - the driver's own ceiling on
        glLineWidth, whether upstream is therefore expanding lines into quads,
        and the display scaling the weights are multiplied by. When a line
        looks wrong, this is the line of log that says which of the three to
        go and look at.
        """
        if not LIB_GOOD:
            return
        try:
            from rs274 import glcanon_gl

            # A probe, not a setting: asking for 3 tells set_line_width to
            # work out what the driver grants, and pending_line_expansion then
            # reports whether it had to fall back to the quad path. Put back
            # to 1 straight after, which is the frame's baseline.
            glcanon_gl.set_line_width(3.0)
            expanded = glcanon_gl.pending_line_expansion()
            glcanon_gl.set_line_width(1.0)
        except Exception as exc:       # pragma: no cover - driver dependent
            LOG.debug("backplot: could not probe the line width: %s", exc)
            return

        LOG.info("%s", line_weight_report(expanded))

    # ── preview loading ─────────────────────────────────────────────────────

    def realize(self):
        """GL set-up, and nothing else.

        This runs inside the scene graph's render pass. Upstream's realize()
        ends by loading the preview, and loading it issues
        ``task_plan_synch()`` - a command on LinuxCNC's command channel, which
        blocks until the interpreter answers. That was survivable when the
        preview was a QOpenGLWidget realising in its own initializeGL; here it
        would block the render pass, and with it every other item in the
        window. A stalled command channel would freeze the DRO, not just the
        plot.

        So the preview is not loaded here. poll() notices that the machine's
        file differs from the one on screen and loads it from the event loop,
        without the task synch.
        """
        self.set_current_view()
        if not self._presetFlag:
            self.recordCurrentViewSettings()

        try:
            self.stat.poll()
        except Exception:
            return
        self._current_file = None
        self.set_font(False)
        glcanon.GlCanonDraw.realize(self)
        # the line weights, in the log - with the glyph report, TEACHINLATHE_TEXT
        if text.GLYPH_DEBUG:
            self._report_line_weights()

    @staticmethod
    def _tool_signature(stat):
        """The current loaded tool and its offsets: the preview is read again
        when they change outside AUTO (poll)."""
        return stat.tool_in_spindle, tuple(stat.tool_offset)

    @staticmethod
    def _wcs_signature(stat):
        return (stat.g5x_index, tuple(stat.g5x_offset), stat.rotation_xy)

    @staticmethod
    def _refresh_preview_wcs(parameter_file, stat):
        """Update only the preview's temporary parameters from live status.

        Touch off changes the interpreter's WCS before the parameter file on
        disk is saved. Re-parsing that file alone would keep the old origin.
        """
        from teachinlathe.core.gcode_moves import WorkOffset, write_work_offset

        write_work_offset(parameter_file, WorkOffset(int(stat.g5x_index), tuple(stat.g5x_offset),
                                                     float(stat.rotation_xy)))

    def _build_preview_initcodes(self, stat):
        initcodes = []

        tool_offset = "G43.1"
        has_offset = False
        for i in range(9):
            if stat.axis_mask & (1 << i):
                value = stat.tool_offset[i]
                tool_offset += " %s%.8f" % ("XYZABCUVW"[i], value)
                has_offset = has_offset or abs(value) > 1e-12

        if has_offset:
            initcodes.append(tool_offset)

        return initcodes

    def report_gcode_error(self, result, seq, filename):
        message = "Backplot preview error %s at line %s while loading %s" % (
            result, seq, filename)
        LOG.error(message)
        try:
            self.output_notify_message(message)
        except Exception:
            pass

    def _reload_preview(self, filename=None, *, sync_task=False):
        """Re-parse the program and rebuild the preview.

        ``sync_task`` writes to LinuxCNC's command channel and waits for the
        interpreter. Nothing here asks for it: the two callers below both pass
        False, and it defaults to False so that a future caller has to opt in
        deliberately rather than block the UI by accident.
        """
        with timed(operations.BACKPLOT_PREVIEW_RELOAD):
            import gcode
            import linuxcnc
            from qt5_graphics import DummyProgress, Progress, StatCanon
            from rs274.program_time import MachineLimits

            self.reload_count = getattr(self, "reload_count", 0) + 1

            if sync_task:
                linuxcnc.command().task_plan_synch()

            # This preview's own status handle, freshly polled - the same one
            # poll() reads. It used to take the runtime store's snapshot, which
            # refreshes on a timer of its own and so could be a sixth of a second
            # out of date at the moment the program is parsed.
            stat = self.stat
            try:
                stat.poll()
            except Exception:
                pass

            runtime_file = getattr(stat, 'file', '')
            if not filename and runtime_file:
                filename = runtime_file
            elif not filename and not runtime_file:
                return

            # The program gone from the disk (deleted, moved, its stick pulled
            # out) while it is shown: a tool change or a touch off read it
            # again here, and open() raised out of the poll timer - which
            # aborts the app. Shown as none instead, said once, not read again.
            if not os.path.isfile(filename):
                self._show_missing_program(os.path.abspath(filename), stat)
                return

            with open(filename, 'r', encoding='utf-8', errors='replace') as handle:
                lines = handle.readlines()
            progress = Progress(2, len(lines))
            progress.emit_percent = self.emit_percent

            code = []
            i = 0
            for i, line in enumerate(lines):
                line = line.expandtabs().replace("\r", "")
                code.extend(["%6d: " % (i + 1), "lineno", line, ""])
                if i % 1000 == 0:
                    del code[:]
                    progress.update(i)
            progress.nextphase(len(lines))

            td = tempfile.mkdtemp()
            self._current_file = filename
            # Read before the parse rather than after it: a program that fails to
            # parse still has a bar, and the operator is better off seeing the
            # stock than an empty plot.
            reset_material = getattr(self.source, "reset_material", None)
            if reset_material is not None:
                reset_material()
            self._forget_material()
            self.stock = workpiece.for_program(filename)
            # a new preview: its thread's lines are hidden again (poll)
            self._thread_plan_shown = None
            self.invalidate_static()
            canon = None
            try:
                self._last_preview_tool_signature = self._tool_signature(stat)
                self._last_preview_wcs_signature = self._wcs_signature(stat)
                self.preview_origin = (tuple(stat.g5x_offset), tuple(stat.g92_offset), float(stat.rotation_xy))
                random = int(self.inifile.find("EMCIO", "RANDOM_TOOLCHANGER") or 0)
                arcdivision = int(self.inifile.find("DISPLAY", "ARCDIVISION") or 64)
                # StatCanon(..., stat, random, text, linecount, ...)
                canon = StatCanon(
                    self.colors, self.get_geometry(), self.foam_option,
                    self.lathe_option, stat, random, "", i, progress, arcdivision,
                )
                canon.output_notify_message = self.output_notify_message
                # The machine's limits, so the parse times the program
                # (canon.run_time()); without them it is left untimed.
                canon.motion_limits = MachineLimits.from_ini(self.inifile)
                parameter = self.inifile.find("RS274NGC", "PARAMETER_FILE")
                temp_parameter = os.path.join(td, os.path.basename(parameter or "linuxcnc.var"))
                if parameter:
                    shutil.copy(parameter, temp_parameter)
                self._refresh_preview_wcs(temp_parameter, stat)
                canon.parameter_file = temp_parameter

                initcodes = self._build_preview_initcodes(stat)
                initcode = self.inifile.find("RS274NGC", "RS274NGC_STARTUP_CODE") or ""
                linear_units = stat.linear_units
                unitcode = "G%d" % (20 + (linear_units == 1))
                if initcodes:
                    if initcode:
                        initcodes.insert(0, initcode)
                    initcodes.insert(0, unitcode)
                    result, seq = self.load_preview(filename, canon, initcodes)
                else:
                    result, seq = self.load_preview(filename, canon, unitcode, initcode)
                # A (PREVIEW,notify) comment is passed on by next_line, which the
                # rendered moves do not get: the last one goes out here.
                canon.show_notification()
                if result > gcode.MIN_ERROR:
                    self.report_gcode_error(result, seq, filename)
                # a blade's moves down its middle - a contour along the corner
                # the program says it is cut with - not along the point it was
                # touched off on, before anything draws them; the tool in for the
                # moves before the program changes to one. The trail is drawn
                # the same way, by the line being cut (actors.trail).
                self.blade_corners = blade_middle.corner_lines(filename)
                blade_middle.centre_program(getattr(canon, "program_geometry", None),
                                            tool_source.describe, INTERNAL_PER_MM,
                                            int(stat.tool_in_spindle or 0), self.blade_corners)
                # Uploaded again from the moved points. set_canon marked the
                # program stale before the parse; a frame drawn since - the render
                # thread does not wait for this one - took the points as they were
                # parsed and marked it fresh, and the moved ones would never be
                # drawn: the lines at the touched-off point, the dwells (read every
                # frame) at the blade's middle. A simulation lost that race.
                self.scene.program.invalidate()
                self.invalidate_static()
                self.logger.set_depth(
                    self.from_internal_linear_unit(self.get_foam_z()),
                    self.from_internal_linear_unit(self.get_foam_w()),
                )
                self.calculate_gcode_properties(canon)
            except Exception as exc:
                LOG.error("backplot preview failed: %s", exc)
                self.gcode_properties = None
            finally:
                shutil.rmtree(td, ignore_errors=True)
                if canon:
                    canon.progress = DummyProgress()
                try:
                    progress.done()
                except UnboundLocalError:
                    pass
            self._redraw()

    def poll(self):
        with timed(operations.BACKPLOT_POLL):
            # called on the class: a test polls a namespace standing in for the plot
            return LatheBackplotCanon._poll(self)

    def _poll(self):
        import linuxcnc

        self.poll_count = getattr(self, "poll_count", 0) + 1

        # Read from this preview's own linuxcnc.stat, not from the runtime
        # store's snapshot: the store refreshes on a timer of its own, so
        # taking the position from it would cap the marker at that rate however
        # often this runs. A status poll is a shared-memory read.

        stat = self.stat
        self.source.poll()
        self._follow_excursion()
        machine_file = os.path.abspath(stat.file) if stat.file else ''
        call_level = int(getattr(stat, 'call_level', 0) or 0)
        task_mode = stat.task_mode
        tool_signature = self._tool_signature(stat)
        source = stat
        # Read each poll, not only on a tool change: the tool in the holder
        # can be edited in the Tool Library while it stays in the spindle.
        self.insert = tool_source.describe(stat.tool_in_spindle)

        # The interpreter's current file is not necessarily the program. While
        # a subroutine runs, stat.file names the subroutine, and call_level
        # does not always rise in the same status update - so the guard below
        # lets one through. Parsing a subroutine on its own fails, because it
        # is a sub/endsub with no main body, and the failure would replace a
        # good preview with a broken one and then reload the program again
        # when the interpreter came back. The Programs screen says which file
        # is the program; when it has, anything else is ignored.
        wanted_file = self._program_file or machine_file
        if wanted_file and wanted_file != self._current_file and call_level == 0:
            self._reload_preview(wanted_file, sync_task=False)
            self._pending_default_view = True
            return True

        # A redraw cannot move geometry already parsed in machine coordinates.
        # Wait until MDI has finished; also refresh in AUTO when it is idle,
        # but never re-parse on what a running/paused program changes itself -
        # its WCS (a Facing's new Z0 moves what comes after it) and its tool
        # (its M6s): its geometry has them already, so they are taken as read.
        # Otherwise, once it ended and the machine left AUTO, the program was
        # read again from the tool and the origin it ended with - the whole
        # toolpath moved off the trail and the material it had cut.
        wcs = self._wcs_signature(stat)
        if task_mode == linuxcnc.MODE_AUTO and stat.interp_state != linuxcnc.INTERP_IDLE:
            self._last_preview_wcs_signature = wcs
            self._last_preview_tool_signature = tool_signature
        tool_changed = (task_mode != linuxcnc.MODE_AUTO
                        and tool_signature != self._last_preview_tool_signature)
        wcs_changed = (stat.interp_state == linuxcnc.INTERP_IDLE
                       and wcs != self._last_preview_wcs_signature)
        if self._current_file and (tool_changed or wcs_changed):
            self._reload_preview(self._current_file, sync_task=False)
            self._pending_default_view = True
            return True

        # What the picture is made of, so a poll that changes none of it does
        # not redraw. Two things are deliberately not in here:
        #
        # ``current_vel`` was, and nothing draws it - the DRO overlay that
        # would is off (see enable_dro). It changes on every poll while the
        # machine moves, so it alone forced a full redraw twenty-five times a
        # second for a picture that had not changed.
        #
        # The positions are rounded to the pixel grid rather than taken raw.
        # They are floats off a servo: during a finishing pass at 50 mm/min
        # they change every poll and move the marker by a fraction of a pixel,
        # and the frame that draws it costs the same as one where the tool
        # crossed the screen.
        if self._show_thread_plan():
            self.invalidate_static()
            self.update()
        quantum = self._pixel_quantum()
        fingerprint = (
            self.logger.npts,
            self.soft_limits(),
            _on_pixel_grid(source.actual_position, quantum),
            _on_pixel_grid(source.joint_actual_position, quantum),
            source.homed,
            source.g5x_offset,
            source.g92_offset,
            source.limit,
            source.tool_in_spindle,
            source.motion_mode,
        )
        if fingerprint != self.fingerprint:
            self.fingerprint = fingerprint
            self.update()
        return True

    # ── a thread: its Vs, not its lines ─────────────────────────────────────

    def thread_plan(self):
        """The loaded program's threads (programs.model.thread_plans
        ThreadPlan), None while not known or with none."""
        return self.source.thread_plan(self._current_file) if self._current_file else None

    def _show_thread_plan(self):
        """Once the loaded program's threads are known, its lines synced with
        the spindle are taken out of the preview - the threading tooth's Vs
        are drawn for them (actors.stock) - as records the shaders do not
        draw: a coordinate jump's kind. Whether the preview changed."""
        plan = self.thread_plan()
        if plan is self._thread_plan_shown:
            return False
        self._thread_plan_shown = plan
        # the trail's passes drawn before it was known: drawn again, hidden
        trail_part = getattr(self.scene, "backplot", None)
        if trail_part is not None:
            trail_part.invalidate()
        geometry = getattr(self.canon, "program_geometry", None) if self.canon else None
        if plan is None or geometry is None:
            return plan is not None
        try:
            hide_synced_lines(geometry, plan.synced_lines)
        except Exception as exc:
            LOG.debug("backplot: thread lines left in the preview: %s", exc)
            return True
        self.scene.program.invalidate()
        return True

    # ── the lathe DRO overlay: Tool / Z / Dia ───────────────────────────────

    # Only reached if enable_dro is turned back on in _configure_for_lathe;
    # kept because it is what makes the readout read as a lathe's - tool, Z
    # and diameter - rather than the default three-axis one.
    def dro_format(self, s, spd, dtg, limit, homed,
                   positions, axisdtg, g5x_offset, g92_offset, tlo_offset):
        fmt = self.dro_mm if self.get_show_metric() else self.dro_in
        line = "% 6s:" + fmt

        posstrs = [
            "   T%-2d" % s.tool_in_spindle,
            line % ("Z", positions[2]),
            line % ("Dia", positions[0] * 2.0),
        ]
        return limit, homed, posstrs, posstrs

    # ── view control ────────────────────────────────────────────────────────

    def material_left(self, ctx):
        """The part as it is being cut, from the source, or None - read at
        most once every STOCK_REFRESH_S.

        The part is in the still layer, which is drawn again whenever it
        changes: read on every frame while the tool cuts, it changed on nearly
        every one, and the whole layer - grid, rapids, ticks, the part - was
        drawn again at each, three frames in five (measured). Between two
        reads the part read last is given again, uncut - the source cuts it
        only as it is read - so the layer stays as it is; a frame asked for
        then is followed by one at the end of the interval, so that the last
        cut is shown even when nothing else moves after it."""
        now = time.monotonic()
        held = getattr(self, "_material_held", None)
        trail_at = self._trail_at()
        if held is not None and now - held[0] < STOCK_REFRESH_S:
            # A frame later only when the trail has points the part read last
            # has not been cut by: with none - the machine still, a run paused
            # - there is no last cut to show, and asking for one anyway drew
            # the plot five times a second for ever (each frame's second read
            # asked for the next frame).
            if trail_at != held[2] and not getattr(self, "_stock_refresh_pending", False):
                self._stock_refresh_pending = True
                QTimer.singleShot(max(1, int((held[0] + STOCK_REFRESH_S - now) * 1000)),
                                  self._refresh_stock)
            return held[1]
        left = self.source.material_left(ctx, self)
        self._material_held = (now, left, trail_at)
        return left

    def _trail_at(self):
        """Where the trail is: its length, its generation and the points a
        full logger dropped - a full one stays the same length as it goes
        on. None when the trail does not say, which counts as moved on."""
        trail = self.logger
        npts = getattr(trail, "npts", None)
        if npts is None:
            return object()
        return (npts, getattr(trail, "generation", None), getattr(trail, "dropped", None))

    def _refresh_stock(self):
        self._stock_refresh_pending = False
        self.update()

    def _forget_material(self):
        """The part read again on the next frame: the trail, the program or
        the bar is other than it was."""
        self._material_held = None

    def set_program_file(self, path):
        """The program to preview, as opposed to whatever the interpreter has
        open. Empty falls back to following the machine's file."""
        self._program_file = os.path.abspath(path) if path else ''

    def set_mirror(self, on):
        """Mirror across the centre line, or not, and fit the view to it."""
        global _mirror
        on = bool(on)
        if on == self.mirror:
            return
        self.mirror = on
        if self.source.mirror is None:
            _mirror = on
        self.set_lathe_view()

    def extents_info(self):
        """Upstream's extents - the program's - and, while mirrored, as far
        again on the other side of the centre line, so a fit takes in the
        material drawn there.

        The centre line is the program's X zero, so in the machine
        coordinates the extents are in it sits at the X offsets.
        """
        mid, size = super().extents_info()
        if not self.mirror or not self.canon:
            return mid, size
        try:
            s = self.stat
            axis = (self.to_internal_units(s.g5x_offset)[0]
                    + self.to_internal_units(s.g92_offset)[0])
            low, high = self.canon.min_extents[0], self.canon.max_extents[0]
            low, high = min(low, 2 * axis - high), max(high, 2 * axis - low)
        except (AttributeError, IndexError, TypeError) as exc:
            LOG.debug("backplot mirror: extents not reflected: %s", exc)
            return mid, size
        mid = list(mid)
        size = list(size)
        mid[0], size[0] = (low + high) / 2.0, high - low
        return mid, size

    def set_lathe_view(self):
        """The standard XZ lathe view, fitted to the window."""
        self.invalidate_static()
        self.current_view = 'y'
        self._pending_default_view = False
        try:
            self.set_view_y()
        except Exception as exc:
            LOG.debug("set_view_y failed: %s", exc)
        self.update()

    def clear_live_plot(self):
        clear = getattr(self.source, "clear_live_plot", None)
        if clear is None:
            self.clear_live_plotter()
        else:
            clear(self)
        self._forget_material()
        self.lifecycle.trail_cleared()
        self.invalidate_static()
        self.update()

    def zoom_in(self):
        self.invalidate_static()
        self.current_view = 'y'
        self.zoomin()
        self.update()

    def zoom_out(self):
        self.invalidate_static()
        self.current_view = 'y'
        self.zoomout()
        self.update()

    # ── two-finger pinch ────────────────────────────────────────────────────
    #
    # glnav's own drag-zoom scales around the middle of the window and its pan
    # adds a boost when zoomed in, so neither keeps the drawing under the
    # fingers. This works the ortho projection out directly instead:
    # GlNavBase.get_projection_matrix spans 2 * ortho_view.half_width(distance)
    # eye units across the width, centred on the window, so one pixel is the
    # same size both ways and a point's eye coordinates follow from its pixel.

    def begin_pinch(self, x, y, width, height):
        """Remember the view a pinch starts from; *x*, *y* is the centroid."""
        self._pinch_start = (self.distance, self.modelview.copy(),
                             self._pixel_to_eye(x, y, width, height, self.distance))

    def update_pinch(self, scale, x, y, width, height):
        """Zoom by *scale* since the pinch began, keeping the point that
        started between the fingers between them as they move."""
        start = getattr(self, '_pinch_start', None)
        if start is None or self.perspective:
            return
        distance0, modelview0, eye0 = start

        distance = ortho_view.distance_for(ortho_view.half_width(distance0) / max(scale, 1e-6))

        eye = self._pixel_to_eye(x, y, width, height, distance)
        self.distance = distance
        self.modelview = glnav.multiply(
            glnav.translation_matrix(eye[0] - eye0[0], eye[1] - eye0[1], 0.0),
            modelview0)
        self.invalidate_static()
        self.current_view = 'y'
        self.update()

    def end_pinch(self):
        self._pinch_start = None

    @staticmethod
    def _pixel_to_eye(x, y, width, height, distance):
        """Eye-space x, y of item pixel *x*, *y* in the ortho view."""
        width = max(1.0, float(width))
        height = max(1.0, float(height))
        units_per_pixel = 2.0 * ortho_view.half_width(distance) / width
        return ((x - width / 2.0) * units_per_pixel,
                (height / 2.0 - y) * units_per_pixel)


class _Viewport:
    """The two fields ``screen.pixels_per_unit`` reads, outside a frame."""

    __slots__ = ("width", "height")

    def __init__(self, width, height):
        self.width = width
        self.height = height


def _on_pixel_grid(position, quantum):
    """``position`` rounded to whole screen pixels.

    Un-quantised at ``quantum`` zero, which is what an unmeasurable frame
    asks for.
    """
    if quantum <= 0:
        return tuple(position)
    return tuple(round(value / quantum) for value in position)


def _set_alpha_writes(enabled):
    """Let the frame write the alpha channel, or keep it off it.

    Off for the whole of a frame's drawing, so the sealed channel survives
    upstream's clear and every blend in it. Cheap - one piece of state - where
    re-sealing afterwards is a full-surface write.
    """
    if not LIB_GOOD:
        return
    try:
        glColorMask(GL_TRUE, GL_TRUE, GL_TRUE,
                    GL_TRUE if enabled else GL_FALSE)
    except Exception as exc:           # pragma: no cover - driver dependent
        LOG.debug("backplot: could not set the alpha mask: %s", exc)


def line_weight_report(expanded):
    """What the lines on this plot come out at, as one line of log.

    Apart from the drawing so it can be checked without a GL context. It is
    the only statement anywhere of what the weights actually are, and it has
    already broken once by quietly outliving a change to ``text.FONTS`` - a
    format string is code, and this one is exercised by nothing else.
    """
    scale = palette.WIDTH_SCALE * actor_base.device_pixel_ratio()
    fonts = ", ".join(sorted({text.description_of(name)
                              for name in text.FONTS}))
    # Nothing draws below a pixel: set_line_width floors the request there.
    drawn = lambda width: max(1.0, width * scale)        # noqa: E731
    return (
        "backplot line weights: pixel ratio %.2f x scale %.2f; wide lines "
        "drawn as %s. cutting %.1fpx%s, rapids %.1fpx, centreline %.1fpx, "
        "grid %.1fpx, hatch %.1fpx, ticks %.1fpx, stock %.1fpx, arrows "
        "%.1fpx, insert edge %.1fpx. Text is from the glyph atlas (%s)."
        % (actor_base.device_pixel_ratio(), palette.WIDTH_SCALE,
           "quads (the driver caps glLineWidth at 1)" if expanded
           else "native GL lines",
           drawn(palette.WIDTH_FEED),
           " asked for, 1.0px given - the trajectory is never expanded"
           if expanded else "",
           drawn(palette.WIDTH_TRAVERSE), drawn(palette.WIDTH_CENTERLINE),
           drawn(palette.WIDTH_GRID), drawn(palette.WIDTH_HATCH),
           drawn(palette.WIDTH_TICK), drawn(palette.WIDTH_STOCK),
           drawn(palette.WIDTH_ARROW), drawn(palette.WIDTH_INSERT_EDGE),
           fonts))


#: Whether the static layer is cached at all; ``TEACHINLATHE_LAYERS=0`` draws
#: every part on every frame, as upstream does.
#:
#: Here because the layer's failures are silent by nature - it either shows an
#: old picture or none - and one environment variable is a faster way back to
#: a working plot than an edit and a restart.
STATIC_LAYER = bool(int(os.environ.get("TEACHINLATHE_LAYERS", 1) or 0))

#: How long a cached static layer may go unrebuilt, in seconds.
#:
#: The layer is invalidated by a key that names everything known to change it
#: - the camera, the program, the offsets, the flags. This is the net under
#: that: something not in the key would otherwise leave the plot frozen on an
#: old picture, looking perfectly normal. Two seconds costs one extra full
#: draw in fifty and turns a silent freeze into a brief staleness.
STATIC_MAX_AGE_S = 2.0

#: How often, at most, the part being cut is read again - and the still layer
#: it is in drawn again for it - seconds: five times a second, a lag the eye
#: does not catch behind a tool marker that moves every frame.
STOCK_REFRESH_S = 0.2

#: Multisampling for the framebuffer; 0 turns it off.
#:
#: Four buys smooth edges on the two curved things drawn - the insert's nose
#: radius and the origin symbol - and costs a resolve of the whole viewport
#: every frame the plot redraws, which while a program runs is twenty-five
#: times a second on the panel's integrated graphics. Whether that is a fair
#: trade is a question about a particular machine, so
#: ``TEACHINLATHE_SAMPLES`` answers it without editing anything: set it to 0
#: and compare the "ms mean" in the perf line with it on.
SAMPLES = int(os.environ.get("TEACHINLATHE_SAMPLES", 4) or 0)


class _BackplotRenderer(QQuickFramebufferObject.Renderer):
    """Draws the preview into the item's framebuffer.

    ``realize()`` needs a current GL context - it compiles the shaders and
    builds the buffers - so it is deferred to the first render() rather than
    done when the canon is constructed.
    """

    def __init__(self, canon):
        super().__init__()
        self._canon = canon
        self._realized = False
        # Qt takes ownership of the framebuffer, but sip does not know that,
        # so without a reference on this side Python frees it the moment
        # createFramebufferObject returns and the next frame draws into
        # released memory.
        self._fbo = None

    def createFramebufferObject(self, size):
        self._canon.set_viewport(size.width(), size.height())
        self._canon.invalidate_alpha_seal()
        self._tell_actors_the_pixel_ratio(size)
        fmt = QOpenGLFramebufferObjectFormat()
        # The preview depth-tests; without an attachment here the tool cone
        # and the limits box draw in whatever order they happen to come in.
        fmt.setAttachment(QOpenGLFramebufferObject.Attachment.CombinedDepthStencil)
        # Multisampled, unlike the QOpenGLWidget this replaced: its
        # preview_surface_format() never asked for samples, and for a plot
        # that was only straight toolpath segments nothing needed them. The
        # insert, the origin symbol and the tick labels changed that.
        #
        # The cost is the resolve, once per frame over the viewport, and it is
        # paid only when the plot redraws - which is when the machine has
        # moved. SAMPLES is here so a panel that cannot afford it can be set
        # back to 0 in one place.
        if SAMPLES:
            fmt.setSamples(SAMPLES)
        self._fbo = QOpenGLFramebufferObject(size, fmt)
        return self._fbo

    def _tell_actors_the_pixel_ratio(self, size):
        """How many framebuffer pixels there are to one of the item's.

        Qt sizes the framebuffer in device pixels while the item is measured
        in logical ones, so this is the display's scaling as it actually
        reaches the plot. The actors' line weights are written in the Canvas'
        logical pixels and would otherwise come out thinner by exactly this
        factor on a scaled panel.
        """
        item = getattr(self._canon, "_item", None)
        width = item.width() if item is not None else 0
        if width and width > 0:
            actor_base.set_device_pixel_ratio(size.width() / width)

    def render(self):
        if not self._realized:
            try:
                self._canon.realize()
            except Exception as exc:
                LOG.error("backplot realize failed: %s", exc)
            # Set regardless: a realize that raised will raise again every
            # frame, and the log would be the only thing rendered.
            self._realized = True
        self._canon.render_frame()


class LatheBackplotItem(QQuickFramebufferObject):
    """The QML-facing item. Instantiated from QML as ``LatheBackplot``.

    ProgramLoadedScreen.qml tells it which file to preview and what to do to
    the view, as ProgramsViewModel says; nothing in Python holds it.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._canon = None
        self._run = None
        self._show_tool_change_offsets = False
        # The preview draws bottom-up, as OpenGL does; Quick composes
        # top-down.
        self.setMirrorVertically(True)

        # Three fingers swiped across the plot clear it, as the clear button
        # does. It has to watch the window, not this item: see touch_gestures.
        self._clear_swipe = ThreeFingerSwipe(self, self.clearPlot, parent=self)
        self._swipe_window = None
        self.windowChanged.connect(self._watch_window)
        # in sight or not - this item's and every item's above it - and in a
        # window: the plot polls, and logs a run, only while it is
        self.visibleChanged.connect(self._tell_visibility)
        self.windowChanged.connect(lambda _window: self._tell_visibility())

    def _tell_visibility(self):
        if self._canon is not None:
            self._canon.set_visible(self.isVisible() and self.window() is not None)

    def _watch_window(self, window):
        if window is self._swipe_window:
            return
        if self._swipe_window is not None:
            try:
                self._swipe_window.removeEventFilter(self._clear_swipe)
            except RuntimeError:
                pass   # the window went first, at shutdown, filter and all
        self._swipe_window = window
        if window is not None:
            window.installEventFilter(self._clear_swipe)

    def _get_clear_swipe_distance(self):
        return self._clear_swipe.distance

    def _set_clear_swipe_distance(self, distance):
        self._clear_swipe.distance = int(distance)

    #: How far, in px, three fingers travel together to clear the plot.
    clearSwipeDistance = pyqtProperty(int, _get_clear_swipe_distance,
                                      _set_clear_swipe_distance)

    # ── wiring ──────────────────────────────────────────────────────────────

    def _get_run(self):
        return self._run

    def _set_run(self, run):
        if self._canon is None:
            self._run = run
        elif run is not None and run is not self._run:
            LOG.warning("backplot: a run set after the plot started is not followed")

    #: The run to show - something with ``plot_source()``, the PlotSource it
    #: is drawn from - set where the item is made; null, the machine.
    run = pyqtProperty(QObject, _get_run, _set_run)

    def canon(self):
        if self._canon is None and LIB_GOOD:
            source = self._run.plot_source() if self._run is not None else None
            self._canon = LatheBackplotCanon(self, source)
        return self._canon

    def createRenderer(self):
        return _BackplotRenderer(self.canon())

    # ── slots QML and the controller call ───────────────────────────────────

    @pyqtSlot()
    def zoomIn(self):
        canon = self.canon()
        if canon is not None:
            canon.view_touched()
            canon.zoom_in()

    @pyqtSlot()
    def zoomOut(self):
        canon = self.canon()
        if canon is not None:
            canon.view_touched()
            canon.zoom_out()

    @pyqtSlot()
    def fitToWindow(self):
        canon = self.canon()
        if canon is not None:
            canon.view_touched()
            canon.set_lathe_view()

    mirrorChanged = pyqtSignal()
    toolChangeOffsetsChanged = pyqtSignal()

    def _get_mirror(self):
        # not canon(): read by a binding, it would start the plot before the
        # item's other properties - its run - are set
        return bool(self._canon.mirror) if self._canon is not None else _mirror

    def _set_mirror(self, on):
        canon = self.canon()
        if canon is None or bool(on) == bool(canon.mirror):
            return
        canon.set_mirror(on)
        self.mirrorChanged.emit()

    #: The material left drawn above the centre line, the toolpath below it.
    mirror = pyqtProperty(bool, _get_mirror, _set_mirror, notify=mirrorChanged)

    def _get_tool_change_offsets(self):
        if self._canon is not None:
            return bool(self._canon.show_tool_change_offsets)
        return bool(self._show_tool_change_offsets)

    def _set_tool_change_offsets(self, visible):
        visible = bool(visible)
        self._show_tool_change_offsets = visible
        canon = self.canon()
        if canon is not None:
            canon.set_tool_change_offsets_visible(visible)
        self.toolChangeOffsetsChanged.emit()

    #: Show the G53 machine position and tool-offset dimensions - on while
    #: the run is away at M6, G28 or G30 too, till it starts back.
    showToolChangeOffsets = pyqtProperty(
        bool, _get_tool_change_offsets, _set_tool_change_offsets,
        notify=toolChangeOffsetsChanged)

    @pyqtSlot()
    def clearPlot(self):
        canon = self.canon()
        if canon is not None:
            canon.clear_live_plot()

    @pyqtSlot()
    def refresh(self):
        """Redraw the plot after an overlay changes the composition above it."""
        canon = self.canon()
        if canon is not None:
            canon.invalidate_static()
            canon.update()

    @pyqtSlot()
    def poll(self):
        canon = self.canon()
        if canon is not None:
            canon.poll()

    @pyqtSlot(str)
    def setProgramFile(self, path):
        """Tell the preview which file is the program.

        Without this it follows the interpreter's current file, which dips
        into subroutines while the program runs.
        """
        canon = self.canon()
        if canon is not None:
            canon.set_program_file(path)

    @pyqtSlot(str)
    def invalidatePreview(self, path):
        """Drop the cached preview so the next poll reloads it.

        The Programs screen calls this when a new program is about to be
        loaded: the file name on disk can stay the same while its contents
        change, and the preview is keyed on the name.
        """
        # the trail and material of the program before went as it was loaded
        # (the lifecycle's program_loaded)
        canon = self.canon()
        if canon is not None:
            canon._current_file = ''

    # ── pointer interaction, forwarded from QML ─────────────────────────────

    @pyqtSlot(float, float)
    def pressed(self, x, y):
        canon = self.canon()
        if canon is None:
            return
        canon.recordMouse(int(x), int(y))
        canon.startZoom(int(y))

    @pyqtSlot(float, float)
    def panned(self, x, y):
        canon = self.canon()
        if canon is None:
            return
        canon.view_touched()
        canon.translateOrRotate(int(x), int(y))
        self.update()

    @pyqtSlot(float)
    def zoomDragged(self, y):
        canon = self.canon()
        if canon is None:
            return
        canon.view_touched()
        canon.continueZoom(int(y))
        self.update()

    @pyqtSlot(float, float)
    def pinchStarted(self, x, y):
        canon = self.canon()
        if canon is None:
            return
        canon.view_touched()
        canon.begin_pinch(x, y, self.width(), self.height())

    @pyqtSlot(float, float, float)
    def pinchUpdated(self, scale, x, y):
        """*scale* is relative to the start of the pinch; *x*, *y* is where
        the fingers' centre is now."""
        canon = self.canon()
        if canon is None:
            return
        canon.update_pinch(scale, x, y, self.width(), self.height())
        self.update()

    @pyqtSlot()
    def pinchFinished(self):
        canon = self.canon()
        if canon is not None:
            canon.end_pinch()

    @pyqtSlot(float)
    def wheelZoom(self, angle_delta):
        """One zoom step per wheel notch - 120 of ``angle_delta``, gathered
        across events. A touchpad scrolls in small deltas, and libinput sends a
        few of them as two fingers land, before it knows they pinch: a step
        each was a jump at the start of every pinch."""
        canon = self.canon()
        if canon is None or not angle_delta:
            return
        canon.view_touched()
        gathered = getattr(self, '_wheel_gathered', 0.0)
        if gathered * angle_delta < 0:      # turned the other way: start again
            gathered = 0.0
        gathered += angle_delta
        while abs(gathered) >= _WHEEL_NOTCH:
            if gathered < 0:
                canon.zoom_out()
                gathered += _WHEEL_NOTCH
            else:
                canon.zoom_in()
                gathered -= _WHEEL_NOTCH
        self._wheel_gathered = gathered


#: A mouse wheel's notch, in QWheelEvent.angleDelta units (eighths of a degree).
_WHEEL_NOTCH = 120.0


def register_qml_types():
    """Make the item available to QML as ``TeachInLathe.Backplot 1.0``."""
    qmlRegisterType(LatheBackplotItem, "TeachInLathe.Backplot", 1, 0,
                    "LatheBackplot")


def hide_synced_lines(geometry, lines):
    """The feed vertices of ``lines`` in the parsed ``geometry`` (a
    glcanon_bake.ProgramGeometry) made coordinate jumps (KIND_NOOP), which
    the shaders do not draw: the line into each is not drawn, the one out of
    it is, as its own kind. The arrays the parse wrapped are read-only: copied
    once."""
    import numpy as np
    from rs274.glcanon_bake import KIND_FEED, KIND_MASK, KIND_NOOP

    if not lines:
        return
    attrs = geometry._attrs
    if not attrs.flags.writeable:
        attrs = attrs.copy()
        geometry._attrs = attrs
    n = len(geometry.lines)
    kindtool = attrs["kindtool"][:n]
    synced = np.isin(attrs["line"][:n], np.fromiter(lines, dtype=np.uint32)) & ((kindtool & KIND_MASK) == KIND_FEED)
    kindtool[synced] = (kindtool[synced] & ~np.uint32(KIND_MASK)) | np.uint32(KIND_NOOP)
