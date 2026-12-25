from teachinlathe.conversational.model.data_types import InspectPosition, M1Parameters

from ..config import fmt


def _inspect_position(m1_params: M1Parameters) -> InspectPosition:
    raw = m1_params.inspect_position
    # its value: G28 / G30 as PredefinedPosition has them too
    try:
        return InspectPosition(str(getattr(raw, "value", raw)).upper())
    except ValueError:
        return InspectPosition.G28


def inspect_position_int(m1_params: M1Parameters) -> int:
    """M1's P: 0 to stay where the tool is, 1 for G28, 2 for G30 - what the
    remap of M1 (subroutines/m1_remap.ngc) takes."""
    pos = _inspect_position(m1_params)
    return {InspectPosition.IN_PLACE: 0, InspectPosition.G28: 1, InspectPosition.G30: 2}[pos]


_M1_COMMENTS = {
    0: "Pause and stay there",
    1: "Pause and move to G28",
    2: "Pause and move to G30",
}


def m1_gcode(prefix: str, m1_params: M1Parameters, clearance=None, x_first: bool = True) -> str:
    """M1 P<where the tool waits>, and what it does as a comment, at a point
    the operator may Pause to Inspect. M1 is remapped (subroutines/m1_remap.ngc):
    with Optional Stop on, it always stops the spindle and waits there; after
    cycle start it starts the spindle again as it was, goes back to where the tool
    was and stops once more (M0), so the operator sees it there before going on.

    ``clearance``, (x - a diameter -, z), with the tool waiting at G28 / G30:
    the operation's clearance point, which the remap takes the tool out to
    first - along X first, then Z, ``x_first``, else the other way - and in
    from again the same way, only when it stops: Q and R, and L."""
    p = inspect_position_int(m1_params)
    if clearance is None or p == 0:
        return f"{prefix}M1 P{p} ({_M1_COMMENTS[p]})"
    x, z = clearance
    return (f"{prefix}M1 P{p} Q{fmt(x)} R{fmt(z)} L{0 if x_first else 1} "
            f"({_M1_COMMENTS[p]}, out by the clearance point)")
