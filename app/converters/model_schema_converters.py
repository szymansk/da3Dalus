import logging
import math
import os
from typing import Any, List, Optional

import aerosandbox as asb
import numpy as np
from aerosandbox import FuselageXSec
from cadquery import Vector

from app import schemas
from app.converters.superellipse_asb import superellipse_to_asb_xsec
from app.converters.spare_origin_preservation import (
    scale_db_origin_to_config,
    should_preserve_normal_spare,
)
from app.models import AeroplaneModel, WingModel
from app.models.aeroplanemodel import FuselageModel
from app.schemas import AeroplaneSchema
from app.schemas.aeroplaneschema import SurfaceType
from app.schemas.Servo import Servo as ServoSchema
from app.services.surface_type_service import assert_one_main_wing
from cad_designer.airplane.aircraft_topology.airplane.AirplaneConfiguration import (
    AirplaneConfiguration,
)
from cad_designer.airplane.aircraft_topology.components.Servo import Servo as WingServo
from cad_designer.airplane.aircraft_topology.fuselage.FuselageConfiguration import (
    FuselageConfiguration,
)
from cad_designer.airplane.aircraft_topology.wing import (
    Spare,
    TrailingEdgeDevice,
    WingConfiguration,
)
from cad_designer.airplane.aircraft_topology.wing.Turbulator import Turbulator

logger = logging.getLogger(__name__)


def aeroplane_model_to_aeroplane_schema_async(plane: AeroplaneModel) -> AeroplaneSchema:
    from app.services import airfoil_service

    with airfoil_service.reader_session() as db:
        airfoil_service.require_airfoils(db, plane)
    plane_dict = plane.__dict__.copy()
    plane_dict["wings"] = {w.name: w for w in plane.wings}
    plane_dict["fuselages"] = {f.name: f for f in plane.fuselages}
    plane_schema: AeroplaneSchema = AeroplaneSchema.model_validate(plane_dict)
    return plane_schema


def _dedupe_consecutive_points(coordinates, tol: float = 1e-10):
    """Drop consecutive duplicate coordinate points from an airfoil.

    AeroSandbox's ``Airfoil.repanel()`` (called by the VLM during
    ``subdivide_sections`` → ``blend_with_another_airfoil``) builds a
    ``CubicSpline`` parameterised along each surface. A repeated point makes
    that parameter non-strictly-increasing and raises
    ``ValueError("`x` must be strictly increasing sequence.")`` — surfaced as
    "It looks like your Airfoil has a duplicate point.".

    Some UIUC library ``.dat`` files and every OpenVSP-imported airfoil carry a
    duplicated leading-edge ``(0, 0)`` point (upper-surface end and
    lower-surface start coincide), so every airfoil entering the solvers is
    sanitised here.
    """
    if coordinates is None or len(coordinates) < 2:
        return coordinates
    keep = np.ones(len(coordinates), dtype=bool)
    keep[1:] = np.any(np.abs(np.diff(coordinates, axis=0)) > tol, axis=1)
    return coordinates[keep]


def _sanitize_airfoil(airfoil: asb.Airfoil) -> asb.Airfoil:
    """Return an airfoil free of consecutive duplicate points (solver-safe)."""
    coords = getattr(airfoil, "coordinates", None)
    if coords is None:
        return airfoil
    deduped = _dedupe_consecutive_points(coords)
    if len(deduped) == len(coords):
        return airfoil
    logger.warning(
        "Airfoil %r had %d duplicate coordinate point(s); removed for solver stability.",
        airfoil.name,
        len(coords) - len(deduped),
    )
    return asb.Airfoil(name=airfoil.name, coordinates=deduped)


def _build_asb_airfoil(airfoil_ref) -> asb.Airfoil:
    """The AeroSandbox airfoil of a reference, read from the airfoil table.

    Raises:
        NotFoundError: If the reference resolves to no file. Nothing is substituted, not even
            AeroSandbox's own airfoil library (ADR 0020).
    """
    from app.core.exceptions import NotFoundError
    from app.services.create_wing_configuration import _resolve_airfoil_reference

    airfoil_ref_str = str(airfoil_ref)
    resolved = _resolve_airfoil_reference(airfoil_ref_str)
    if not os.path.isfile(resolved):
        raise NotFoundError(
            message=f"Airfoil '{airfoil_ref_str}' is not in the airfoil table.",
            entity="Airfoil",
            resource_id=airfoil_ref_str,
        )
    return _sanitize_airfoil(
        asb.Airfoil(
            name=os.path.splitext(os.path.basename(resolved))[0],
            coordinates=resolved,
        )
    )


def _normalize_airfoil_reference_for_schema(airfoil_ref: asb.Airfoil | str) -> str:
    """Return a stable airfoil reference string for API/database schemas.

    Converts absolute paths, bare names ("ag10"), and names with extension
    ("ag10.dat") into portable relative paths like "./components/airfoils/ag10.dat"
    so that worker subprocesses with a different CWD can resolve them.
    """
    raw_reference = str(getattr(airfoil_ref, "name", airfoil_ref) or "")
    if not raw_reference:
        return raw_reference

    # Already a portable relative path -- keep as-is.
    normalized = raw_reference.replace("\\", "/")
    if normalized.startswith("./components/airfoils/"):
        return raw_reference

    # Convert absolute paths inside ".../components/airfoils/..." back to a portable relative path.
    parts = [part for part in normalized.split("/") if part]
    for index in range(len(parts) - 1):
        if parts[index].lower() == "components" and parts[index + 1].lower() == "airfoils":
            relative = "/".join(parts[index:])
            return f"./{relative}"

    # Bare name or name.dat -- try to resolve via case-insensitive lookup.
    from app.services import airfoil_service

    with airfoil_service.reader_session() as db:
        stored_name = airfoil_service.stored_airfoil_name(db, raw_reference)
    if stored_name:
        return f"./components/airfoils/{stored_name}.dat"

    return raw_reference


def _wing_configuration_sections(wing_config: WingConfiguration):
    """
    Return wing cross-section descriptors in section order (root first, then each segment tip).
    """
    if not wing_config.segments:
        return []

    sections = [
        (wing_config.segments[0].root_airfoil, wing_config.segments[0].trailing_edge_device)
    ]
    for segment in wing_config.segments:
        sections.append((segment.tip_airfoil, segment.trailing_edge_device))
    return sections


