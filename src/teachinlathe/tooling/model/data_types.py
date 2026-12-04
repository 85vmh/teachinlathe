"""The tool library's domain model.

A tool LinuxCNC can use is two things put together: a ToolHolder - the
station on the turret or the gang plate, radial or axial - and the
CuttingTool clamped in it. Putting a cutting tool into a holder invalidates
whatever offsets the holder had, so the holder is not usable again until it
has been touched off.

Everything here maps one-to-one onto tool_holders.json and cutting_tools.json.
The enums carry the strings those files use, so the strings are written once,
here, and nowhere else. Serialisation is generic (see `to_json` and
`from_json`): adding a field to a dataclass is all it takes to persist it.
"""

from __future__ import annotations

import dataclasses
import types
import typing
from dataclasses import dataclass
from enum import Enum, IntEnum
from typing import Any, ClassVar, Dict, Optional, Type, TypeVar


# ── Enums ───────────────────────────────────────────────────────────────────


class CuttingToolType(str, Enum):
    """What kind of cutting tool, the category it is listed under, and what
    one of them is called.

    The heading and the name live on the member so they cannot drift apart
    from it.
    """

    def __new__(cls, value: str, label: str, tool_name: str):
        member = str.__new__(cls, value)
        member._value_ = value
        member.label = label
        member.tool_name = tool_name
        return member

    TURNING = "turning", "Turning Tools", "Turning Tool"
    BORING = "boring", "Boring Tools", "Boring Tool"
    BLADE = "blade", "Parting/Grooving/Trepanning", "Blade"
    THREADING = "threading", "Threading Tools", "Threading Tool"
    DRILLING = "drilling", "Drilling Tools", "Drill"
    REAMING = "reaming", "Reaming Tools", "Reamer"
    TAPPING = "tapping", "Tapping Tools", "Tap"


class HolderOrientation(str, Enum):
    RADIAL = "radial"
    AXIAL = "axial"


class ZOffsetPlace(str, Enum):
    """Which point of a blade the Z offset was taken from: its -1 corner,
    its middle (0) or its +1 corner."""

    LEFT = "-1"
    MIDDLE = "0"
    RIGHT = "1"


class TwistDirection(str, Enum):
    RIGHT_HAND = "right_hand"
    LEFT_HAND = "left_hand"

    @property
    def spindle_direction(self) -> "SpindleDirection":
        """The only way a drill or a tap of this hand cuts: a right-hand one
        with M3, a left-hand one with M4."""
        return SpindleDirection.M3 if self is TwistDirection.RIGHT_HAND else SpindleDirection.M4


class SpindleDirection(IntEnum):
    """The way the spindle turns for the tool, as the M code that starts it:
    M3 clockwise, M4 counter-clockwise. Stored as the code's number."""

    M3 = 3
    M4 = 4

    @staticmethod
    def default_for(back_tool_lathe: bool) -> "SpindleDirection":
        """The direction a new tool off the center line starts with: M3 on a
        front toolpost, M4 on a back one. A drill, a reamer or a tap turns
        the way it cuts, whichever side the toolpost is on."""
        return SpindleDirection.M4 if back_tool_lathe else SpindleDirection.M3


# ── Generic JSON codec ──────────────────────────────────────────────────────

T = TypeVar("T")


def to_json(obj: Any) -> Any:
    """A dataclass, enum or plain value, as what json.dumps takes."""
    if hasattr(obj, "to_json") and not isinstance(obj, type):
        return obj.to_json()
    return _encode(obj)


def _encode(obj: Any) -> Any:
    if isinstance(obj, Enum):
        return obj.value
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return {f.name: to_json(getattr(obj, f.name)) for f in dataclasses.fields(obj)}
    if isinstance(obj, (list, tuple)):
        return [to_json(item) for item in obj]
    return obj


def from_json(cls: Type[T], raw: Dict[str, Any]) -> T:
    """Build a `cls` dataclass from its JSON dict.

    Keys the class does not know are ignored; keys it does not find get the
    field's default, which is how an older file keeps loading after a field
    is added.
    """
    hints = typing.get_type_hints(cls)
    kwargs = {}
    for f in dataclasses.fields(cls):
        if not f.init or f.name not in raw:
            continue
        kwargs[f.name] = _decode(hints[f.name], raw[f.name])
    return cls(**kwargs)


