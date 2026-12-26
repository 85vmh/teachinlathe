import json
import logging
import os
from datetime import datetime

from teachinlathe.conversational.model.data_types import (
    AfterLastOperation,
    DefineProfile,
    DefineRadialProfile,
    Drilling,
    Facing,
    G33Threading,
    GrooveBidirectional,
    GrooveFinishing,
    GrooveRoughing,
    ImportDxfProfile,
    Knurling,
    Parting,
    PositionAt,
    ProfileContour,
    ProfileRoughing,
    Profiling,
    Program,
    Tapping,
    ThreadRepair,
    Turning,
    TurningFinish,
)
from teachinlathe.conversational.logic import program_tools
from teachinlathe.conversational.model.operation_titles import operation_title
from teachinlathe.tooling.model.data_types import MountedTool
from teachinlathe.tooling.model.tool_titles import list_title

from .program_header import FILE_LABEL, NAME_LABEL
from .operations import (
    drilling_toolpath, facing_toolpath, g33_threading_toolpath, generate_define_profile_gcode,
    generate_knurling_gcode, groove_bidirectional_toolpath, groove_finishing_toolpath, groove_roughing_toolpath,
    generate_profiling_gcode, parting_toolpath, position_at_toolpath, tapping_toolpath,
    profile_contour_toolpath, profile_roughing_toolpath, thread_repair_toolpath,
)
from .operations.groove_common import blade_touch_point_comment
from .operations.profiling.operation_input import groove_cut, mounted_tool_of, profile_cut
from .toolpath import GcodeEmitter

log = logging.getLogger(__name__)


def _after_last_operation(header):
    """What the program does after the last operation, tolerating a raw string."""
    value = getattr(header, "after_last_operation", AfterLastOperation.DO_NOTHING)
    if isinstance(value, AfterLastOperation):
        return value
    try:
        return AfterLastOperation(str(value).lower())
    except ValueError:
        return AfterLastOperation.DO_NOTHING


#: What a file name cannot have, on the machine or on a stick (FAT): the
#: rest of the program's name - spaces, parentheses - stays in its .ngc's.
_NOT_IN_FILE_NAMES = set('/\\:*?"<>|')


def _safe_program_name(program):
    """The program's .ngc file name, without its extension: its name, as
    written, less what a file name cannot have; its id with no name left."""
    if isinstance(program, Program):
        name, program_id = getattr(program.header, "name", None), program.id
    else:
        header = program.get("header", {}) if isinstance(program, dict) else {}
        name, program_id = header.get("name"), program.get("id", "program")
    safe = "".join(c for c in str(name or "") if c not in _NOT_IN_FILE_NAMES and c.isprintable())
    return safe.strip() or str(program_id)


def _format_creation_date(dt: datetime) -> str:
    return f"{dt.day} {dt.strftime('%b %Y, %H:%M:%S')}"


def _format_comment(text: str) -> str:
    clean = str(text).replace("(", "").replace(")", "")
    return f"( {clean} )"


def _operation_heading(number: int, title: str) -> str:
    """The comment an operation's G-code opens with: (---#01 Facing---).
    core.gcode_moves finds the operations by it."""
    clean = str(title).replace("(", "").replace(")", "")
    return f"(---#{number:02d} {clean}---)"


def _define_profile_needs_subroutine(profile_id, operations):
    if not profile_id:
        return False

    for op in operations:
        if not isinstance(op, Profiling):
            continue
        if not bool(getattr(op, "generate_gcode", True)):
            continue
        params = getattr(op, "profilingParameters", None)
        if params and int(params.profile_id or 0) == profile_id:
            return True

    return False



def _holder_of(program, op):
    """The T number of the tool ``op`` cuts with, 0 with none."""
    tool = program.tool_of(op)
    return int(tool.tool_holder_id) if tool is not None else 0


# Where a program's tools are looked up, ``tools`` here: anything with
# tool_in(holder), find_holder(holder) - the Tool Library, a ToolSnapshot.
# The caller gives it: nothing here reaches for the Tool Library itself.