def _normalize_wing_config_ted_for_asb(wing_config: WingConfiguration):
    """
    Temporarily enforce rel_chord_tip == rel_chord_root for ASB conversion.

    WingConfiguration.asb_wing() requires this, but rel_chord_tip is still preserved in schema details.
    """
    original_tip_values = []
    for segment in wing_config.segments or []:
        ted = segment.trailing_edge_device
        if ted is None:
            continue
        original_tip_values.append((ted, ted.rel_chord_tip))
        if ted.rel_chord_root is not None:
            ted.rel_chord_tip = ted.rel_chord_root
    return original_tip_values


def _restore_wing_config_ted_after_asb(original_tip_values) -> None:
    for ted, original_tip in original_tip_values:
        ted.rel_chord_tip = original_tip


def _to_payload(value: Any) -> Any:
    if value is None:
        return None
    if hasattr(value, "model_dump"):
        return value.model_dump()
    if isinstance(value, dict):
        return value
    if hasattr(value, "__dict__"):
        return {k: v for k, v in value.__dict__.items() if not k.startswith("_")}
    return value


def _servo_to_schema(servo_value: Any) -> Optional[ServoSchema | int]:
    if servo_value is None:
        return None
    if isinstance(servo_value, int):
        return servo_value

    payload = _to_payload(servo_value)
    if isinstance(payload, dict):
        try:
            return ServoSchema(**payload)
        except Exception:
            return None
    return None


def _servo_to_wing_servo(servo_value: Any) -> Optional[WingServo | int]:
    if servo_value is None:
        return None
    if isinstance(servo_value, int):
        return servo_value

    payload = _to_payload(servo_value)
    if isinstance(payload, dict):
        try:
            return WingServo(**payload)
        except Exception:
            return None
    return None


def _spare_to_schema(spare: Spare) -> schemas.SpareDetailSchema:
    vector = (
        spare.spare_vector.toTuple() if getattr(spare, "spare_vector", None) is not None else None
    )
    origin = (
        spare.spare_origin.toTuple() if getattr(spare, "spare_origin", None) is not None else None
    )
    return schemas.SpareDetailSchema(
        spare_support_dimension_width=float(spare.spare_support_dimension_width),
        spare_support_dimension_height=float(spare.spare_support_dimension_height),
        spare_position_factor=None
        if spare.spare_position_factor is None
        else float(spare.spare_position_factor),
        spare_length=None if spare.spare_length is None else float(spare.spare_length),
        spare_start=0.0 if spare.spare_start is None else float(spare.spare_start),
        spare_mode=spare.spare_mode,
        spare_vector=[float(value) for value in vector] if vector is not None else None,
        spare_origin=[float(value) for value in origin] if origin is not None else None,
    )


def _spare_schema_to_spare(spare_schema: schemas.SpareDetailSchema) -> Spare:
    return Spare(
        spare_support_dimension_width=float(spare_schema.spare_support_dimension_width),
        spare_support_dimension_height=float(spare_schema.spare_support_dimension_height),
        spare_position_factor=spare_schema.spare_position_factor,
        spare_length=spare_schema.spare_length,
        spare_start=spare_schema.spare_start,
        spare_vector=tuple(spare_schema.spare_vector)
        if spare_schema.spare_vector is not None
        else None,
        spare_origin=tuple(spare_schema.spare_origin)
        if spare_schema.spare_origin is not None
        else None,
        spare_mode=spare_schema.spare_mode or "standard",
    )


def _trailing_edge_device_to_schema(
    ted: TrailingEdgeDevice,
) -> schemas.TrailingEdgeDeviceDetailSchema:
    return schemas.TrailingEdgeDeviceDetailSchema(
        name=ted.name,
        rel_chord_root=ted.rel_chord_root,
        rel_chord_tip=ted.rel_chord_tip,
        hinge_spacing=ted.hinge_spacing,
        side_spacing_root=ted.side_spacing_root,
        side_spacing_tip=ted.side_spacing_tip,
        servo=_servo_to_schema(getattr(ted, "_servo", None)),
        servo_placement=ted.servo_placement,
        rel_chord_servo_position=ted.rel_chord_servo_position,
        rel_length_servo_position=ted.rel_length_servo_position,
        positive_deflection_deg=ted.positive_deflection_deg,
        negative_deflection_deg=ted.negative_deflection_deg,
        deflection_deg=getattr(ted, "deflection_deg", None),
        trailing_edge_offset_factor=ted.trailing_edge_offset_factor,
        hinge_type=ted.hinge_type,
        symmetric=ted.symmetric,
    )


def _trailing_edge_device_schema_to_wing_ted(
    ted_schema: schemas.TrailingEdgeDeviceDetailSchema,
) -> TrailingEdgeDevice:
    ted = TrailingEdgeDevice(
        name=ted_schema.name or "control_surface",
        rel_chord_root=ted_schema.rel_chord_root,
        rel_chord_tip=ted_schema.rel_chord_tip,
        hinge_spacing=ted_schema.hinge_spacing,
        side_spacing_root=ted_schema.side_spacing_root,
        side_spacing_tip=ted_schema.side_spacing_tip,
        servo=_servo_to_wing_servo(ted_schema.servo),
        servo_placement=ted_schema.servo_placement,
        rel_chord_servo_position=ted_schema.rel_chord_servo_position,
        rel_length_servo_position=ted_schema.rel_length_servo_position,
        positive_deflection_deg=25.0
        if ted_schema.positive_deflection_deg is None
        else ted_schema.positive_deflection_deg,
        negative_deflection_deg=25.0
        if ted_schema.negative_deflection_deg is None
        else ted_schema.negative_deflection_deg,
        trailing_edge_offset_factor=(
            1.0
            if ted_schema.trailing_edge_offset_factor is None
            else ted_schema.trailing_edge_offset_factor
        ),
        hinge_type="top" if ted_schema.hinge_type is None else ted_schema.hinge_type,
        symmetric=True if ted_schema.symmetric is None else ted_schema.symmetric,
    )
    # CAD type has no dedicated field yet; keep value on instance for roundtrip/export use.
    ted.deflection_deg = (
        0.0 if ted_schema.deflection_deg is None else float(ted_schema.deflection_deg)
    )
    return ted


