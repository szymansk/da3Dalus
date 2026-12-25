"""Physical admissibility of the input (ARCHITECTURE ch. 8.11, step 1 of a ``compute()`` call).

The input models carry types only; a well-typed but physically inadmissible value (NaN, a
negative chord) parses and is reported here as an ``invalid_input`` :class:`KernelError` with a
dotted ``input_path``, never raised. The facts of the input that are not errors (a mass that
differs from the geometry's, a geometry deflection the kernel ignores) come back as warnings.
Regime (Re, Mach) is not validated (ch. 8.2) and the stops of control devices are never read
(ch. 8.11).

A check exists only for a field the kernel reads: CAD-only fields (servo, the spar pocket, turbulator,
spacings, stops) are in :data:`UNREAD_FIELDS` and skipped. The spar's ``section`` and ``material``
are read (the spar capacity, gh-1427) and checked.
"""

import json
import logging
import math
import re
from bisect import bisect_left
from collections.abc import Mapping, Sequence
from itertools import pairwise
from typing import cast

from aero_kernel import geometry
from aero_kernel.body_attachment import AttachedBody, attachment_defects
from aero_kernel.body_axis import AxisStraightening, aerobuildup_bodies
from aero_kernel.canon.model import CanonModel
from aero_kernel.components import Components, PropellerTable
from aero_kernel.devices import CROW_AILERON_ROLES, CROW_FLAP_ROLES
from aero_kernel.errors import ErrorCategory, KernelError, is_slug
from aero_kernel.fuselage_contour import (
    contour_defect,
    contour_set_defects,
)
from aero_kernel.geometry import Wing
from aero_kernel.rules import Rules
from aero_kernel.schema import AircraftInput, ComputeRequest, KernelWarning
from aero_kernel.solver_bodies import CanopyMerge, SolverBodies, SpinnerMerge, merged_bodies
from aero_kernel.superellipse import equivalent_exponent
from pydantic import BaseModel, ConfigDict, JsonValue

logger = logging.getLogger(__name__)

__all__ = [
    "Validation",
    "is_naca_designation",
    "validate_aircraft",
    "validate_request",
    "validate_values",
]


class Validation(BaseModel):
    """The outcome of validating an aircraft input (ch. 8.11).

    Attributes:
        errors: Every ``invalid_input`` finding, in document order and then by ``values`` slug.
        warnings: Facts of the input the caller should know; the engine attaches them to the
            quantities that depend on them.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    errors: tuple[KernelError, ...] = ()
    warnings: tuple[KernelWarning, ...] = ()


# What the kernel reads of a trailing-edge device (ch. 8.11), an allowlist so a field cannot be
# missed: its role, the hinge line, the symmetry, the AVL mixing gains of dual roles, and the
# deflection (only to report it as ignored). Its span is the segment it sits on.
_TED_READ = frozenset(
    {
        "role",
        "rel_chord_root",
        "rel_chord_tip",
        "symmetric",
        "mix_gain_primary",
        "mix_gain_secondary",
        "deflection_deg",
    }
)

# Fields no kernel formula reads. This is the policy "a check exists only for a field the kernel
# reads" (ch. 8.11): a finding on them would be noise. When a later formula starts reading one
# (turbulator), that unit removes it from this table. The spar capacity (gh-1427) reads a spar's
# ``section``, ``material``, extent (``spare_start``, ``spare_length``), position factor, mode,
# vector and origin; only the pocket dimensions stay unread. A device's
# ``control_surface`` is read for its deflection only (to report an ignored one); the stops
# (``*_deflection_deg``) are never read.
UNREAD_FIELDS: Mapping[type[BaseModel], frozenset[str]] = {
    geometry.Servo: frozenset(geometry.Servo.model_fields),
    geometry.SpareDetail: frozenset(
        {"spare_support_dimension_width", "spare_support_dimension_height"}
    ),
    geometry.Turbulator: frozenset(geometry.Turbulator.model_fields),
    geometry.ControlSurface: frozenset(geometry.ControlSurface.model_fields) - {"deflection"},
    geometry.TrailingEdgeDevice: frozenset(geometry.TrailingEdgeDevice.model_fields) - _TED_READ,
}


WINGS_PATH = "airplane.wings"


def _key_path(parent: str, key: str) -> str:
    """Extend a path by a dict key: ``parent["key"]``, the key JSON-escaped, unicode kept."""
    return f"{parent}[{json.dumps(key, ensure_ascii=False)}]"


def _values_path(slug: str) -> str:
    """Path of a ``values`` entry: dotted for a canon slug, bracketed for any other key."""
    if is_slug(slug):
        return f"values.{slug}"
    return _key_path("values", slug)


def _number(value: float) -> JsonValue:
    """Encode a number for a free JSON field: a float, or ``"nan"`` / ``"inf"`` / ``"-inf"``."""
    return value if math.isfinite(value) else str(value)


def _finding(
    code: str, path: str, message: str, hint: str, value: float | None = None
) -> KernelError:
    """Build an ``invalid_input`` error at ``path``; ``value`` goes to ``detail`` if given."""
    logger.debug("finding %s at %s", code, path)
    detail: dict[str, JsonValue] = {} if value is None else {"value": _number(value)}
    return KernelError(
        code=code,
        category=ErrorCategory.INVALID_INPUT,
        input_path=path,
        message=message,
        hint=hint,
        detail=detail,
    )


def _non_finite(node: object, path: str, skip: frozenset[str] = frozenset()) -> list[KernelError]:
    """Find every NaN or infinite number below ``node`` (models and tuples) that the kernel reads.

    ``skip`` names fields of ``node`` itself that the caller checks separately.
    """
    if isinstance(node, float):
        if math.isfinite(node):
            return []
        return [
            _finding(
                "non_finite_number",
                path,
                f"Value at {path} is {node}; it must be a finite number.",
                f"Give {path} a finite value.",
                node,
            )
        ]
    findings: list[KernelError] = []
    if isinstance(node, BaseModel):
        unread = UNREAD_FIELDS.get(type(node), frozenset()) | skip
        for name in type(node).model_fields:
            if name not in unread:
                findings += _non_finite(getattr(node, name), f"{path}.{name}")
    elif isinstance(node, tuple):
        # isinstance narrows a generic tuple to tuple[Unknown, ...]
        for index, item in enumerate(cast("tuple[object, ...]", node)):
            findings += _non_finite(item, f"{path}[{index}]")
    elif isinstance(node, dict):
        # the materials table: a dict of models keyed by name (the keys are strings)
        for key, item in cast("dict[str, object]", node).items():
            findings += _non_finite(item, _key_path(path, key))
    return findings


def _not_positive(
    value: float,
    path: str,
    code: str,
    what: str,
    unit: str,
    hint: str,
    *,
    allow_zero: bool = False,
) -> list[KernelError]:
    """Report ``value`` if it is finite and ``<= 0`` (``< 0`` with ``allow_zero``).

    A non-finite value is reported elsewhere.
    """
    if not math.isfinite(value) or value > 0 or (allow_zero and value == 0):
        return []
    bound = ">= 0" if allow_zero else "> 0"
    message = f"{what} at {path} is {f'{value} {unit}'.rstrip()}; it must be {bound}."
    return [_finding(code, path, message, hint, value)]


def _above_maximum(
    value: float, maximum: float, path: str, slug: str, unit: str
) -> list[KernelError]:
    """Report ``value`` if it is finite and above the canon's ``at_most`` of the quantity."""
    if not math.isfinite(value) or value <= maximum:
        return []
    message = f"Value of {slug} at {path} is {f'{value} {unit}'.rstrip()}; it must be <= {maximum}."
    return [
        _finding("value_above_maximum", path, message, f"Give {slug} a value <= {maximum}.", value)
    ]


