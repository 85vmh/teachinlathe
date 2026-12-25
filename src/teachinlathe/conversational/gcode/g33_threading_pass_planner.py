"""A G33 thread's passes, as LinuxCNC's G76 makes them (interp_convert.cc,
convert_threading_cycle and threading_pass) - but worked out here, so the
passes are known and their number is ours.

Depths: pass i of N is ``H · (i/N)^(1/R)`` deep, N = ceil((H/J)^R) - R the
infeed's degression (2: the same area each pass, 1: the same depth). G76's
``J · n^(1/R)`` leaves the last pass what remains, a few hundredths at
times; here the first pass is no deeper than J and none is a sliver.

Along Z, at an infeed angle α (along the flank; none down the middle), a pass
``d`` deep is moved ``d·tan α`` toward Z End at its start and ends
``(H - d)·tan α`` before Z End: every pass as long, the deepest ending at
Z End exactly (G76's target_z).

Tapers (G76's L and E): over the entry taper's length the tool goes in the
whole thread height H, over the exit taper's out by as much, at every pass -
the slopes parallel, a shallow pass's starting in the air. A slope is cut at
``lead · hypot(E, H) / E`` a turn: LinuxCNC's K is along the path, and so Z
still goes a lead a turn (taper_pitch).
"""

import math
from dataclasses import dataclass
from typing import List, Optional, Union

from teachinlathe.conversational.model.data_types import (
    G33ThreadPassType, ThreadInfeed, ThreadLocation, ThreadTaper,
)


ThreadLocationInput = Union[ThreadLocation, str]

#: how much a pass count's quotient may be over a whole number by rounding
_COUNT_TOLERANCE = 1e-9


@dataclass(frozen=True)
class ThreadPass:
    """A pass: ``x`` its diameter, ``zStart`` / ``zEnd`` where it starts and
    ends along Z - its tapers included - ``pitch`` the lead along Z.
    ``xTaper``: the diameter a taper starts at (entry) and ends at (exit),
    the thread height out of the pass; ``entryLength`` / ``exitLength`` the
    tapers' lengths along Z (0: none) and ``entryPitch`` / ``exitPitch`` the
    K they are cut at."""
    index: int
    type: G33ThreadPassType
    radialDepth: float
    radialIncrement: float
    x: float
    zOffset: float
    zStart: float
    zEnd: float
    pitch: float
    xTaper: float
    entryLength: float
    exitLength: float
    entryPitch: float
    exitPitch: float


def _coerce_thread_location(value: ThreadLocationInput) -> ThreadLocation:
    if isinstance(value, ThreadLocation):
        return value

    raw = str(value or "").strip().upper()
    if raw == "OD":
        return ThreadLocation.OD
    if raw == "ID":
        return ThreadLocation.ID
    raise ValueError(f"Invalid threadLocation: {value!r}. Expected 'OD' or 'ID'.")


def _validate_inputs(
    zStart: float,
    zEnd: float,
    pitch: float,
    firstRadialDepth: float,
    finalRadialDepth: float,
    minimumRadialIncrement: float,
    springPasses: int,
    infeedAngleDegrees: float,
) -> None:
    if firstRadialDepth <= 0:
        raise ValueError("firstRadialDepth must be > 0")
    if finalRadialDepth <= 0:
        raise ValueError("finalRadialDepth must be > 0")
    if firstRadialDepth > finalRadialDepth:
        raise ValueError("firstRadialDepth must be <= finalRadialDepth")
    if springPasses < 0:
        raise ValueError("springPasses must be >= 0")
    if minimumRadialIncrement < 0:
        raise ValueError("minimumRadialIncrement must be >= 0")
    if zStart == zEnd:
        raise ValueError("zStart must not equal zEnd")
    if pitch <= 0:
        raise ValueError("pitch must be > 0")
    if infeedAngleDegrees < 0 or infeedAngleDegrees > 30:
        raise ValueError("infeedAngleDegrees must be between 0 and 30")


def roughing_pass_count(finalRadialDepth: float, firstRadialDepth: float,
                        infeed: ThreadInfeed = ThreadInfeed.CONSTANT_AREA) -> int:
    """How many passes take a thread ``finalRadialDepth`` deep, none deeper
    than ``firstRadialDepth`` at first: ceil((H/J)^R); 0 when either is not
    above zero. Spring passes not counted."""
    if finalRadialDepth <= 0 or firstRadialDepth <= 0:
        return 0
    quotient = (float(finalRadialDepth) / float(firstRadialDepth)) ** ThreadInfeed.of(infeed).degression
    return max(1, int(math.ceil(quotient - _COUNT_TOLERANCE)))


