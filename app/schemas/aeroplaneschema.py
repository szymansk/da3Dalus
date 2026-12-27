import math
from enum import Enum
from typing import Annotated, Literal, Optional, OrderedDict

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator, model_validator

from app.schemas.Servo import Servo
from app.schemas.fuselage_contour import ContourPoint, check_contour, contour_set_messages

# --- Shared field descriptions (S1192) ---
_DESC_TIP_HINGE_REL_CHORD = "Tip hinge position as relative chord (0.0-1.0)"
_DESC_HINGE_SPACING_MM = "Hinge spacing in millimeters"
_DESC_ROOT_SIDE_SPACING_MM = "Root side spacing in millimeters"
_DESC_TIP_SIDE_SPACING_MM = "Tip side spacing in millimeters"
_DESC_SERVO_PLACEMENT = "Servo placement relative to the wing shell"
_DESC_REL_CHORD_SERVO = "Relative chord position of servo placement"
_DESC_REL_LENGTH_SERVO = "Relative segment-length position of servo placement"
_DESC_POS_DEFLECTION_DEG = "Maximum positive deflection in degrees"
_DESC_NEG_DEFLECTION_DEG = "Maximum negative deflection in degrees"
_DESC_TE_OFFSET_FACTOR = "Trailing-edge offset factor for printable geometry"
_DESC_HINGE_TYPE = "Hinge type"

SparMode = Literal["normal", "follow", "standard", "standard_backward", "orthogonal_backward"]
HingeType = Literal["middle", "top", "top_simple", "round_inside", "round_outside"]
WingXSecType = Literal["root", "segment", "tip"]
TipType = Literal["flat", "round"]


class ControlSurfaceRole(str, Enum):
    """Standardized role for a trailing-edge control surface."""

    ELEVATOR = "elevator"
    AILERON = "aileron"
    RUDDER = "rudder"
    ELEVON = "elevon"
    FLAPERON = "flaperon"
    RUDDERVATOR = "ruddervator"
    STABILATOR = "stabilator"
    FLAP = "flap"
    OTHER = "other"


class SurfaceType(str, Enum):
    """The function of a lifting surface (gh-1187; follows the function, not the position).

    Not to be confused with ``ControlSurfaceRole`` (the role of a trailing-edge device).
    """

    MAIN_WING = "main_wing"
    HORIZONTAL_TAIL = "horizontal_tail"
    VERTICAL_TAIL = "vertical_tail"
    V_TAIL = "v_tail"
    CANARD = "canard"
    TANDEM_WING = "tandem_wing"
    WINGLET = "winglet"


class BodyRole(str, Enum):
    """What a fuselage body is (gh-1355, geometry format 7.6; spinner gh-1375, 7.7).

    Stated by the writer, never inferred from the body's name (ADR 0020). Not to be confused
    with ``SurfaceType`` (wings) or ``ControlSurfaceRole`` (trailing-edge devices).
    """

    FUSELAGE = "fuselage"
    CANOPY = "canopy"
    NACELLE = "nacelle"
    FAIRING = "fairing"
    POD = "pod"
    SPINNER = "spinner"
    OTHER = "other"


# gh-772: roles that combine a symmetric and an antisymmetric axis on ONE physical
# surface — they get a SECOND AVL CONTROL line (a secondary mix gain).
DUAL_ROLE_VALUES = {"elevon", "flaperon", "ruddervator"}
# Roles whose antisymmetric (roll/yaw) throw can be made differential. Aileron is
# single-axis but still supports differential; the dual roles carry it on their
# antisymmetric component.
DIFFERENTIAL_ROLE_VALUES = {"aileron", "elevon", "flaperon", "ruddervator"}


def _validate_mix_fields(role, mix_gain_secondary, differential_ratio) -> None:
    """Cross-validate gh-772 mix fields against the control-surface role.

    differential_ratio only makes sense where an antisymmetric axis exists;
    mix_gain_secondary only where a *second* (dual-role) axis exists. Raises
    ``ValueError`` so Pydantic surfaces a clean validation error.
    """
    role_value = role.value if hasattr(role, "value") else role
    if role_value is None:
        return  # cannot cross-validate without a role (e.g. partial patch)
    if (
        differential_ratio is not None
        and not math.isclose(differential_ratio, 1.0, rel_tol=1e-9, abs_tol=1e-9)
        and role_value not in DIFFERENTIAL_ROLE_VALUES
    ):
        raise ValueError(
            f"differential_ratio != 1.0 is only valid for roles with an "
            f"antisymmetric axis {sorted(DIFFERENTIAL_ROLE_VALUES)}, not '{role_value}'"
        )
    if (
        mix_gain_secondary is not None
        and not math.isclose(mix_gain_secondary, 1.0, rel_tol=1e-9, abs_tol=1e-9)
        and role_value not in DUAL_ROLE_VALUES
    ):
        raise ValueError(
            f"mix_gain_secondary != 1.0 is only valid for dual-role surfaces "
            f"{sorted(DUAL_ROLE_VALUES)}, not '{role_value}'"
        )