# The numbers of the components that must be > 0, per part (catalogue field names), and the one that
# may be 0: an ideal motor has no no-load current.
_POSITIVE_COMPONENT_FIELDS: dict[str, tuple[tuple[str, str], ...]] = {
    "motor": (
        ("kv_rpm_per_volt", "rpm/V"),
        ("max_power_w", "W"),
        ("rm_ohm", "ohm"),
        ("efficiency_pct", "%"),
    ),
    "battery": (
        ("capacity_mah", "mAh"),
        ("cells", ""),
        ("mass_g", "g"),
        ("c_rate", "1/h"),
        ("cell_voltage_v", "V"),
    ),
    "propeller": (("diameter_in", "in"),),
}


# The catalogue states the efficiency in percent, the rule in a fraction (the unit vocabulary has no
# percent); a definition, not a measured constant.
_PERCENT = 100.0


def _material_findings(components: Components) -> list[KernelError]:
    """Report a material strength <= 0 where present; an absent one is no finding."""
    errors: list[KernelError] = []
    for key, material in (components.materials or {}).items():
        base = _key_path("components.materials", key)
        strength = material.bending_strength_pa
        if strength is not None:
            errors += _not_positive(
                strength,
                f"{base}.bending_strength_pa",
                "non_positive_value",
                "Value of bending_strength_pa",
                "Pa",
                "Give bending_strength_pa a value > 0.",
            )
    return errors


def _component_findings(components: Components | None, rules: Rules) -> list[KernelError]:
    """Report what is inadmissible in the pushed components (ARCHITECTURE ch. 8.11).

    A non-finite number, a number <= 0 where the catalogue field is a positive quantity
    (``io_no_load_a`` may be 0), and an efficiency above the rule's ``max_efficiency`` (a fraction). An absent field is no finding:
    absence survives the push (ch. 8.11, "Components", rule 3).
    """
    if components is None:
        return []
    errors = _non_finite(components, "components")
    for part, fields in _POSITIVE_COMPONENT_FIELDS.items():
        body = getattr(components, part)
        if body is None:
            continue
        for name, unit in fields:
            value = getattr(body, name)
            if value is None:
                continue
            path = f"components.{part}.{name}"
            errors += _not_positive(
                value,
                path,
                "non_positive_value",
                f"Value of {name}",
                unit,
                f"Give {name} a value > 0.",
            )
    errors += _material_findings(components)
    if components.propeller is not None and components.propeller.table is not None:
        errors += _table_findings(components.propeller.table, "components.propeller.table")
    if components.motor is not None:
        current = components.motor.io_no_load_a
        if current is not None:
            errors += _not_positive(
                current,
                "components.motor.io_no_load_a",
                "non_positive_value",
                "Value of io_no_load_a",
                "A",
                "Give io_no_load_a a value >= 0.",
                allow_zero=True,
            )
        efficiency = components.motor.efficiency_pct
        if efficiency is not None:
            errors += _above_maximum(
                efficiency,
                rules.value("components-efficiency-at-most", "max_efficiency") * _PERCENT,
                "components.motor.efficiency_pct",
                "efficiency_pct",
                "%",
            )
    return errors


def _increasing(values: Sequence[float], path: str, *, first_positive: bool) -> list[KernelError]:
    """Report an axis that is not strictly increasing, or whose first value is below its bound."""
    findings: list[KernelError] = []
    if values and (values[0] <= 0 if first_positive else values[0] < 0):
        bound = "> 0" if first_positive else ">= 0"
        findings.append(
            _finding(
                "table_not_increasing",
                f"{path}[0]",
                f"Value at {path}[0] is {values[0]}; it must be {bound}.",
                f"Give {path} values {bound}, strictly increasing.",
                values[0],
            )
        )
    for index in range(1, len(values)):
        if values[index] <= values[index - 1]:
            findings.append(
                _finding(
                    "table_not_increasing",
                    f"{path}[{index}]",
                    f"Value at {path}[{index}] is {values[index]}, not above {values[index - 1]}.",
                    f"Give {path} strictly increasing values.",
                    values[index],
                )
            )
    return findings


def _table_findings(table: PropellerTable, path: str) -> list[KernelError]:
    """Report what is inadmissible in the propeller table (rules ``components-propeller-table-*``)."""
    if not table.blocks:
        return [
            _finding(
                "malformed_table",
                f"{path}.blocks",
                f"The table at {path} has no rpm block.",
                "Push every rpm block of the propeller data.",
            )
        ]
    findings = _increasing([b.rpm for b in table.blocks], f"{path}.blocks.rpm", first_positive=True)
    for index, block in enumerate(table.blocks):
        block_path = f"{path}.blocks[{index}]"
        sizes = {len(block.j), len(block.ct), len(block.cp)}
        if len(sizes) != 1 or len(block.j) < 2:
            findings.append(
                _finding(
                    "malformed_table",
                    block_path,
                    f"The block at {block_path} needs j, ct and cp of one length of at least 2.",
                    "Give every block at least two points, with j, ct and cp of the same length.",
                )
            )
            continue
        findings += _increasing(block.j, f"{block_path}.j", first_positive=False)
    return findings


_NACA = re.compile(r"naca(?P<digits>[0-9]{4})", re.IGNORECASE)


def is_naca_designation(airfoil: str) -> bool:
    """Whether the kernel takes the string as a NACA 4-digit designation (thickness above 00).

    The one recogniser: the airfoil check below and the contour of a designation
    (:func:`aero_kernel.solvers.asb_airplane.designation_contour`) both use it.
    """
    match = _NACA.fullmatch(airfoil)
    return match is not None and int(match["digits"][-2:]) != 0


