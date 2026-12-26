import json
import math
from dataclasses import dataclass, field, fields
from enum import Enum
from typing import Any, ClassVar, Dict, List, Optional, Tuple, Type

from teachinlathe.tooling.model.data_types import SpindleDirection


class MoveSequence(Enum):
    XZ = "xz"
    ZX = "zx"
    BOTH = "both"


class Strategy(Enum):
    ROUGH = "rough"
    FINISH = "finish"


class SpindleMode(str, Enum):
    RPM = "rpm"
    CSS = "css"


class ThreadLocation(Enum):
    OD = "OD"
    ID = "ID"


class ThreadForm(str, Enum):
    """A thread's form - its profile. Each has the included angle of its
    flanks (``angle``, degrees); more forms to come."""
    METRIC = "metric"
    WHITWORTH = "whitworth"

    @property
    def angle(self) -> float:
        return THREAD_FORM_ANGLES[self]


#: The included angle between a thread's flanks, degrees, by form.
THREAD_FORM_ANGLES = {
    ThreadForm.METRIC: 60.0,
    ThreadForm.WHITWORTH: 55.0,
}


class G33ThreadPassType(str, Enum):
    ROUGHING = "ROUGHING"
    SPRING = "SPRING"


class ThreadInfeed(Enum):
    """How a G33 thread's passes go in. CONSTANT_AREA: along the flank, at
    the infeed angle, each pass taking the same area - its depth growing as
    the square root of its number (G76 R2). CONSTANT_DEPTH: radially, down
    the middle of the groove, each pass as deep as the one before (G76 R1
    with no Q)."""
    CONSTANT_AREA = "constant_area"
    CONSTANT_DEPTH = "constant_depth"

    @property
    def degression(self) -> float:
        """G76's R: a pass's depth goes as its number to the power 1/R."""
        return 2.0 if self is ThreadInfeed.CONSTANT_AREA else 1.0

    @staticmethod
    def of(value) -> "ThreadInfeed":
        if isinstance(value, ThreadInfeed):
            return value
        try:
            return ThreadInfeed(str(value).lower())
        except ValueError:
            return ThreadInfeed.CONSTANT_AREA


class TaperLength(Enum):
    """How long a thread's entry or exit taper is, along Z: none, a number of
    turns (of the lead), or what a slope at an angle to the Z axis makes over
    the thread's height."""
    NONE = "none"
    TURNS = "turns"
    ANGLE = "angle"


@dataclass
class ThreadTaper:
    """A thread's entry or exit taper (G76's L and E): over its length along
    Z the tool goes the whole thread height - radial - in or out, still
    synchronized with the spindle. ``turns``: its length in turns of the lead
    (TURNS); ``angle``: the slope's angle to the Z axis, degrees (ANGLE) -
    45° is as long as the thread is high."""
    mode: TaperLength = TaperLength.NONE
    turns: float = 1.0
    angle: float = 45.0

    def length(self, thread_height: float, lead: float) -> float:
        """Its length along Z, for a thread ``thread_height`` high (radial)
        of ``lead`` a turn; 0 for none."""
        if self.mode is TaperLength.TURNS:
            return abs(float(self.turns)) * float(lead)
        if self.mode is TaperLength.ANGLE:
            angle = float(self.angle)
            if not 0.0 < angle < 90.0:
                raise ValueError(f"the taper's angle must be between 0° and 90°, not {angle:g}°")
            return float(thread_height) / math.tan(math.radians(angle))
        return 0.0

    @staticmethod
    def from_dict(data) -> "ThreadTaper":
        data = data if isinstance(data, dict) else {}
        try:
            mode = TaperLength(str(data.get("mode", TaperLength.NONE.value)).lower())
        except ValueError:
            mode = TaperLength.NONE
        return ThreadTaper(mode=mode, turns=abs(float(data.get("turns", 1.0) or 0.0)),
                           angle=float(data.get("angle", 45.0) or 0.0))

    def to_dict(self) -> Dict[str, Any]:
        return {"mode": self.mode.value, "turns": float(self.turns), "angle": float(self.angle)}


class BlendType(Enum):
    NONE = "none"
    CHAMFER = "chamfer"
    FILLET = "fillet"
    UNDERCUT_DIN509 = "undercut_din509"


class PredefinedPosition(str, Enum):
    G28 = "G28"
    G30 = "G30"


class InspectPosition(str, Enum):
    """Where Pause to Inspect stops: at the position stored in G28, at G30's,
    or where the tool is (IN_PLACE - offered by Drilling and Tapping)."""
    G28 = "G28"
    G30 = "G30"
    IN_PLACE = "IN_PLACE"


class AfterLastOperation(str, Enum):
    DO_NOTHING = "do_nothing"
    G28 = "g28"
    G30 = "g30"

    @property
    def gcode(self) -> str:
        """Word emitted before M30; empty when nothing should be done."""
        return "" if self is AfterLastOperation.DO_NOTHING else self.value.upper()


class ProfilingType(str, Enum):
    OD = "od"
    ID = "id"


class PassType(str, Enum):
    AXIAL = "axial"
    RADIAL = "radial"
    DIAGONAL_INTERIOR = "diagonal_interior"
    DIAGONAL_EXTERIOR = "diagonal_exterior"


class FinishingDirection(str, Enum):
    TOWARDS_Z_MINUS = "towards_z_minus"
    TOWARDS_Z_PLUS = "towards_z_plus"


@dataclass
class TurningUndercutParameters:
    radius: float = 0.4
    depth: float = 0.4
    length: float = 2.5

    @staticmethod
    def from_dict(data):
        data = data if isinstance(data, dict) else {}
        return TurningUndercutParameters(
            radius=float(data.get("radius", 0.4) or 0.4),
            depth=float(data.get("depth", 0.4) or 0.4),
            length=float(data.get("length", 2.5) or 2.5),
        )

    def to_dict(self):
        return {"radius": float(self.radius), "depth": float(self.depth), "length": float(self.length)}


class GrooveRoughingStrategy(str, Enum):
    START_RIGHT = "start_right"
    START_LEFT = "start_left"
    START_CENTER = "start_center"


class GrooveFinishingStrategy(str, Enum):
    TOWARDS_LEFT = "towards_left"
    TOWARDS_RIGHT = "towards_right"
    TOWARDS_CENTER = "towards_center"


# ------------------------------ Core header ----------------------------------

@dataclass
class Workpiece:
    material: str
    external_diameter: float
    internal_diameter: float
    stickout_length: float
    stock_length: float = 0.0

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "Workpiece":
        return Workpiece(
            material=str(data.get("material", "")),
            external_diameter=float(data.get("external_diameter", 0.0) or 0.0),
            internal_diameter=float(data.get("internal_diameter", 0.0) or 0.0),
            stickout_length=float(data.get("stickout_length", 0.0) or 0.0),
            stock_length=float(data.get("stock_length", 0.0) or 0.0),
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "material": self.material,
            "external_diameter": self.external_diameter,
            "internal_diameter": self.internal_diameter,
            "stickout_length": self.stickout_length,
            "stock_length": self.stock_length,
        }


@dataclass
class Header:
    name: str
    created_date: str
    last_edit: str
    datum: int  # the work offset's P number, 1 (G54) .. 6 (G59); saved as "G54".."G59"
    units: str
    workpiece: Workpiece
    after_last_operation: AfterLastOperation = AfterLastOperation.DO_NOTHING
    # order of the operation open when G-code was last generated; 0 = header
    last_operation: int = 0

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "Header":
        created_date = data.get("created_date")
        if created_date is None:
            created_date = data.get("last_edit", "")
        try:
            after_last = AfterLastOperation(
                str(data.get("after_last_operation", AfterLastOperation.DO_NOTHING.value)).lower())
        except ValueError:
            after_last = AfterLastOperation.DO_NOTHING
        try:
            last_operation = int(data.get("last_operation", 0) or 0)
        except (TypeError, ValueError):
            last_operation = 0
        return Header(
            name=data["name"],
            created_date=str(created_date),
            last_edit=data["last_edit"],
            datum=Header.datum_from_value(data["datum"]),
            units=data["units"],
            workpiece=Workpiece.from_dict(data["workpiece"]),
            after_last_operation=after_last,
            last_operation=last_operation
        )

    @staticmethod
    def datum_from_value(value: Any) -> int:
        """P number from "G54".."G59", or from the bare 1..6 older programs saved."""
        try:
            text = str(value).strip().upper()
            number = int(text[1:]) - 53 if text.startswith("G") else int(text)
        except (TypeError, ValueError):
            return 1
        return number if 1 <= number <= 6 else 1

    @property
    def datum_code(self) -> str:
        return f"G{53 + int(self.datum)}"

    def patched(self, patch: Dict[str, Any]) -> "Header":
        """The header with ``patch`` in it: only the fields it names, in the
        header's own shape (``{"workpiece": {"stock_length": 80}}``), read as
        from_dict reads a saved one."""
        return Header.from_dict(_merged(self.to_dict(), patch))

    def take(self, other: "Header") -> None:
        """Every field of ``other``, on this header: the program keeps its
        header object."""
        for f in fields(Header):
            setattr(self, f.name, getattr(other, f.name))

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "created_date": self.created_date,
            "last_edit": self.last_edit,
            "datum": self.datum_code,
            "units": self.units,
            "after_last_operation": self.after_last_operation.value,
            "last_operation": self.last_operation,
            "workpiece": self.workpiece.to_dict()
        }


def _merged(base: Dict[str, Any], patch: Dict[str, Any]) -> Dict[str, Any]:
    """``base`` with ``patch`` in it, a nested dict merged field by field."""
    merged = dict(base)
    for key, value in (patch or {}).items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merged(merged[key], value)
        else:
            merged[key] = value
    return merged


def _od_or_id(profiling_type) -> str:
    """"OD" or "ID", as an operation's name says which side it cuts."""
    return "ID" if ProfilingType(profiling_type) is ProfilingType.ID else "OD"


# ---------------------------- Base Operation ---------------------------------

@dataclass
class Operation:
    order: int
    type: str
    generate_gcode: bool
    is_optional_block: bool

    @classmethod
    def from_dict(cls, data: dict) -> "Operation":
        op_type = data.get("type")
        if op_type not in operation_types:
            raise ValueError(f"Unknown operation type: {op_type}")
        op = operation_types[op_type].from_dict(data)
        if isinstance(op, TurnableOperation):
            ref = data.get("tool_ref")
            op.toolRef = int(ref) if ref is not None else None
        return op

    def display_name(self) -> str:
        """What the operation is called, in the program's list and its G-code."""
        return type(self).__name__

    def to_dict(self) -> Dict[str, Any]:
        return {
            "order": self.order,
            "type": self.type,
            "generate_gcode": self.generate_gcode,
            "is_optional_block": self.is_optional_block
        }


# --------------------------- Speeds and feeds --------------------------------