def _decode(hint: Any, raw: Any) -> Any:
    if raw is None:
        return None
    origin = typing.get_origin(hint)
    if origin in (typing.Union, types.UnionType):
        inner = [arg for arg in typing.get_args(hint) if arg is not type(None)]
        return _decode(inner[0], raw)
    if isinstance(hint, type):
        if issubclass(hint, Enum):
            return hint(raw)
        if dataclasses.is_dataclass(hint):
            return from_json(hint, raw)
        if hint is float:
            return float(raw)
    return raw


def _fmt(value: Optional[float]) -> str:
    return "-" if value is None else f"{value:g}"


# ── Cutting tool parts ──────────────────────────────────────────────────────


@dataclass
class InsertSpec:
    """An ISO insert designation, e.g. CCMT 06 02. The codes stay strings:
    "06" and "02" are designations, not numbers."""

    geometry: str = ""
    size: str = ""
    radius: str = ""

    def summary(self) -> str:
        return f"{self.geometry.upper()} {self.size} {self.radius}"


@dataclass
class SolidBody:
    """The body of a solid boring bar."""

    tip_angle: float = 0.0
    diameter: float = 0.0
    max_radial_undercut: float = 0.0


# ── Cutting tools ───────────────────────────────────────────────────────────


@dataclass(kw_only=True)
class CuttingTool:
    """What is clamped in a holder. Subclasses set TYPE and are registered
    by it, which is how `from_json` knows which class a "type" names."""

    TYPE: ClassVar[CuttingToolType]
    _registry: ClassVar[Dict[CuttingToolType, Type["CuttingTool"]]] = {}

    cutting_tool_id: int
    spindle_direction: SpindleDirection = SpindleDirection.M4
    #: The operator's note on the tool, at most COMMENT_MAX_LENGTH characters.
    comment: str = ""

    COMMENT_MAX_LENGTH: ClassVar[int] = 200

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        tool_type = cls.__dict__.get("TYPE")
        if tool_type is not None:
            CuttingTool._registry[tool_type] = cls

    @classmethod
    def class_for(cls, tool_type: CuttingToolType) -> Type["CuttingTool"]:
        return cls._registry[tool_type]

    @property
    def tool_type(self) -> CuttingToolType:
        return self.TYPE

    def to_json(self) -> Dict[str, Any]:
        body = _encode(self)
        # Laid out as the files are: id and type first, then the comment -
        # only when there is one - and the spindle direction last.
        tool_id = body.pop("cutting_tool_id")
        spindle_direction = body.pop("spindle_direction")
        comment = body.pop("comment")
        return {"cutting_tool_id": tool_id, "type": self.TYPE.value,
                **body, **({"comment": comment} if comment else {}),
                "spindle_direction": spindle_direction}

    @staticmethod
    def from_json(raw: Dict[str, Any]) -> "CuttingTool":
        return from_json(CuttingTool.class_for(CuttingToolType(raw["type"])), raw)

    def summary(self) -> str:
        """One line describing the tool, for lists."""
        return f"#{self.cutting_tool_id} {self.details()} · {self.spindle_direction.name}"

    def details(self) -> str:
        raise NotImplementedError


@dataclass(kw_only=True)
class TurningTool(CuttingTool):
    TYPE: ClassVar[CuttingToolType] = CuttingToolType.TURNING

    insert: InsertSpec = dataclasses.field(default_factory=InsertSpec)
    orientation: int = 6
    front_angle: float = 0.0
    back_angle: float = 0.0

    def details(self) -> str:
        from teachinlathe.tooling.model.tool_titles import card_title
        return f"{card_title(self)} · Q{self.orientation}"


@dataclass(kw_only=True)
class BoringTool(TurningTool):
    TYPE: ClassVar[CuttingToolType] = CuttingToolType.BORING

    solid_body: Optional[SolidBody] = None

    def details(self) -> str:
        text = super().details()
        if self.solid_body is not None:
            text += f" · Ø{_fmt(self.solid_body.diameter)}"
        return text


@dataclass(kw_only=True)
class BladeTool(CuttingTool):
    TYPE: ClassVar[CuttingToolType] = CuttingToolType.BLADE

    blade_width: float = 0.0
    left_radius: float = 0.0
    right_radius: float = 0.0
    orientation: int = 6

    def details(self) -> str:
        return (f"width {_fmt(self.blade_width)} · R{_fmt(self.left_radius)}"
                f"/R{_fmt(self.right_radius)} · Q{self.orientation}")