def _resolve_tap_pitch(program, op, tools):
    """The pitch of the tap ``op`` cuts with, from ``tools``; None when it
    is not a tap or cannot be found."""
    from teachinlathe.tooling.model.data_types import TappingTool
    tool_no = _holder_of(program, op)
    if not tool_no:
        return None
    tool = tools.tool_in(tool_no)
    if not isinstance(tool, TappingTool) or tool.pitch <= 0:
        return None
    return float(tool.pitch)


class GcodeRefused(ValueError):
    """No G-code for the program until ``problems`` - a line each, for the
    operator - are seen to."""

    def __init__(self, problems):
        super().__init__("; ".join(problems))
        self.problems = list(problems)

    def __reduce__(self):
        # as it was raised: from the planning worker to the application
        return type(self), (self.problems,)


class ToolsNotReady(GcodeRefused):
    """The program's tools are not all as chosen: no G-code until they are."""


class RapidsIntoMaterial(GcodeRefused):
    """A rapid of the program goes through material its header says is there
    (stock.program_stock): no G-code until it does not."""


def _rapid_problems(program, tools, path) -> list:
    """What RapidsIntoMaterial says: for each operation with a rapid through
    the material, the first such rapid, where it goes."""
    from .stock import program_stock, rapids_text

    problems = []
    for step in program_stock(program, tools, path):
        if step.rapids_into_material:
            op = program.operations[step.index]
            problems.append(f"Operation #{step.index + 1} {operation_title(op, program, tools)}: "
                            + rapids_text(step.rapids_into_material))
    return problems


def build_ngc_from_program(program: Program, tools, output_dir=None, output_path=None, source_json=None):
    """Writes the program's .ngc and returns its path, its tools looked up
    in ``tools``. Raises ToolsNotReady, writing nothing, while an operation
    that cuts has no tool or one ``tools`` no longer has as it was, and
    RapidsIntoMaterial while a rapid goes through the header's stock."""
    problems = program_tools.not_ready(program, tools)
    if problems:
        raise ToolsNotReady(problems)
    return _build_ngc(program, tools, output_dir, output_path, source_json)


def _build_ngc(program, tools, output_dir, output_path, source_json):
    if not isinstance(program, Program):
        raise TypeError("build_ngc_from_program expects a parsed Program")

    # the program's own JSON, named in the header (program_header.py)
    program_file = os.path.basename(source_json or getattr(program, "filename", "") or "")
    safe_name = _safe_program_name(program)

    if output_path:
        ngc_path = output_path
        out_dir = os.path.dirname(output_path)
        if out_dir:
            os.makedirs(out_dir, exist_ok=True)
    else:
        target_dir = output_dir or os.getcwd()
        os.makedirs(target_dir, exist_ok=True)
        ngc_path = os.path.join(target_dir, safe_name + ".ngc")

    path = program_toolpath(program, tools, program_file)
    problems = _rapid_problems(program, tools, path)
    if problems:
        raise RapidsIntoMaterial(problems)
    with open(ngc_path, "w", encoding="utf-8") as handle:
        handle.write("\n".join(path.lines))

    return ngc_path


