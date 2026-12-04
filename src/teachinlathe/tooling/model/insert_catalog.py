"""The ISO inserts the tool editor offers, and how an InsertSpec reads them.

The catalogue itself is the one the backplot draws from,
``tooling/model/inserts.py`` - families, sizes and nose radii -
which ``tests/test_inserts.py`` keeps in step with the QML drawing. This only
translates between it and the codes stored in cutting_tools.json: "ccmt",
"06", "04".
"""

from __future__ import annotations

from typing import List, Optional

from teachinlathe.tooling.model.data_types import InsertSpec
from teachinlathe.tooling.model.inserts import FAMILIES, NOSE_RADII, Insert

#: Corner angles are read off the drawn outline; the trigon's comes out a
#: hair under 80 degrees from its approximated flank radius.
_ANGLE_DECIMALS = 1


def families() -> List[str]:
    return list(FAMILIES)


#: The insert a new tool starts with, and what a stored code the catalogue
#: does not know stands for: a C(80°) 06xx04.
DEFAULT_INSERT = InsertSpec("c", "06", "04")

#: What a title prints in the thickness code's place: the shape letter alone
#: does not say it (a C is a CCMT 06 02 or a CNMG 06 04).
UNKNOWN_THICKNESS = "xx"


def shape_of(family: str) -> str:
    """The ISO shape letter of a catalogue family: "C" for CCMT."""
    return FAMILIES[family]["shape"]


def _family_named(geometry: str) -> Optional[str]:
    """The family a stored code names: "c" or "ccmt" is CCMT; None for one
    the catalogue does not know."""
    geometry = geometry.upper()
    if geometry in FAMILIES:
        return geometry
    return next((family for family in FAMILIES if shape_of(family) == geometry), None)


def family_of(spec: InsertSpec) -> str:
    """The catalogue family a spec names - by its shape letter, "c", as a
    tool is stored now, or by its whole family, "ccmt", as the tools stored
    before were - or DEFAULT_INSERT's if it names none the catalogue knows."""
    return _family_named(spec.geometry) or _family_named(DEFAULT_INSERT.geometry)


def _shape_angle(family: str) -> Optional[int]:
    """The corner angle a shape is named by - 80 for C, the drawn outline's
    rounded (the trigon's comes out a hair under) - None for the round one."""
    angle = Insert(family, 0, 0.0).corner_angle
    return None if angle is None else round(angle)


def shape_label(family: str) -> str:
    """A shape as the editor offers it: "C (80°)", "R (round)"."""
    angle = _shape_angle(family)
    return f"{shape_of(family)} ({'round' if angle is None else f'{angle}°'})"


def shape_labels() -> List[str]:
    return [shape_label(family) for family in FAMILIES]


def shape_title(family: str) -> str:
    """A shape as a tool's title has it: "C(80°)", "R"."""
    angle = _shape_angle(family)
    return shape_of(family) if angle is None else f"{shape_of(family)}({angle}°)"


def geometry_code(geometry: str) -> str:
    """An insert's code as it is stored now, its shape letter: "c" for "ccmt"
    (as tools were stored before) and "c" alike; any other code (a threading
    insert's) as it is."""
    upper = (geometry or "").upper()
    if upper in FAMILIES:
        return shape_of(upper).lower()
    return geometry


def size_codes(family: str) -> List[str]:
    return list(FAMILIES[family]["codes"])


def nearest_size_index(family: str, ic: float) -> int:
    """The size of ``family`` nearest an inscribed circle of ``ic`` mm."""
    sizes = FAMILIES[family]["ic"]
    return min(range(len(sizes)), key=lambda index: abs(sizes[index] - ic))


def size_index_of(spec: InsertSpec) -> int:
    """The spec's size in its family's list; for a code the family does not
    have, the size nearest DEFAULT_INSERT's."""
    family = family_of(spec)
    codes = size_codes(family)
    if spec.size in codes:
        return codes.index(spec.size)
    default_family = family_of(DEFAULT_INSERT)
    default_ic = FAMILIES[default_family]["ic"][size_codes(default_family).index(DEFAULT_INSERT.size)]
    return nearest_size_index(family, default_ic)


#: What ISO prints in the corner-radius place of a round insert.
ROUND_CORNER_CODE = "M0"


def nose_radii() -> List[float]:
    return list(NOSE_RADII)


def nose_radius_code(radius_mm: float) -> str:
    """ISO nose-radius code: 0.4 mm is "04"."""
    return f"{round(radius_mm * 10):02d}"


def nose_radius_codes() -> List[str]:
    return [nose_radius_code(r) for r in NOSE_RADII]


def nose_radius_of(spec: InsertSpec) -> float:
    """The spec's nose radius in mm; DEFAULT_INSERT's for a code that is no number."""
    try:
        return int(spec.radius) / 10.0
    except ValueError:
        return int(DEFAULT_INSERT.radius) / 10.0


def make_spec(family: str, size_index: int, radius_mm: float) -> InsertSpec:
    codes = size_codes(family)
    size_index = max(0, min(size_index, len(codes) - 1))
    return InsertSpec(geometry=shape_of(family).lower(), size=codes[size_index],
                      radius=nose_radius_code(radius_mm))


def insert_for(spec: InsertSpec) -> Insert:
    return Insert(family_of(spec), size_index_of(spec), nose_radius_of(spec))


#: The insert drawings that share one scale are scaled to fit, at any turn.
#: Not the catalogue's biggest - VBMT 22 would leave the small ones a few
#: pixels - so the rare bigger inserts run past the frame.
SCALE_REFERENCE = ("VBMT", "16")


def scale_reach_mm() -> float:
    """How far SCALE_REFERENCE reaches from its centre, sharp corners, in mm."""
    family, code = SCALE_REFERENCE
    return Insert(family, size_codes(family).index(code), 0.0).max_radius()


def corner_angle(spec: InsertSpec) -> Optional[float]:
    """The insert's included angle at the cutting corner; None when round."""
    angle = insert_for(spec).corner_angle
    return None if angle is None else round(angle, _ANGLE_DECIMALS)