def _turbulator_to_schema(
    turbulator: Turbulator,
) -> schemas.TurbulatorDetailSchema:
    """Convert a topology Turbulator to its ``TurbulatorDetailSchema`` representation.

    Positions (position_root/tip) are dimensionless x/c ratios — no unit conversion.
    height_mm stays in mm.
    """
    return schemas.TurbulatorDetailSchema(
        form=turbulator.form,
        height_mm=turbulator.height_mm,
        position_root=turbulator.position_root,
        position_tip=turbulator.position_tip,
        enabled=turbulator.enabled,
    )


def _turbulator_schema_to_wing_turbulator(
    turbulator_schema: schemas.TurbulatorDetailSchema,
) -> Turbulator:
    """Convert a ``TurbulatorDetailSchema`` to a topology ``Turbulator`` instance."""
    return Turbulator(
        form=turbulator_schema.form,
        height_mm=turbulator_schema.height_mm,
        position_root=turbulator_schema.position_root,
        position_tip=turbulator_schema.position_tip,  # None → defaults to position_root in __init__
        enabled=turbulator_schema.enabled,
    )


def _control_surface_from_ted(
    ted: schemas.TrailingEdgeDeviceDetailSchema,
    fallback: Optional[schemas.ControlSurfaceSchema] = None,
) -> schemas.ControlSurfaceSchema:
    display_name = ted.name or (fallback.name if fallback else "Control Surface")
    role = ted.role.value if hasattr(ted, "role") and ted.role else "other"
    name = f"[{role}]{display_name}"

    if ted.rel_chord_root is not None:
        # a hinge ahead of the leading edge (format version 6, gh-1544) deflects the whole chord:
        # the aerodynamic projection's hinge point is 0 there, the device keeps the axis
        hinge_point = max(ted.rel_chord_root, 0.0)
    elif fallback:
        hinge_point = fallback.hinge_point
    else:
        hinge_point = 0.8

    if ted.symmetric is not None:
        symmetric = ted.symmetric
    elif fallback:
        symmetric = fallback.symmetric
    else:
        symmetric = True

    if ted.deflection_deg is not None:
        deflection = float(ted.deflection_deg)
    elif fallback:
        deflection = fallback.deflection
    else:
        deflection = 0.0

    return schemas.ControlSurfaceSchema(
        name=name,
        hinge_point=hinge_point,
        symmetric=symmetric,
        deflection=deflection,
    )


def _control_surface_for_xsec(
    x_sec: schemas.WingXSecSchema,
) -> Optional[schemas.ControlSurfaceSchema]:
    if x_sec.trailing_edge_device is not None:
        return _control_surface_from_ted(x_sec.trailing_edge_device, fallback=x_sec.control_surface)
    return x_sec.control_surface


def axes_for_xsec(
    x_sec: schemas.WingXSecSchema,
    wing_key: str,
    xsec_index: int,
) -> list:
    """gh-772: decompose an xsec's control surface into its AVL control axes.

    Dual-role surfaces (elevon/flaperon/ruddervator) yield TWO axes; single-axis
    surfaces yield one with their existing name/sign preserved. Shared by the ASB
    airplane builder and the AVL geometry builder so both agree on names/order.
    """
    from app.services.control_surface_mixing import (
        control_axes_for_surface,
        parse_role_tag,
    )

    cs = _control_surface_for_xsec(x_sec)
    if cs is None:
        return []
    ted = x_sec.trailing_edge_device
    if ted is not None and getattr(ted, "role", None) is not None:
        role = ted.role.value if hasattr(ted.role, "value") else ted.role
    else:
        role = parse_role_tag(cs.name)[0]
    gp = float(getattr(ted, "mix_gain_primary", 1.0) or 1.0) if ted is not None else 1.0
    gs = float(getattr(ted, "mix_gain_secondary", 1.0) or 1.0) if ted is not None else 1.0
    return control_axes_for_surface(
        role=role,
        tagged_name=cs.name,
        symmetric=cs.symmetric,
        hinge_point=cs.hinge_point,
        deflection=cs.deflection,
        mix_gain_primary=gp,
        mix_gain_secondary=gs,
        wing_key=wing_key,
        xsec_index=xsec_index,
    )


def _asb_wing_xsecs_from_schema(
    wing: schemas.AsbWingSchema, wing_key: str = "w"
) -> List[asb.WingXSec]:
    xsecs: List[asb.WingXSec] = []
    for xsec_index, x_sec in enumerate(wing.x_secs):
        axes = axes_for_xsec(x_sec, wing_key, xsec_index)
        xsecs.append(
            asb.WingXSec(
                xyz_le=x_sec.xyz_le,
                chord=x_sec.chord,
                twist=x_sec.twist,
                airfoil=_build_asb_airfoil(x_sec.airfoil),
                control_surfaces=[
                    asb.ControlSurface(
                        name=axis.name,
                        symmetric=axis.symmetric,
                        deflection=axis.deflection,
                        hinge_point=axis.hinge_point,
                        trailing_edge=True,
                    )
                    for axis in axes
                ],
            )
        )
    return xsecs


def _scale_asb_wing_geometry_schema(
    wing: schemas.AsbWingSchema,
    scale: float,
) -> schemas.AsbWingSchema:
    if math.isclose(scale, 1.0):
        return wing

    scaled_x_secs: List[schemas.WingXSecSchema] = []
    for x_sec in wing.x_secs:
        scaled_x_secs.append(
            x_sec.model_copy(
                update={
                    "xyz_le": [float(value) * scale for value in x_sec.xyz_le],
                    "chord": float(x_sec.chord) * scale,
                }
            )
        )

    return wing.model_copy(update={"x_secs": scaled_x_secs})