def _interpolate(curve: list[tuple[float, float]], x: float) -> float:
    """Linearly interpolate ``y`` at ``x`` on a curve sorted by x.

    ``x`` must lie within the curve's x range; the caller guarantees it through the end-point
    rule (the lower surface spans the leading edge to the largest x). No extrapolation.
    """
    xs = [point[0] for point in curve]
    index = bisect_left(xs, x)
    if index == 0:
        return curve[0][1]
    # xs[index - 1] < x <= xs[index], so the interval has a positive width
    (x0, y0), (x1, y1) = curve[index - 1], curve[index]
    return y0 + (y1 - y0) * (x - x0) / (x1 - x0)


def _contour_thickness(points: tuple[tuple[float, float], ...]) -> float:
    """Maximum thickness (upper minus lower, chord fractions) of a Selig-ordered contour.

    The contour runs trailing edge, upper surface, leading edge (smallest x), lower surface,
    trailing edge. The lower surface is interpolated at the stations of the upper one.
    """
    leading_edge = min(range(len(points)), key=lambda index: points[index][0])
    # the maximum over the upper points is independent of their order, so they are not sorted;
    # the lower surface is sorted by x (stable: at an equal x the first point along it wins, y
    # never decides) because it is interpolated
    upper = points[: leading_edge + 1]
    lower = sorted(points[leading_edge:], key=lambda point: point[0])
    return max(y - _interpolate(lower, x) for x, y in upper)


def _airfoil_findings(airfoil: geometry.Airfoil, path: str, rules: Rules) -> list[KernelError]:
    """Check an airfoil: a NACA 4-digit designation or a valid contour with positive thickness."""
    if isinstance(airfoil, str):
        match = _NACA.fullmatch(airfoil)
        if match is None:
            return [
                _finding(
                    "unresolved_airfoil",
                    path,
                    f"Airfoil {airfoil!r} is not a NACA 4-digit designation and the kernel "
                    "loads no files.",
                    "Pass a designation such as 'naca2412', or inline coordinates.",
                )
            ]
        if int(match["digits"][-2:]) == 0:
            return [
                _finding(
                    "non_positive_thickness",
                    path,
                    f"Airfoil {airfoil!r} has a thickness of 0 chord fractions; it must be > 0.",
                    "Use a designation with a thickness above 00.",
                    0.0,
                )
            ]
        return []
    points = airfoil.coordinates
    minimum_points = int(rules.value("airfoil-resolvable", "min_contour_points"))
    coordinates_path = f"{path}.coordinates"
    findings: list[KernelError] = []
    finite = all(math.isfinite(c) for point in points for c in point)
    # the point count is its own cause and is judged whatever the values; the end-point rule and
    # the thickness need finite coordinates and are skipped otherwise (the walk reports those)
    trailing_edge = (
        finite
        and len(points) >= minimum_points
        and points[0][0] == points[-1][0] == max(x for x, _ in points)
    )
    if len(points) < minimum_points or (finite and not trailing_edge):
        findings.append(
            _finding(
                "invalid_airfoil_contour",
                coordinates_path,
                f"The airfoil contour at {coordinates_path} has {len(points)} point(s); it "
                f"needs at least {minimum_points}, and its first and last point must lie at the largest x.",
                "Start and end the contour at the trailing edge (Selig order).",
            )
        )
    # the thickness of a contour that fails the rule is meaningless: one code for one cause
    if trailing_edge:
        thickness = _contour_thickness(points)
        if thickness <= 0:
            findings.append(
                _finding(
                    "non_positive_thickness",
                    coordinates_path,
                    f"The airfoil at {coordinates_path} has a maximum thickness of {thickness} "
                    "chord fractions: thickness <= 0; inline coordinates must be in Selig order "
                    "(upper surface from the trailing edge to the leading edge, then the lower "
                    "surface).",
                    "List the upper surface from the trailing edge to the leading edge, then the lower "
                    "surface.",
                    thickness,
                )
            )
    return findings


# The spar sections with a wall: the wall dimension and the size it must leave open (a bore, a gap).
_WALL_AND_SIZE: dict[type[BaseModel], tuple[str, str]] = {
    geometry.TubeSection: ("wall_thickness", "outer_diameter"),
    geometry.CappedSection: ("flange_thickness", "height"),
}


def _section_defect(section: geometry.SparSection) -> str | None:
    """What is physically inadmissible about a spar section's dimensions, or ``None``.

    A non-finite dimension is reported elsewhere (``non_finite_number``) and skipped here.
    """
    sizes = {
        name: value
        for name, value in section.model_dump(exclude={"shape"}).items()
        if math.isfinite(value)
    }
    for name, value in sizes.items():
        if value <= 0:
            return f"{name} is {value} m; every dimension must be > 0"
    names = _WALL_AND_SIZE.get(type(section))
    if names is not None and all(name in sizes for name in names):
        wall, size = (sizes[name] for name in names)
        if wall >= size / 2.0:
            return f"{names[0]} must be less than half the {names[1]}"
    return None


def _extent_defects(spar: geometry.SpareDetail) -> list[tuple[str, str]]:
    """The ``(field, what is wrong)`` of a spar's extent fields; a non-finite number is skipped.

    ``spare_start`` >= 0, ``spare_length`` > 0 where given, ``spare_position_factor`` in [0, 1]
    where given, and a given ``spare_vector`` is not the zero vector.
    """
    defects: list[tuple[str, str]] = []
    if math.isfinite(spar.spare_start) and spar.spare_start < 0:
        defects.append(("spare_start", f"spare_start is {spar.spare_start} m; it must be >= 0"))
    length = spar.spare_length
    if length is not None and math.isfinite(length) and length <= 0:
        defects.append(("spare_length", f"spare_length is {length} m; it must be > 0"))
    factor = spar.spare_position_factor
    if factor is not None and math.isfinite(factor) and not 0.0 <= factor <= 1.0:
        defects.append(
            ("spare_position_factor", f"spare_position_factor is {factor}; it must be in [0, 1]")
        )
    vector = spar.spare_vector
    if vector is not None and all(math.isfinite(c) for c in vector) and not any(vector):
        defects.append(
            ("spare_vector", "spare_vector is the zero vector; it must have a direction")
        )
    return defects


