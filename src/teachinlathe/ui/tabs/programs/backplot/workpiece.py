"""Where the stock dimensions come from.

Nothing in a G-code file says how long the bar is or what diameter it started
at, so the stock outline cannot be recovered from the preview. What does know
is the conversational program that generated the file, which keeps its header
- material, external and internal diameter, stock length - in its JSON file,
in the conversational programs' folder ([TeachInLathe] CONVERSATIONAL_PROGRAMS).

Ported from ``ProgramsQml``'s toolpath model on ``native_2d_rendering``, which
is where the same lookup was written for the QML renderer. It is here rather
than in an actor because it is file handling, not drawing, and an actor that
opened files would be the odd one out.
"""

import json
import logging

from teachinlathe.conversational.gcode.program_header import program_json_of

LOG = logging.getLogger(__name__)


def for_program(filename, programs_dir=None):
    """The workpiece header for a loaded G-code file, as a dict.

    Empty when there is nothing to find - a hand-written file, a program
    saved before the header existed, or one whose JSON has been moved. That
    is not an error: it means the plot draws without stock, which is what it
    did before this existed.

    ``programs_dir`` is where the conversational programs are: the INI's,
    unless given another.
    """
    if programs_dir is None:
        from teachinlathe.core.ini_repository import ini_repository
        programs_dir = ini_repository().conversational_programs_dir
    data = _program_data(program_json_of(filename, programs_dir))
    if not data:
        return {}
    header = (data.get("header") or {})
    workpiece = header.get("workpiece")
    if not isinstance(workpiece, dict):
        return {}

    found = dict(workpiece)
    # Older programs recorded only what stuck out of the chuck; it is the
    # length the preview wants when nothing else was stated.
    if not found.get("stock_length") and found.get("stickout_length"):
        found["stock_length"] = found["stickout_length"]
    return found


def _program_data(path):
    if not path:
        return None
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        LOG.exception("backplot: could not read program data from %s", path)
        return None
    return data if isinstance(data, dict) else None
