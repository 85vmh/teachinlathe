import os
from datetime import datetime

from teachinlathe.conversational.model.data_types import (
    BlendType,
    CuttingParameters,
    Drilling,
    DrillingParameters,
    EdgeBreak,
    Facing,
    G33Threading,
    GeometryParameters,
    Groove,
    GrooveBottom,
    GrooveBidirectional,
    GrooveBidirectionalCuttingParameters,
    GrooveBidirectionalParameters,
    GrooveFinishing,
    GrooveFinishingCuttingParameters,
    GrooveFinishingParameters,
    GrooveFinishingStrategy,
    GrooveFlank,
    GrooveRoughing,
    GrooveRoughingCuttingParameters,
    GrooveRoughingParameters,
    GrooveRoughingStrategy,
    Header,
    Knurling,
    KnurlingCuttingParameters,
    KnurlingGeometryParameters,
    M1Parameters,
    MoveSequence,
    PositionAt,
    PositionDetails,
    InspectPosition,
    Parting,
    PartingParameters,
    PassType,
    ProfileBlend,
    ProfileContour,
    ProfileContourStrategy,
    ProfileRoughing,
    ProfileRoughingStrategy,
    Profiling,
    ProfilingCuttingParameters,
    ProfilingOptions,
    ProfilingParameters,
    ProfilingType,
    Program,
    StockToLeave,
    SpindleMode,
    SpeedsAndFeeds,
    StartPoint,
    Strategy,
    Tapping,
    TappingParameters,
    ThreadLocation,
    ThreadRepair,
    ToolClearance,
    Turning,
    TurningBlend,
    TurningCuttingParameters,
    TurningGeometryParameters,
    TurningUndercutParameters,
    TurningFinish,
    FinishingDirection,
    Workpiece,
    DefineProfile,
    ImportDxfProfile,
    DefineRadialProfile,
)
from teachinlathe.tooling.model.data_types import SpindleDirection


def _speeds(rpm=1000, feed_rate=None, feed_rate_2=None):
    """A new operation's speeds and feeds: M4, ``rpm``, and its feeds - none
    for the ones that go by the pitch."""
    return SpeedsAndFeeds(direction=SpindleDirection.M4, mode=SpindleMode.RPM, rpm_value=rpm,
                          feed_rate=feed_rate, feed_rate_2=feed_rate_2)