def program_toolpath(program: Program, tools, program_file: str = "") -> GcodeEmitter:
    """``program`` written on one GcodeEmitter: its G-code (``lines``) and,
    operation by operation, what each moves (``operations``, an
    OperationPath each). Where the machine is is carried from one operation
    to the next, but for what is not known there: after a tool change, an
    optional operation, and an operation whose moves are not on the emitter.
    Tools are looked up in ``tools``, as build_ngc_from_program looks them up.
    Its header names the program (``Name``, for the operator) and, when
    given, the program's JSON file (``File``, which the Programs tab finds
    the program by)."""
    from .stock import ProgramStock, header_material

    path = GcodeEmitter()
    path.stock = ProgramStock(header_material(getattr(program.header, "workpiece", None)), tools)
    path.code("( Generated by TeachInLathe Conversational)")
    path.code(_format_comment(f"{NAME_LABEL}: {program.header.name or program.id}"))
    if program_file:
        path.code(_format_comment(f"{FILE_LABEL}: {program_file}"))
    path.code(_format_comment(f"Creation Date: {_format_creation_date(datetime.now())}"))
    path.code("G21  (mm)")
    path.code("G7   (diameter mode)")
    path.code("G90  (absolute distance mode)")
    path.code("G95  (feed per rev)")
    path.code("G18  (ZX plane)")
    path.code(f"{program.header.datum_code}  (workpiece coordinate offset)")
    path.blank()

    operations = program.operations
    # the operations nothing follows with the same tool: they go back to
    # their start point when they are done (a Profile Roughing / Contour, Turning)
    tool_done = _tool_done_after(program)
    # the current loaded tool so far; 0 before the first tool change
    loaded_tool = 0
    for index, op in enumerate(operations, 1):
        if not bool(op.generate_gcode):
            continue

        op_display = operation_title(op, program, tools)
        path.code(_operation_heading(index, op_display) + "\n")

        # a tool change where the tool differs from the one before. Never a
        # "/" block, even for an optional operation: skipped, the operations
        # after it would cut with the wrong tool.
        tool = program.tool_of(op) if program_tools.needs_tool(op) else None
        if tool is not None and tool.tool_holder_id != loaded_tool:
            # G28/G30 (toolchange_position) are kept on the tool but not used: M6
            # goes to the machine's tool change position
            path.tool_change(tool.tool_holder_id, list_title(tools.tool_in(tool.tool_holder_id)))
            if isinstance(op, (GrooveRoughing, GrooveBidirectional, GrooveFinishing, Parting)):
                mounted_tool = MountedTool.of(tools, tool.tool_holder_id)
                if mounted_tool is not None and mounted_tool.blade is not None:
                    path.code(blade_touch_point_comment(mounted_tool))
            path.blank()
            loaded_tool = tool.tool_holder_id

        with path.operation(index - 1, bool(op.is_optional_block), loaded_tool):
            _write_operation(path, op, program, index - 1, tools, last=index - 1 in tool_done)
        path.stock.add(path.operations[-1])
        path.blank()
    path.blank()
    path.code_comment("M5", "stop the spindle")
    path.blank()
    after_last = _after_last_operation(program.header)
    if after_last.gcode:
        path.code_comment(after_last.gcode, "rapid move to predefined position")
        path.forget_position()
    path.code_comment("M30", "end program")
    return path


#: Operations that move nothing: what follows them is what follows the one before.
_MOVES_NOTHING = (DefineProfile, DefineRadialProfile)          # ImportDxfProfile is a DefineProfile


def _tool_done_after(program):
    """The indexes of the operations nothing follows with the same tool: the
    last one that moves, and each one the next that moves cuts with another
    tool after - a Position At, with no tool of its own, moves with this one."""
    moving = [(i, op) for i, op in enumerate(program.operations)
              if bool(op.generate_gcode) and not isinstance(op, _MOVES_NOTHING)]
    done = {moving[-1][0]} if moving else set()
    for (i, op), (_j, following) in zip(moving, moving[1:]):
        if program_tools.needs_tool(following) and _holder_of(program, following) != _holder_of(program, op):
            done.add(i)
    return done


def _write_operation(path, op, program, op_index, tools, last=False):
    """Operation ``op``, at ``op_index`` of ``program``, onto ``path``, by
    the writer of its class (_WRITERS); its tools looked up in ``tools``.
    ``last``: nothing follows it with the same tool."""
    writer = _WRITERS.get(type(op))
    if writer is None:
        path.foreign([_format_comment(f"TODO: no G-code for {type(op).__name__}")])
        return
    writer(path, op, program, op_index, tools, return_to_start=last)


# ── how each operation is written onto the program's emitter ───────────────
# Every writer is (path, op, program, op_index, tools, return_to_start):
# return_to_start, nothing follows it with the same tool - for those that go
# back to their start point then (a Profile Roughing / Contour, Turning). An
# operation whose generator is on the emitter writes its moves onto it; the
# others give their lines, which the emitter takes as they are
# (GcodeEmitter.foreign).

