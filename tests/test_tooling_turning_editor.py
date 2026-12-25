"""Tests for the turning-tool editor: the angle rules, the insert catalogue,
the editor's view model and the tab's navigation around it."""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from PyQt6.QtCore import QCoreApplication  # noqa: E402

from teachinlathe.tooling.model import insert_catalog, tool_angles  # noqa: E402
from teachinlathe.tooling.model.data_types import (  # noqa: E402
    CuttingToolType, InsertSpec, SpindleDirection, TurningTool,
)
from teachinlathe.core.lathe_tool_extras_data_source import CUTTING_TOOLS_FILE  # noqa: E402
from tool_library_fakes import tool_library, touch_off  # noqa: E402
from teachinlathe.ui.tabs.tool_library.ToolsTabViewModel import (  # noqa: E402
    HeaderAction, ToolsTabViewModel,
)
from teachinlathe.ui.tabs.tool_library.TurningToolEditorViewModel import (  # noqa: E402
    TURNING_ORIENTATIONS, TurningToolEditorViewModel, new_turning_tool,
)


@pytest.fixture(scope="session")
def qt_app():
    return QCoreApplication.instance() or QCoreApplication([])


# ── Angles ──────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("corner, orientation, front, back", [
    (80, 2, 95, 5),         # CCMT, 5 at the back: the example the rule was given with
    (55, 2, 93, 32),        # DCMT in a 93 degree holder
    (35, 3, 140, 5),        # VBMT in a corner
    (35, 6, 72.5, 72.5),    # VBMT held neutral
    (80, 8, 95, 5),
])
def test_back_angle_follows_front(corner, orientation, front, back):
    assert tool_angles.complementary_angle(front, corner, orientation) == pytest.approx(back)
    assert tool_angles.complementary_angle(back, corner, orientation) == pytest.approx(front)


def test_angles_are_clamped_to_what_fits():
    assert tool_angles.complementary_angle(120, 80, 2) == 0
    assert tool_angles.complementary_angle(-3, 80, 2) == 100
    assert tool_angles.clamp_angle(150, 80, 2) == 100


def test_round_inserts_and_undirected_orientations_are_not_coupled():
    assert tool_angles.complementary_angle(5, None, 2) is None
    for orientation in (5, 9):
        assert tool_angles.complementary_angle(5, 80, orientation) is None
        assert tool_angles.insert_rotation(orientation, 5, 5, 0) == 0


@pytest.mark.parametrize("orientation, tip", [
    (1, 45), (2, 135), (3, 225), (4, 315), (6, 90), (8, 270), (7, 180),
])
def test_an_80_degree_insert_points_where_the_picture_does(orientation, tip):
    """With 5 at the back an 80 degree corner puts the tip on the diagonal the
    orientation picture shows; held square, for 6, 7 and 8, on the axis."""
    front, back = (95, 5) if orientation <= 4 else (50, 50)
    assert tool_angles.insert_rotation(orientation, front, back, 0) == pytest.approx(tip)


def test_edges_leave_their_axes_by_the_angles():
    geometry = tool_angles.edge_geometry(2, 93, 32)
    # Front from the Z axis on the left, back from the Z axis on the right,
    # both turning into the body (down).
    assert geometry.front_ray == 180 and geometry.front_edge == pytest.approx(273)
    assert geometry.back_ray == 0 and geometry.back_edge == pytest.approx(328)


# ── Insert catalogue ────────────────────────────────────────────────────────


def test_corner_angles_come_from_the_drawn_outline():
    angles = {family: insert_catalog.corner_angle(InsertSpec(family.lower(), "", ""))
              for family in insert_catalog.families()}
    assert angles == {"CCMT": 80, "DCMT": 55, "VBMT": 35, "TCMT": 60,
                      "WNMG": 80, "SNMG": 90, "RCMT": None}


