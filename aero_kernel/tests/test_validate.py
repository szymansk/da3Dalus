"""Tests of the physical-admissibility validation (ARCHITECTURE ch. 8.11)."""

import copy
import logging
import math
from typing import Any

import pytest
from aero_kernel import geometry
from aero_kernel.errors import ErrorCategory, KernelError
from aero_kernel.schema import AircraftInput, WarningSeverity
from aero_kernel.superellipse import equivalent_exponent
from aero_kernel.validate import UNREAD_FIELDS, Validation, validate_aircraft
from pydantic import BaseModel

NACA = "naca2412"


def _xsec(y: float, chord: float = 0.2, airfoil: Any = NACA) -> dict[str, Any]:
    return {"xyz_le": [0.0, y, 0.0], "chord": chord, "twist": 0.0, "airfoil": airfoil}


def _document() -> dict[str, Any]:
    """A minimal admissible aircraft document: one wing, one fuselage, a mass."""
    return {
        "airplane": {
            "name": "Test",
            "wings": {
                "Main wing": {
                    "name": "Main wing",
                    "surface_type": "main_wing",
                    "x_secs": [_xsec(0.0), _xsec(0.5)],
                }
            },
            "fuselages": {
                "Body": {
                    "name": "Body",
                    "x_secs": [
                        {"xyz": [0.0, 0.0, 0.0], "a": 0.05, "b": 0.05, "n": 2.0},
                        {"xyz": [0.5, 0.0, 0.0], "a": 0.05, "b": 0.05, "n": 2.0},
                    ],
                }
            },
        },
        "values": {"aircraft-mass": 1.5, "gravity": 9.80665},
    }


def _result(document: dict[str, Any]) -> Validation:
    return validate_aircraft(AircraftInput.model_validate(copy.deepcopy(document)))


def _validate(document: dict[str, Any]) -> tuple[KernelError, ...]:
    return _result(document).errors


def _codes(errors: tuple[KernelError, ...]) -> list[str]:
    return [error.code for error in errors]


def _paths(errors: tuple[KernelError, ...]) -> list[str | None]:
    return [error.input_path for error in errors]


def test_an_admissible_aircraft_has_no_findings() -> None:
    result = _result(_document())
    assert result.errors == ()
    assert result.warnings == ()


class TestNonFinite:
    @pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
    def test_non_finite_chord_is_reported_at_its_path(self, bad: float) -> None:
        document = _document()
        document["airplane"]["wings"]["Main wing"]["x_secs"][1]["chord"] = bad
        errors = _validate(document)
        assert _paths(errors) == ['airplane.wings["Main wing"].x_secs[1].chord']
        assert _codes(errors) == ["non_finite_number"]
        assert errors[0].category is ErrorCategory.INVALID_INPUT
        assert errors[0].quantity is None
        assert errors[0].detail == {"value": str(bad)}

    def test_non_finite_tuple_element_gets_an_index(self) -> None:
        document = _document()
        document["airplane"]["wings"]["Main wing"]["x_secs"][0]["xyz_le"][1] = math.nan
        errors = _validate(document)
        assert _codes(errors) == ["non_finite_number"]
        assert _paths(errors) == ['airplane.wings["Main wing"].x_secs[0].xyz_le[1]']

    @pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
    @pytest.mark.parametrize("index", [0, 1, 2])
    def test_a_non_finite_moment_reference_point_is_reported_at_its_element(
        self, index: int, bad: float
    ) -> None:
        """airplane.xyz_ref is the moment reference point the ASB and AVL conversions read."""
        document = _document()
        reference = [0.0, 0.0, 0.0]
        reference[index] = bad
        document["airplane"]["xyz_ref"] = reference
        errors = _validate(document)
        assert _codes(errors) == ["non_finite_number"]
        assert _paths(errors) == [f"airplane.xyz_ref[{index}]"]
        assert errors[0].detail == {"value": str(bad)}

    def test_non_finite_value_is_reported_at_its_slug(self) -> None:
        document = _document()
        document["values"]["flight-speed"] = math.inf
        assert _paths(_validate(document)) == ["values.flight-speed"]

    def test_non_finite_fuselage_dimension_and_inline_airfoil_point(self) -> None:
        document = _document()
        document["airplane"]["fuselages"]["Body"]["x_secs"][1]["a"] = math.nan
        document["airplane"]["wings"]["Main wing"]["x_secs"][0]["airfoil"] = {
            "coordinates": [[1.0, 0.0], [0.0, math.inf], [1.0, 0.0]]
        }
        assert _paths(_validate(document)) == [
            'airplane.wings["Main wing"].x_secs[0].airfoil.coordinates[1][1]',
            'airplane.fuselages["Body"].x_secs[1].a',
        ]

    def test_all_findings_are_collected(self) -> None:
        document = _document()
        document["values"]["aircraft-mass"] = math.nan
        document["values"]["altitude"] = math.nan
        assert _paths(_validate(document)) == ["values.aircraft-mass", "values.altitude"]


class TestPositiveQuantities:
    @pytest.mark.parametrize("chord", [0.0, -0.1])
    def test_non_positive_chord_is_rejected(self, chord: float) -> None:
        document = _document()
        document["airplane"]["wings"]["Main wing"]["x_secs"][1]["chord"] = chord
        errors = _validate(document)
        assert _paths(errors) == ['airplane.wings["Main wing"].x_secs[1].chord']
        assert _codes(errors) == ["non_positive_length"]
        assert errors[0].category is ErrorCategory.INVALID_INPUT
        assert f"{chord}" in errors[0].message
        assert "must be > 0" in errors[0].message

    def test_positive_chord_is_accepted(self) -> None:
        document = _document()
        document["airplane"]["wings"]["Main wing"]["x_secs"][1]["chord"] = 1e-6
        assert _validate(document) == ()

    def test_values_are_checked_for_finiteness_only(self) -> None:
        # admissibility of a value (mass > 0, ...) comes from the canon model, not from here
        document = _document()
        document["values"] = {"aircraft-mass": -2.0, "altitude": 0.0, "gravity": 0.0}
        assert _validate(document) == ()

    def test_non_positive_detail_carries_the_value(self) -> None:
        document = _document()
        document["airplane"]["wings"]["Main wing"]["x_secs"][1]["chord"] = -0.1
        assert _validate(document)[0].detail == {"value": -0.1}

    def test_non_positive_chord_hint_names_the_bound(self) -> None:
        document = _document()
        document["airplane"]["wings"]["Main wing"]["x_secs"][1]["chord"] = 0.0
        assert "> 0" in _validate(document)[0].hint