@dataclass
class SpeedsAndFeeds:
    """How an operation turns the spindle and feeds the tool: the way it
    turns (M3 / M4), its speed - RPM, or CSS up to a maximum - and the feed,
    mm/rev: ``feed_rate`` for every operation that feeds (not a threading,
    a tapping or a knurling: they go by the pitch), ``feed_rate_2`` Parting's
    second, from Second Feed X on."""
    direction: SpindleDirection
    mode: SpindleMode
    rpm_value: Optional[int] = None
    css_value: Optional[int] = None
    css_max_speed: Optional[int] = None
    feed_rate: Optional[float] = None
    feed_rate_2: Optional[float] = None

    DEFAULT_RPM = 1000
    DEFAULT_CSS_VALUE = 100
    DEFAULT_CSS_MAX = 1000
    #: mm/rev an operation that feeds is cut at while it has no feed set
    DEFAULT_FEED_RATE = 0.1

    @property
    def feed(self) -> float:
        """The feed, mm/rev: ``feed_rate``, DEFAULT_FEED_RATE with none."""
        return float(self.feed_rate) if self.feed_rate is not None else self.DEFAULT_FEED_RATE

    @property
    def sign(self) -> int:
        """The direction as the subroutines take it: 1 M3, -1 M4."""
        return 1 if self.direction == SpindleDirection.M3 else -1

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "SpeedsAndFeeds":
        if not isinstance(data, dict):
            raise ValueError("Speeds and feeds must be an object")
        mode_str = data.get("mode")
        if mode_str not in (m.value for m in SpindleMode):
            raise ValueError(f"Invalid spindle mode: {mode_str!r}")

        def as_opt_int(v):
            return None if v is None or (isinstance(v, str) and v.strip() == "") else int(v)

        def as_opt_float(v):
            return None if v is None or (isinstance(v, str) and v.strip() == "") else float(v)

        return SpeedsAndFeeds(
            direction=SpindleDirection[str(data.get("direction", SpindleDirection.M4.name))],
            mode=SpindleMode(mode_str),
            rpm_value=as_opt_int(data.get("rpm_value")),
            css_value=as_opt_int(data.get("css_value")),
            css_max_speed=as_opt_int(data.get("css_max_speed")),
            feed_rate=as_opt_float(data.get("feed_rate")),
            feed_rate_2=as_opt_float(data.get("feed_rate_2")),
        )

    def to_dict(self) -> Dict[str, Any]:
        out = {
            "direction": self.direction.name,
            "mode": self.mode.value,
        }
        if self.rpm_value is not None:
            out["rpm_value"] = int(self.rpm_value)
        if self.css_value is not None:
            out["css_value"] = int(self.css_value)
        if self.css_max_speed is not None:
            out["css_max_speed"] = int(self.css_max_speed)
        if self.feed_rate is not None:
            out["feed_rate"] = float(self.feed_rate)
        if self.feed_rate_2 is not None:
            out["feed_rate_2"] = float(self.feed_rate_2)
        return out

# --------- TurnableOperation: all spindle-using ops inherit from this --------

@dataclass
class TurnableOperation(Operation):
    """An operation that cuts, so needs a tool: ``toolRef``, the id of one of
    the program's tools (Program.tools); None while none is chosen."""
    speedsAndFeeds: SpeedsAndFeeds
    toolRef: Optional[int] = field(default=None, kw_only=True)

    def to_dict(self) -> Dict[str, Any]:
        base = super().to_dict()
        if self.toolRef is not None:
            base["tool_ref"] = int(self.toolRef)
        return base

    @staticmethod
    def _parse_speeds_and_feeds(data: Dict[str, Any]) -> SpeedsAndFeeds:
        sf = data.get("speeds_and_feeds")
        if sf is None:
            raise ValueError("Missing required 'speeds_and_feeds' block for turnable operation")
        return SpeedsAndFeeds.from_dict(sf)

    def _add_speeds_and_feeds_to(self, base: Dict[str, Any]) -> Dict[str, Any]:
        base["speeds_and_feeds"] = self.speedsAndFeeds.to_dict()
        return base


# --------------------------- Tool change (no spindle) ------------------------

@dataclass
class PositionDetails:
    x_pos: float
    z_pos: float
    move_sequence: MoveSequence
    stop_spindle_before_positioning: bool = False
    include_m0: bool = False

    def __post_init__(self):
        if isinstance(self.move_sequence, str):
            val = self.move_sequence.strip().lower()
            self.move_sequence = {
                "xz": MoveSequence.XZ,
                "zx": MoveSequence.ZX,
                "both": MoveSequence.BOTH,
                "simultaneous": MoveSequence.BOTH,  # compatibility
            }.get(val, MoveSequence.XZ)

    @staticmethod
    def coerce(obj: Any) -> "PositionDetails":
        """Accept dict or PositionDetails and always return PositionDetails instance."""
        if isinstance(obj, PositionDetails):
            obj.__post_init__()
            return obj
        if isinstance(obj, dict):
            data = dict(obj)
            # defaults (tolerant)
            x_pos = float(data.get("x_pos", 0.0))
            z_pos = float(data.get("z_pos", 0.0))
            move_sequence = data.get("move_sequence", "xz")
            stop_spindle_before_positioning = bool(data.get("stop_spindle_before_positioning", False))
            include_m0 = bool(data.get("include_m0", False))
            return PositionDetails(
                x_pos=x_pos,
                z_pos=z_pos,
                move_sequence=move_sequence,
                stop_spindle_before_positioning=stop_spindle_before_positioning,
                include_m0=include_m0,
            )
        raise TypeError("PositionDetails.coerce expects dict or PositionDetails")

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "PositionDetails":
        return PositionDetails.coerce(data)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "x_pos": float(self.x_pos),
            "z_pos": float(self.z_pos),
            "move_sequence": self.move_sequence.value,
            "stop_spindle_before_positioning": bool(self.stop_spindle_before_positioning),
            "include_m0": bool(self.include_m0),
        }


@dataclass
class PositionAt(Operation):
    position_details: PositionDetails

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "PositionAt":
        details = PositionDetails.from_dict(data.get("position_details", {}))
        return PositionAt(
            order=int(data["order"]),
            type=data["type"],
            generate_gcode=bool(data.get("generate_gcode", True)),
            is_optional_block=bool(data.get("is_optional_block", False)),
            position_details=details,
        )

    def to_dict(self) -> Dict[str, Any]:
        base = super().to_dict()
        details = PositionDetails.coerce(self.position_details)
        base.update({
            "position_details": details.to_dict()
        })
        return base

    def display_name(self) -> str:
        """What the operation is called, in the program's list and its G-code."""
        return "Position At"


# ----------------------------- M1 Parameters ---------------------------------

@dataclass
class M1Parameters:
    include_m1: bool
    inspect_position: InspectPosition

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "M1Parameters":
        # backward compat: old JSON had x_inspect/z_inspect instead of inspect_position
        inspect_raw = str(data.get("inspect_position", InspectPosition.G28.value)).upper()
        try:
            inspect_position = InspectPosition(inspect_raw)
        except ValueError:
            inspect_position = InspectPosition.G28
        return M1Parameters(
            include_m1=bool(data.get("include_m1", True)),
            inspect_position=inspect_position,
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "include_m1": bool(self.include_m1),
            "inspect_position": self.inspect_position.value,
        }


# ---------------------- Cutting / Geometry Parameters ------------------------

def clearance_distance(value) -> float:
    """A tool clearance as an operation keeps it: a distance, never negative."""
    return abs(float(value or 0.0))


@dataclass
class ToolClearance:
    """Where an operation's tool goes to at a rapid before it starts, and
    out to before it is done or goes to G28 / G30 at a Pause to Inspect:
    off the operation's start point (P1) - ``x`` on the radius, out of the
    material (outward for OD, toward the axis for ID), ``z`` toward Z+.
    Both distances, never negative."""
    x: float = 0.0
    z: float = 0.0

    @staticmethod
    def from_dict(data) -> "ToolClearance":
        data = data if isinstance(data, dict) else {}
        return ToolClearance(x=clearance_distance(data.get("x")), z=clearance_distance(data.get("z")))

    def to_dict(self) -> Dict[str, Any]:
        return {"x": float(self.x), "z": float(self.z)}

    def point_off(self, x_start: float, z_start: float, is_id: bool = False) -> Tuple[float, float]:
        """The clearance point off P1 (``x_start`` - a diameter -,
        ``z_start``): where the operation places the tool before it starts
        and after it is done, and comes out to before a Pause to Inspect at
        G28 / G30. X on the radius, toward the axis for ID; Z toward Z+."""
        dx = 2 * float(self.x)
        x = float(x_start) - dx if is_id else float(x_start) + dx
        return x, float(z_start) + float(self.z)


@dataclass
class CuttingParameters:
    """Facing's and Profile Roughing's: the depth of cut and the tool
    clearance off P1."""
    toolClearance: ToolClearance
    doc: float = 0.0

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "CuttingParameters":
        return CuttingParameters(
            toolClearance=ToolClearance.from_dict(data.get("tool_clearance")),
            doc=float(data.get("doc", 0.0) or 0.0),
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "doc": float(self.doc),
            "tool_clearance": self.toolClearance.to_dict(),
        }


@dataclass
class ProfilingCuttingParameters:
    """G7x Profiling's: the depth of cut, and ``retract`` - G71's R, how far
    off each cut it retracts."""
    retract: float
    doc: float = 0.0

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "ProfilingCuttingParameters":
        return ProfilingCuttingParameters(
            retract=float(data.get("retract", 0.0) or 0.0),
            doc=float(data.get("doc", 0.0) or 0.0),
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "doc": float(self.doc),
            "retract": float(self.retract),
        }


@dataclass
class KnurlingCuttingParameters:
    doc: float
    #: off X Start, on the radius: where the knurl comes out to
    toolClearance: float
    groovesCount: int

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "KnurlingCuttingParameters":
        return KnurlingCuttingParameters(
            doc=float(data.get("doc", 0.0) or 0.0),
            toolClearance=clearance_distance(data.get("tool_clearance")),
            groovesCount=int(data.get("grooves_count", 1) or 1),
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "doc": float(self.doc),
            "tool_clearance": float(self.toolClearance),
            "grooves_count": int(self.groovesCount),
        }


@dataclass
class GrooveRoughingCuttingParameters:
    peckDepth: float
    toolClearance: ToolClearance
    dwellTime: float

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "GrooveRoughingCuttingParameters":
        return GrooveRoughingCuttingParameters(
            peckDepth=float(data.get("peck_depth", 0.0) or 0.0),
            toolClearance=ToolClearance.from_dict(data.get("tool_clearance")),
            dwellTime=float(data.get("dwell_time", 0.0) or 0.0),
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "peck_depth": float(self.peckDepth),
            "tool_clearance": self.toolClearance.to_dict(),
            "dwell_time": float(self.dwellTime),
        }


@dataclass
class GrooveBidirectionalCuttingParameters:
    """How a BiDirectional Grooving cuts: ``doc`` how much deeper each pass
    along Z goes (on the radius), ``toolClearance`` out from the start
    diameter it starts at and backs off to (X) and in front of the part (Z),
    ``dwellTime`` how long it stays after each plunge down a flank."""
    doc: float
    toolClearance: ToolClearance
    dwellTime: float

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "GrooveBidirectionalCuttingParameters":
        return GrooveBidirectionalCuttingParameters(
            doc=float(data.get("doc", 0.0) or 0.0),
            toolClearance=ToolClearance.from_dict(data.get("tool_clearance")),
            dwellTime=float(data.get("dwell_time", 0.0) or 0.0),
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "doc": float(self.doc),
            "tool_clearance": self.toolClearance.to_dict(),
            "dwell_time": float(self.dwellTime),
        }


