from teachinlathe.conversational.model.data_types import BlendType, Parting

from ..helpers.spindle import build_feed_gcode, build_spindle_gcode
from ..toolpath import GcodeEmitter, OperationPreview
from .groove_common import blade_control, blade_width


def part_side_offset(tool) -> float:
    """How far along Z- the point blade ``tool`` (a MountedTool, or None) was
    touched off on is from its Z+ edge - the one on the part's side: 0 for
    its right corner, half its width for its middle, its width for its left
    corner. 0 for no blade."""
    return blade_width(tool) * (1 - blade_control(tool)) / 2.0


def parting_toolpath(op: Parting, path: GcodeEmitter, tool=None):
    """``op``'s G-code, and its moves, onto ``path``: an edge break first
    when it has one, then in to X End, the feed changing at the second feed's
    X, and back out to the clearance. F is written twice: G95 F after the
    spindle, F with the second feed.

    Z Pos is where the part is cut off: the blade's Z+ edge goes there,
    whatever point of it was touched off on (``tool``, the MountedTool it
    cuts with) - the part is as long as from Z0 to Z Pos, not a blade's width
    shorter. Without ``tool`` (the editor's drawing), the moves are of that
    edge."""
    spindle = op.speedsAndFeeds
    parting = op.partingParameters
    edge_break = op.edgeBreak
    x_start = parting.xStart
    z_pos = parting.zPos - part_side_offset(tool)
    # the clearance is a radius, X a diameter: the blade starts and retracts
    # here
    x_clear = x_start + 2 * parting.toolClearance

    path.codes(build_spindle_gcode(spindle, ""))
    path.code(build_feed_gcode(spindle.feed_rate))
    if edge_break.blend_type in (BlendType.CHAMFER, BlendType.FILLET):
        size = (edge_break.chamfer_width if edge_break.blend_type == BlendType.CHAMFER
                else edge_break.fillet_radius)
        # X a diameter: the edge break's depth, a radius, twice over
        x_break = x_start - 2 * size
        # in to the edge break's depth, then back out and across it in Z+
        path.rapid(z=z_pos)
        path.rapid(x=x_clear)
        path.feed(x=x_break)
        path.rapid(x=x_clear)
        path.rapid(z=z_pos + size)
        path.feed(x=x_start)
        if edge_break.blend_type == BlendType.CHAMFER:
            path.feed(x_break, z_pos)
        else:
            # the quarter round the corner, from (X Start, Z + size) to
            # (X Start - 2 size, Z) about its centre a radius ``size`` below
            # the start: CCW in ZX - G2 is the other three quarters, through
            # the part. I a radius, in G7 too.
            path.arc(x_break, z_pos, -size, 0.0, clockwise=False)
    else:
        path.rapid(z=z_pos)
        path.rapid(x=x_start)
    # the second feed from its X to X End: an X outside where the blade is
    # and X End is taken as there - it never cuts past X End and back out
    x_second = min(max(parting.second_feed_x_pos, parting.xEnd), path.x)
    path.feed(x=x_second)
    if x_second > parting.xEnd:
        path.feed(x=parting.xEnd, f=spindle.feed_rate_2)
    path.rapid(x=x_clear)


def parting_preview(op: Parting) -> OperationPreview:
    """What ``op`` cuts, as its editor draws it: its G-code's moves - the
    edge break, the two feeds, the rapids between."""
    path = GcodeEmitter(op.is_optional_block)
    parting_toolpath(op, path)
    return path.preview()
