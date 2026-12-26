"""The balance query of the agent MCP: CG of the placed masses against the target (gh-1535, step 3).

Sums every placed installation with a mass (mass x quantity, all at the one position) and every
``structure_mass`` entry of a stored aircraft into a total mass and a centre of gravity, and judges
its x against ``design_requirements.cg_target``. Outside the target it gives the shift of the one
``proposed`` battery that brings the CG to the nearest bound and, with a battery stroke and a
ballast position, the CG at the stop and the ballast mass needed there. It reads the stored
geometry document and writes nothing.

**One authority (ADR 0022), for the reviewer.** This is a new producer of an "actual CG from
masses". The store it reads is the document's ``installations`` (the component tree's
installation nodes) plus ``structure_mass`` (``aeroplanes.structure_mass``). The app's weight items
(``mass_cg_service.aggregate_weight_items``, table ``weight_items``) are a separate legacy store
used for a CG comparison only; this module neither reads nor changes them. Nothing else in the app
shows this CG yet.

The main wing's MAC for the distance in % MAC is the canon quantity ``mean-aerodynamic-chord``
(AeroSandbox's ``Wing.mean_aerodynamic_chord()`` in the kernel's GEO adapter), asked through
``canon_service.compute_canon`` exactly as the ``compute`` tool asks it; no second MAC formula.
When the kernel cannot give it, the distance is in mm only and a notice says why (ADR 0020).

The total inertia (format version 8, gh-1587) is computed here and nowhere else (ADR 0022): for
every mass of the sum, a point mass or the CG of an assembly, with r = position - total CG =
(dx, dy, dz)::

    Ixx += m (dy^2 + dz^2)    Iyy += m (dx^2 + dz^2)    Izz += m (dx^2 + dy^2)
    Ixy -= m dx dy            Ixz -= m dx dz            Iyz -= m dy dz

plus, for an assembly whose ``structure_mass`` entry carries ``inertia_kg_m2``, its own six values
added component-wise (its axes are parallel to the aeroplane frame, so no rotation). Installations
are point masses. The sign convention is the tensor's (I_xy = -sum m x y), x aft, y right, z up.
The positions are the ones the reported CG uses (the battery stroke only reports a hypothetical
CG at the stop; it does not move any mass here).

The arithmetic is in small pure functions; x points aft, so a positive shift is aft.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.exceptions import ServiceException
from app.schemas.agent_interface import (
    AgentBalance,
    AgentBalanceInertia,
    AgentBalanceMass,
    AgentBalanceResult,
    AgentBalanceMissing,
    AgentBallast,
    AgentBatteryShift,
    AgentCgJudgement,
    AgentMassComparison,
    AgentMessage,
)
from app.schemas.canon import CanonAeroplaneRef, CanonComputeRequest
from app.services import agent_interface_service, canon_service, structure_mass_document_service
from app.services.agent_interface_service import AgentInterfaceError

MAC_SLUG = "mean-aerodynamic-chord"

# Ballast placed within this distance of the bound (1 micrometre) has no lever on it.
_ZERO_LEVER_M = 1e-6

Vector = tuple[float, float, float]

_NEAREST_BOUND = "the nearest bound"


@dataclass(frozen=True)
class MassPoint:
    """One mass of the sum: a placed installation (mass x quantity) or a structure entry."""

    name: str
    kind: Literal["installation", "structure"]
    mass_kg: float
    position_m: Vector
    # The assembly's own tensor (ixx, iyy, izz, ixy, ixz, iyz) about position_m, kg*m^2; ``None``
    # for a point mass.
    own_inertia_kg_m2: tuple[float, float, float, float, float, float] | None = None


@dataclass(frozen=True)
class InertiaTensor:
    """A symmetric inertia tensor in kg*m^2; products of inertia are the tensor entries."""

    ixx: float
    iyy: float
    izz: float
    ixy: float
    ixz: float
    iyz: float


@dataclass(frozen=True)
class MacValue:
    """The main wing's MAC in metres, or ``None`` with the reason it is not available."""

    mac_m: float | None
    note: str | None


# --- the pure arithmetic -------------------------------------------------------------------------


def _vector(values: Any) -> Vector:
    return (float(values[0]), float(values[1]), float(values[2]))