def taper_pitch(lead: float, length: float, thread_height: float) -> float:
    """The K a taper ``length`` long along Z and ``thread_height`` high
    (radial) is cut at for Z to go ``lead`` a turn; ``lead`` for none."""
    if length <= 0:
        return float(lead)
    return float(lead) * math.hypot(length, thread_height) / length


def plan_g33_threading_passes(
    *,
    xReference: float,
    zStart: float,
    zEnd: float,
    pitch: float,
    firstRadialDepth: float,
    finalRadialDepth: float,
    minimumRadialIncrement: float = 0.0,
    springPasses: int = 0,
    infeedAngleDegrees: float = 0.0,
    threadLocation: ThreadLocationInput = ThreadLocation.OD,
    infeed: ThreadInfeed = ThreadInfeed.CONSTANT_AREA,
    entryTaper: Optional[ThreadTaper] = None,
    exitTaper: Optional[ThreadTaper] = None,
) -> List[ThreadPass]:
    """The passes of a thread from ``zStart`` to ``zEnd``, ``pitch`` the
    lead, ``finalRadialDepth`` deep off ``xReference`` (the Major Ø OD, the
    Minor Ø ID). Geometry only: no G-code here."""
    xReference = float(xReference)
    zStart = float(zStart)
    zEnd = float(zEnd)
    pitch = float(pitch)
    firstRadialDepth = float(firstRadialDepth)
    finalRadialDepth = float(finalRadialDepth)
    minimumRadialIncrement = float(minimumRadialIncrement)
    springPasses = int(springPasses)
    infeedAngleDegrees = float(infeedAngleDegrees)
    location = _coerce_thread_location(threadLocation)
    infeed = ThreadInfeed.of(infeed)

    _validate_inputs(
        zStart=zStart,
        zEnd=zEnd,
        pitch=pitch,
        firstRadialDepth=firstRadialDepth,
        finalRadialDepth=finalRadialDepth,
        minimumRadialIncrement=minimumRadialIncrement,
        springPasses=springPasses,
        infeedAngleDegrees=infeedAngleDegrees,
    )

    if minimumRadialIncrement != 0.0:
        raise NotImplementedError("minimumRadialIncrement values above zero are not implemented yet")

    height = finalRadialDepth
    roughing_passes = roughing_pass_count(height, firstRadialDepth, infeed)
    degression = infeed.degression
    z_direction = -1.0 if zEnd < zStart else 1.0
    tan_infeed = math.tan(math.radians(infeedAngleDegrees)) if infeed is ThreadInfeed.CONSTANT_AREA else 0.0
    x_sign = -1.0 if location == ThreadLocation.OD else 1.0

    entry = (entryTaper or ThreadTaper()).length(height, pitch)
    exit_ = (exitTaper or ThreadTaper()).length(height, pitch)
    length = abs(zEnd - zStart) - height * tan_infeed
    if entry + exit_ > length + 1e-9:
        raise ValueError(f"the tapers ({entry + exit_:.3f} mm) are longer than the thread ({length:.3f} mm)")
    entry_pitch = taper_pitch(pitch, entry, height)
    exit_pitch = taper_pitch(pitch, exit_, height)

    def thread_pass(index, kind, radial_depth, radial_increment):
        x = xReference + x_sign * 2.0 * radial_depth
        return ThreadPass(
            index=index,
            type=kind,
            radialDepth=radial_depth,
            radialIncrement=radial_increment,
            x=x,
            zOffset=z_direction * radial_depth * tan_infeed,
            zStart=zStart + z_direction * radial_depth * tan_infeed,
            zEnd=zEnd - z_direction * (height - radial_depth) * tan_infeed,
            pitch=pitch,
            xTaper=x - x_sign * 2.0 * height,
            entryLength=entry,
            exitLength=exit_,
            entryPitch=entry_pitch,
            exitPitch=exit_pitch,
        )

    passes: List[ThreadPass] = []
    previous_depth = 0.0
    for i in range(1, roughing_passes + 1):
        radial_depth = height if i == roughing_passes else height * (i / roughing_passes) ** (1.0 / degression)
        passes.append(thread_pass(i, G33ThreadPassType.ROUGHING, radial_depth, radial_depth - previous_depth))
        previous_depth = radial_depth

    for offset in range(1, springPasses + 1):
        passes.append(thread_pass(offset, G33ThreadPassType.SPRING, height, 0.0))

    return passes
