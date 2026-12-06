"""Read-only access to the machine's INI file.

Only the entries this application actually reads are exposed; the generic ``find``/``file_path`` helpers are
there so a new entry does not need a new dependency.

The INI is static configuration, read once at startup, so this class is
deliberately plain Python: no QObject, no signals, nothing to poll. A missing
or unreadable INI is not an error here - every accessor falls back the way
LinuxCNC's own front-ends do, so callers need no try/except. The exception is
the application's own folders in [TeachInLathe]: they have no fallback, and the
application does not start without them (``folder_problems``, app/folders.py).
"""

from __future__ import annotations

import logging
import os
from typing import NamedTuple, Optional

import linuxcnc

log = logging.getLogger(__name__)

NC_FILES_FALLBACK = "~/linuxcnc/nc_files"

# ── The INI's sections and keys this application reads ─────────────────────
# Each section's name, then its keys, in the order the sections come in a
# LinuxCNC INI.

# [DISPLAY]
DISPLAY = "DISPLAY"
PROGRAM_PREFIX = "PROGRAM_PREFIX"
BACK_TOOL_LATHE = "BACK_TOOL_LATHE"
POSITION_FEEDBACK = "POSITION_FEEDBACK"
DEFAULT_LINEAR_VELOCITY = "DEFAULT_LINEAR_VELOCITY"
MAX_LINEAR_VELOCITY = "MAX_LINEAR_VELOCITY"

# [RS274NGC]
RS274NGC = "RS274NGC"
SUBROUTINE_PATH = "SUBROUTINE_PATH"

# [HAL]
HAL = "HAL"
POSTGUI_HALFILE = "POSTGUI_HALFILE"
POSTGUI_HALCMD = "POSTGUI_HALCMD"

# [TRAJ]
TRAJ = "TRAJ"
COORDINATES = "COORDINATES"
LINEAR_UNITS = "LINEAR_UNITS"
NO_FORCE_HOMING = "NO_FORCE_HOMING"

# [EMCIO]
EMCIO = "EMCIO"
TOOL_TABLE = "TOOL_TABLE"
#: What LinuxCNC reads when TOOL_TABLE is not set, next to the INI.
DEFAULT_TOOL_TABLE = "tool.tbl"

# [TeachInLathe] - this application's own: its folders, every one required
TEACHINLATHE = "TeachInLathe"
CONVERSATIONAL_PROGRAMS = "CONVERSATIONAL_PROGRAMS"
GENERATED_PROGRAMS = "GENERATED_PROGRAMS"
USB_STICK_IMPORTED = "USB_STICK_IMPORTED"
SYNCTHING = "SYNCTHING"
DIAGNOSTICS = "DIAGNOSTICS"
LOGS = "LOGS"
INTERNAL_CONFIGS = "INTERNAL_CONFIGS"

#: The folders under SYNCTHING, made at start-up as it is: the programs
#: brought in from the other machines, and their drawings.
SYNCTHING_NGC_FILES = "NgcFiles"
SYNCTHING_DXF_FILES = "DxfFiles"

#: The folders of [TeachInLathe], in the order the section lists them: each
#: key, what the folder holds, and an example value. The application does not
#: start without all of them (app/folders.py); a folder not there is made.
TEACHINLATHE_FOLDERS = (
    (CONVERSATIONAL_PROGRAMS,
     "The conversational programs, one JSON file each - the only copy of each program.",
     "~/TeachInLathe/Conversational Programs"),
    (GENERATED_PROGRAMS,
     "The G-code (.ngc) generated from the conversational programs: the Programs tab's "
     "Generated Programs.",
     "~/TeachInLathe/Generated Programs"),
    (USB_STICK_IMPORTED,
     "The .ngc files copied from a USB stick: nothing runs from the stick itself, only once "
     "copied here. The Programs tab's USB Stick Programs.",
     "~/TeachInLathe/USB Stick Imported"),
    (SYNCTHING,
     "The folder SyncThing keeps in step with the other machines: the programs brought in from "
     f"them in {SYNCTHING_NGC_FILES}, their DXF drawings in {SYNCTHING_DXF_FILES}.",
     "~/Sync"),
    (DIAGNOSTICS,
     "Where the diagnostics are exported to (Machine Settings).",
     "~/TeachInLathe/Diagnostics"),
    (LOGS,
     "The application's log (teachinlathe.log, a new one each start) and its crash log.",
     "~/TeachInLathe/Logs"),
    (INTERNAL_CONFIGS,
     "What the application keeps between starts: its settings, the operation defaults, the "
     "workholdings, the tool library's holders and cutting tools, the numpad's last values.",
     "~/TeachInLathe/InternalConfigs"),
)