def make_default_operation(op_type: str, order: int = 1, profiling_type=None):
    """A new operation of ``op_type``, with the factory's values; a Profile
    Roughing or Contour cutting ``profiling_type`` (OD when not given)."""
    profiling_type = ProfilingType(profiling_type) if profiling_type else ProfilingType.OD
    m1_default = M1Parameters(include_m1=False, inspect_position=InspectPosition.G28)

    if op_type == "positionAt":
        return PositionAt(
            order=order,
            type=op_type,
            generate_gcode=True,
            is_optional_block=False,
            position_details=PositionDetails(
                x_pos=0.0,
                z_pos=0.0,
                move_sequence=MoveSequence.XZ,
                stop_spindle_before_positioning=False,
                include_m0=False,
            ),
        )
    if op_type == "defineRadialProfile":
        return DefineRadialProfile(
            order=order,
            type=op_type,
            generate_gcode=True,
            is_optional_block=False,
            profile_id=1,
            profile_type=ProfilingType.OD,
            profile_primitives=[Groove(
                primitive_id=1,
                right_flank=GrooveFlank(x_start=30.0, z_start=0.0),
                bottom=GrooveBottom(x_end_right=20.0, x_end_left=20.0),
                left_flank=GrooveFlank(x_start=30.0, z_start=-5.0),
            )],
        )
    if op_type == "facing":
        return Facing(
            order=order, type=op_type, generate_gcode=True, is_optional_block=False,
            speedsAndFeeds=_speeds(feed_rate=0.1),
            cuttingParameters=CuttingParameters(doc=0.5, toolClearance=ToolClearance(x=1.0, z=1.0)),
            geometryParameters=GeometryParameters(xStart=0.0, zStart=0.0, xEnd=0.0, zEnd=0.0),
            m1Parameters=m1_default,
            zEndBecomesNewZ0=False,
        )
    if op_type == "turning":
        return Turning(
            order=order, type=op_type, generate_gcode=True, is_optional_block=False,
            speedsAndFeeds=_speeds(feed_rate=0.1),
            cuttingParameters=TurningCuttingParameters(ap=0.5, toolClearance=ToolClearance(x=1.0, z=1.0)),
            geometryParameters=TurningGeometryParameters(
                xStart=0.0, zStart=0.0, xEnd=0.0, zEnd=0.0,
                startBlend=TurningBlend(), shoulderBlend=TurningBlend(),
            ),
            stockToLeave=StockToLeave(stockToLeaveX=0.0, stockToLeaveZ=0.0),
            m1Parameters=M1Parameters(include_m1=True, inspect_position=InspectPosition.G28),
        )
    if op_type == "turningFinish":
        return TurningFinish(
            order=order, type=op_type, generate_gcode=True, is_optional_block=False,
            speedsAndFeeds=_speeds(feed_rate=0.1), parentOrder=0,
            p1X=0.0, p1Z=0.0,
            initialStockToLeave=StockToLeave(stockToLeaveX=0.0, stockToLeaveZ=0.0),
            finishingDirection=FinishingDirection.TOWARDS_Z_MINUS,
            addUndercut=False, undercutParameters=TurningUndercutParameters(),
            m1Parameters=m1_default,
            toolClearance=ToolClearance(x=0.5, z=0.5),
        )
    if op_type == "knurling":
        return Knurling(
            order=order, type=op_type, generate_gcode=True, is_optional_block=False,
            speedsAndFeeds=_speeds(),
            cuttingParameters=KnurlingCuttingParameters(doc=0.5, toolClearance=1.0, groovesCount=1),
            geometryParameters=KnurlingGeometryParameters(zStart=0.0, zEnd=0.0, xStart=0.0),
            m1Parameters=M1Parameters(include_m1=True, inspect_position=InspectPosition.G28),
        )
    if op_type == "profiling":
        return Profiling(
            order=order, type=op_type, generate_gcode=True, is_optional_block=False,
            speedsAndFeeds=_speeds(feed_rate=0.1),
            cuttingParameters=ProfilingCuttingParameters(doc=0.5, retract=1.0),
            profilingParameters=ProfilingParameters(profile_id=1, xStart=0.0, zStart=0.0),
            profilingOptions=ProfilingOptions(
                strategy=Strategy.ROUGH, stockToLeaveX=0.0, stockToLeaveZ=0.0, finishPasses=1, finishSpringPasses=0
            ),
        )
    if op_type == "profileRoughing":
        return ProfileRoughing(
            order=order, type=op_type, generate_gcode=True, is_optional_block=False,
            speedsAndFeeds=_speeds(feed_rate=0.1),
            cuttingParameters=CuttingParameters(doc=0.5, toolClearance=ToolClearance(x=1.0, z=1.0)),
            profilingParameters=ProfilingParameters(profile_id=1, xStart=0.0, zStart=2.0),
            profileRoughingStrategy=ProfileRoughingStrategy(
                profiling_type=profiling_type,
                pass_type=PassType.AXIAL,
            ),
            stockToLeave=StockToLeave(stockToLeaveX=0.0, stockToLeaveZ=0.0),
            m1Parameters=M1Parameters(include_m1=False, inspect_position=InspectPosition.G28),
        )
    if op_type == "profileContour":
        return ProfileContour(
            order=order, type=op_type, generate_gcode=True, is_optional_block=False,
            speedsAndFeeds=_speeds(feed_rate=0.1),
            profilingParameters=ProfilingParameters(profile_id=1, xStart=0.0, zStart=0.0),
            profileContourStrategy=ProfileContourStrategy(profiling_type=profiling_type),
            initialStockToLeave=StockToLeave(stockToLeaveX=0.0, stockToLeaveZ=0.0),
            passesCount=2,
            m1Parameters=M1Parameters(include_m1=False, inspect_position=InspectPosition.G28),
            stockInherited=True,
            toolClearance=ToolClearance(x=1.0, z=1.0),
        )
    if op_type == "grooveRoughing":
        return GrooveRoughing(
            order=order, type=op_type, generate_gcode=True, is_optional_block=False,
            speedsAndFeeds=_speeds(feed_rate=0.1),
            cuttingParameters=GrooveRoughingCuttingParameters(
                peckDepth=3.0, toolClearance=ToolClearance(x=1.0, z=1.0), dwellTime=0.5
            ),
            roughingParameters=GrooveRoughingParameters(
                profile_id=1,
                strategy=GrooveRoughingStrategy.START_CENTER,
                initial_offset=1.5,
                afterwards_offset=1.0,
            ),
            stockToLeave=StockToLeave(stockToLeaveX=0.5, stockToLeaveZ=0.2),
            stockToLeaveEnabled=False,
            m1Parameters=M1Parameters(include_m1=False, inspect_position=InspectPosition.G28),
        )
    if op_type == "grooveBidirectional":
        return GrooveBidirectional(
            order=order, type=op_type, generate_gcode=True, is_optional_block=False,
            speedsAndFeeds=_speeds(feed_rate=0.1),
            cuttingParameters=GrooveBidirectionalCuttingParameters(
                doc=1.0, toolClearance=ToolClearance(x=1.0, z=1.0), dwellTime=0.0),
            groovingParameters=GrooveBidirectionalParameters(profile_id=1),
            stockToLeave=StockToLeave(stockToLeaveX=0.2, stockToLeaveZ=0.2),
            stockToLeaveEnabled=True,
            m1Parameters=M1Parameters(include_m1=False, inspect_position=InspectPosition.G28),
        )
    if op_type == "grooveFinishing":
        return GrooveFinishing(
            order=order, type=op_type, generate_gcode=True, is_optional_block=False,
            speedsAndFeeds=_speeds(feed_rate=0.1),
            cuttingParameters=GrooveFinishingCuttingParameters(toolClearance=ToolClearance(x=1.0, z=1.0)),
            finishingParameters=GrooveFinishingParameters(
                profile_id=1,
                strategy=GrooveFinishingStrategy.TOWARDS_CENTER,
            ),
        )
    if op_type == "g33Threading":
        return G33Threading(
            order=order, type=op_type, generate_gcode=True, is_optional_block=False,
            speedsAndFeeds=_speeds(rpm=500),
            location=ThreadLocation.OD, pitch=1.0, starts=1,
            major_diameter=0.0, minor_diameter=0.0, z_start=0.0, z_end=0.0,
            initial_doc=0.3, tool_clearance=1.0, spring_passes=2, minimum_radial_increment=0.0,
            compound_angle=29.0,
            m1Parameters=M1Parameters(include_m1=False, inspect_position=InspectPosition.G28),
        )
    if op_type == "threadRepair":
        return ThreadRepair(
            order=order, type=op_type, generate_gcode=True, is_optional_block=False,
            speedsAndFeeds=_speeds(rpm=500),
            location=ThreadLocation.OD, pitch=1.0, starts=1,
            major_diameter=0.0, minor_diameter=0.0, z_start=0.0, z_end=0.0,
            initial_doc=0.3, tool_clearance=1.0, spring_passes=2, minimum_radial_increment=0.0,
            compound_angle=0.0,
            m1Parameters=M1Parameters(include_m1=False, inspect_position=InspectPosition.G28),
        )
    if op_type == "drilling":
        return Drilling(
            order=order, type=op_type, generate_gcode=True, is_optional_block=False,
            speedsAndFeeds=_speeds(feed_rate=0.05),
            drillingParameters=DrillingParameters(zStart=0.0, zEnd=0.0, toolClearance=2.0, peckDepth=3.0,
                                                  dwellTime=0.5),
            m1Parameters=m1_default,
        )
    if op_type == "tapping":
        return Tapping(
            order=order, type=op_type, generate_gcode=True, is_optional_block=False,
            speedsAndFeeds=_speeds(rpm=500),
            tappingParameters=TappingParameters(zStart=0.0, zEnd=0.0, toolClearance=2.0, peckDepth=0.0,
                                                pitch=1.0),
            m1Parameters=m1_default,
        )
    if op_type == "parting":
        return Parting(
            order=order, type=op_type, generate_gcode=True, is_optional_block=False,
            speedsAndFeeds=_speeds(rpm=500, feed_rate=0.05, feed_rate_2=0.02),
            partingParameters=PartingParameters(
                xStart=0.0, xEnd=0.0, zPos=0.0, second_feed_x_pos=5.0, toolClearance=1.0
            ),
            edgeBreak=EdgeBreak(blend_type=BlendType.NONE, chamfer_width=0.0, fillet_radius=0.0),
        )
    if op_type in ("defineProfile", "importDxfProfile"):
        default_start = StartPoint(primitive_id=1, primitive_type="startPoint",
                                   x_start=0.0, z_start=0.0,
                                   blend=ProfileBlend(blend_type=BlendType.NONE))
        profile_cls = ImportDxfProfile if op_type == "importDxfProfile" else DefineProfile
        return profile_cls(
            order=order, type=op_type, generate_gcode=True, is_optional_block=False,
            profile_id=1, profile_type=ProfilingType.OD, profile_primitives=[default_start],
        )
    raise ValueError(f"Unknown operation type: {op_type!r}")


def make_new_program(folder_path: str):
    timestamp = datetime.now()
    file_stamp = timestamp.strftime("%d_%m_%Y_%H_%M_%S")
    display_stamp = timestamp.strftime("%Y-%m-%d %H:%M:%S")
    filename = f"program_{file_stamp}.json"
    file_path = os.path.join(folder_path, filename)
    program_name = f"Program {file_stamp}"
    header = Header(
        name=program_name,
        created_date=display_stamp,
        last_edit=display_stamp,
        datum=1,
        units="mm",
        workpiece=Workpiece(material="", external_diameter=0.0, internal_diameter=0.0, stickout_length=0.0, stock_length=0.0),
    )
    return Program(id=os.path.splitext(filename)[0], header=header, operations=[], filename=file_path)