def _installation_points(
    document: dict[str, Any],
) -> tuple[list[MassPoint], list[str], list[str]]:
    points: list[MassPoint] = []
    unplaced: list[str] = []
    without_mass: list[str] = []
    for entry in document.get("installations") or []:
        name = entry["name"]
        position, mass = entry.get("position_m"), entry.get("mass_kg")
        if position is None:
            unplaced.append(name)
        if mass is None:
            without_mass.append(name)
        if position is not None and mass is not None:
            total = float(mass) * int(entry.get("quantity", 1))
            points.append(MassPoint(name, "installation", total, _vector(position)))
    return points, unplaced, without_mass


def _structure_name(entry: dict[str, Any]) -> str:
    device = entry.get("device")
    return entry["attached_to"] if device is None else f"{entry['attached_to']}.{device}"


def _own_inertia(entry: dict[str, Any]) -> tuple[float, ...] | None:
    tensor = entry.get(structure_mass_document_service.INERTIA_KEY)
    if tensor is None:
        return None
    return tuple(float(tensor[name]) for name in structure_mass_document_service.INERTIA_FIELDS)


def mass_points(document: dict[str, Any]) -> tuple[list[MassPoint], list[str], list[str]]:
    """The masses of a document's sum, and the installations left out.

    Returns:
        The mass points (installations first, in document order, then the structure entries),
        the names of the installations without a position and of those without a mass.
    """
    points, unplaced, without_mass = _installation_points(document)
    for _index, entry in structure_mass_document_service.entries(document):
        points.append(
            MassPoint(
                _structure_name(entry),
                "structure",
                float(entry["mass_kg"]),
                _vector(entry["cg_m"]),
                _own_inertia(entry),
            )
        )
    return points, unplaced, without_mass


def structures_missing(document: dict[str, Any]) -> list[str]:
    """The keys of the wings and fuselage bodies without their own ``structure_mass`` entry.

    An entry with a ``device`` is that control surface alone, so it does not cover the wing.
    """
    covered = {
        entry.get("attached_to")
        for _index, entry in structure_mass_document_service.entries(document)
        if entry.get("device") is None
    }
    keys = list(document.get("wings") or {}) + list(document.get("fuselages") or {})
    return [key for key in keys if key not in covered]


def centre_of_gravity(points: Sequence[MassPoint]) -> tuple[float, Vector | None]:
    """The total mass in kg and the mass-weighted centre in m, ``None`` when there is no mass."""
    total = sum(p.mass_kg for p in points)
    if not points or total <= 0.0:
        return total, None
    moments = [sum(p.mass_kg * p.position_m[axis] for p in points) for axis in range(3)]
    return total, (moments[0] / total, moments[1] / total, moments[2] / total)


def _parallel_axis(point: MassPoint, centre: Vector) -> InertiaTensor:
    """One mass about ``centre``: the parallel-axis terms plus the mass's own tensor, if any."""
    dx, dy, dz = (point.position_m[axis] - centre[axis] for axis in range(3))
    m = point.mass_kg
    own = point.own_inertia_kg_m2 or (0.0,) * 6
    return InertiaTensor(
        ixx=m * (dy * dy + dz * dz) + own[0],
        iyy=m * (dx * dx + dz * dz) + own[1],
        izz=m * (dx * dx + dy * dy) + own[2],
        ixy=-m * dx * dy + own[3],
        ixz=-m * dx * dz + own[4],
        iyz=-m * dy * dz + own[5],
    )


def inertia_about(centre: Vector, points: Sequence[MassPoint]) -> InertiaTensor:
    """The total inertia tensor of ``points`` about ``centre``, kg*m^2, axes of the aeroplane frame.

    For each mass with r = position - centre: Ixx = m (ry^2 + rz^2), Iyy = m (rx^2 + rz^2),
    Izz = m (rx^2 + ry^2), Ixy = -m rx ry, Ixz = -m rx rz, Iyz = -m ry rz, plus the mass's own
    tensor about its position when it has one (parallel axes, no rotation).
    """
    parts = [_parallel_axis(point, centre) for point in points]
    return InertiaTensor(
        ixx=sum(t.ixx for t in parts),
        iyy=sum(t.iyy for t in parts),
        izz=sum(t.izz for t in parts),
        ixy=sum(t.ixy for t in parts),
        ixz=sum(t.ixz for t in parts),
        iyz=sum(t.iyz for t in parts),
    )


