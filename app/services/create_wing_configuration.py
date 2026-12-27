from cad_designer.airplane.aircraft_topology.components import Servo
from cad_designer.airplane.aircraft_topology.wing import (
    WingConfiguration,
    TrailingEdgeDevice,
    Spare,
)
from cad_designer.airplane.aircraft_topology.wing import Airfoil
from cad_designer.airplane.aircraft_topology.wing.Turbulator import Turbulator
import os
from pathlib import Path

from app.core.config import settings
from app.core.exceptions import NotFoundError
from app.schemas.wing import Wing as WingModel
from app.services import airfoil_service
from app.schemas.wing import Airfoil as AirfoilModel
from app.schemas.wing import Segment as SegmentModel
from app.schemas.wing import TrailingEdgeDevice as TrailingEdgeDeviceModel
from app.schemas.wing import Turbulator as TurbulatorModel
from app.schemas.wing import Servo as ServoModel
from app.schemas.wing import Spare as SpareModel


def _is_cache_file(reference: str) -> bool:
    """Whether ``reference`` is an existing file of the airfoil cache (already materialised).

    Such a path needs no table lookup, so a CAD worker process, which has no session on the
    request's database, can be handed the paths the request process resolved.
    """
    path = Path(reference)
    if not path.is_absolute() or not path.is_file():
        return False
    return Path(settings.AIRFOIL_CACHE_DIR).resolve() in path.resolve().parents


def resolve_wing_airfoils(wing_schema):
    """A copy of an ASB wing schema with every airfoil reference resolved to its file path.

    For a task that leaves the process (CAD, tessellation): resolved here, where the request's
    database is, so the worker is handed paths and never the table.

    Raises:
        NotFoundError: If a reference resolves to no file (nothing is substituted, ADR 0020).
    """
    resolved = wing_schema.model_copy(deep=True)
    for x_sec in resolved.x_secs:
        path = _resolve_airfoil_reference(str(x_sec.airfoil))
        if "://" not in path and not os.path.isfile(path):
            raise NotFoundError(
                message=f"Airfoil '{x_sec.airfoil}' is not in the airfoil table.",
                entity="Airfoil",
                resource_id=str(x_sec.airfoil),
            )
        x_sec.airfoil = path
    return resolved


def _resolve_airfoil_reference(airfoil_reference: str) -> str:
    """The path of a ``.dat`` file for an airfoil reference: the one resolver (gh-1583).

    Reference -> bare name (path form ``./components/airfoils/x.dat`` or a bare name) -> airfoil
    table row -> the materialised cache file. A URL is passed through, as is a reference that
    resolves nowhere (the consumer decides what that means; none substitutes another airfoil).
    The session is opened here, as the ``cad_designer`` reader does for its lookup.
    """
    if not airfoil_reference or "://" in airfoil_reference:
        return airfoil_reference
    if _is_cache_file(airfoil_reference):
        return airfoil_reference
    name = airfoil_service.airfoil_reference_name(airfoil_reference)
    with airfoil_service.reader_session() as db:
        try:
            return str(airfoil_service.materialise_dat(db, name))
        except NotFoundError:
            pass
    legacy = airfoil_service.legacy_dat_file(airfoil_reference)
    return str(legacy) if legacy is not None else airfoil_reference


def create_airfoil(airfoil_model: AirfoilModel) -> Airfoil | None:
    if airfoil_model is None:
        return None
    initialization_dict = airfoil_model.__dict__.copy()
    initialization_dict["airfoil"] = _resolve_airfoil_reference(initialization_dict["airfoil"])
    return Airfoil(**initialization_dict)


def create_servo(servo_model: ServoModel) -> Servo | int | None:
    if type(servo_model) is int:
        return servo_model
    elif servo_model is None:
        return None
    d = servo_model.__dict__.copy()
    d.pop("component_id", None)  # API-only field, not in topology Servo
    return Servo(**d)


def create_trailing_edge_device(ted_model: TrailingEdgeDeviceModel) -> TrailingEdgeDevice | None:
    if ted_model is None:
        return None
    initialization_dict = ted_model.__dict__.copy()
    initialization_dict["servo"] = create_servo(ted_model.servo)
    return TrailingEdgeDevice(**initialization_dict)


def create_turbulator(turbulator_model: TurbulatorModel | None) -> Turbulator | None:
    """Convert a schema Turbulator (app.schemas.wing.Turbulator) to a topology Turbulator."""
    if turbulator_model is None:
        return None
    return Turbulator(
        form=turbulator_model.form,
        height_mm=turbulator_model.height_mm,
        position_root=turbulator_model.position_root,
        position_tip=turbulator_model.position_tip,
        enabled=turbulator_model.enabled,
    )


def create_spare(spare_model: SpareModel) -> Spare | None:
    return Spare(**spare_model.__dict__.copy()) if spare_model is not None else None


