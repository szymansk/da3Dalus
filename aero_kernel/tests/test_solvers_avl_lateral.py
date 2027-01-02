"""The AVL lateral derivatives against a fake executable through the real ``run_process`` (fast tier)."""

import json
import math
import stat
import sys
from pathlib import Path
from typing import Any

import pytest
from aero_kernel.errors import ErrorCategory, FormulaError
from aero_kernel.geometry import AirplaneGeometry
from aero_kernel.runtime import SolverRuntime
from aero_kernel.schema import WarningSeverity
from aero_kernel.solvers.avl import AvlAdapter, AvlLateral, Contour
from aero_kernel.tests.formula_builders import all_near
from aero_kernel.tests.np_builders import CONVENTIONAL, airplane_with
from aero_kernel.tests.test_avl_mesh import airplane as fin_on_tail
from aero_kernel.tests.test_solvers_avl_flap import FLAP, device, wing

SCRIPT = """#!{python}
import json, pathlib, re, sys
here = pathlib.Path(__file__).resolve().parent
config = json.loads((here / "fake.json").read_text())
geometry = pathlib.Path(sys.argv[1]).read_text()
commands = sys.stdin.read()
cl = float(re.search(r"a c (\\S+)", commands).group(1))
order = []
for name in re.findall(r"^CONTROL\\n(\\S+) ", geometry, re.MULTILINE):
    if name not in order:
        order.append(name)
first = commands.split("\\nx\\n")[0]
values = {{order[int(i) - 1]: float(v) for i, v in re.findall(r"^d(\\d+) d\\1 (\\S+)$", first, re.MULTILINE)}}
(here / "seen.json").write_text(json.dumps({{"commands": commands, "geometry": geometry}}))
if config.get("silent"):
    print(" nothing useful")
    sys.exit(0)
print("  CLtot = %10.5f" % (cl + config.get("cl_offset", 0.0)))
for name in ([] if config.get("no_echo") else order):
    print("   %-15s = %12.5f" % (name, values[name] + config.get("echo_offset", 0.0)))
print(" x' mom.  Cl'|    Cla =  -0.000000    Clb = %10.6f" % -0.05)
print(" z' mom.  Cn'|    Cna =  -0.000000    Cnb = %10.6f" % 0.07)
print(" x' mom.  Cl'|    Clp = %10.6f    Clq =  -0.000000    Clr = %10.6f" % (-0.55, 0.11))
print(" z' mom.  Cn'|    Cnp = %10.6f    Cnq =   0.000000    Cnr = %10.6f" % (-0.04, -0.06))
"""


class FakeAvl(AvlAdapter):
    """The adapter with AeroSandbox's contour work replaced and availability assumed."""

    def available(self) -> bool:
        return True

    async def _contours(self, airfoils: tuple[object, ...]) -> tuple[Contour, ...]:
        return tuple(
            Contour(coordinates=((1.0, 0.0), (0.0, 0.0), (1.0, 0.0)), claf=1.0924) for _ in airfoils
        )


def with_fuselage() -> AirplaneGeometry:
    dumped: dict[str, Any] = airplane_with(*CONVENTIONAL).model_dump(mode="json")
    dumped["xyz_ref"] = [0.05, 0.0, 0.01]
    dumped["fuselages"] = {
        "Rumpf": {
            "name": "Rumpf",
            "x_secs": [
                {"xyz": [0.0, 0.0, 0.0], "a": 0.0, "b": 0.0, "n": 2.0},
                {"xyz": [0.3, 0.0, 0.0], "a": 0.02, "b": 0.02, "n": 2.0},
                {"xyz": [0.7, 0.0, 0.0], "a": 0.0, "b": 0.0, "n": 2.0},
            ],
        }
    }
    return AirplaneGeometry.model_validate(dumped)