def _inertia_answer(
    points: Sequence[MassPoint], total: float, cg: Vector | None, complete: bool
) -> AgentBalanceInertia | None:
    if cg is None:
        return None
    tensor = inertia_about(cg, points)
    own_mass = sum(p.mass_kg for p in points if p.own_inertia_kg_m2 is not None)
    return AgentBalanceInertia(
        ixx=tensor.ixx,
        iyy=tensor.iyy,
        izz=tensor.izz,
        ixy=tensor.ixy,
        ixz=tensor.ixz,
        iyz=tensor.iyz,
        reference_cg_m=list(cg),
        complete=complete,
        point_mass_only=[p.name for p in points if p.own_inertia_kg_m2 is None],
        own_tensor_mass_fraction=own_mass / total,
    )


def target_shift(x_cg: float, x_forward: float, x_aft: float) -> float:
    """The shift of the CG along x to the nearest bound of the target, m; positive aft, 0 inside."""
    if x_cg < x_forward:
        return x_forward - x_cg
    if x_cg > x_aft:
        return x_aft - x_cg
    return 0.0


def battery_shift(cg_shift: float, total_mass: float, battery_mass: float) -> float:
    """The battery shift that moves the CG by ``cg_shift``: dx = shift * m_total / m_battery."""
    return cg_shift * total_mass / battery_mass


def stroke_limited_shift(required: float, stroke: tuple[float, float]) -> tuple[bool, float]:
    """Whether the stroke [forward, aft] allows the shift, and the shift it allows (positive aft)."""
    forward, aft = stroke
    if required >= 0.0:
        return required <= aft, min(required, aft)
    return -required <= forward, max(required, -forward)


def cg_after_move(x_cg: float, total_mass: float, moved_mass: float, dx: float) -> float:
    """The CG along x after moving ``moved_mass`` (part of ``total_mass``) by ``dx``."""
    return x_cg + moved_mass * dx / total_mass


def ballast_mass(
    x_cg: float, total_mass: float, x_target: float, x_ballast: float
) -> tuple[float | None, Literal["wrong_side", "zero_lever"] | None]:
    """The ballast at ``x_ballast`` that brings the CG to ``x_target``.

    (m_total x_cg + m x_b) / (m_total + m) = x_t gives m = m_total (x_t - x_cg) / (x_b - x_t).

    Returns:
        The mass in kg and ``None``, or ``None`` and why ballast there cannot reach the target:
        ``zero_lever`` at the bound itself, ``wrong_side`` on the same side as the CG.
    """
    lever = x_ballast - x_target
    if abs(lever) < _ZERO_LEVER_M:
        return None, "zero_lever"
    mass = total_mass * (x_target - x_cg) / lever
    if mass <= 0.0:
        return None, "wrong_side"
    return mass, None


# --- input checks --------------------------------------------------------------------------------


def checked_stroke(stroke: Sequence[float] | None) -> tuple[float, float] | None:
    """``battery_stroke_m`` as a pair, or an error the agent can act on."""
    if stroke is None:
        return None
    values = list(stroke)
    if len(values) != 2 or not all(math.isfinite(v) and v >= 0.0 for v in values):
        raise AgentInterfaceError(
            f"battery_stroke_m must be [forward, aft]: two numbers >= 0 in metres, the travel "
            f"from the battery's present position; got {values}."
        )
    return values[0], values[1]


def checked_ballast_x(ballast_x: float | None) -> float | None:
    """``ballast_x_m`` as given, or an error the agent can act on."""
    if ballast_x is not None and not math.isfinite(ballast_x):
        raise AgentInterfaceError(
            f"ballast_x_m must be a finite x in metres (aeroplane frame); got {ballast_x}."
        )
    return ballast_x


# --- the answer ----------------------------------------------------------------------------------