def _asb_fuselage_xsecs_from_schema(
    fuselage: schemas.FuselageSchema, *, mirror_y: bool = False
) -> List[FuselageXSec]:
    # Axis convention (gh-706): schema.a = Y half-axis -> ASB width,
    # schema.b = Z half-axis -> ASB height; swapping them rotates every
    # non-circular fuselage by 90° around the spine. ASB takes the full
    # width/height, so the seam doubles both (gh-1146).
    #
    # ``mirror_y`` (gh-715): when True, flip every xsec's y centre
    # so the caller can build the mirrored half of a symmetric
    # fuselage (paired sub-fuselages like landing-gear struts).
    return [
        superellipse_to_asb_xsec(
            xyz=[
                float(x_sec.xyz[0]),
                -float(x_sec.xyz[1]) if mirror_y else float(x_sec.xyz[1]),
                float(x_sec.xyz[2]),
            ],
            a=x_sec.a,
            b=x_sec.b,
            n=x_sec.n,
            n_lower=x_sec.n_lower,
        )
        for x_sec in fuselage.x_secs
    ]


def _asb_fuselage_is_degenerate(fuselage, *, eps: float = 1e-9) -> bool:
    """True when an ASB fuselage has zero/non-finite length or volume (gh-790).

    AeroBuildup derives the fineness ratio as ``sqrt(length**3 / volume * …)``
    and a skin-friction term as ``log10(Re)`` (Re ∝ length). A degenerate
    imported fuselage (all xsecs at one station → length 0, or all-zero radii
    → volume 0) drives those to inf/NaN and poisons the *entire* aero solve
    with NaN. Such a body has no meaningful aerodynamic contribution, so the
    caller drops it from the ASB model.
    """
    try:
        length = float(fuselage.length())
        volume = float(fuselage.volume())
    except ValueError, ZeroDivisionError, FloatingPointError:
        return True
    if not (math.isfinite(length) and math.isfinite(volume)):
        return True
    return length <= eps or volume <= eps


def _build_asb_fuselages(
    fuselages: dict[str, schemas.FuselageSchema],
):
    """Build the ``asb.Airplane.fuselages`` list, expanding each
    ``symmetric=True`` fuselage into its mirrored pair (gh-715).

    Degenerate fuselages (zero length/volume) are dropped with a warning so
    they cannot make AeroBuildup return all-NaN (gh-790). The CAD pipeline
    builds fuselages on a separate path and is unaffected.
    """
    from aerosandbox import Fuselage

    result = []
    for name, fuselage in fuselages.items():
        if not fuselage.x_secs:
            continue
        primary = Fuselage(name=name, xsecs=_asb_fuselage_xsecs_from_schema(fuselage))
        if _asb_fuselage_is_degenerate(primary):
            logger.warning(
                "Skipping degenerate fuselage %r from the ASB aero model "
                "(zero length/volume would make AeroBuildup return NaN); gh-790.",
                name,
            )
            continue
        result.append(primary)
        if fuselage.symmetric:
            result.append(
                Fuselage(
                    name=f"{name} (mirror)",
                    xsecs=_asb_fuselage_xsecs_from_schema(fuselage, mirror_y=True),
                )
            )
    return result


def _fuselage_configs_with_mirrors(
    fuselages: dict[str, schemas.FuselageSchema],
) -> List[FuselageConfiguration]:
    """Build the CAD-side ``FuselageConfiguration`` list, expanding
    ``symmetric=True`` entries into a primary + mirrored pair
    (gh-715). Extracted so the symmetric-expansion logic can be
    unit-tested without dragging in the full
    ``aeroplane_schema_to_airplane_configuration_async`` pipeline
    (which needs cadquery and is fast-tier-excluded).
    """
    return [
        fuselage_schema_to_fuselage_config(f) for f in _fuselage_schemas_with_mirrors(fuselages)
    ]


def _fuselage_schemas_with_mirrors(
    fuselages: dict[str, schemas.FuselageSchema],
) -> List[schemas.FuselageSchema]:
    """Return every fuselage, each ``symmetric=True`` one followed by its mirrored half.

    A mirrored body sits on the mirrored half of its parent when the parent is mirrored too
    (gh-1355): a fairing on a symmetric nacelle pairs with the nacelle's mirror image.
    """
    mirrored_parents = {name for name, f in fuselages.items() if f.symmetric}
    expanded: List[schemas.FuselageSchema] = []
    for fuselage_schema in fuselages.values():
        expanded.append(fuselage_schema)
        if fuselage_schema.symmetric:
            expanded.append(_mirror_fuselage_schema_y(fuselage_schema, mirrored_parents))
    return expanded


def _mirror_contour_y(contour):
    """Mirror a closed contour about y = 0: negate y and reverse the order (gh-1349).

    Mirroring flips the orientation; reversing the points keeps the loop counter-clockwise.
    Every section is reversed alike, so point i still lofts to point i.
    """
    if contour is None:
        return None
    # 0.0 - y, not -y: a point on the centre line stays +0.0 instead of becoming -0.0
    return [(0.0 - float(y), float(z)) for y, z in reversed(contour)]


def _mirror_name(name: str) -> str:
    """The name of the mirrored half of a ``symmetric`` body (gh-715)."""
    return f"{name} (mirror)"


def _mirror_fuselage_schema_y(
    fuselage: schemas.FuselageSchema,
    mirrored_parents: set[str],
) -> schemas.FuselageSchema:
    """Return a copy of ``fuselage`` with every xsec mirrored about
    the XZ plane (y → -y). Used to build the mirror half of a
    ``symmetric=True`` fuselage for the CAD pipeline (gh-715).

    The copy keeps the role; its ``attached_to`` names the mirrored half of the parent when the
    parent is one of ``mirrored_parents``, else the parent itself (gh-1355).
    """
    parent = fuselage.attached_to
    if parent is not None and parent in mirrored_parents:
        parent = _mirror_name(parent)
    return schemas.FuselageSchema(
        name=_mirror_name(fuselage.name),
        symmetric=False,
        role=fuselage.role,
        attached_to=parent,
        x_secs=[
            schemas.FuselageXSecSuperEllipseSchema(
                xyz=[float(xs.xyz[0]), -float(xs.xyz[1]), float(xs.xyz[2])],
                a=xs.a,
                b=xs.b,
                n=xs.n,
                n_lower=xs.n_lower,
                contour=_mirror_contour_y(xs.contour),
            )
            for xs in fuselage.x_secs
        ],
    )


