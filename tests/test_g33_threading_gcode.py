import importlib.util
import sys
import types
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from teachinlathe.conversational.model.data_types import (  # noqa: E402
    G33Threading,
    M1Parameters,
    PredefinedPosition,
    SpindleMode,
    SpeedsAndFeeds,
    ThreadLocation,
)
from teachinlathe.tooling.model.data_types import SpindleDirection  # noqa: E402

BASE = SRC / "teachinlathe" / "conversational" / "gcode"


def _load_g33_threading_module():
    for name in ["g33test", "g33test.helpers", "g33test.operations"]:
        package = types.ModuleType(name)
        package.__path__ = []
        sys.modules[name] = package

    for fullname, path in [
        ("g33test.config", BASE / "config.py"),
        ("g33test.helpers.utils", BASE / "helpers" / "utils.py"),
        ("g33test.helpers.m1", BASE / "helpers" / "m1.py"),
        ("g33test.helpers.spindle", BASE / "helpers" / "spindle.py"),
        ("g33test.toolpath", BASE / "toolpath.py"),
        ("g33test.operations.g33_threading", BASE / "operations" / "g33_threading.py"),
    ]:
        spec = importlib.util.spec_from_file_location(fullname, path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[fullname] = module
        spec.loader.exec_module(module)

    return sys.modules["g33test.operations.g33_threading"].generate_g33_threading_gcode


def _op(**overrides):
    values = {
        "order": 1,
        "type": "g33Threading",
        "generate_gcode": True,
        "is_optional_block": False,
        "speedsAndFeeds": SpeedsAndFeeds(direction=SpindleDirection.M4, mode=SpindleMode.RPM, rpm_value=500),
        "location": ThreadLocation.OD,
        "pitch": 1.5,
        "starts": 1,
        "major_diameter": 20.0,
        "minor_diameter": 18.0,
        "z_start": 0.0,
        "z_end": -12.0,
        "initial_doc": 1.0,
        "tool_clearance": 0.5,
        "spring_passes": 0,
        "minimum_radial_increment": 0.0,
        "compound_angle": 0.0,
        "m1Parameters": M1Parameters(
            include_m1=False,
            inspect_position=PredefinedPosition.G28,
        ),
    }
    values.update(overrides)
    return G33Threading(**values)


def test_g33_threading_generator_emits_basic_pass_geometry():
    generate_g33_threading_gcode = _load_g33_threading_module()
    lines = generate_g33_threading_gcode(_op())

    assert lines == [
        "G97 M4 S500",
        "(roughing pass #1)",
        "G0 X21.000",
        "G0 Z0.000",
        "G0 X18.000",
        "G33 Z-12.000 K1.500 D0.000",
        "G0 X21.000",
        "G0 Z0.000",
    ]


def test_g33_threading_generator_emits_m1_after_each_g33_for_each_start():
    generate_g33_threading_gcode = _load_g33_threading_module()
    lines = generate_g33_threading_gcode(
        _op(
            starts=2,
            initial_doc=1.0,
            m1Parameters=M1Parameters(
                include_m1=True,
                inspect_position=PredefinedPosition.G30,
            ),
        )
    )

    g33_lines = [line for line in lines if line.startswith("G33 ")]
    m1_lines = [line for line in lines if line.startswith("M1")]

    assert g33_lines == [
        "G33 Z-12.000 K3.000 D0.000",
        "G33 Z-12.000 K3.000 D180.000",
    ]
    assert m1_lines == [
        "M1 P2 (Pause and move to G30)",
        "M1 P2 (Pause and move to G30)",
    ]


def test_g33_threading_generator_completes_each_depth_before_next_pass():
    generate_g33_threading_gcode = _load_g33_threading_module()
    lines = generate_g33_threading_gcode(_op(starts=2, initial_doc=0.8))

    comments = [line for line in lines if line.startswith("(roughing ")]
    g33_lines = [line for line in lines if line.startswith("G33 ")]

    assert comments == [
        "(roughing pass #1, start #1)",
        "(roughing pass #1, start #2)",
        "(roughing pass #2, start #1)",
        "(roughing pass #2, start #2)",
    ]
    assert g33_lines == [
        "G33 Z-12.000 K3.000 D0.000",
        "G33 Z-12.000 K3.000 D180.000",
        "G33 Z-12.000 K3.000 D0.000",
        "G33 Z-12.000 K3.000 D180.000",
    ]


def _passes(lines):
    """The G-code of each pass: what follows each pass comment."""
    passes = []
    for line in lines:
        if line.startswith("(") and " pass #" in line:
            passes.append([])
        elif passes and line:
            passes[-1].append(line)
    return passes


def test_left_hand_internal_thread_inspects_from_thread_end_before_going_back_to_thread_start():
    generate_g33_threading_gcode = _load_g33_threading_module()
    lines = generate_g33_threading_gcode(_op(
        location=ThreadLocation.ID, major_diameter=20.0, minor_diameter=18.0,
        z_start=-12.0, z_end=0.0, initial_doc=0.6,
        m1Parameters=M1Parameters(include_m1=True, inspect_position=PredefinedPosition.G28),
    ))

    passes = _passes(lines)
    assert len(passes) == 3
    for index, moves in enumerate(passes):
        m1 = next(i for i, line in enumerate(moves) if line.startswith("M1 "))
        # out of the cut along X at Thread End, and the inspect from there
        assert moves[m1 - 2].startswith("G33 Z")
        assert moves[m1 - 1].startswith("G0 X")
        if index < len(passes) - 1:
            # back in to Thread Start only after it
            assert moves[m1 + 1].startswith("G0 Z-1")
        else:
            # the last pass is left at Thread End
            assert m1 == len(moves) - 1


def test_right_hand_internal_thread_inspects_from_thread_start():
    generate_g33_threading_gcode = _load_g33_threading_module()
    lines = generate_g33_threading_gcode(_op(
        location=ThreadLocation.ID, major_diameter=20.0, minor_diameter=18.0,
        initial_doc=0.6,
        m1Parameters=M1Parameters(include_m1=True, inspect_position=PredefinedPosition.G28),
    ))

    for moves in _passes(lines):
        m1 = next(i for i, line in enumerate(moves) if line.startswith("M1 "))
        assert moves[m1 - 2].startswith("G0 X")
        assert moves[m1 - 1].startswith("G0 Z")
        assert m1 == len(moves) - 1
