from teachinlathe.conversational.model.data_types import G33Threading, ThreadLocation, ThreadRepair
from teachinlathe.conversational.gcode.g33_threading_pass_planner import plan_g33_threading_passes
from teachinlathe.conversational.gcode.thread_phase import repair_start_angle

from ..helpers.spindle import build_spindle_gcode
from ..config import fmt
from ..toolpath import GcodeEmitter


def _x_out(op: G33Threading) -> float:
    """Which way along X is out of the material: +1 OD, -1 ID."""
    return -1.0 if op.location == ThreadLocation.ID else 1.0


def _tool_clearance_x(op: G33Threading, thread_pass) -> float:
    """Where a pass starts and comes out to, as G76 has it: the tool
    clearance - a radius - off where its entry taper starts, the thread
    height out of the pass; so from there in to the taper is as far at
    every pass. The last pass's: the tool clearance off the thread's
    diameter, toward the axis for ID."""
    return thread_pass.xTaper + _x_out(op) * 2 * float(op.tool_clearance)


def _front_z(op: G33Threading, path: GcodeEmitter) -> float:
    """Where an internal thread's tool comes out of the bore to before it
    goes to G28 / G30: the tool clearance in front of the part - of Z0 when
    the stock is not known - and never behind where the passes start."""
    stock = path.stock.before(path.z_origin) if path.stock is not None else None
    material = getattr(stock, "material", None)
    face = material.bounds[2] if material is not None and not material.is_empty else 0.0
    return max(float(op.z_start), float(op.z_end), face + float(op.tool_clearance))


def _x_reference(op: G33Threading) -> float:
    if op.location == ThreadLocation.ID:
        return float(op.minor_diameter)
    return float(op.major_diameter)


def g33_threading_toolpath(op: G33Threading, path: GcodeEmitter, program=None):
    """``op``'s G-code, and its moves, onto ``path`` (_threading_toolpath),
    each start's passes from the index - a start after the first as much
    further round as the starts are apart."""
    _threading_toolpath(op, path)


def thread_repair_toolpath(op: ThreadRepair, path: GcodeEmitter, program=None):
    """A Thread Repair's G-code onto ``path``: a G33 thread's, every pass
    starting at the spindle angle that puts the tool in the groove it was
    picked up in (repair_start_angle); refused while it was not."""
    reference = op.reference
    if reference is None:
        path.error("Thread Repair -- the thread is not picked up")
        return
    tool = program.tool_of(op) if program is not None else None
    if tool is not None and int(tool.tool_holder_id) != reference.tool_no:
        path.error(f"Thread Repair -- the thread was picked up with T{reference.tool_no}, "
                   f"not with T{tool.tool_holder_id}: pick it up again")
        return
    path.code(f"(Thread picked up with T{reference.tool_no} at Z{fmt(reference.z)}, "
              f"spindle at {fmt(reference.spindle_angle)} deg)")
    z_direction = -1.0 if op.z_end < op.z_start else 1.0

    def start_angle(thread_pass, lead_in_revs):
        return repair_start_angle(reference, thread_pass.zStart, op.lead, z_direction,
                                  op.speedsAndFeeds.direction, lead_in_revs)

    _threading_toolpath(op, path, start_angle)