def fuselage_schema_to_fuselage_config(
    fuselage: schemas.FuselageSchema,
) -> FuselageConfiguration:
    fuselage_config = FuselageConfiguration(name=fuselage.name)
    fuselage_config.asb_fuselage = asb.Fuselage(
        name=fuselage.name,
        xsecs=_asb_fuselage_xsecs_from_schema(fuselage),
    )
    return fuselage_config


def fuselage_model_to_fuselage_config(
    fuselage: FuselageModel,
) -> FuselageConfiguration:
    fuselage_config = FuselageConfiguration(name=fuselage.name)
    # Same seam as ``_asb_fuselage_xsecs_from_schema`` (gh-706, gh-1146).
    fuselage_config.asb_fuselage = asb.Fuselage(
        name=fuselage.name,
        xsecs=[
            superellipse_to_asb_xsec(
                xyz=x_sec.xyz, a=x_sec.a, b=x_sec.b, n=x_sec.n, n_lower=x_sec.n_lower
            )
            for x_sec in (fuselage.x_secs or [])
        ],
    )
    return fuselage_config


def _hydrate_segment_from_xsec(
    segment, root_x_sec: schemas.WingXSecSchema, tip_x_sec: schemas.WingXSecSchema
) -> None:
    """Copy schema-level details (airfoils, TED, spares, metadata) onto a WingConfiguration segment."""
    segment.root_airfoil.airfoil = str(root_x_sec.airfoil)
    segment.tip_airfoil.airfoil = str(tip_x_sec.airfoil)

    # Prefer the explicitly persisted dihedral over the value
    # WingConfiguration.from_asb reconstructs from xyz_le geometry. The
    # stored value is exact and also recovers the terminal rib's rotation,
    # which leaves no trace in the geometry (gh-951). Legacy rows have
    # dihedral=None and keep the geometry-derived reconstruction.
    if root_x_sec.dihedral is not None:
        segment.root_airfoil.dihedral_as_rotation_in_degrees = float(root_x_sec.dihedral)
    if tip_x_sec.dihedral is not None:
        segment.tip_airfoil.dihedral_as_rotation_in_degrees = float(tip_x_sec.dihedral)

    if root_x_sec.x_sec_type is not None:
        segment.wing_segment_type = root_x_sec.x_sec_type
    if root_x_sec.tip_type is not None:
        segment.tip_type = root_x_sec.tip_type
    if root_x_sec.number_interpolation_points is not None:
        segment.number_interpolation_points = root_x_sec.number_interpolation_points

    ted_raw = _to_payload(root_x_sec.trailing_edge_device)
    ted_schema = schemas.TrailingEdgeDeviceDetailSchema.model_validate(ted_raw) if ted_raw else None
    segment.trailing_edge_device = (
        _trailing_edge_device_schema_to_wing_ted(ted_schema) if ted_schema is not None else None
    )

    turb_raw = _to_payload(root_x_sec.turbulator)
    turb_schema = schemas.TurbulatorDetailSchema.model_validate(turb_raw) if turb_raw else None
    segment.turbulator = (
        _turbulator_schema_to_wing_turbulator(turb_schema) if turb_schema is not None else None
    )

    if root_x_sec.spare_list is not None:
        segment.spare_list = [_spare_schema_to_spare(s) for s in root_x_sec.spare_list]


def _hydrate_wing_configuration_details(
    wing_config: WingConfiguration,
    wing_schema: schemas.AsbWingSchema,
    scale: float = 1.0,
) -> None:
    for segment_index, segment in enumerate(wing_config.segments or []):
        if segment_index >= len(wing_schema.x_secs) - 1:
            break
        _hydrate_segment_from_xsec(
            segment,
            wing_schema.x_secs[segment_index],
            wing_schema.x_secs[segment_index + 1],
        )

    _resolve_spare_vectors_and_origins(wing_config, scale=scale)


_BACKWARD_SPARE_MODES = frozenset({"standard_backward", "orthogonal_backward"})
# Chordwise spar station used when none is stored; the default of
# WingConfiguration.add_segment / _set_standard_spare_origin_vector.
_DEFAULT_SPARE_POSITION_FACTOR = 0.25


def _can_follow_previous_spare(
    wing_config: WingConfiguration, segment_index: int, spare_index: int
) -> bool:
    """Check if the spare can follow the previous segment's corresponding spare."""
    if segment_index == 0:
        return False
    previous_spares = wing_config.segments[segment_index - 1].spare_list or []
    if spare_index < 0 or spare_index >= len(previous_spares):
        return False
    prev: Spare = previous_spares[spare_index]
    return prev.spare_vector is not None and prev.spare_origin is not None


def _resolve_single_spare(
    wing_config: WingConfiguration, segment_index: int, spare_index: int, spare
) -> None:
    """Resolve vectors and origins for a single spare based on its mode."""
    mode = spare.spare_mode or "standard"

    if mode == "follow":
        if _can_follow_previous_spare(wing_config, segment_index, spare_index):
            wing_config._set_follow_spare_origin_vector(segment_index, spare, spare_index)
        else:
            wing_config._set_standard_spare_origin_vector(segment_index, spare)
        return

    if mode in _BACKWARD_SPARE_MODES:
        anchor_segment = _backward_spare_anchor_segment(wing_config, segment_index, spare_index)
        if anchor_segment is not None:
            _resolve_backward_spare_run(wing_config, anchor_segment, segment_index, spare_index)
            return
        # Nothing to continue (root segment, or the spar run is interrupted):
        # WingConfiguration.add_segment cannot build that case either, so the
        # spar is placed like a standard spar of its own segment.
        logger.warning(
            "Spar %d of segment %d has mode %r but no spar to continue; placed as 'standard'.",
            spare_index,
            segment_index,
            mode,
        )
        wing_config._set_standard_spare_origin_vector(segment_index, spare)
        return

    if mode in {"standard", "normal"}:
        wing_config._set_standard_spare_origin_vector(segment_index, spare)


def _backward_spare_anchor_segment(
    wing_config: WingConfiguration, segment_index: int, spare_index: int
) -> Optional[int]:
    """Segment of the spar a backward-mode spar continues, or ``None`` if there is none.

    Same rule as ``WingConfiguration.add_segment``: the nearest earlier spar of
    that index whose mode is not ``follow``. A segment without a spar of that
    index interrupts the run.
    """
    for candidate in reversed(range(segment_index)):
        candidate_spares = wing_config.segments[candidate].spare_list or []
        if spare_index >= len(candidate_spares):
            return None
        if candidate_spares[spare_index].spare_mode != "follow":
            return candidate
    return None


