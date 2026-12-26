"""The geometry model against docs/geometry-format/airplane-geometry.schema.json.

The two must not drift: same fields (by format key), same required set, same enums, same defaults
(except the millimetre fields, whose defaults are metres in the model), and real documents parse.
"""

import copy
import json
import math
from pathlib import Path
from typing import Any, Literal, cast, get_args, get_origin

import pytest
from aero_kernel import geometry
from aero_kernel.geometry import AirplaneGeometry
from pydantic import BaseModel, ValidationError
from pydantic.fields import FieldInfo

REPO_ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = REPO_ROOT / "docs" / "geometry-format" / "airplane-geometry.schema.json"

# Schema definition -> model class. Point3 and Factor are scalars/tuples, not objects.
MODELS: dict[str, type[BaseModel]] = {
    "Wing": geometry.Wing,
    "WingUnits": geometry.WingUnits,
    "WingXSec": geometry.WingXSec,
    "InlineAirfoil": geometry.InlineAirfoil,
    "ControlSurface": geometry.ControlSurface,
    "SpareDetail": geometry.SpareDetail,
    "RodSection": geometry.RodSection,
    "TubeSection": geometry.TubeSection,
    "RectangularSection": geometry.RectangularSection,
    "CappedSection": geometry.CappedSection,
    "TrailingEdgeDevice": geometry.TrailingEdgeDevice,
    "Servo": geometry.Servo,
    "Turbulator": geometry.Turbulator,
    "Fuselage": geometry.Fuselage,
    "FuselageXSecSuperEllipse": geometry.FuselageXSecSuperEllipse,
}

# Model fields the JSON Schema does not have: none since #1187 put surface_type into the format.
KERNEL_ONLY_FIELDS: set[tuple[str, str]] = set()

# Fields the format requires although the model types them optional: the kernel reports the
# absence as a structured finding (``missing_surface_type``, validate.py) instead of failing to parse.
REQUIRED_BY_FORMAT_ONLY = {("Wing", "surface_type")}

# Millimetre fields: the model default is the schema default in metres.
MILLIMETRE_KEYS = {"height_mm"}

# Format version 5 (gh-1535, gh-1543): top-level members the application stores and the kernel's
# geometry model does not take (yet); the application takes them off before the kernel parses a
# document. Step 2 of gh-1535 lets the kernel read them; until then they and the definitions only
# they use are listed here, as the inline airfoil was listed until the kernel had it.
FORMAT_ONLY_FIELDS: set[tuple[str, str]] = {
    ("Airplane", "installations"),
    ("Airplane", "materials"),
    ("Airplane", "design_requirements"),
    # format version 7 (gh-1535, step 3): the airframe masses, read by the agent tool balance
    ("Airplane", "structure_mass"),
}
FORMAT_ONLY_DEFINITIONS = frozenset(
    {
        "Installation",
        "Placement",
        "DrivenSurface",
        "MotorSpecs",
        "BatterySpecs",
        "PropellerSpecs",
        "PropellerTable",
        "PropellerTableBlock",
        "EscSpecs",
        "ServoSpecs",
        "Material",
        "DesignRequirements",
        "Loads",
        "CgTarget",
        "StructureMass",
        "InertiaTensor",  # format version 8 (gh-1587)
    }
)


def load_schema() -> dict[str, Any]:
    """Read the JSON Schema of the geometry format."""
    return json.loads(SCHEMA_PATH.read_text())


def format_key(name: str, field: FieldInfo) -> str:
    """Return the key the format uses for a model field: its validation alias, else its name."""
    alias = field.validation_alias
    if alias is None:
        return name
    assert isinstance(alias, str)
    return alias


def object_schemas() -> dict[str, dict[str, Any]]:
    """Return the root and every object definition the kernel models, by definition name."""
    schema = load_schema()
    objects = {
        name: d
        for name, d in schema["$defs"].items()
        if "properties" in d and name not in FORMAT_ONLY_DEFINITIONS
    }
    return {"Airplane": schema} | objects