class AeroplaneSchema(BaseModel):
    name: str = Field(..., description="Aeroplane name", examples=["Vanilla"])
    total_mass_kg: Optional[float] = Field(
        None, description="Total mass of the aeroplane in kg", examples=[3.0]
    )
    wings: Optional[OrderedDict[str, "AsbWingSchema"]] = Field(
        None, description="Aeroplane wings dictionary"
    )
    fuselages: Optional[OrderedDict[str, "FuselageSchema"]] = Field(
        None,
        description="Aeroplane fuselages dictionary",
    )
    xyz_ref: Optional[list[float]] = Field(
        [0, 0, 0],
        description="Reference point (e.g. CG) of the aeroplane in the local coordinate system",
        examples=[[0, 0, 0], [0.01, 0.5, 0], [0.08, 1, 0.1]],
    )

    model_config = ConfigDict(from_attributes=True)


class ControlSurfaceSchema(BaseModel):
    name: str = Field(
        ...,
        description="Control surface name",
        examples=["Aileron", "Elevator", "Rudder", "Flap", "Elevon"],
    )
    hinge_point: float = Field(
        0.8,
        description="Hinge point location of the control surface as a factor of the chord length",
        examples=[0.8, 0.7, 0.5],
    )
    symmetric: bool = Field(
        True,
        description=(
            "Whether the control surface moves symmetric (e.g flaps, elevator) or anti-symmetric "
            "(e.g. aileron, elevon, v-tail) to the left and right wing"
        ),
    )
    deflection: float = Field(
        0.0,
        description="Deflection angle of the control surface in degrees",
        examples=[5, 2, 0],
    )

    model_config = ConfigDict(from_attributes=True)


class ControlSurfacePatchSchema(BaseModel):
    name: Optional[str] = Field(None, description="Control surface name")
    hinge_point: Optional[float] = Field(
        None,
        description="Hinge point location as relative chord factor",
    )
    symmetric: Optional[bool] = Field(
        None,
        description="Whether the control surface is symmetric between left/right wings",
    )
    deflection: Optional[float] = Field(
        None,
        description="Current control-surface deflection in degrees",
    )

    @model_validator(mode="after")
    def validate_non_empty_patch(self):
        if all(
            value is None
            for value in [self.name, self.hinge_point, self.symmetric, self.deflection]
        ):
            raise ValueError("ControlSurfacePatchSchema requires at least one field.")
        return self

    model_config = ConfigDict(extra="forbid")


class ControlSurfaceCadDetailsSchema(BaseModel):
    rel_chord_tip: Optional[float] = Field(None, description=_DESC_TIP_HINGE_REL_CHORD)
    hinge_spacing: Optional[float] = Field(None, description=_DESC_HINGE_SPACING_MM)
    side_spacing_root: Optional[float] = Field(None, description=_DESC_ROOT_SIDE_SPACING_MM)
    side_spacing_tip: Optional[float] = Field(None, description=_DESC_TIP_SIDE_SPACING_MM)
    servo_placement: Optional[Literal["top", "bottom"]] = Field(
        None,
        description=_DESC_SERVO_PLACEMENT,
    )
    rel_chord_servo_position: Optional[float] = Field(
        None,
        description=_DESC_REL_CHORD_SERVO,
    )
    rel_length_servo_position: Optional[float] = Field(
        None,
        description=_DESC_REL_LENGTH_SERVO,
    )
    positive_deflection_deg: Optional[float] = Field(None, description=_DESC_POS_DEFLECTION_DEG)
    negative_deflection_deg: Optional[float] = Field(None, description=_DESC_NEG_DEFLECTION_DEG)
    trailing_edge_offset_factor: Optional[float] = Field(
        None,
        description=_DESC_TE_OFFSET_FACTOR,
    )
    hinge_type: Optional[HingeType] = Field(None, description=_DESC_HINGE_TYPE)

    model_config = ConfigDict(from_attributes=True)