def _completeness(missing: AgentBalanceMissing) -> tuple[bool, str]:
    parts = []
    if missing.unplaced_installations:
        parts.append(
            f"installations without a position ({', '.join(missing.unplaced_installations)})"
        )
    if missing.installations_without_mass:
        parts.append(
            f"installations without a mass ({', '.join(missing.installations_without_mass)})"
        )
    if missing.structures_without_mass:
        parts.append(
            "the airframe mass of "
            + ", ".join(missing.structures_without_mass)
            + " (no structure_mass entry)"
        )
    if not parts:
        return True, (
            "Complete: every installation is placed and has a mass, and every wing and fuselage "
            "body has a structure_mass entry."
        )
    return False, (
        "Incomplete: the sum leaves out " + "; ".join(parts) + ". The centre of gravity, the "
        "target comparison and the battery shift below are those of the listed masses only, not "
        "the aircraft's."
    )


def _mass_comparison(document: dict[str, Any], summed: float) -> AgentMassComparison:
    stated = document.get("total_mass_kg")
    if stated is None:
        return AgentMassComparison(
            summed_mass_kg=summed,
            stated_total_mass_kg=None,
            difference_kg=None,
            difference_percent=None,
            message="The aircraft has no total_mass_kg; there is nothing to compare the sum with.",
        )
    difference = summed - stated
    percent = difference / stated * 100.0 if stated > 0.0 else None
    return AgentMassComparison(
        summed_mass_kg=summed,
        stated_total_mass_kg=stated,
        difference_kg=difference,
        difference_percent=percent,
        message=f"The sum is {summed:.4g} kg, total_mass_kg is {stated:.4g} kg: "
        f"difference {difference:+.4g} kg (summed - stated).",
    )


def _target(document: dict[str, Any]) -> dict[str, Any] | None:
    requirements = document.get("design_requirements") or {}
    return requirements.get("cg_target")


def is_outside_target(document: dict[str, Any], cg: Vector | None) -> bool:
    """Whether a CG exists and its x lies outside the document's ``cg_target``."""
    target = _target(document)
    if cg is None or target is None:
        return False
    return not target["x_forward_m"] <= cg[0] <= target["x_aft_m"]


def _judgement(
    document: dict[str, Any], cg: Vector | None, mac: MacValue, notices: list[AgentMessage]
) -> AgentCgJudgement:
    target = _target(document)
    if target is None:
        notices.append(
            AgentMessage(
                code="notice:no_cg_target",
                message="The aircraft has no design_requirements.cg_target; the centre of "
                "gravity is given without a judgement.",
            )
        )
        return AgentCgJudgement(status="no_target", message="No cg_target is set.")
    bounds = {
        "x_forward_m": target["x_forward_m"],
        "x_aft_m": target["x_aft_m"],
        "source": target.get("source"),
    }
    if cg is None:
        return AgentCgJudgement(
            status="no_masses", message="No placed mass: there is no centre of gravity.", **bounds
        )
    shift = target_shift(cg[0], target["x_forward_m"], target["x_aft_m"])
    if not is_outside_target(document, cg):
        return AgentCgJudgement(
            status="inside", message="The centre of gravity lies inside the target.", **bounds
        )
    status = "forward_of_target" if shift > 0.0 else "aft_of_target"
    percent = None if mac.mac_m is None else shift / mac.mac_m * 100.0
    if mac.mac_m is None:
        notices.append(
            AgentMessage(
                code="notice:mac_unavailable",
                message="The main wing's mean aerodynamic chord is not available, so the "
                f"distance is given in mm only: {mac.note}",
            )
        )
    side = "aft" if shift > 0.0 else "forward"
    return AgentCgJudgement(
        status=status,
        nearest_bound_m=target["x_forward_m"] if shift > 0.0 else target["x_aft_m"],
        shift_to_target_mm=shift * 1000.0,
        shift_to_target_percent_mac=percent,
        mac_m=mac.mac_m,
        message=f"The centre of gravity must move {abs(shift) * 1000.0:.1f} mm {side} to reach "
        "the nearest bound.",
        **bounds,
    )