def modelled_properties(name: str, definition: dict[str, Any]) -> dict[str, Any]:
    """The properties of a definition without the format-only members."""
    return {
        key: prop
        for key, prop in definition["properties"].items()
        if (name, key) not in FORMAT_ONLY_FIELDS
    }


def test_format_only_definitions_are_in_the_schema_and_not_modelled() -> None:
    schema = load_schema()
    assert set(schema["$defs"]) >= FORMAT_ONLY_DEFINITIONS
    assert not FORMAT_ONLY_DEFINITIONS & set(MODELS)
    assert {key for _owner, key in FORMAT_ONLY_FIELDS} <= set(schema["properties"])
    assert not {key for _owner, key in FORMAT_ONLY_FIELDS} & set(AirplaneGeometry.model_fields)


def model_for(name: str) -> type[BaseModel]:
    """Return the model class for a schema definition name."""
    return AirplaneGeometry if name == "Airplane" else MODELS[name]


def literal_values(annotation: object) -> set[Any]:
    """Return all Literal values in an annotation, looking through ``| None`` unions."""
    if get_origin(annotation) is Literal:
        return set(get_args(annotation))
    values: set[Any] = set()
    for arg in get_args(annotation):
        values |= literal_values(arg)
    return values


def assert_close(actual: float, expected: float) -> None:
    """Assert equality up to the rounding of a mm -> m multiplication."""
    assert math.isclose(actual, expected, rel_tol=1e-12), (actual, expected)


def test_published_json_schema_shows_the_format_default_under_the_format_key() -> None:
    """The model's JSON Schema speaks the format: height_mm defaults to 0.3 (mm), not 0.0003."""
    published = geometry.Turbulator.model_json_schema(mode="validation")
    assert published["properties"]["height_mm"]["default"] == 0.3


# Where the model deliberately accepts more than the schema. The inline airfoil is in the format
# since format version 4 (gh-1540), so it is no longer listed here.
EXTRA_BRANCHES: dict[tuple[str, str], frozenset[Any]] = {
    # Parsable without a role so validate.py can report ``missing_surface_type``; the format requires it.
    ("Wing", "surface_type"): frozenset({"null"}),
}

Signature = frozenset[Any]


def union_of(signatures: list[Signature]) -> Signature:
    """Return the union of several signatures."""
    merged: set[Any] = set()
    for signature in signatures:
        merged |= signature
    return frozenset(merged)


def type_signature(node: dict[str, Any], defs: dict[str, Any]) -> Signature:
    """Reduce a JSON Schema node to the set of type branches it admits.

    Branches: ``"null"``, ``"number"``, ``"integer"``, ``"string"``, ``"boolean"``,
    ``("enum", values)``, ``("ref", name)`` for an object definition, ``("tuple", element signatures)``,
    ``("array", item signature)`` and ``("object", value signature)``. Numeric bounds, array
    lengths other than for a point, and descriptions are left out on purpose: the model carries
    no physical constraint (ch. 8.11), so only the type structure is compared.
    """
    if "$ref" in node:
        name = node["$ref"].rsplit("/", 1)[-1]
        target = defs[name]
        if "properties" in target:
            return frozenset({("ref", name)})
        return type_signature(target, defs)
    branches_of: list[dict[str, Any]] = node.get("anyOf") or node.get("oneOf") or []
    if branches_of:
        return union_of([type_signature(b, defs) for b in branches_of])
    if "const" in node:
        return frozenset({("enum", frozenset({node["const"]}))})
    if "enum" in node:
        values = set(node["enum"])
        branches: set[Any] = {("enum", frozenset(values - {None}))}
        if None in values:
            branches.add("null")
        return frozenset(branches)
    declared: str | list[str] = node["type"]
    kinds = declared if isinstance(declared, list) else [declared]
    return union_of([kind_signature(kind, node, defs) for kind in kinds])


