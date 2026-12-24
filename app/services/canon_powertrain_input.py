"""The fitted motor, battery and propeller of a stored aeroplane as the kernel's components.

gh-1535 / gh-1543, format version 5 step 2. The parts come from the aeroplane's installations (the
``cots`` nodes of its component tree that carry a ``selection_source``, step 1) and their library
components. They are written as the kernel's components contract ``schema_version`` 3
(``aero_kernel/components.py``), name for name; a field the contract does not have (``pitch_in``,
``blades``, ``lead_exit``, catalogue bookkeeping) is not pushed, and nothing is filled in.

What the kernel cannot express is not pushed, and the omission is declared (ADR 0020):

- The contract holds **one** motor, **one** battery and **one** propeller. Several installations of
  one of these kinds, or one with ``quantity`` > 1 (twin motors, packs in parallel or series), are
  not pushed; the quantities that read the part then answer ``missing_input`` instead of a number
  computed for a single part.
- A part the contract refuses (a required field such as ``kv_rpm_per_volt`` absent, a chemistry
  outside the contract's list) is not pushed either; the warning carries the contract's message.

The propeller's performance table is the installation's ``specs.table`` when given. Otherwise the
instance's propeller polars are searched by two exact keys, never by a nearest diameter:

1. the library component's ``model_ref``, the link the application's propeller components share
   with their polar (``prop_component_seed``, ``component_service._resolve_polar_id``);
2. the part's name equal to the name of exactly one polar (``propeller_polars.name``, e.g.
   ``APC 10x5``; documented in AIRPLANE-GEOMETRY.md section 10.6).

A polar whose diameter differs from the part's ``diameter_in`` is not used. Without a table the
propeller is pushed without one, and the kernel answers ``missing_input`` naming
``components.propeller.table``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from aero_kernel.components import Battery, Motor, Propeller
from pydantic import BaseModel
from pydantic import ValidationError as PydanticValidationError
from sqlalchemy.orm import Session

from app.models.component import ComponentModel
from app.models.component_tree import ComponentTreeNodeModel
from app.models.prop_polar import PropellerPolarModel, PropellerPolarSampleModel
from app.schemas.design_warning import DesignWarning

# Part of the kernel's components -> (library component type, the contract's model).
PARTS: dict[str, tuple[str, type[BaseModel]]] = {
    "motor": ("brushless_motor", Motor),
    "battery": ("battery", Battery),
    "propeller": ("propeller", Propeller),
}
_PART_OF_TYPE = {component_type: part for part, (component_type, _) in PARTS.items()}


@dataclass
class Powertrain:
    """The parts to push, by the contract's name, and the declared warnings about them."""

    parts: dict[str, dict[str, Any]] = field(default_factory=dict)
    warnings: list[DesignWarning] = field(default_factory=list)


@dataclass(frozen=True)
class _Installed:
    name: str
    quantity: int
    component: ComponentModel


def _installations(db: Session, aeroplane_uuid: str) -> dict[str, list[_Installed]]:
    """The installations of the aeroplane that are a motor, battery or propeller, by part."""
    rows = (
        db.query(ComponentTreeNodeModel, ComponentModel)
        .join(ComponentModel, ComponentModel.id == ComponentTreeNodeModel.component_id)
        .filter(
            ComponentTreeNodeModel.aeroplane_id == aeroplane_uuid,
            ComponentTreeNodeModel.node_type == "cots",
            ComponentTreeNodeModel.selection_source.isnot(None),
            ComponentModel.component_type.in_(list(_PART_OF_TYPE)),
        )
        .order_by(ComponentTreeNodeModel.id)
        .all()
    )
    found: dict[str, list[_Installed]] = {}
    for node, component in rows:
        found.setdefault(_PART_OF_TYPE[component.component_type], []).append(
            _Installed(name=node.name, quantity=node.quantity or 1, component=component)
        )
    return found


def _contract_fields(part: str, specs: dict[str, Any]) -> dict[str, Any]:
    """The spec fields the contract has for this part, name for name; absent values stay absent."""
    model = PARTS[part][1]
    return {
        key: value
        for key, value in specs.items()
        if key in model.model_fields and key != "table" and value is not None
    }


def _warning(
    code: str, severity: str, category: str, message: str, **context: Any
) -> DesignWarning:
    return DesignWarning(
        code=code, severity=severity, category=category, message=message, context=context
    )


def _not_expressible(part: str, installed: list[_Installed]) -> DesignWarning:
    names = [i.name for i in installed]
    if len(installed) > 1:
        what = f"{len(installed)} installations of kind {part}: {', '.join(names)}"
    else:
        what = f"the installation {names[0]!r} with quantity {installed[0].quantity}"
    return _warning(
        "powertrain_part_not_expressible",
        "warning",
        "input_missing",
        f"The aircraft has {what}. The calculation core holds exactly one {part}, so no {part} "
        f"is given to it: quantities that need the {part} answer missing_input instead of a "
        f"number computed for a single {part}.",
        part=part,
        installations=names,
        quantities=[i.quantity for i in installed],
    )


