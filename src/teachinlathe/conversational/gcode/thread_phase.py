"""The spindle angle a G33 starts at for its tool to go into a thread already
cut - a Thread Repair's - from where that thread was picked up.

LinuxCNC's G33 waits for the spindle's index, then for ``D`` degrees more,
and from there goes ``K`` along its path a turn; the turns are counted the way
the spindle turns (tpGetSignedSpindlePosition: an M4 spindle's encoder going
back counts forward). Chained G33s go on from where the one before left off.

The thread was picked up with the spindle stopped: the tool's tip in the
middle of its groove at ``Zm``, the spindle ``θm`` past its index (the
encoder's angle). Turned on from there the way the cut goes, the groove in
front of the tool moves along Z as the cut does, a lead a turn:

    τm = θm (M3), 360 - θm (M4)        the turn from the index to the pick-up
    groove(τ) = Zm + zdir·L·(τ - τm)/360   (mod L)
    tool(τ)   = zStart + zdir·L·(τ - D)/360

and the two are the same when

    D = τm + zdir·(zStart - Zm)·360/L   (mod 360).

A chain that starts with a move in along X alone (the entry taper's first
G33, ``lead_in_revs`` turns long) goes along Z only after it: D is that much
earlier. A taper goes a lead a turn along Z (taper_pitch), as the straight
cut does, so it changes nothing.
"""

from teachinlathe.conversational.model.data_types import ThreadReference
from teachinlathe.tooling.model.data_types import SpindleDirection

FULL_TURN = 360.0


def repair_start_angle(reference: ThreadReference, z_start: float, lead: float, z_direction: float,
                       spindle_direction: SpindleDirection, lead_in_revs: float = 0.0) -> float:
    """The D, degrees in [0, 360), of a G33 chain that starts at ``z_start``
    going ``z_direction`` (-1 toward the chuck, +1 away) ``lead`` mm a turn,
    for it to cut the groove picked up at ``reference``; ``lead_in_revs`` the
    turns the chain goes before it moves along Z."""
    if lead <= 0:
        raise ValueError("the lead must be > 0")
    angle = float(reference.spindle_angle) % FULL_TURN
    picked_up_turn = angle if spindle_direction == SpindleDirection.M3 else (FULL_TURN - angle) % FULL_TURN
    zdir = -1.0 if z_direction < 0 else 1.0
    d = picked_up_turn + zdir * (float(z_start) - float(reference.z)) * FULL_TURN / float(lead)
    d -= FULL_TURN * float(lead_in_revs)
    d %= FULL_TURN
    # 359.9999999 written as 360.000 would be a full turn late
    return 0.0 if d >= FULL_TURN - 1e-6 else d