def _threading_toolpath(op: G33Threading, path: GcodeEmitter, start_angle=None):
    """``op``'s G-code, and its moves, onto ``path``: each pass of the plan
    (plan_g33_threading_passes), for each start, as G76 makes one - from
    where it comes out to (_tool_clearance_x), in down its entry taper or at a
    rapid, along Z synchronized with the spindle (G33), out up its exit taper
    or at a rapid, and back to where it started; after the last of a
    left-hand thread to Z End. The tapers and the move in before the entry
    taper are G33s chained to the cut: only the first waits for the index.
    ``start_angle(thread_pass, lead_in_revs)``: the spindle angle a pass's
    first start starts at, ``lead_in_revs`` the turns its chain goes before
    it moves along Z; None: at the index."""
    x_reference = _x_reference(op)
    starts = max(1, int(op.starts or 1))
    lead = op.lead
    lead_angle_step = 360.0 / starts if starts > 1 else 0.0

    path.codes(build_spindle_gcode(op.speedsAndFeeds, "", force_rpm=True))

    try:
        passes = plan_g33_threading_passes(
            xReference=x_reference,
            zStart=op.z_start,
            zEnd=op.z_end,
            pitch=lead,
            firstRadialDepth=op.initial_doc,
            finalRadialDepth=op.final_radial_depth,
            minimumRadialIncrement=op.minimum_radial_increment,
            springPasses=op.spring_passes,
            infeedAngleDegrees=op.compound_angle,
            threadLocation=op.location,
            infeed=op.infeed,
            entryTaper=op.entry_taper,
            exitTaper=op.exit_taper,
        )
    except Exception as exc:
        path.error(f"G33 Threading -- {exc}")
        return
    if op.location == ThreadLocation.ID and min(_tool_clearance_x(op, p) for p in passes) <= 0:
        path.error("G33 Threading -- the bore is too small for the thread height and the tool clearance")
        return

    # toward Z End
    z_direction = -1.0 if op.z_end < op.z_start else 1.0
    # a left-hand thread (Z Start behind Z End) is left at Z End, in front
    # of where it starts - not taken back along it to Z Start, in the part
    left_hand = z_direction > 0
    # where the last pass comes out to: an internal thread's tool comes out
    # of the bore from there at a Pause to Inspect
    safe_x = _tool_clearance_x(op, passes[-1])
    internal = op.location == ThreadLocation.ID
    # a left-hand internal thread's Pause to Inspect is at Thread End, not
    # back in the bore at Thread Start
    inspect_at_end = left_hand and internal

    def inspect(path):
        # an internal thread's tool out of the bore first
        out = [(safe_x, _front_z(op, path))] if internal else []
        path.inspect_stop_out(op.m1Parameters, out)
        path.blank()

    for pass_index, thread_pass in enumerate(passes):
        clearance_x = _tool_clearance_x(op, thread_pass)
        entry, exit_ = thread_pass.entryLength, thread_pass.exitLength
        # the move in before the entry taper: along X alone, synchronized
        radial_entry = entry > 0 and float(fmt(clearance_x)) != float(fmt(thread_pass.xTaper))
        lead_in_revs = abs(clearance_x - thread_pass.xTaper) / 2.0 / thread_pass.entryPitch if radial_entry else 0.0
        first_angle = start_angle(thread_pass, lead_in_revs) if start_angle is not None else 0.0
        for start_index in range(starts):
            lead_angle_offset = (first_angle + lead_angle_step * start_index) % 360.0
            pass_comment = f"{thread_pass.type.value.lower()} pass #{thread_pass.index}"
            if starts > 1:
                pass_comment = f"{pass_comment}, start #{start_index + 1}"
            path.start_pass()
            path.code(f"({pass_comment})")
            if pass_index == 0 and start_index == 0:
                # out along X first, then along Z: not across the part
                path.rapid(x=clearance_x)
            path.rapid(clearance_x, thread_pass.zStart)
            angle = lead_angle_offset
            if entry > 0:
                if radial_entry:
                    path.thread(x=thread_pass.xTaper, pitch=thread_pass.entryPitch, angle=angle)
                    angle = None
                path.thread(thread_pass.zStart + z_direction * entry, thread_pass.entryPitch, angle,
                            x=thread_pass.x)
                angle = None
            else:
                path.rapid(x=thread_pass.x)
            path.thread(thread_pass.zEnd - z_direction * exit_, thread_pass.pitch, angle)
            if exit_ > 0:
                path.thread(thread_pass.zEnd, thread_pass.exitPitch, x=thread_pass.xTaper)
            path.rapid(x=clearance_x)
            last = pass_index == len(passes) - 1 and start_index == starts - 1
            if last and left_hand:
                path.rapid(z=op.z_end)
            if op.m1Parameters.include_m1 and inspect_at_end:
                # a left-hand internal thread's tool goes out to inspect from
                # Thread End, where the pass came out, and comes back there
                # before it goes in to Z Start
                inspect(path)
            if not (last and left_hand):
                path.rapid(z=thread_pass.zStart)
            if op.m1Parameters.include_m1 and not inspect_at_end:
                inspect(path)


def generate_g33_threading_gcode(op: G33Threading):
    """``op``'s G-code on its own."""
    path = GcodeEmitter(op.is_optional_block)
    g33_threading_toolpath(op, path)
    return path.lines