def _spar_findings(spars: tuple[geometry.SpareDetail, ...] | None, path: str) -> list[KernelError]:
    """Report what is inadmissible about the section and the extent of the spars of a segment."""
    findings: list[KernelError] = []
    for index, spar in enumerate(spars or ()):
        base = f"{path}.spare_list[{index}]"
        if spar.section is not None:
            defect = _section_defect(spar.section)
            if defect is not None:
                findings.append(
                    _finding(
                        "invalid_spar_section",
                        f"{base}.section",
                        f"The {spar.section.shape} spar section at {base}.section: {defect}.",
                        "Give the section dimensions in metres, all > 0 and with a wall or "
                        "flange that leaves a gap (format ch. 5.1).",
                    )
                )
        for field, what in _extent_defects(spar):
            findings.append(
                _finding(
                    "invalid_spar_extent",
                    f"{base}.{field}",
                    f"The spar at {base}: {what}.",
                    "Give the extent in metres, the position factor as a fraction of the chord "
                    "(format ch. 5).",
                )
            )
    return findings


def _section_findings(
    x_sec: geometry.WingXSec, path: str, rules: Rules, *, is_last: bool
) -> list[KernelError]:
    """Check one rib: finiteness, chord, airfoil, segment details on the last, control surface."""
    findings = _non_finite(x_sec, path)
    findings += _not_positive(
        x_sec.chord,
        f"{path}.chord",
        "non_positive_length",
        "Chord",
        "m",
        "Give the chord a length > 0.",
    )
    findings += _airfoil_findings(x_sec.airfoil, f"{path}.airfoil", rules)
    findings += _spar_findings(x_sec.spare_list, path)
    if is_last:
        details = {
            "trailing_edge_device": x_sec.trailing_edge_device,
            "spare_list": x_sec.spare_list,
            "turbulator": x_sec.turbulator,
        }
        for field, detail in details.items():
            if detail is not None:
                findings.append(
                    _finding(
                        "segment_on_last_section",
                        f"{path}.{field}",
                        f"The last section carries {field}, but it ends the wing and has no "
                        "segment outboard of it.",
                        f"Move {field} to the section where its segment starts, or remove it.",
                    )
                )
    findings += _hinge_findings(x_sec.trailing_edge_device, f"{path}.trailing_edge_device", rules)
    if x_sec.control_surface is not None and x_sec.trailing_edge_device is None:
        findings.append(
            _finding(
                "control_surface_without_device",
                f"{path}.control_surface",
                "A control surface is given on a section without a trailing-edge device; the "
                "kernel takes role and hinge from the device.",
                "Add a trailing_edge_device to the same section.",
            )
        )
    return findings


def _hinge_findings(
    device: geometry.TrailingEdgeDevice | None, path: str, rules: Rules
) -> list[KernelError]:
    """Report a hinge position ahead of the leading edge by more than the canon admits.

    A negative ``rel_chord_root`` / ``rel_chord_tip`` is an axis ahead of the leading edge (format
    version 6, gh-1544); below ``min_hinge_fraction`` (canon rule ``hinge-position-plausible``) it
    is no axis of a control surface. The rule is read only for a negative value, so a document
    without one does not record it. A non-finite number is ``finite-numbers``' finding.
    """
    if device is None:
        return []
    findings: list[KernelError] = []
    for field in ("rel_chord_root", "rel_chord_tip"):
        value: float | None = getattr(device, field)
        if value is None or not math.isfinite(value) or value >= 0.0:
            continue
        minimum = rules.value("hinge-position-plausible", "min_hinge_fraction")
        if value < minimum:
            findings.append(
                _finding(
                    "implausible_hinge_position",
                    f"{path}.{field}",
                    f"The hinge position {field} is {value:g}: an axis {-value:g} chords ahead of "
                    f"the leading edge; below {minimum:g} it is no axis of a control surface.",
                    "A negative value is the axis of an all-moving section ahead of its leading "
                    "edge in chords; leave a section of almost no chord out of the control surface.",
                    value,
                )
            )
    return findings


def _too_few_sections(
    kind: str, key: str, count: int, path: str, rules: Rules
) -> list[KernelError]:
    """Report a wing or fuselage with fewer sections than the canon requires."""
    minimum = int(rules.value("minimum-sections", "min_sections"))
    if count >= minimum:
        return []
    return [
        _finding(
            "too_few_sections",
            f"{path}.x_secs",
            f"{kind} {key!r} has {count} section(s); it needs at least {minimum}.",
            f"Give it at least {minimum} sections.",
            float(count),
        )
    ]


def _span_findings(wing: Wing, path: str) -> list[KernelError]:
    """Report a wing whose ``xyz_le`` chain has length 0 (needs finite points and 2+ sections)."""
    points = [x_sec.xyz_le for x_sec in wing.x_secs]
    if len(points) < 2 or not all(math.isfinite(c) for point in points for c in point):
        return []
    span = sum(math.dist(start, end) for start, end in pairwise(points))
    if span > 0:
        return []
    return [
        _finding(
            "non_positive_length",
            f"{path}.x_secs",
            f"The span of the wing at {path} is {span} m; it must be > 0.",
            "Give the sections different leading-edge points.",
            span,
        )
    ]


def _duplicate_findings(wing: Wing, path: str) -> list[KernelError]:
    """Report two adjacent sections at one spanwise station (canon rule ``distinct-sections``).

    The station is the leading edge's position in the y-z plane, the plane AeroBuildup measures a
    section's span in (y for a wing, z for a fin, both for a dihedral or V-tail panel): two adjacent
    sections that coincide there give a section of zero span, which AeroBuildup turns into NaN
    (#1342). A wing whose whole chain has no length is reported once, by :func:`_span_findings`.
    """
    points = [x_sec.xyz_le for x_sec in wing.x_secs]
    if not all(math.isfinite(c) for point in points for c in point):
        return []
    if sum(math.dist(start, end) for start, end in pairwise(points)) <= 0.0:
        return []
    return [
        _finding(
            "duplicate_section",
            f"{path}.x_secs[{index + 1}]",
            f"The sections x_secs[{index}] and x_secs[{index + 1}] of the wing at {path} sit at one "
            "spanwise station (the same y and z of the leading edge): the section between them "
            "has no span.",
            "Remove the duplicate section, or move it along the span.",
        )
        for index, (inner, outer) in enumerate(pairwise(points))
        if math.dist(inner[1:], outer[1:]) <= 0.0
    ]


def _wing_findings(wings: Mapping[str, Wing], rules: Rules) -> list[KernelError]:
    """Check the wings: section count, span and each section."""
    findings: list[KernelError] = []
    for key, wing in wings.items():
        path = _key_path(WINGS_PATH, key)
        findings += _too_few_sections("Wing", key, len(wing.x_secs), path, rules)
        findings += _span_findings(wing, path)
        findings += _duplicate_findings(wing, path)
        last = len(wing.x_secs) - 1
        for index, x_sec in enumerate(wing.x_secs):
            findings += _section_findings(
                x_sec, f"{path}.x_secs[{index}]", rules, is_last=index == last
            )
        findings += _missing_surface_type(wing, key, path)
    return (
        findings
        + _main_wing_count(wings, rules)
        + _main_wing_inclination(wings, rules)
        + _flaperon_conflict(wings)
    )