def _battery(document: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    """The one battery a shift may move, or why there is none."""
    batteries = [e for e in document.get("installations") or [] if e.get("kind") == "battery"]
    if not batteries:
        return None, "The aircraft has no battery installation, so no battery shift is proposed."
    if len(batteries) > 1:
        names = ", ".join(e["name"] for e in batteries)
        return None, (
            f"The aircraft has {len(batteries)} batteries ({names}); a shift is proposed only "
            "for exactly one."
        )
    battery = batteries[0]
    placement = battery.get("placement")
    if placement is None:
        return None, f"The battery {battery['name']!r} is not placed, so it cannot be shifted."
    if placement["status"] != "proposed":
        return None, (
            f"The battery {battery['name']!r} is placed {placement['status']}; only a proposed "
            "placement may be moved."
        )
    if battery.get("mass_kg") is None:
        return None, f"The battery {battery['name']!r} has no mass, so no shift can be computed."
    return battery, None


def _ballast(
    x_stop: float, total: float, x_target: float, x_ballast: float, goal: str
) -> AgentBallast:
    mass, reason = ballast_mass(x_stop, total, x_target, x_ballast)
    if reason == "zero_lever":
        message = (
            f"Ballast at x = {x_ballast} m sits at the bound itself and has no lever on it; it "
            "cannot bring the centre of gravity there."
        )
    elif reason == "wrong_side":
        message = (
            f"Ballast at x = {x_ballast} m is on the wrong side of the target: it would move the "
            "centre of gravity away from the bound. Place it beyond the bound."
        )
    else:
        message = (
            f"{mass:.4g} kg of ballast at x = {x_ballast} m brings the centre of gravity to {goal}."
        )
    return AgentBallast(x_m=x_ballast, reachable=mass is not None, mass_kg=mass, message=message)


def _stroke_outcome(
    shift: AgentBatteryShift,
    cg: Vector,
    total: float,
    x_target: float,
    stroke: tuple[float, float],
    ballast_x: float | None,
    goal: str,
) -> None:
    """Fill in what the stroke allows and, when it falls short, the CG at the stop and ballast."""
    required = shift.required_shift_m or 0.0
    battery_mass = shift.battery_mass_kg or 0.0
    sufficient, allowed = stroke_limited_shift(required, stroke)
    shift.stroke_m = [stroke[0], stroke[1]]
    shift.stroke_sufficient = sufficient
    if sufficient:
        shift.message += " The stroke allows it."
        return
    x_stop = cg_after_move(cg[0], total, battery_mass, allowed)
    shift.shift_at_stop_m = allowed
    shift.cg_at_stop_m = [x_stop, cg[1], cg[2]]
    shift.message += (
        f" The stroke allows {allowed:+.4g} m only; with the battery at the stop the centre of "
        f"gravity is at x = {x_stop:.4g} m."
    )
    if ballast_x is not None:
        shift.ballast = _ballast(x_stop, total, x_target, ballast_x, goal)


def _battery_shift(
    document: dict[str, Any],
    cg: Vector,
    total: float,
    x_target: float,
    stroke: tuple[float, float] | None,
    ballast_x: float | None,
    goal: str = _NEAREST_BOUND,
) -> AgentBatteryShift:
    battery, reason = _battery(document)
    if battery is None:
        return AgentBatteryShift(proposed=False, message=reason or "")
    battery_mass = float(battery["mass_kg"]) * int(battery.get("quantity", 1))
    required = battery_shift(x_target - cg[0], total, battery_mass)
    shift = AgentBatteryShift(
        proposed=True,
        battery=battery["name"],
        battery_mass_kg=battery_mass,
        required_shift_m=required,
        message=f"Moving the battery {battery['name']!r} by {required:+.4g} m along x "
        f"(positive aft) brings the centre of gravity to {goal}.",
    )
    if stroke is not None:
        _stroke_outcome(shift, cg, total, x_target, stroke, ballast_x, goal)
    return shift


def _unused_ballast_notice(
    ballast_x: float | None, shift: AgentBatteryShift | None
) -> AgentMessage | None:
    if ballast_x is None or (shift is not None and shift.ballast is not None):
        return None
    return AgentMessage(
        code="notice:ballast_x_not_used",
        message="ballast_x_m was not used: ballast is computed only when the centre of gravity is "
        "outside the target and the battery_stroke_m given does not allow the battery shift.",
    )


def evaluate(
    document: dict[str, Any],
    stroke: tuple[float, float] | Sequence[float] | None,
    ballast_x: float | None,
    mac: MacValue,
) -> AgentBalanceResult:
    """The balance of a geometry document; pure, the database is not touched."""
    pair = checked_stroke(stroke)
    points, unplaced, without_mass = mass_points(document)
    missing = AgentBalanceMissing(
        unplaced_installations=unplaced,
        installations_without_mass=without_mass,
        structures_without_mass=structures_missing(document),
    )
    complete, sentence = _completeness(missing)
    total, cg = centre_of_gravity(points)
    notices: list[AgentMessage] = []
    judgement = _judgement(document, cg, mac, notices)
    shift = None
    if cg is not None and is_outside_target(document, cg):
        x_target = judgement.nearest_bound_m or 0.0
        shift = _battery_shift(document, cg, total, x_target, pair, ballast_x)
    if (notice := _unused_ballast_notice(ballast_x, shift)) is not None:
        notices.append(notice)
    return AgentBalanceResult(
        complete=complete and cg is not None,
        inertia=_inertia_answer(points, total, cg, complete),
        completeness=sentence,
        missing=missing,
        total_mass_kg=total,
        cg_m=None if cg is None else list(cg),
        masses=[
            AgentBalanceMass(
                name=p.name, kind=p.kind, mass_kg=p.mass_kg, position_m=list(p.position_m)
            )
            for p in points
        ],
        mass_comparison=_mass_comparison(document, total),
        cg_target=judgement,
        battery_shift=shift,
        notices=notices,
    )


def battery_delivery(
    document: dict[str, Any],
    x_target: float,
    stroke: Sequence[float] | None,
    ballast_x: float | None,
) -> AgentBatteryShift | None:
    """What the one proposed battery (and ballast) can deliver of a CG shift to ``x_target``.

    The same arithmetic as the target shift of :func:`evaluate`, aimed at a given x instead of the
    nearest bound of ``cg_target`` (the ``evaluate`` tool's measures, gh-1565). ``None`` when the
    document has no placed mass. The caller decides whether the sum is the aircraft's.
    """
    points, _unplaced, _without_mass = mass_points(document)
    total, cg = centre_of_gravity(points)
    if cg is None:
        return None
    goal = f"x = {x_target:.4g} m"
    pair = checked_stroke(stroke)
    return _battery_shift(document, cg, total, x_target, pair, checked_ballast_x(ballast_x), goal)


async def main_wing_mac(db: Session, aircraft_id: UUID) -> MacValue:
    """The main wing's MAC from the canon quantity ``mean-aerodynamic-chord``, or why not."""
    request = CanonComputeRequest(
        aircraft=CanonAeroplaneRef(aeroplane=aircraft_id), quantities=[MAC_SLUG]
    )
    try:
        response = await canon_service.compute_canon(request, db)
    except ServiceException as exc:
        return MacValue(mac_m=None, note=exc.message)
    result = next((q for q in response.quantities if q.slug == MAC_SLUG), None)
    if result is not None and result.value is not None:
        return MacValue(mac_m=float(result.value), note=None)
    if result is not None and result.error is not None:
        return MacValue(mac_m=None, note=result.error.message)
    return MacValue(mac_m=None, note="the calculation core gave no value for it.")


async def balance(
    db: Session,
    aircraft_id: str,
    battery_stroke_m: Sequence[float] | None = None,
    ballast_x_m: float | None = None,
) -> AgentBalance:
    """The centre of gravity of a stored aircraft's placed masses against its target (read-only).

    Raises:
        AgentInterfaceError: For an unknown aircraft id, an invalid stroke or ballast position.
    """
    stroke = checked_stroke(battery_stroke_m)
    ballast_x = checked_ballast_x(ballast_x_m)
    document, state = agent_interface_service.geometry_state(db, aircraft_id)
    uuid = UUID(aircraft_id)
    points, _unplaced, _without_mass = mass_points(document)
    _total, cg = centre_of_gravity(points)
    mac = MacValue(mac_m=None, note=None)
    if is_outside_target(document, cg):
        mac = await main_wing_mac(db, uuid)
    result = evaluate(document, stroke, ballast_x, mac)
    return AgentBalance(aircraft_id=str(uuid), state=state, **dict(result))