class TestWingSections:
    def test_one_section_is_rejected(self) -> None:
        document = _document()
        del document["airplane"]["wings"]["Main wing"]["x_secs"][1]
        errors = _validate(document)
        assert _paths(errors) == ['airplane.wings["Main wing"].x_secs']
        assert _codes(errors) == ["too_few_sections"]
        assert errors[0].detail == {"value": 1.0}

    def test_no_section_is_rejected(self) -> None:
        document = _document()
        document["airplane"]["wings"]["Main wing"]["x_secs"] = []
        errors = _validate(document)
        assert _paths(errors) == ['airplane.wings["Main wing"].x_secs']
        assert _codes(errors) == ["too_few_sections"]
        assert errors[0].detail == {"value": 0.0}

    def test_two_sections_are_accepted(self) -> None:
        assert _validate(_document()) == ()

    def test_a_wing_without_span_is_rejected(self) -> None:
        document = _document()
        document["airplane"]["wings"]["Main wing"]["x_secs"][1]["xyz_le"] = [0.0, 0.0, 0.0]
        errors = _validate(document)
        assert _paths(errors) == ['airplane.wings["Main wing"].x_secs']
        assert _codes(errors) == ["non_positive_length"]
        assert errors[0].detail == {"value": 0.0}

    def test_a_chain_along_y_has_span(self) -> None:
        document = _document()
        document["airplane"]["wings"]["Main wing"]["x_secs"][1]["xyz_le"] = [0.0, 0.5, 0.0]
        assert _validate(document) == ()

    def test_a_chain_along_x_only_has_length_but_two_sections_at_one_station(self) -> None:
        """The chain has a length (no non_positive_length), but both sections sit at one spanwise
        station: the section between them has no span and no area (#1342)."""
        document = _document()
        document["airplane"]["wings"]["Main wing"]["x_secs"][1]["xyz_le"] = [0.5, 0.0, 0.0]
        errors = _validate(document)
        assert _codes(errors) == ["duplicate_section"]
        assert _paths(errors) == ['airplane.wings["Main wing"].x_secs[1]']

    def test_a_chain_along_z_has_span_but_is_no_main_wing(self) -> None:
        """A vertical chain has a length (no non_positive_length); as a main wing it is refused by
        the canon rule main-wing-spanwise-extent, as a fin it is fine."""
        document = _document()
        document["airplane"]["wings"]["Main wing"]["x_secs"][1]["xyz_le"] = [0.0, 0.0, 0.5]
        assert _codes(_validate(document)) == ["main_wing_without_spanwise_extent"]

    def test_two_adjacent_sections_at_one_station_are_refused(self) -> None:
        """An exact duplicate gives AeroBuildup a section of zero span: NaN (#1342)."""
        document = _document()
        wing = document["airplane"]["wings"]["Main wing"]
        wing["x_secs"].insert(1, _xsec(0.0, chord=0.15))
        errors = _validate(document)
        assert _codes(errors) == ["duplicate_section"]
        assert _paths(errors) == ['airplane.wings["Main wing"].x_secs[1]']
        assert errors[0].category is ErrorCategory.INVALID_INPUT
        assert "x_secs[0]" in errors[0].message

    def test_a_fin_station_is_its_height(self) -> None:
        """A fin spreads in z: two sections at one y but different z are two stations, two at
        one y and one z are a duplicate, also when x differs."""
        document = _document()
        document["airplane"]["wings"]["Fin"] = {
            "name": "Fin",
            "surface_type": "vertical_tail",
            "symmetric": False,
            "x_secs": [
                {"xyz_le": [0.5, 0.0, 0.0], "chord": 0.1, "twist": 0.0, "airfoil": NACA},
                {"xyz_le": [0.55, 0.0, 0.1], "chord": 0.08, "twist": 0.0, "airfoil": NACA},
            ],
        }
        assert _validate(document) == ()
        document["airplane"]["wings"]["Fin"]["x_secs"].append(
            {"xyz_le": [0.6, 0.0, 0.1], "chord": 0.05, "twist": 0.0, "airfoil": NACA}
        )
        errors = _validate(document)
        assert _codes(errors) == ["duplicate_section"]
        assert _paths(errors) == ['airplane.wings["Fin"].x_secs[2]']

    def test_sections_apart_in_the_span_are_no_duplicate(self) -> None:
        document = _document()
        document["airplane"]["wings"]["Main wing"]["x_secs"].insert(1, _xsec(1e-6))
        assert _validate(document) == ()

    def test_span_is_the_summed_length_of_the_chain(self) -> None:
        # out and back: the end points coincide, the chain is 1.0 m long
        document = _document()
        wing = document["airplane"]["wings"]["Main wing"]
        wing["x_secs"].append(_xsec(0.0))
        assert _validate(document) == ()
        wing["x_secs"][1]["xyz_le"] = [0.0, 0.0, 0.0]
        assert _codes(_validate(document)) == ["non_positive_length"]


class TestPaths:
    def test_wing_key_is_json_escaped(self) -> None:
        document = _document()
        wing = document["airplane"]["wings"].pop("Main wing")
        key = 'Wing "A"\\ ä'
        wing["name"] = key
        wing["x_secs"][0]["chord"] = math.nan
        document["airplane"]["wings"][key] = wing
        assert _paths(_validate(document)) == [
            'airplane.wings["Wing \\"A\\"\\\\ ä"].x_secs[0].chord'
        ]

    def test_slug_values_key_is_dotted_and_any_other_is_bracketed(self) -> None:
        document = _document()
        document["values"]["Odd key"] = math.nan
        document["values"]['q"x'] = math.nan
        document["values"]["Aircraft-Mass"] = math.nan
        assert sorted(path for path in _paths(_validate(document)) if path) == [
            'values["Aircraft-Mass"]',
            'values["Odd key"]',
            'values["q\\"x"]',
        ]


class TestKernelReadFieldsOnly:
    """A check exists only for a field the kernel reads (ch. 8.11)."""

    def test_cad_only_fields_are_not_checked(self) -> None:
        document = _document()
        x_sec = document["airplane"]["wings"]["Main wing"]["x_secs"][0]
        nan = math.nan
        servo = dict.fromkeys(
            [
                "length",
                "width",
                "height",
                "leading_length",
                "latch_z",
                "latch_x",
                "latch_thickness",
                "latch_length",
                "cable_z",
                "screw_hole_lx",
                "screw_hole_d",
            ],
            nan,
        )
        x_sec["trailing_edge_device"] = {
            "servo": servo,
            "hinge_spacing": nan,
            "side_spacing_root": nan,
            "side_spacing_tip": nan,
            "positive_deflection_deg": nan,
            "negative_deflection_deg": nan,
            "trailing_edge_offset_factor": nan,
        }
        x_sec["spare_list"] = [
            {"spare_support_dimension_width": nan, "spare_support_dimension_height": nan}
        ]
        x_sec["turbulator"] = {"position_root": nan, "height_mm": nan}
        document["airplane"]["wings"]["Main wing"]["x_secs"].append(_xsec(1.0))
        assert _validate(document) == ()

    def test_trailing_edge_device_deflection_must_be_finite(self) -> None:
        document = _document()
        x_sec = document["airplane"]["wings"]["Main wing"]["x_secs"][0]
        x_sec["trailing_edge_device"] = {"deflection_deg": math.inf}
        assert _paths(_validate(document)) == [
            'airplane.wings["Main wing"].x_secs[0].trailing_edge_device.deflection_deg'
        ]

    def test_only_cad_only_fields_have_a_format_alias(self) -> None:
        """Walked fields keep the format's name, so a path matches the caller's document."""
        for model in vars(geometry).values():
            if not (isinstance(model, type) and issubclass(model, BaseModel)):
                continue
            for name, field in model.model_fields.items():
                if field.validation_alias is not None:
                    assert name in UNREAD_FIELDS.get(model, frozenset()), (model, name)


_TED_READ_FLOATS = [
    "rel_chord_root",
    "rel_chord_tip",
    "mix_gain_primary",
    "mix_gain_secondary",
    "deflection_deg",
]
_TED_UNREAD_FLOATS = [
    "rel_chord_servo_position",
    "rel_length_servo_position",
    "hinge_spacing",
    "side_spacing_root",
    "side_spacing_tip",
    "positive_deflection_deg",
    "negative_deflection_deg",
    "trailing_edge_offset_factor",
    "differential_ratio",
]


class TestTrailingEdgeDeviceReadSet:
    """The kernel reads exactly role, hinge line, symmetric, mixing gains and (to report) the angle."""

    @pytest.mark.parametrize("field", _TED_READ_FLOATS)
    def test_nan_in_a_read_field_is_a_finding(self, field: str) -> None:
        document = _document()
        x_sec = document["airplane"]["wings"]["Main wing"]["x_secs"][0]
        x_sec["trailing_edge_device"] = {field: math.nan}
        assert _paths(_validate(document)) == [
            f'airplane.wings["Main wing"].x_secs[0].trailing_edge_device.{field}'
        ]

    @pytest.mark.parametrize("field", _TED_UNREAD_FLOATS)
    def test_nan_in_an_unread_field_is_no_finding(self, field: str) -> None:
        document = _document()
        x_sec = document["airplane"]["wings"]["Main wing"]["x_secs"][0]
        x_sec["trailing_edge_device"] = {field: math.nan}
        assert _validate(document) == ()

    def test_every_float_field_is_classified(self) -> None:
        """A new float field on the device must be put on one list, read or unread."""
        classified = set(_TED_READ_FLOATS) | set(_TED_UNREAD_FLOATS)
        aliases = {
            "hinge_spacing_m": "hinge_spacing",
            "side_spacing_root_m": "side_spacing_root",
            "side_spacing_tip_m": "side_spacing_tip",
        }
        floats = {
            aliases.get(name, name)
            for name, field in geometry.TrailingEdgeDevice.model_fields.items()
            if "float" in str(field.annotation)
        }
        assert floats == classified


class TestFuselage:
    @pytest.mark.parametrize("axis", ["a", "b"])
    @pytest.mark.parametrize("size", [0.0, -0.05])
    def test_non_positive_semi_axis_is_rejected_at_an_interior_section(
        self, axis: str, size: float
    ) -> None:
        document = _document()
        sections = document["airplane"]["fuselages"]["Body"]["x_secs"]
        sections.insert(1, {"xyz": [0.25, 0.0, 0.0], "a": 0.05, "b": 0.05, "n": 2.0})
        sections[1][axis] = size
        errors = _validate(document)
        assert _paths(errors) == [f'airplane.fuselages["Body"].x_secs[1].{axis}']
        assert _codes(errors) == ["non_positive_length"]