class ControlSurfaceCadDetailsPatchSchema(BaseModel):
    rel_chord_tip: Optional[float] = Field(None, description=_DESC_TIP_HINGE_REL_CHORD)
    hinge_spacing: Optional[float] = Field(None, description=_DESC_HINGE_SPACING_MM)
    side_spacing_root: Optional[float] = Field(None, description=_DESC_ROOT_SIDE_SPACING_MM)
    side_spacing_tip: Optional[float] = Field(None, description=_DESC_TIP_SIDE_SPACING_MM)
    servo_placement: Optional[Literal["top", "bottom"]] = Field(
        None,
        description=_DESC_SERVO_PLACEMENT,
    )
    rel_chord_servo_position: Optional[float] = Field(
        None,
        description=_DESC_REL_CHORD_SERVO,
    )
    rel_length_servo_position: Optional[float] = Field(
        None,
        description=_DESC_REL_LENGTH_SERVO,
    )
    positive_deflection_deg: Optional[float] = Field(None, description=_DESC_POS_DEFLECTION_DEG)
    negative_deflection_deg: Optional[float] = Field(None, description=_DESC_NEG_DEFLECTION_DEG)
    trailing_edge_offset_factor: Optional[float] = Field(
        None,
        description=_DESC_TE_OFFSET_FACTOR,
    )
    hinge_type: Optional[HingeType] = Field(None, description=_DESC_HINGE_TYPE)

    @model_validator(mode="after")
    def validate_non_empty_patch(self):
        if all(
            value is None
            for value in [
                self.rel_chord_tip,
                self.hinge_spacing,
                self.side_spacing_root,
                self.side_spacing_tip,
                self.servo_placement,
                self.rel_chord_servo_position,
                self.rel_length_servo_position,
                self.positive_deflection_deg,
                self.negative_deflection_deg,
                self.trailing_edge_offset_factor,
                self.hinge_type,
            ]
        ):
            raise ValueError("ControlSurfaceCadDetailsPatchSchema requires at least one field.")
        return self

    model_config = ConfigDict(extra="forbid")


class TurbulatorDetailSchema(BaseModel):
    """Turbulator strip detail for a wing cross-section (gh-934).

    Stored one-to-one with ``WingXSecDetailModel``, upper surface only.
    Positions are dimensionless x/c ratios (0–1) — no unit conversion needed.
    """

    form: Literal["zigzag", "dots", "thread"] = Field(
        default="zigzag",
        description="Build form of the turbulator strip.",
    )
    height_mm: float = Field(
        default=0.3,
        ge=0.0,
        description="Strip/thread height in millimetres (non-negative).",
    )
    position_root: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="Chordwise x/c position (0–1) at the segment root.",
    )
    position_tip: Optional[float] = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description="Chordwise x/c position (0–1) at the segment tip; defaults to position_root.",
    )
    enabled: bool = Field(
        default=True, description="Whether the turbulator is rendered in CAD output."
    )

    model_config = ConfigDict(from_attributes=True)


class _SparSectionBase(BaseModel):
    """Base of the spar cross-sections (geometry format version 3, gh-1428).

    Every dimension is in the unit of its context: metres in the API and the airplane document,
    millimetres in the database (gh-402). ``scaled`` converts between the two.
    """

    model_config = ConfigDict(extra="forbid")

    def scaled(self, factor: float):
        """The same section with every dimension multiplied by ``factor``."""
        return self.model_copy(
            update={
                name: getattr(self, name) * factor
                for name in type(self).model_fields
                if name != "shape"
            }
        )

    def unscaled(self, factor: float):
        """The same section with every dimension divided by ``factor``: the inverse of ``scaled``.

        Division, not multiplication by ``1 / factor``, so that ``unscaled(f).scaled(f)`` gives
        back the original values (gh-1540).
        """
        return self.model_copy(
            update={
                name: getattr(self, name) / factor
                for name in type(self).model_fields
                if name != "shape"
            }
        )


class RodSparSection(_SparSectionBase):
    shape: Literal["rod"]
    diameter: float = Field(..., gt=0.0, description="Diameter")


class TubeSparSection(_SparSectionBase):
    shape: Literal["tube"]
    outer_diameter: float = Field(..., gt=0.0, description="Outer diameter")
    wall_thickness: float = Field(
        ..., gt=0.0, description="Wall thickness; the inner diameter is outer - 2 * wall"
    )

    @model_validator(mode="after")
    def _wall_inside_radius(self):
        if self.wall_thickness >= self.outer_diameter / 2.0:
            raise ValueError("wall_thickness must be smaller than half the outer_diameter")
        return self


class RectangularSparSection(_SparSectionBase):
    shape: Literal["rectangular"]
    width: float = Field(..., gt=0.0, description="Extent across the chord")
    height: float = Field(..., gt=0.0, description="Extent in the airfoil thickness direction")


class CappedSparSection(_SparSectionBase):
    shape: Literal["capped"]
    width: float = Field(..., gt=0.0, description="Flange width across the chord")
    height: float = Field(..., gt=0.0, description="Outer height over both flanges")
    flange_thickness: float = Field(..., gt=0.0, description="Thickness of one flange")

    @model_validator(mode="after")
    def _flanges_leave_a_gap(self):
        if self.flange_thickness >= self.height / 2.0:
            raise ValueError("flange_thickness must be smaller than half the height")
        return self


SparSectionSchema = Annotated[
    RodSparSection | TubeSparSection | RectangularSparSection | CappedSparSection,
    Field(discriminator="shape"),
]