@dataclass(kw_only=True)
class ThreadingTool(CuttingTool):
    TYPE: ClassVar[CuttingToolType] = CuttingToolType.THREADING

    insert: InsertSpec = dataclasses.field(default_factory=InsertSpec)
    orientation: int = 6
    #: A full-profile insert cuts one pitch, in mm.
    pitch: float = 1.5

    def details(self) -> str:
        return f"{self.insert.summary()} · P{_fmt(self.pitch)} · Q{self.orientation}"


@dataclass(kw_only=True)
class DrillingTool(CuttingTool):
    TYPE: ClassVar[CuttingToolType] = CuttingToolType.DRILLING

    diameter: float = 0.0
    tip_angle: float = 118.0
    twist_direction: TwistDirection = TwistDirection.RIGHT_HAND

    def details(self) -> str:
        return f"Ø{_fmt(self.diameter)} · {_fmt(self.tip_angle)}°"


@dataclass(kw_only=True)
class ReamingTool(CuttingTool):
    TYPE: ClassVar[CuttingToolType] = CuttingToolType.REAMING

    diameter: float = 0.0

    def details(self) -> str:
        return f"Ø{_fmt(self.diameter)}"


@dataclass(kw_only=True)
class TappingTool(CuttingTool):
    TYPE: ClassVar[CuttingToolType] = CuttingToolType.TAPPING

    diameter: float = 0.0
    pitch: float = 0.0
    twist_direction: TwistDirection = TwistDirection.RIGHT_HAND

    def details(self) -> str:
        return f"M{_fmt(self.diameter)}x{_fmt(self.pitch)}"


def x_offset_on_center(tool: Optional[CuttingTool]) -> bool:
    """Whether the tool cuts on the spindle's center line - a drill, a reamer,
    a tap. Its X offset is then the distance from the holder to the center of
    rotation: the holder's, not the tool's, so another such tool in the same
    holder, or a change to its diameter or geometry, leaves it as it is (see
    `ToolHolder.center_x_offset`)."""
    return isinstance(tool, (DrillingTool, ReamingTool, TappingTool))


# ── What a tool is for ──────────────────────────────────────────────────────


class ToolKind(str, Enum):
    """What a cutting tool is for, as an operation asks for it: its type,
    and for a blade or a threading tool how it is held."""

    TURNING = "turning"
    BORING = "boring"
    PARTING_BLADE = "parting_blade"
    GROOVING_BLADE = "grooving_blade"
    TREPANNING_BLADE = "trepanning_blade"
    #: a blade held at an orientation none of the others is
    BLADE = "blade"
    OD_THREADING = "od_threading"
    ID_THREADING = "id_threading"
    DRILL = "drill"
    REAMER = "reamer"
    TAP = "tap"


#: A blade's kind by the orientation it is held at.
_BLADE_KINDS = {6: ToolKind.PARTING_BLADE, 8: ToolKind.GROOVING_BLADE,
                5: ToolKind.TREPANNING_BLADE, 7: ToolKind.TREPANNING_BLADE}


def kind_of(tool: CuttingTool) -> ToolKind:
    """What ``tool`` is for."""
    if isinstance(tool, BoringTool):
        return ToolKind.BORING
    if isinstance(tool, TurningTool):
        return ToolKind.TURNING
    if isinstance(tool, BladeTool):
        return _BLADE_KINDS.get(tool.orientation, ToolKind.BLADE)
    if isinstance(tool, ThreadingTool):
        from teachinlathe.tooling.model import threading_catalog
        internal = threading_catalog.hand_of(tool.insert.geometry, tool.orientation) == "IR"
        return ToolKind.ID_THREADING if internal else ToolKind.OD_THREADING
    if isinstance(tool, DrillingTool):
        return ToolKind.DRILL
    if isinstance(tool, ReamingTool):
        return ToolKind.REAMER
    if isinstance(tool, TappingTool):
        return ToolKind.TAP
    raise TypeError(f"no kind for {type(tool).__name__}")


# ── Tool holders ────────────────────────────────────────────────────────────


