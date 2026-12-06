import copy
import os
import re
import time
from datetime import datetime

from teachinlathe.conversational.model.data_types import (
    DefineProfile, FinishingDirection, PassType, ProfileRoughing, Profiling, ProfilingType, Program,
    Strategy, Turning, TurningFinish,
)
from teachinlathe.conversational.model.factories import make_default_operation, make_new_program


def renumber_operations(operations):
    parents = {}
    for index, op in enumerate(operations):
        if not isinstance(op, TurningFinish):
            continue
        candidates = [candidate for candidate in operations[:index]
                      if isinstance(candidate, Turning) and candidate.order == op.parentOrder]
        if not candidates:
            candidates = [candidate for candidate in operations[:index] if isinstance(candidate, Turning)]
        parents[id(op)] = candidates[-1] if candidates else None
    for i, op in enumerate(operations):
        op.order = i + 1
    for op in operations:
        if isinstance(op, TurningFinish):
            parent = parents.get(id(op))
            if parent is not None:
                op.parentOrder = parent.order


def next_profile_id(program) -> int:
    """The id a new profile of ``program`` gets: one past the highest."""
    existing_ids = [op.profile_id for op in program.operations if isinstance(op, DefineProfile)]
    return (max(existing_ids) + 1) if existing_ids else 1


def insert_default_operation(program, op_type: str, insert_index: int, make=make_default_operation):
    """A new operation of ``op_type`` at ``insert_index``, as ``make`` makes
    it (``make(op_type, profiling_type=...)``: the factory's, unless given
    another). Returns where it went."""
    ops = program.operations
    idx = max(0, min(insert_index, len(ops)))
    # a roughing or contour cuts the last profile above it, until another is
    # picked - OD or ID as it is
    above = [op for op in ops[:idx] if isinstance(op, DefineProfile)] \
        if op_type in ("profileRoughing", "profileContour") else []
    new_op = make(op_type, profiling_type=above[-1].profile_type if above else None)
    if op_type in ("defineProfile", "importDxfProfile"):
        new_op.profile_id = next_profile_id(program)
    if above:
        new_op.profilingParameters.profile_id = int(above[-1].profile_id)
    ops.insert(idx, new_op)
    renumber_operations(ops)
    return idx


def insert_define_profile(program, profile_type: str, insert_index: int):
    """A new Define Profile of ``profile_type``, "od" or "id", which it stays."""
    idx = insert_default_operation(program, "defineProfile", insert_index)
    program.operations[idx].profile_type = ProfilingType(profile_type)
    return idx


def duplicate_operation(program, src_index: int, insert_index: int):
    ops = program.operations
    if src_index < 0 or src_index >= len(ops):
        raise IndexError(f"src_index {src_index} out of range")
    new_op = copy.deepcopy(ops[src_index])
    # a profile's id names its subroutine: the copy needs its own
    if isinstance(new_op, DefineProfile):
        new_op.profile_id = next_profile_id(program)
    idx = max(0, min(insert_index, len(ops)))
    ops.insert(idx, new_op)
    renumber_operations(ops)
    return idx


def move_operation(program, from_index: int, to_index: int):
    ops = program.operations
    if not (0 <= from_index < len(ops)) or not (0 <= to_index < len(ops)) or from_index == to_index:
        return None
    ops.insert(to_index, ops.pop(from_index))
    renumber_operations(ops)
    return to_index


def delete_operation(program, index: int):
    if not (0 <= index < len(program.operations)):
        return False
    program.operations.pop(index)
    renumber_operations(program.operations)
    return True


def add_profiling_finish(program, index: int):
    if not (0 <= index < len(program.operations)):
        raise IndexError(index)
    op = program.operations[index]
    if not isinstance(op, Profiling):
        raise TypeError("Selected operation is not Profiling")
    new_op = copy.deepcopy(op)
    new_op.profilingOptions.strategy = Strategy.FINISH
    insert_idx = index + 1
    program.operations.insert(insert_idx, new_op)
    renumber_operations(program.operations)
    return insert_idx