def _refused(part: str, installed: _Installed, exc: PydanticValidationError) -> DesignWarning:
    problems = "; ".join(
        f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}"
        for e in exc.errors(include_url=False, include_context=False)
    )
    return _warning(
        "powertrain_part_incomplete",
        "warning",
        "input_missing",
        f"The {part} of the installation {installed.name!r} (part {installed.component.name!r}) "
        f"is not given to the calculation core: {problems}. Quantities that need the {part} "
        "answer missing_input.",
        part=part,
        installation=installed.name,
        part_name=installed.component.name,
    )


def _polar(db: Session, component: ComponentModel) -> tuple[PropellerPolarModel, str] | None:
    """The instance's polar of a propeller component by an exact key, and the key, or ``None``."""
    if component.model_ref:
        linked = (
            db.query(PropellerPolarModel)
            .filter(PropellerPolarModel.model_ref == component.model_ref)
            .first()
        )
        if linked is not None:
            return linked, f"model_ref {component.model_ref!r}"
    named = db.query(PropellerPolarModel).filter(PropellerPolarModel.name == component.name).all()
    if len(named) == 1:
        return named[0], f"name {component.name!r}"
    return None


def _table(db: Session, polar: PropellerPolarModel) -> dict[str, Any] | None:
    """Every rpm block of a polar as the contract's table, ``j`` increasing; ``None`` if empty."""
    samples = (
        db.query(PropellerPolarSampleModel)
        .filter(PropellerPolarSampleModel.propeller_id == polar.id)
        .order_by(PropellerPolarSampleModel.rpm, PropellerPolarSampleModel.J)
        .all()
    )
    blocks: dict[float, dict[str, list[float]]] = {}
    for sample in samples:
        block = blocks.setdefault(float(sample.rpm), {"j": [], "ct": [], "cp": []})
        block["j"].append(sample.J)
        block["ct"].append(sample.Ct)
        block["cp"].append(sample.Cp)
    if not blocks:
        return None
    return {"blocks": [{"rpm": rpm, **columns} for rpm, columns in blocks.items()]}


def _library_table(
    db: Session, installed: _Installed, diameter_in: Any
) -> tuple[dict[str, Any] | None, DesignWarning]:
    """The library's table for a propeller without one, with the warning that declares the outcome."""
    component = installed.component
    found = _polar(db, component)
    if found is not None:
        polar, key = found
        if diameter_in is not None and polar.diameter_in != diameter_in:
            return None, _warning(
                "propeller_table_diameter_mismatch",
                "warning",
                "input_missing",
                f"The propeller {component.name!r} of the installation {installed.name!r} has no "
                f"table, and the library's polar {polar.name!r} found by {key} has the diameter "
                f"{polar.diameter_in} in, not {diameter_in} in; it is not used. Quantities that "
                "need the propeller table answer missing_input.",
                installation=installed.name,
                part_name=component.name,
                polar=polar.name,
            )
        table = _table(db, polar)
        if table is not None:
            return table, _warning(
                "propeller_table_from_library",
                "notice",
                "substituted_assumption",
                f"The propeller {component.name!r} of the installation {installed.name!r} has no "
                f"table; the library's measured polar {polar.name!r} ({polar.manufacturer}, "
                f"{len(table['blocks'])} rpm blocks) is used, found by {key}.",
                installation=installed.name,
                part_name=component.name,
                polar=polar.name,
                key=key,
            )
    return None, _warning(
        "propeller_table_not_found",
        "warning",
        "input_missing",
        f"The propeller {component.name!r} of the installation {installed.name!r} has no table, "
        "and the library has no polar linked to it or named exactly like it. It is given without "
        "a table; quantities that need the table answer missing_input. Add specs.table, or name "
        "the part like a polar of the library.",
        installation=installed.name,
        part_name=component.name,
    )


def _part(
    db: Session, part: str, installed: _Installed
) -> tuple[dict[str, Any], list[DesignWarning]]:
    """The contract's fields of one installed part and the warnings about it."""
    component = installed.component
    specs = component.specs or {}
    data = _contract_fields(part, specs)
    warnings: list[DesignWarning] = []
    if part == "battery" and component.mass_g is not None:
        data["mass_g"] = component.mass_g
    if part == "propeller":
        table = specs.get("table")
        if table is None:
            table, notice = _library_table(db, installed, specs.get("diameter_in"))
            warnings.append(notice)
        if table is not None:
            data["table"] = table
    return data, warnings


def powertrain(db: Session, aeroplane_uuid: Any) -> Powertrain:
    """The motor, battery and propeller of a stored aeroplane for the kernel's components.

    Args:
        db: The session.
        aeroplane_uuid: The aeroplane's id.

    Returns:
        The parts that can be pushed, by the contract's name, and the declared warnings. An
        aeroplane without such installations gives no parts and no warnings.
    """
    out = Powertrain()
    for part, installed in _installations(db, str(aeroplane_uuid)).items():
        if len(installed) > 1 or installed[0].quantity > 1:
            out.warnings.append(_not_expressible(part, installed))
            continue
        data, warnings = _part(db, part, installed[0])
        try:
            PARTS[part][1].model_validate(data)
        except PydanticValidationError as exc:
            out.warnings.append(_refused(part, installed[0], exc))
            continue
        out.warnings += warnings
        out.parts[part] = data
    return out