# [AXIS_<letter>], e.g. [AXIS_X]
AXIS_SECTION = "AXIS_{}"
AXIS_UNITS = "UNITS"
MIN_LIMIT = "MIN_LIMIT"
MAX_LIMIT = "MAX_LIMIT"

# [SPINDLE_<n>], e.g. [SPINDLE_0]
SPINDLE_SECTION = "SPINDLE_{}"
MAX_FORWARD_VELOCITY = "MAX_FORWARD_VELOCITY"
#: The spindle's maximum RPM when the INI does not say.
SPINDLE_MAX_RPM_FALLBACK = 3000

# [JOINT_<n>], e.g. [JOINT_0]
JOINT_SECTION = "JOINT_{}"
JOINT_HOME = "HOME"

#: Axis letters in the order LinuxCNC reports positions in.
AXIS_LETTERS = "xyzabcuvw"


class AxisLimits(NamedTuple):
    """Soft limits of one axis, in machine units.

    A NamedTuple so that both ``limits.min`` and ``limits[0]`` read correctly.
    """

    min: float
    max: float


def _normalize(path: Optional[str], base: Optional[str]) -> str:
    """Expand and absolutise *path*, resolving a relative one against *base*.

    ``~`` and ``$VARS`` are expanded, a relative path is joined onto *base*,
    and the result is passed through ``realpath``.
    """
    if not path or not isinstance(path, str):
        return ""
    path = os.path.expandvars(path)
    if path.startswith("~"):
        path = os.path.expanduser(path)
    elif not os.path.isabs(path):
        path = os.path.join(base or "", path)
    return os.path.realpath(path)