def _resolve_backward_spare_run(
    wing_config: WingConfiguration, anchor_segment: int, segment_index: int, spare_index: int
) -> None:
    """Re-aim the anchor spar at the tip of ``segment_index`` and let the run follow it (gh-1481).

    Mirrors the ``standard_backward`` / ``orthogonal_backward`` branch of
    ``WingConfiguration.add_segment``. Without it the rebuilt wing keeps the
    anchor's own single-segment direction and the spar leaves the wing further
    outboard.
    """
    anchor = wing_config.segments[anchor_segment].spare_list[spare_index]
    if anchor.spare_position_factor is None:
        anchor.spare_position_factor = _DEFAULT_SPARE_POSITION_FACTOR
    spare = wing_config.segments[segment_index].spare_list[spare_index]
    if (
        anchor.spare_mode == "normal"
        and anchor.spare_origin is not None
        and anchor.spare_vector is not None
    ):
        # gh-1491: a ``normal`` spar is placed explicitly (the solved spar of
        # the spar insert, gh-1053). The run follows it; it is not re-aimed.
        logger.warning(
            "Spar %d of segment %d has mode %r, but the spar it continues (segment %d) "
            "keeps its explicit placement; the run follows it without re-aiming.",
            spare_index,
            segment_index,
            spare.spare_mode,
            anchor_segment,
        )
    else:
        vector, origin, orthogonal_vector, orthogonal_origin = (
            wing_config._get_standard_spare_origin_and_vector(
                start_segment=anchor_segment,
                end_segment=segment_index,
                spare_position_factor=anchor.spare_position_factor,
            )
        )
        if spare.spare_mode == "orthogonal_backward":
            vector, origin = orthogonal_vector, orthogonal_origin
        anchor.spare_vector = vector
        anchor.spare_origin = origin

    for follower_segment in range(anchor_segment + 1, segment_index + 1):
        follower = wing_config.segments[follower_segment].spare_list[spare_index]
        if follower.spare_position_factor is None:
            follower.spare_position_factor = _DEFAULT_SPARE_POSITION_FACTOR
        wing_config._set_follow_spare_origin_vector(follower_segment, follower, spare_index)


def _preserve_normal_spare_geometry(spare, scale: float) -> None:
    """Honour a ``normal``-mode spare's solved origin/vector verbatim (gh-1053).

    The spar-insert solver writes an explicit, solved ``spare_origin`` (DB mm)
    and ``spare_vector`` (dimensionless) with ``spare_mode="normal"``. The DB
    origin is rescaled into the config's geometry ``scale`` (mm→m at scale=1.0,
    verbatim mm at scale=1000.0); the vector is normalised but never scaled.
    """
    origin_mm = spare.spare_origin.toTuple()
    spare.spare_origin = Vector(scale_db_origin_to_config(origin_mm, scale))
    spare.spare_vector = spare.spare_vector.normalized()


def _resolve_spare_vectors_and_origins(wing_config: WingConfiguration, scale: float = 1.0) -> None:
    for segment_index, segment in enumerate(wing_config.segments or []):
        for spare_index, spare in enumerate(segment.spare_list or []):
            # gh-1053: a ``normal``-mode spare carrying an explicit solved
            # origin + vector (the spar-insert solver's output) is preserved
            # verbatim — clearing + recomputing it would collapse the solved
            # front/rear couple onto the forced 0.25c default. The unit-leak
            # guard below still applies to every other spare.
            if should_preserve_normal_spare(
                spare.spare_mode,
                None if spare.spare_origin is None else spare.spare_origin.toTuple(),
                None if spare.spare_vector is None else spare.spare_vector.toTuple(),
            ):
                _preserve_normal_spare_geometry(spare, scale)
                continue

            # Always recompute from the current geometry so the result
            # matches whatever scale the WingConfiguration was built with.
            # Clear both vector and origin: a DB-cached origin (meters)
            # leaks into a mm-scale config producing 1000x-offset spars
            # (gh-352), and a stale vector causes origin drift on repeated
            # conversions (gh-362).
            spare.spare_vector = None
            spare.spare_origin = None
            _resolve_single_spare(wing_config, segment_index, spare_index, spare)


def main_asb_wing(asb_airplane) -> object | None:
    """Return the main wing of an ASB airplane built by this module (gh-1187).

    The main wing is the one the schema marks ``surface_type == main_wing``
    (``aeroplane_schema_to_asb_airplane_async`` records its name on the airplane). It is
    never ``wings[0]`` (AeroSandbox's default, the cause of the tail-first F1 defect gh-788)
    and never the largest wing (BR-AA5 before gh-1187): one producer of "which wing is main".

    Returns:
        The main ``asb.Wing``, or ``None`` for an airplane without wings.

    Raises:
        ValueError: The airplane has wings but did not come from the schema converter.
    """
    wings = list(asb_airplane.wings or [])
    if not wings:
        return None
    name = getattr(asb_airplane, "main_wing_name", None)
    main = next((w for w in wings if w.name == name), None)
    if main is None:
        raise ValueError(
            "The ASB airplane carries no main wing; build it with "
            "aeroplane_schema_to_asb_airplane_async so surface_type decides."
        )
    return main