@dataclass
class GrooveFinishingCuttingParameters:
    toolClearance: ToolClearance

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "GrooveFinishingCuttingParameters":
        return GrooveFinishingCuttingParameters(
            toolClearance=ToolClearance.from_dict(data.get("tool_clearance")),
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "tool_clearance": self.toolClearance.to_dict(),
        }


@dataclass
class GeometryParameters:
    xStart: float = 0.0
    zStart: float = 0.0
    xEnd: float = 0.0
    zEnd: float = 0.0

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "GeometryParameters":
        return GeometryParameters(
            xStart=float(data.get("x_start", 0.0) or 0.0),
            zStart=float(data.get("z_start", 0.0) or 0.0),
            xEnd=float(data.get("x_end", 0.0) or 0.0),
            zEnd=float(data.get("z_end", 0.0) or 0.0),
        )

    def to_dict(self) -> Dict[str, Any]:
        out = {
            "x_start": float(self.xStart),
            "z_start": float(self.zStart),
            "z_end": float(self.zEnd),
            "x_end": float(self.xEnd)
        }
        return out


@dataclass
class KnurlingGeometryParameters:
    zStart: float = 0.0
    zEnd: float = 0.0
    xStart: float = 0.0

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "KnurlingGeometryParameters":
        return KnurlingGeometryParameters(
            zStart=float(data.get("z_start", 0.0) or 0.0),
            zEnd=float(data.get("z_end", 0.0) or 0.0),
            xStart=float(data.get("x_start", 0.0) or 0.0),
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "z_start": float(self.zStart),
            "z_end": float(self.zEnd),
            "x_start": float(self.xStart),
        }

@dataclass
class DrillingParameters:
    zStart: float = 0.0
    zEnd: float = 0.0
    # how far in front of Z Start the drill starts and every peck retracts
    # to, always positive
    toolClearance: float = 0.0
    peckDepth: float = 0.0
    # seconds at the bottom of each peck
    dwellTime: float = 0.0

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "DrillingParameters":
        return DrillingParameters(
            zStart=float(data.get("z_start", 0.0) or 0.0),
            zEnd=float(data.get("z_end", 0.0) or 0.0),
            toolClearance=abs(float(data.get("tool_clearance", 0.0) or 0.0)),
            peckDepth=float(data.get("peck_depth", 0.0) or 0.0),
            dwellTime=float(data.get("dwell_time", 0.0) or 0.0),
        )

    def to_dict(self) -> Dict[str, Any]:
        out = {
            "z_start": float(self.zStart),
            "z_end": float(self.zEnd),
            "tool_clearance": float(self.toolClearance),
            "peck_depth": float(self.peckDepth),
            "dwell_time": float(self.dwellTime),
        }
        return out

@dataclass
class TappingParameters:
    zStart: float = 0.0
    zEnd: float = 0.0
    # how far in front of Z Start the tap starts and every peck comes back
    # to, always positive
    toolClearance: float = 0.0
    peckDepth: float = 0.0
    # the tap's, as the Tool Library had it when last edited; the G-code
    # takes the pitch of the tap it cuts with when it can
    # find it
    pitch: float = 0.0

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "TappingParameters":
        return TappingParameters(
            zStart=float(data.get("z_start", 0.0) or 0.0),
            zEnd=float(data.get("z_end", 0.0) or 0.0),
            toolClearance=abs(float(data.get("tool_clearance", 0.0) or 0.0)),
            peckDepth=float(data.get("peck_depth", 0.0) or 0.0),
            pitch=float(data.get("pitch", 0.0) or 0.0),
        )

    def to_dict(self) -> Dict[str, Any]:
        out = {
            "z_start": float(self.zStart),
            "z_end": float(self.zEnd),
            "tool_clearance": float(self.toolClearance),
            "peck_depth": float(self.peckDepth),
            "pitch": float(self.pitch)
        }
        return out

@dataclass
class PartingParameters:
    xStart: float = 0.0
    xEnd: float = 0.0
    zPos: float = 0.0
    second_feed_x_pos: float = 0.0
    #: off X Start, on the radius: where the blade starts and comes out to
    toolClearance: float = 1.0

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "PartingParameters":
        return PartingParameters(
            xStart=float(data.get("x_start", 0.0) or 0.0),
            xEnd=float(data.get("x_end", 0.0) or 0.0),
            zPos=float(data.get("z_pos", 0.0) or 0.0),
            second_feed_x_pos=float(data.get("second_feed_x_pos", 0.0) or 0.0),
            toolClearance=clearance_distance(data.get("tool_clearance", 1.0)),
        )

    def to_dict(self) -> Dict[str, Any]:
        out = {
            "x_start": float(self.xStart),
            "x_end": float(self.xEnd),
            "z_pos" : float(self.zPos),
            "second_feed_x_pos": float(self.second_feed_x_pos),
            "tool_clearance": float(self.toolClearance),
        }
        return out


@dataclass
class ProfilingParameters:
    profile_id: int
    xStart: float
    zStart: float

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "ProfilingParameters":
        return ProfilingParameters(
            profile_id=int(data.get("profile_id", 0)),
            xStart=float(data.get("x_start", 0.0)),
            zStart=float(data.get("z_start", 0.0))
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "profile_id": int(self.profile_id),
            "x_start": float(self.xStart),
            "z_start": float(self.zStart)
        }


@dataclass
class ProfilingOptions:
    strategy: Strategy
    stockToLeaveX: float
    stockToLeaveZ: float
    finishPasses: int
    finishSpringPasses: int

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "ProfilingOptions":
        strat = data.get("strategy", "rough")
        strat_enum = Strategy(str(strat).lower()) if isinstance(strat, str) else Strategy.ROUGH
        if isinstance(strat, str):
            try:
                strat_enum = Strategy[str(strat).upper()]
            except Exception:
                strat_enum = Strategy(str(strat).lower())

        return ProfilingOptions(
            strategy=strat_enum,
            stockToLeaveX=float(data.get("radial", 0.0)),
            stockToLeaveZ=float(data.get("axial", 0.0)),
            finishPasses=int(data.get("finish_passes", 1) or 1),
            finishSpringPasses=int(data.get("finish_spring_passes", 0))
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "strategy": self.strategy.value,
            "radial": float(self.stockToLeaveX),
            "axial": float(self.stockToLeaveZ),
            "finish_passes": int(self.finishPasses),
            "finish_spring_passes": int(self.finishSpringPasses)
        }


#: The angle diagonal passes run at by default, from the Z axis, in degrees -
#: as the part has it, on the radius: 45° is as far along Z as across X/2.
DIAGONAL_ANGLE = 45.0
#: The angles a diagonal pass may run at.
DIAGONAL_ANGLE_RANGE = (30.0, 60.0)


def clamp_diagonal_angle(value: Any) -> float:
    """``value`` as a diagonal passes' angle: within DIAGONAL_ANGLE_RANGE,
    DIAGONAL_ANGLE when it is not a number."""
    try:
        angle = float(value)
    except (TypeError, ValueError):
        return DIAGONAL_ANGLE
    if math.isnan(angle):
        return DIAGONAL_ANGLE
    low, high = DIAGONAL_ANGLE_RANGE
    return min(max(angle, low), high)


@dataclass
class ProfileRoughingStrategy:
    profiling_type: ProfilingType
    pass_type: PassType
    #: the diagonal passes' angle from the Z axis, in degrees (an ID profile's)
    diagonal_angle: float = DIAGONAL_ANGLE

    _OD_PASS_TYPES = {PassType.AXIAL, PassType.RADIAL}

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "ProfileRoughingStrategy":
        pt_raw = str(data.get("profiling_type", "od")).lower()
        try:
            profiling_type = ProfilingType(pt_raw)
        except ValueError:
            profiling_type = ProfilingType.OD

        pp_raw = str(data.get("pass_type", "axial")).lower()
        try:
            pass_type = PassType(pp_raw)
        except ValueError:
            pass_type = PassType.AXIAL

        if profiling_type == ProfilingType.OD and pass_type not in {PassType.AXIAL, PassType.RADIAL}:
            pass_type = PassType.AXIAL

        return ProfileRoughingStrategy(profiling_type=profiling_type, pass_type=pass_type,
                                       diagonal_angle=clamp_diagonal_angle(data.get("diagonal_angle", DIAGONAL_ANGLE)))

    def to_dict(self) -> Dict[str, Any]:
        return {
            "profiling_type": self.profiling_type.value,
            "pass_type": self.pass_type.value,
            "diagonal_angle": float(self.diagonal_angle),
        }


@dataclass
class ProfileContourStrategy:
    profiling_type: ProfilingType
    finishing_direction: FinishingDirection = FinishingDirection.TOWARDS_Z_MINUS

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "ProfileContourStrategy":
        pt_raw = str(data.get("profiling_type", "od")).lower()
        try:
            profiling_type = ProfilingType(pt_raw)
        except ValueError:
            profiling_type = ProfilingType.OD
        try:
            finishing_direction = FinishingDirection(
                data.get("finishing_direction", FinishingDirection.TOWARDS_Z_MINUS.value))
        except ValueError:
            finishing_direction = FinishingDirection.TOWARDS_Z_MINUS
        return ProfileContourStrategy(profiling_type=profiling_type, finishing_direction=finishing_direction)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "profiling_type": self.profiling_type.value,
            "finishing_direction": self.finishing_direction.value,
        }


@dataclass
class StockToLeave:
    stockToLeaveX: float
    stockToLeaveZ: float

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "StockToLeave":
        return StockToLeave(
            stockToLeaveX=float(data.get("radial", 0.0)),
            stockToLeaveZ=float(data.get("axial", 0.0)),
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "radial": float(self.stockToLeaveX),
            "axial": float(self.stockToLeaveZ),
        }


# ------------------------------- Facing --------------------------------------

@dataclass
class Facing(TurnableOperation):
    cuttingParameters: CuttingParameters
    geometryParameters: GeometryParameters
    m1Parameters: M1Parameters
    zEndBecomesNewZ0: bool

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "Facing":
        speeds_and_feeds = TurnableOperation._parse_speeds_and_feeds(data)

        cutting_parameters = CuttingParameters.from_dict(data.get("cutting_parameters", {}))
        geometry_parameters = GeometryParameters.from_dict(data.get("geometry_parameters", {}))
        m1_parameters = M1Parameters.from_dict(data.get("m1_parameters", {}))

        return Facing(
            order=int(data["order"]),
            type=data["type"],
            generate_gcode=bool(data.get("generate_gcode", True)),
            is_optional_block=bool(data.get("is_optional_block", False)),
            speedsAndFeeds=speeds_and_feeds,
            cuttingParameters=cutting_parameters,
            geometryParameters=geometry_parameters,
            m1Parameters=m1_parameters,
            zEndBecomesNewZ0=bool(data.get("z_end_becomes_new_z0", False))
        )

    def to_dict(self) -> Dict[str, Any]:
        base = super().to_dict()
        self._add_speeds_and_feeds_to(base)
        base.update({
            "cutting_parameters": self.cuttingParameters.to_dict(),
            "geometry_parameters": self.geometryParameters.to_dict(),
            "m1_parameters": self.m1Parameters.to_dict(),
            "z_end_becomes_new_z0": bool(self.zEndBecomesNewZ0)
        })
        return base

    def display_name(self) -> str:
        """What the operation is called, in the program's list and its G-code."""
        return "Facing"