class SpareDetailSchema(BaseModel):
    spare_support_dimension_width: float = Field(..., description="Spar support width in meters")
    spare_support_dimension_height: float = Field(..., description="Spar support height in meters")
    spare_position_factor: Optional[float] = Field(
        None,
        description="Relative chord-wise position of the spar as a factor (0.0-1.0)",
    )
    spare_length: Optional[float] = Field(None, description="Spar length in meters")
    spare_start: float = Field(0.0, description="Spar start offset in meters")
    spare_mode: Optional[SparMode] = Field(
        "standard",
        description="Spar placement mode",
    )
    spare_vector: Optional[list[float]] = Field(None, description="Spar direction vector [x, y, z]")
    spare_origin: Optional[list[float]] = Field(None, description="Spar origin [x, y, z] in meters")
    section: Optional[SparSectionSchema] = Field(
        None,
        description=(
            "Cross-section of the spar itself (geometry format v3), tagged by shape, in meters. "
            "The smallest section the spar has within this segment. Independent of the pocket."
        ),
    )
    material: Optional[str] = Field(
        None,
        description="Name of the material component whose published bending strength applies",
    )

    model_config = ConfigDict(from_attributes=True)


class TrailingEdgeDeviceDetailSchema(BaseModel):
    name: Optional[str] = Field(None, description="Trailing-edge device name")
    role: ControlSurfaceRole = Field(
        ControlSurfaceRole.OTHER,
        description="Standardized control surface role for auto-trim detection",
    )
    label: Optional[str] = Field(None, description="Optional user-defined display name")
    rel_chord_root: Optional[float] = Field(
        None, description="Root hinge position as relative chord (0.0-1.0)"
    )
    rel_chord_tip: Optional[float] = Field(None, description=_DESC_TIP_HINGE_REL_CHORD)
    hinge_spacing: Optional[float] = Field(None, description=_DESC_HINGE_SPACING_MM)
    side_spacing_root: Optional[float] = Field(None, description=_DESC_ROOT_SIDE_SPACING_MM)
    side_spacing_tip: Optional[float] = Field(None, description=_DESC_TIP_SIDE_SPACING_MM)
    servo: Optional[Servo | int] = Field(None, description="Servo object or servo index")
    servo_placement: Literal["top", "bottom"] = Field(
        "top",
        description=_DESC_SERVO_PLACEMENT,
    )

    @field_validator("servo", mode="before")
    @classmethod
    def _coerce_servo_orm(cls, v):
        """Convert ORM servo model to dict so Pydantic can validate as Servo.

        When ``from_attributes=True`` processes a ``WingXSecTrailingEdgeDeviceModel``,
        the ``servo`` property returns a ``WingXSecTedServoModel`` ORM object.
        Pydantic cannot auto-convert it to ``Servo | int``, so we extract a dict.
        """
        if v is None or isinstance(v, (int, dict, Servo)):
            return v
        if hasattr(v, "__dict__"):
            return {k: val for k, val in v.__dict__.items() if not k.startswith("_")}
        return v

    @field_validator("servo_placement", mode="before")
    @classmethod
    def _default_servo_placement(cls, v):
        """DB column is nullable — coerce None to the default."""
        return v if v is not None else "top"

    rel_chord_servo_position: Optional[float] = Field(
        None,
        description=_DESC_REL_CHORD_SERVO,
    )
    rel_length_servo_position: Optional[float] = Field(
        None,
        description=_DESC_REL_LENGTH_SERVO,
    )
    positive_deflection_deg: Optional[float] = Field(None, description=_DESC_POS_DEFLECTION_DEG)
    negative_deflection_deg: Optional[float] = Field(None, description=_DESC_NEG_DEFLECTION_DEG)
    deflection_deg: Optional[float] = Field(
        0.0,
        description="Current trailing-edge device deflection in degrees",
    )
    trailing_edge_offset_factor: Optional[float] = Field(
        None,
        description=_DESC_TE_OFFSET_FACTOR,
    )
    hinge_type: Optional[HingeType] = Field(
        None,
        description=_DESC_HINGE_TYPE,
    )
    symmetric: Optional[bool] = Field(
        None,
        description="Whether deflection is symmetric between left/right wing",
    )
    mix_gain_primary: float = Field(
        1.0,
        gt=0.0,
        le=5.0,
        description=(
            "gh-772: AVL gain on the PRIMARY (symmetric: pitch/lift) control axis "
            "(deg deflection per unit control variable)."
        ),
    )
    mix_gain_secondary: float = Field(
        1.0,
        gt=0.0,
        le=5.0,
        description=(
            "gh-772: AVL gain on the SECONDARY (antisymmetric: roll/yaw) axis of a "
            "dual-role surface (elevon/flaperon/ruddervator)."
        ),
    )
    differential_ratio: float = Field(
        1.0,
        gt=0.3,
        le=3.0,
        description=(
            "gh-772: up/down throw ratio of the antisymmetric axis, applied as a "
            "post-trim kinematic for left/right display only. 1.0 = symmetric throw; "
            "does NOT alter the aero/trim solution."
        ),
    )

    @model_validator(mode="after")
    def _compute_name_from_role(self):
        if self.name is None and (self.label is not None or self.role != ControlSurfaceRole.OTHER):
            self.name = self.label if self.label else self.role.value
        return self

    @model_validator(mode="after")
    def _validate_mix_fields(self):
        _validate_mix_fields(self.role, self.mix_gain_secondary, self.differential_ratio)
        return self

    model_config = ConfigDict(from_attributes=True)