def add_turning_finish(program, index: int, make=make_default_operation):
    """Add a contour finish that follows this Turning's embedded profile:
    as ``make`` makes one, with the Turning's tool, speeds and feeds and
    inspection stop."""
    if not (0 <= index < len(program.operations)) or not isinstance(program.operations[index], Turning):
        raise TypeError("Selected operation is not Turning")
    parent = program.operations[index]
    existing = next((i for i, op in enumerate(program.operations)
                     if isinstance(op, TurningFinish) and op.parentOrder == parent.order), None)
    if existing is not None:
        return existing
    finish = make("turningFinish")
    finish.parentOrder = parent.order
    finish.p1X = float(parent.geometryParameters.xStart)
    finish.p1Z = float(parent.geometryParameters.zStart)
    finish.speedsAndFeeds = copy.deepcopy(parent.speedsAndFeeds)
    finish.toolRef = parent.toolRef
    finish.m1Parameters = copy.deepcopy(parent.m1Parameters)
    finish.finishingDirection = (FinishingDirection.TOWARDS_Z_PLUS
                                 if parent.passType is PassType.RADIAL
                                 else FinishingDirection.TOWARDS_Z_MINUS)
    program.operations.insert(index + 1, finish)
    renumber_operations(program.operations)
    finish.parentOrder = parent.order
    return index + 1


def add_profile_contour(program, index: int, make=make_default_operation) -> int:
    """For what the Profile Roughing at ``index`` leaves: a Profile Contour on
    its profile, with its tool, from its P1, its initial stock the roughing's
    stock to leave (inherited, so it follows it), finished toward Z+ after
    radial passes and toward Z- after any other - after the roughing and the
    rest roughings following it on the same profile. The rest is as ``make``
    makes a contour. Returns where it went."""
    if not (0 <= index < len(program.operations)) or not isinstance(program.operations[index], ProfileRoughing):
        raise TypeError("Selected operation is not Profile Roughing")
    ops = program.operations
    parent = ops[index]
    profile_id = int(parent.profilingParameters.profile_id or 0)
    insert_at = index + 1
    while (insert_at < len(ops) and isinstance(ops[insert_at], ProfileRoughing) and ops[insert_at].restMaterial
           and int(ops[insert_at].profilingParameters.profile_id or 0) == profile_id):
        insert_at += 1

    contour = make("profileContour", profiling_type=parent.profileRoughingStrategy.profiling_type)
    contour.profilingParameters = copy.deepcopy(parent.profilingParameters)
    contour.toolRef = parent.toolRef
    contour.profileContourStrategy.finishing_direction = (
        FinishingDirection.TOWARDS_Z_PLUS if parent.profileRoughingStrategy.pass_type is PassType.RADIAL
        else FinishingDirection.TOWARDS_Z_MINUS)
    contour.initialStockToLeave = copy.deepcopy(parent.stockToLeave)
    contour.stockInherited = True
    ops.insert(insert_at, contour)
    renumber_operations(ops)
    return insert_at


def delete_program_file(program):
    file_path = getattr(program, "filename", None)
    if file_path and os.path.exists(file_path):
        os.remove(file_path)


def make_timestamped_program_path(folder_path: str):
    while True:
        timestamp = datetime.now()
        file_stamp = timestamp.strftime("%d_%m_%Y_%H_%M_%S")
        filename = f"program_{file_stamp}.json"
        file_path = os.path.join(folder_path, filename)
        if not os.path.exists(file_path):
            return timestamp, filename, file_path
        time.sleep(0.01)


def name_key(name) -> str:
    """What two program names are compared by: no case, no spaces at the ends
    ("Flansa 1" is " flansa 1 ")."""
    return str(name or "").strip().casefold()


def name_taken(name, programs, program=None) -> bool:
    """Whether another of ``programs`` than ``program`` is called ``name``
    (name_key). No name is never taken: the program is then called by its id."""
    key = name_key(name)
    return bool(key) and any(other is not program and name_key(other.header.name) == key
                             for other in programs)


def next_duplicate_name(base_name: str, existing_names):
    stem = re.sub(r"\s+\(\d+\)$", "", base_name).rstrip()
    taken = {name_key(name) for name in existing_names}
    suffix = 1
    while True:
        candidate = f"{stem} ({suffix})"
        if name_key(candidate) not in taken:
            return candidate
        suffix += 1


def duplicate_program(program, folder_path: str, existing_names):
    timestamp, filename, file_path = make_timestamped_program_path(folder_path)
    display_stamp = timestamp.strftime("%Y-%m-%d %H:%M:%S")
    new_program = copy.deepcopy(program)
    new_program.id = os.path.splitext(filename)[0]
    new_program.filename = file_path
    new_program.header.name = next_duplicate_name(getattr(program.header, "name", "Program"), existing_names)
    new_program.header.created_date = display_stamp
    new_program.header.last_edit = display_stamp
    return new_program


def create_new_program(folder_path: str):
    return make_new_program(folder_path)