class TestNotFindings:
    """Fields the kernel does not read or judge never produce an error (ch. 8.11)."""

    @pytest.mark.parametrize(("positive", "negative"), [(0.0, 0.0), (0.0, -5.0), (-3.0, 7.0)])
    def test_odd_but_finite_stops_are_no_finding(self, positive: float, negative: float) -> None:
        document = _document()
        x_sec = document["airplane"]["wings"]["Main wing"]["x_secs"][0]
        x_sec["trailing_edge_device"] = {
            "positive_deflection_deg": positive,
            "negative_deflection_deg": negative,
        }
        result = _result(document)
        assert result.errors == ()
        assert result.warnings == ()

    @pytest.mark.parametrize("mass", [0.0, -1.0])
    def test_non_positive_geometry_mass_is_no_finding(self, mass: float) -> None:
        document = _document()
        document["airplane"]["total_mass_kg"] = mass
        assert _validate(document) == ()

    @pytest.mark.parametrize("count", [0, -2])
    def test_number_interpolation_points_is_not_validated(self, count: int) -> None:
        document = _document()
        document["airplane"]["wings"]["Main wing"]["x_secs"][0]["number_interpolation_points"] = (
            count
        )
        assert _validate(document) == ()

    def test_device_and_control_surface_may_disagree(self) -> None:
        document = _document()
        x_sec = document["airplane"]["wings"]["Main wing"]["x_secs"][0]
        x_sec["trailing_edge_device"] = {"role": "aileron", "symmetric": False}
        x_sec["control_surface"] = {"name": "flap", "deflection": 0.0, "symmetric": True}
        result = _result(document)
        assert result.errors == ()
        assert result.warnings == ()

    def test_disagreeing_deflections_are_no_error(self) -> None:
        document = _document()
        x_sec = document["airplane"]["wings"]["Main wing"]["x_secs"][0]
        x_sec["trailing_edge_device"] = {"deflection_deg": 5.0}
        x_sec["control_surface"] = {"name": "aileron", "deflection": -3.0}
        assert _validate(document) == ()


class TestFuselageExponent:
    @pytest.mark.parametrize("field", ["n", "n_lower"])
    @pytest.mark.parametrize("exponent", [0.0, -2.0])
    def test_non_positive_exponent_is_rejected(self, field: str, exponent: float) -> None:
        document = _document()
        document["airplane"]["fuselages"]["Body"]["x_secs"][0][field] = exponent
        errors = _validate(document)
        assert _paths(errors) == [f'airplane.fuselages["Body"].x_secs[0].{field}']
        assert _codes(errors) == ["non_positive_exponent"]
        assert errors[0].detail == {"value": exponent}

    def test_positive_exponents_are_accepted(self) -> None:
        document = _document()
        document["airplane"]["fuselages"]["Body"]["x_secs"][0]["n_lower"] = 1.04
        assert _validate(document) == ()


class TestFuselageSections:
    @pytest.mark.parametrize("count", [0, 1])
    def test_fewer_than_two_sections_are_rejected(self, count: int) -> None:
        document = _document()
        sections = document["airplane"]["fuselages"]["Body"]["x_secs"]
        del sections[count:]
        errors = _validate(document)
        assert _paths(errors) == ['airplane.fuselages["Body"].x_secs']
        assert _codes(errors) == ["too_few_sections"]


class TestNames:
    def test_a_differing_name_is_a_label_and_no_finding(self) -> None:
        document = _document()
        document["airplane"]["wings"]["Main wing"]["name"] = "Other"
        document["airplane"]["fuselages"]["Body"]["name"] = "Other"
        assert _validate(document) == ()


class TestSegmentDetails:
    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("trailing_edge_device", {}),
            ("spare_list", []),
            ("turbulator", {"position_root": 0.3}),
        ],
    )
    def test_last_section_carries_no_segment_details(self, field: str, value: object) -> None:
        document = _document()
        document["airplane"]["wings"]["Main wing"]["x_secs"][1][field] = value
        errors = _validate(document)
        assert _paths(errors) == [f'airplane.wings["Main wing"].x_secs[1].{field}']
        assert _codes(errors) == ["segment_on_last_section"]

    def test_details_on_an_inner_section_are_accepted(self) -> None:
        document = _document()
        wing = document["airplane"]["wings"]["Main wing"]
        wing["x_secs"][0]["trailing_edge_device"] = {}
        wing["x_secs"][0]["spare_list"] = []
        wing["x_secs"][0]["turbulator"] = {"position_root": 0.3}
        assert _validate(document) == ()


class TestControlSurface:
    def test_control_surface_needs_a_trailing_edge_device(self) -> None:
        document = _document()
        document["airplane"]["wings"]["Main wing"]["x_secs"][0]["control_surface"] = {
            "name": "aileron"
        }
        errors = _validate(document)
        assert _paths(errors) == ['airplane.wings["Main wing"].x_secs[0].control_surface']
        assert _codes(errors) == ["control_surface_without_device"]

    def test_control_surface_with_a_device_is_accepted(self) -> None:
        document = _document()
        x_sec = document["airplane"]["wings"]["Main wing"]["x_secs"][0]
        x_sec["control_surface"] = {"name": "aileron"}
        x_sec["trailing_edge_device"] = {"role": "aileron"}
        assert _validate(document) == ()


def _with_roles(document: dict[str, Any], roles: list[str | None], wing: str = "Main wing") -> None:
    """Give the sections of a wing the device roles in order (``None``: no device).

    The last section ends the wing and carries no device, so one more section is appended.
    """
    wings = document["airplane"]["wings"]
    x_secs = [_xsec(0.2 * index) for index in range(len(roles) + 1)]
    for x_sec, role in zip(x_secs, roles, strict=False):
        if role is not None:
            x_sec["trailing_edge_device"] = {"role": role}
    wings[wing]["x_secs"] = x_secs


class TestFlaperonExclusivity:
    """A flaperon is the mix of flap and aileron: flaperons XOR (ailerons + flaps) (D9/D10, #1439)."""

    def test_flaperon_with_separate_flap_and_aileron_is_refused(self) -> None:
        document = _document()
        _with_roles(document, ["flaperon", "flap", "aileron", None])
        errors = _validate(document)
        assert _codes(errors) == ["flaperon_with_flap_or_aileron"]
        assert _paths(errors) == ["airplane.wings"]
        assert errors[0].category is ErrorCategory.INVALID_INPUT
        assert "Main wing" in errors[0].message
        for role in ("flaperon", "flap", "aileron"):
            assert role in errors[0].message

    @pytest.mark.parametrize("other", ["flap", "aileron", "elevon"])
    def test_flaperon_with_one_other_device_is_refused(self, other: str) -> None:
        document = _document()
        _with_roles(document, ["flaperon", other])
        assert _codes(_validate(document)) == ["flaperon_with_flap_or_aileron"]

    def test_the_conflict_counts_over_the_whole_airplane(self) -> None:
        document = _document()
        document["airplane"]["wings"]["Tail"] = {
            "name": "Tail",
            "surface_type": "horizontal_tail",
            "x_secs": [_xsec(0.0), _xsec(0.3)],
        }
        _with_roles(document, ["flaperon"])
        _with_roles(document, ["aileron"], wing="Tail")
        errors = _validate(document)
        assert _codes(errors) == ["flaperon_with_flap_or_aileron"]
        assert "Tail" in errors[0].message
        assert "Main wing" in errors[0].message

    def test_flaperons_alone_are_admissible(self) -> None:
        document = _document()
        _with_roles(document, ["flaperon", "flaperon"])
        assert _validate(document) == ()

    def test_flap_and_aileron_without_flaperon_are_admissible(self) -> None:
        document = _document()
        _with_roles(document, ["flap", "aileron"])
        assert _validate(document) == ()


DIAMOND = [[1.0, 0.0], [0.5, 0.06], [0.0, 0.0], [0.5, -0.06], [1.0, 0.0]]


def _with_airfoil(airfoil: object) -> dict[str, Any]:
    document = _document()
    document["airplane"]["wings"]["Main wing"]["x_secs"][1]["airfoil"] = airfoil
    return document


_AIRFOIL_PATH = 'airplane.wings["Main wing"].x_secs[1].airfoil'


class TestAirfoilDesignation:
    @pytest.mark.parametrize("name", ["naca2412", "NACA2412", "NaCa0012"])
    def test_naca_designations_are_accepted(self, name: str) -> None:
        assert _validate(_with_airfoil(name)) == ()

    @pytest.mark.parametrize(
        "name",
        [
            "airfoils/e387.dat",
            "NACA 2412",
            "naca241",
            "naca23012",
            "2412",
            "",
            "naca63-412",
            " naca2412",
            "naca\uff12\uff14\uff11\uff12",  # full-width digits
            "naca\u0662\u0664\u0661\u0662",  # Arabic-Indic digits
        ],
    )
    def test_anything_else_is_unresolved(self, name: str) -> None:
        errors = _validate(_with_airfoil(name))
        assert _paths(errors) == [_AIRFOIL_PATH]
        assert _codes(errors) == ["unresolved_airfoil"]
        assert errors[0].category is ErrorCategory.INVALID_INPUT

    @pytest.mark.parametrize("name", ["naca0000", "NACA2400"])
    def test_zero_thickness_digits_are_rejected(self, name: str) -> None:
        errors = _validate(_with_airfoil(name))
        assert _paths(errors) == [_AIRFOIL_PATH]
        assert _codes(errors) == ["non_positive_thickness"]