class TrailingEdgeDevicePatchSchema(BaseModel):
    name: Optional[str] = Field(None, description="Trailing-edge device name")
    role: Optional[ControlSurfaceRole] = Field(None, description="Control surface role")
    label: Optional[str] = Field(None, description="Optional display name")
    rel_chord_root: Optional[float] = Field(
        None, description="Root hinge position as relative chord (0.0-1.0)"
    )
    rel_chord_tip: Optional[float] = Field(None, description=_DESC_TIP_HINGE_REL_CHORD)
    hinge_spacing: Optional[float] = Field(None, description=_DESC_HINGE_SPACING_MM)
    side_spacing_root: Optional[float] = Field(None, description=_DESC_ROOT_SIDE_SPACING_MM)
    side_spacing_tip: Optional[float] = Field(None, description=_DESC_TIP_SIDE_SPACING_MM)
    servo_placement: Optional[Literal["top", "bottom"]] = Field(
        None,
        description=_DESC_SERVO_PLACEMENT,
    )
    rel_chord_servo_position: Optional[float] = Field(
        None,
        description=_DESC_REL_CHORD_SERVO,
    )
    rel_length_servo_position: Optional[float] = Field(
        None,
        description=_DESC_REL_LENGTH_SERVO,
    )
    positive_deflection_deg: Optional[float] = Field(None, description=_DESC_POS_DEFLECTION_DEG)
    negative_deflection_deg: Optional[float] = Field(None, description=_DESC_NEG_DEFLECTION_DEG)
    deflection_deg: Optional[float] = Field(
        None,
        description="Current trailing-edge device deflection in degrees",
    )
    trailing_edge_offset_factor: Optional[float] = Field(
        None,
        description=_DESC_TE_OFFSET_FACTOR,
    )
    hinge_type: Optional[HingeType] = Field(
        None,
        description=_DESC_HINGE_TYPE,
    )
    symmetric: Optional[bool] = Field(
        None,
        description="Whether deflection is symmetric between left/right wing",
    )
    mix_gain_primary: Optional[float] = Field(
        None, gt=0.0, le=5.0, description="gh-772: primary (symmetric) axis AVL gain"
    )
    mix_gain_secondary: Optional[float] = Field(
        None, gt=0.0, le=5.0, description="gh-772: secondary (antisymmetric) axis AVL gain"
    )
    differential_ratio: Optional[float] = Field(
        None,
        gt=0.3,
        le=3.0,
        description="gh-772: antisymmetric up/down throw ratio (reporting-only)",
    )

    @model_validator(mode="after")
    def validate_non_empty_patch(self):
        if all(
            value is None
            for value in [
                self.name,
                self.role,
                self.label,
                self.rel_chord_root,
                self.rel_chord_tip,
                self.hinge_spacing,
                self.side_spacing_root,
                self.side_spacing_tip,
                self.servo_placement,
                self.rel_chord_servo_position,
                self.rel_length_servo_position,
                self.positive_deflection_deg,
                self.negative_deflection_deg,
                self.deflection_deg,
                self.trailing_edge_offset_factor,
                self.hinge_type,
                self.symmetric,
                self.mix_gain_primary,
                self.mix_gain_secondary,
                self.differential_ratio,
            ]
        ):
            raise ValueError("TrailingEdgeDevicePatchSchema requires at least one field.")
        return self

    @model_validator(mode="after")
    def _validate_mix_fields(self):
        # Only cross-validate when a role is present on the patch.
        _validate_mix_fields(self.role, self.mix_gain_secondary, self.differential_ratio)
        return self

    model_config = ConfigDict(extra="forbid")


class TrailingEdgeServoSchema(BaseModel):
    servo: Servo | int = Field(..., description="Servo object data or servo index")

    model_config = ConfigDict(from_attributes=True)


class TrailingEdgeServoPatchSchema(BaseModel):
    servo: Servo | int = Field(..., description="Servo object data or servo index")

    model_config = ConfigDict(extra="forbid")


class ControlSurfaceServoDetailsSchema(TrailingEdgeServoSchema):
    model_config = ConfigDict(from_attributes=True)


class ControlSurfaceServoDetailsPatchSchema(TrailingEdgeServoPatchSchema):
    model_config = ConfigDict(extra="forbid")


class WingUnitsSchema(BaseModel):
    geometry_length: Literal["m"] = Field(
        "m", description="Unit of `xyz_le`, `chord` in x-sections"
    )
    detail_length: Literal["m"] = Field(
        "m", description="Unit of spar detail fields (origin, dimensions, length, start)"
    )
    angle: Literal["deg"] = Field("deg", description="Unit of angular fields")

    model_config = ConfigDict(from_attributes=True)