def kind_signature(kind: str, node: dict[str, Any], defs: dict[str, Any]) -> Signature:
    """Reduce one JSON ``type`` of a node (with its array and object details) to branches."""
    if kind == "array":
        if "prefixItems" in node:
            return frozenset(
                {("tuple", tuple(type_signature(i, defs) for i in node["prefixItems"]))}
            )
        if node.get("minItems") == node.get("maxItems") and node.get("minItems"):
            return frozenset({("tuple", (type_signature(node["items"], defs),) * node["minItems"])})
        return frozenset({("array", type_signature(node["items"], defs))})
    if kind == "object":
        values = node.get("additionalProperties")
        return frozenset({("object", type_signature(values, defs) if values else frozenset())})
    return frozenset({kind})


def test_field_types_match_the_schema() -> None:
    """Per field: same type branches, nullability and refs as the JSON Schema."""
    model_doc = AirplaneGeometry.model_json_schema(mode="validation")
    schema_doc = load_schema()
    pairs = [("Airplane", model_doc, schema_doc)] + [
        (name, model_doc["$defs"][name], definition)
        for name, definition in object_schemas().items()
        if name != "Airplane"
    ]
    for name, model_def, schema_def in pairs:
        for key, prop in modelled_properties(name, schema_def).items():
            expected = type_signature(prop, schema_doc.get("$defs", {}))
            actual = type_signature(model_def["properties"][key], model_doc["$defs"])
            extra = EXTRA_BRANCHES.get((name, key), frozenset())
            assert actual - extra == expected, (name, key, actual, expected)
            assert extra <= actual, (name, key)


def test_every_object_definition_has_a_model() -> None:
    names = set(object_schemas()) - {"Airplane"}
    assert names == set(MODELS)


@pytest.mark.parametrize("name", sorted(object_schemas()))
def test_fields_required_set_and_additional_properties_match(name: str) -> None:
    definition = object_schemas()[name]
    model = model_for(name)
    kernel_only = {key for owner, key in KERNEL_ONLY_FIELDS if owner == name}
    keys = {format_key(n, f) for n, f in model.model_fields.items()} - kernel_only
    required = {
        format_key(n, f) for n, f in model.model_fields.items() if f.is_required()
    } - kernel_only
    required |= {key for owner, key in REQUIRED_BY_FORMAT_ONLY if owner == name}
    assert keys == set(modelled_properties(name, definition))
    assert required == set(definition.get("required", []))
    assert definition["additionalProperties"] is False
    assert model.model_config.get("extra") == "forbid"


@pytest.mark.parametrize("name", sorted(object_schemas()))
def test_enums_and_defaults_match(name: str) -> None:
    definition = object_schemas()[name]
    model = model_for(name)
    for field_name, field in model.model_fields.items():
        key = format_key(field_name, field)
        if (name, key) in KERNEL_ONLY_FIELDS:
            continue
        prop = definition["properties"][key]
        enum = prop.get("enum")
        if enum is not None:
            assert literal_values(field.annotation) == set(enum) - {None}, key
        if "const" in prop:
            assert literal_values(field.annotation) == {prop["const"]}, key
        if "default" in prop and key in MILLIMETRE_KEYS:
            assert_close(field.default, prop["default"] * 1e-3)
        elif "default" in prop:
            assert field.default == prop["default"] or tuple(prop["default"]) == field.default, key


FLEET_ROOT = REPO_ROOT / "scripts" / "canon_checks" / "reference_fleet"
FLEET_FILES = sorted(FLEET_ROOT.rglob("*.airplane.json"))
# Documents that satisfy the JSON Schema as written; test_valid_as_written_list_is_complete checks it.
VALID_AS_WRITTEN = [
    "bryan/bryan.airplane.json",
    "ehawk/ehawk_fluegel.airplane.json",
    "snack/snack.airplane.json",
]


def read_document(path: Path) -> dict[str, Any]:
    """Read a fleet document as written."""
    return json.loads(path.read_text())