class TestInlineAirfoil:
    def test_closed_contour_with_thickness_is_accepted(self) -> None:
        assert _validate(_with_airfoil({"coordinates": DIAMOND})) == ()

    @pytest.mark.parametrize("which", [0, -1])
    def test_end_point_short_of_the_largest_x_is_rejected(self, which: int) -> None:
        coordinates = [list(point) for point in DIAMOND]
        coordinates[which][0] = 0.99
        errors = _validate(_with_airfoil({"coordinates": coordinates}))
        assert _paths(errors) == [f"{_AIRFOIL_PATH}.coordinates"]
        assert _codes(errors) == ["invalid_airfoil_contour"]

    def test_contour_starting_at_the_leading_edge_is_one_finding(self) -> None:
        """One code for one cause: the thickness of a contour that fails the rule is not computed."""
        from_leading_edge = [[0.0, 0.0], [0.5, 0.06], [1.0, 0.0], [0.5, -0.06], [0.0, 0.0]]
        errors = _validate(_with_airfoil({"coordinates": from_leading_edge}))
        assert _codes(errors) == ["invalid_airfoil_contour"]

    def test_two_identical_points_fail_the_point_count_rule_alone(self) -> None:
        """First and last point are both at the largest x here, so only the count can reject it."""
        errors = _validate(_with_airfoil({"coordinates": [[1.0, 0.0], [1.0, 0.0]]}))
        assert _codes(errors) == ["invalid_airfoil_contour"]

    @pytest.mark.parametrize("which", [0, -1])
    def test_an_end_point_one_ulp_short_of_the_largest_x_is_rejected(self, which: int) -> None:
        """The comparison is exact: no tolerance is invented."""
        coordinates = [list(point) for point in DIAMOND]
        coordinates[which][0] = math.nextafter(1.0, 0.0)
        coordinates[-1 - which][0] = 1.0
        errors = _validate(_with_airfoil({"coordinates": coordinates}))
        assert _codes(errors) == ["invalid_airfoil_contour"]

    def test_offset_stations_with_zero_thickness_are_rejected(self) -> None:
        """Upper and lower stations differ, so the lower surface is interpolated between them."""
        v_shape = [[1, 0], [0.75, -0.025], [0.25, -0.025], [0, 0], [0.5, -0.05], [1, 0]]
        errors = _validate(_with_airfoil({"coordinates": v_shape}))
        assert _codes(errors) == ["non_positive_thickness"]

    def test_vertical_leading_edge_is_measured_without_raising(self) -> None:
        """Two points share x = 0 on the lower surface: the interpolation must not divide by 0."""
        blunt_nose = [[1, 0], [0.5, 0.05], [0, 0.01], [0, -0.01], [0.5, -0.05], [1, 0]]
        assert _validate(_with_airfoil({"coordinates": blunt_nose})) == ()

    def test_the_point_count_is_reported_even_when_a_coordinate_is_not_finite(self) -> None:
        """The count is its own cause; only the checks that need finite values are skipped."""
        errors = _validate(_with_airfoil({"coordinates": [[1.0, 0.0], [0.0, math.nan]]}))
        assert sorted(_codes(errors)) == ["invalid_airfoil_contour", "non_finite_number"]

    def test_non_finite_values_skip_the_end_point_rule_and_the_measure(self) -> None:
        coordinates = [[0.0, math.nan], [0.5, 0.06], [1.0, 0.0], [0.5, -0.06], [0.0, 0.0]]
        assert _codes(_validate(_with_airfoil({"coordinates": coordinates}))) == [
            "non_finite_number"
        ]

    def test_equal_x_on_a_surface_takes_the_first_point_along_the_surface(self) -> None:
        """A vertical step at the nose: y must not decide which side of it is measured.

        The lower surface starts at the leading-edge point (0, 0.2) and steps down to (0, -0.2).
        The first point along the surface wins at x = 0, so the thickness there is 0; picking by
        y would measure 0.4 and hide that the whole contour is flat.
        """
        step = [[1, 0], [0.5, 0], [0, 0.2], [0, -0.2], [0.5, 0], [1, 0]]
        (error,) = _validate(_with_airfoil({"coordinates": step}))
        assert error.code == "non_positive_thickness"
        assert error.detail == {"value": 0.0}

    def test_a_step_on_the_lower_surface_is_measured_at_its_first_point(self) -> None:
        """Hand-computed: lower surface (0,0) (0.5,-0.05) (0.5,-0.02) (1,0), upper (0,0) (0.5,-0.03) (1,0).

        At x = 0.5 the first point along the lower surface wins, y = -0.05, so the thickness
        there is -0.03 - (-0.05) = 0.02 > 0 and the contour is admissible. Taking the last point
        (y = -0.02) would give -0.01, a maximum of 0, and a false rejection.
        """
        step = [[1, 0], [0.5, -0.03], [0, 0], [0.5, -0.05], [0.5, -0.02], [1, 0]]
        assert _validate(_with_airfoil({"coordinates": step})) == ()

    def test_blunt_trailing_edge_is_accepted(self) -> None:
        blunt = [[1.0, 0.01], [0.5, 0.06], [0.0, 0.0], [0.5, -0.06], [1.0, -0.01]]
        assert _validate(_with_airfoil({"coordinates": blunt})) == ()

    def test_interior_point_beyond_the_end_points_is_rejected(self) -> None:
        coordinates = [[0.9, 0.0], [1.0, 0.06], [0.0, 0.0], [0.5, -0.06], [0.9, 0.0]]
        errors = _validate(_with_airfoil({"coordinates": coordinates}))
        assert _codes(errors) == ["invalid_airfoil_contour"]

    @pytest.mark.parametrize("count", [0, 1, 2])
    def test_fewer_than_three_points_are_rejected(self, count: int) -> None:
        coordinates = [[1.0, 0.0], [0.0, 0.0], [1.0, 0.0]][:count]
        errors = _validate(_with_airfoil({"coordinates": coordinates}))
        assert _codes(errors) == ["invalid_airfoil_contour"]

    def test_the_point_minimum_comes_from_the_canon_parameter(self) -> None:
        """Two points fail the count of 3; with the minimum overridden to 2 the count passes.

        Both ends lie at the largest x and the contour has no extent in y, so the thickness is
        0 and only non_positive_thickness remains.
        """
        document = _with_airfoil({"coordinates": [[1.0, 0.0], [1.0, 0.0]]})
        assert _codes(_validate(document)) == ["invalid_airfoil_contour"]
        document["rule_overrides"] = {"airfoil-resolvable.min_contour_points": 2.0}
        assert _codes(_validate(document)) == ["non_positive_thickness"]

    def test_three_points_closed_with_zero_thickness_are_rejected(self) -> None:
        errors = _validate(_with_airfoil({"coordinates": [[1.0, 0.0], [0.0, 0.0], [1.0, 0.0]]}))
        assert _paths(errors) == [f"{_AIRFOIL_PATH}.coordinates"]
        assert _codes(errors) == ["non_positive_thickness"]

    def test_reversed_contour_message_names_the_selig_rule(self) -> None:
        reversed_diamond = [[1.0, 0.0], [0.5, -0.06], [0.0, 0.0], [0.5, 0.06], [1.0, 0.0]]
        (error,) = _validate(_with_airfoil({"coordinates": reversed_diamond}))
        assert error.code == "non_positive_thickness"
        assert "Selig order" in error.message

    def test_flat_contour_has_no_thickness(self) -> None:
        flat = [[1.0, 0.0], [0.5, 0.0], [0.0, 0.0], [0.5, 0.0], [1.0, 0.0]]
        assert _codes(_validate(_with_airfoil({"coordinates": flat}))) == ["non_positive_thickness"]

    def test_cambered_zero_thickness_curve_has_no_thickness(self) -> None:
        # upper and lower coincide on a cambered line: y-range is > 0 but thickness is 0
        line = [[1.0, 0.0], [0.5, 0.05], [0.0, 0.0], [0.5, 0.05], [1.0, 0.0]]
        assert _codes(_validate(_with_airfoil({"coordinates": line}))) == ["non_positive_thickness"]

    def test_non_finite_point_is_only_a_non_finite_finding(self) -> None:
        coordinates = [[1.0, 0.0], [0.5, math.nan], [0.0, 0.0], [0.5, -0.06], [1.0, 0.0]]
        assert _codes(_validate(_with_airfoil({"coordinates": coordinates}))) == [
            "non_finite_number"
        ]