class WingXSecSchema(BaseModel):
    xyz_le: list[float] = Field(
        ...,
        description="Coordinates of the leading edge of the cross-section in the local coordinate system",
        examples=[[0, 0, 0], [0.01, 0.5, 0], [0.08, 1, 0.1]],
    )
    chord: float = Field(
        ...,
        description="Chord length of the cross-section in meters",
        examples=[0.2, 0.18, 0.16],
    )
    twist: float = Field(
        ...,
        description="Twist angle of the cross-section in degrees",
        examples=[5, 2, 0],
    )
    dihedral: Optional[float] = Field(
        None,
        description=(
            "Local-x rotation (dihedral) of this rib in degrees, persisted "
            "explicitly so the terminal rib's rotation survives the round-trip "
            "(it is not encoded in xyz_le). None for legacy rows, which fall "
            "back to the geometry-derived dihedral (gh-951)."
        ),
        examples=[0, 3, -3],
    )
    airfoil: str | HttpUrl = Field(
        ...,
        description="Airfoil of the cross-section: its name (an old path form is accepted and stored as the name) or a URL",
        examples=[
            "naca0015",
            "https://m-selig.ae.illinois.edu/ads/coord/naca0015.dat",
        ],
    )
    control_surface: Optional[ControlSurfaceSchema] = Field(
        None,
        description="Control surface on the cross-section (ASB-compatible subset)",
    )
    x_sec_type: Optional[WingXSecType] = Field(
        None,
        description="Wing section type associated with the outgoing segment anchored at this x-section",
    )
    tip_type: Optional[TipType] = Field(
        None,
        description="Tip style for tip segments",
    )
    number_interpolation_points: Optional[int] = Field(
        None,
        description="Interpolation points used for lofting this segment",
    )
    spare_list: Optional[list[SpareDetailSchema]] = Field(
        None,
        description="Spar definitions associated with the outgoing segment at this x-section",
    )
    trailing_edge_device: Optional[TrailingEdgeDeviceDetailSchema] = Field(
        None,
        description="Detailed trailing-edge device definition for the outgoing segment at this x-section",
    )
    turbulator: Optional["TurbulatorDetailSchema"] = Field(
        None,
        description="Optional upper-surface turbulator strip for the outgoing segment at this x-section (gh-934).",
    )

    model_config = ConfigDict(from_attributes=True)


class WingXSecReadSchema(WingXSecSchema):
    model_config = ConfigDict(from_attributes=True)


class WingXSecGeometryWriteSchema(BaseModel):
    xyz_le: list[float] = Field(
        ...,
        description="Coordinates of the leading edge of the cross-section in the local coordinate system",
    )
    chord: float = Field(
        ...,
        description="Chord length of the cross-section in meters",
    )
    twist: float = Field(
        ...,
        description="Twist angle of the cross-section in degrees",
    )
    airfoil: str | HttpUrl = Field(
        ...,
        description="Airfoil of the cross-section: its name (an old path form is accepted and stored as the name) or a URL",
    )
    x_sec_type: Optional[WingXSecType] = Field(
        default=None,
        description=(
            "Optional Wing-level segment classification. ``root`` is the "
            "first segment, ``segment`` is a regular middle segment, and "
            "``tip`` marks a wing tip that must also provide ``tip_type``. "
            "Leaving this ``None`` is fine for bare-aero wings; the CAD "
            "pipeline only looks at it for the VaseMode creator. The "
            "name matches ``x_sec_type`` on the read-side ``WingXSecSchema`` "
            "and the DB column; the legacy CAD code refers to the same "
            "concept as ``wing_segment_type`` in the Wing-side model."
        ),
    )
    tip_type: Optional[TipType] = Field(
        default=None,
        description=(
            "Optional wing-tip geometry. Only meaningful when "
            "``wing_segment_type='tip'``. ``flat`` closes the tip with a "
            "flat wall; ``round`` attempts a rounded fillet. Ignored on "
            "regular segments."
        ),
    )
    number_interpolation_points: Optional[int] = Field(
        default=None,
        description=(
            "Optional override for the number of points the airfoil spline "
            "is sampled at when the loft is built by the CAD pipeline. "
            "Higher values produce smoother lofts at the cost of CAD "
            "runtime; 201 is typical for production prints. Ignored by "
            "aerodynamic analysis."
        ),
    )

    model_config = ConfigDict(extra="forbid")


_DESC_SURFACE_TYPE = (
    "The wing's function (gh-1187): main_wing (exactly one per aeroplane; supplies S_ref, "
    "b_ref, c_MAC), horizontal_tail, vertical_tail (single or twin fin, tip or centre fins), "
    "v_tail (counts as vertical AND horizontal tail), canard, tandem_wing (second lifting wing; "
    "S_ref stays the main wing's) or winglet (only when modelled as a separate wing). "
    "It follows the function, not the position."
)


