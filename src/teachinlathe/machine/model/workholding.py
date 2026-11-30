"""What holds the work: the spindle nose, a chuck, a collet - each with the
most it may turn at, how far towards the spindle the tool may go (Z-minus,
machine coordinates) and, optionally, the angle the spindle stops at.

One of them is the current workholding: its Z-minus is the chuck limit the
machine is held to. The spindle nose (SPINDLE_NOSE_ID) is always there and
cannot be removed; it starts with the machine's own maximum RPM and Z-minus.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import List, Optional

SPINDLE_NOSE_ID = 0
SPINDLE_NOSE_NAME = "Spindle Nose"
#: The longest name a workholding may have.
NAME_MAX_LENGTH = 40


@dataclass(frozen=True)
class Workholding:
    id: int
    name: str
    max_rpm: int
    z_minus: float
    #: The angle the spindle stops at, degrees; None when it has none.
    stop_angle: Optional[float] = None
    #: Whether the spindle stops oriented at stop_angle (only with one).
    orient_on_stop: bool = False

    @property
    def removable(self) -> bool:
        return self.id != SPINDLE_NOSE_ID

    @property
    def orients_on_stop(self) -> bool:
        """Whether the spindle is to stop oriented: asked for, and an angle to
        stop at."""
        return self.orient_on_stop and self.stop_angle is not None


def spindle_nose(max_rpm: int, z_minus: float) -> Workholding:
    return Workholding(SPINDLE_NOSE_ID, SPINDLE_NOSE_NAME, int(max_rpm), float(z_minus))


@dataclass(frozen=True)
class Workholdings:
    """All of them, in the order they are listed, and which is current."""

    items: tuple
    current_id: int = SPINDLE_NOSE_ID

    def find(self, workholding_id: int) -> Optional[Workholding]:
        return next((w for w in self.items if w.id == workholding_id), None)

    @property
    def current(self) -> Workholding:
        return self.find(self.current_id) or self.items[0]

    @property
    def current_index(self) -> int:
        """Where the current one is in the list."""
        return next((i for i, w in enumerate(self.items) if w.id == self.current_id), 0)

    def next_id(self) -> int:
        return max((w.id for w in self.items), default=SPINDLE_NOSE_ID) + 1

    def added(self, workholding: Workholding) -> "Workholdings":
        return replace(self, items=self.items + (workholding,))

    def removed(self, workholding_id: int) -> "Workholdings":
        """Without it - the spindle nose and the current one stay."""
        if workholding_id in (SPINDLE_NOSE_ID, self.current_id):
            return self
        return replace(self, items=tuple(w for w in self.items if w.id != workholding_id))

    def changed(self, workholding_id: int, **fields) -> "Workholdings":
        return replace(self, items=tuple(replace(w, **fields) if w.id == workholding_id else w
                                         for w in self.items))

    def selected(self, workholding_id: int) -> "Workholdings":
        if self.find(workholding_id) is None:
            return self
        return replace(self, current_id=workholding_id)


def with_spindle_nose(items: List[Workholding], current_id: int,
                      default_nose: Workholding) -> Workholdings:
    """What was stored, made whole: the spindle nose first (the default one
    when it was not stored), ids unique, the current one of them."""
    seen = set()
    unique = []
    for w in items:
        if w.id not in seen:
            seen.add(w.id)
            unique.append(w)
    nose = next((w for w in unique if w.id == SPINDLE_NOSE_ID), default_nose)
    rest = [w for w in unique if w.id != SPINDLE_NOSE_ID]
    result = Workholdings(tuple([nose] + rest), current_id)
    if result.find(current_id) is None:
        result = replace(result, current_id=SPINDLE_NOSE_ID)
    return result