def _missing_surface_type(wing: Wing, key: str, path: str) -> list[KernelError]:
    """Report a wing without its ``surface_type`` (D9: required, never inferred)."""
    if wing.surface_type is not None:
        return []
    return [
        _finding(
            "missing_surface_type",
            path,
            f"The wing {key!r} has no surface_type.",
            "Set surface_type to the function of the wing, e.g. main_wing or horizontal_tail.",
        )
    ]


def _main_wing_count(wings: Mapping[str, Wing], rules: Rules) -> list[KernelError]:
    """Report an airplane that does not have the required number of ``main_wing`` wings."""
    required = int(rules.value("one-main-wing", "required_main_wings"))
    count = sum(1 for wing in wings.values() if wing.surface_type == "main_wing")
    if count == required:
        return []
    logger.debug("finding main_wing_count at airplane.wings: %d", count)
    return [
        KernelError(
            code="main_wing_count",
            category=ErrorCategory.INVALID_INPUT,
            input_path=WINGS_PATH,
            message=f"The airplane has {count} wings with surface_type main_wing; it needs exactly {required}.",
            hint="Mark exactly one wing as main_wing; its area, span and chord are the reference values.",
            detail={"count": count},
        )
    ]


def _flaperon_conflict(wings: Mapping[str, Wing]) -> list[KernelError]:
    """Report an airplane that has a flaperon together with a flap or an aileron (D9/D10, #1439).

    A flaperon is the mix of flap and aileron, so flaperons XOR (ailerons + flaps). The roles are
    those of the graph conditions: a flap is role ``flap``, an aileron-acting device is role
    ``aileron`` or ``elevon``. The set is the whole airplane's, as the conditions are.
    """
    flaperon_wings: set[str] = set()
    other_roles: dict[str, set[str]] = {}
    for key, wing in wings.items():
        for x_sec in wing.x_secs:
            device = x_sec.trailing_edge_device
            if device is None:
                continue
            if device.role == "flaperon":
                flaperon_wings.add(key)
            elif device.role in CROW_FLAP_ROLES | CROW_AILERON_ROLES:
                other_roles.setdefault(device.role, set()).add(key)
    if not flaperon_wings or not other_roles:
        return []
    conflicting = {
        "flaperon": sorted(flaperon_wings),
        **{role: sorted(keys) for role, keys in sorted(other_roles.items())},
    }
    listing = "; ".join(f"{role} on {', '.join(keys)}" for role, keys in conflicting.items())
    logger.debug("finding flaperon_with_flap_or_aileron at airplane.wings: %s", listing)
    return [
        KernelError(
            code="flaperon_with_flap_or_aileron",
            category=ErrorCategory.INVALID_INPUT,
            input_path=WINGS_PATH,
            message=(
                "The airplane has a flaperon together with a flap or an aileron (" + listing + "); "
                "a flaperon is the mix of flap and aileron, so the combination is meaningless."
            ),
            hint=(
                "Use flaperons alone, or flaps and ailerons without a flaperon: change the role "
                "of the conflicting devices."
            ),
            detail={"roles": {role: list(keys) for role, keys in conflicting.items()}},
        )
    ]


def _main_wing_inclination(wings: Mapping[str, Wing], rules: Rules) -> list[KernelError]:
    """Report a ``main_wing`` that is inclined from the horizontal by ``max_inclination`` or more.

    The inclination is that of the whole stored wing, ``atan2(z-extent, y-extent)``; a wing with no
    y-extent is vertical (canon rule ``main-wing-spanwise-extent``, adopted 2026-10-25, #1253).
    """
    limit = rules.value("main-wing-spanwise-extent", "max_inclination")
    findings: list[KernelError] = []
    for key, wing in wings.items():
        if wing.surface_type != "main_wing":
            continue
        ys = [x_sec.xyz_le[1] for x_sec in wing.x_secs]
        zs = [x_sec.xyz_le[2] for x_sec in wing.x_secs]
        if not ys or not all(math.isfinite(c) for c in (*ys, *zs)):
            continue  # no sections or a non-finite one: other findings
        y_extent, z_extent = max(ys) - min(ys), max(zs) - min(zs)
        inclination = math.degrees(math.atan2(z_extent, y_extent))
        if inclination < limit:
            continue
        findings.append(
            KernelError(
                code="main_wing_without_spanwise_extent",
                category=ErrorCategory.INVALID_INPUT,
                input_path=_key_path(WINGS_PATH, key),
                message=(
                    f"The main wing {key!r} extends {y_extent:.4g} m in y and {z_extent:.4g} m in z: "
                    f"it is inclined by {inclination:.3g} deg, at least the {limit:g} deg a main wing "
                    "may have, so it is a vertical surface."
                ),
                hint=(
                    "Check the surface type of the wing: a fin or a V-tail is not a main wing. "
                    "An expert may raise the rule parameter main-wing-spanwise-extent.max_inclination."
                ),
                detail={
                    "y_extent_m": y_extent,
                    "z_extent_m": z_extent,
                    "max_inclination_deg": limit,
                },
            )
        )
    return findings


def _fuselage_findings(
    fuselages: Mapping[str, geometry.Fuselage], rules: Rules
) -> list[KernelError]:
    """Check the fuselages: section count, semi-axes (0 allowed at the ends) and exponents."""
    findings: list[KernelError] = []
    for key, fuselage in fuselages.items():
        path = _key_path("airplane.fuselages", key)
        findings += _too_few_sections("Fuselage", key, len(fuselage.x_secs), path, rules)
        last = len(fuselage.x_secs) - 1
        for index, x_sec in enumerate(fuselage.x_secs):
            section = f"{path}.x_secs[{index}]"
            findings += _non_finite(x_sec, section)
            # A lofted fuselage closes to a point or a line at its ends (team-lead 2026-10-22).
            at_end = index in (0, last)
            for axis, size in (("a", x_sec.a), ("b", x_sec.b)):
                findings += _not_positive(
                    size,
                    f"{section}.{axis}",
                    "non_positive_length",
                    "Semi-axis",
                    "m",
                    "Give the semi-axis a length >= 0 at an end section, > 0 elsewhere.",
                    allow_zero=at_end,
                )
            for name, exponent in (("n", x_sec.n), ("n_lower", x_sec.n_lower)):
                if exponent is not None:
                    findings += _not_positive(
                        exponent,
                        f"{section}.{name}",
                        "non_positive_exponent",
                        "Exponent",
                        "",
                        "Give the super-ellipse exponent a value > 0.",
                    )
            findings += _contour_findings(x_sec, section, rules)
        findings += _contour_set_findings(fuselage, path)
    return findings