def repair_for_schema(document: dict[str, Any]) -> dict[str, Any]:
    """Apply the two lossless repairs to a generated fleet document, and nothing else.

    1. Drop the pure-metadata top-level keys ``urmodell`` and ``herkunft``; they carry no geometry.
    2. Fill a missing wing or fuselage ``name`` from its dict key; the key is the name.

    ``control_surfaces`` is deliberately not repaired: it is the AeroSandbox list of mixing
    surfaces, the format's ``trailing_edge_device`` (with its role) is absent, and building one
    would mean guessing the roles.
    """
    repaired = {
        k: v for k, v in copy.deepcopy(document).items() if k not in {"urmodell", "herkunft"}
    }
    for group in ("wings", "fuselages"):
        bodies: dict[str, dict[str, Any]] = repaired.get(group) or {}
        for key, body in bodies.items():
            body.setdefault("name", key)
    return repaired


def has_control_surfaces(document: dict[str, Any]) -> bool:
    """Whether any rib of a fleet document carries the non-format ``control_surfaces`` list."""
    wings: dict[str, dict[str, Any]] = document.get("wings") or {}
    return any("control_surfaces" in rib for wing in wings.values() for rib in wing["x_secs"])


def repaired_fleet(*, conformant: bool) -> list[Path]:
    """Fleet files that are format-conformant after the two repairs, or those that are not."""
    return [
        path for path in FLEET_FILES if has_control_surfaces(read_document(path)) is not conformant
    ]


@pytest.mark.parametrize("relative", VALID_AS_WRITTEN)
def test_schema_valid_documents_parse_as_written(relative: str) -> None:
    airplane = AirplaneGeometry.model_validate(read_document(FLEET_ROOT / relative))
    assert airplane.wings


@pytest.mark.parametrize("path", FLEET_FILES, ids=lambda p: p.name)
def test_fleet_file_parses_or_is_rejected_only_for_control_surfaces(path: Path) -> None:
    """Invariant, not a count: a fleet file is conformant after the two repairs, or it fails
    on ``control_surfaces`` and on nothing else."""
    document = repair_for_schema(read_document(path))
    if not has_control_surfaces(document):
        AirplaneGeometry.model_validate(document)
        return
    with pytest.raises(ValidationError) as caught:
        AirplaneGeometry.model_validate(document)
    assert {tuple(e["loc"])[-1] for e in caught.value.errors()} == {"control_surfaces"}


@pytest.mark.parametrize("path", repaired_fleet(conformant=True), ids=lambda p: p.name)
def test_fleet_documents_parse_after_the_two_repairs(path: Path) -> None:
    airplane = AirplaneGeometry.model_validate(repair_for_schema(read_document(path)))
    assert airplane.wings or airplane.fuselages


@pytest.mark.parametrize("path", FLEET_FILES, ids=lambda p: p.name)
def test_repair_names_every_body_after_its_key(path: Path) -> None:
    repaired = repair_for_schema(read_document(path))
    for group in ("wings", "fuselages"):
        bodies: dict[str, dict[str, Any]] = repaired.get(group) or {}
        for key, body in bodies.items():
            assert body["name"] == key


def test_valid_as_written_list_is_complete() -> None:
    """The list is derived from the files, not trusted: exactly the parsable ones."""
    parsable: list[str] = []
    for path in FLEET_FILES:
        try:
            AirplaneGeometry.model_validate(read_document(path))
        except ValidationError:
            continue
        parsable.append(path.relative_to(FLEET_ROOT).as_posix())
    assert parsable == VALID_AS_WRITTEN


def test_repair_does_not_mutate_its_input() -> None:
    path = repaired_fleet(conformant=False)[0]
    document = read_document(path)
    before = copy.deepcopy(document)
    repair_for_schema(document)
    assert document == before


def test_repair_leaves_control_surfaces_in_place() -> None:
    """Dropping them would silently turn a layout with elevons into one without devices."""
    path = repaired_fleet(conformant=False)[0]
    original = read_document(path)
    repaired = repair_for_schema(read_document(path))
    assert has_control_surfaces(repaired)
    for key, wing in original["wings"].items():
        assert repaired["wings"][key]["x_secs"] == wing["x_secs"]


