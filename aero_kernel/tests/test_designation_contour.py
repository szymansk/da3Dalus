"""The contour of a NACA designation: the call is the conversion's own, the recogniser the validator's."""

import types
from typing import Any, ClassVar

import pytest
from aero_kernel.solvers.asb_airplane import designation_contour
from aero_kernel.tests.asb_fakes import install_fake_aerosandbox
from aero_kernel.validate import is_naca_designation


class _Airfoil:
    """Stands in for ``asb.Airfoil(name=...)``: the contour depends on the name only."""

    calls: ClassVar[list[Any]] = []

    def __init__(self, name: str) -> None:
        self.calls.append(name)
        self.coordinates = [(1.0, 0.5), (0.0, 0.0), (1.0, -0.5)]


@pytest.fixture
def asb(monkeypatch: pytest.MonkeyPatch) -> types.ModuleType:
    module = install_fake_aerosandbox(monkeypatch)
    _Airfoil.calls = []
    module.Airfoil = _Airfoil  # pyright: ignore[reportAttributeAccessIssue]
    return module


@pytest.mark.parametrize("name", ["naca0012", "NACA2412", "naca4415"])
def test_a_designation_gets_the_contour_of_the_conversions_airfoil_call(
    asb: types.ModuleType, name: str
) -> None:
    assert designation_contour(name) == [[1.0, 0.5], [0.0, 0.0], [1.0, -0.5]]
    assert _Airfoil.calls == [name]


@pytest.mark.parametrize("name", ["naca0000", "naca00", "naca23012", "e168", "naca0012.dat", ""])
def test_any_other_string_has_no_contour_and_asks_aerosandbox_nothing(
    asb: types.ModuleType, name: str
) -> None:
    assert designation_contour(name) is None
    assert _Airfoil.calls == []
    assert not is_naca_designation(name)