@dataclass
class TurningBlend:
    """A chamfer or fillet at one of Turning's two corners."""
    blend_type: BlendType = BlendType.NONE
    chamfer_width: float = 0.0
    fillet_radius: float = 0.0

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "TurningBlend":
        data = data if isinstance(data, dict) else {}
        try:
            blend_type = BlendType(data.get("type", BlendType.NONE.value))
        except ValueError:
            blend_type = BlendType.NONE
        if blend_type is BlendType.UNDERCUT_DIN509:
            blend_type = BlendType.NONE
        return TurningBlend(
            blend_type=blend_type,
            chamfer_width=float(data.get("chamfer_width", 0.0) or 0.0),
            fillet_radius=float(data.get("fillet_radius", 0.0) or 0.0),
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "type": self.blend_type.value,
            "chamfer_width": float(self.chamfer_width),
            "fillet_radius": float(self.fillet_radius),
        }


@dataclass
class TurningGeometryParameters:
    xStart: float
    zStart: float
    xEnd: float
    zEnd: float
    startBlend: TurningBlend = field(default_factory=TurningBlend)
    shoulderBlend: TurningBlend = field(default_factory=TurningBlend)

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "TurningGeometryParameters":
        data = data if isinstance(data, dict) else {}
        return TurningGeometryParameters(
            xStart=float(data.get("x_start", 0.0) or 0.0),
            zStart=float(data.get("z_start", 0.0) or 0.0),
            xEnd=float(data.get("x_end", 0.0) or 0.0),
            zEnd=float(data.get("z_end", 0.0) or 0.0),
            startBlend=TurningBlend.from_dict(data.get("start_blend")),
            shoulderBlend=TurningBlend.from_dict(data.get("shoulder_blend")),
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "x_start": float(self.xStart),
            "z_start": float(self.zStart),
            "x_end": float(self.xEnd),
            "z_end": float(self.zEnd),
            "start_blend": self.startBlend.to_dict(),
            "shoulder_blend": self.shoulderBlend.to_dict(),
        }


@dataclass
class TurningCuttingParameters:
    ap: float = 0.0
    toolClearance: ToolClearance = field(default_factory=ToolClearance)

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "TurningCuttingParameters":
        data = data if isinstance(data, dict) else {}
        return TurningCuttingParameters(
            ap=float(data.get("ap", 0.0) or 0.0),
            toolClearance=ToolClearance.from_dict(data.get("tool_clearance")),
        )

    def to_dict(self) -> Dict[str, Any]:
        return {"ap": float(self.ap), "tool_clearance": self.toolClearance.to_dict()}


@dataclass
class Turning(TurnableOperation):
    cuttingParameters: TurningCuttingParameters
    geometryParameters: TurningGeometryParameters
    stockToLeave: StockToLeave
    m1Parameters: M1Parameters
    passType: PassType = PassType.AXIAL

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "Turning":
        return Turning(
            order=int(data["order"]),
            type=data["type"],
            generate_gcode=bool(data.get("generate_gcode", True)),
            is_optional_block=bool(data.get("is_optional_block", False)),
            speedsAndFeeds=TurnableOperation._parse_speeds_and_feeds(data),
            cuttingParameters=TurningCuttingParameters.from_dict(data.get("cutting_parameters")),
            geometryParameters=TurningGeometryParameters.from_dict(data.get("geometry_parameters")),
            stockToLeave=StockToLeave.from_dict(data.get("stock_to_leave", {})),
            m1Parameters=M1Parameters.from_dict(data.get("m1_parameters", {})),
            passType=ProfileRoughingStrategy.from_dict(data.get("profile_roughing_strategy", {})).pass_type,
        )

    def to_dict(self) -> Dict[str, Any]:
        base = super().to_dict()
        self._add_speeds_and_feeds_to(base)
        base.update({
            "cutting_parameters": self.cuttingParameters.to_dict(),
            "geometry_parameters": self.geometryParameters.to_dict(),
            "stock_to_leave": self.stockToLeave.to_dict(),
            "m1_parameters": self.m1Parameters.to_dict(),
            "profile_roughing_strategy": {"profiling_type": ProfilingType.OD.value,
                                          "pass_type": self.passType.value},
        })
        return base

    def display_name(self) -> str:
        return "Turning"


#: The most passes a Profile Contour or a Turning-Finish takes its stock off in.
MAX_PASSES_COUNT = 10


def passes_count(value) -> int:
    """A count of passes as an operation keeps it: a whole number, from one -
    none, or less, is one - to MAX_PASSES_COUNT."""
    try:
        return min(max(1, int(float(value))), MAX_PASSES_COUNT)
    except (TypeError, ValueError):
        return 1


@dataclass
class TurningFinish(TurnableOperation):
    """The contour of the Turning it finishes, in ``passesCount`` passes, as
    Profile Contour's: from the stock it is given (``initialStockToLeave``)
    down to the profile in equal steps."""
    parentOrder: int
    p1X: float
    p1Z: float
    #: what there is on the part beyond the profile before it, radial (X) and
    #: axial (Z): the stock to leave of the Turning it finishes, or the
    #: operator's
    initialStockToLeave: StockToLeave
    finishingDirection: FinishingDirection
    addUndercut: bool
    undercutParameters: TurningUndercutParameters
    m1Parameters: M1Parameters
    #: the passes it takes that stock off in, at least one
    passesCount: int = 1
    #: whether the initial stock is kept to the Turning's stock to leave
    #: (complete_operations); edited, it is not
    stockInherited: bool = True
    #: off P1: where it starts and ends
    toolClearance: ToolClearance = field(default_factory=ToolClearance)

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "TurningFinish":
        try:
            direction = FinishingDirection(data.get("finishing_direction", FinishingDirection.TOWARDS_Z_MINUS.value))
        except ValueError:
            direction = FinishingDirection.TOWARDS_Z_MINUS
        return TurningFinish(
            order=int(data["order"]), type=data["type"],
            generate_gcode=bool(data.get("generate_gcode", True)),
            is_optional_block=bool(data.get("is_optional_block", False)),
            speedsAndFeeds=TurnableOperation._parse_speeds_and_feeds(data),
            parentOrder=int(data.get("parent_order", 0) or 0),
            p1X=float(data.get("p1_x", 0.0) or 0.0),
            p1Z=float(data.get("p1_z", 0.0) or 0.0),
            initialStockToLeave=StockToLeave.from_dict(data.get("initial_stock_to_leave", {})),
            finishingDirection=direction,
            addUndercut=bool(data.get("add_undercut", False)),
            undercutParameters=TurningUndercutParameters.from_dict(data.get("undercut_parameters", {})),
            m1Parameters=M1Parameters.from_dict(data.get("m1_parameters", {})),
            passesCount=passes_count(data.get("passes_count", 1)),
            stockInherited=bool(data.get("initial_stock_inherited", True)),
            toolClearance=ToolClearance.from_dict(data.get("tool_clearance")),
        )

    def to_dict(self) -> Dict[str, Any]:
        base = super().to_dict()
        self._add_speeds_and_feeds_to(base)
        base.update({
            "tool_clearance": self.toolClearance.to_dict(),
            "parent_order": int(self.parentOrder),
            "p1_x": float(self.p1X), "p1_z": float(self.p1Z),
            "initial_stock_to_leave": self.initialStockToLeave.to_dict(),
            "initial_stock_inherited": bool(self.stockInherited),
            "passes_count": int(self.passesCount),
            "finishing_direction": self.finishingDirection.value,
            "add_undercut": bool(self.addUndercut),
            "undercut_parameters": self.undercutParameters.to_dict(),
            "m1_parameters": self.m1Parameters.to_dict(),
        })
        return base

    def display_name(self) -> str:
        return "Turning-Finish"


@dataclass
class Knurling(TurnableOperation):
    cuttingParameters: KnurlingCuttingParameters
    geometryParameters: KnurlingGeometryParameters
    m1Parameters: M1Parameters

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "Knurling":
        speeds_and_feeds = TurnableOperation._parse_speeds_and_feeds(data)
        cutting_parameters = KnurlingCuttingParameters.from_dict(data.get("cutting_parameters", {}))
        geometry_parameters = KnurlingGeometryParameters.from_dict(data.get("geometry_parameters", {}))
        m1_parameters = M1Parameters.from_dict(data.get("m1_parameters", {}))

        return Knurling(
            order=int(data["order"]),
            type=data["type"],
            generate_gcode=bool(data.get("generate_gcode", True)),
            is_optional_block=bool(data.get("is_optional_block", False)),
            speedsAndFeeds=speeds_and_feeds,
            cuttingParameters=cutting_parameters,
            geometryParameters=geometry_parameters,
            m1Parameters=m1_parameters,
        )

    def to_dict(self) -> Dict[str, Any]:
        base = super().to_dict()
        self._add_speeds_and_feeds_to(base)
        base.update({
            "cutting_parameters": self.cuttingParameters.to_dict(),
            "geometry_parameters": self.geometryParameters.to_dict(),
            "m1_parameters": self.m1Parameters.to_dict(),
        })
        return base

    def display_name(self) -> str:
        """What the operation is called, in the program's list and its G-code."""
        return "SinglePoint Knurling"


# ----------------------- Profile Primitives ----------------------------------

@dataclass
class ProfileBlend:
    blend_type:    BlendType
    chamfer_width: float = 0.0
    fillet_radius: float = 0.0
    undercut_radius: float = 0.4
    undercut_depth:  float = 0.4
    undercut_length: float = 2.5

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "ProfileBlend":
        try:
            bt = BlendType(data.get("type", "none"))
        except ValueError:
            bt = BlendType.NONE
        return ProfileBlend(
            blend_type=bt,
            chamfer_width=float(data.get("chamfer_width", 0.0)),
            fillet_radius=float(data.get("fillet_radius", 0.0)),
            undercut_radius=float(data.get("undercut_radius", 0.4)),
            undercut_depth=float(data.get("undercut_depth", 0.4)),
            undercut_length=float(data.get("undercut_length", 2.5)),
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "type":          self.blend_type.value,
            "chamfer_width": float(self.chamfer_width),
            "fillet_radius": float(self.fillet_radius),
            "undercut_radius": float(self.undercut_radius),
            "undercut_depth":  float(self.undercut_depth),
            "undercut_length": float(self.undercut_length),
        }


@dataclass
class ProfilePrimitive:
    primitive_id:   int
    primitive_type: str

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ProfilePrimitive":
        t = data.get("type", "")
        if t == "startPoint":
            return StartPoint.from_dict(data)
        if t in ("lineTo", "line"):
            return LineTo.from_dict(data)
        if t in ("arcTo", "arc"):
            return ArcTo.from_dict(data)
        if t == "grooveTo":
            return GrooveTo.from_dict(data)
        raise ValueError(f"Unknown primitive type: {t!r}")

    def to_dict(self) -> Dict[str, Any]:
        return {"primitive_id": self.primitive_id, "type": self.primitive_type}


@dataclass
class StartPoint(ProfilePrimitive):
    x_start: float
    z_start: float
    blend: ProfileBlend = field(default_factory=lambda: ProfileBlend(blend_type=BlendType.NONE))

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "StartPoint":
        return StartPoint(
            primitive_id=int(data.get("primitive_id", 0)),
            primitive_type="startPoint",
            x_start=float(data.get("x_start", 0.0)),
            z_start=float(data.get("z_start", 0.0)),
            blend=ProfileBlend.from_dict(data.get("blend", {})),
        )

    def to_dict(self) -> Dict[str, Any]:
        d = super().to_dict()
        d.update({"x_start": float(self.x_start), "z_start": float(self.z_start), "blend": self.blend.to_dict()})
        return d