def test_urmodell_documents_are_still_rejected_for_control_surfaces() -> None:
    """Deliberate tripwire: the fleet's ribs carry ASB control_surfaces, not devices (#1184).

    Flip to a positive test when #1184 regenerates the fleet.
    """
    path = repaired_fleet(conformant=False)[0]
    with pytest.raises(ValueError, match="control_surfaces"):
        AirplaneGeometry.model_validate(repair_for_schema(read_document(path)))


def test_a_schema_violation_in_a_fleet_document_is_still_rejected() -> None:
    document = read_document(FLEET_ROOT / "bryan" / "bryan.airplane.json")
    document["urmodell"] = {}
    with pytest.raises(ValueError, match="urmodell"):
        AirplaneGeometry.model_validate(document)


def full_document() -> dict[str, Any]:
    """A document that sets every field the schema defines, including CAD-only ones."""
    servo = dict.fromkeys(
        (
            "length", "width", "height", "leading_length", "latch_z", "latch_x",
            "latch_thickness", "latch_length", "cable_z", "screw_hole_lx", "screw_hole_d",
        ),
        1.0,
    ) | {"component_id": 4}  # fmt: skip
    device = {
        "name": "Aileron", "role": "aileron", "label": "left", "rel_chord_root": 0.7,
        "rel_chord_tip": 0.7, "hinge_spacing": 0.5, "side_spacing_root": 1.0,
        "side_spacing_tip": 1.0, "servo": servo, "servo_placement": "bottom",
        "rel_chord_servo_position": 0.5, "rel_length_servo_position": 0.5,
        "positive_deflection_deg": 25, "negative_deflection_deg": -25, "deflection_deg": 0,
        "trailing_edge_offset_factor": 1.2, "hinge_type": "middle", "symmetric": False,
        "mix_gain_primary": 1.0, "mix_gain_secondary": 1.0, "differential_ratio": 1.0,
    }  # fmt: skip
    spar = {
        "spare_support_dimension_width": 0.006, "spare_support_dimension_height": 0.004,
        "spare_position_factor": 0.25, "spare_length": 0.4, "spare_start": 0.0,
        "spare_mode": "normal", "spare_vector": [0, 1, 0], "spare_origin": [0, 0, 0],
        "material": "birch_ply",
        "section": {"shape": "tube", "outer_diameter": 0.016, "wall_thickness": 0.001},
    }  # fmt: skip
    section_spars = [
        spar | {"section": section}
        for section in (
            {"shape": "rod", "diameter": 0.01},
            {"shape": "rectangular", "width": 0.02, "height": 0.003},
            {"shape": "capped", "width": 0.004, "height": 0.0147, "flange_thickness": 0.001},
        )
    ]
    rib = {
        "xyz_le": [0, 0, 0], "chord": 0.2, "twist": 1, "dihedral": 0, "airfoil": "naca0012",
        "control_surface": {"name": "Aileron", "hinge_point": 0.8, "symmetric": False, "deflection": 0},
        "x_sec_type": "root", "tip_type": "flat", "number_interpolation_points": 3,
        "spare_list": [spar, *section_spars], "trailing_edge_device": device,
        "turbulator": {"form": "thread", "height_mm": 0.3, "position_root": 0.3, "position_tip": 0.3, "enabled": True},
    }  # fmt: skip
    inline = {
        "coordinates": [[1, 0], [0.5, 0.06], [0, 0], [0.5, -0.06], [1, 0]]
    }  # format version 4
    tip = {"xyz_le": [0, 1, 0], "chord": 0.1, "twist": 0, "airfoil": inline}
    wing = {
        "name": "W", "surface_type": "main_wing", "symmetric": True, "design_model": "wc",
        "x_secs": [rib, tip],
        "units": {"geometry_length": "m", "detail_length": "m", "angle": "deg"},
    }  # fmt: skip
    contour = [[0, -0.1], [0.1, 0], [0, 0.1], [-0.1, 0]]  # a closed loop, counter-clockwise
    station = {"xyz": [0, 0, 0], "a": 0.1, "b": 0.1, "n": 2, "n_lower": 4, "contour": contour}
    fuselage = {
        "name": "F", "x_secs": [station, station], "symmetric": False,
        "step_path": "a.step", "solid_step_path": "b.step", "role": "fuselage",
    }  # fmt: skip
    canopy = {"name": "C", "x_secs": [station, station], "role": "canopy", "attached_to": "F"}
    return {
        "name": "Full", "total_mass_kg": 3.0, "xyz_ref": [0.1, 0, 0],
        "wings": {"W": wing}, "fuselages": {"F": fuselage, "C": canopy},
    }  # fmt: skip