class TestConflictingMass:
    def test_differing_masses_warn_with_both_values(self) -> None:
        document = _document()
        document["airplane"]["total_mass_kg"] = 2.0
        (warning,) = _result(document).warnings
        assert warning.code == "conflicting_mass"
        assert warning.severity is WarningSeverity.NOTICE
        assert warning.origin == "aircraft-mass"
        assert warning.detail == {"aircraft_mass_kg": 1.5, "geometry_total_mass_kg": 2.0}
        assert "1.5" in warning.message
        assert "2.0" in warning.message

    def test_a_passed_mass_above_the_stored_one_warns_too(self) -> None:
        """The notice is for any difference, not only for a what-if mass below the geometry's."""
        document = _document()
        document["values"]["aircraft-mass"] = 2.5
        document["airplane"]["total_mass_kg"] = 2.0
        result = _result(document)
        assert result.errors == ()
        (warning,) = result.warnings
        assert warning.code == "conflicting_mass"
        assert warning.severity is WarningSeverity.NOTICE
        assert warning.origin == "aircraft-mass"
        assert warning.detail == {"aircraft_mass_kg": 2.5, "geometry_total_mass_kg": 2.0}

    def test_equal_masses_do_not_warn(self) -> None:
        document = _document()
        document["airplane"]["total_mass_kg"] = 1.5
        assert _result(document).warnings == ()

    def test_the_comparison_is_exact(self) -> None:
        document = _document()
        document["airplane"]["total_mass_kg"] = math.nextafter(1.5, 2.0)
        assert _codes_of_warnings(_result(document)) == ["conflicting_mass"]

    def test_the_comparison_is_exact_below_the_passed_mass_too(self) -> None:
        document = _document()
        document["airplane"]["total_mass_kg"] = math.nextafter(1.5, 1.0)
        assert _codes_of_warnings(_result(document)) == ["conflicting_mass"]

    def test_a_missing_mass_on_either_side_does_not_warn(self) -> None:
        document = _document()
        assert _result(document).warnings == ()  # no geometry mass
        document["airplane"]["total_mass_kg"] = 2.0
        del document["values"]["aircraft-mass"]
        assert _result(document).warnings == ()  # no passed mass

    def test_a_non_finite_mass_is_an_error_and_no_warning(self) -> None:
        document = _document()
        document["airplane"]["total_mass_kg"] = math.nan
        result = _result(document)
        assert _paths(result.errors) == ["airplane.total_mass_kg"]
        assert result.warnings == ()


def _codes_of_warnings(result: Validation) -> list[str]:
    return [warning.code for warning in result.warnings]


class TestFuselageSectionEquivalent:
    """A section with two shape exponents is replaced by an equivalent one: declared (gh-1307)."""

    def test_two_exponents_warn_once_naming_section_and_exponents(self) -> None:
        document = _document()
        section = document["airplane"]["fuselages"]["Body"]["x_secs"][1]
        section["n"] = 2.0
        section["n_lower"] = 6.0
        (warning,) = _result(document).warnings
        assert warning.code == "fuselage_section_equivalent"
        assert warning.severity is WarningSeverity.NOTICE
        assert warning.origin == "airplane"
        assert warning.detail == {
            "section": 'airplane.fuselages["Body"].x_secs[1]',
            "n": 2.0,
            "n_lower": 6.0,
            "n_equivalent": equivalent_exponent(2.0, 6.0),
        }
        assert 'airplane.fuselages["Body"].x_secs[1]' in warning.message
        assert "6.0" in warning.message

    @pytest.mark.parametrize("n_lower", [None, 2.0])
    def test_equal_or_missing_lower_exponent_does_not_warn(self, n_lower: float | None) -> None:
        document = _document()
        document["airplane"]["fuselages"]["Body"]["x_secs"][1]["n_lower"] = n_lower
        assert _result(document).warnings == ()

    def test_every_substituted_section_warns(self) -> None:
        document = _document()
        for section in document["airplane"]["fuselages"]["Body"]["x_secs"]:
            section["n_lower"] = 3.0
        warnings = _result(document).warnings
        assert [w.code for w in warnings] == ["fuselage_section_equivalent"] * 2
        assert [w.detail["section"] for w in warnings] == [
            'airplane.fuselages["Body"].x_secs[0]',
            'airplane.fuselages["Body"].x_secs[1]',
        ]

    def test_a_non_positive_exponent_is_an_error_and_no_warning(self) -> None:
        document = _document()
        document["airplane"]["fuselages"]["Body"]["x_secs"][1]["n_lower"] = -1.0
        result = _result(document)
        assert _codes(result.errors) == ["non_positive_exponent"]
        assert result.warnings == ()


class TestPassedMassNonFinite:
    @pytest.mark.parametrize("bad", [math.nan, math.inf])
    def test_a_non_finite_passed_mass_is_an_error_and_no_warning(self, bad: float) -> None:
        document = _document()
        document["airplane"]["total_mass_kg"] = 2.0
        document["values"]["aircraft-mass"] = bad
        result = _result(document)
        assert _paths(result.errors) == ["values.aircraft-mass"]
        assert _codes(result.errors) == ["non_finite_number"]
        assert result.warnings == ()


class TestGeometryDeflectionIgnored:
    def test_device_deflection_warns_once_with_path_and_angle(self) -> None:
        document = _document()
        x_sec = document["airplane"]["wings"]["Main wing"]["x_secs"][0]
        x_sec["trailing_edge_device"] = {"deflection_deg": 12.5}
        (warning,) = _result(document).warnings
        assert warning.code == "geometry_deflection_ignored"
        assert warning.severity is WarningSeverity.NOTICE
        assert warning.origin == "airplane"
        assert warning.detail == {
            "device": 'airplane.wings["Main wing"].x_secs[0].trailing_edge_device',
            "deflection_deg": 12.5,
        }

    def test_control_surface_deflection_warns(self) -> None:
        document = _document()
        x_sec = document["airplane"]["wings"]["Main wing"]["x_secs"][0]
        x_sec["trailing_edge_device"] = {}
        x_sec["control_surface"] = {"name": "aileron", "deflection": -3.0}
        (warning,) = _result(document).warnings
        assert warning.detail == {
            "device": 'airplane.wings["Main wing"].x_secs[0].control_surface',
            "deflection_deg": -3.0,
        }

    def test_both_views_of_one_device_warn_once(self) -> None:
        document = _document()
        x_sec = document["airplane"]["wings"]["Main wing"]["x_secs"][0]
        x_sec["trailing_edge_device"] = {"deflection_deg": 5.0}
        x_sec["control_surface"] = {"name": "aileron", "deflection": 5.0}
        (warning,) = _result(document).warnings
        assert warning.detail["deflection_deg"] == 5.0
        assert str(warning.detail["device"]).endswith("trailing_edge_device")

    def test_zero_or_absent_deflection_does_not_warn(self) -> None:
        document = _document()
        x_sec = document["airplane"]["wings"]["Main wing"]["x_secs"][0]
        x_sec["trailing_edge_device"] = {"deflection_deg": 0.0}
        x_sec["control_surface"] = {"name": "aileron"}
        document["airplane"]["wings"]["Main wing"]["x_secs"][1]["control_surface"] = None
        assert _result(document).warnings == ()
        x_sec["trailing_edge_device"] = {"deflection_deg": None}
        assert _result(document).warnings == ()

    def test_non_finite_deflection_is_an_error_and_no_warning(self) -> None:
        document = _document()
        x_sec = document["airplane"]["wings"]["Main wing"]["x_secs"][0]
        x_sec["trailing_edge_device"] = {"deflection_deg": math.nan}
        result = _result(document)
        assert _codes(result.errors) == ["non_finite_number"]
        assert result.warnings == ()


class TestOrder:
    def test_findings_follow_the_document_then_values_by_slug(self) -> None:
        document = _document()
        document["airplane"]["total_mass_kg"] = math.nan
        wing = document["airplane"]["wings"]["Main wing"]
        wing["x_secs"][0]["chord"] = 0.0
        wing["x_secs"][0]["airfoil"] = "e387.dat"
        wing["x_secs"][1]["xyz_le"][2] = math.inf
        document["airplane"]["fuselages"]["Body"]["x_secs"][0][
            "b"
        ] = -0.05  # 0 is allowed at an end
        document["values"] = {"b-value": math.nan, "a-value": math.nan}
        assert _paths(_validate(document)) == [
            "airplane.total_mass_kg",
            'airplane.wings["Main wing"].x_secs[0].chord',
            'airplane.wings["Main wing"].x_secs[0].airfoil',
            'airplane.wings["Main wing"].x_secs[1].xyz_le[2]',
            'airplane.fuselages["Body"].x_secs[0].b',
            "values.a-value",
            "values.b-value",
        ]


