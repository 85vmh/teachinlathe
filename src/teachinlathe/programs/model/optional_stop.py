"""Optional Stop (M1): off, on for the next M1 only, or on.

LinuxCNC knows Optional Stop only on or off. ONCE is on until the program
has left an M1 - Cycle Start at the stop -, then off. A tap goes between OFF
and ONCE (ON goes OFF); holding the button makes it ON, which stays on.
"""

from __future__ import annotations

from enum import Enum


class OptionalStop(Enum):
    OFF = 0
    #: on for the next M1 the program stops at, then OFF
    ONCE = 1
    ON = 2

    @property
    def stops(self) -> bool:
        """Whether an M1 stops the program: LinuxCNC's Optional Stop."""
        return self is not OptionalStop.OFF

    def tapped(self) -> "OptionalStop":
        """What a tap on the button makes it: OFF goes ONCE, ONCE and ON go OFF."""
        return OptionalStop.ONCE if self is OptionalStop.OFF else OptionalStop.OFF

    def after_m1(self) -> "OptionalStop":
        """What it is once the program has left an M1: ONCE is spent."""
        return OptionalStop.OFF if self is OptionalStop.ONCE else self
