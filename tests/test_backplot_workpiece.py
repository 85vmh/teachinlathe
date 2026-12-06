"""Finding the conversational header of a generated G-code file: the program
its ``( File: ... )`` comment names, in the programs' folder.

The stock outline is the only thing on the backplot that cannot be recovered
from the program itself, so this lookup is what stands between the operator
and a plot with no bar on it. It fails quietly by design - a hand-written file
has no header and must still preview - which is exactly why the cases where it
should succeed are pinned down here.
"""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from teachinlathe.conversational.gcode import program_header  # noqa: E402
from teachinlathe.ui.tabs.programs.backplot import workpiece  # noqa: E402

HEADER = {"header": {"workpiece": {"material": "C45",
                                   "external_diameter": 40.0,
                                   "internal_diameter": 0.0,
                                   "stock_length": 120.0}}}


@pytest.fixture
def program(tmp_path):
    """A generated file and the conversational programs' folder, each where
    the INI puts it: ``<root>/ngc/`` and ``<root>/programs``."""
    ngc_dir = tmp_path / "ngc"
    ngc_dir.mkdir()
    json_dir = tmp_path / "programs"
    json_dir.mkdir()
    return ngc_dir, json_dir


def stock(gcode, json_dir):
    return workpiece.for_program(str(gcode), str(json_dir))


def write(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")


def test_found_by_the_header_comment(program):
    """The program's name, then its file: the file is what is looked for."""
    ngc_dir, json_dir = program
    gcode = ngc_dir / "Shaft_1.ngc"
    gcode.write_text("( Name: Shaft 1 )\n( File: shaft.json )\nG0 X0\n",
                     encoding="utf-8")
    write(json_dir / "shaft.json", HEADER)

    found = stock(gcode, json_dir)
    assert found["external_diameter"] == 40.0
    assert found["stock_length"] == 120.0


def test_a_comment_naming_a_path_is_taken_as_a_name(program):
    """Only the basename is used: the program is in the programs' folder."""
    ngc_dir, json_dir = program
    gcode = ngc_dir / "part.ngc"
    gcode.write_text("( File: /some/old/path/shaft.json )\n", encoding="utf-8")
    write(json_dir / "shaft.json", HEADER)

    assert stock(gcode, json_dir)["stock_length"] == 120.0


def test_stickout_stands_in_for_a_missing_stock_length(program):
    ngc_dir, json_dir = program
    gcode = ngc_dir / "part.ngc"
    gcode.write_text("( File: part.json )\nG0 X0\n", encoding="utf-8")
    write(json_dir / "part.json",
          {"header": {"workpiece": {"external_diameter": 40.0,
                                    "stickout_length": 55.0}}})

    assert stock(gcode, json_dir)["stock_length"] == 55.0


# ── the quiet failures, which must stay quiet ──────────────────────────────

def test_a_hand_written_file_has_no_workpiece(program):
    ngc_dir, json_dir = program
    gcode = ngc_dir / "byhand.ngc"
    gcode.write_text("G0 X0 Z0\nM2\n", encoding="utf-8")
    write(json_dir / "byhand.json", HEADER)
    assert stock(gcode, json_dir) == {}


def test_a_file_naming_a_program_not_there_has_no_workpiece(program):
    """A program deleted, or a file generated before File: the
    ( Program: Flansa_1.json ) of the old copies is not looked for."""
    ngc_dir, json_dir = program
    gcode = ngc_dir / "part.ngc"
    gcode.write_text("( Program: shaft.json )\n( File: gone.json )\n", encoding="utf-8")
    write(json_dir / "shaft.json", HEADER)
    assert stock(gcode, json_dir) == {}


def test_unreadable_json_is_not_an_error(program):
    ngc_dir, json_dir = program
    gcode = ngc_dir / "part.ngc"
    gcode.write_text("( File: part.json )\n", encoding="utf-8")
    (json_dir / "part.json").write_text("{ not json", encoding="utf-8")
    assert stock(gcode, json_dir) == {}


def test_json_without_a_workpiece_is_not_an_error(program):
    ngc_dir, json_dir = program
    gcode = ngc_dir / "part.ngc"
    gcode.write_text("( File: part.json )\n", encoding="utf-8")
    write(json_dir / "part.json", {"header": {}})
    assert stock(gcode, json_dir) == {}


def test_no_file_at_all(program):
    _ngc_dir, json_dir = program
    assert stock("", json_dir) == {}
    assert stock("/nonexistent/part.ngc", json_dir) == {}


def test_the_comment_is_only_looked_for_in_the_header(program):
    """A line that looks like the header comment, far enough down the file,
    is not one - the scan stops after HEADER_LINES."""
    ngc_dir, json_dir = program
    gcode = ngc_dir / "part.ngc"
    body = "G0 X0\n" * (program_header.HEADER_LINES + 5)
    gcode.write_text(body + "( File: shaft.json )\n", encoding="utf-8")
    write(json_dir / "shaft.json", HEADER)

    assert stock(gcode, json_dir) == {}