_ATTACHMENT_HINTS = {
    "invalid_body_attachment": (
        "Set attached_to to the name of another body of this aircraft, without a cycle; a canopy "
        "and a spinner need one, a spinner on the body that carries the motor."
    ),
    "spinner_not_adjoining_parent": (
        "Put the spinner's back plate at one end of the body it sits on: its last section at the "
        "parent's first station (tractor) or its first section at the parent's last (pusher)."
    ),
    "canopy_outside_parent": (
        "Keep every section of the canopy within the x range of the body it sits on, or attach "
        "it to the body it really sits on."
    ),
}


def _attachment_findings(
    fuselages: Mapping[str, geometry.Fuselage], rules: Rules
) -> list[KernelError]:
    """Check role and attached_to of the bodies against the rule ``body-attachment`` (#1355)."""
    bodies = {
        key: AttachedBody(
            role=fuselage.role,
            attached_to=fuselage.attached_to,
            x=tuple(x_sec.xyz[0] for x_sec in fuselage.x_secs),
        )
        for key, fuselage in fuselages.items()
    }
    minimum = int(rules.value("minimum-sections", "min_sections"))
    findings: list[KernelError] = []
    for defect in attachment_defects(bodies, minimum):
        path = _key_path("airplane.fuselages", defect.body)
        if defect.section is None:
            path = f"{path}.attached_to"
        else:
            path = f"{path}.x_secs[{defect.section}].xyz[0]"
        findings.append(_finding(defect.code, path, defect.message, _ATTACHMENT_HINTS[defect.code]))
    return findings


_CONTOUR_HINT = (
    "Give the full outline as a simple closed polygon, counter-clockwise with y to the right and "
    "z up, (y, z) in metres relative to xyz, the first point not repeated (format 7.1b)."
)


def _finite_contour(x_sec: geometry.FuselageXSecSuperEllipse) -> bool:
    """Whether a section has a contour whose numbers are all finite (the walk reports the rest)."""
    contour = x_sec.contour
    return contour is not None and all(math.isfinite(c) for point in contour for c in point)


def _contour_findings(
    x_sec: geometry.FuselageXSecSuperEllipse, section: str, rules: Rules
) -> list[KernelError]:
    """Check a section's contour against the rule ``fuselage-contour`` (#1349)."""
    contour = x_sec.contour
    if contour is None or not _finite_contour(x_sec):
        return []
    minimum = int(rules.value("fuselage-contour", "min_contour_points"))
    defect = contour_defect(contour, minimum)
    if defect is None:
        return []
    path = f"{section}.contour" if defect.point is None else f"{section}.contour[{defect.point}]"
    return [
        _finding(
            "invalid_fuselage_contour",
            path,
            f"The fuselage contour at {section}.contour {defect.message}",
            _CONTOUR_HINT,
        )
    ]


def _contour_set_findings(fuselage: geometry.Fuselage, path: str) -> list[KernelError]:
    """Check a fuselage's contours: all or none, one point count, degenerate only at the ends."""
    findings: list[KernelError] = []
    for defect in contour_set_defects([x_sec.contour for x_sec in fuselage.x_secs]):
        section = f"{path}.x_secs[{defect.section}]"
        if defect.kind == "degenerate":
            code = "invalid_fuselage_contour"
            hint = "Give the section a real outline, or end the fuselage at it."
        else:
            code = "inconsistent_fuselage_contours"
            hint = "Give every section of the fuselage a contour with the same number of points, or none."
        findings.append(
            _finding(
                code,
                f"{section}.contour",
                f"The fuselage section {section} {defect.message}",
                hint,
            )
        )
    return findings


def _warning(code: str, origin: str, message: str, detail: dict[str, JsonValue]) -> KernelWarning:
    """Build a notice from the catalogue (the severity follows from the code)."""
    logger.debug("warning %s at %s", code, origin)
    return KernelWarning.of(code, message, origin=origin, detail=detail)


def _mass_warnings(aircraft: AircraftInput) -> list[KernelWarning]:
    """Warn when the passed mass and the geometry's ``total_mass_kg`` differ (exact comparison).

    The passed mass wins (ch. 8.11). A non-finite mass is an error elsewhere, not a warning.
    """
    passed = aircraft.values.get("aircraft-mass")
    stored = aircraft.airplane.total_mass_kg
    if passed is None or stored is None or not (math.isfinite(passed) and math.isfinite(stored)):
        return []
    if passed == stored:
        return []
    message = (
        f"The passed aircraft-mass is {passed} kg but the geometry's total_mass_kg is "
        f"{stored} kg; the passed mass is used."
    )
    detail: dict[str, JsonValue] = {"aircraft_mass_kg": passed, "geometry_total_mass_kg": stored}
    return [_warning("conflicting_mass", "aircraft-mass", message, detail)]


def _deflection_warnings(wings: Mapping[str, Wing]) -> list[KernelWarning]:
    """Warn once per device whose geometry carries a non-zero deflection; the kernel ignores it."""
    warnings: list[KernelWarning] = []
    for key, wing in wings.items():
        for index, x_sec in enumerate(wing.x_secs):
            path = f"{_key_path('airplane.wings', key)}.x_secs[{index}]"
            candidates = (
                (f"{path}.trailing_edge_device", x_sec.trailing_edge_device, "deflection_deg"),
                (f"{path}.control_surface", x_sec.control_surface, "deflection"),
            )
            for device, model, field in candidates:
                # getattr is Any; both fields are `Num | None`/`Num` floats on their models
                angle = None if model is None else cast("float | None", getattr(model, field))
                if angle is not None and math.isfinite(angle) and angle != 0:
                    message = (
                        f"The geometry sets a deflection of {angle} deg at {device}; it is "
                        "ignored, deflections come from the values."
                    )
                    detail: dict[str, JsonValue] = {"device": device, "deflection_deg": angle}
                    warnings.append(
                        _warning("geometry_deflection_ignored", "airplane", message, detail)
                    )
                    break
    return warnings