class TestSeveralDevices:
    def test_two_devices_in_one_wing_give_two_warnings(self) -> None:
        document = _document()
        wing = document["airplane"]["wings"]["Main wing"]
        wing["x_secs"].append(_xsec(1.0))
        wing["x_secs"][0]["trailing_edge_device"] = {"deflection_deg": 4.0}
        wing["x_secs"][1]["trailing_edge_device"] = {"deflection_deg": -4.0}
        warnings = _result(document).warnings
        assert [w.detail["device"] for w in warnings] == [
            'airplane.wings["Main wing"].x_secs[0].trailing_edge_device',
            'airplane.wings["Main wing"].x_secs[1].trailing_edge_device',
        ]

    def test_devices_on_two_wings_give_two_warnings(self) -> None:
        document = _document()
        other = copy.deepcopy(document["airplane"]["wings"]["Main wing"])
        other["name"] = "Tail"
        document["airplane"]["wings"]["Tail"] = other
        for wing in document["airplane"]["wings"].values():
            wing["x_secs"][0]["trailing_edge_device"] = {"deflection_deg": 4.0}
        warnings = _result(document).warnings
        assert [w.detail["device"] for w in warnings] == [
            'airplane.wings["Main wing"].x_secs[0].trailing_edge_device',
            'airplane.wings["Tail"].x_secs[0].trailing_edge_device',
        ]


class TestLogging:
    def test_findings_are_results_not_log_events(self, caplog: pytest.LogCaptureFixture) -> None:
        document = _document()
        document["airplane"]["total_mass_kg"] = 2.0
        document["airplane"]["wings"]["Main wing"]["x_secs"][0]["chord"] = -1.0
        document["airplane"]["wings"]["Main wing"]["x_secs"][0]["trailing_edge_device"] = {
            "deflection_deg": 3.0
        }
        with caplog.at_level(logging.DEBUG, logger="aero_kernel"):
            result = _result(document)
        assert result.errors
        assert result.warnings
        records = [r for r in caplog.records if r.name == "aero_kernel.validate"]
        assert records
        assert {r.levelno for r in records} == {logging.DEBUG}


class TestFuselageEnds:
    """A lofted fuselage closes to a point or a line at its ends (team-lead 2026-10-22)."""

    @staticmethod
    def _three_sections() -> dict[str, Any]:
        document = _document()
        sections = document["airplane"]["fuselages"]["Body"]["x_secs"]
        sections.insert(1, {"xyz": [0.25, 0.0, 0.0], "a": 0.05, "b": 0.05, "n": 2.0})
        return document

    @pytest.mark.parametrize("index", [0, 2])
    @pytest.mark.parametrize("axis", ["a", "b"])
    def test_a_zero_semi_axis_is_allowed_at_the_first_and_last_section(
        self, index: int, axis: str
    ) -> None:
        document = self._three_sections()
        document["airplane"]["fuselages"]["Body"]["x_secs"][index][axis] = 0.0
        assert _validate(document) == ()

    @pytest.mark.parametrize("index", [0, 2])
    def test_both_semi_axes_zero_closes_the_end_to_a_point(self, index: int) -> None:
        document = self._three_sections()
        section = document["airplane"]["fuselages"]["Body"]["x_secs"][index]
        section["a"] = section["b"] = 0.0
        assert _validate(document) == ()

    @pytest.mark.parametrize("axis", ["a", "b"])
    def test_a_zero_semi_axis_at_an_interior_section_is_rejected(self, axis: str) -> None:
        document = self._three_sections()
        document["airplane"]["fuselages"]["Body"]["x_secs"][1][axis] = 0.0
        errors = _validate(document)
        assert _paths(errors) == [f'airplane.fuselages["Body"].x_secs[1].{axis}']
        assert _codes(errors) == ["non_positive_length"]

    @pytest.mark.parametrize("index", [0, 2])
    @pytest.mark.parametrize("axis", ["a", "b"])
    def test_a_negative_semi_axis_is_rejected_at_an_end(self, index: int, axis: str) -> None:
        document = self._three_sections()
        document["airplane"]["fuselages"]["Body"]["x_secs"][index][axis] = -0.01
        errors = _validate(document)
        assert _paths(errors) == [f'airplane.fuselages["Body"].x_secs[{index}].{axis}']
        assert _codes(errors) == ["non_positive_length"]

    def test_a_non_finite_semi_axis_is_rejected_at_an_end(self) -> None:
        document = self._three_sections()
        document["airplane"]["fuselages"]["Body"]["x_secs"][0]["a"] = math.nan
        assert _codes(_validate(document)) == ["non_finite_number"]


def _ellipse(a: float, b: float, count: int = 16) -> list[list[float]]:
    """The full closed ellipse contour (a, b), counter-clockwise from the bottom (#1349)."""
    return [
        [
            a * math.cos(-math.pi / 2 + 2 * math.pi * i / count),
            b * math.sin(-math.pi / 2 + 2 * math.pi * i / count),
        ]
        for i in range(count)
    ]


def _with_contours(document: dict[str, Any], count: int = 16) -> dict[str, Any]:
    """Give every section of the body a contour that matches its a/b fit."""
    for section in document["airplane"]["fuselages"]["Body"]["x_secs"]:
        section["contour"] = _ellipse(section["a"], section["b"], count)
    return document


def _three_sections(document: dict[str, Any]) -> dict[str, Any]:
    """Insert an interior section so the body has a first, a middle and a last section."""
    sections = document["airplane"]["fuselages"]["Body"]["x_secs"]
    sections.insert(1, {"xyz": [0.25, 0.0, 0.0], "a": 0.05, "b": 0.05, "n": 2.0})
    return document


BODY = 'airplane.fuselages["Body"]'


class TestFuselageContour:
    """The optional closed point contour of a section: refused when invalid, never warned about."""

    def test_matching_contours_are_admissible_and_do_not_warn(self) -> None:
        result = _result(_with_contours(_document()))
        assert result.errors == ()
        assert result.warnings == ()

    def test_two_points_are_refused_at_the_contour(self) -> None:
        document = _with_contours(_document(), count=2)
        errors = _validate(document)
        assert _codes(errors) == ["invalid_fuselage_contour"] * 2
        assert _paths(errors) == [f"{BODY}.x_secs[0].contour", f"{BODY}.x_secs[1].contour"]
        assert "at least 3" in errors[0].message
        assert errors[0].category is ErrorCategory.INVALID_INPUT

    def test_a_clockwise_contour_is_refused(self) -> None:
        document = _with_contours(_document())
        section = document["airplane"]["fuselages"]["Body"]["x_secs"][0]
        section["contour"] = list(reversed(section["contour"]))
        errors = _validate(document)
        assert _codes(errors) == ["invalid_fuselage_contour"]
        assert _paths(errors) == [f"{BODY}.x_secs[0].contour"]
        assert "clockwise" in errors[0].message

    def test_a_self_intersecting_contour_is_refused_at_a_point(self) -> None:
        document = _with_contours(_document(), count=4)
        section = document["airplane"]["fuselages"]["Body"]["x_secs"][1]
        section["contour"] = [[0.0, 0.0], [0.02, 0.02], [0.02, 0.0], [0.0, 0.02]]
        errors = _validate(document)
        assert _codes(errors) == ["invalid_fuselage_contour"]
        assert _paths(errors) == [f"{BODY}.x_secs[1].contour[2]"]

    def test_a_vertex_touching_a_non_adjacent_segment_is_refused_at_its_point(self) -> None:
        """Point 3 (0.02, 0) lies on segment 0 (area +0.0008 m^2, so counter-clockwise)."""
        document = _with_contours(_document(), count=5)
        section = document["airplane"]["fuselages"]["Body"]["x_secs"][1]
        section["contour"] = [[0.0, 0.0], [0.04, 0.0], [0.04, 0.04], [0.02, 0.0], [0.0, 0.04]]
        errors = _validate(document)
        assert _codes(errors) == ["invalid_fuselage_contour"]
        assert _paths(errors) == [f"{BODY}.x_secs[1].contour[2]"]
        assert "crosses itself" in errors[0].message

    def test_an_asymmetric_concave_contour_is_admissible(self) -> None:
        document = _with_contours(_document(), count=6)
        document["airplane"]["fuselages"]["Body"]["x_secs"][1]["contour"] = [
            [0.0, -0.04], [0.035, -0.02], [0.01, 0.0], [0.01, 0.05], [-0.015, 0.03], [-0.02, -0.025],
        ]  # fmt: skip
        assert _validate(document) == ()

    def test_a_section_without_contour_beside_one_with_is_refused(self) -> None:
        document = _with_contours(_document())
        del document["airplane"]["fuselages"]["Body"]["x_secs"][1]["contour"]
        errors = _validate(document)
        assert _codes(errors) == ["inconsistent_fuselage_contours"]
        assert _paths(errors) == [f"{BODY}.x_secs[1].contour"]

    def test_different_point_counts_are_refused(self) -> None:
        document = _with_contours(_document())
        section = document["airplane"]["fuselages"]["Body"]["x_secs"][1]
        section["contour"] = _ellipse(section["a"], section["b"], 11)
        errors = _validate(document)
        assert _codes(errors) == ["inconsistent_fuselage_contours"]
        assert "11 points" in errors[0].message

    def test_a_point_and_a_line_close_the_ends(self) -> None:
        document = _with_contours(_three_sections(_document()))
        sections = document["airplane"]["fuselages"]["Body"]["x_secs"]
        sections[0]["contour"] = [[0.0, 0.0]] * 16
        sections[2]["contour"] = [[0.0, -0.02 + 0.0025 * i] for i in range(16)]
        assert _validate(document) == ()

    def test_a_degenerate_interior_section_is_refused(self) -> None:
        document = _with_contours(_three_sections(_document()))
        document["airplane"]["fuselages"]["Body"]["x_secs"][1]["contour"] = [[0.0, 0.0]] * 16
        errors = _validate(document)
        assert _codes(errors) == ["invalid_fuselage_contour"]
        assert _paths(errors) == [f"{BODY}.x_secs[1].contour"]
        assert "first or the last" in errors[0].message

    def test_a_non_finite_point_is_one_non_finite_finding(self) -> None:
        document = _with_contours(_document())
        document["airplane"]["fuselages"]["Body"]["x_secs"][0]["contour"][3][1] = math.nan
        errors = _validate(document)
        assert _codes(errors) == ["non_finite_number"]
        assert _paths(errors) == [f"{BODY}.x_secs[0].contour[3][1]"]

    def test_a_contour_off_the_fit_is_admissible_and_not_warned(self) -> None:
        """The contour exists because the fit deviates; that is expected (maintainer 2026-11-04)."""
        document = _with_contours(_document())
        document["airplane"]["fuselages"]["Body"]["x_secs"][1]["a"] = 0.09
        result = _result(document)
        assert result.errors == ()
        assert result.warnings == ()

    def test_the_point_minimum_comes_from_the_canon(self) -> None:
        document = _with_contours(_document(), count=2)
        document["rule_overrides"] = {"fuselage-contour.min_contour_points": 2.0}
        assert _validate(document) == ()