def _on_emitter(toolpath):
    """For a generator on the emitter: toolpath(op, path, program)."""
    return lambda path, op, program, op_index, tools, return_to_start=False: toolpath(op, path, program)


def _lines(generator):
    """For a generator of lines from the operation alone."""
    return lambda path, op, program, op_index, tools, return_to_start=False: path.foreign(generator(op))


def _cut_on_emitter(toolpath):
    """For a Profile Roughing's or Contour's generator on the emitter, from
    what it is cut against in the program (a ProfileCut): toolpath(cut, path)."""
    return lambda path, op, program, op_index, tools, return_to_start=False: toolpath(
        profile_cut(program, op_index, op, tools, path.stock.before(path.z_origin)), path, return_to_start)


def _groove_on_emitter(toolpath):
    """For a Groove Roughing's or Finishing's generator on the emitter, from
    what it is cut against in the program (a GrooveCut): toolpath(cut, path)."""
    return lambda path, op, program, op_index, tools, return_to_start=False: toolpath(
        groove_cut(program, op_index, op, tools, path.stock.before(path.z_origin)), path)


def _write_parting(path, op, program, op_index, tools, return_to_start=False):
    # the blade's touched-off point, for its Z+ edge to be at Z Pos
    parting_toolpath(op, path, mounted_tool_of(program, op, tools))


def _write_tapping(path, op, program, op_index, tools, return_to_start=False):
    # the tap's pitch, from the tool
    tapping_toolpath(op, path, _resolve_tap_pitch(program, op, tools))


def _write_define_profile(path, op, program, op_index, tools, return_to_start=False):
    # a profile G70/G71 cuts is a subroutine of the program; any other is
    # drawn by the operations that cut it
    if _define_profile_needs_subroutine(int(op.profile_id or 0), program.operations):
        path.foreign(generate_define_profile_gcode(op))
    else:
        path.code("; The profile is stored in the .json file.")


def _write_radial_profile(path, op, program, op_index, tools, return_to_start=False):
    path.code("; The profile is stored in the .json file.")


#: The writer of each operation class.
_WRITERS = {
    Facing: _on_emitter(facing_toolpath),
    Turning: _cut_on_emitter(profile_roughing_toolpath),
    TurningFinish: _cut_on_emitter(profile_contour_toolpath),
    Drilling: _on_emitter(drilling_toolpath),
    PositionAt: _on_emitter(position_at_toolpath),
    Knurling: _lines(generate_knurling_gcode),
    Profiling: _lines(generate_profiling_gcode),
    G33Threading: _on_emitter(g33_threading_toolpath),
    ThreadRepair: _on_emitter(thread_repair_toolpath),
    Parting: _write_parting,
    ProfileRoughing: _cut_on_emitter(profile_roughing_toolpath),
    ProfileContour: _cut_on_emitter(profile_contour_toolpath),
    GrooveRoughing: _groove_on_emitter(groove_roughing_toolpath),
    GrooveBidirectional: _groove_on_emitter(groove_bidirectional_toolpath),
    GrooveFinishing: _groove_on_emitter(groove_finishing_toolpath),
    Tapping: _write_tapping,
    DefineProfile: _write_define_profile,
    ImportDxfProfile: _write_define_profile,
    DefineRadialProfile: _write_radial_profile,
}


def build_ngc_from_json(json_path, tools, output_dir=None):
    if not json_path or not os.path.isfile(json_path):
        raise FileNotFoundError(f"Program JSON not found: {json_path}")

    with open(json_path, "r", encoding="utf-8") as handle:
        program_dict = json.load(handle)

    program = Program.from_dict(program_dict)
    program.filename = json_path

    if output_dir:
        os.makedirs(output_dir, exist_ok=True)
        output_path = os.path.join(output_dir, os.path.splitext(os.path.basename(json_path))[0] + ".ngc")
    else:
        output_path = os.path.splitext(json_path)[0] + ".ngc"

    return build_ngc_from_program(program, tools, output_path=output_path)