class AsbWingSchema(BaseModel):
    name: str = Field(..., description="Wing name", examples=["Main Wing", "Horizontal Stabilizer"])
    surface_type: SurfaceType = Field(
        ..., description=_DESC_SURFACE_TYPE, examples=["main_wing", "horizontal_tail"]
    )
    symmetric: bool = Field(
        True,
        description="Is the wing symmetric?",
        examples=[True, False],
    )
    design_model: Optional[Literal["wc", "asb"]] = Field(
        None,
        description="Design model discriminator: 'wc' (WingConfig) or 'asb' (Aerosandbox). NULL for legacy wings.",
    )
    x_secs: list[WingXSecSchema] = Field(
        ...,
        description="List of cross-sections of the wing",
        min_length=2,
    )
    units: WingUnitsSchema = Field(
        default_factory=WingUnitsSchema,
        description="Units for wing geometry and optional detailed fields",
    )

    @model_validator(mode="after")
    def validate_last_xsec_has_no_segment_details(self):
        last_xsec = self.x_secs[-1]
        if (
            last_xsec.x_sec_type is not None
            or last_xsec.tip_type is not None
            or last_xsec.number_interpolation_points is not None
            or last_xsec.spare_list is not None
            or last_xsec.trailing_edge_device is not None
        ):
            raise ValueError(
                "Segment-specific fields are not allowed on the last x-section; "
                "the last x-section is the terminal section only."
            )
        return self

    model_config = ConfigDict(from_attributes=True)


class WingSurfaceTypeUpdateSchema(BaseModel):
    """Set or confirm the role of one wing (gh-1187)."""

    surface_type: SurfaceType = Field(..., description=_DESC_SURFACE_TYPE)
    former_main_becomes: Optional[SurfaceType] = Field(
        None,
        description=(
            "Only when surface_type is main_wing and another wing is the main wing: the role "
            "that wing takes over, so the two swap in one step. A single main wing is "
            "required at every moment."
        ),
    )

    model_config = ConfigDict(extra="forbid")


class AsbWingReadSchema(AsbWingSchema):
    surface_type_inferred: bool = Field(
        False,
        description=(
            "True while the surface_type was only PROPOSED by the one-time data migration "
            "(gh-1187) and the user has not confirmed or corrected it yet."
        ),
    )
    x_secs: list[WingXSecReadSchema] = Field(
        ...,
        description="List of cross-sections of the wing",
        min_length=2,
    )

    model_config = ConfigDict(from_attributes=True)


class AsbWingGeometryWriteSchema(BaseModel):
    name: str = Field(..., description="Wing name", examples=["Main Wing", "Horizontal Stabilizer"])
    surface_type: SurfaceType = Field(
        ..., description=_DESC_SURFACE_TYPE, examples=["main_wing", "horizontal_tail"]
    )
    symmetric: bool = Field(
        True,
        description="Is the wing symmetric?",
        examples=[True, False],
    )
    x_secs: list[WingXSecGeometryWriteSchema] = Field(
        ...,
        description="List of wing cross-sections containing only ASB-minimum geometry",
        min_length=2,
    )

    model_config = ConfigDict(extra="forbid")


class FuselageXSecSuperEllipseSchema(BaseModel):
    """Super-ellipse cross-section of a fuselage.

    The shape obeys ``|y/a|^n + |z/b|^n = 1`` in the cross-section plane
    (Y = lateral, Z = vertical). ``a`` and ``b`` are **half-axes**, not
    full diameters; pick them to match VSP's ``Ellipse_Width/2`` and
    ``Ellipse_Height/2`` respectively.

    Axis convention (gh-706) — keep consistent across the stack:

    * ``2a`` → ASB ``FuselageXSec.width``  (Y, lateral / left-right)
    * ``2b`` → ASB ``FuselageXSec.height`` (Z, vertical / up-down)

    ASB takes full dimensions; the one conversion is
    ``app.converters.superellipse_asb.superellipse_to_asb_xsec`` (gh-1146).
    """

    xyz: list[float] = Field(
        ...,
        description="Coordinates of the center of the cross-section in the local coordinate system",
        examples=[[0, 0, 0], [0.01, 0.5, 0], [0.08, 1, 0.1]],
    )
    a: float = Field(
        ...,
        description=(
            "Y-direction half-axis (semi-width) of the superellipse in metres. "
            "The full width of the section is 2a."
        ),
        examples=[0.5, 0.6],
    )
    b: float = Field(
        ...,
        description=(
            "Z-direction half-axis (semi-height) of the superellipse in metres. "
            "The full height of the section is 2b."
        ),
        examples=[0.5, 0.4],
    )
    n: float = Field(
        ...,
        description=(
            "Superellipse exponent. Applies to the whole section, or only to "
            "the upper half (z >= 0) when ``n_lower`` is set."
        ),
        examples=[2, 1.5],
    )
    n_lower: Optional[float] = Field(
        default=None,
        gt=0,
        description=(
            "Superellipse exponent of the lower half (z < 0), gh-1157. Lets a "
            "section be boxy underneath and rounded on top, like an OpenVSP "
            "super-ellipse with Super_TopBotSym = false. Both halves share a and b "
            "and meet at (±a, 0). ``None`` means the lower half uses ``n``."
        ),
        examples=[None, 6.0],
    )
    contour: Optional[list[ContourPoint]] = Field(
        default=None,
        description=(
            "Measured outline of the section, gh-1349 (geometry format 7.1b): the full outline "
            "as a closed loop, [y, z] pairs in metres relative to ``xyz``; the segment from the "
            "last point back to the first is implicit (do not repeat the first point) and the "
            "start point is the writer's choice. No symmetry is assumed. At least 3 points, a "
            "simple polygon (no repeated consecutive point, no crossing segments) and "
            "counter-clockwise with y to the right and z up. Either every section of a fuselage "
            "has a contour, all with the same number of points, or none; only the first and the "
            "last section may carry a degenerate contour (a point or an exactly collinear line) "
            "that closes the body. The contour wins for display and CAD; a, b, n and n_lower stay "
            "as the fit the aerodynamic solvers use and are not compared with it. ``None``: the "
            "section is the super-ellipse."
        ),
        examples=[None],
    )

    model_config = ConfigDict(from_attributes=True)

    @field_validator("contour")
    @classmethod
    def _contour_follows_the_format(
        cls, contour: Optional[list[ContourPoint]]
    ) -> Optional[list[ContourPoint]]:
        """Refuse a contour that breaks a rule of format 7.1b; never repair it (ADR 0020)."""
        if contour is not None:
            check_contour(contour)
        return contour


