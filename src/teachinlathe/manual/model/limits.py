"""The limits the operator sets on the Manual Turning tab - the four tool
limits and the tailstock's - and the status each is in.

A tool limit is in the current loaded tool's coordinates: there is none
without the tool's offset on its axis, and it moves on the machine with that
offset. The tailstock's is the machine's (G53) and stays where it is.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Dict, Optional, Tuple

from teachinlathe.core.positions_repository import Axis


class LimitStatus(Enum):
    ENABLED = 0
    DISABLED = 1
    #: On, but not on the machine yet: the axis is past it.
    PENDING = 2
    #: On, and the axis is on it.
    REACHED = 3


class LimitKind(Enum):
    X_MINUS = 0
    X_PLUS = 1
    Z_MINUS = 2
    Z_PLUS = 3
    TAILSTOCK = 4

    @property
    def axis(self) -> Axis:
        return LIMIT_AXIS[self]

    @property
    def is_tool_limit(self) -> bool:
        return self is not LimitKind.TAILSTOCK


#: The axis each limit is on.
LIMIT_AXIS: Dict[LimitKind, Axis] = {
    LimitKind.X_MINUS: Axis.X,
    LimitKind.X_PLUS: Axis.X,
    LimitKind.Z_MINUS: Axis.Z,
    LimitKind.Z_PLUS: Axis.Z,
    LimitKind.TAILSTOCK: Axis.Z,
}

#: The tool limits along each axis.
TOOL_LIMITS: Dict[Axis, Tuple[LimitKind, ...]] = {
    Axis.X: (LimitKind.X_MINUS, LimitKind.X_PLUS),
    Axis.Z: (LimitKind.Z_MINUS, LimitKind.Z_PLUS),
}

#: The lathe's axes, as the limits have them.
LATHE_AXES: Tuple[Axis, ...] = (Axis.X, Axis.Z)


@dataclass
class LimitState:
    """One limit on the screen: its value (None until taught or typed, in the
    tool's coordinates for a tool limit - X a diameter -, the machine's for
    the tailstock), its status, and whether it can be turned on yet."""

    value: Optional[float] = None
    status: LimitStatus = LimitStatus.DISABLED
    toggle_enabled: bool = False

    @property
    def on(self) -> bool:
        return self.status is not LimitStatus.DISABLED