def _with_canopy(
    document: dict[str, Any], x: tuple[float, float] = (0.1, 0.3), **fields: Any
) -> dict[str, Any]:
    """Add a canopy on the body ``Body`` (#1355): a, the top edge real, n_lower 1 inside."""
    canopy: dict[str, Any] = {
        "name": "Canopy",
        "role": "canopy",
        "attached_to": "Body",
        "x_secs": [
            {"xyz": [x[0], 0.0, 0.04], "a": 0.02, "b": 0.03, "n": 2.0, "n_lower": 1.0},
            {"xyz": [x[1], 0.0, 0.04], "a": 0.02, "b": 0.03, "n": 2.0, "n_lower": 1.0},
        ],
    }
    canopy.update(fields)
    document["airplane"]["fuselages"]["Canopy"] = canopy
    return document


CANOPY = 'airplane.fuselages["Canopy"]'


class TestBodyAttachment:
    """Role and attached_to of a body (canon rule body-attachment, #1355)."""

    def test_a_canopy_on_its_body_is_admissible(self) -> None:
        result = _result(_with_canopy(_document()))
        assert result.errors == ()
        # n_lower = 1 under n = 2 is declared per section, as for any body (gh-1157); the
        # canopy is merged into its body for the solvers and that is declared too (slice 2);
        # the envelope lifts the merged centres, so AeroBuildup's straight axis is declared (#1358)
        assert set(_codes_of_warnings(result)) == {
            "fuselage_section_equivalent",
            "canopy_merged_into_fuselage",
            "fuselage_axis_straightened",
        }

    def test_role_defaults_to_fuselage_and_attached_to_to_none(self) -> None:
        aircraft = AircraftInput.model_validate(_document())
        assert aircraft.airplane.fuselages is not None
        body = aircraft.airplane.fuselages["Body"]
        assert (body.role, body.attached_to) == ("fuselage", None)

    def test_an_unknown_role_does_not_parse(self) -> None:
        document = _document()
        document["airplane"]["fuselages"]["Body"]["role"] = "cockpit"
        with pytest.raises(ValueError, match="role"):
            AircraftInput.model_validate(document)

    def test_a_canopy_without_parent_is_refused_at_attached_to(self) -> None:
        errors = _validate(_with_canopy(_document(), attached_to=None))
        assert _codes(errors) == ["invalid_body_attachment"]
        assert _paths(errors) == [f"{CANOPY}.attached_to"]
        assert errors[0].category is ErrorCategory.INVALID_INPUT

    def test_an_unknown_parent_is_refused_at_attached_to(self) -> None:
        errors = _validate(_with_canopy(_document(), attached_to="Fuselage"))
        assert _codes(errors) == ["invalid_body_attachment"]
        assert _paths(errors) == [f"{CANOPY}.attached_to"]

    def test_a_cycle_is_refused(self) -> None:
        document = _with_canopy(_document())
        document["airplane"]["fuselages"]["Body"]["attached_to"] = "Canopy"
        errors = _validate(document)
        assert _codes(errors) == ["invalid_body_attachment"] * 2
        assert _paths(errors) == [f"{BODY}.attached_to", f"{CANOPY}.attached_to"]

    def test_a_canopy_reaching_behind_its_parent_is_refused_at_the_section(self) -> None:
        errors = _validate(_with_canopy(_document(), x=(0.1, 0.6)))
        assert _codes(errors) == ["canopy_outside_parent"]
        assert _paths(errors) == [f"{CANOPY}.x_secs[1].xyz[0]"]
        assert "0.6" in errors[0].message

    def test_a_canopy_outside_its_parent_gets_the_range_hint(self) -> None:
        (error,) = _validate(_with_canopy(_document(), x=(0.1, 0.6)))
        assert "within the x range" in error.hint

    def test_an_invalid_attachment_gets_the_attached_to_hint(self) -> None:
        (error,) = _validate(_with_canopy(_document(), attached_to=None))
        assert "attached_to" in error.hint

    def test_the_range_of_a_canopy_on_a_body_with_one_section_is_not_compared(self) -> None:
        """One section is no loft: too_few_sections is the one finding (one cause, one code)."""
        document = _with_canopy(_document(), x=(0.1, 0.6))
        del document["airplane"]["fuselages"]["Body"]["x_secs"][1]
        assert _codes(_validate(document)) == ["too_few_sections"]


class TestCanopyMerge:
    """The declarations of the canopy merge (#1355 slice 2, ADR 0020)."""

    def test_a_merged_canopy_is_declared_once_with_its_figures(self) -> None:
        result = _result(_with_canopy(_document()))
        (notice,) = [w for w in result.warnings if w.code == "canopy_merged_into_fuselage"]
        assert notice.severity is WarningSeverity.NOTICE
        assert notice.origin == "airplane"
        assert notice.detail["canopy"] == "Canopy"
        assert notice.detail["parent"] == "Body"
        assert notice.detail["merged_stations"] == 2
        for key in (
            "canopy_wetted_area_m2",
            "visible_wetted_area_added_m2",
            "area_max_deviation",
            "perimeter_max_deviation",
        ):
            assert isinstance(notice.detail[key], float), key
        assert "Canopy" in notice.message
        assert "Body" in notice.message

    def test_a_centred_canopy_without_clamping_has_no_warning(self) -> None:
        codes = _codes_of_warnings(_result(_with_canopy(_document())))
        assert "canopy_off_centre" not in codes
        assert "canopy_merge_exponent_clamped" not in codes

    def test_an_off_centre_canopy_is_a_warning(self) -> None:
        document = _with_canopy(_document())
        for x_sec in document["airplane"]["fuselages"]["Canopy"]["x_secs"]:
            x_sec["xyz"][1] = 0.01
        (warning,) = [w for w in _result(document).warnings if w.code == "canopy_off_centre"]
        assert warning.severity is WarningSeverity.WARNING
        assert warning.detail["off_centre_m"] == 0.01

    def test_a_clamped_refit_exponent_is_a_warning(self) -> None:
        document = _with_canopy(_document())
        fuselages = document["airplane"]["fuselages"]
        for x_sec in fuselages["Body"]["x_secs"]:
            x_sec["n"] = 5000.0
        for x_sec in fuselages["Canopy"]["x_secs"]:
            x_sec.update(a=0.05, b=0.02, n=5000.0, n_lower=None)
            x_sec["xyz"][2] = 0.07
        (warning,) = [
            w for w in _result(document).warnings if w.code == "canopy_merge_exponent_clamped"
        ]
        assert warning.severity is WarningSeverity.WARNING
        clamped = warning.detail["clamped_exponents"]
        assert isinstance(clamped, int)
        assert clamped > 0

    def test_an_invalid_input_gets_no_merge_declaration(self) -> None:
        result = _result(_with_canopy(_document(), attached_to="Fuselage"))
        assert "canopy_merged_into_fuselage" not in _codes_of_warnings(result)

    def test_an_invalid_input_gets_no_canopy_declaration_though_it_would_merge(self) -> None:
        """The same canopy as in the merge test, but the wing's second chord is negative."""
        document = _with_canopy(_document())
        document["airplane"]["wings"]["Main wing"]["x_secs"][1]["chord"] = -0.1
        result = _result(document)
        assert _codes(result.errors) == ["non_positive_length"]
        assert [c for c in _codes_of_warnings(result) if c.startswith("canopy_")] == []

    def test_a_canopy_on_a_canopy_is_refused(self) -> None:
        document = _with_canopy(_document())
        second = {**document["airplane"]["fuselages"]["Canopy"], "name": "Hood"}
        second["attached_to"] = "Canopy"
        document["airplane"]["fuselages"]["Hood"] = second
        errors = _validate(document)
        assert _codes(errors) == ["invalid_body_attachment"]
        assert _paths(errors) == ['airplane.fuselages["Hood"].attached_to']
        assert "canopy" in errors[0].message


