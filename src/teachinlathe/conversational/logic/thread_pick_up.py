"""Picking up a thread already cut, for a Thread Repair: the threading tool's
tip put in the middle of its groove, the spindle stopped, its Z and the
spindle's angle past the index kept (ThreadReference) - with the tool the
operation cuts with loaded, so that Z is that tool's tip."""

from enum import Enum
from typing import Optional, Union

from teachinlathe.conversational.model.data_types import ThreadReference


class PickUpRefusal(Enum):
    """Why a thread cannot be picked up now."""
    #: the operation has no tool chosen
    NO_TOOL = "no_tool"
    #: the current loaded tool is not the operation's
    WRONG_TOOL = "wrong_tool"
    #: the spindle turns
    SPINDLE_TURNING = "spindle_turning"
    #: no index seen yet: the spindle's angle means nothing
    ANGLE_NOT_REFERENCED = "angle_not_referenced"


def pick_up(tool_no: int, loaded_tool: int, spindle_turning: bool, angle_referenced: bool,
            z: float, spindle_angle: float) -> Union[ThreadReference, PickUpRefusal]:
    """Where the thread is picked up - the tip at ``z`` (work coordinates),
    the spindle ``spindle_angle`` past its index - for an operation that cuts
    with T``tool_no`` (0: none chosen); or why it cannot be, ``loaded_tool``
    the current loaded tool."""
    refusal = pick_up_refusal(tool_no, loaded_tool, spindle_turning, angle_referenced)
    if refusal is not None:
        return refusal
    return ThreadReference(z=float(z), spindle_angle=float(spindle_angle) % 360.0, tool_no=int(tool_no))


def pick_up_refusal(tool_no: int, loaded_tool: int, spindle_turning: bool,
                    angle_referenced: bool) -> Optional[PickUpRefusal]:
    """Why a thread cannot be picked up now; None when it can."""
    if not tool_no:
        return PickUpRefusal.NO_TOOL
    if int(loaded_tool or 0) != int(tool_no):
        return PickUpRefusal.WRONG_TOOL
    if spindle_turning:
        return PickUpRefusal.SPINDLE_TURNING
    if not angle_referenced:
        return PickUpRefusal.ANGLE_NOT_REFERENCED
    return None