def collect_keys(node: object, keys: set[str]) -> None:
    """Add every dict key anywhere in a JSON document to ``keys``."""
    if isinstance(node, dict):
        # raw JSON: isinstance narrows to dict[Unknown, Unknown]; the keys are strings
        mapping = cast("dict[str, object]", node)
        for key, value in mapping.items():
            keys.add(key)
            collect_keys(value, keys)
    elif isinstance(node, list):
        for item in cast("list[object]", node):  # raw JSON, see above
            collect_keys(item, keys)


def test_a_document_setting_every_schema_field_is_accepted() -> None:
    document = full_document()
    used: set[str] = set()
    collect_keys(document, used)
    schema_keys: set[str] = set()
    for name, definition in object_schemas().items():
        schema_keys |= set(modelled_properties(name, definition))
    assert schema_keys - used == set()
    airplane = AirplaneGeometry.model_validate(document)
    assert airplane.wings is not None
    assert airplane.wings["W"].x_secs[0].trailing_edge_device is not None


BOUND_KEYWORDS = {
    "minimum",
    "maximum",
    "exclusiveMinimum",
    "exclusiveMaximum",
    "minItems",
    "maxItems",
    "minLength",
    "maxLength",
    "multipleOf",
}


def bound_keywords(node: object, path: str = "") -> list[str]:
    """List every numeric or size bound in a JSON Schema, except the fixed-size tuples (Point3, coordinate pair)."""
    found: list[str] = []
    if isinstance(node, dict):
        mapping = cast("dict[str, object]", node)  # raw JSON schema
        # a fixed-size tuple (a Point3, an airfoil coordinate pair) is structure, not a constraint
        is_point = "prefixItems" in mapping and mapping.get("minItems") == mapping.get("maxItems")
        for key, value in mapping.items():
            if key in BOUND_KEYWORDS and not (is_point and key in {"minItems", "maxItems"}):
                found.append(f"{path}/{key}")
            found += bound_keywords(value, f"{path}/{key}")
    elif isinstance(node, list):
        for index, item in enumerate(cast("list[object]", node)):  # raw JSON schema
            found += bound_keywords(item, f"{path}/{index}")
    return found


def test_the_model_declares_no_physical_constraint() -> None:
    """Inadmissible but well-typed input must reach validate.py as input_errors (ch. 8.11)."""
    published = AirplaneGeometry.model_json_schema(mode="validation")
    assert bound_keywords(published) == []


def test_the_bound_detector_finds_bounds_and_spares_fixed_tuples() -> None:
    """The R1 guard above is only worth something if it can fail."""
    constrained: dict[str, Any] = {
        "properties": {"x": {"exclusiveMinimum": 0}, "p": {"anyOf": [{"maxItems": 2}]}}
    }
    assert bound_keywords(constrained) == [
        "/properties/x/exclusiveMinimum",
        "/properties/p/anyOf/0/maxItems",
    ]
    fixed: dict[str, Any] = {"prefixItems": [{}, {}], "minItems": 2, "maxItems": 2}
    assert bound_keywords(fixed) == []