def test_spec_round_trips_through_the_catalogue():
    spec = insert_catalog.make_spec("DCMT", 1, 0.8)
    assert spec == InsertSpec("d", "11", "08")      # stored by its shape letter
    assert insert_catalog.family_of(spec) == "DCMT"
    # as tools were stored before: by the whole family
    assert insert_catalog.family_of(InsertSpec("dcmt", "11", "08")) == "DCMT"
    assert insert_catalog.size_index_of(spec) == 1
    assert insert_catalog.nose_radius_of(spec) == 0.8


def test_spec_lookup_ignores_case_and_falls_back():
    assert insert_catalog.family_of(InsertSpec("CcMt", "09", "04")) == "CCMT"
    # what the catalogue does not know stands for C 06 04 (DEFAULT_INSERT)
    assert insert_catalog.family_of(InsertSpec("xyz", "", "")) == "CCMT"
    assert insert_catalog.size_codes("CCMT")[insert_catalog.size_index_of(InsertSpec("ccmt", "99", "04"))] == "06"
    assert insert_catalog.size_codes("DCMT")[insert_catalog.size_index_of(InsertSpec("d", "99", "04"))] == "07"
    assert insert_catalog.nose_radius_of(InsertSpec("c", "06", "zz")) == 0.4


# ── Editor ──────────────────────────────────────────────────────────────────


def _editor(**fields):
    tool = TurningTool(cutting_tool_id=7, insert=InsertSpec("ccmt", "09", "04"),
                       orientation=2, front_angle=5, back_angle=5)
    for name, value in fields.items():
        setattr(tool, name, value)
    return TurningToolEditorViewModel(tool, is_new=False)


def test_editor_titles(qt_app):
    assert _editor().title == "Edit Turning Tool #7"
    assert TurningToolEditorViewModel(new_turning_tool(3), is_new=True).title == "New Turning Tool"


def test_new_tool_starts_consistent(qt_app):
    tool = new_turning_tool(3)
    corner = insert_catalog.corner_angle(tool.insert)
    assert tool.front_angle + corner + tool.back_angle == pytest.approx(180)


def test_editor_couples_the_angles(qt_app):
    editor = _editor()
    editor.setFrontAngle(92)
    assert editor.backAngle == pytest.approx(8)
    editor.setBackAngle(9)
    assert editor.frontAngle == pytest.approx(91)


def test_changing_the_family_starts_from_its_usual_front_and_recomputes_back(qt_app):
    editor = _editor()
    editor.setFamily(insert_catalog.families().index("DCMT"))     # a 93 degree holder
    assert (editor.frontAngle, editor.backAngle) == (93, 32)
    editor.setOrientation(6)
    assert (editor.frontAngle, editor.backAngle) == (62.5, 62.5)


def test_family_change_keeps_the_nearest_size(qt_app):
    editor = _editor(insert=InsertSpec("ccmt", "16", "04"))      # IC 15.875
    editor.setFamily(insert_catalog.families().index("VBMT"))      # up to 12.7
    assert editor.sizeCodes == ["08", "11", "16", "22"] and editor.sizeIndex == 3
    assert editor.result().insert == InsertSpec("v", "22", "04")
    editor.setSize(0)                                              # VBMT 08: IC 4.76
    editor.setFamily(insert_catalog.families().index("CCMT"))
    assert editor.result().insert == InsertSpec("c", "04", "04")


def test_round_insert_leaves_angles_independent(qt_app):
    editor = _editor()
    editor.setFamily(insert_catalog.families().index("RCMT"))
    assert not editor.anglesCoupled
    editor.setFrontAngle(12)
    editor.setBackAngle(40)
    assert (editor.frontAngle, editor.backAngle) == (12, 40)


def test_inconsistent_stored_angles_are_fixed_on_open(qt_app):
    """5 + 80 + 5 is not 180: the back angle is kept, the front fits it - or,
    held square, both are what the corner leaves."""
    assert (_editor().frontAngle, _editor().backAngle) == (95, 5)
    editor = _editor(orientation=6)
    assert (editor.frontAngle, editor.backAngle) == (50, 50)


def test_only_turning_orientations_are_taken(qt_app):
    editor = _editor()
    editor.setOrientation(5)
    assert editor.orientation == 2
    assert editor.allowedOrientations == TURNING_ORIENTATIONS