def _fuselage_section_warnings(fuselages: Mapping[str, geometry.Fuselage]) -> list[KernelWarning]:
    """Declare every section with two shape exponents: the conversion maps it to an equivalent one.

    AeroSandbox has one exponent per section, so the conversion substitutes the symmetric section
    of equal cross-section area (:func:`equivalent_exponent`, gh-1307, ADR 0020). A section whose
    exponent is not positive is an error elsewhere, not a substitution.
    """
    warnings: list[KernelWarning] = []
    for key, fuselage in fuselages.items():
        for index, x_sec in enumerate(fuselage.x_secs):
            n_lower = x_sec.n_lower
            if n_lower is None or n_lower == x_sec.n or min(x_sec.n, n_lower) <= 0:
                continue
            section = f"{_key_path('airplane.fuselages', key)}.x_secs[{index}]"
            equivalent = equivalent_exponent(x_sec.n, n_lower)
            message = (
                f"The fuselage section {section} has the exponent {x_sec.n} above and {n_lower} "
                f"below; AeroSandbox takes one exponent per section, so the symmetric section of "
                f"the same width, height and centre with the exponent {equivalent} and the same "
                "cross-section area is used. The perimeter, and with it the skin-friction area, "
                "is only approximately kept."
            )
            detail: dict[str, JsonValue] = {
                "section": section,
                "n": x_sec.n,
                "n_lower": n_lower,
                "n_equivalent": equivalent,
            }
            warnings.append(_warning("fuselage_section_equivalent", "airplane", message, detail))
    return warnings


def _canopy_notice(merge: CanopyMerge) -> KernelWarning:
    """Declare that a canopy is merged into the body it sits on (#1355, ADR 0020)."""
    others = [key for key in merge.canopies_on_parent if key != merge.canopy]
    together = f" together with {', '.join(repr(k) for k in others)}" if others else ""
    message = (
        f"The canopy {merge.canopy!r} is merged into the body it sits on, {merge.parent!r}"
        f"{together}: the solvers see one body, the envelope of both, so only the canopy's "
        f"visible part counts (maintainer 2026-11-05). {merge.merged_stations} stations are "
        f"refitted to sections of two exponents that keep the envelope's area (AeroSandbox then "
        f"takes the equivalent symmetric section of each, as for fuselage_section_equivalent); "
        f"the wetted area grows by {merge.wetted_area_added:.6g} m^2 instead of the canopy's "
        f"{merge.canopy_wetted_area:.6g} m^2. The stored geometry is unchanged."
    )
    detail: dict[str, JsonValue] = {
        "canopy": merge.canopy,
        "parent": merge.parent,
        "canopies_on_parent": list(merge.canopies_on_parent),
        "merged_stations": merge.merged_stations,
        "canopy_wetted_area_m2": merge.canopy_wetted_area,
        "visible_wetted_area_added_m2": merge.wetted_area_added,
        "area_max_deviation": merge.area_deviation,
        "perimeter_max_deviation": merge.perimeter_deviation,
    }
    return _warning("canopy_merged_into_fuselage", "airplane", message, detail)


def _axis_notice(found: AxisStraightening) -> KernelWarning:
    """Declare that AeroBuildup sees a body on its straight axis (#1358, ADR 0020).

    Read from the one producer of the AeroBuildup bodies (:func:`aerobuildup_bodies`, ADR 0022).
    """
    message = (
        f"AeroBuildup sees the body {found.fuselage!r} with its {found.sections} section centres "
        f"placed in height on the least-squares line through them (maintainer 2026-11-07): "
        f"AeroBuildup takes each segment's axis from two consecutive centres, so a step of the "
        f"centre would be a steeply inclined segment with crossflow drag at an angle of attack of "
        f"0. The largest shift is {found.largest_shift:.6g} m, at section {found.section_index} "
        f"(x = {found.x:.6g} m). Sections, wetted area and volume are unchanged; a real curvature "
        "of the axis is lost. AVL and the stored geometry keep the true centres."
    )
    detail: dict[str, JsonValue] = {
        "fuselage": found.fuselage,
        "sections": found.sections,
        "largest_shift_m": found.largest_shift,
        "section_index": found.section_index,
        "x_m": found.x,
    }
    return _warning("fuselage_axis_straightened", "airplane", message, detail)


def _spinner_warnings(merge: SpinnerMerge) -> list[KernelWarning]:
    """Declare that a spinner is merged into the body it sits on (#1375, ADR 0020)."""
    where = "ahead of" if merge.end == "front" else "behind"
    message = (
        f"The spinner {merge.spinner!r} is merged into the body it sits on, {merge.parent!r}: the "
        f"solvers see one body whose {merge.end} end is the spinner, {where} the parent, so the "
        f"wetted area includes the spinner's {merge.spinner_wetted_area:.6g} m^2. "
        f"{merge.merged_stations} stations come from the spinner, the joint enveloped as for a "
        "canopy. The stored geometry is unchanged."
    )
    detail: dict[str, JsonValue] = {
        "spinner": merge.spinner,
        "parent": merge.parent,
        "end": merge.end,
        "merged_stations": merge.merged_stations,
        "spinner_wetted_area_m2": merge.spinner_wetted_area,
    }
    warnings = [_warning("spinner_merged_into_body", "airplane", message, detail)]
    if merge.clamped_exponents:
        message = (
            f"Merging the spinner {merge.spinner!r} into {merge.parent!r}: "
            f"{merge.clamped_exponents} refitted exponents at the joint lie outside the search "
            "bracket and are clamped to it, so the joint section's area differs from the "
            "envelope's."
        )
        detail = {
            "spinner": merge.spinner,
            "parent": merge.parent,
            "clamped_exponents": merge.clamped_exponents,
        }
        warnings.append(_warning("spinner_merge_exponent_clamped", "airplane", message, detail))
    return warnings


def _merge_warnings(airplane: geometry.AirplaneGeometry) -> list[KernelWarning]:
    """The declarations of the canopy and the spinner merge, canopies first.

    Read from the one producer of the solver bodies (:func:`merged_bodies`, ADR 0022): the
    solvers see what is declared here.
    """
    merged = merged_bodies(airplane)
    warnings = _canopy_merge_warnings(merged)
    for merge in merged.spinners:
        warnings += _spinner_warnings(merge)
    return warnings