def aeroplane_schema_to_asb_airplane_async(plane_schema: AeroplaneSchema) -> "asb.Airplane":
    """
    Convert an AeroplaneSchema to an Aerosandbox Airplane object.

    s_ref, b_ref and c_ref are derived from the wing marked
    ``surface_type == main_wing`` so that the reference geometry is independent of
    import order and of wing size.  AeroSandbox defaults to wings[0] which is wrong
    for tail-first imports (gh-788).

    Raises:
        ValidationDomainError: The aeroplane has wings but not exactly one main wing.

    Args:
        plane_schema (AeroplaneSchema): The schema to convert.

    Returns:
        asb.Airplane: The converted Aerosandbox Airplane object.
    """
    from aerosandbox import Airplane, Wing

    assert_one_main_wing(w.surface_type for w in (plane_schema.wings or {}).values())
    asb_wings = (
        [
            Wing(
                name=wing_name,
                symmetric=wing.symmetric,
                xsecs=list(_asb_wing_xsecs_from_schema(wing, wing_key=wing_name))
                if wing.x_secs
                else None,
            )
            for wing_name, wing in plane_schema.wings.items()
        ]
        if plane_schema.wings
        else None
    )

    # gh-788 / gh-1187: the reference geometry comes from the wing marked main_wing,
    # independent of import order (e.g. OpenVSP tail-first exports) and of size.
    main_name = next(
        (
            name
            for name, wing in (plane_schema.wings or {}).items()
            if SurfaceType(wing.surface_type) == SurfaceType.MAIN_WING
        ),
        None,
    )
    ref_wing = next((w for w in (asb_wings or []) if w.name == main_name), None)
    ref_kwargs: dict = {}
    if ref_wing is not None:
        ref_kwargs["s_ref"] = float(ref_wing.area())
        ref_kwargs["b_ref"] = float(ref_wing.span())
        ref_kwargs["c_ref"] = float(ref_wing.mean_aerodynamic_chord())

    asb_airplane: Airplane = Airplane(
        name=plane_schema.name,
        wings=asb_wings,
        fuselages=_build_asb_fuselages(plane_schema.fuselages) if plane_schema.fuselages else None,
        xyz_ref=plane_schema.xyz_ref,
        **ref_kwargs,
    )
    asb_airplane.main_wing_name = main_name

    return asb_airplane


def aeroplane_schema_to_airplane_configuration_async(
    plane_schema: AeroplaneSchema,
) -> AirplaneConfiguration:
    if plane_schema.total_mass_kg is None:
        raise ValueError(
            "AeroplaneSchema.total_mass_kg must be set to build AirplaneConfiguration."
        )

    assert_one_main_wing(w.surface_type for w in (plane_schema.wings or {}).values())
    wing_configs: List[WingConfiguration] = []
    for wing_key, wing in (plane_schema.wings or {}).items():
        xsecs = _asb_wing_xsecs_from_schema(wing, wing_key=wing_key)
        wing_config = WingConfiguration.from_asb(xsecs=xsecs, symmetric=wing.symmetric)
        _hydrate_wing_configuration_details(wing_config, wing)
        wing_configs.append(wing_config)

    fuselage_configs: Optional[List[FuselageConfiguration]] = None
    if plane_schema.fuselages:
        # gh-715: ``_fuselage_configs_with_mirrors`` handles the
        # symmetric → primary + mirrored-half expansion so paired
        # sub-fuselages (struts, fairings) end up on both sides in
        # the CAD output. Extracted as a helper so the expansion
        # logic is unit-testable in the CI fast tier.
        fuselage_configs = _fuselage_configs_with_mirrors(plane_schema.fuselages)

    return AirplaneConfiguration(
        name=plane_schema.name,
        total_mass_kg=plane_schema.total_mass_kg,
        wings=wing_configs,
        fuselages=fuselage_configs,
    )


def wing_model_to_asb_wing_schema(wing: WingModel) -> schemas.AsbWingSchema:
    """Convert a SQLAlchemy ``WingModel`` to its Pydantic
    ``AsbWingSchema`` representation.

    Split out from :func:`wing_model_to_wing_config` so that callers that
    need to cross a process boundary (e.g. the CAD ProcessPoolExecutor
    in ``app.services.cad_service``) can pickle the schema, which is
    picklable, instead of the final :class:`WingConfiguration`, which
    contains ``cq.Vector`` / OCCT ``gp_Vec`` objects that are not.

    The last x-section is a terminal boundary — segment-specific fields
    (TED, spars, x_sec_type, tip_type) are stripped if present in the
    DB to avoid validation errors from legacy data.
    """
    # Strip segment-specific fields from the last x-section to handle
    # legacy DB rows that have TED/spars on the terminal x-section.
    xsec_dicts = []
    for xs in wing.x_secs:
        xsec_dicts.append(
            schemas.WingXSecSchema.model_validate(
                xs,
                from_attributes=True,
            ).model_dump()
        )

    # Strip segment-specific fields from last x-section
    if xsec_dicts:
        last = xsec_dicts[-1]
        last["trailing_edge_device"] = None
        last["spare_list"] = None
        last["x_sec_type"] = None
        last["tip_type"] = None
        last["number_interpolation_points"] = None
        last["turbulator"] = None

    return schemas.AsbWingSchema.model_validate(
        {
            "name": wing.name,
            "surface_type": wing.surface_type,
            "symmetric": wing.symmetric,
            "x_secs": xsec_dicts,
        }
    )


def asb_wing_schema_to_wing_config(
    asb_wing: schemas.AsbWingSchema,
    scale: float = 1.0,
) -> WingConfiguration:
    """Convert a ``AsbWingSchema`` to a live ``WingConfiguration``.

    This is the second half of :func:`wing_model_to_wing_config` and is
    suitable for calling inside a worker process after the schema has
    been transported via pickle.
    """
    geometry_scaled_schema = _scale_asb_wing_geometry_schema(asb_wing, scale=scale)
    xsecs = _asb_wing_xsecs_from_schema(
        geometry_scaled_schema, wing_key=getattr(asb_wing, "name", "w") or "w"
    )
    wing_config = WingConfiguration.from_asb(xsecs, geometry_scaled_schema.symmetric)
    _hydrate_wing_configuration_details(wing_config, asb_wing, scale=scale)
    return wing_config


def wing_model_to_wing_config(wing: WingModel, scale: float = 1.0) -> WingConfiguration:
    """Convert a SQLAlchemy ``WingModel`` to a live ``WingConfiguration``.

    Convenience wrapper around :func:`wing_model_to_asb_wing_schema` and
    :func:`asb_wing_schema_to_wing_config` for in-process callers. For
    cross-process transports prefer calling the two halves explicitly
    so the schema (not the config) crosses the process boundary.
    """
    asb_wing = wing_model_to_asb_wing_schema(wing)
    return asb_wing_schema_to_wing_config(asb_wing, scale=scale)