def test_editor_works_on_a_copy(qt_app):
    tool = TurningTool(cutting_tool_id=1, insert=InsertSpec("ccmt", "06", "02"),
                       orientation=2, front_angle=5, back_angle=5)
    editor = TurningToolEditorViewModel(tool, is_new=False)
    editor.setFrontAngle(1)
    editor.setClockwise(True)
    assert tool.front_angle == 5 and tool.spindle_direction is SpindleDirection.M4
    assert editor.result().spindle_direction is SpindleDirection.M3


# ── Tab navigation and saving ───────────────────────────────────────────────


def _saved_tools(tmp_path):
    return json.loads((tmp_path / CUTTING_TOOLS_FILE).read_text(encoding="utf-8"))


def test_edit_save_writes_and_closes(qt_app, tmp_path):
    tab = ToolsTabViewModel(repository=tool_library(tmp_path))
    tab.editCuttingTool(1)
    assert tab.getHeaderState()["title"] == "Edit Turning Tool #1"
    tab.editor.setFrontAngle(92)
    tab.triggerHeaderAction(HeaderAction.SAVE.value)

    assert tab.editor is None and tab.getHeaderState() == {}
    saved = next(t for t in _saved_tools(tmp_path) if t["cutting_tool_id"] == 1)
    assert (saved["front_angle"], saved["back_angle"]) == (92, 8)


def test_back_discards(qt_app, tmp_path):
    tab = ToolsTabViewModel(repository=tool_library(tmp_path))
    before = _saved_tools(tmp_path)
    tab.addCuttingTool(CuttingToolType.TURNING.value)
    tab.editor.setFrontAngle(1)
    tab.triggerHeaderAction(HeaderAction.BACK.value)
    assert tab.editor is None
    assert _saved_tools(tmp_path) == before


def test_add_save_appends_a_new_tool(qt_app, tmp_path):
    store = tool_library(tmp_path)
    tab = ToolsTabViewModel(repository=store)
    new_id = store.next_cutting_tool_id()
    turning_before = len(store.tools_of(CuttingToolType.TURNING))
    tab.addCuttingTool(CuttingToolType.TURNING.value)
    assert tab.getHeaderState()["title"] == "New Turning Tool"
    tab.triggerHeaderAction(HeaderAction.SAVE.value)

    reloaded = tool_library(tmp_path)
    assert reloaded.find_tool(new_id).tool_type is CuttingToolType.TURNING
    assert len(reloaded.tools_of(CuttingToolType.TURNING)) == turning_before + 1
    header = tab.cuttingToolsModel.categoryRow(CuttingToolType.TURNING)
    assert header.count == turning_before + 1


def test_an_unknown_tool_opens_no_editor(qt_app, tmp_path):
    store = tool_library(tmp_path)
    tab = ToolsTabViewModel(repository=store)
    tab.editCuttingTool(999)
    assert tab.editor is None
    tab.editCuttingTool(store.tools_of(CuttingToolType.BORING)[0].cutting_tool_id)
    assert tab.editor is not None and tab.editor.toolType == "boring"


# ── One tool, one holder ────────────────────────────────────────────────────


def test_mounting_a_tool_moves_it_out_of_its_old_holder(tmp_path):
    old = next(h for h in tool_library(tmp_path).holders if h.has_tool)
    touch_off(tmp_path, old.tool_holder_id, 1.5, -2.25)
    store = tool_library(tmp_path)
    old = store.find_holder(old.tool_holder_id)
    assert old.is_ready
    empty = next(h for h in store.holders if not h.has_tool)
    tool_id = old.cutting_tool_id

    store.mount(empty.tool_holder_id, tool_id)

    reloaded = tool_library(tmp_path)
    assert reloaded.find_holder(empty.tool_holder_id).cutting_tool_id == tool_id
    moved_from = reloaded.find_holder(old.tool_holder_id)
    assert not moved_from.has_tool and not moved_from.is_ready
    assert [h.tool_holder_id for h in reloaded.holders
            if h.cutting_tool_id == tool_id] == [empty.tool_holder_id]