def _with_spinner(
    document: dict[str, Any], x: tuple[float, float] = (-0.08, 0.0), **fields: Any
) -> dict[str, Any]:
    """Add a tractor spinner on the body ``Body`` (#1375): a point at the tip, the back plate."""
    spinner: dict[str, Any] = {
        "name": "Spinner",
        "role": "spinner",
        "attached_to": "Body",
        "x_secs": [
            {"xyz": [x[0], 0.0, 0.0], "a": 0.0, "b": 0.0, "n": 2.0},
            {"xyz": [x[1], 0.0, 0.0], "a": 0.04, "b": 0.04, "n": 2.0},
        ],
    }
    spinner.update(fields)
    document["airplane"]["fuselages"]["Spinner"] = spinner
    return document


SPINNER = 'airplane.fuselages["Spinner"]'


class TestSpinner:
    """A spinner on the body that carries the motor (#1375, rules body-attachment, spinner-merge)."""

    def test_a_tractor_spinner_is_admissible_and_its_merge_declared(self) -> None:
        result = _result(_with_spinner(_document()))
        assert result.errors == ()
        (notice,) = [w for w in result.warnings if w.code == "spinner_merged_into_body"]
        assert notice.severity is WarningSeverity.NOTICE
        assert notice.origin == "airplane"
        assert notice.detail["spinner"] == "Spinner"
        assert notice.detail["parent"] == "Body"
        assert notice.detail["end"] == "front"
        assert notice.detail["merged_stations"] == 1
        assert isinstance(notice.detail["spinner_wetted_area_m2"], float)
        assert "Spinner" in notice.message
        assert "Body" in notice.message

    def test_a_pusher_spinner_is_declared_at_the_rear(self) -> None:
        document = _with_spinner(_document(), x=(0.5, 0.58))
        spinner = document["airplane"]["fuselages"]["Spinner"]["x_secs"]
        spinner[0].update(a=0.04, b=0.04)
        spinner[1].update(a=0.0, b=0.0)
        (notice,) = [w for w in _result(document).warnings if w.code == "spinner_merged_into_body"]
        assert notice.detail["end"] == "rear"

    def test_a_spinner_without_parent_is_refused_at_attached_to(self) -> None:
        errors = _validate(_with_spinner(_document(), attached_to=None))
        assert _codes(errors) == ["invalid_body_attachment"]
        assert _paths(errors) == [f"{SPINNER}.attached_to"]
        assert errors[0].category is ErrorCategory.INVALID_INPUT

    def test_a_spinner_on_a_canopy_is_refused_at_attached_to(self) -> None:
        document = _with_spinner(_with_canopy(_document()), x=(0.0, 0.1), attached_to="Canopy")
        errors = _validate(document)
        assert _codes(errors) == ["invalid_body_attachment"]
        assert _paths(errors) == [f"{SPINNER}.attached_to"]

    def test_a_spinner_not_adjoining_its_parent_is_refused_at_the_section(self) -> None:
        errors = _validate(_with_spinner(_document(), x=(-0.08, -0.01)))
        assert _codes(errors) == ["spinner_not_adjoining_parent"]
        assert _paths(errors) == [f"{SPINNER}.x_secs[1].xyz[0]"]
        assert errors[0].category is ErrorCategory.INVALID_INPUT
        assert "-0.01" in errors[0].message
        assert "back plate" in errors[0].hint

    def test_a_clamped_joint_exponent_is_a_warning(self) -> None:
        document = _with_spinner(_document())
        fuselages = document["airplane"]["fuselages"]
        for x_sec in fuselages["Body"]["x_secs"]:
            x_sec["n"] = 5000.0
        fuselages["Spinner"]["x_secs"][1].update(a=0.05, b=0.07, n=5000.0)
        (warning,) = [
            w for w in _result(document).warnings if w.code == "spinner_merge_exponent_clamped"
        ]
        assert warning.severity is WarningSeverity.WARNING
        assert warning.detail["spinner"] == "Spinner"
        clamped = warning.detail["clamped_exponents"]
        assert isinstance(clamped, int)
        assert clamped > 0

    def test_a_spinner_hidden_at_the_joint_has_no_clamp_warning(self) -> None:
        codes = _codes_of_warnings(_result(_with_spinner(_document())))
        assert "spinner_merge_exponent_clamped" not in codes

    def test_an_invalid_spinner_gets_no_merge_declaration(self) -> None:
        result = _result(_with_spinner(_document(), x=(-0.08, -0.01)))
        assert "spinner_merged_into_body" not in _codes_of_warnings(result)


def _with_kinked_axis(document: dict[str, Any]) -> dict[str, Any]:
    """Give the body ``Body`` a third section whose centre steps up by 0.03 m (#1358)."""
    sections = document["airplane"]["fuselages"]["Body"]["x_secs"]
    sections.insert(1, {"xyz": [0.2, 0.0, 0.03], "a": 0.05, "b": 0.05, "n": 2.0})
    sections[2]["xyz"][2] = 0.03
    return document


class TestFuselageAxisStraightened:
    """AeroBuildup sees each body on its least-squares axis: declared per body (#1358, ADR 0020)."""

    def test_a_body_off_its_line_is_declared_once_with_the_largest_shift(self) -> None:
        (notice,) = _result(_with_kinked_axis(_document())).warnings
        assert notice.code == "fuselage_axis_straightened"
        assert notice.severity is WarningSeverity.NOTICE
        assert notice.origin == "airplane"
        # centres (0, 0), (0.2, 0.03), (0.5, 0.03): the line misses the middle one most
        x, z = [0.0, 0.2, 0.5], [0.0, 0.03, 0.03]
        x_mean, z_mean = sum(x) / 3, sum(z) / 3
        slope = sum((a - x_mean) * (b - z_mean) for a, b in zip(x, z, strict=True))
        slope /= sum((a - x_mean) ** 2 for a in x)
        shifts = [abs(z_mean + slope * (a - x_mean) - b) for a, b in zip(x, z, strict=True)]
        index = shifts.index(max(shifts))
        assert notice.detail["fuselage"] == "Body"
        assert notice.detail["section_index"] == index
        assert notice.detail["x_m"] == x[index]
        largest = notice.detail["largest_shift_m"]
        assert isinstance(largest, float)
        assert math.isclose(largest, max(shifts), rel_tol=1e-12)
        assert notice.detail["sections"] == 3
        assert "Body" in notice.message
        assert "AeroBuildup" in notice.message

    def test_a_straight_body_is_not_declared(self) -> None:
        document = _document()
        for section in document["airplane"]["fuselages"]["Body"]["x_secs"]:
            section["xyz"][2] = 0.1 * section["xyz"][0]
        assert _result(document).warnings == ()

    def test_a_body_off_its_line_by_rounding_noise_is_not_declared(self) -> None:
        """Centre z = 0, 1e-10, 0 at x = 0, 0.25, 0.5: 6.7e-11 m off the line, below 1e-9 m."""
        document = _document()
        sections = document["airplane"]["fuselages"]["Body"]["x_secs"]
        sections.insert(1, {"xyz": [0.25, 0.0, 1e-10], "a": 0.05, "b": 0.05, "n": 2.0})
        result = _result(document)
        assert result.errors == ()
        assert "fuselage_axis_straightened" not in _codes_of_warnings(result)

    def test_an_invalid_input_gets_no_straightening_declaration(self) -> None:
        document = _with_kinked_axis(_document())
        document["airplane"]["fuselages"]["Body"]["x_secs"][1]["a"] = -0.05
        result = _result(document)
        assert result.errors != ()
        assert "fuselage_axis_straightened" not in _codes_of_warnings(result)