def _extract_control_surface_from_xsec(x_sec) -> Optional[schemas.ControlSurfaceSchema]:
    """Extract the first control surface from an ASB WingXSec, if any."""
    if not x_sec.control_surfaces:
        return None
    cs = x_sec.control_surfaces[0]
    return schemas.ControlSurfaceSchema(
        name=cs.name,
        hinge_point=float(cs.hinge_point),
        symmetric=bool(cs.symmetric),
        deflection=float(cs.deflection),
    )


def _resolve_airfoil_ref_for_index(index, section_data, x_sec):
    """Return the airfoil reference for the given xsec index."""
    if index < len(section_data):
        section_airfoil, _ = section_data[index]
        return section_airfoil.airfoil
    return x_sec.airfoil


def _build_segment_details(segment):
    """Extract TED, spare list, turbulator, and segment metadata from a WingConfiguration segment.

    Both TED and control_surface are derived solely from the segment's
    own trailing_edge_device. The caller overwrites the x_sec-derived
    control_surface with the values returned here. ASB produces N+1
    x_secs for N segments: x_sec[0] is the wing root, and x_sec[i]
    (i>=1) is the tip of segment i-1, so x_sec[i]'s control_surface
    belongs to segment i-1, not segment i. Passing that misaligned
    value through to WingModel.from_dict would recreate a phantom TED
    via _merge_ted_with_control_surface.
    """
    trailing_edge_device = None
    control_surface = None
    spare_list = None
    turbulator = None

    if segment.trailing_edge_device is not None:
        trailing_edge_device = _trailing_edge_device_to_schema(segment.trailing_edge_device)
        control_surface = _control_surface_from_ted(trailing_edge_device)

    if segment.spare_list is not None:
        spare_list = [_spare_to_schema(spare) for spare in segment.spare_list]

    if getattr(segment, "turbulator", None) is not None:
        turbulator = _turbulator_to_schema(segment.turbulator)

    return (
        trailing_edge_device,
        spare_list,
        control_surface,
        segment.wing_segment_type,
        segment.tip_type,
        segment.number_interpolation_points,
        turbulator,
    )


def _station_dihedral(wing_config: WingConfiguration, index: int) -> Optional[float]:
    """Return the dihedral (deg) of the airfoil at cross-section ``index``.

    An ASB wing has N+1 cross-sections for N segments. Station ``i`` is the
    *root* airfoil of segment ``i`` for ``i < N`` and the *tip* airfoil of
    the last segment for ``i == N`` (the terminal rib). The value is the
    airfoil's own local-x rotation, persisted so it round-trips even when it
    leaves no trace in the xyz_le geometry (gh-951).
    """
    segments = wing_config.segments or []
    if not segments:
        return None
    if index < len(segments):
        airfoil = segments[index].root_airfoil
    else:
        airfoil = segments[-1].tip_airfoil
    value = getattr(airfoil, "dihedral_as_rotation_in_degrees", None)
    return None if value is None else float(value)


def wing_config_to_asb_wing_schema(
    wing_config: WingConfiguration,
    wing_name: str,
    surface_type: SurfaceType | str,
    scale: float = 1.0,
) -> schemas.AsbWingSchema:
    """Convert a WingConfiguration to the v2 ASB wing schema.

    ``surface_type`` is the wing's role (gh-1187); a WingConfiguration does not carry it.
    """
    ted_original_tip_values = _normalize_wing_config_ted_for_asb(wing_config)
    try:
        asb_wing = wing_config.asb_wing(scale=scale)
    finally:
        _restore_wing_config_ted_after_asb(ted_original_tip_values)

    section_data = _wing_configuration_sections(wing_config)
    x_secs = []

    for index, x_sec in enumerate(asb_wing.xsecs):
        control_surface = _extract_control_surface_from_xsec(x_sec)
        section_airfoil_ref = _resolve_airfoil_ref_for_index(index, section_data, x_sec)

        trailing_edge_device = None
        spare_list = None
        x_sec_type = None
        tip_type = None
        number_interpolation_points = None
        turbulator = None

        segment = wing_config.segments[index] if index < len(wing_config.segments) else None
        if segment is not None:
            (
                trailing_edge_device,
                spare_list,
                control_surface,
                x_sec_type,
                tip_type,
                number_interpolation_points,
                turbulator,
            ) = _build_segment_details(segment)

        # Persist the rib's own local-x rotation (dihedral) explicitly so it
        # survives the round-trip even for the terminal rib, whose rotation
        # is not encoded in xyz_le (gh-951). Station i's airfoil is the root
        # of segment i for i < N, and the tip of the last segment for i == N.
        dihedral = _station_dihedral(wing_config, index)

        x_secs.append(
            schemas.WingXSecSchema(
                xyz_le=[float(value) for value in x_sec.xyz_le],
                chord=float(x_sec.chord),
                twist=float(x_sec.twist),
                dihedral=dihedral,
                airfoil=_normalize_airfoil_reference_for_schema(section_airfoil_ref),
                control_surface=control_surface,
                x_sec_type=x_sec_type,
                tip_type=tip_type,
                number_interpolation_points=number_interpolation_points,
                spare_list=spare_list,
                trailing_edge_device=trailing_edge_device,
                turbulator=turbulator,
            )
        )

    return schemas.AsbWingSchema(
        name=wing_name,
        surface_type=SurfaceType(surface_type),
        symmetric=bool(asb_wing.symmetric),
        x_secs=x_secs,
    )


def wing_config_to_wing_model(
    wing_config: WingConfiguration,
    wing_name: str,
    surface_type: SurfaceType | str,
    scale: float = 1.0,
    surface_type_inferred: bool = False,
) -> WingModel:
    """
    Convert a WingConfiguration to the persisted WingModel representation.

    Args:
        wing_config: Source wing configuration.
        wing_name: Name to assign to the resulting wing model.
        surface_type: The wing's role (gh-1187); a WingConfiguration does not carry it.
        scale: Scaling used when creating the internal ASB wing (e.g. 0.001 for mm->m).
        surface_type_inferred: Keep a role that is still only a migration proposal.
    """
    asb_wing_schema = wing_config_to_asb_wing_schema(
        wing_config=wing_config,
        wing_name=wing_name,
        surface_type=surface_type,
        scale=scale,
    )
    wing_model = WingModel.from_dict(name=wing_name, data=asb_wing_schema.model_dump())
    wing_model.surface_type_inferred = surface_type_inferred
    return wing_model
