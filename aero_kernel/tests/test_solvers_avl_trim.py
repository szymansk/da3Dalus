"""The AVL trim run against a fake executable through the real ``run_process`` (fast tier, gh-1619)."""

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
from aero_kernel.solvers import avl as avl_module
from aero_kernel.solvers.avl import AvlTrim
from aero_kernel.tests.hinge_builders import conventional, device, fin_lifted
from aero_kernel.tests.test_solvers_avl_hinge import FakeAvl, reference_of, sections_of

pytestmark = pytest.mark.asyncio

# A fake AVL for the trim dialogue. It prints the state at rest (the pitch control at zero) with the
# configured pitching moment and derivatives, then the trimmed state: the pitch control at the
# linear solution delta = -Cm_rest / (Cm_delta - Cm_alpha CL_delta / CL_alpha) unless configured.
SCRIPT = """#!{python}
import json, pathlib, re, sys
here = pathlib.Path(__file__).resolve().parent
config = json.loads((here / "fake.json").read_text())
geometry = pathlib.Path(sys.argv[1]).read_text()
commands = sys.stdin.read()
(here / "seen.json").write_text(json.dumps({{"commands": commands, "geometry": geometry}}))
cl = float(re.search(r"a c (\\S+)", commands).group(1))
names = []
for line in geometry.splitlines():
    if re.fullmatch(r"(pitch|flap) .*", line) and line.split()[0] not in names:
        names.append(line.split()[0])
held = dict(re.findall(r"^d(\\d+) d\\d+ (\\S+)$", commands, re.MULTILINE))
pitch = int(re.search(r"^d(\\d+) pm 0$", commands, re.MULTILINE).group(1))
cm_rest = config.get("cm_rest", -0.08828)
cl_a, cm_a = config.get("cl_alpha", 4.078287), config.get("cm_alpha", -0.716325)
cl_d, cm_d = config.get("cl_delta", 0.009209), config.get("cm_delta", -0.026116)


def state(alpha, lift, moment, deflection):
    print(" Vortex Lattice Output -- Total Forces")
    print("  Alpha = %9.5f     pb/2V =  -0.00000" % alpha)
    print("  CYtot =   0.00000     Cmtot = %9.5f" % moment)
    print("  CLtot = %9.5f" % lift)
    for index, name in enumerate(names, 1):
        value = deflection if index == pitch else float(held[str(index)]) + config.get("flap_echo_offset", 0.0)
        print("   %-15s = %9.5f" % (name, value))


if config.get("silent"):
    print(" nothing useful")
    sys.exit(0)
state(6.9233, cl + config.get("cl_rest_offset", 0.0), cm_rest, 0.0)
print(" Stability-axis derivatives...")
print(" z' force CL |    CLa = %10.6f    CLb =   0.000000" % cl_a)
print(" y  mom.  Cm |    Cma = %10.6f    Cmb =  -0.000000" % cm_a)
print(" z' force CL |   CLd%02d = %10.6f" % (pitch, cl_d))
print(" y  mom.  Cm |   Cmd%02d = %10.6f" % (pitch, cm_d))
print(" Neutral point  Xnp =   0.085129")
if config.get("no_trim"):
    print(" Trim convergence failed")
    sys.exit(0)
effect = cm_d - cm_a * cl_d / cl_a
delta = config.get("delta", -cm_rest / effect if effect else 0.0)
state(7.39142, cl + config.get("cl_offset", 0.0), config.get("cm_residual", 0.0), delta)
"""