@dataclass
class LineTo(ProfilePrimitive):
    x_end: float
    z_end: float
    blend: ProfileBlend
    angle: float = 0.0
    input: str = "xz"

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "LineTo":
        input_mode = str(data.get("input", "xz") or "xz").lower()
        if input_mode not in ("xz", "ax", "az"):
            input_mode = "xz"
        return LineTo(
            primitive_id=int(data.get("primitive_id", 0)),
            primitive_type="lineTo",
            x_end=float(data.get("x_end", 0.0)),
            z_end=float(data.get("z_end", 0.0)),
            blend=ProfileBlend.from_dict(data.get("blend", {})),
            angle=float(data.get("angle", 0.0) or 0.0),
            input=input_mode,
        )

    def to_dict(self) -> Dict[str, Any]:
        d = super().to_dict()
        input_mode = str(self.input or "xz").lower()
        if input_mode not in ("xz", "ax", "az"):
            input_mode = "xz"
        d.update({
            "x_end": float(self.x_end),
            "z_end": float(self.z_end),
            "angle": float(self.angle),
            "input": input_mode,
            "blend": self.blend.to_dict(),
        })
        return d


@dataclass
class ArcTo(ProfilePrimitive):
    direction:  str
    x_end:      float
    z_end:      float
    x_center:   float
    z_center:   float
    arc_radius: float
    blend:      ProfileBlend

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "ArcTo":
        return ArcTo(
            primitive_id=int(data.get("primitive_id", 0)),
            primitive_type="arcTo",
            direction=str(data.get("direction", "cw")),
            x_end=float(data.get("x_end", 0.0)),
            z_end=float(data.get("z_end", 0.0)),
            x_center=float(data.get("x_center", 0.0)),
            z_center=float(data.get("z_center", 0.0)),
            arc_radius=float(data.get("arc_radius", 0.0)),
            blend=ProfileBlend.from_dict(data.get("blend", {})),
        )

    @property
    def ccw(self) -> bool:
        """Whether it is drawn counter-clockwise ("ccw"), else clockwise."""
        return str(self.direction).lower() == "ccw"

    def to_dict(self) -> Dict[str, Any]:
        d = super().to_dict()
        d.update({
            "direction":  self.direction,
            "x_end":      float(self.x_end),
            "z_end":      float(self.z_end),
            "x_center":   float(self.x_center),
            "z_center":   float(self.z_center),
            "arc_radius": float(self.arc_radius),
            "blend":      self.blend.to_dict(),
        })
        return d


# ---------------------------- Define Profile ---------------------------------

@dataclass
class DefineProfile(Operation):
    #: what its name starts with: drawn here, or read from a DXF drawing
    NAME_PREFIX: ClassVar[str] = "Define"
    #: its "type" in the program's JSON
    TYPE: ClassVar[str] = "defineProfile"
    #: whether OD or ID can be chosen again after it is made: a drawn
    #: profile's is chosen as it is created, and stays
    PROFILE_TYPE_CHANGEABLE: ClassVar[bool] = False
    profile_id:         int
    profile_type:       ProfilingType
    profile_primitives: List[ProfilePrimitive]

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "DefineProfile":
        raw = data.get("profile_primitives", [])
        primitives = []
        for i, p in enumerate(raw):
            p_data = dict(p)
            if "primitive_id" not in p_data:
                p_data["primitive_id"] = i + 1
            primitives.append(ProfilePrimitive.from_dict(p_data))
        try:
            profile_type = ProfilingType(str(data.get("profile_type", "od")).lower())
        except ValueError:
            profile_type = ProfilingType.OD
        return cls(
            order=int(data["order"]),
            type=data.get("type", cls.TYPE),
            generate_gcode=bool(data.get("generate_gcode", True)),
            is_optional_block=bool(data.get("is_optional_block", False)),
            profile_id=int(data.get("profile_id", 0)),
            profile_type=profile_type,
            profile_primitives=primitives,
        )

    def to_dict(self) -> Dict[str, Any]:
        base = super().to_dict()
        base.update({
            "profile_id":         int(self.profile_id),
            "profile_type":       self.profile_type.value,
            "profile_primitives": [p.to_dict() for p in self.profile_primitives],
        })
        return base

    def display_name(self) -> str:
        """What the operation is called, in the program's list and its G-code."""
        return f"{self.NAME_PREFIX} {_od_or_id(self.profile_type)} Profile (P{self.profile_id})"


@dataclass
class ImportDxfProfile(DefineProfile):
    """A Define Profile read from a drawing. The drawing is nothing to it
    after: only its primitives are kept, not where it was read from."""
    NAME_PREFIX: ClassVar[str] = "Imported"
    TYPE: ClassVar[str] = "importDxfProfile"
    #: the drawing does not say whether it is OD or ID
    PROFILE_TYPE_CHANGEABLE: ClassVar[bool] = True


# ------------------------ Radial Profile Primitives --------------------------

#: A radial profile's blend types, as its editor writes them - and "radius",
#: as it once called a fillet.
_RADIAL_BLEND_TYPES = {"chamfer": BlendType.CHAMFER, "fillet": BlendType.FILLET, "radius": BlendType.FILLET}


def _number(data: Dict[str, Any], key: str, default: float = 0.0) -> float:
    """``data[key]`` as a float; ``default`` when it is missing or not one."""
    try:
        return float(data.get(key, default))
    except (TypeError, ValueError):
        return float(default)


def _radial_blend(data) -> ProfileBlend:
    """A blend of a radial profile, from its dict; none when there is none."""
    data = data if isinstance(data, dict) else {}
    return ProfileBlend(
        blend_type=_RADIAL_BLEND_TYPES.get(str(data.get("type", "none") or "none").lower(), BlendType.NONE),
        chamfer_width=_number(data, "chamfer_width"),
        fillet_radius=_number(data, "fillet_radius"),
    )


def _radial_blend_dict(blend: ProfileBlend) -> Dict[str, Any]:
    """A radial profile's blend as it is saved: its type and sizes, no undercut."""
    return {"type": blend.blend_type.value, "chamfer_width": float(blend.chamfer_width),
            "fillet_radius": float(blend.fillet_radius)}


def _no_blend() -> ProfileBlend:
    return ProfileBlend(blend_type=BlendType.NONE)


@dataclass
class GrooveFlank:
    """A flank of a groove: where it starts at the top (X a diameter), the
    angle it leans at from straight down, and the blend on its top corner."""
    x_start: float
    z_start: float
    angle: float = 0.0
    start_blend: ProfileBlend = field(default_factory=_no_blend)

    @staticmethod
    def from_dict(data) -> "GrooveFlank":
        data = data if isinstance(data, dict) else {}
        return GrooveFlank(x_start=_number(data, "x_start"), z_start=_number(data, "z_start"),
                           angle=_number(data, "angle"), start_blend=_radial_blend(data.get("start_blend")))

    def to_dict(self) -> Dict[str, Any]:
        return {"x_start": float(self.x_start), "z_start": float(self.z_start), "angle": float(self.angle),
                "start_blend": _radial_blend_dict(self.start_blend)}


@dataclass
class GrooveBottom:
    """A groove's bottom: the diameter it ends at under either flank, and
    the blend on either of its corners."""
    x_end_right: float
    x_end_left: float
    blend_right: ProfileBlend = field(default_factory=_no_blend)
    blend_left: ProfileBlend = field(default_factory=_no_blend)

    @staticmethod
    def from_dict(data) -> "GrooveBottom":
        data = data if isinstance(data, dict) else {}
        return GrooveBottom(x_end_right=_number(data, "x_end_right"), x_end_left=_number(data, "x_end_left"),
                            blend_right=_radial_blend(data.get("blend_right")),
                            blend_left=_radial_blend(data.get("blend_left")))

    def to_dict(self) -> Dict[str, Any]:
        return {"x_end_right": float(self.x_end_right), "x_end_left": float(self.x_end_left),
                "blend_right": _radial_blend_dict(self.blend_right),
                "blend_left": _radial_blend_dict(self.blend_left)}


@dataclass
class GrooveTo(ProfilePrimitive):
    """A groove in a Define Profile, from where the profile has got to (never
    stored) down its right flank, across its bottom and up its left flank, to
    where ``left_flank`` starts. ``right_flank`` gives its angle and the blend
    on the corner it starts from; its x_start and z_start mean nothing. The
    primitives it is drawn and cut along: profile_grooves.expand_grooves."""
    right_flank: GrooveFlank
    bottom: GrooveBottom
    left_flank: GrooveFlank

    @property
    def x_end(self) -> float:
        return self.left_flank.x_start

    @property
    def z_end(self) -> float:
        return self.left_flank.z_start

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "GrooveTo":
        return GrooveTo(primitive_id=int(data.get("primitive_id", 0)), primitive_type="grooveTo",
                        right_flank=GrooveFlank.from_dict(data.get("right_flank")),
                        bottom=GrooveBottom.from_dict(data.get("bottom")),
                        left_flank=GrooveFlank.from_dict(data.get("left_flank")))

    def to_dict(self) -> Dict[str, Any]:
        d = super().to_dict()
        d.update({"right_flank": self.right_flank.to_dict(), "bottom": self.bottom.to_dict(),
                  "left_flank": self.left_flank.to_dict(),
                  "x_end": float(self.x_end), "z_end": float(self.z_end)})
        return d


@dataclass
class RadialPrimitive:
    """What a radial profile is made of: a groove, or a groove repeated."""
    TYPE: ClassVar[str] = ""
    primitive_id: int

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "RadialPrimitive":
        kind = data.get("type")
        for cls in (Groove, RepeatGroove):
            if kind == cls.TYPE:
                return cls.from_dict(data)
        raise ValueError(f"Unknown radial primitive type: {kind!r}")

    def to_dict(self) -> Dict[str, Any]:
        return {"primitive_id": int(self.primitive_id), "type": self.TYPE}


@dataclass
class Groove(RadialPrimitive):
    """A groove, from the top of its right flank (Z+) down, across its
    bottom and up its left flank."""
    TYPE: ClassVar[str] = "groove"
    right_flank: GrooveFlank = field(default_factory=lambda: GrooveFlank(0.0, 0.0))
    bottom: GrooveBottom = field(default_factory=lambda: GrooveBottom(0.0, 0.0))
    left_flank: GrooveFlank = field(default_factory=lambda: GrooveFlank(0.0, 0.0))

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "Groove":
        return Groove(primitive_id=int(data.get("primitive_id", 0)),
                      right_flank=GrooveFlank.from_dict(data.get("right_flank")),
                      bottom=GrooveBottom.from_dict(data.get("bottom")),
                      left_flank=GrooveFlank.from_dict(data.get("left_flank")))

    def to_dict(self) -> Dict[str, Any]:
        d = super().to_dict()
        d.update({"right_flank": self.right_flank.to_dict(), "bottom": self.bottom.to_dict(),
                  "left_flank": self.left_flank.to_dict()})
        return d