def _canopy_merge_warnings(merged: SolverBodies) -> list[KernelWarning]:
    """The declarations of the canopy merge: one notice per canopy, warnings for its caveats."""
    warnings: list[KernelWarning] = []
    for merge in merged.merges:
        warnings.append(_canopy_notice(merge))
        if merge.clamped_exponents:
            message = (
                f"Merging the canopy {merge.canopy!r} into {merge.parent!r}: "
                f"{merge.clamped_exponents} refitted exponents lie outside the search bracket and "
                f"are clamped to it, so the merged sections' area differs from the envelope's by "
                f"up to {merge.area_deviation:.3g} (relative)."
            )
            detail: dict[str, JsonValue] = {
                "canopy": merge.canopy,
                "parent": merge.parent,
                "clamped_exponents": merge.clamped_exponents,
                "area_max_deviation": merge.area_deviation,
            }
            warnings.append(_warning("canopy_merge_exponent_clamped", "airplane", message, detail))
        if merge.off_centre:
            message = (
                f"The canopy {merge.canopy!r} is not centred on {merge.parent!r} (up to "
                f"{merge.off_centre:.6g} m off in y); the merged body stays on its parent's y, so "
                "the canopy counts with its offset on both sides and the body grows wider than it "
                "is."
            )
            detail = {
                "canopy": merge.canopy,
                "parent": merge.parent,
                "off_centre_m": merge.off_centre,
            }
            warnings.append(_warning("canopy_off_centre", "airplane", message, detail))
    return warnings


def validate_aircraft(aircraft: AircraftInput, rules: Rules | None = None) -> Validation:
    """Report every physically inadmissible value of an aircraft input, and the input's caveats.

    Pure and I/O free; collects all findings instead of stopping at the first. Empty ``errors``
    means the input is admissible. Findings follow the document, then ``values`` by slug.
    ``values`` are checked for finiteness only: their admissibility comes from the canon model.

    The thresholds of the rules come from the canon (``rules.yaml``) through ``rules``, with the
    caller's ``rule_overrides``; the geometry rules run here, once, on every path.

    Args:
        aircraft: The parsed input; geometry in metres and degrees, ``values`` in canon units.
        rules: The thresholds of the call; the shipped canon's with the aircraft's overrides if
            omitted.

    Returns:
        The ``invalid_input`` errors (each with the dotted ``input_path`` of the offending
        value) and the warnings about the input.
    """
    if rules is None:
        from aero_kernel.build import shipped_build  # build imports this module

        rules = Rules(shipped_build().model, aircraft.rule_overrides)
    airplane = aircraft.airplane
    errors = _non_finite(airplane, "airplane", skip=frozenset({"wings", "fuselages"}))
    errors += _wing_findings(airplane.wings or {}, rules)
    errors += _fuselage_findings(airplane.fuselages or {}, rules)
    errors += _attachment_findings(airplane.fuselages or {}, rules)
    errors += _component_findings(aircraft.components, rules)
    for slug in sorted(aircraft.values):
        errors += _non_finite(aircraft.values[slug], _values_path(slug))
    warnings = (
        _mass_warnings(aircraft)
        + _deflection_warnings(airplane.wings or {})
        + _fuselage_section_warnings(airplane.fuselages or {})
    )
    if not errors:  # the merge and the straight axis read an admissible geometry only
        warnings += _merge_warnings(airplane)
        warnings += [_axis_notice(found) for found in aerobuildup_bodies(airplane).straightenings]
    logger.debug("validation done: %d errors, %d warnings", len(errors), len(warnings))
    return Validation(errors=tuple(errors), warnings=tuple(warnings))


def validate_request(request: ComputeRequest) -> tuple[KernelError, ...]:
    """Report an inadmissible time budget of the request (ch. 8.10).

    Args:
        request: The parsed request.

    Returns:
        ``non_finite_number`` or ``non_positive_value`` at ``request.time_budget_s``; empty if the
        budget is absent or a positive finite number.
    """
    budget = request.time_budget_s
    path = "request.time_budget_s"
    errors: list[KernelError] = []
    if budget is None:
        return tuple(errors)
    if not math.isfinite(budget):
        errors.append(
            _finding(
                "non_finite_number",
                path,
                f"Value at {path} is {budget}; it must be a finite number.",
                "Give a finite budget in seconds, or leave it out for none.",
                budget,
            )
        )
    elif budget <= 0:
        errors.append(
            _finding(
                "non_positive_value",
                path,
                f"Value at {path} is {budget} s; it must be > 0.",
                "Give a positive budget in seconds, or leave it out for none.",
                budget,
            )
        )
    return tuple(errors)


def validate_values(values: Mapping[str, float], model: CanonModel) -> tuple[KernelError, ...]:
    """Check the supplied ``values`` against the canon model (ch. 8.11).

    A slug must name a quantity of the model (``unknown_quantity``) that the caller supplies: a
    scalar of role ``input`` or ``target`` (``not_an_input``), and a quantity the canon declares
    ``positive`` must be > 0 (``non_positive_value``) and a quantity with ``at_most`` must not
    exceed it (``value_above_maximum``). Non-finite numbers are
    :func:`validate_aircraft`'s finding and not reported twice. The admissibility comes from the
    model; no slug is named here.

    Args:
        values: Value per canon slug (a bare slug means ``calc:``), in the canon's unit.
        model: The canon model.

    Returns:
        The ``invalid_input`` errors, by slug, each with ``input_path`` ``values.<slug>``.
    """
    errors: list[KernelError] = []
    for slug in sorted(values):
        path = _values_path(slug)
        quantity = model.quantity(slug)
        if quantity is None:
            errors.append(
                _finding(
                    "unknown_quantity",
                    path,
                    f"{slug} is not a quantity of the canon.",
                    "Use the slug of a canon input or target quantity.",
                )
            )
        elif quantity.role not in ("input", "target"):
            errors.append(
                _finding(
                    "not_an_input",
                    path,
                    f"`{slug}` is computed by the kernel; values cannot override it.",
                    f"Remove `{slug}` from the values; request it as a quantity instead.",
                )
            )
        elif quantity.type == "airplane":
            errors.append(
                _finding(
                    "not_an_input",
                    path,
                    f"`{slug}` is given as AircraftInput.airplane, not in values.",
                    f"Remove `{slug}` from the values and pass the geometry as the airplane.",
                )
            )
        elif quantity.type == "components":
            errors.append(
                _finding(
                    "not_an_input",
                    path,
                    f"`{slug}` is given as AircraftInput.components, not in values.",
                    f"Remove `{slug}` from the values and push the parts as the components.",
                )
            )
        elif quantity.type != "scalar":
            errors.append(
                _finding(
                    "not_an_input",
                    path,
                    f"`{slug}` is a {quantity.type}, not a number; values hold numbers only.",
                    f"Remove `{slug}` from the values.",
                )
            )
        elif quantity.positive:
            errors += _not_positive(
                values[slug],
                path,
                "non_positive_value",
                f"Value of {slug}",
                quantity.unit,
                f"Give {slug} a value > 0.",
            )
        if quantity is not None and quantity.at_most is not None:
            errors += _above_maximum(values[slug], quantity.at_most, path, slug, quantity.unit)
    return tuple(errors)
