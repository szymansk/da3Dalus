"""Component Types service: CRUD + specs validation (gh#83).

Seeded types are non-deletable. User-added types are deletable only when
``reference_count=0`` (no components point at them). Specs validation is
tolerant — unknown keys are accepted; known keys are checked against
type/required/min/max/options rules.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.core.exceptions import (
    ConflictError,
    InternalError,
    NotFoundError,
    ValidationError,
)
from app.models.component import ComponentModel
from app.models.component_type import ComponentTypeModel
from app.schemas.component_type import (
    ComponentTypeRead,
    ComponentTypeWrite,
    PropertyDefinition,
)

logger = logging.getLogger(__name__)


def _normalize_schema(raw: Any) -> list[dict[str, Any]]:
    """Tolerantly coerce the `schema_def` column value to a list of dicts.

    The original seed migration (28a13fbeac90) stored schemas as
    ``json.dumps(list)`` — SQLAlchemy's JSON type then json.dumps()ed the
    already-serialised string, producing a double-encoded scalar. On read,
    one layer of unwrapping returns a STRING instead of a list, which
    Pydantic (correctly) rejects. This helper unwraps the remaining layer
    when needed, so existing dev databases don't need to be rebuilt.

    Accepts: list (happy path), string (legacy double-encoded), None.
    """
    if raw is None:
        return []
    if isinstance(raw, list):
        return raw
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            logger.warning("schema_def is non-JSON string; treating as empty list")
            return []
        if isinstance(parsed, list):
            return parsed
        logger.warning(
            "schema_def parsed to %s; treating as empty list",
            type(parsed).__name__,
        )
        return []
    # Unexpected type — coerce to empty to avoid 500s.
    logger.warning("schema_def has unexpected type %s; treating as empty list", type(raw).__name__)
    return []


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #


def _reference_count(db: Session, type_name: str) -> int:
    return db.query(ComponentModel).filter(ComponentModel.component_type == type_name).count()


def _to_schema(db: Session, m: ComponentTypeModel) -> ComponentTypeRead:
    return ComponentTypeRead.model_validate(
        {
            "id": m.id,
            "name": m.name,
            "label": m.label,
            "description": m.description,
            "schema": _normalize_schema(m.schema_def),
            "deletable": m.deletable,
            "reference_count": _reference_count(db, m.name),
            "created_at": m.created_at,
            "updated_at": m.updated_at,
        }
    )


def _get_or_404(db: Session, type_id: int) -> ComponentTypeModel:
    row = db.query(ComponentTypeModel).filter(ComponentTypeModel.id == type_id).first()
    if row is None:
        raise NotFoundError(entity="ComponentType", resource_id=type_id)
    return row


# --------------------------------------------------------------------------- #
# CRUD
# --------------------------------------------------------------------------- #


def list_types(db: Session) -> list[ComponentTypeRead]:
    rows = db.query(ComponentTypeModel).order_by(ComponentTypeModel.label).all()
    return [_to_schema(db, r) for r in rows]


def get_type(db: Session, type_id: int) -> ComponentTypeRead:
    return _to_schema(db, _get_or_404(db, type_id))


def create_type(db: Session, data: ComponentTypeWrite) -> ComponentTypeRead:
    # Uniqueness check (lets us return 409 instead of 500 on integrity error)
    if db.query(ComponentTypeModel).filter(ComponentTypeModel.name == data.name).first():
        raise ConflictError(
            message=f"Type with name '{data.name}' already exists.",
            details={"name": data.name},
        )
    try:
        row = ComponentTypeModel(
            name=data.name,
            label=data.label,
            description=data.description,
            schema_def=[p.model_dump() for p in data.schema],
            deletable=True,  # user-created types are always deletable
        )
        db.add(row)
        db.flush()
        db.refresh(row)
        return _to_schema(db, row)
    except IntegrityError as exc:
        raise ConflictError(message=f"Name conflict: {exc}") from exc
    except SQLAlchemyError as exc:
        logger.error("DB error in create_type: %s", exc)
        raise InternalError(message=f"Database error: {exc}") from exc


def update_type(db: Session, type_id: int, data: ComponentTypeWrite) -> ComponentTypeRead:
    """Update label / description / schema. Name and deletable are immutable."""
    try:
        row = _get_or_404(db, type_id)
        row.label = data.label
        row.description = data.description
        row.schema_def = [p.model_dump() for p in data.schema]
        # name and deletable stay untouched
        db.flush()
        db.refresh(row)
        return _to_schema(db, row)
    except NotFoundError:
        raise
    except SQLAlchemyError as exc:
        logger.error("DB error in update_type: %s", exc)
        raise InternalError(message=f"Database error: {exc}") from exc


def delete_type(db: Session, type_id: int) -> None:
    row = _get_or_404(db, type_id)
    if not row.deletable:
        raise ConflictError(
            message=f"Type '{row.name}' is seeded and cannot be deleted.",
            details={"name": row.name, "reason": "seeded"},
        )
    refs = _reference_count(db, row.name)
    if refs > 0:
        raise ConflictError(
            message=(
                f"Type '{row.name}' is referenced by {refs} component(s) — "
                "cannot delete. Remove those components first or change their type."
            ),
            details={"name": row.name, "reference_count": refs, "reason": "referenced"},
        )
    try:
        db.delete(row)
        db.flush()
    except SQLAlchemyError as exc:
        logger.error("DB error in delete_type: %s", exc)
        raise InternalError(message=f"Database error: {exc}") from exc


# --------------------------------------------------------------------------- #
# Specs validation (consumed by component_service)
# --------------------------------------------------------------------------- #


def _validate_number_prop(prop: "PropertyDefinition", value: Any) -> None:
    """Validate a number property for type and range."""
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ValidationError(
            message=f"Property '{prop.name}' must be a number.",
            details={"property": prop.name, "type": "number", "value": value},
        )
    if prop.min is not None and value < prop.min:
        raise ValidationError(
            message=(
                f"Property '{prop.name}' is below the allowed minimum {prop.min} (got {value})."
            ),
            details={"property": prop.name, "min": prop.min, "value": value},
        )
    if prop.max is not None and value > prop.max:
        raise ValidationError(
            message=(
                f"Property '{prop.name}' exceeds the allowed maximum {prop.max} (got {value})."
            ),
            details={"property": prop.name, "max": prop.max, "value": value},
        )


def _validate_single_prop(prop: "PropertyDefinition", value: Any) -> None:
    """Validate a single property value against its definition."""
    if prop.type == "number":
        _validate_number_prop(prop, value)
    elif prop.type == "string":
        if not isinstance(value, str):
            raise ValidationError(
                message=f"Property '{prop.name}' must be a string.",
                details={"property": prop.name, "type": "string", "value": value},
            )
    elif prop.type == "boolean":
        if not isinstance(value, bool):
            raise ValidationError(
                message=f"Property '{prop.name}' must be true or false.",
                details={"property": prop.name, "type": "boolean", "value": value},
            )
    elif prop.type == "enum" and prop.options and value not in prop.options:
        raise ValidationError(
            message=(
                f"Property '{prop.name}' value '{value}' is not allowed. Options: {prop.options}."
            ),
            details={
                "property": prop.name,
                "allowed": prop.options,
                "value": value,
            },
        )


def validate_specs(db: Session, component_type_name: str, specs: dict[str, Any]) -> None:
    """Raise ValidationError if specs don't match the type's schema.

    Tolerant mode: unknown keys are ignored. Known keys are checked for:
      - presence (required)
      - type (number, string, boolean, enum)
      - range (number min/max)
    """
    row = (
        db.query(ComponentTypeModel).filter(ComponentTypeModel.name == component_type_name).first()
    )
    if row is None:
        raise ValidationError(
            message=f"Unknown component_type '{component_type_name}'. "
            "Use GET /component-types to discover available types.",
            details={"component_type": component_type_name},
        )

    for raw in _normalize_schema(row.schema_def):
        prop = PropertyDefinition.model_validate(raw)
        value = specs.get(prop.name, None)

        if value is None:
            if prop.required:
                raise ValidationError(
                    message=f"Required property '{prop.name}' is missing.",
                    details={"property": prop.name, "reason": "missing_required"},
                )
            continue

        _validate_single_prop(prop, value)


def list_type_names(db: Session) -> list[str]:
    """Return the names of all registered types (for legacy /components/types)."""
    return [
        row[0] for row in db.query(ComponentTypeModel.name).order_by(ComponentTypeModel.label).all()
    ]


# --------------------------------------------------------------------------- #
# Seed — used both by the Alembic migration and by the test-DB fixture.
# Keep this list in sync with alembic/versions/28a13fbeac90_add_component_types
# _table_and_seed.py (the migration duplicates the data intentionally so that
# replaying old migrations isn't tied to the current application code).
# --------------------------------------------------------------------------- #


def _wood_stock_schema(*, pack: bool = False, groove: bool = False) -> list[dict[str, Any]]:
    """Schema shared by the Höllein wood construction-stock types (gh-1083).

    ``material`` references a material component (e.g. ``Pine (structural)``)
    that carries ``density_kg_m3`` — mass is derived downstream from the bbox
    dimensions × that density, so it is not stored on the stock item itself.
    """
    schema: list[dict[str, Any]] = [
        {
            "name": "material",
            "label": "Material",
            "type": "enum",
            "options": ["Pine (structural)", "Abachi"],
            "required": True,
            "description": "Referenced material component carrying the density for mass estimation.",
        },
        {"name": "price_eur", "label": "Price", "type": "number", "unit": "EUR", "min": 0.0},
        {"name": "sku", "label": "SKU / Art.-No.", "type": "string"},
        {"name": "source_url", "label": "Source URL", "type": "string"},
    ]
    if pack:
        schema.append(
            {
                "name": "pack_qty",
                "label": "Pack quantity",
                "type": "number",
                "min": 1,
                "description": "Units per pack (VE).",
            }
        )
    if groove:
        schema.append(
            {
                "name": "groove_mm",
                "label": "Groove size",
                "type": "number",
                "unit": "mm",
                "min": 0.0,
            }
        )
    return schema


DEFAULT_SEED_TYPES: list[dict[str, Any]] = [
    {
        "name": "material",
        "label": "Material (3D-Druck)",
        "description": "3D-print material with density and print type",
        "schema": [
            {
                "name": "density_kg_m3",
                "label": "Dichte",
                "type": "number",
                "unit": "kg/m³",
                "required": True,
                "min": 100,
                "max": 20000,
            },
            {
                "name": "print_resolution_mm",
                "label": "Druckauflösung",
                "type": "number",
                "unit": "mm",
                "min": 0.05,
                "max": 2.0,
                "default": 0.4,
            },
            {
                "name": "print_type",
                "label": "Drucktyp",
                "type": "enum",
                "options": ["volume", "surface"],
                "default": "volume",
            },
            # gh-1008: additive structural spar-sizing fields (both optional)
            {
                "name": "allowable_bending_stress_mpa",
                "label": "Allowable Bending Stress",
                "type": "number",
                "unit": "MPa",
                "required": False,
                "min": 0.0,
                "description": "σ_allow for spar sizing (MPa). Compression governs for wood.",
            },
            {
                "name": "youngs_modulus_gpa",
                "label": "Young's Modulus",
                "type": "number",
                "unit": "GPa",
                "required": False,
                "min": 0.0,
                "description": "E for future deflection checks (GPa).",
            },
            # gh-1428: the PUBLISHED breaking strength in bending, as the source states it.
            # No safety, resistance or knock-down factor is folded in (unlike
            # allowable_bending_stress_mpa, which already carries a safety factor and is never
            # given to the kernel as a strength). Entered only through a committed snapshot.
            {
                "name": "bending_strength_mpa",
                "label": "Published Bending Strength",
                "type": "number",
                "unit": "MPa",
                "required": False,
                "min": 0.0,
                "description": (
                    "Breaking strength in bending exactly as a handbook or data sheet publishes "
                    "it (no safety factor)."
                ),
            },
            {
                "name": "bending_strength_basis",
                "label": "Strength Basis",
                "type": "string",
                "required": False,
                "description": (
                    "What the published strength is, as the source states it: mean, minimum, "
                    "characteristic, or the source's own wording."
                ),
            },
            {
                "name": "bending_strength_source",
                "label": "Strength Source",
                "type": "string",
                "required": False,
                "description": "Document, table, page and condition the strength is cited from.",
            },
        ],
    },
    {
        "name": "servo",
        "label": "Servo",
        "description": "Servo actuator with electrical specs and CAD dimensions for wing pocket cutout",
        "schema": [
            # Electrical (existing)
            {"name": "torque_kg_cm", "label": "Drehmoment", "type": "number", "unit": "kg·cm"},
            {
                "name": "speed_s_per_60deg",
                "label": "Geschwindigkeit",
                "type": "number",
                "unit": "s/60°",
            },
            {"name": "voltage_v", "label": "Spannung", "type": "number", "unit": "V"},
            {
                "name": "connector",
                "label": "Anschluss",
                "type": "enum",
                "options": ["jr", "futaba", "universal"],
            },
            # CAD dimensions (gh#99) — used by VaseModeWingCreator for servo pocket
            {
                "name": "servo_length",
                "label": "Länge",
                "type": "number",
                "unit": "mm",
                "description": "X-Dimension des Servo-Körpers",
            },
            {
                "name": "servo_width",
                "label": "Breite",
                "type": "number",
                "unit": "mm",
                "description": "Y-Dimension des Servo-Körpers",
            },
            {
                "name": "servo_height",
                "label": "Höhe",
                "type": "number",
                "unit": "mm",
                "description": "Z-Dimension des Servo-Körpers",
            },
            {
                "name": "leading_length",
                "label": "Vorderkante→Achse",
                "type": "number",
                "unit": "mm",
                "description": "X von Vorderkante bis Rotationsachse",
            },
            {"name": "latch_z", "label": "Halterung Z", "type": "number", "unit": "mm"},
            {"name": "latch_x", "label": "Halterung X", "type": "number", "unit": "mm"},
            {"name": "latch_thickness", "label": "Halterungsdicke", "type": "number", "unit": "mm"},
            {"name": "latch_length", "label": "Halterungslänge", "type": "number", "unit": "mm"},
            {"name": "cable_z", "label": "Kabelausgang Z", "type": "number", "unit": "mm"},
            {
                "name": "screw_hole_lx",
                "label": "Schraubloch X-Abstand",
                "type": "number",
                "unit": "mm",
            },
            {"name": "screw_hole_d", "label": "Schraubloch-Ø", "type": "number", "unit": "mm"},
        ],
    },
    {
        "name": "brushless_motor",
        "label": "Brushless Motor",
        "description": None,
        "schema": [
            {
                "name": "kv_rpm_per_volt",
                "label": "KV",
                "type": "number",
                "unit": "RPM/V",
                "required": True,
            },
            {"name": "max_current_a", "label": "Max Strom (kurz)", "type": "number", "unit": "A"},
            {"name": "shaft_diameter_mm", "label": "Wellen-Ø", "type": "number", "unit": "mm"},
            # gh-986: D-Power fields (additive)
            {"name": "continuous_current_a", "label": "Dauerstrom", "type": "number", "unit": "A"},
            {"name": "io_no_load_a", "label": "Leerlaufstrom Io", "type": "number", "unit": "A"},
            # gh-1006: winding resistance enables the QPROP 3-param torque-balance
            # motor model. Optional/nullable — falls back to fixed-RPM when absent.
            {
                "name": "rm_ohm",
                "label": "Wicklungswiderstand Rm",
                "type": "number",
                "unit": "Ω",
                "min": 0,
            },
            {"name": "cells_lipo_min", "label": "LiPo Zellen min", "type": "number"},
            {"name": "cells_lipo_max", "label": "LiPo Zellen max", "type": "number"},
            {"name": "static_thrust_g", "label": "Statischer Schub", "type": "number", "unit": "g"},
            {"name": "art_no", "label": "Art.-Nr.", "type": "string"},
            {"name": "max_power_w", "label": "Max. Leistung", "type": "number", "unit": "W"},
            {
                "name": "max_continuous_power_w",
                "label": "Dauerleistung",
                "type": "number",
                "unit": "W",
            },
            # gh-1290: the efficiency the manufacturer publishes; absent for most motors.
            {
                "name": "efficiency_pct",
                "label": "Wirkungsgrad",
                "type": "number",
                "unit": "%",
                "min": 0,
                "max": 100,
            },
        ],
    },
    {
        "name": "battery",
        "label": "Battery",
        "description": None,
        "schema": [
            {
                "name": "capacity_mah",
                "label": "Kapazität",
                "type": "number",
                "unit": "mAh",
                "required": True,
                "min": 0,
            },
            {"name": "cells", "label": "Zellen (S)", "type": "number", "required": True, "min": 1},
            {"name": "c_rate", "label": "C-Rate", "type": "number"},
            {"name": "voltage_v", "label": "Spannung", "type": "number", "unit": "V"},
            # gh-1245: the chemistry and the datasheet's nominal cell voltage belong to the
            # battery; the pack voltage voltage_v is cells * cell_voltage_v.
            {
                "name": "chemistry",
                "label": "Chemie",
                "type": "enum",
                "options": ["lipo", "lihv", "life", "li_ion", "nimh"],
            },
            {
                "name": "cell_voltage_v",
                "label": "Nennspannung je Zelle",
                "type": "number",
                "unit": "V",
                "min": 0,
            },
        ],
    },
    {
        "name": "esc",
        "label": "ESC",
        "description": None,
        # gh-1009: canonical English-label schema with boolean BEC voltage toggles,
        # NiXX/Li-Ion cell ranges, and removed legacy fields (cells, bec_voltage_v,
        # bec_output). The matching Alembic migration rewrites the DB row and
        # data-migrates existing component specs.
        "schema": [
            {
                "name": "continuous_current_a",
                "label": "Continuous Current",
                "type": "number",
                "unit": "A",
            },
            {
                "name": "max_current_a",
                "label": "Burst Current",
                "type": "number",
                "unit": "A",
                "required": True,
            },
            {"name": "cells_lipo_min", "label": "LiPo Cells Min", "type": "number", "unit": "S"},
            {"name": "cells_lipo_max", "label": "LiPo Cells Max", "type": "number", "unit": "S"},
            {
                "name": "cells_nixx_min",
                "label": "NiXX (NiCd/NiMH) Cells Min",
                "type": "number",
                "unit": "cells",
            },
            {
                "name": "cells_nixx_max",
                "label": "NiXX (NiCd/NiMH) Cells Max",
                "type": "number",
                "unit": "cells",
            },
            {
                "name": "cells_liion_min",
                "label": "Li-Ion/LiHV Cells Min",
                "type": "number",
                "unit": "S",
            },
            {
                "name": "cells_liion_max",
                "label": "Li-Ion/LiHV Cells Max",
                "type": "number",
                "unit": "S",
            },
            {"name": "bec_voltage_5v", "label": "BEC 5.0 V", "type": "boolean"},
            {"name": "bec_voltage_5_5v", "label": "BEC 5.5 V", "type": "boolean"},
            {"name": "bec_voltage_6v", "label": "BEC 6.0 V", "type": "boolean"},
            {"name": "bec_voltage_6_5v", "label": "BEC 6.5 V", "type": "boolean"},
            {"name": "bec_voltage_7_4v", "label": "BEC 7.4 V", "type": "boolean"},
            {"name": "bec_voltage_8_4v", "label": "BEC 8.4 V", "type": "boolean"},
            {"name": "bec_voltage_9v", "label": "BEC 9.0 V", "type": "boolean"},
            {"name": "bec_voltage_12v", "label": "BEC 12.0 V", "type": "boolean"},
            {"name": "bec_current_a", "label": "BEC Current", "type": "number", "unit": "A"},
            {
                "name": "protocol",
                "label": "Protocol",
                "type": "enum",
                "options": ["pwm", "oneshot", "dshot150", "dshot300", "dshot600"],
            },
            {"name": "art_no", "label": "Article No.", "type": "string"},
        ],
    },
    {
        "name": "propeller",
        "label": "Propeller",
        "description": None,
        "schema": [
            {
                "name": "diameter_in",
                "label": "Durchmesser",
                "type": "number",
                "unit": "inch",
                "required": True,
            },
            {
                "name": "pitch_in",
                "label": "Steigung",
                "type": "number",
                "unit": "inch",
                "required": True,
            },
            {"name": "blades", "label": "Blätter", "type": "number", "required": True, "min": 2},
            {"name": "material", "label": "Material", "type": "string"},
        ],
    },
    {
        "name": "receiver",
        "label": "Receiver",
        "description": None,
        "schema": [
            {"name": "channels", "label": "Kanäle", "type": "number"},
            {"name": "protocol", "label": "Protokoll", "type": "string"},
        ],
    },
    {
        "name": "flight_controller",
        "label": "Flight Controller",
        "description": None,
        "schema": [
            {"name": "firmware", "label": "Firmware", "type": "string"},
            {"name": "mcu", "label": "MCU", "type": "string"},
        ],
    },
    {
        "name": "printer_settings",
        "label": "3D-Drucker Einstellungen",
        "description": "Druckparameter für Vase-Mode-Flügel (VaseModeWingCreator)",
        "schema": [
            {
                "name": "layer_height",
                "label": "Schichthöhe",
                "type": "number",
                "unit": "mm",
                "required": True,
                "min": 0.05,
                "max": 1.0,
                "default": 0.24,
            },
            {
                "name": "wall_thickness",
                "label": "Wandstärke",
                "type": "number",
                "unit": "mm",
                "required": True,
                "min": 0.1,
                "max": 5.0,
                "default": 0.42,
            },
            {
                "name": "rel_gap_wall_thickness",
                "label": "Spalt-Wandstärke (rel.)",
                "type": "number",
                "required": True,
                "min": 0.01,
                "max": 0.5,
                "default": 0.075,
            },
        ],
    },
    {
        "name": "generic",
        "label": "Generic",
        "description": "Free-form type with no structured schema",
        "schema": [],
    },
    # gh-1083: Höllein wood construction stock. Cross-section + length live in
    # the bbox_x/y/z_mm columns; `material` references a density-bearing
    # material component so mass derives from dimensions × density.
    {
        "name": "veneer",
        "label": "Veneer",
        "description": "Sheet veneer stock (e.g. Abachi facing). bbox: height × width × length (mm).",
        "schema": _wood_stock_schema(),
    },
    {
        "name": "strip",
        "label": "Strip",
        "description": "Rectangular wood strip / Leiste. bbox: height × width × length (mm).",
        "schema": _wood_stock_schema(pack=True),
    },
    {
        "name": "triangular_strip",
        "label": "Triangular Strip",
        "description": "Triangular wood strip / Dreikantleiste. bbox: leg × leg × length (mm).",
        "schema": _wood_stock_schema(pack=True),
    },
    {
        "name": "grooved_strip",
        "label": "Grooved Strip",
        "description": "Grooved wood strip / Nutleiste. bbox: height × width × length (mm).",
        "schema": _wood_stock_schema(pack=True, groove=True),
    },
    # gh-1535: kinds of installed parts in geometry format version 5 without a type so far.
    {
        "name": "landing_gear",
        "label": "Landing Gear",
        "description": "Landing gear, wheels and struts.",
        "schema": [],
    },
    {
        "name": "ballast",
        "label": "Ballast",
        "description": "Ballast mass for the centre of gravity.",
        "schema": [],
    },
]


def seed_default_types(db: Session) -> None:
    """Insert the 9 default types if they aren't already present.

    Idempotent — safe to call multiple times (used by the test DB fixture).
    Seeded types carry deletable=False so users cannot remove them.

    Also updates the 'material' type schema to add gh-1008 structural fields
    if they aren't already present in the existing schema.
    """
    existing = {row[0] for row in db.query(ComponentTypeModel.name).all()}
    for seed in DEFAULT_SEED_TYPES:
        if seed["name"] in existing:
            # gh-1008 / gh-1006 / gh-1245: additively patch new schema fields onto existing
            # ComponentTypes so already-seeded DBs gain them without a rebuild.
            if seed["name"] in ("material", "brushless_motor", "battery"):
                _patch_schema_fields(db, seed["name"], seed["schema"])
            continue
        db.add(
            ComponentTypeModel(
                name=seed["name"],
                label=seed["label"],
                description=seed["description"],
                schema_def=seed["schema"],
                deletable=False,
            )
        )


def _patch_schema_fields(db: Session, type_name: str, full_schema: list[dict[str, Any]]) -> None:
    """Additively merge any missing schema fields onto an existing ComponentType.

    Used to roll forward seeded schemas for already-present types (gh-1008
    material structural fields, gh-1006 brushless_motor rm_ohm). Idempotent —
    only appends fields whose ``name`` is not already present. Never removes
    or reorders existing fields, so user data and prior schemas are preserved.
    """
    row = db.query(ComponentTypeModel).filter(ComponentTypeModel.name == type_name).first()
    if row is None:
        return
    # copy: appending to the column's own list is an in-place JSON mutation SQLAlchemy does not track
    current = [dict(p) if isinstance(p, dict) else p for p in _normalize_schema(row.schema_def)]
    existing_names = {p.get("name") for p in current if isinstance(p, dict)}
    changed = False
    for prop in full_schema:
        if isinstance(prop, dict) and prop.get("name") not in existing_names:
            current.append(prop)
            changed = True
    if changed:
        row.schema_def = current
        flag_modified(row, "schema_def")
        db.flush()


def _patch_material_structural_fields(db: Session, full_schema: list[dict[str, Any]]) -> None:
    """Backward-compatible wrapper for the gh-1008 material patch (now generic).

    Retained so existing callers/tests keep working after the patcher was
    generalised to :func:`_patch_schema_fields` (gh-1006).
    """
    _patch_schema_fields(db, "material", full_schema)


# ---------------------------------------------------------------------------
# Structural materials seed (gh-1008)
# ---------------------------------------------------------------------------

_STRUCTURAL_MATERIAL_SEEDS: list[dict[str, Any]] = [
    {
        "name": "Pine (structural)",
        "description": "Pine, Grade A — structural spar material. σ_allow = 39 MPa (compression).",
        "specs": {
            "density_kg_m3": 500.0,
            "allowable_bending_stress_mpa": 39.0,
            "youngs_modulus_gpa": 11.0,
        },
    },
    {
        "name": "Carbon Fiber (structural)",
        "description": "Carbon fiber tube/spar — conservative σ_allow=500 MPa (buckling-aware).",
        "specs": {
            "density_kg_m3": 1600.0,
            "allowable_bending_stress_mpa": 500.0,
            "youngs_modulus_gpa": 120.0,
        },
    },
    # gh-1083: light construction wood referenced by Höllein veneer/strip stock.
    {
        "name": "Abachi",
        "description": "Abachi (Obeche) — light construction veneer/strip wood. Density ≈ 390 kg/m³.",
        "specs": {
            "density_kg_m3": 390.0,
        },
    },
]


def seed_structural_materials(db: Session) -> None:
    """Seed Pine and Carbon Fiber structural materials if not already present.

    Idempotent — safe to call multiple times.  Used by the test DB fixture
    and the Alembic migration (gh-1008).
    """
    for mat in _STRUCTURAL_MATERIAL_SEEDS:
        existing = (
            db.query(ComponentModel)
            .filter(
                ComponentModel.name == mat["name"],
                ComponentModel.component_type == "material",
            )
            .first()
        )
        if existing is None:
            db.add(
                ComponentModel(
                    name=mat["name"],
                    component_type="material",
                    description=mat["description"],
                    specs=mat["specs"],
                )
            )