class IniRepository:
    """The machine INI file, as the values this application needs."""

    def __init__(self, ini_path: Optional[str] = None) -> None:
        self._ini_path = ini_path or os.environ.get("INI_FILE_NAME") or os.devnull
        self._config_dir = os.environ.get("CONFIG_DIR") or os.path.dirname(self._ini_path)
        try:
            self._ini = linuxcnc.ini(self._ini_path)
        except Exception:
            # A bad path is what running outside a LinuxCNC session looks
            # like. Every accessor then returns its fallback.
            log.warning("could not read INI file '%s'; using defaults", self._ini_path)
            self._ini = None

    @property
    def ini_path(self) -> str:
        return self._ini_path

    @property
    def config_dir(self) -> str:
        return self._config_dir

    # -- generic access ---------------------------------------------------

    def find(self, section: str, option: str) -> Optional[str]:
        """The raw string value of ``[section] option``, or None."""
        if self._ini is None:
            return None
        return self._ini.find(section, option)

    def find_all(self, section: str, option: str) -> list[str]:
        """Every value of an option that may repeat, in file order."""
        if self._ini is None:
            return []
        return list(self._ini.findall(section, option) or [])

    def file_path(self, section: str, option: str,
                  base: Optional[str] = None, default: Optional[str] = None) -> str:
        """``[section] option`` as an absolute path, or "" when unset."""
        return _normalize(self.find(section, option) or default,
                          self._config_dir if base is None else base)

    # -- the entries this application reads -------------------------------

    @property
    def program_prefix(self) -> str:
        """``[DISPLAY] PROGRAM_PREFIX``, the base folder for G-code.

        Falls back to ``~/linuxcnc/nc_files`` and then to the home directory,
        matching what the LinuxCNC front-ends do, so the returned path always
        exists.
        """
        path = _normalize(self.find(DISPLAY, PROGRAM_PREFIX), self._config_dir)
        if path and os.path.exists(path):
            return path
        if path:
            log.warning("[DISPLAY] PROGRAM_PREFIX '%s' does not exist, "
                        "trying '%s'", path, NC_FILES_FALLBACK)

        fallback = os.path.expanduser(NC_FILES_FALLBACK)
        if os.path.exists(fallback):
            return fallback

        log.warning("'%s' does not exist either, using the home directory",
                    NC_FILES_FALLBACK)
        return os.path.expanduser("~/")

    # -- [TeachInLathe]: the application's folders ------------------------

    def _teachinlathe_folder(self, key: str) -> str:
        """``[TeachInLathe] <key>`` as an absolute path (``~`` and ``$VARS``
        expanded), or "" when it is not set or not absolute - which
        folder_problems() reports, and the application does not start with."""
        raw = (self.find(TEACHINLATHE, key) or "").strip()
        if not raw:
            return ""
        path = os.path.expanduser(os.path.expandvars(raw))
        return os.path.realpath(path) if os.path.isabs(path) else ""

    def folder_problems(self) -> list[str]:
        """What is wrong with the [TeachInLathe] folders, a line each: a key
        not set, or a path not absolute. Empty when all are as they should be."""
        problems = []
        for key, path in self.teachinlathe_folders().items():
            if not path:
                raw = (self.find(TEACHINLATHE, key) or "").strip()
                problems.append(f"[{TEACHINLATHE}] {key} = {raw} is not an absolute path" if raw
                                else f"[{TEACHINLATHE}] {key} is not set")
        return problems

    def teachinlathe_folders(self) -> dict[str, str]:
        """Every [TeachInLathe] folder by its key, in section order: its
        absolute path, or "" when not set or not absolute."""
        return {key: self._teachinlathe_folder(key) for key, _what, _example in TEACHINLATHE_FOLDERS}

    @property
    def conversational_programs_dir(self) -> str:
        """``[TeachInLathe] CONVERSATIONAL_PROGRAMS``: the conversational
        programs, one JSON file each - the only copy of each."""
        return self._teachinlathe_folder(CONVERSATIONAL_PROGRAMS)

    @property
    def generated_programs_dir(self) -> str:
        """``[TeachInLathe] GENERATED_PROGRAMS``: the G-code generated from
        the conversational programs."""
        return self._teachinlathe_folder(GENERATED_PROGRAMS)

    @property
    def usb_stick_imported_dir(self) -> str:
        """``[TeachInLathe] USB_STICK_IMPORTED``: the .ngc files copied from
        a USB stick, the only way one of them is run."""
        return self._teachinlathe_folder(USB_STICK_IMPORTED)

    @property
    def syncthing_folder(self) -> str:
        """``[TeachInLathe] SYNCTHING``: the folder SyncThing keeps in step
        with the other machines - programs and drawings brought in from them."""
        return self._teachinlathe_folder(SYNCTHING)

    @property
    def syncthing_ngc_dir(self) -> str:
        """The programs SyncThing brings in: ``NgcFiles`` under SYNCTHING."""
        return self._under(SYNCTHING, SYNCTHING_NGC_FILES)

    @property
    def syncthing_dxf_dir(self) -> str:
        """The drawings SyncThing brings in: ``DxfFiles`` under SYNCTHING."""
        return self._under(SYNCTHING, SYNCTHING_DXF_FILES)

    @property
    def diagnostics_dir(self) -> str:
        """``[TeachInLathe] DIAGNOSTICS``: where the diagnostics are exported to."""
        return self._teachinlathe_folder(DIAGNOSTICS)

    @property
    def logs_dir(self) -> str:
        """``[TeachInLathe] LOGS``: the application's log and crash log."""
        return self._teachinlathe_folder(LOGS)

    @property
    def internal_configs_dir(self) -> str:
        """``[TeachInLathe] INTERNAL_CONFIGS``: the files the application keeps
        between starts (settings, defaults, workholdings, tool library, ...)."""
        return self._teachinlathe_folder(INTERNAL_CONFIGS)

    def internal_config_file(self, name: str) -> str:
        """The file ``name`` in INTERNAL_CONFIGS; "" without the folder."""
        return self._under(INTERNAL_CONFIGS, name)

    def _under(self, key: str, name: str) -> str:
        folder = self._teachinlathe_folder(key)
        return os.path.join(folder, name) if folder else ""

    def folders_to_make(self) -> list[str]:
        """Every folder the application makes at start-up when it is not
        there: each [TeachInLathe] folder, and those under SYNCTHING."""
        return [*self.teachinlathe_folders().values(), self.syncthing_ngc_dir, self.syncthing_dxf_dir]

    @property
    def tool_table_file(self) -> str:
        """``[EMCIO] TOOL_TABLE`` as an absolute path to the .tbl file."""
        return self.file_path(EMCIO, TOOL_TABLE, default=DEFAULT_TOOL_TABLE)

    @property
    def subroutine_search_dirs(self) -> list[str]:
        """Where an ``o<name> call`` is looked up, in search order.

        The program prefix first, then each entry of
        ``[RS274NGC] SUBROUTINE_PATH``.
        """
        dirs = [self.program_prefix]
        paths = self.find(RS274NGC, SUBROUTINE_PATH)
        if not paths:
            log.info("no [RS274NGC] SUBROUTINE_PATH in the INI file")
            return dirs
        dirs.extend(_normalize(p, self._config_dir)
                    for p in paths.strip(":").split(":") if p)
        return dirs

    @property
    def postgui_halfiles(self) -> list[str]:
        """Every ``[HAL] POSTGUI_HALFILE``, as absolute paths, in file order."""
        return [_normalize(p, self._config_dir)
                for p in self.find_all(HAL, POSTGUI_HALFILE)]

    @property
    def postgui_halcmds(self) -> list[str]:
        """Every ``[HAL] POSTGUI_HALCMD``, as written, in file order."""
        return self.find_all(HAL, POSTGUI_HALCMD)

    @property
    def coordinates(self) -> str:
        """``[TRAJ] COORDINATES`` as a lowercase letter string, e.g. ``"xz"``."""
        raw = self.find(TRAJ, COORDINATES) or ""
        raw = raw.replace(" ", "").lower()
        if not raw:
            log.warning("no [TRAJ] COORDINATES in the INI file, assuming 'xyz'")
            return "xyz"
        return raw

    @property
    def axis_letters(self) -> list[str]:
        """The machine's axis letters, in order, without duplicates.

        A gantry names one axis twice in COORDINATES (``xyyz``); it is still
        one axis, so it appears once here.
        """
        seen = []
        for letter in self.coordinates:
            if letter in AXIS_LETTERS and letter not in seen:
                seen.append(letter)
        return seen

    @property
    def axis_numbers(self) -> list[int]:
        """The machine's axis indices into a nine-axis position tuple."""
        return [AXIS_LETTERS.index(letter) for letter in self.axis_letters]

    @property
    def is_metric(self) -> bool:
        """Whether the machine's native linear unit is the millimetre."""
        units = self.find(TRAJ, LINEAR_UNITS) or self.find(AXIS_SECTION.format("X"), AXIS_UNITS)
        return (units or "").strip().lower() in ("mm", "metric")

    @property
    def back_tool_lathe(self) -> bool:
        """``[DISPLAY] BACK_TOOL_LATHE``: whether the toolpost is behind the
        spindle center line. Absent or ``0`` means a front toolpost, as
        LinuxCNC's own front-ends read it."""
        value = (self.find(DISPLAY, BACK_TOOL_LATHE) or "").strip().lower()
        return value in ("1", "true", "yes", "on")

    @property
    def no_force_homing(self) -> bool:
        """``[TRAJ] NO_FORCE_HOMING``: whether MDI/AUTO are allowed unhomed."""
        return (self.find(TRAJ, NO_FORCE_HOMING) or "").strip() == "1"

    @property
    def position_feedback_is_actual(self) -> bool:
        """Whether the DRO should show actual rather than commanded position.

        ``[DISPLAY] POSITION_FEEDBACK``: absent or ``0`` or ``ACTUAL`` means
        actual, anything else (``COMMANDED``) means commanded.
        """
        feedback = (self.find(DISPLAY, POSITION_FEEDBACK) or "").strip()
        return feedback == "" or feedback == "0" or feedback.lower() == "actual"

    @property
    def default_jog_velocity(self) -> float:
        """``[DISPLAY] DEFAULT_LINEAR_VELOCITY``, in units per *minute*.

        The INI states it per second; every front-end shows it per minute.
        """
        return self._float(DISPLAY, DEFAULT_LINEAR_VELOCITY, 3.0) * 60.0

    @property
    def max_jog_velocity(self) -> float:
        """``[DISPLAY] MAX_LINEAR_VELOCITY``, in units per minute."""
        return self._float(DISPLAY, MAX_LINEAR_VELOCITY, 10.0) * 60.0

    def _float(self, section: str, option: str, default: float) -> float:
        raw = self.find(section, option)
        try:
            return float(raw)
        except (TypeError, ValueError):
            return default

    def axis_limits(self, axis: str) -> Optional[AxisLimits]:
        """Soft limits of *axis* (a letter), or None when the INI omits them."""
        section = AXIS_SECTION.format(axis.upper())
        low = self.find(section, MIN_LIMIT)
        high = self.find(section, MAX_LIMIT)
        if low is None or high is None:
            log.error("[%s] is missing MIN_LIMIT or MAX_LIMIT", section)
            return None
        try:
            return AxisLimits(float(low), float(high))
        except ValueError:
            log.error("[%s] has a non-numeric MIN_LIMIT/MAX_LIMIT: %r / %r",
                      section, low, high)
            return None

    @property
    def spindle_max_rpm(self) -> int:
        """``[SPINDLE_0] MAX_FORWARD_VELOCITY``, the most the spindle turns
        at, in RPM; SPINDLE_MAX_RPM_FALLBACK when the INI does not say."""
        raw = self.find(SPINDLE_SECTION.format(0), MAX_FORWARD_VELOCITY)
        try:
            return int(round(float(raw)))
        except (TypeError, ValueError):
            log.warning("no [SPINDLE_0] MAX_FORWARD_VELOCITY in the INI, assuming %d RPM",
                        SPINDLE_MAX_RPM_FALLBACK)
            return SPINDLE_MAX_RPM_FALLBACK

    def axis_home(self, axis: str) -> float:
        """Where *axis* (a letter) is once homed: its joint's ``HOME`` - the
        joint the letter's place in COORDINATES, as trivkins has it - and 0,
        LinuxCNC's own, when the INI does not say."""
        letter = axis.lower()
        if letter not in self.coordinates:
            return 0.0
        return self._float(JOINT_SECTION.format(self.coordinates.index(letter)), JOINT_HOME, 0.0)


_INSTANCE: Optional[IniRepository] = None


def ini_repository() -> IniRepository:
    """The shared IniRepository, built from ``$INI_FILE_NAME`` on first use."""
    global _INSTANCE
    if _INSTANCE is None:
        _INSTANCE = IniRepository()
    return _INSTANCE