@dataclass
class RepeatGroove(RadialPrimitive):
    """The groove ``repeat_primitive_id`` again, ``repeat_count`` times, each
    ``z_offset`` along Z from the one before."""
    TYPE: ClassVar[str] = "repeat"
    repeat_primitive_id: int = 1
    repeat_count: int = 1
    z_offset: float = -5.0

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "RepeatGroove":
        return RepeatGroove(primitive_id=int(data.get("primitive_id", 0)),
                            repeat_primitive_id=int(_number(data, "repeat_primitive_id", 1)),
                            repeat_count=int(_number(data, "repeat_count", 1)),
                            z_offset=_number(data, "z_offset", -5.0))

    def to_dict(self) -> Dict[str, Any]:
        d = super().to_dict()
        d.update({"repeat_primitive_id": int(self.repeat_primitive_id), "repeat_count": int(self.repeat_count),
                  "z_offset": float(self.z_offset)})
        return d


def radial_primitives_from(raw) -> List[RadialPrimitive]:
    """A radial profile's primitives from their dicts, numbered from 1 in
    their order; what is not one of them is left out."""
    primitives = []
    for data in raw or []:
        if not isinstance(data, dict):
            continue
        try:
            primitive = RadialPrimitive.from_dict(data)
        except ValueError:
            continue
        primitive.primitive_id = len(primitives) + 1
        primitives.append(primitive)
    return primitives


@dataclass
class DefineRadialProfile(Operation):
    profile_id: int
    profile_type: ProfilingType
    profile_primitives: List[RadialPrimitive]

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "DefineRadialProfile":
        try:
            profile_type = ProfilingType(str(data.get("profile_type", "od")).lower())
        except ValueError:
            profile_type = ProfilingType.OD
        return DefineRadialProfile(
            order=int(data["order"]),
            type=data["type"],
            generate_gcode=bool(data.get("generate_gcode", True)),
            is_optional_block=bool(data.get("is_optional_block", False)),
            profile_id=int(data.get("profile_id", 0)),
            profile_type=profile_type,
            profile_primitives=radial_primitives_from(data.get("profile_primitives", [])),
        )

    def to_dict(self) -> Dict[str, Any]:
        base = super().to_dict()
        base.update({
            "profile_id": int(self.profile_id),
            "profile_type": self.profile_type.value,
            "profile_primitives": [p.to_dict() for p in self.profile_primitives],
        })
        return base

    def first_groove(self) -> Optional[Groove]:
        """The profile's first groove - the one a groove operation cuts - or None."""
        return next((p for p in self.profile_primitives if isinstance(p, Groove)), None)

    def display_name(self) -> str:
        """What the operation is called, in the program's list and its G-code."""
        return f"Define Radial Profile (P{self.profile_id})"


# ------------------------------- Profiling -----------------------------------


@dataclass
class Profiling(TurnableOperation):
    cuttingParameters: ProfilingCuttingParameters
    profilingParameters: ProfilingParameters
    profilingOptions: ProfilingOptions

    @classmethod
    def from_dict(cls, data: dict) -> "Profiling":
        speeds_and_feeds = TurnableOperation._parse_speeds_and_feeds(data)
        cutting_parameters = ProfilingCuttingParameters.from_dict(data.get("cutting_parameters", {}))
        profiling_parameters = ProfilingParameters.from_dict(data.get("profiling_parameters", {}))
        profiling_options = ProfilingOptions.from_dict(data.get("profiling_options", {}))

        return cls(
            order=int(data["order"]),
            type=data["type"],
            generate_gcode=bool(data.get("generate_gcode", True)),
            is_optional_block=bool(data.get("is_optional_block", False)),
            speedsAndFeeds=speeds_and_feeds,
            cuttingParameters=cutting_parameters,
            profilingParameters=profiling_parameters,
            profilingOptions=profiling_options
        )

    def to_dict(self) -> Dict[str, Any]:
        base = super().to_dict()
        self._add_speeds_and_feeds_to(base)
        base.update({
            "cutting_parameters": self.cuttingParameters.to_dict(),
            "profiling_parameters": self.profilingParameters.to_dict(),
            "profiling_options": self.profilingOptions.to_dict()
        })
        return base

    def display_name(self) -> str:
        """What the operation is called, in the program's list and its G-code."""
        strategy = self.profilingOptions.strategy
        g_code = {Strategy.ROUGH: "G71 ", Strategy.FINISH: "G70 "}.get(strategy, "")
        return f"{g_code}Cut Profile (P:{self.profilingParameters.profile_id}, {strategy.value.capitalize()})"


# ------------------------------ Profile Roughing -----------------------------

@dataclass
class ProfileRoughing(TurnableOperation):
    cuttingParameters: CuttingParameters
    profilingParameters: ProfilingParameters
    profileRoughingStrategy: ProfileRoughingStrategy
    stockToLeave: StockToLeave
    m1Parameters: M1Parameters
    #: Rest material: cuts what the Profile Roughings above it on the same
    #: profile leave, with their stock to leave and start position, rather
    #: than a bar of its own - for a tool that reaches where theirs did not.
    restMaterial: bool = False

    @classmethod
    def from_dict(cls, data: dict) -> "ProfileRoughing":
        speeds_and_feeds = TurnableOperation._parse_speeds_and_feeds(data)
        cutting_parameters = CuttingParameters.from_dict(data.get("cutting_parameters", {}))
        profiling_parameters = ProfilingParameters.from_dict(data.get("profiling_parameters", {}))
        profile_roughing_strategy = ProfileRoughingStrategy.from_dict(data.get("profile_roughing_strategy", {}))
        stock_to_leave = StockToLeave.from_dict(data.get("stock_to_leave", {}))
        m1_parameters = M1Parameters.from_dict(data.get("m1_parameters", {}))

        return cls(
            order=int(data["order"]),
            type=data["type"],
            generate_gcode=bool(data.get("generate_gcode", True)),
            is_optional_block=bool(data.get("is_optional_block", False)),
            speedsAndFeeds=speeds_and_feeds,
            cuttingParameters=cutting_parameters,
            profilingParameters=profiling_parameters,
            profileRoughingStrategy=profile_roughing_strategy,
            stockToLeave=stock_to_leave,
            m1Parameters=m1_parameters,
            restMaterial=bool(data.get("rest_material", False)),
        )

    def to_dict(self) -> Dict[str, Any]:
        base = super().to_dict()
        self._add_speeds_and_feeds_to(base)
        base.update({
            "cutting_parameters": self.cuttingParameters.to_dict(),
            "profiling_parameters": self.profilingParameters.to_dict(),
            "profile_roughing_strategy": self.profileRoughingStrategy.to_dict(),
            "stock_to_leave": self.stockToLeave.to_dict(),
            "m1_parameters": self.m1Parameters.to_dict(),
            "rest_material": bool(self.restMaterial),
        })
        return base

    def display_name(self) -> str:
        """What the operation is called, in the program's list and its G-code."""
        name = (f"{_od_or_id(self.profileRoughingStrategy.profiling_type)} Profile Roughing "
                f"(P{self.profilingParameters.profile_id})")
        return name + " · Rest" if self.restMaterial else name


@dataclass
class ProfileContour(TurnableOperation):
    """The contour alone, in ``passesCount`` passes: from the stock it is
    given (``initialStockToLeave``, on X and on Z apart) down to the profile
    in equal steps, the last one on it - from P1 and back there between
    them."""
    profilingParameters: ProfilingParameters
    profileContourStrategy: ProfileContourStrategy
    #: what there is on the part beyond the profile before it, radial (X) and
    #: axial (Z): the Profile Roughing's above it on its profile leaves, or
    #: the operator's
    initialStockToLeave: StockToLeave
    #: the passes it takes that stock off in, at least one
    passesCount: int
    m1Parameters: M1Parameters
    #: whether the initial stock is kept to what the Profile Roughing above
    #: it on its profile leaves (complete_operations); edited, it is not
    stockInherited: bool = True
    #: off P1: where it starts, and goes back to between the passes
    toolClearance: ToolClearance = field(default_factory=ToolClearance)

    @classmethod
    def from_dict(cls, data: dict) -> "ProfileContour":
        speeds_and_feeds = TurnableOperation._parse_speeds_and_feeds(data)
        profiling_parameters = ProfilingParameters.from_dict(data.get("profiling_parameters", {}))
        profile_contour_strategy = ProfileContourStrategy.from_dict(data.get("profile_contour_strategy", {}))
        initial_stock = StockToLeave.from_dict(data.get("initial_stock_to_leave", {}))
        m1_parameters = M1Parameters.from_dict(data.get("m1_parameters", {}))

        return cls(
            order=int(data["order"]),
            type=data["type"],
            generate_gcode=bool(data.get("generate_gcode", True)),
            is_optional_block=bool(data.get("is_optional_block", False)),
            speedsAndFeeds=speeds_and_feeds,
            profilingParameters=profiling_parameters,
            profileContourStrategy=profile_contour_strategy,
            initialStockToLeave=initial_stock,
            passesCount=passes_count(data.get("passes_count", 1)),
            m1Parameters=m1_parameters,
            stockInherited=bool(data.get("initial_stock_inherited", True)),
            toolClearance=ToolClearance.from_dict(data.get("tool_clearance")),
        )

    def to_dict(self) -> Dict[str, Any]:
        base = super().to_dict()
        self._add_speeds_and_feeds_to(base)
        base.update({
            "profiling_parameters": self.profilingParameters.to_dict(),
            "profile_contour_strategy": self.profileContourStrategy.to_dict(),
            "tool_clearance": self.toolClearance.to_dict(),
            "initial_stock_to_leave": self.initialStockToLeave.to_dict(),
            "initial_stock_inherited": bool(self.stockInherited),
            "passes_count": int(self.passesCount),
            "m1_parameters": self.m1Parameters.to_dict(),
        })
        return base

    def display_name(self) -> str:
        """What the operation is called, in the program's list and its G-code."""
        return (f"{_od_or_id(self.profileContourStrategy.profiling_type)} Profile Contour "
                f"(P{self.profilingParameters.profile_id})")


@dataclass
class GrooveRoughingParameters:
    profile_id: int
    strategy: GrooveRoughingStrategy
    initial_offset: float
    afterwards_offset: float

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "GrooveRoughingParameters":
        try:
            strategy = GrooveRoughingStrategy(str(data.get("strategy", "start_center")).lower())
        except ValueError:
            strategy = GrooveRoughingStrategy.START_CENTER
        return GrooveRoughingParameters(
            profile_id=int(data.get("profile_id", 0) or 0),
            strategy=strategy,
            initial_offset=float(data.get("initial_offset", 0.0) or 0.0),
            afterwards_offset=float(data.get("afterwards_offset", 0.0) or 0.0),
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "profile_id": int(self.profile_id),
            "strategy": self.strategy.value,
            "initial_offset": float(self.initial_offset),
            "afterwards_offset": float(self.afterwards_offset),
        }