@pytest.fixture
def fake(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    script = tmp_path / "fake_avl"
    script.write_text(SCRIPT.format(python=sys.executable))
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setattr("avl_binary.avl_path", lambda: script, raising=False)
    (tmp_path / "fake.json").write_text(json.dumps({}))
    return tmp_path


async def lateral(
    airplane: AirplaneGeometry | None = None, cl: float = 0.6, x_cg: float = 0.12
) -> AvlLateral:
    async with SolverRuntime() as runtime:
        return await FakeAvl(runtime).lateral_derivatives(
            airplane or airplane_with(*CONVENTIONAL), cl, x_cg
        )


@pytest.mark.asyncio
async def test_the_six_derivatives_are_read_and_no_body_means_no_warning(fake: Path) -> None:
    found = await lateral()
    assert (found.c_l_beta, found.c_n_beta) == (-0.05, 0.07)
    assert (found.c_l_p, found.c_n_p, found.c_l_r, found.c_n_r) == (-0.55, -0.04, 0.11, -0.06)
    assert found.warnings == ()


@pytest.mark.asyncio
async def test_one_run_at_the_lift_coefficient_with_the_moment_reference_at_the_cg(
    fake: Path,
) -> None:
    await lateral(with_fuselage(), cl=0.62, x_cg=0.12)
    seen = json.loads((fake / "seen.json").read_text())
    assert "a c 0.62\nx\nst\n" in seen["commands"]
    lines = seen["geometry"].splitlines()
    # x_cg replaces the x of the airplane's reference point; its y and z stay
    assert lines[lines.index("#Xref    Yref    Zref") + 1] == "0.12 0.0 0.01"
    # np_builders MAIN: half span 0.7 m, chord 0.2 m, rectangular: S = 2 * 0.7 * 0.2, c = 0.2, b = 1.4
    reference = [float(v) for v in lines[lines.index("#Sref    Cref    Bref") + 1].split()]
    assert all_near(reference, [0.28, 0.2, 1.4], 1e-9)
    assert "BODY" in lines
    assert "BFIL" in lines


@pytest.mark.asyncio
async def test_a_fuselage_is_declared_as_a_round_body_of_equal_area(fake: Path) -> None:
    (warning,) = (await lateral(with_fuselage())).warnings
    assert warning.code == "avl_body_equivalent_round"
    assert warning.severity is WarningSeverity.NOTICE
    assert warning.detail["bodies"] == [{"fuselage": "Rumpf", "axis_offset_m": 0.0, "sections": 3}]


@pytest.mark.asyncio
async def test_an_output_without_derivatives_is_a_defect_of_ours(fake: Path) -> None:
    (fake / "fake.json").write_text(json.dumps({"silent": True}))
    with pytest.raises(RuntimeError, match="no lateral derivatives"):
        await lateral()


@pytest.mark.asyncio
async def test_a_missed_lift_coefficient_is_a_defect_of_ours(fake: Path) -> None:
    (fake / "fake.json").write_text(json.dumps({"cl_offset": 0.01}))
    with pytest.raises(RuntimeError, match="trimmed to C_L"):
        await lateral()


@pytest.mark.asyncio
async def test_a_deflected_device_is_refused() -> None:
    from aero_kernel.tests.test_solvers_roll_devices import aileron, wing_geometry

    deflected = wing_geometry((0.0, 0.2, 0.4), 1, aileron(0.78, 0.80, deflection_deg=4.0))
    async with SolverRuntime() as runtime:
        adapter = FakeAvl(runtime)
        with pytest.raises(FormulaError) as raised:
            await adapter.lateral_derivatives(deflected, 0.5, 0.1)
    assert raised.value.category is ErrorCategory.UNSUPPORTED_CONFIGURATION


def flapped() -> AirplaneGeometry:
    """A flap on the second panel, deflected to the landing angle of the fleet."""
    return wing({1: device("flap", 0.8, 0.8, FLAP)})


@pytest.mark.asyncio
async def test_a_deflected_flap_is_held_by_the_flap_control_and_declared(fake: Path) -> None:
    found = await lateral(flapped())
    seen = json.loads((fake / "seen.json").read_text())
    assert f"a c 0.6\nd1 d1 {FLAP}\nx\nst\n" in seen["commands"]
    lines = seen["geometry"].splitlines()
    assert "CONTROL" in lines
    # the wing is split at the hinge (Drela's rule 3): a front and an aft surface, 12 and 8 chordwise
    names = [lines[i + 1] for i, line in enumerate(lines) if line == "SURFACE"]
    counts = [lines[i + 1] for i, line in enumerate(lines) if line == "#Nchordwise  Cspace"]
    assert names == ["Main front", "Main aft"]
    assert counts == ["12   1", "8   1"]
    # the hinge is the leading edge of the aft piece: every CONTROL line has x_hinge 0.0
    controls = [lines[i + 1].split() for i, line in enumerate(lines) if line == "CONTROL"]
    assert controls
    assert all(float(c[2]) == 0.0 for c in controls)
    assert [w.code for w in found.warnings] == ["avl_flap_linearised"]
    assert (found.c_l_beta, found.c_n_beta) == (-0.05, 0.07)


@pytest.mark.asyncio
async def test_a_flap_echoed_at_another_angle_is_a_defect_of_ours(fake: Path) -> None:
    (fake / "fake.json").write_text(json.dumps({"echo_offset": 0.5}))
    airplane = flapped()
    with pytest.raises(RuntimeError, match="echoed the flap"):
        await lateral(airplane)


@pytest.mark.asyncio
async def test_a_flap_without_an_echo_is_a_defect_of_ours(fake: Path) -> None:
    (fake / "fake.json").write_text(json.dumps({"no_echo": True}))
    airplane = flapped()
    with pytest.raises(RuntimeError, match="echoed the flap at None"):
        await lateral(airplane)


def cross_tail(fin_y: float = 0.0, fin_z: float = 0.0) -> AirplaneGeometry:
    """The mesh test's main wing and tail with its fin (root chord 0.12 m) at ``fin_y``, ``fin_z`` (gh-1637)."""
    dumped: dict[str, Any] = fin_on_tail().model_dump(mode="json")
    for section in dumped["wings"]["Fin"]["x_secs"]:
        section["xyz_le"][1] += fin_y
        section["xyz_le"][2] += fin_z
    return AirplaneGeometry.model_validate(dumped)


def written_components(fake: Path) -> dict[str, int]:
    seen = json.loads((fake / "seen.json").read_text())["geometry"].splitlines()
    names = [seen[i + 1] for i, line in enumerate(seen) if line == "SURFACE"]
    comps = [int(seen[i + 1]) for i, line in enumerate(seen) if line == "COMPONENT"]
    assert len(comps) == len(names)  # every surface declares its component, none takes a default
    return dict(zip(names, comps, strict=True))


@pytest.mark.asyncio
async def test_a_fin_standing_on_the_tail_is_one_component_with_it_without_a_declaration(
    fake: Path,
) -> None:
    found = await lateral(cross_tail())
    by_name = written_components(fake)
    assert by_name["Fin"] == by_name["Tail"] != by_name["Main"]
    # the fin's root chord (0.12 m) is not the tail's (0.10 m); measured harmless, not declared
    assert found.warnings == ()


@pytest.mark.asyncio
async def test_a_gap_inside_the_vortex_core_is_bridged_and_declared_with_its_size(
    fake: Path,
) -> None:
    """The fin 5 mm above the tail; AVL's core there is 0.25 * 0.12 m = 0.03 m."""
    found = await lateral(cross_tail(fin_z=0.005))
    by_name = written_components(fake)
    assert by_name["Fin"] == by_name["Tail"] != by_name["Main"]
    (warning,) = found.warnings
    assert warning.code == "avl_joint_gap_bridged"
    assert warning.severity is WarningSeverity.NOTICE
    gap, tolerance = warning.detail["gap_m"], warning.detail["tolerance_m"]
    assert isinstance(gap, float)
    assert isinstance(tolerance, float)
    assert all_near([gap, tolerance], [0.005, 0.03])
    assert sorted([str(warning.detail["first"]), str(warning.detail["second"])]) == ["Fin", "Tail"]
    # the geometry is written as stored: the fin's root is still 5 mm above the tail
    geometry = json.loads((fake / "seen.json").read_text())["geometry"]
    assert "0.005" in geometry.split("SURFACE\nFin")[1].split("SECTION")[1].splitlines()[2]


@pytest.mark.asyncio
async def test_a_fin_between_two_stations_of_the_tail_keeps_its_component_and_that_is_a_warning(
    fake: Path,
) -> None:
    """The tail's stations follow the wing's (every 0.025 m): 0.03 m is between two of them."""
    found = await lateral(cross_tail(fin_y=0.03))
    by_name = written_components(fake)
    assert len({by_name["Fin"], by_name["Tail"], by_name["Main"]}) == 3
    (warning,) = found.warnings
    assert warning.code == "avl_joint_off_station"
    assert warning.severity is WarningSeverity.WARNING
    assert (warning.detail["first"], warning.detail["second"]) == ("Fin", "Tail")
    assert (warning.detail["axis"], warning.detail["crossing"]) == ("y", False)
    position = [warning.detail[key] for key in ("station_below_m", "at_m", "station_above_m")]
    assert all(isinstance(value, float) for value in position)
    assert all_near(position, [0.025, 0.03, 0.05])  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_a_fin_a_tenth_of_a_millimetre_beside_the_centreline_is_joined_like_one_on_it(
    fake: Path,
) -> None:
    """The fin's root is 0.1 mm inside the tail's first strip (25 mm wide), far less than a tenth
    of it, so the two are joined at the tail's root station. Measured on HANG_150_CROSS:
    ``C_n,beta`` 0.07523 on the centreline and 0.1 mm beside it; kept apart it is 0.05362."""
    found = await lateral(cross_tail(fin_y=1e-4))
    by_name = written_components(fake)
    assert by_name["Fin"] == by_name["Tail"] != by_name["Main"]
    (warning,) = found.warnings
    assert warning.code == "avl_joint_gap_bridged"
    assert (warning.detail["first"], warning.detail["second"]) == ("Fin", "Tail")
    offset = warning.detail["offset_m"]
    assert isinstance(offset, float)
    assert math.isclose(offset, 1e-4)
    assert warning.detail["gap_m"] == 0.0


@pytest.mark.asyncio
async def test_fins_running_through_the_tail_at_mid_span_are_declared_and_not_joined(
    fake: Path,
) -> None:
    """Neither surface ends at the other: no joint, but the crossing is declared (ADR 0020)."""
    found = await lateral(cross_tail(fin_y=0.04, fin_z=-0.06))
    by_name = written_components(fake)
    assert len({by_name["Fin"], by_name["Tail"], by_name["Main"]}) == 3
    (warning,) = found.warnings
    assert warning.code == "avl_joint_off_station"
    assert warning.detail["crossing"] is True
    assert "crosses" in warning.message


@pytest.mark.asyncio
async def test_a_conventional_airplane_without_touching_surfaces_has_separate_components(
    fake: Path,
) -> None:
    found = await lateral()
    seen = json.loads((fake / "seen.json").read_text())["geometry"].splitlines()
    comps = [int(seen[i + 1]) for i, line in enumerate(seen) if line == "COMPONENT"]
    assert comps == [1, 2]
    assert found.warnings == ()
