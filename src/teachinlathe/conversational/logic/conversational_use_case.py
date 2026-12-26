"""What the conversational editor does to programs, without any screen.

Creating, opening, saving, duplicating and deleting programs; adding,
moving and editing their operations; turning one into G-code; and what the
editor's screens ask about a program - the profile an operation cuts, the
tool in by then, a preview of the cut. The view model calls this and keeps
only what is on screen.

Every edit is on the Program it is given. Saving it is a separate call, so
the view model decides when an edit is done.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime
from typing import List, Optional

from teachinlathe.conversational.model.data_types import (
    passes_count,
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
    Operation,
    Parting,
    PredefinedPosition,
    ProfileContour,
    ProfileRoughing,
    Profiling,
    ProfilingType,
    Program,
    Tapping,
    ThreadRepair,
    Turning,
    TurningFinish,
    operation_types,
)
from teachinlathe.conversational.model.program_commands import (
    add_profile_contour,
    add_profiling_finish,
    add_turning_finish,
    create_new_program,
    delete_operation,
    delete_program_file,
    duplicate_operation,
    duplicate_program,
    insert_default_operation,
    insert_define_profile,
    move_operation,
    name_taken,
    next_profile_id,
)
from teachinlathe.conversational.model.updaters import (
    apply_cutting_update,
    apply_define_profile_update,
    apply_define_radial_profile_update,
    apply_drilling_update,
    apply_edge_break_update,
    apply_g33_threading_update,
    apply_geometry_update,
    apply_groove_finishing_cutting_update,
    apply_groove_finishing_parameters_update,
    apply_groove_bidirectional_cutting_update,
    apply_groove_bidirectional_parameters_update,
    apply_groove_roughing_cutting_update,
    apply_groove_roughing_parameters_update,
    apply_knurling_cutting_update,
    apply_m1_update,
    apply_operation_update,
    apply_parting_update,
    apply_profiling_cutting_update,
    apply_tool_clearance_update,
    apply_position_details_update,
    apply_profile_contour_strategy_update,
    apply_profile_roughing_strategy_update,
    apply_profiling_options_update,
    apply_profiling_parameters_update,
    apply_stock_to_leave_update,
    apply_tapping_update,
    apply_thread_repair_update,
    apply_turning_cutting_update,
    apply_turning_geometry_update,
    apply_turnable_operation_update,
)
from teachinlathe.conversational.model.factories import make_default_operation
from teachinlathe.conversational.model.operation_defaults import (
    defaults_key, profiling_type_of, remembered_values,
)
from teachinlathe.conversational.logic import program_tools, thread_pick_up
from teachinlathe.conversational.logic.thread_pick_up import PickUpRefusal
from teachinlathe.conversational.store.operation_defaults_store import (
    OPERATION_DEFAULTS_FILE, OperationDefaultsStore,
)
from teachinlathe.conversational.store.program_loader import load_programs_from_folder
from teachinlathe.conversational.store.program_store import save_program_to_disk
from teachinlathe.core.ini_repository import ini_repository
from teachinlathe.core.lathe_hal_component import TeachInLatheComponent

log = logging.getLogger(__name__)

TIMESTAMP_FORMAT = "%Y-%m-%d %H:%M:%S"


def _details_payload(obj):
    """What an editor is given of a program or an operation: its dict."""
    return obj.to_dict() if hasattr(obj, "to_dict") else None


#: How far out from the stock on the part a Profile Contour's X Start is put
#: when it has none, on the diameter.
CONTOUR_START_CLEARANCE = 1.0


def _set_if_given(op, payload, key, attr, convert):
    if key in payload and payload[key] is not None:
        setattr(op, attr, convert(payload[key]))


class ConversationalUseCase:
    def __init__(self, programs_dir: Optional[str] = None, ini=None, tools=None, defaults=None,
                 hal=None, positions=None) -> None:
        self._ini = ini_repository() if ini is None else ini
        # where a thread is picked up from: the spindle's pins (the HAL
        # component, a TeachInLatheComponent) and the axes' positions
        # (Positions) - the machine's, made when first wanted, unless given others
        self._hal = hal
        self._positions = positions
        # the conversational programs, one JSON file each: the INI's
        # [TeachInLathe] CONVERSATIONAL_PROGRAMS, unless given another
        self.programs_dir = programs_dir or self._ini.conversational_programs_dir
        # what a new operation starts with from the last of its type: the
        # file in [TeachInLathe] INTERNAL_CONFIGS, unless given another store
        # (in memory, with an ini that has no such folder: "")
        if defaults is None:
            defaults = OperationDefaultsStore(self._ini.internal_config_file(OPERATION_DEFAULTS_FILE) or None)
        self._defaults = defaults
        # where tools are looked up: the Tool Library, unless given another
        # (a ToolSnapshot)
        self._tools = tools
        # the last drawing read (_read_dxf): its (path, mtime, size), its
        # segments, and the profile each turn of it gave
        self._dxf_read = None
        # The edit each operation type takes, and the class it must be.
        self._updaters = {
            "positionAt": (None, self._update_position_at),
            "defineProfile": (DefineProfile, apply_define_profile_update),
            "defineRadialProfile": (DefineRadialProfile, apply_define_radial_profile_update),
            "facing": (Facing, self._update_facing),
            "turning": (Turning, self._update_turning),
            "turningFinish": (TurningFinish, self._update_turning_finish),
            "profiling": (Profiling, self._update_profiling),
            "knurling": (Knurling, self._update_knurling),
            "profileRoughing": (ProfileRoughing, self._update_profile_roughing),
            "profileContour": (ProfileContour, self._update_profile_contour),
            "grooveRoughing": (GrooveRoughing, self._update_groove_roughing),
            "grooveBidirectional": (GrooveBidirectional, self._update_groove_bidirectional),
            "grooveFinishing": (GrooveFinishing, self._update_groove_finishing),
            "drilling": (Drilling, self._update_drilling),
            "parting": (Parting, self._update_parting),
            "tapping": (Tapping, self._update_tapping),
            "g33Threading": (G33Threading, self._update_g33_threading),
            "threadRepair": (ThreadRepair, self._update_thread_repair),
        }

    def _tool_library(self):
        if self._tools is not None:
            return self._tools
        from teachinlathe.core.tool_library_repository import tool_library_repository
        return tool_library_repository()

    @property
    def syncthing_dxf_dir(self) -> str:
        """Where SyncThing brings drawings in from the other machines."""
        return self._ini.syncthing_dxf_dir

    # ── programs ────────────────────────────────────────────────────────────

    def load_programs(self) -> list[Program]:
        return load_programs_from_folder(self.programs_dir)

    def create_program(self) -> Program:
        program = create_new_program(self.programs_dir)
        save_program_to_disk(program, self.programs_dir)
        return program

    def duplicate_program(self, program: Program, existing_names) -> Program:
        new_program = duplicate_program(program, self.programs_dir, existing_names)
        save_program_to_disk(new_program, self.programs_dir)
        return new_program

    def delete_program(self, program: Program) -> None:
        delete_program_file(program)

    def load_program_file(self, json_path: str) -> Program:
        with open(json_path, "r", encoding="utf-8") as handle:
            program = Program.from_dict(json.load(handle))
        program.filename = json_path
        return program

    # ── what an operation is to have that it was made without ──────────────

    def complete_operations(self, program: Program) -> bool:
        """Gives each operation what it is to have and does not: a default it
        was made without, a value kept in step with its tool (``_completion``).
        True when one changed. A program is complete whenever it is saved or
        its G-code is built, and once it is opened."""
        changed = False
        for index, op in enumerate(program.operations):
            op_type = next((key for key, cls in operation_types.items() if type(op) is cls), None)
            if op_type not in self._updaters:
                continue
            try:
                patch = self._completion(program, index, op)
            except Exception as e:
                log.error("completing operation %d failed: %s", index + 1, e)
                continue
            if patch:
                self.update_operation(program, op_type, index, patch)
                changed = True
        return changed

    def _completion(self, program: Program, index: int, op) -> dict:
        """What the operation at ``index`` is to have that it does not, as a
        patch (update_operation), {} for nothing:

        - an operation that cuts turns the spindle only the way its tool does;
        - a Tapping has its tap's pitch;
        - a Parting with no X Start parts the stock: from its outside to its
          bore, slowing to Fz2 a blade's width before the end;
        - a Profile Roughing or Contour with no X Start starts where the profile
          above has it start (profile_x_start_default);
        - a Profile Contour or a Turning-Finish that inherits its initial
          stock has the stock to leave of the operation it follows: the
          Profile Roughing above it on its profile, the Turning it finishes
          (inherited_stock_source)."""
        from teachinlathe.conversational.model.data_types import TurnableOperation
        from teachinlathe.tooling.model.data_types import BladeTool, TappingTool

        patch = {}
        if not isinstance(op, TurnableOperation):
            return patch
        tool = self.tool_of(program, index)
        speeds = getattr(op, "speedsAndFeeds", None)
        if tool is not None and speeds is not None and speeds.direction != tool.spindle_direction:
            patch["speeds_and_feeds"] = {"direction": tool.spindle_direction.name}
        if isinstance(op, Tapping) and isinstance(tool, TappingTool) and tool.diameter > 0 and tool.pitch > 0:
            if float(op.tappingParameters.pitch or 0) != float(tool.pitch):
                patch["tapping_parameters"] = {"pitch": float(tool.pitch)}
        if isinstance(op, Parting) and not float(op.partingParameters.xStart or 0) > 0:
            stock = program.header.workpiece
            outside = float(stock.external_diameter or 0) if stock is not None else 0.0
            if outside > 0:
                blade = self._tool_as_chosen(program, index)
                blade_width = float(blade.blade_width) if isinstance(blade, BladeTool) else 3.0
                x_end = max(0.0, float(stock.internal_diameter or 0))
                patch["parting_parameters"] = {"x_start": outside, "x_end": x_end,
                                               "second_feed_x_pos": x_end + blade_width}
        if isinstance(op, (ProfileRoughing, ProfileContour)) and float(op.profilingParameters.xStart or 0) == 0:
            x_start = self.profile_x_start_default(program, index)
            if x_start:
                patch["profiling_parameters"] = {"x_start": x_start}
        if isinstance(op, (ProfileContour, TurningFinish)) and op.stockInherited:
            roughing = self.inherited_stock_source(program, index)
            if roughing is not None:
                inherited = roughing.stockToLeave
                if (float(op.initialStockToLeave.stockToLeaveX) != float(inherited.stockToLeaveX)
                        or float(op.initialStockToLeave.stockToLeaveZ) != float(inherited.stockToLeaveZ)):
                    patch["initial_stock_to_leave"] = inherited.to_dict()
                    patch["initial_stock_inherited"] = True
        return patch

    def inherited_stock_source(self, program: Program, index: int):
        """The operation the Profile Contour or Turning-Finish at ``index``
        inherits its initial stock from - its stock to leave: a contour's, the
        nearest Profile Roughing above it on its profile that is not on rest
        material (a rest roughing keeps to its source's stock to leave, not its
        own); a finish's, the Turning it finishes. None when there is none."""
        op = self.operation(program, index)
        if isinstance(op, TurningFinish):
            from teachinlathe.conversational.gcode.operations.profiling.operation_input import finish_parent
            return finish_parent(program.operations[:index], op)
        if not isinstance(op, ProfileContour):
            return None
        profile_id = int(op.profilingParameters.profile_id or 0)
        return next((o for o in reversed(program.operations[:index]) if isinstance(o, ProfileRoughing)
                     and not o.restMaterial and int(o.profilingParameters.profile_id or 0) == profile_id), None)

    def has_profile_contour(self, program: Program, index: int) -> bool:
        """Whether what the Profile Roughing at ``index`` leaves already has a
        Profile Contour after it: one whose stock comes from this roughing - or,
        for a rest roughing, from the roughing it rests on."""
        op = self.operation(program, index)
        if not isinstance(op, ProfileRoughing):
            return False
        profile_id = int(op.profilingParameters.profile_id or 0)
        source = op if not op.restMaterial else next(
            (o for o in reversed(program.operations[:index]) if isinstance(o, ProfileRoughing)
             and not o.restMaterial and int(o.profilingParameters.profile_id or 0) == profile_id), None)
        if source is None:
            return False
        return any(isinstance(o, ProfileContour) and self.inherited_stock_source(program, j) is source
                   for j, o in enumerate(program.operations) if j > index)

    def _tool_as_chosen(self, program: Program, index: int):
        """The cutting tool the operation at ``index`` cuts with: the Tool
        Library's while it is as chosen, else the one it was chosen as; None
        with none."""
        from teachinlathe.tooling.model.data_types import CuttingTool

        tool = self.tool_of(program, index)
        if tool is not None:
            return tool
        entry = self.tool_entry(program, index)
        if entry is None:
            return None
        try:
            return CuttingTool.from_json(entry.snapshot.get("cutting_tool") or {})
        except Exception:
            return None

    def save(self, program: Program) -> str:
        """Writes the program, completed (complete_operations) and stamped
        with when it was last edited"""
        self.complete_operations(program)
        program_tools.prune(program)
        now = datetime.now().strftime(TIMESTAMP_FORMAT)
        if not program.header.created_date:
            program.header.created_date = now
        program.header.last_edit = now
        return save_program_to_disk(program, self.programs_dir)

    def remember_last_operation(self, program: Program, op_index: int) -> None:
        """Stores the order of the open operation (0 for the header) so the
        program reopens there. Not an edit, so last_edit is left alone."""
        op = self.operation(program, op_index)
        last_operation = int(getattr(op, "order", 0) or 0) if op is not None else 0
        if program.header.last_operation == last_operation:
            return
        program.header.last_operation = last_operation
        try:
            save_program_to_disk(program, self.programs_dir)
        except Exception as e:
            log.error("failed to save the last operation: %s", e)

    @staticmethod
    def last_operation_index(program: Program) -> int:
        """Index of the operation whose order the header remembers, or -1 (header)."""
        last_operation = program.header.last_operation
        if last_operation:
            for i, op in enumerate(program.operations):
                if getattr(op, "order", None) == last_operation:
                    return i
        return -1

    def generate_gcode(self, program: Program) -> str:
        """Writes the program's G-code. Returns the .ngc path. Raises
        ToolsNotReady while a tool it cuts with is not as chosen."""
        from teachinlathe.conversational.gcode import build_ngc_from_program

        self.check_tools(program)
        gcode_dir, json_path = self.gcode_destination(program)
        return build_ngc_from_program(program, self._tool_library(), output_dir=gcode_dir, source_json=json_path)

    def gcode_job(self, program: Program):
        """What building the program's G-code away from the application
        takes (plan_worker's ``generate_gcode``): the program, where its
        G-code goes, and the Tool Library as it is now. Raises
        ToolsNotReady, as generate_gcode does."""
        from teachinlathe.tooling.model.tool_snapshot import ToolSnapshot

        self.complete_operations(program)
        self.check_tools(program)
        gcode_dir, json_path = self.gcode_destination(program)
        return program, gcode_dir, json_path, ToolSnapshot.of(self._tool_library())

    def check_tools(self, program: Program) -> None:
        """Raises ToolsNotReady, saying which operations, while an operation
        that cuts has no tool or one the Tool Library no longer has as it was."""
        from teachinlathe.conversational.gcode.gcode_builder import ToolsNotReady

        problems = program_tools.not_ready(program, self._tool_library())
        if problems:
            raise ToolsNotReady(problems)

    def gcode_destination(self, program: Program):
        """Where the program's G-code goes, and the program file the .ngc
        names in its ( File: <file>.json ) comment - the program's own and
        only JSON, which the Programs tab opens again for editing."""
        return self._ini.generated_programs_dir, program.filename or ""

    # ── operations ──────────────────────────────────────────────────────────

    @staticmethod
    def operation(program: Optional[Program], index: int):
        if program is None or not (0 <= index < len(program.operations)):
            return None
        return program.operations[index]

    @staticmethod
    def is_operation_type(op_type: str) -> bool:
        return op_type in operation_types

    def insert_operation(self, program: Program, op_type: str, index: int) -> int:
        return insert_default_operation(program, op_type, index, make=self._new_operation)

    def _new_operation(self, op_type: str, profiling_type=None):
        """A new operation of ``op_type``: the factory's, with the last values
        the operator gave one of its type (operation_defaults)."""
        op = make_default_operation(op_type, profiling_type=profiling_type)
        patch = self._defaults.patch_for(defaults_key(op_type, profiling_type))
        if patch:
            self._updaters[op_type][1](op, patch)
        return op

    def insert_define_profile(self, program: Program, profile_type: str, index: int) -> int:
        return insert_define_profile(program, profile_type, index)

    def next_profile_id(self, program: Program) -> int:
        return next_profile_id(program)

    def move_operation(self, program: Program, from_index: int, to_index: int) -> bool:
        return move_operation(program, from_index, to_index) is not None

    def delete_operation(self, program: Program, index: int) -> bool:
        return bool(delete_operation(program, index))

    def duplicate_operation(self, program: Program, index: int) -> int:
        """A copy of the operation, right after it. Returns where it went."""
        return duplicate_operation(program, index, index + 1)

    def add_profiling_finish(self, program: Program, index: int) -> int:
        return add_profiling_finish(program, index)

    def add_turning_finish(self, program: Program, index: int) -> int:
        return add_turning_finish(program, index, make=self._new_operation)

    def add_rest_roughing(self, program: Program, index: int) -> int:
        """For what the Profile Roughing at ``index`` leaves: right after it,
        a copy of the roughing set to rest material, with no tool chosen yet.
        Returns where the copy went."""
        source = self.operation(program, index)
        if not isinstance(source, ProfileRoughing):
            raise ValueError(f"operation {index} is not a Profile Roughing")
        rest_index = duplicate_operation(program, index, index + 1)
        program.operations[rest_index].restMaterial = True
        program.operations[rest_index].toolRef = None
        return rest_index

    def add_profile_contour(self, program: Program, index: int) -> int:
        """For what the Profile Roughing at ``index`` leaves: a Profile Contour
        on its profile, from its P1, with its stock to leave (add_profile_contour).
        Returns where it went."""
        return add_profile_contour(program, index, make=self._new_operation)

    def use_tool(self, program: Program, op_index: int, tool_no: int,
                 toolchange_position: PredefinedPosition = PredefinedPosition.G28,
                 scope: "program_tools.Scope" = program_tools.Scope.THIS) -> bool:
        """Have the operation at ``op_index`` cut with the tool in holder
        ``tool_no``, changed to at ``toolchange_position``; ``scope`` says
        which of the others cutting with its tool do too. False when there is
        no such operation, or the holder is empty."""
        op = self.operation(program, op_index)
        if not program_tools.needs_tool(op) or tool_no <= 0:
            return False
        return program_tools.choose_tool(program, op, int(tool_no), toolchange_position, scope,
                                         self._tool_library())

    def set_generate_gcode(self, program: Program, index: int, checked: bool) -> bool:
        op = self.operation(program, index)
        if op is None:
            return False
        op.generate_gcode = bool(checked)
        return True

    def set_optional_block(self, program: Program, index: int, checked: bool) -> bool:
        op = self.operation(program, index)
        if op is None:
            return False
        op.is_optional_block = bool(checked)
        return True

    def edit_operation(self, program: Program, op_type: str, index: int, payload: dict) -> bool:
        """What the operator changed in an operation's editor: applied
        (update_operation), and the operation, as it is then, what a new one
        of its type starts with (operation_defaults). False when the operation
        at ``index`` is not one of ``op_type``."""
        if not self.update_operation(program, op_type, index, payload):
            return False
        op = self.operation(program, index)
        key = defaults_key(op_type, profiling_type_of(op))
        if key is not None:
            self._defaults.remember(key, remembered_values(op_type, op.to_dict()))
        return True

    def update_operation(self, program: Program, op_type: str, index: int, payload: dict) -> bool:
        """Applies ``payload`` to the operation at ``index`` - an editor's
        (edit_operation) or complete_operations'. False when it is not one of
        ``op_type``."""
        op_class, update = self._updaters[op_type]
        op = self.operation(program, index)
        if op is None or (op_class is not None and not isinstance(op, op_class)):
            return False
        profile_before = int(op.profilingParameters.profile_id or 0) \
            if isinstance(op, (ProfileRoughing, ProfileContour)) else None
        update(op, payload)
        if op_type in ("profileRoughing", "profileContour"):
            if int(op.profilingParameters.profile_id or 0) != profile_before:
                # another profile: its X Start is worked out again from it
                # (complete_operations)
                op.profilingParameters.xStart = 0.0
            self._follow_profile_type(program, op, index)
        return True

    def update_header(self, program: Program, patch: dict, programs) -> bool:
        """The header changed by ``patch``, in its own shape (Header.patched).
        No name: the program is called by its id (program_<timestamp>). Refused
        - False, nothing changed - when another of ``programs`` has the name."""
        header = program.header.patched(patch)
        header.name = str(header.name or "").strip() or program.id
        if name_taken(header.name, programs, program):
            return False
        program.header.take(header)
        return True

    def add_dxf_profile(self, program: Program, index: int, dxf_file_path: str,
                        quarter_turns: int = 0) -> int:
        """A new Import DXF Profile at ``index``, its primitives read from the
        drawing, turned ``quarter_turns`` times 90° counter-clockwise. Raises
        when the drawing cannot be read - and then nothing is added. Returns
        where it went."""
        # read first: a drawing that gives no profile adds nothing
        primitives = self._read_dxf(dxf_file_path, quarter_turns).primitives
        at = self.insert_operation(program, ImportDxfProfile.TYPE, index)
        apply_define_profile_update(self.operation(program, at), {"profile_primitives": primitives})
        return at

    def import_dxf_profile(self, program: Program, op_index: int, dxf_file_path: str,
                           quarter_turns: int = 0) -> bool:
        """Reads the drawing, turned as for ``add_dxf_profile``, into the
        primitives of the Define Profile at ``op_index``. Raises when the
        drawing cannot be read; False when there is no such profile."""
        op = self.operation(program, op_index)
        if not isinstance(op, DefineProfile):
            return False
        apply_define_profile_update(op, {"profile_primitives": self._read_dxf(dxf_file_path, quarter_turns).primitives})
        return True

    def preview_dxf_profile(self, dxf_file_path: str, quarter_turns: int = 0) -> dict:
        """The profile the drawing, turned as for ``add_dxf_profile``, gives,
        and whether the drawing says which is the lathe's axis
        (``symmetryAmbiguous``: not)."""
        try:
            profile = self._read_dxf(dxf_file_path, quarter_turns)
        except Exception as e:
            return {"ok": False, "error": str(e), "primitives": [],
                    "symmetryAmbiguous": bool(getattr(e, "symmetry_ambiguous", False))}
        return {"ok": True, "error": "", "primitives": profile.primitives,
                "symmetryAmbiguous": profile.symmetry_ambiguous}

    def _read_dxf(self, dxf_file_path: str, quarter_turns: int):
        """The profile the drawing gives, turned ``quarter_turns`` times. The
        drawing is parsed, and each turn of it worked out, once while it stays
        as it is: previewing it turned, then importing it, reads nothing again."""
        from teachinlathe.conversational.store.dxf_profile_importer import (
            profile_from_segments, read_dxf_segments)

        path = str(dxf_file_path)
        try:
            st = os.stat(path)
        except OSError:
            key = None  # not there: the importer says so, in its own words
        else:
            key = (path, st.st_mtime_ns, st.st_size)
        if key is None or self._dxf_read is None or self._dxf_read[0] != key:
            self._dxf_read = (key, read_dxf_segments(path), {})
        _key, segments, profiles = self._dxf_read
        if quarter_turns not in profiles:
            profiles[quarter_turns] = profile_from_segments(segments, quarter_turns=quarter_turns)
        return profiles[quarter_turns]

    # ── what the editor's screens show ──────────────────────────────────────

    def details_payload(self, program: Program, index: int) -> Optional[dict]:
        """What the details pane shows for the header (-1) or an operation."""
        if index == -1:
            return _details_payload(program)
        op = self.operation(program, index)
        if op is None:
            return None
        data = self.with_workpiece(program, _details_payload(op))
        if not data:
            return None
        # the way the operation's tool turns, which is the only way its
        # spindle may turn: 3 (M3), 4 (M4), 0 with none
        try:
            tool = self._library_tool(program, index)
            data["_tool_spindle_direction"] = int(tool.spindle_direction) if tool is not None else 0
        except Exception as e:
            log.error("tool spindle direction failed: %s", e)
        return data

    def operation_payload(self, program: Program, index: int) -> dict:
        """An operation as its editor gets it, with the workpiece for profiles."""
        op = self.operation(program, index)
        return self.with_workpiece(program, _details_payload(op)) if op is not None else {}

    @staticmethod
    def with_workpiece(program: Optional[Program], payload):
        """A profile's payload carries the program's workpiece, for the drawing."""
        if not isinstance(payload, dict) or payload.get("type") not in (DefineProfile.TYPE, ImportDxfProfile.TYPE):
            return payload
        workpiece = program.header.workpiece if program is not None else None
        if workpiece is not None and hasattr(workpiece, "to_dict"):
            enriched = dict(payload)
            enriched["workpiece"] = workpiece.to_dict()
            return enriched
        return payload

    @staticmethod
    def workpiece(program: Optional[Program]) -> dict:
        """The program header's workpiece, as its dict, or {}."""
        workpiece = program.header.workpiece if program is not None else None
        return workpiece.to_dict() if workpiece is not None and hasattr(workpiece, "to_dict") else {}

    @staticmethod
    def resolve_profile_type(program: Optional[Program], profile_id, before_index=None):
        """The ProfilingType of the DefineProfile with the given id, or None."""
        if program is None or not profile_id:
            return None
        operations = program.operations
        if before_index is not None and before_index >= 0:
            operations = operations[:before_index]
        for op in operations:
            if isinstance(op, DefineProfile) and int(op.profile_id) == int(profile_id):
                return op.profile_type
        return None

    @staticmethod
    def profiles_before(program: Optional[Program], before_index: int) -> List[DefineProfile]:
        """The Define Profiles above ``before_index``, in the program's order,
        the first of each id - the one its G-code subroutine is."""
        if program is None:
            return []
        out, seen = [], set()
        for op in program.operations[:max(before_index, 0)]:
            if isinstance(op, DefineProfile) and int(op.profile_id) not in seen:
                seen.add(int(op.profile_id))
                out.append(op)
        return out

    def profile_before(self, program: Optional[Program], before_index: int, profile_id: int) -> dict:
        """The Define Profile ``profile_id`` above ``before_index``, as its
        details payload, or {}: the profile a Profile Roughing or Contour there
        cuts."""
        profile = next((op for op in self.profiles_before(program, before_index)
                        if int(op.profile_id) == int(profile_id or 0)), None)
        if profile is None:
            return {}
        return self.with_workpiece(program, _details_payload(profile)) or {}

    def radial_profile_before(self, program: Optional[Program], before_index: int, profile_id: int) -> dict:
        """The Define Radial Profile ``profile_id`` above ``before_index`` -
        the last one above with no id - as its details payload, or {}."""
        if program is None:
            return {}
        for op in reversed(program.operations[:max(before_index, 0)]):
            if isinstance(op, DefineRadialProfile) and (not profile_id or int(op.profile_id) == int(profile_id)):
                return _details_payload(op) or {}
        return {}

    def tool_entry(self, program: Optional[Program], index: int):
        """The program's tool (a ProgramTool) the operation at ``index`` cuts
        with, or None."""
        op = self.operation(program, index)
        return program.tool_of(op) if op is not None else None

    def tool_check(self, program: Optional[Program], index: int) -> "program_tools.ToolCheck":
        """Whether the Tool Library still has the tool the operation at
        ``index`` cuts with, as it was chosen."""
        op = self.operation(program, index)
        if op is None:
            return program_tools.ToolCheck(program_tools.ToolStatus.NONE)
        return program_tools.check_for(program, op, self._tool_library())

    @staticmethod
    def tool_change_position():
        """(x, z, custom): where M6 takes the tool, machine coordinates (X a
        radius) - the operator's, set on the Manual Turning tab (custom), or
        the INI's."""
        from teachinlathe.core.predefined_positions_repository import predefined_positions
        return predefined_positions().tool_change_position()

    def suitable_tool_nos(self, program: Optional[Program], index: int) -> list:
        """The holders - T numbers - whose tool the operation at ``index``
        can cut with (tool_fit), ready or not."""
        from teachinlathe.conversational.logic import tool_fit
        op = self.operation(program, index)
        if op is None:
            return []
        library = self._tool_library()
        holders = library.holders.values() if isinstance(library.holders, dict) else library.holders
        return sorted(h.tool_holder_id for h in holders
                      if tool_fit.fits(program, op, library.tool_in(h.tool_holder_id)))

    def tool_users_below(self, program: Optional[Program], index: int) -> int:
        """How many operations cut with the tool of the one at ``index``,
        from it down, it included; 0 with none."""
        op = self.operation(program, index)
        if op is None or program.tool_of(op) is None:
            return 0
        return len(program_tools.users_from(program, op))

    def _library_tool(self, program, index):
        """The cutting tool in the holder of the operation's tool, from the
        Tool Library - only while it is the tool chosen (ToolStatus.OK); None
        else."""
        entry = self.tool_entry(program, index)
        if entry is None or self.tool_check(program, index).status is not program_tools.ToolStatus.OK:
            return None
        return self._tool_library().tool_in(int(entry.tool_holder_id))

    # ── picking up a thread (Thread Repair) ────────────────────────────────

    #: the spindle's pins a pick-up reads: its angle past the index
    #: (spindle_angle.comp's, 0..360), whether an index has been seen, so
    #: that angle means something, and whether it turns
    _SPINDLE_PINS = (TeachInLatheComponent.PinSpindleOrientation,
                     TeachInLatheComponent.PinSpindleAngleReferenced,
                     TeachInLatheComponent.PinSpindleIsOn)

    def _pins(self):
        if self._hal is None:
            self._hal = TeachInLatheComponent()
        return self._hal.comp

    def notify_spindle(self, callback) -> None:
        """Call ``callback`` whenever the spindle's angle, whether it is
        referenced or whether it turns changes."""
        comp = self._pins()
        for pin in self._SPINDLE_PINS:
            comp.addListener(pin, callback)

    def spindle_angle(self) -> float:
        """The spindle's angle past its index, degrees, 0 <= angle < 360."""
        return float(self._pins().getPin(TeachInLatheComponent.PinSpindleOrientation).value) % 360.0

    def spindle_angle_referenced(self) -> bool:
        """Whether the spindle's index has been seen: its angle means something."""
        return bool(self._pins().getPin(TeachInLatheComponent.PinSpindleAngleReferenced).value)

    def _spindle_turning(self) -> bool:
        return bool(self._pins().getPin(TeachInLatheComponent.PinSpindleIsOn).value)

    def positions(self):
        """The axes' positions (Positions)."""
        if self._positions is None:
            from teachinlathe.core.positions_repository import Positions
            self._positions = Positions()
        return self._positions

    def loaded_tool_signal(self):
        """The signal the current loaded tool changes by."""
        return self._tool_library().currentLoadedToolChanged

    def loaded_tool(self):
        """The current loaded tool: (its T number, 0 for none; whether it is
        a threading tool, OD or ID)."""
        from teachinlathe.tooling.model.data_types import ToolKind, kind_of
        library = self._tool_library()
        tool_no = int(library.current_loaded_tool or 0)
        tool = library.tool_in(tool_no) if tool_no else None
        threading = tool is not None and kind_of(tool) in (ToolKind.OD_THREADING, ToolKind.ID_THREADING)
        return tool_no, threading

    def _pick_up_inputs(self, program: Optional[Program], index: int):
        entry = self.tool_entry(program, index)
        tool_no = int(entry.tool_holder_id) if entry is not None else 0
        return (tool_no, int(self._tool_library().current_loaded_tool or 0), self._spindle_turning(),
                self.spindle_angle_referenced())

    def pick_up_refusal(self, program: Optional[Program], index: int) -> Optional[PickUpRefusal]:
        """Why the thread of the Thread Repair at ``index`` cannot be picked
        up now; None when it can."""
        return thread_pick_up.pick_up_refusal(*self._pick_up_inputs(program, index))

    def pick_up_thread(self, program: Program, index: int):
        """Where the thread of the Thread Repair at ``index`` is picked up if
        it is now - the tool's tip and the spindle where they stand (a
        ThreadReference, for its ``reference``) - or why it cannot be (a
        PickUpRefusal)."""
        result = thread_pick_up.pick_up(*self._pick_up_inputs(program, index),
                                        z=self.positions().teachInZ(), spindle_angle=self.spindle_angle())
        if isinstance(result, PickUpRefusal):
            log.info("thread not picked up: %s", result.value)
        else:
            log.info("thread picked up with T%d at Z%.3f, spindle at %.1f deg",
                     result.tool_no, result.z, result.spindle_angle)
        return result

    def tool_of(self, program: Optional[Program], index: int):
        """The cutting tool (a CuttingTool) the operation at ``index`` cuts
        with; None with none, or one not as chosen."""
        return self._library_tool(program, index)

    @staticmethod
    def facing_preview(op_data: dict):
        """What a Facing would cut as its editor has it - ``op_data``, the
        operation's dict - an OperationPreview."""
        from teachinlathe.conversational.gcode.operations.facing import facing_preview
        return facing_preview(Operation.from_dict(op_data))

    @staticmethod
    def parting_preview(op_data: dict):
        """What a Parting would cut as its editor has it - ``op_data``, the
        operation's dict - an OperationPreview."""
        from teachinlathe.conversational.gcode.operations.parting import parting_preview
        return parting_preview(Operation.from_dict(op_data))

    @staticmethod
    def drilling_preview(op_data: dict):
        """What a Drilling would cut as its editor has it - ``op_data``, the
        operation's dict - an OperationPreview."""
        from teachinlathe.conversational.gcode.operations.drilling import drilling_preview
        return drilling_preview(Operation.from_dict(op_data))

    def profile_cut(self, program, op_index: int, op_data: dict):
        """The Profile Roughing or Contour at ``op_index`` as its editor has
        it - ``op_data``, the operation's dict - with what it is planned
        against in the program, as its G-code is (a ProfileCut), but the
        stock it finds: that is worked out where it is planned
        (roughing_preview_job). It pickles, so it can go to the planning
        worker as it is."""
        from teachinlathe.conversational.gcode.operations.profiling.operation_input import profile_cut
        return profile_cut(program, op_index, Operation.from_dict(op_data), self._tool_library())

    def profile_x_start_default(self, program, op_index: int) -> Optional[float]:
        """Where the Profile Roughing or Contour at ``op_index`` starts in X
        when it has no X Start of its own: the profile's largest diameter plus
        the tool clearance's X - a roughing of an ID profile, the diameter the profile
        ends on; a contour, plus its initial stock and CONTOUR_START_CLEARANCE.
        None without a profile."""
        from teachinlathe.conversational.gcode.operations.profiling.geometry import path_last_x, path_x_max
        from teachinlathe.conversational.gcode.operations.profiling.operation_input import (
            profile_cut, resolve_profile,
        )
        op = self.operation(program, op_index)
        if not isinstance(op, (ProfileRoughing, ProfileContour)):
            return None
        cut = profile_cut(program, op_index, op, self._tool_library())
        path = resolve_profile(cut)
        if not path:
            return None
        if isinstance(op, ProfileRoughing) and cut.profile.profile_type == ProfilingType.ID:
            return path_last_x(path)
        x_max = path_x_max(path)
        if x_max is None:
            return None
        if isinstance(op, ProfileContour):
            # out from the stock on it, an OD one: the stock it inherits, when
            # it does
            if cut.profile.profile_type == ProfilingType.ID:
                return x_max + CONTOUR_START_CLEARANCE
            roughing = self.inherited_stock_source(program, op_index) if op.stockInherited else None
            stock = roughing.stockToLeave if roughing is not None else op.initialStockToLeave
            return x_max + 2 * float(stock.stockToLeaveX) + CONTOUR_START_CLEARANCE
        return x_max + float(op.cuttingParameters.toolClearance.x)

    def roughing_preview_job(self, program, op_index: int, cut):
        """What the planning worker's ``profile_roughing_preview`` takes for
        ``cut``, the Profile Roughing at ``op_index``: it, and the program
        and the Tool Library as they are now, which the stock it finds is
        worked out from there."""
        from teachinlathe.tooling.model.tool_snapshot import ToolSnapshot
        return cut, program, op_index, ToolSnapshot.of(self._tool_library())

    def stock_problems_job(self, program):
        """The args of the planning worker's ``stock_problems``: the program
        and the Tool Library as it is now."""
        from teachinlathe.tooling.model.tool_snapshot import ToolSnapshot
        return program, ToolSnapshot.of(self._tool_library())

    def profile_roughing_preview_key(self, program, op_index: int, cut) -> str:
        """What a Profile Roughing's preview of ``cut``, at ``op_index`` of
        ``program``, depends on: its plan's inputs (roughing_plan_key) and
        what the stock it finds is worked out from (stock_key) - known
        without working that out."""
        from teachinlathe.conversational.gcode.operations.profile_roughing import roughing_plan_key
        from teachinlathe.conversational.gcode.operations.profiling.plan_cache import plan_key
        from teachinlathe.conversational.gcode.stock import stock_key
        return plan_key(plan=roughing_plan_key(cut), stock=stock_key(program, op_index, self._tool_library()))

    def profile_contour_preview(self, program, op_index: int, op_data: dict):
        """What the Profile Contour at ``op_index`` would cut with ``op_data``;
        see profile_contour_preview."""
        from teachinlathe.conversational.gcode.operations.profile_contour import profile_contour_preview
        return profile_contour_preview(self.profile_cut(program, op_index, op_data))

    def groove_cut(self, program, op_index: int, op_data: dict):
        """The groove operation at ``op_index`` as its editor has
        it - ``op_data``, the operation's dict - with what it is cut against
        in the program, as its G-code is (a GrooveCut)."""
        from teachinlathe.conversational.gcode.operations.profiling.operation_input import groove_cut, with_stock
        tools = self._tool_library()
        return with_stock(groove_cut(program, op_index, Operation.from_dict(op_data), tools), program, op_index, tools)

    def groove_preview(self, program, op_index: int, op_data: dict):
        """What the groove operation at ``op_index`` would cut with
        ``op_data`` - a Groove Finishing with the stock the roughing of its
        profile above left; see operations.groove_preview."""
        from teachinlathe.conversational.gcode.operations import groove_preview
        return groove_preview(self.groove_cut(program, op_index, op_data))

    # ── the edit each operation type takes ──────────────────────────────────

    @staticmethod
    def _update_position_at(op, p):
        apply_operation_update(op, p)
        apply_position_details_update(getattr(op, "position_details", None), p.get("position_details"))

    @staticmethod
    def _update_facing(op, p):
        apply_turnable_operation_update(op, p)
        apply_cutting_update(op.cuttingParameters, p.get("cutting_parameters"))
        apply_geometry_update(op.geometryParameters, p.get("geometry_parameters"))
        apply_m1_update(op.m1Parameters, p.get("m1_parameters"))
        _set_if_given(op, p, "z_end_becomes_new_z0", "zEndBecomesNewZ0", bool)

    @staticmethod
    def _update_turning(op, p):
        apply_turnable_operation_update(op, p)
        apply_turning_cutting_update(op.cuttingParameters, p.get("cutting_parameters"))
        apply_turning_geometry_update(op.geometryParameters, p.get("geometry_parameters"))
        apply_stock_to_leave_update(op.stockToLeave, p.get("stock_to_leave"))
        apply_m1_update(op.m1Parameters, p.get("m1_parameters"))
        strategy = p.get("profile_roughing_strategy")
        if isinstance(strategy, dict) and strategy.get("pass_type") in ("axial", "radial"):
            from teachinlathe.conversational.model.data_types import PassType
            op.passType = PassType(strategy["pass_type"])

    @staticmethod
    def _update_turning_finish(op, p):
        apply_turnable_operation_update(op, p)
        if isinstance(p.get("finishing_direction"), str):
            from teachinlathe.conversational.model.data_types import FinishingDirection
            try:
                op.finishingDirection = FinishingDirection(p["finishing_direction"])
            except ValueError:
                pass
        _set_if_given(op, p, "p1_x", "p1X", float)
        _set_if_given(op, p, "p1_z", "p1Z", float)
        _set_if_given(op, p, "add_undercut", "addUndercut", bool)
        apply_tool_clearance_update(op, p)
        ConversationalUseCase._update_initial_stock(op, p)
        undercut = p.get("undercut_parameters")
        if isinstance(undercut, dict):
            from teachinlathe.conversational.model.data_types import TurningUndercutParameters
            op.undercutParameters = TurningUndercutParameters.from_dict(undercut)
        apply_m1_update(op.m1Parameters, p.get("m1_parameters"))

    @staticmethod
    def _update_profiling(op, p):
        apply_turnable_operation_update(op, p)
        apply_profiling_cutting_update(op.cuttingParameters, p.get("cutting_parameters"))
        apply_profiling_parameters_update(op.profilingParameters, p.get("profiling_parameters"))
        apply_profiling_options_update(op.profilingOptions, p.get("profiling_options"))

    @staticmethod
    def _update_knurling(op, p):
        apply_turnable_operation_update(op, p)
        apply_knurling_cutting_update(op.cuttingParameters, p.get("cutting_parameters"))
        apply_geometry_update(op.geometryParameters, p.get("geometry_parameters"))
        apply_m1_update(op.m1Parameters, p.get("m1_parameters"))

    @staticmethod
    def _update_profile_roughing(op, p):
        apply_turnable_operation_update(op, p)
        apply_cutting_update(op.cuttingParameters, p.get("cutting_parameters"))
        apply_profiling_parameters_update(op.profilingParameters, p.get("profiling_parameters"))
        apply_profile_roughing_strategy_update(op.profileRoughingStrategy, p.get("profile_roughing_strategy"))
        apply_stock_to_leave_update(op.stockToLeave, p.get("stock_to_leave"))
        apply_m1_update(op.m1Parameters, p.get("m1_parameters"))
        _set_if_given(op, p, "rest_material", "restMaterial", bool)

    @staticmethod
    def _update_profile_contour(op, p):
        apply_turnable_operation_update(op, p)
        apply_profiling_parameters_update(op.profilingParameters, p.get("profiling_parameters"))
        apply_profile_contour_strategy_update(op.profileContourStrategy, p.get("profile_contour_strategy"))
        apply_tool_clearance_update(op, p)
        ConversationalUseCase._update_initial_stock(op, p)
        apply_m1_update(op.m1Parameters, p.get("m1_parameters"))

    @staticmethod
    def _update_initial_stock(op, p):
        """What a Profile Contour and a Turning-Finish both take: the initial
        stock - the operator's own once edited, unless the patch says it is
        inherited still (complete_operations) - and the passes."""
        if isinstance(p.get("initial_stock_to_leave"), dict):
            apply_stock_to_leave_update(op.initialStockToLeave, p["initial_stock_to_leave"])
            op.stockInherited = bool(p.get("initial_stock_inherited", False))
        _set_if_given(op, p, "initial_stock_inherited", "stockInherited", bool)
        _set_if_given(op, p, "passes_count", "passesCount", passes_count)

    def _follow_profile_type(self, program, op, index):
        """A roughing or contour pass cuts OD or ID as the profile it follows is."""
        profile_id = int(getattr(op.profilingParameters, "profile_id", 0) or 0)
        resolved_type = self.resolve_profile_type(program, profile_id, index)
        if resolved_type is None:
            return
        if isinstance(op, ProfileRoughing):
            op.profileRoughingStrategy.profiling_type = resolved_type
        else:
            op.profileContourStrategy.profiling_type = resolved_type

    @staticmethod
    def _update_groove_with_stock(op, p):
        """What a Groove Roughing and a BiDirectional Grooving both take: the
        speeds and feeds, the stock to leave and the inspection stop."""
        apply_turnable_operation_update(op, p)
        apply_stock_to_leave_update(op.stockToLeave, p.get("stock_to_leave"))
        _set_if_given(op, p, "stock_to_leave_enabled", "stockToLeaveEnabled", bool)
        apply_m1_update(op.m1Parameters, p.get("m1_parameters"))

    @staticmethod
    def _update_groove_roughing(op, p):
        ConversationalUseCase._update_groove_with_stock(op, p)
        apply_groove_roughing_cutting_update(op.cuttingParameters, p.get("cutting_parameters"))
        apply_groove_roughing_parameters_update(op.roughingParameters, p.get("roughing_parameters"))

    @staticmethod
    def _update_groove_bidirectional(op, p):
        ConversationalUseCase._update_groove_with_stock(op, p)
        apply_groove_bidirectional_cutting_update(op.cuttingParameters, p.get("cutting_parameters"))
        apply_groove_bidirectional_parameters_update(op.groovingParameters, p.get("grooving_parameters"))

    @staticmethod
    def _update_groove_finishing(op, p):
        apply_turnable_operation_update(op, p)
        apply_groove_finishing_cutting_update(op.cuttingParameters, p.get("cutting_parameters"))
        apply_groove_finishing_parameters_update(op.finishingParameters, p.get("finishing_parameters"))

    @staticmethod
    def _update_drilling(op, p):
        apply_turnable_operation_update(op, p)
        apply_drilling_update(op.drillingParameters, p.get("drilling_parameters"))
        apply_m1_update(op.m1Parameters, p.get("m1_parameters"))

    @staticmethod
    def _update_parting(op, p):
        apply_turnable_operation_update(op, p)
        apply_parting_update(op.partingParameters, p.get("parting_parameters"))
        apply_edge_break_update(op.edgeBreak, p.get("edge_break"))

    @staticmethod
    def _update_tapping(op, p):
        apply_turnable_operation_update(op, p)
        apply_tapping_update(op.tappingParameters, p.get("tapping_parameters"))
        apply_m1_update(op.m1Parameters, p.get("m1_parameters"))

    @staticmethod
    def _update_g33_threading(op, p):
        apply_turnable_operation_update(op, p)
        apply_g33_threading_update(op, p)
        apply_m1_update(op.m1Parameters, p.get("m1_parameters"))

    @staticmethod
    def _update_thread_repair(op, p):
        apply_turnable_operation_update(op, p)
        apply_thread_repair_update(op, p)
        apply_m1_update(op.m1Parameters, p.get("m1_parameters"))
