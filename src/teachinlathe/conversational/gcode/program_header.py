"""The comment in a generated .ngc's header that names the program it came
from: ``( File: program_24_11_2026_16_39_09.json )``, the program's
own JSON in the conversational programs' folder - the only copy of it there is.

The generator writes it (gcode_builder); the Programs tab reads it, to open the
program again for editing and to draw its stock on the backplot.
"""

from __future__ import annotations

import os
import re

#: The labels of the header's comments naming the program: its name, for the
#: operator - ``( Name: Flansa 1 )`` - and its JSON file - ``( File: <file>.json )``.
NAME_LABEL = "Name"
FILE_LABEL = "File"

#: How far into a file the comment is looked for.
HEADER_LINES = 20

_FILE_COMMENT = re.compile(rf"^\s*\(\s*{re.escape(FILE_LABEL)}:\s*(?P<name>[^)]*?)\s*\)\s*$")


def program_file_named_in(ngc_path: str) -> str:
    """The JSON file name the .ngc's header names, or "" (a hand-written
    file, one not to be read)."""
    try:
        with open(ngc_path, "r", encoding="utf-8", errors="replace") as handle:
            for _ in range(HEADER_LINES):
                line = handle.readline()
                if not line:
                    break
                match = _FILE_COMMENT.match(line)
                if match:
                    return os.path.basename(match.group("name"))
    except OSError:
        return ""
    return ""


def program_json_of(ngc_path: str, programs_dir: str) -> str:
    """The program a generated .ngc came from: the JSON its header names, in
    ``programs_dir``; "" when it names none or that one is not there."""
    name = program_file_named_in(ngc_path) if ngc_path else ""
    if not name.lower().endswith(".json") or not programs_dir:
        return ""
    path = os.path.join(os.path.abspath(programs_dir), name)
    return path if os.path.isfile(path) else ""