@dataclass
class ToolHolder:
    """A station a cutting tool is clamped in.

    The holder is the tool LinuxCNC knows as T<tool_holder_id>: its line in
    the tool table is written from it. The offsets are that line's X and Z -
    the tool table is where they live, and only touching off sets them; they
    are kept here as read from it, never saved with the holder.

    Whether an offset can be trusted is the holder's own: `x_touched` and
    `z_touched` say the axis was touched off with the cutting tool it holds
    now. Mounting another tool, or changing the one mounted in a way that
    moves its tip, clears them, and the holder cannot be used until both are
    set again - but X for a tool on the center line, which takes the holder's
    `center_x_offset` when it has one. `z_offset_place` is only meaningful
    for blades, which can be touched off on either corner or in the middle. `last_loaded` is when it
    last went into the spindle, a Unix time, for the recently used list.
    """

    tool_holder_id: int
    orientation: HolderOrientation = HolderOrientation.RADIAL
    cutting_tool_id: Optional[int] = None
    x_touched: bool = False
    z_touched: bool = False
    z_offset_place: Optional[ZOffsetPlace] = None
    #: The X offset a tool on the center line was touched off with: the
    #: holder's distance to the center of rotation, whatever drill, reamer or
    #: tap is in it. Saved with the holder, so it outlasts the tool: kept while
    #: the holder is empty, the X of the next such tool mounted, and forgotten
    #: only when a tool off the center line is. None when there is none.
    center_x_offset: Optional[float] = None
    last_loaded: Optional[float] = None
    x_offset: float = 0.0
    z_offset: float = 0.0

    def mount(self, cutting_tool_id: Optional[int], on_center: bool = False) -> None:
        """Clamp another cutting tool in (None empties the holder), `on_center`
        when it is a tool on the center line (see `x_offset_on_center`).
        Offsets taken with the previous tool no longer apply, and the tool
        table gets zeros for them - but such a tool takes `center_x_offset`
        as its X, touched off already. One off the center line forgets it;
        emptying the holder keeps it."""
        self.cutting_tool_id = cutting_tool_id
        if cutting_tool_id is not None and not on_center:
            self.center_x_offset = None
        takes_center_x = on_center and self.center_x_offset is not None
        self.x_offset = self.center_x_offset if takes_center_x else 0.0
        self.z_offset = 0.0
        self.invalidate_offsets()
        self.x_touched = takes_center_x

    def remember_center_x(self, on_center: bool) -> bool:
        """Keep the X offset as the holder's `center_x_offset`, when the tool
        in it - `on_center`, on the center line - is touched off in X.
        Whether it changed."""
        if not (self.has_tool and on_center and self.x_touched) \
                or self.center_x_offset == self.x_offset:
            return False
        self.center_x_offset = self.x_offset
        return True

    def invalidate_offsets(self, keep_x: bool = False) -> None:
        """The tool's tip moved: it has to be touched off again - in Z only
        when `keep_x`. The values stay in the tool table until it is."""
        if not keep_x:
            self.x_touched = False
        self.z_touched = False
        self.z_offset_place = None

    @property
    def has_tool(self) -> bool:
        return self.cutting_tool_id is not None

    @property
    def is_ready(self) -> bool:
        return self.has_tool and self.x_touched and self.z_touched


@dataclass(frozen=True)
class MountedTool:
    """A cutting tool as it is mounted: in holder ``tool_holder_id`` - the T
    number - and, for a blade, the point its Z offset was taken on."""

    tool_holder_id: int
    tool: CuttingTool
    z_offset_place: Optional[ZOffsetPlace] = None

    @staticmethod
    def of(tools, tool_holder_id: int) -> Optional["MountedTool"]:
        """The tool in holder ``tool_holder_id`` of ``tools`` (the Tool
        Library, or a ToolSnapshot of it); None for an empty one."""
        tool = tools.tool_in(int(tool_holder_id))
        if tool is None:
            return None
        holder = tools.find_holder(int(tool_holder_id))
        return MountedTool(int(tool_holder_id), tool, getattr(holder, "z_offset_place", None))

    @property
    def blade(self) -> Optional[BladeTool]:
        """The tool, when it is a blade; None else."""
        return self.tool if isinstance(self.tool, BladeTool) else None

    @property
    def z_control(self) -> int:
        """Where along the blade its Z offset was taken: -1 its left corner,
        0 its middle - also when not known - 1 its right corner."""
        return int(self.z_offset_place.value) if self.z_offset_place is not None else 0