@dataclass
class GrooveRoughing(TurnableOperation):
    cuttingParameters: GrooveRoughingCuttingParameters
    roughingParameters: GrooveRoughingParameters
    stockToLeave: StockToLeave
    stockToLeaveEnabled: bool
    m1Parameters: M1Parameters

    @classmethod
    def from_dict(cls, data: dict) -> "GrooveRoughing":
        speeds_and_feeds = TurnableOperation._parse_speeds_and_feeds(data)
        cutting_parameters = GrooveRoughingCuttingParameters.from_dict(data.get("cutting_parameters", {}))
        roughing_parameters = GrooveRoughingParameters.from_dict(data.get("roughing_parameters", {}))
        stock_to_leave = StockToLeave.from_dict(data.get("stock_to_leave", {}))
        m1_parameters = M1Parameters.from_dict(data.get("m1_parameters", {}))

        return cls(
            order=int(data["order"]),
            type=data["type"],
            generate_gcode=bool(data.get("generate_gcode", True)),
            is_optional_block=bool(data.get("is_optional_block", False)),
            speedsAndFeeds=speeds_and_feeds,
            cuttingParameters=cutting_parameters,
            roughingParameters=roughing_parameters,
            stockToLeave=stock_to_leave,
            stockToLeaveEnabled=bool(data.get("stock_to_leave_enabled", False)),
            m1Parameters=m1_parameters,
        )

    def to_dict(self) -> Dict[str, Any]:
        base = super().to_dict()
        self._add_speeds_and_feeds_to(base)
        base.update({
            "cutting_parameters": self.cuttingParameters.to_dict(),
            "roughing_parameters": self.roughingParameters.to_dict(),
            "stock_to_leave": self.stockToLeave.to_dict(),
            "stock_to_leave_enabled": bool(self.stockToLeaveEnabled),
            "m1_parameters": self.m1Parameters.to_dict(),
        })
        return base

    @property
    def radial_profile_id(self) -> int:
        """The Define Radial Profile whose groove it cuts."""
        return int(self.roughingParameters.profile_id or 0)

    def display_name(self) -> str:
        """What the operation is called, in the program's list and its G-code."""
        return f"Groove Roughing (P{self.radial_profile_id})"


@dataclass
class GrooveBidirectionalParameters:
    profile_id: int

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "GrooveBidirectionalParameters":
        return GrooveBidirectionalParameters(profile_id=int(data.get("profile_id", 0) or 0))

    def to_dict(self) -> Dict[str, Any]:
        return {"profile_id": int(self.profile_id)}


@dataclass
class GrooveBidirectional(TurnableOperation):
    """BiDirectional Grooving: a groove roughed in passes along Z, one way
    and back, each a Depth of Cut deeper, down the flanks between them, to
    the profile with its stock to leave."""
    cuttingParameters: GrooveBidirectionalCuttingParameters
    groovingParameters: GrooveBidirectionalParameters
    stockToLeave: StockToLeave
    stockToLeaveEnabled: bool
    m1Parameters: M1Parameters

    @classmethod
    def from_dict(cls, data: dict) -> "GrooveBidirectional":
        return cls(
            order=int(data["order"]),
            type=data["type"],
            generate_gcode=bool(data.get("generate_gcode", True)),
            is_optional_block=bool(data.get("is_optional_block", False)),
            speedsAndFeeds=TurnableOperation._parse_speeds_and_feeds(data),
            cuttingParameters=GrooveBidirectionalCuttingParameters.from_dict(data.get("cutting_parameters", {})),
            groovingParameters=GrooveBidirectionalParameters.from_dict(data.get("grooving_parameters", {})),
            stockToLeave=StockToLeave.from_dict(data.get("stock_to_leave", {})),
            stockToLeaveEnabled=bool(data.get("stock_to_leave_enabled", False)),
            m1Parameters=M1Parameters.from_dict(data.get("m1_parameters", {})),
        )

    def to_dict(self) -> Dict[str, Any]:
        base = super().to_dict()
        self._add_speeds_and_feeds_to(base)
        base.update({
            "cutting_parameters": self.cuttingParameters.to_dict(),
            "grooving_parameters": self.groovingParameters.to_dict(),
            "stock_to_leave": self.stockToLeave.to_dict(),
            "stock_to_leave_enabled": bool(self.stockToLeaveEnabled),
            "m1_parameters": self.m1Parameters.to_dict(),
        })
        return base

    @property
    def radial_profile_id(self) -> int:
        """The Define Radial Profile whose groove it cuts."""
        return int(self.groovingParameters.profile_id or 0)

    def display_name(self) -> str:
        """What the operation is called, in the program's list and its G-code."""
        return f"BiDirectional Grooving (P{self.radial_profile_id})"


@dataclass
class GrooveFinishingParameters:
    profile_id: int
    strategy: GrooveFinishingStrategy

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "GrooveFinishingParameters":
        try:
            strategy = GrooveFinishingStrategy(str(data.get("strategy", "towards_center")).lower())
        except ValueError:
            strategy = GrooveFinishingStrategy.TOWARDS_CENTER
        return GrooveFinishingParameters(
            profile_id=int(data.get("profile_id", 0) or 0),
            strategy=strategy,
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "profile_id": int(self.profile_id),
            "strategy": self.strategy.value,
        }


@dataclass
class GrooveFinishing(TurnableOperation):
    cuttingParameters: GrooveFinishingCuttingParameters
    finishingParameters: GrooveFinishingParameters

    @classmethod
    def from_dict(cls, data: dict) -> "GrooveFinishing":
        speeds_and_feeds = TurnableOperation._parse_speeds_and_feeds(data)
        cutting_parameters = GrooveFinishingCuttingParameters.from_dict(data.get("cutting_parameters", {}))
        finishing_parameters = GrooveFinishingParameters.from_dict(data.get("finishing_parameters", {}))

        return cls(
            order=int(data["order"]),
            type=data["type"],
            generate_gcode=bool(data.get("generate_gcode", True)),
            is_optional_block=bool(data.get("is_optional_block", False)),
            speedsAndFeeds=speeds_and_feeds,
            cuttingParameters=cutting_parameters,
            finishingParameters=finishing_parameters,
        )

    def to_dict(self) -> Dict[str, Any]:
        base = super().to_dict()
        self._add_speeds_and_feeds_to(base)
        base.update({
            "cutting_parameters": self.cuttingParameters.to_dict(),
            "finishing_parameters": self.finishingParameters.to_dict(),
        })
        return base

    @property
    def radial_profile_id(self) -> int:
        """The Define Radial Profile whose groove it cuts."""
        return int(self.finishingParameters.profile_id or 0)

    def display_name(self) -> str:
        """What the operation is called, in the program's list and its G-code."""
        return f"Groove Finishing (P{self.radial_profile_id})"


# ------------------------------- Threading -----------------------------------


def _coerce_thread_location(val):
    if isinstance(val, ThreadLocation):
        return val
    if isinstance(val, str):
        try:
            return ThreadLocation[val]
        except Exception:
            try:
                return ThreadLocation(val)
            except Exception:
                return ThreadLocation.OD
    return ThreadLocation.OD


#: A 60° thread's depth over its pitch, on the radius: external, internal.
EXTERNAL_THREAD_HEIGHT_FACTOR = 0.61344
INTERNAL_THREAD_HEIGHT_FACTOR = 0.54127


@dataclass
class G33Threading(TurnableOperation):
    location: ThreadLocation
    pitch: float
    starts: int
    major_diameter: float
    minor_diameter: float
    z_start: float
    z_end: float
    initial_doc: float
    #: off the thread's diameter, on the radius: where each pass starts and
    #: comes out to
    tool_clearance: float
    spring_passes: int
    minimum_radial_increment: float
    compound_angle: float
    m1Parameters: M1Parameters
    infeed: ThreadInfeed = ThreadInfeed.CONSTANT_AREA
    entry_taper: ThreadTaper = field(default_factory=ThreadTaper)
    exit_taper: ThreadTaper = field(default_factory=ThreadTaper)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "G33Threading":
        speeds_and_feeds = TurnableOperation._parse_speeds_and_feeds(data)
        m1_parameters = M1Parameters.from_dict(
            data.get("m1_parameters") or {"include_m1": False}
        )
        d = dict(data)
        return cls(
            order=int(d["order"]),
            type=d["type"],
            generate_gcode=bool(d.get("generate_gcode", True)),
            is_optional_block=bool(d.get("is_optional_block", False)),
            speedsAndFeeds=speeds_and_feeds,
            location=_coerce_thread_location(d.get("location", "OD")),
            pitch=float(d["pitch"]),
            starts=int(d.get("starts", 1)),
            major_diameter=float(d["major_diameter"]),
            minor_diameter=float(d["minor_diameter"]),
            z_start=float(d["z_start"]),
            z_end=float(d["z_end"]),
            initial_doc=float(d.get("initial_doc", 0.0)),
            tool_clearance=clearance_distance(d.get("tool_clearance")),
            spring_passes=int(d.get("spring_passes", 0)),
            minimum_radial_increment=float(d.get("minimum_radial_increment", 0.0)),
            compound_angle=float(d.get("compound_angle", 0.0)),
            m1Parameters=m1_parameters,
            infeed=ThreadInfeed.of(d.get("infeed", ThreadInfeed.CONSTANT_AREA.value)),
            entry_taper=ThreadTaper.from_dict(d.get("entry_taper")),
            exit_taper=ThreadTaper.from_dict(d.get("exit_taper")),
        )

    @property
    def final_radial_depth(self) -> float:
        return abs(float(self.major_diameter) - float(self.minor_diameter)) / 2.0

    @property
    def lead(self) -> float:
        """How far along Z a turn goes: the pitch times the starts."""
        return float(self.pitch) * max(1, int(self.starts or 1))

    def calculated_diameter(self, pitch: Optional[float] = None) -> Dict[str, float]:
        """The diameter not taught in, from the one that is and ``pitch`` -
        the thread's own when None - as the edit that sets it: Minor Ø from
        Major Ø for an OD thread, Major Ø from Minor Ø for an ID one. {}
        while the one taught in or the pitch is not set."""
        pitch = float(self.pitch if pitch is None else pitch)
        if self.location is ThreadLocation.ID:
            taught = float(self.minor_diameter)
            key, value = "major_diameter", taught + 2.0 * INTERNAL_THREAD_HEIGHT_FACTOR * pitch
        else:
            taught = float(self.major_diameter)
            key, value = "minor_diameter", taught - 2.0 * EXTERNAL_THREAD_HEIGHT_FACTOR * pitch
        if pitch <= 0 or taught <= 0:
            return {}
        return {key: round(value, 3)}

    def to_dict(self) -> Dict[str, Any]:
        base = super().to_dict()
        base.update({
            "location": self.location.value,
            "pitch": self.pitch,
            "starts": self.starts,
            "major_diameter": self.major_diameter,
            "minor_diameter": self.minor_diameter,
            "z_start": self.z_start,
            "z_end": self.z_end,
            "initial_doc": self.initial_doc,
            "tool_clearance": self.tool_clearance,
            "spring_passes": self.spring_passes,
            "minimum_radial_increment": self.minimum_radial_increment,
            "compound_angle": self.compound_angle,
            "m1_parameters": self.m1Parameters.to_dict(),
            "infeed": self.infeed.value,
            "entry_taper": self.entry_taper.to_dict(),
            "exit_taper": self.exit_taper.to_dict(),
        })
        return self._add_speeds_and_feeds_to(base)

    def display_name(self) -> str:
        """What the operation is called, in the program's list and its G-code."""
        return f"G33 Threading (P: {self.pitch})"