class FuselageSchema(BaseModel):
    name: str = Field(..., description="Fuselage name", examples=["Fuselage"])
    x_secs: list[FuselageXSecSuperEllipseSchema] = Field(
        ...,
        description="List of cross-sections of the fuselage",
        min_length=2,
    )
    symmetric: bool = Field(
        default=False,
        description=(
            "If True the fuselage is mirrored about the XZ plane on the "
            "fly (downstream consumers — ASB, CAD, viewer — duplicate "
            "the geometry with y → -y). Use for paired sub-fuselages "
            "like landing-gear struts, wheel-fairings, engine-cowlings "
            "where OpenVSP stores only one side. Default False — the "
            "main fuselage usually sits on the symmetry plane itself "
            "and should not be mirrored."
        ),
    )
    role: BodyRole = Field(
        default=BodyRole.FUSELAGE,
        description=(
            "What the body is, gh-1355 (geometry format 7.6): fuselage, canopy, nacelle, "
            "fairing, pod, spinner or other. Stated by the writer, never inferred from the name. A "
            "canopy needs attached_to, naming a body that is no canopy, and lies within its "
            "parent's x range. The aero kernel merges a canopy into its parent for the solvers, "
            "so only its visible part counts. A spinner (gh-1375, format 7.7) is the propeller "
            "spinner on the motor of another body: it needs attached_to, naming a body that is "
            "neither a canopy nor a spinner, and adjoins one end of it (its last section at the "
            "parent's first station for a tractor, its first at the parent's last for a pusher). "
            "The aero kernel merges a spinner into its parent for the solvers."
        ),
        examples=["fuselage", "canopy", "spinner"],
    )
    attached_to: Optional[str] = Field(
        default=None,
        description=(
            "Name of the body of the same aeroplane this one sits on, gh-1355. Must name "
            "another existing body without forming a cycle; required for a canopy and a spinner. "
            "A body that "
            "others are attached to cannot be deleted until they are detached or deleted. "
            "``None``: the body sits on no other body."
        ),
        examples=[None, "Fuselage"],
    )
    step_path: Optional[str] = Field(
        default=None,
        description=(
            "Relative path (under ARTIFACTS_BASE_DIR) to the per-geom "
            "STEP file exported at OpenVSP-import time (gh-729). "
            "``None`` when the fuselage wasn't imported from .vsp3. "
            "Surface-only — sewed Solid lives at ``solid_step_path`` "
            "(gh-731)."
        ),
    )
    solid_step_path: Optional[str] = Field(
        default=None,
        description=(
            "Relative path (under ARTIFACTS_BASE_DIR) to the "
            "sewed/healed closed-Solid STEP file produced from "
            "``step_path`` at OpenVSP-import time (gh-731). ``None`` "
            "when the surface STEP did not heal into a valid Solid "
            "or the fuselage wasn't VSP-imported. Suitable as input "
            "to the CAD-construction pipeline (battery bay cuts, "
            "servo unions, carbon-tube bores)."
        ),
    )

    model_config = ConfigDict(from_attributes=True)

    @field_validator("x_secs")
    @classmethod
    def _contours_all_or_none_with_one_count(
        cls, x_secs: list[FuselageXSecSuperEllipseSchema]
    ) -> list[FuselageXSecSuperEllipseSchema]:
        """Refuse a fuselage whose sections mix contours and none, or differ in point count."""
        messages = contour_set_messages([x_sec.contour for x_sec in x_secs])
        if messages:
            raise ValueError("; ".join(message for _, message in messages))
        return x_secs