@pytest.fixture
def fake(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    script = tmp_path / "fake_avl"
    script.write_text(SCRIPT.format(python=sys.executable))
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setattr("avl_binary.avl_path", lambda: script, raising=False)
    monkeypatch.setattr(avl_module, "main_wing_properties", reference_of)
    monkeypatch.setattr(avl_module, "surface_sections", sections_of)
    (tmp_path / "fake.json").write_text(json.dumps({}))
    return tmp_path


def configure(directory: Path, **config: Any) -> None:
    (directory / "fake.json").write_text(json.dumps(config))


async def trim(
    airplane: AirplaneGeometry | None = None, cl: float = 0.5, x_cg: float = 0.05
) -> AvlTrim:
    async with SolverRuntime() as runtime:
        return await FakeAvl(runtime).trim(airplane or conventional(), cl, x_cg)


def seen(directory: Path) -> dict[str, str]:
    return json.loads((directory / "seen.json").read_text())


LINEAR = 0.08828 / (-0.026116 + 0.716325 * 0.009209 / 4.078287)


async def test_the_trimmed_deflection_is_the_pitch_control_avl_prints(fake: Path) -> None:
    """The fake prints the linear solution with five decimals; nose-up trim is negative."""
    found = await trim()
    assert math.isclose(found.delta_deg, LINEAR, abs_tol=1e-5)
    assert found.delta_deg < 0.0
    assert found.alpha_deg == 7.39142


async def test_the_derivatives_of_the_state_at_rest_are_returned(fake: Path) -> None:
    found = await trim()
    assert (found.cm_rest, found.cl_alpha, found.cm_alpha, found.cl_delta, found.cm_delta) == (
        -0.08828,
        4.078287,
        -0.716325,
        0.009209,
        -0.026116,
    )


async def test_the_moment_reference_is_the_given_centre_of_gravity(fake: Path) -> None:
    await trim(x_cg=0.0625)
    lines = seen(fake)["geometry"].splitlines()
    reference = lines[lines.index("#Xref    Yref    Zref") + 1]
    assert reference.split() == ["0.0625", "0.0", "0.0"]


async def test_the_dialogue_holds_the_lift_and_constrains_the_pitch_control_by_the_moment(
    fake: Path,
) -> None:
    await trim(cl=0.62)
    commands = seen(fake)["commands"]
    assert "a c 0.62\nd1 d1 0\nx\nst\n\nd1 pm 0\nx\n" in commands
    assert "hm" not in commands


async def test_every_elevator_surface_declares_the_one_pitch_control_at_gain_one(
    fake: Path,
) -> None:
    await trim()
    geometry = seen(fake)["geometry"]
    controls = [line for line in geometry.splitlines() if line.startswith("pitch ")]
    assert controls
    assert {line.split()[1] for line in controls} == {"1.0"}
    assert {line.split()[-1] for line in controls} == {"1"}
    assert "YDUPLICATE" not in geometry
    assert "c01" not in geometry


async def test_the_flaps_of_the_configuration_are_held_and_declared(fake: Path) -> None:
    plane = conventional(
        main={
            0: device("flap", "flap", 0.7, deflection_deg=30.0),
            1: device("aileron", "aileron", 0.75),
        }
    )
    found = await trim(plane)
    commands = seen(fake)["commands"]
    assert "d1 d1 30.0\nd2 d2 0\nx\nst\n\nd2 pm 0\nx\n" in commands
    assert "avl_flap_linearised" in {w.code for w in found.warnings}


async def test_an_airplane_without_a_pitch_control_is_refused_before_any_run(fake: Path) -> None:
    with pytest.raises(FormulaError) as raised:
        await trim(conventional(tail={}))
    assert raised.value.code == "no_control_in_role"
    assert raised.value.category is ErrorCategory.UNSUPPORTED_CONFIGURATION
    assert not (fake / "seen.json").exists()


async def test_a_device_off_its_rest_position_that_is_no_flap_is_refused(fake: Path) -> None:
    plane = conventional(tail={0: device("elevator", "elevator", 0.6, deflection_deg=-5.0)})
    with pytest.raises(FormulaError) as raised:
        await trim(plane)
    assert raised.value.category is ErrorCategory.UNSUPPORTED_CONFIGURATION


async def test_a_trim_that_avl_does_not_reach_is_not_converged(fake: Path) -> None:
    configure(fake, no_trim=True)
    with pytest.raises(FormulaError) as raised:
        await trim()
    assert raised.value.code == "avl_trim_not_converged"
    assert raised.value.category is ErrorCategory.NOT_CONVERGED


async def test_a_pitching_moment_left_by_the_trimmed_state_is_not_converged(fake: Path) -> None:
    configure(fake, cm_residual=0.0004)
    with pytest.raises(FormulaError) as raised:
        await trim()
    assert raised.value.code == "avl_trim_not_converged"
    assert raised.value.detail["cm"] == 0.0004


async def test_a_trimmed_state_that_misses_the_lift_is_not_converged(fake: Path) -> None:
    configure(fake, cl_offset=0.01)
    with pytest.raises(FormulaError) as raised:
        await trim()
    assert raised.value.code == "avl_trim_not_converged"


async def test_a_pitch_control_without_effect_on_the_balance_is_not_converged(fake: Path) -> None:
    """Cm_delta - Cm_alpha CL_delta / CL_alpha = 0: the two equations have no solution in delta."""
    configure(fake, cm_delta=0.0, cl_delta=0.0)
    with pytest.raises(FormulaError) as raised:
        await trim()
    assert raised.value.code == "avl_trim_not_converged"
    assert raised.value.category is ErrorCategory.NOT_CONVERGED


async def test_a_trimmed_angle_off_the_linear_solution_is_refused(fake: Path) -> None:
    configure(fake, delta=3.0 * LINEAR)
    with pytest.raises(FormulaError) as raised:
        await trim()
    assert raised.value.code == "avl_trim_branch_inconsistent"
    assert raised.value.category is ErrorCategory.NOT_CONVERGED


async def test_a_state_at_rest_that_misses_the_lift_is_a_defect(fake: Path) -> None:
    configure(fake, cl_rest_offset=0.01)
    with pytest.raises(RuntimeError, match="not the requested"):
        await trim()


async def test_a_trim_near_zero_passes_the_check_of_the_linear_solution(fake: Path) -> None:
    """The check compares moments with the print floor, so a small angle is not a relative miss."""
    configure(fake, cm_rest=-0.00002)
    found = await trim()
    assert abs(found.delta_deg) < 0.01


async def test_an_output_that_is_not_understood_is_a_defect(fake: Path) -> None:
    configure(fake, silent=True)
    with pytest.raises(RuntimeError, match="did not complete"):
        await trim()


async def test_a_flap_avl_echoes_at_another_angle_is_a_defect(fake: Path) -> None:
    configure(fake, flap_echo_offset=1.0)
    plane = conventional(
        main={
            0: device("flap", "flap", 0.7, deflection_deg=30.0),
            1: device("aileron", "aileron", 0.75),
        }
    )
    with pytest.raises(RuntimeError, match="echoed the flap"):
        await trim(plane)


def with_fuselage() -> AirplaneGeometry:
    """The conventional fixture with a fuselage."""
    dumped: dict[str, Any] = conventional().model_dump(mode="json", exclude_none=True)
    dumped["fuselages"] = {
        "Rumpf": {
            "name": "Rumpf",
            "x_secs": [
                {"xyz": [-0.1, 0.0, 0.0], "a": 0.0, "b": 0.0, "n": 2.0},
                {"xyz": [0.2, 0.0, 0.0], "a": 0.02, "b": 0.02, "n": 2.0},
                {"xyz": [0.7, 0.0, 0.0], "a": 0.0, "b": 0.0, "n": 2.0},
            ],
        }
    }
    return AirplaneGeometry.model_validate(dumped)


async def test_the_trim_run_has_no_body_even_when_the_airplane_has_a_fuselage(fake: Path) -> None:
    """The design CG is placed by a neutral point computed without the fuselage; the trim about it
    is computed the same way (maintainer decision 2026-12-27, gh-1619)."""
    found = await trim(with_fuselage())
    geometry = seen(fake)["geometry"]
    assert "BODY" not in geometry
    assert "BFIL" not in geometry
    assert "avl_body_equivalent_round" not in {w.code for w in found.warnings}


async def test_the_trim_run_declares_a_bridged_gap(fake: Path) -> None:
    """Every run declares its joints (gh-1637): the fin 5 mm above the tail."""
    found = await trim(fin_lifted(0.005))
    (warning,) = [w for w in found.warnings if w.code.startswith("avl_joint")]
    assert warning.code == "avl_joint_gap_bridged"
    assert (warning.detail["first"], warning.detail["second"]) == ("Tail", "Fin")