@dataclass(frozen=True)
class ThreadReference:
    """Where a thread already cut was picked up: the threading tool's tip
    put in the middle of its groove, the spindle stopped - ``z`` where the
    tip stood (work coordinates), ``spindle_angle`` the spindle's angle past
    its index then (degrees, 0..360) and ``tool_no`` the tool it was done
    with, whose tip ``z`` is."""
    z: float
    spindle_angle: float
    tool_no: int

    @staticmethod
    def from_dict(data) -> Optional["ThreadReference"]:
        if not isinstance(data, dict):
            return None
        try:
            return ThreadReference(z=float(data["z"]), spindle_angle=float(data["spindle_angle"]) % 360.0,
                                   tool_no=int(data["tool_no"]))
        except (KeyError, TypeError, ValueError):
            return None

    def to_dict(self) -> Dict[str, Any]:
        return {"z": float(self.z), "spindle_angle": float(self.spindle_angle), "tool_no": int(self.tool_no)}


@dataclass
class ThreadRepair(G33Threading):
    """A thread already cut, cut again in its own groove: a G33 thread whose
    every pass starts at the spindle angle (G33's D) that puts the tool on the
    groove it was picked up in (``reference``). Its passes go in radially
    only (CONSTANT_DEPTH), each from Z Start, so that angle is every pass's."""
    reference: Optional[ThreadReference] = None

    def __post_init__(self):
        self.infeed = ThreadInfeed.CONSTANT_DEPTH
        self.compound_angle = 0.0

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ThreadRepair":
        op = super().from_dict(data)
        op.reference = ThreadReference.from_dict(data.get("reference"))
        return op

    def to_dict(self) -> Dict[str, Any]:
        base = super().to_dict()
        base["reference"] = self.reference.to_dict() if self.reference is not None else None
        return base

    def display_name(self) -> str:
        return f"Thread Repair (P: {self.pitch})"


# -------------------------------- Drilling -----------------------------------

@dataclass
class Drilling(TurnableOperation):
    drillingParameters: DrillingParameters
    m1Parameters: M1Parameters

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "Drilling":
        speeds_and_feeds = TurnableOperation._parse_speeds_and_feeds(data)

        drilling_parameters = DrillingParameters.from_dict(data.get("drilling_parameters", {}))
        m1_parameters = M1Parameters.from_dict(data.get("m1_parameters", {}))

        return Drilling(
            order=int(data["order"]),
            type=data["type"],
            generate_gcode=bool(data.get("generate_gcode", True)),
            is_optional_block=bool(data.get("is_optional_block", False)),
            speedsAndFeeds=speeds_and_feeds,
            drillingParameters=drilling_parameters,
            m1Parameters=m1_parameters,
        )

    def to_dict(self) -> Dict[str, Any]:
        base = super().to_dict()
        self._add_speeds_and_feeds_to(base)
        base.update({
            "drilling_parameters": self.drillingParameters.to_dict(),
            "m1_parameters": self.m1Parameters.to_dict(),
        })
        return base

    def display_name(self) -> str:
        """What the operation is called, in the program's list and its G-code."""
        return "Drilling"


# --------------------------------- Tapping -----------------------------------

@dataclass
class Tapping(TurnableOperation):
    tappingParameters: TappingParameters
    m1Parameters: M1Parameters

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "Tapping":
        speeds_and_feeds = TurnableOperation._parse_speeds_and_feeds(data)

        cutting_parameters = TappingParameters.from_dict(data.get("tapping_parameters", {}))
        m1_parameters = M1Parameters.from_dict(data.get("m1_parameters", {}))

        return Tapping(
            order=int(data["order"]),
            type=data["type"],
            generate_gcode=bool(data.get("generate_gcode", True)),
            is_optional_block=bool(data.get("is_optional_block", False)),
            speedsAndFeeds=speeds_and_feeds,
            tappingParameters=cutting_parameters,
            m1Parameters=m1_parameters,
        )

    def to_dict(self) -> Dict[str, Any]:
        base = super().to_dict()
        self._add_speeds_and_feeds_to(base)
        base.update({
            "tapping_parameters": self.tappingParameters.to_dict(),
            "m1_parameters": self.m1Parameters.to_dict(),
        })
        return base

    def display_name(self) -> str:
        """What the operation is called, in the program's list and its G-code."""
        return "Tapping"


# --------------------------------- Parting -----------------------------------

@dataclass
class EdgeBreak:
    blend_type: BlendType
    chamfer_width: float
    fillet_radius: float

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "EdgeBreak":
        if not isinstance(data, dict):
            raise TypeError("edge_break must be a dict")

        blend_raw = data.get("blend_type", "none")
        chamfer_width = data.get("chamfer_width", 0.0)
        fillet_radius = data.get("fillet_radius", 0.0)

        if isinstance(blend_raw, BlendType):
            blend = blend_raw
        elif isinstance(blend_raw, str):
            try:
                blend = BlendType(blend_raw)
            except ValueError:
                raise ValueError(f"Invalid blend_type: {blend_raw!r}")
        else:
            raise TypeError("blend_type must be a string or BlendType")

        return EdgeBreak(
            blend_type=blend,
            chamfer_width=float(chamfer_width),
            fillet_radius=float(fillet_radius)
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "blend_type": self.blend_type.value,
            "chamfer_width": float(self.chamfer_width),
            "fillet_radius": float(self.fillet_radius)
        }

@dataclass
class Parting(TurnableOperation):
    partingParameters: PartingParameters
    edgeBreak: EdgeBreak

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "Parting":
        speeds_and_feeds = TurnableOperation._parse_speeds_and_feeds(data)

        parting_parameters = PartingParameters.from_dict(data.get("parting_parameters", {}))
        edge_break = EdgeBreak.from_dict(data.get("edge_break", {}))

        return Parting(
            order=int(data["order"]),
            type=data["type"],
            generate_gcode=bool(data.get("generate_gcode", True)),
            is_optional_block=bool(data.get("is_optional_block", False)),
            speedsAndFeeds=speeds_and_feeds,
            partingParameters=parting_parameters,
            edgeBreak=edge_break
        )

    def to_dict(self) -> Dict[str, Any]:
        base = super().to_dict()
        self._add_speeds_and_feeds_to(base)
        base.update({
            "parting_parameters": self.partingParameters.to_dict(),
            "edge_break": self.edgeBreak.to_dict(),
        })
        return base

    def display_name(self) -> str:
        """What the operation is called, in the program's list and its G-code."""
        return "Parting"


# --------------------------------- Program -----------------------------------

@dataclass
class ProgramTool:
    """A tool a program's operations cut with: a holder - the T number - and
    the cutting tool that was in it, as it was when chosen (``snapshot``:
    {"holder": ..., "cutting_tool": CuttingTool.to_json()}), so the program
    can tell later whether the Tool Library still has it. ``id`` is the
    program's own number for it, what an operation's toolRef names; the tool
    change to it goes to ``toolchange_position``."""
    id: int
    tool_holder_id: int
    cutting_tool_id: Optional[int]
    toolchange_position: PredefinedPosition = PredefinedPosition.G28
    snapshot: Dict[str, Any] = field(default_factory=dict)

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "ProgramTool":
        try:
            position = PredefinedPosition(str(data.get("toolchange_position", "G28")).upper())
        except ValueError:
            position = PredefinedPosition.G28
        cutting_tool_id = data.get("cutting_tool_id")
        return ProgramTool(
            id=int(data["id"]),
            tool_holder_id=int(data["tool_holder_id"]),
            cutting_tool_id=int(cutting_tool_id) if cutting_tool_id is not None else None,
            toolchange_position=position,
            snapshot=dict(data.get("snapshot") or {}),
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "tool_holder_id": self.tool_holder_id,
            "cutting_tool_id": self.cutting_tool_id,
            "toolchange_position": self.toolchange_position.value,
            "snapshot": self.snapshot,
        }


@dataclass
class Program:
    id: str
    header: Header
    operations: List[Operation]
    tools: List[ProgramTool] = field(default_factory=list)
    filename: Optional[str] = field(default=None, repr=False, compare=False)

    @staticmethod
    def from_dict(data: Dict[str, Any]) -> "Program":
        header = Header.from_dict(data["header"])
        tools = [ProgramTool.from_dict(tool) for tool in data.get("tools", [])]
        operations = [Operation.from_dict(op) for op in data.get("operations", [])]
        return Program(id=data["id"], header=header, operations=operations, tools=tools)

    def tool(self, tool_ref: Optional[int]) -> Optional[ProgramTool]:
        """The program's tool ``tool_ref``, or None."""
        if tool_ref is None:
            return None
        return next((tool for tool in self.tools if tool.id == tool_ref), None)

    def index_of(self, op) -> int:
        """Where ``op`` is in the operations: that very one, or - a draft of
        it, an editor's - the one of its order; past the last when neither."""
        for index, other in enumerate(self.operations):
            if other is op:
                return index
        return next((index for index, other in enumerate(self.operations) if other.order == op.order),
                    len(self.operations))

    def tool_of(self, op) -> Optional[ProgramTool]:
        """The tool operation ``op`` cuts with, or None."""
        return self.tool(getattr(op, "toolRef", None))

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "header": self.header.to_dict(),
            "tools": [tool.to_dict() for tool in self.tools],
            "operations": [op.to_dict() for op in self.operations]
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=4)

    @staticmethod
    def from_json(json_str: str) -> "Program":
        return Program.from_dict(json.loads(json_str))


# --------------------------- Operation registry ------------------------------

operation_types: Dict[str, Type[Operation]] = {
    "positionAt": PositionAt,
    "facing": Facing,
    "turning": Turning,
    "turningFinish": TurningFinish,
    "knurling": Knurling,
    "defineProfile": DefineProfile,
    "importDxfProfile": ImportDxfProfile,
    "defineRadialProfile": DefineRadialProfile,
    "profiling": Profiling,
    "profileRoughing": ProfileRoughing,
    "profileContour": ProfileContour,
    "grooveRoughing": GrooveRoughing,
    "grooveBidirectional": GrooveBidirectional,
    "grooveFinishing": GrooveFinishing,
    "g33Threading": G33Threading,
    "threadRepair": ThreadRepair,
    "drilling": Drilling,
    "tapping": Tapping,
    "parting": Parting
}

# -------------------- CAM config objects (built from the operations) -------------------


@dataclass(frozen=True)
class ProfileRoughingConfig:
    x_start: float
    z_start: float
    doc: float
    retract: float
    feed_rate: float
    stock_x: float
    stock_z: float
    profiling_type: ProfilingType
    pass_type: PassType
    optional_prefix: str
    #: where the tool is placed before it starts and after it is done, (X,
    #: a diameter, Z); None: the retract out from X Start and Z Start
    start_point: Optional[Tuple[float, float]] = None
    #: the diagonal passes' angle from the Z axis, in degrees
    diagonal_angle: float = DIAGONAL_ANGLE


@dataclass(frozen=True)
class ProfileContourConfig:
    """What a Profile Contour or a Turning-Finish is planned and written
    from (profile_contour.parse_profile_contour_config)."""
    #: P1, X a diameter
    x_start: float
    z_start: float
    #: how far off the contour the tool retracts (the planner's retract): a
    #: Turning-Finish's fixed one; none for a Profile Contour
    retract: float
    #: where the tool is placed before it starts, and goes back to after
    #: each pass, (X, a diameter, Z): P1 with the tool clearance off it
    start_point: Tuple[float, float]
    feed_rate: float
    #: the stock on the part before the first pass, radial and axial
    stock_x: float
    stock_z: float
    #: the passes that stock is taken off in, the last one on the profile
    passes: int
    profiling_type: ProfilingType
    optional_prefix: str