def create_segment(segment_model: SegmentModel) -> dict | None:
    if segment_model is None:
        return None
    initialization_dict = segment_model.__dict__.copy()
    initialization_dict["sweep_is_angle"] = False
    initialization_dict["tip_airfoil"] = create_airfoil(segment_model.tip_airfoil)
    if segment_model.spare_list is not None:
        initialization_dict["spare_list"] = (
            *[create_spare(spare) for spare in segment_model.spare_list],
        )
    else:
        initialization_dict["spare_list"] = None
    initialization_dict["trailing_edge_device"] = (
        create_trailing_edge_device(segment_model.trailing_edge_device)
        if segment_model.trailing_edge_device is not None
        else None
    )
    initialization_dict["turbulator"] = create_turbulator(
        getattr(segment_model, "turbulator", None)
    )

    del initialization_dict["root_airfoil"]
    del initialization_dict["tip_type"]
    initialization_dict.pop("wing_segment_type", None)

    return initialization_dict


def create_tip_segment(segment_model: SegmentModel) -> dict | None:
    """Build the kwargs for ``WingConfiguration.add_tip_segment``.

    A ``WingConfiguration`` tip segment is a cosmetic wing-end cap by
    design — :meth:`WingConfiguration.add_tip_segment` does not accept
    ``spare_list`` or ``trailing_edge_device``. If the caller put a
    control surface on a segment that also carries ``tip_type``, gh-523
    used to silently drop the TED here; we now refuse loudly at the
    validation layer above (see :func:`create_wing_configuration`).
    """
    if segment_model is None:
        return None
    initialization_dict = segment_model.__dict__.copy()
    initialization_dict["tip_airfoil"] = create_airfoil(segment_model.tip_airfoil)

    del initialization_dict["root_airfoil"]
    del initialization_dict["spare_list"]
    del initialization_dict["trailing_edge_device"]
    initialization_dict.pop("turbulator", None)
    initialization_dict.pop("wing_segment_type", None)

    return initialization_dict


def _validate_tip_segments_have_no_control_surfaces(wing_model: WingModel) -> None:
    """gh-523: reject WingConfiguration payloads whose tip segments carry
    a ``trailing_edge_device`` or ``spare_list``.

    ``WingConfiguration.add_tip_segment`` is by design a cosmetic
    wing-end cap — it accepts only ``tip_type`` / ``tip_airfoil`` /
    ``length`` / ``sweep`` / ``number_interpolation_points``. Before
    this guard, any TED on a tip-marked segment was silently dropped
    during the schema → cad_designer conversion, so an aileron on a
    rounded wing tip vanished without trace and the wing came back
    with ``control_surface=None``. Failing loud at the request edge
    lets the user move the control surface to a separate aerodynamic
    segment.
    """
    for index, segment in enumerate(wing_model.segments):
        if segment.tip_type is None:
            continue
        has_ted = segment.trailing_edge_device is not None
        has_spares = segment.spare_list is not None and len(segment.spare_list) > 0
        if has_ted or has_spares:
            problem_parts = []
            if has_ted:
                problem_parts.append("trailing_edge_device")
            if has_spares:
                problem_parts.append("spare_list")
            raise ValueError(
                f"Wing segment[{index}] has tip_type={segment.tip_type!r} but also "
                f"carries {' and '.join(problem_parts)}. WingConfiguration tip "
                "segments cannot hold control surfaces or spares (they are "
                "cosmetic wing-end caps). Move the control surface into a "
                "non-tip segment, or remove the tip_type from this segment."
            )


def create_wing_configuration(wing_model: WingModel) -> WingConfiguration:
    """Create a WingConfiguration from a Wing model object"""
    _validate_tip_segments_have_no_control_surfaces(wing_model)
    # creating root segment
    wing_config: WingConfiguration = WingConfiguration(**create_root_segment(wing_model))

    # creating middle segment
    middle_segments = (segment for segment in wing_model.segments[1:] if segment.tip_type is None)
    for segment in middle_segments:
        wing_config.add_segment(**create_segment(segment))

    # creating tip segment
    tip_segments = (segment for segment in wing_model.segments[1:] if segment.tip_type is not None)
    for segment in tip_segments:
        wing_config.add_tip_segment(**create_tip_segment(segment))

    return wing_config


def create_root_segment(wing_model: WingModel) -> dict:
    root_segment: SegmentModel = wing_model.segments[0]
    initialization_dict = root_segment.__dict__.copy()

    initialization_dict["nose_pnt"] = (
        wing_model.nose_pnt[0],
        wing_model.nose_pnt[1],
        wing_model.nose_pnt[2],
    )
    initialization_dict["symmetric"] = getattr(wing_model, "symmetric", True)
    initialization_dict["sweep_is_angle"] = False
    initialization_dict["root_airfoil"] = create_airfoil(root_segment.root_airfoil)
    initialization_dict["tip_airfoil"] = create_airfoil(root_segment.tip_airfoil)
    initialization_dict["spare_list"] = (
        [create_spare(spare) for spare in root_segment.spare_list if spare is not None]
        if root_segment.spare_list is not None
        else None
    )
    initialization_dict["trailing_edge_device"] = (
        create_trailing_edge_device(root_segment.trailing_edge_device)
        if root_segment.trailing_edge_device is not None
        else None
    )
    initialization_dict["turbulator"] = create_turbulator(getattr(root_segment, "turbulator", None))

    del initialization_dict["tip_type"]
    initialization_dict.pop("wing_segment_type", None)

    return initialization_dict
