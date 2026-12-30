"""The AVL steady roll against a fake executable through the real ``run_process`` (fast tier)."""

import json
import math
import re
import stat
import sys
from pathlib import Path
from typing import Any

import pytest
from aero_kernel.errors import ErrorCategory, FormulaError
from aero_kernel.geometry import AirplaneGeometry
from aero_kernel.geometry_properties import MainWingProperties
from aero_kernel.runtime import SolverRuntime
from aero_kernel.schema import WarningSeverity
from aero_kernel.solvers import avl as avl_module
from aero_kernel.solvers.avl import AvlAdapter, AvlRoll, Contour
from aero_kernel.solvers.avl_mesh import MeshSurface
from aero_kernel.solvers.avl_writer import RollOutput
from aero_kernel.tests.formula_builders import all_near
from aero_kernel.tests.hinge_builders import fin_lifted, fins_on_the_wing
from aero_kernel.tests.test_solvers_roll_devices import aileron, wing_geometry

SCRIPT = """#!{python}
import json, pathlib, re, sys
here = pathlib.Path(__file__).resolve().parent
config = json.loads((here / "fake.json").read_text())
geometry = pathlib.Path(sys.argv[1]).read_text()
commands = sys.stdin.read()
n_chord = int(re.search(r"#Nchordwise  Cspace\\n(\\d+)", geometry).group(1))
cl = float(re.search(r"a c (\\S+)", commands).group(1))
delta = float(re.search(r"d1 d1 (\\S+)", commands).group(1))
(here / "seen.json").write_text(json.dumps({{"n_chord": n_chord, "commands": commands, "geometry": geometry}}))
if str(n_chord) in config.get("overflow", []):
    print(config.get("overflow_message", " SDUPL: Vortex array overflow. Increase NVMAX currently"))
    sys.exit(0)
if "p_hat" not in config:
    print(" nothing useful")
    sys.exit(0)
print("  Alpha =   7.08055     pb/2V =   0.99999     p'b/2V = %10.5f" % config["p_hat"][str(n_chord)])
print("  CXtot =   0.07226     Cltot =   0.00385     Cl'tot = %10.5f" % config.get("cl_stab", 0.0))
print("  CLtot = %10.5f" % (cl + config.get("cl_offset", 0.0)))
print("   aileron         = %12.5f" % (delta + config.get("echo_offset", 0.0)))
ratio = config.get("linear_ratio", 1.0)
if isinstance(ratio, dict):
    ratio = ratio[str(n_chord)]
linear = config["p_hat"][str(n_chord)] * ratio
print(" x' mom.  Cl'|    Clp = %10.6f    Clq =  -0.000000" % -0.35)
print(" x' mom.  Cl'|   Cld01 = %10.6f" % (0.0 if delta == 0.0 else linear * 0.35 / delta))
"""

DELTA = 20.0


def as_float(value: object) -> float:
    """A number out of a ``detail`` value."""
    assert isinstance(value, (int, float))
    return float(value)


class FakeAvl(AvlAdapter):
    """The adapter with AeroSandbox's contour work replaced and availability assumed."""

    def available(self) -> bool:
        return True

    async def _contours(self, airfoils: tuple[object, ...]) -> tuple[Contour, ...]:
        return tuple(
            Contour(coordinates=((1.0, 0.0), (0.0, 0.0), (1.0, 0.0)), claf=1.0924) for _ in airfoils
        )


def rolling_airplane() -> AirplaneGeometry:
    document = wing_geometry((0.0, 0.2, 0.4), 1, aileron(0.78, 0.80)).model_dump(
        mode="json", exclude_none=True
    )
    document["xyz_ref"] = [0.05, 0.0, 0.01]
    return AirplaneGeometry.model_validate(document)


@pytest.fixture
def fake(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    script = tmp_path / "fake_avl"
    script.write_text(SCRIPT.format(python=sys.executable))
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setattr("avl_binary.avl_path", lambda: script, raising=False)
    configure(tmp_path, {"12": 0.05, "24": 0.05})
    return tmp_path


def configure(directory: Path, p_hat: dict[str, float], **extra: object) -> None:
    (directory / "fake.json").write_text(json.dumps({"p_hat": p_hat, **extra}))


async def roll(
    airplane: AirplaneGeometry | None = None, cl: float = 0.5, delta: float = DELTA
) -> AvlRoll:
    async with SolverRuntime() as runtime:
        return await FakeAvl(runtime).steady_roll(airplane or rolling_airplane(), cl, delta)


@pytest.mark.asyncio
async def test_the_declared_meshs_value_is_returned_without_warning_when_the_meshes_agree(
    fake: Path,
) -> None:
    found = await roll()
    assert math.isclose(found.p_hat, 0.05, rel_tol=1e-12)
    assert found.warnings == ()


@pytest.mark.asyncio
async def test_roll_file_and_commands_reach_avl(fake: Path) -> None:
    """The last run is the refined one: its file has the controls and the airplane's reference point,
    its commands constrain C_L and the rolling moment and set d1."""
    await roll(cl=0.62, delta=-12.5)
    seen = json.loads((fake / "seen.json").read_text())
    assert seen["n_chord"] == 24
    assert "a c 0.62\nr rm 0\nd1 d1 -12.5\nx\n" in seen["commands"]
    lines = seen["geometry"].splitlines()
    assert lines[lines.index("#Xref    Yref    Zref") + 1] == "0.05 0.0 0.01"
    assert "CONTROL" in lines
    # rolling_airplane: half span 0.4 m, chord 0.2 m, rectangular: S = 2 * 0.4 * 0.2, c = 0.2, b = 0.8
    reference = [float(v) for v in lines[lines.index("#Sref    Cref    Bref") + 1].split()]
    assert all_near(reference, [0.16, 0.2, 0.8], 1e-9)


@pytest.mark.asyncio
async def test_a_disagreement_above_one_percent_is_a_warning_with_both_values(
    fake: Path,
) -> None:
    configure(fake, {"12": 0.05, "24": 0.05 * 1.012})
    found = await roll()
    (warning,) = found.warnings
    assert (warning.code, warning.severity) == ("avl_mesh_not_converged", WarningSeverity.WARNING)
    assert math.isclose(as_float(warning.detail["p_hat_declared"]), 0.05, rel_tol=1e-12)
    assert warning.detail["p_hat_refined"] == pytest.approx(0.0506, abs=1e-9)  # pyright: ignore[reportUnknownMemberType]
    assert math.isclose(found.p_hat, 0.05, rel_tol=1e-12)


@pytest.mark.asyncio
async def test_roll_refinement_warning_and_unchecked(fake: Path) -> None:
    configure(fake, {"12": 0.05, "24": 0.05 * 1.009})
    assert (await roll()).warnings == ()
    configure(fake, {"12": 0.05}, overflow=["24"])
    found = await roll()
    (warning,) = found.warnings
    assert (warning.code, warning.severity) == ("avl_refinement_unchecked", WarningSeverity.WARNING)
    assert math.isclose(found.p_hat, 0.05, rel_tol=1e-12)


@pytest.mark.asyncio
async def test_roll_beyond_primer_range_is_a_warning(fake: Path) -> None:
    configure(fake, {"12": 0.276, "24": 0.276})
    found = await roll()
    (warning,) = found.warnings
    assert (warning.code, warning.severity) == (
        "avl_roll_rate_beyond_range",
        WarningSeverity.WARNING,
    )
    assert warning.detail == {"p_hat": 0.276, "limit": 0.10}
    assert math.isclose(found.p_hat, 0.276, rel_tol=1e-12)  # a value with a caveat, never clipped


@pytest.mark.asyncio
async def test_a_negative_roll_beyond_the_range_warns_too(fake: Path) -> None:
    configure(fake, {"12": -0.15, "24": -0.15})
    assert [w.code for w in (await roll(delta=-DELTA)).warnings] == ["avl_roll_rate_beyond_range"]


@pytest.mark.asyncio
async def test_roll_moment_not_zero_is_internal(fake: Path) -> None:
    configure(fake, {"12": 0.05, "24": 0.05}, cl_stab=0.001)
    with pytest.raises(RuntimeError, match="rolling moment"):
        await roll()


@pytest.mark.asyncio
async def test_cl_mismatch_is_internal(fake: Path) -> None:
    configure(fake, {"12": 0.05, "24": 0.05}, cl_offset=0.01)
    with pytest.raises(RuntimeError, match="not the requested"):
        await roll()


@pytest.mark.asyncio
async def test_control_echo_mismatch_is_internal(fake: Path) -> None:
    configure(fake, {"12": 0.05, "24": 0.05}, echo_offset=0.5)
    with pytest.raises(RuntimeError, match="echoed the control"):
        await roll()


@pytest.mark.asyncio
async def test_an_output_without_the_roll_is_internal(fake: Path) -> None:
    (fake / "fake.json").write_text(json.dumps({}))
    with pytest.raises(RuntimeError, match="did not complete"):
        await roll()


@pytest.mark.asyncio
async def test_a_declared_mesh_that_overflows_is_an_array_limit_error(fake: Path) -> None:
    configure(fake, {}, overflow=["12"])
    with pytest.raises(FormulaError) as raised:
        await roll()
    assert raised.value.code == "avl_array_limit"


@pytest.mark.asyncio
async def test_roll_device_on_unmirrored_surface_is_unsupported(fake: Path) -> None:
    plane = wing_geometry((0.0, 0.2, 0.4), 1, symmetric=False)
    with pytest.raises(FormulaError) as raised:
        await roll(plane)
    assert raised.value.code == "roll_device_on_unmirrored_surface"
    assert not (fake / "seen.json").exists()


@pytest.mark.asyncio
@pytest.mark.parametrize("on_device", [True, False])
async def test_deflected_geometry_state_still_refused(fake: Path, on_device: bool) -> None:
    plane = wing_geometry(
        (0.0, 0.2, 0.4),
        1,
        aileron(deflection_deg=3.0) if on_device else aileron(),
        surface_deflection=None if on_device else 2.0,
    )
    with pytest.raises(FormulaError) as raised:
        await roll(plane)
    assert raised.value.category is ErrorCategory.UNSUPPORTED_CONFIGURATION
    assert "not yet passed to AVL" in raised.value.message
    assert not (fake / "seen.json").exists()


@pytest.mark.asyncio
async def test_a_discontinuous_hinge_of_a_driven_device_is_unsupported(fake: Path) -> None:
    document = wing_geometry((0.0, 0.2, 0.4, 0.6), 1, aileron(0.75, 0.78)).model_dump(
        mode="json", exclude_none=True
    )
    document["wings"]["Main"]["x_secs"][2]["trailing_edge_device"] = {
        "name": "Querruder",
        "role": "aileron",
        "rel_chord_root": 0.70,
        "rel_chord_tip": 0.80,
    }
    airplane = AirplaneGeometry.model_validate(document)
    with pytest.raises(FormulaError) as raised:
        await roll(airplane)
    assert raised.value.code == "hinge_line_discontinuous"


@pytest.mark.asyncio
async def test_an_airplane_without_a_roll_device_is_a_defect_of_the_caller(fake: Path) -> None:
    plane = wing_geometry((0.0, 0.2, 0.4), None)
    with pytest.raises(ValueError, match="device acting as aileron"):
        await roll(plane)


@pytest.mark.asyncio
@pytest.mark.parametrize("delta", [float("nan"), float("inf")])
async def test_a_non_finite_command_is_invalid_input(fake: Path, delta: float) -> None:
    with pytest.raises(FormulaError) as raised:
        await roll(delta=delta)
    assert raised.value.category is ErrorCategory.INVALID_INPUT


def test_roll_settings_public_keys() -> None:
    settings: dict[str, Any] = AvlAdapter(SolverRuntime()).settings()
    assert math.isclose(settings["avl_roll_refinement_tolerance"], 0.01, rel_tol=1e-12)
    assert (settings["avl_roll_nchord_front"], settings["avl_roll_nchord_aft"]) == (12, 8)
    assert math.isclose(settings["avl_roll_branch_tolerance"], 0.10, rel_tol=1e-12)


@pytest.mark.asyncio
async def test_the_wing_reaches_avl_as_a_front_and_an_aft_surface(fake: Path) -> None:
    """Declared mesh: front 12, aft 8 chordwise vortices; the last (refined) run doubles both."""
    await roll()
    geometry = json.loads((fake / "seen.json").read_text())["geometry"]
    lines = geometry.splitlines()
    names = [lines[i + 1] for i, line in enumerate(lines) if line == "SURFACE"]
    counts = [lines[i + 1] for i, line in enumerate(lines) if line == "#Nchordwise  Cspace"]
    assert names == ["Main front", "Main aft"]
    assert counts == ["24   1", "16   1"]
    # the refined run doubles the spanwise strips too: 2 * 24 = 48 strips, 49 SECTION lines on the
    # front piece (one section more than strips)
    front_block = geometry.split("SURFACE\n")[1]
    assert front_block.splitlines().count("SECTION") == 49


@pytest.mark.asyncio
async def test_more_than_fifty_chordwise_vortices_on_one_surface_are_refused(
    fake: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AVL's KCMAX: above 50 it prints an array overflow and returns a zero roll without an error."""
    monkeypatch.setattr("aero_kernel.solvers.avl.SPLIT_N_CHORD", (51, 8))
    with pytest.raises(FormulaError) as raised:
        await roll()
    assert raised.value.code == "avl_array_limit"
    assert raised.value.detail["n_chord"] == 51


@pytest.mark.asyncio
async def test_exactly_fifty_chordwise_vortices_are_allowed_and_the_refined_hundred_is_unchecked(
    fake: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The boundary of KCMAX = 50: the declared 50 pass (a ``>=`` would refuse them), the refined
    2 * 50 = 100 are beyond the limit and stay unchecked."""
    monkeypatch.setattr("aero_kernel.solvers.avl.SPLIT_N_CHORD", (50, 8))
    configure(fake, {"50": 0.05})
    found = await roll()
    assert math.isclose(found.p_hat, 0.05, rel_tol=1e-12)
    (warning,) = found.warnings
    assert warning.code == "avl_refinement_unchecked"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("limit", "exact", "codes"),
    [
        ("AVL_MAX_STRIPS", 96, ["avl_refinement_unchecked"]),
        ("AVL_MAX_VORTICES", 960, ["avl_refinement_unchecked"]),
        ("AVL_MAX_SURFACES", 4, []),  # refining doubles the strips, not the surfaces
    ],
)
async def test_a_lattice_exactly_at_a_fixed_array_is_written_and_one_below_is_refused(
    fake: Path, monkeypatch: pytest.MonkeyPatch, limit: str, exact: int, codes: list[str]
) -> None:
    """The declared mesh has 24 strips on each of two pieces, mirrored: 96 strips; 12 and 8 chordwise
    vortices: 24 * 2 * 12 + 24 * 2 * 8 = 960 vortices; two symmetric surfaces: 4 surfaces. At the
    limit the declared run is written (a doubled strip count exceeds the first two and stays
    unchecked); one below it, the declared mesh is refused."""
    monkeypatch.setattr(f"aero_kernel.solvers.avl.{limit}", exact)
    found = await roll()
    assert math.isclose(found.p_hat, 0.05, rel_tol=1e-12)
    assert [w.code for w in found.warnings] == codes
    monkeypatch.setattr(f"aero_kernel.solvers.avl.{limit}", exact - 1)
    with pytest.raises(FormulaError) as raised:
        await roll()
    assert raised.value.code == "avl_array_limit"


@pytest.mark.asyncio
async def test_a_refined_mesh_beyond_fifty_is_unchecked_not_wrong(
    fake: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("aero_kernel.solvers.avl.SPLIT_N_CHORD", (26, 8))
    configure(fake, {"26": 0.05})
    found = await roll()
    assert math.isclose(found.p_hat, 0.05, rel_tol=1e-12)
    assert [w.code for w in found.warnings] == ["avl_refinement_unchecked"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "message",
    [
        " SDUPL: Strip array overflow. Increase NSMAX currently          500",
        " SDUPL: Surface array overflow. Increase NFMAX currently          100",
    ],
)
async def test_a_strip_or_surface_overflow_is_an_array_limit_too(fake: Path, message: str) -> None:
    """AVL stops at 500 strips (NSMAX) and 100 surfaces (NFMAX) with only this message: without the
    marker the refined run would be an internal error instead of an unchecked refinement."""
    configure(fake, {"12": 0.05}, overflow=["24"], overflow_message=message)
    found = await roll()
    assert [w.code for w in found.warnings] == ["avl_refinement_unchecked"]


@pytest.mark.asyncio
async def test_a_trimmed_roll_far_from_the_linear_response_is_a_branch_inconsistency(
    fake: Path,
) -> None:
    """BRYAN at 96 spanwise strips: AVL's Newton step lands on a spurious branch (p'b/2V 0.82491,
    alpha 10.8 deg) while its derivatives at the state without roll (Clp -0.190612, Cld01 0.003311,
    a linear response of 0.3474) are not wrong by that factor. Every other check of the run passes."""
    configure(fake, {"12": 0.82491, "24": 0.82491}, linear_ratio=0.3474 / 0.82491)
    with pytest.raises(FormulaError) as raised:
        await roll()
    assert raised.value.code == "avl_roll_branch_inconsistent"
    assert raised.value.category is ErrorCategory.NOT_CONVERGED
    assert math.isclose(as_float(raised.value.detail["p_hat"]), 0.82491, rel_tol=1e-12)
    assert math.isclose(float(raised.value.detail["p_hat_linear"]), 0.3474, abs_tol=2e-4)  # pyright: ignore[reportArgumentType]


@pytest.mark.asyncio
@pytest.mark.parametrize("ratio", [0.93, 1.07])
async def test_a_nonlinearity_within_ten_percent_is_accepted(fake: Path, ratio: float) -> None:
    configure(fake, {"12": 0.276, "24": 0.276}, linear_ratio=ratio)
    found = await roll()
    assert math.isclose(found.p_hat, 0.276, rel_tol=1e-12)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("limit", "value"),
    [("AVL_MAX_STRIPS", 10), ("AVL_MAX_VORTICES", 100), ("AVL_MAX_SURFACES", 3)],
)
async def test_a_lattice_beyond_a_fixed_array_is_counted_before_it_is_written(
    fake: Path, monkeypatch: pytest.MonkeyPatch, limit: str, value: int
) -> None:
    """AVL stops at 500 strips, 6000 vortices and 100 surfaces (mirror images included) and some
    overflows do not even print a message, so the adapter counts first: here the declared mesh."""
    monkeypatch.setattr(f"aero_kernel.solvers.avl.{limit}", value)
    with pytest.raises(FormulaError) as raised:
        await roll()
    assert raised.value.code == "avl_array_limit"
    # 24 strips on each of the two pieces, mirrored; 12 and 8 chordwise vortices
    assert raised.value.detail["strips"] == 96
    assert raised.value.detail["vortices"] == 24 * 2 * 12 + 24 * 2 * 8


@pytest.mark.asyncio
async def test_a_refined_run_off_the_linear_branch_leaves_the_declared_value_unchecked(
    fake: Path,
) -> None:
    """The declared run passed every check; the refined lattice's Newton iteration lands on a spurious
    branch (BRYAN at 96 strips did): the value stands, the refinement is declared unchecked and
    names the reason. A declared run off the branch stays an error (the test above)."""
    configure(
        fake,
        {"12": 0.276, "24": 0.82491},
        linear_ratio={"12": 1.0, "24": 0.3474 / 0.82491},
    )
    found = await roll()
    assert math.isclose(found.p_hat, 0.276, rel_tol=1e-12)
    (warning,) = [w for w in found.warnings if w.code == "avl_refinement_unchecked"]
    assert warning.severity is WarningSeverity.WARNING
    assert warning.detail["reason"] == "avl_roll_branch_inconsistent"
    assert "no consistent solution" in warning.message


class RefinedRunFails(FakeAvl):
    """The adapter whose refined run (twice the spanwise count) raises ``error``."""

    error: Exception

    async def _run_roll(
        self,
        surfaces: tuple[MeshSurface, ...],
        contours: tuple[Contour, ...],
        mesh: tuple[int, int],
        run: tuple[float, float, float],
        reference: MainWingProperties,
        xyz_ref: tuple[float, float, float],
    ) -> RollOutput:
        if mesh[1] > 24:
            raise self.error
        return await super()._run_roll(surfaces, contours, mesh, run, reference, xyz_ref)


async def refined_fails(error: Exception) -> AvlRoll:
    class Failing(RefinedRunFails):
        pass

    Failing.error = error
    async with SolverRuntime() as runtime:
        return await Failing(runtime).steady_roll(rolling_airplane(), 0.5, DELTA)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("category", "code"),
    [
        (ErrorCategory.UNSUPPORTED_CONFIGURATION, "avl_array_limit"),
        (ErrorCategory.NOT_CONVERGED, "avl_roll_branch_inconsistent"),
    ],
)
async def test_a_refined_run_beyond_the_arrays_or_off_the_branch_is_an_unchecked_refinement(
    fake: Path, category: ErrorCategory, code: str
) -> None:
    found = await refined_fails(FormulaError(category, code, "refined", "none"))
    assert found.p_hat == 0.05
    (warning,) = [w for w in found.warnings if w.code == "avl_refinement_unchecked"]
    assert warning.detail["reason"] == code


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error",
    [
        FormulaError(ErrorCategory.NOT_CONVERGED, "not_converged", "refined", "none"),
        FormulaError(ErrorCategory.INVALID_INPUT, "invalid_input", "refined", "none"),
        RuntimeError("the vortex lattice run did not complete"),
    ],
    ids=["not_converged", "invalid_input", "internal"],
)
async def test_any_other_error_of_the_refined_run_propagates(fake: Path, error: Exception) -> None:
    with pytest.raises(type(error)):
        await refined_fails(error)


@pytest.mark.asyncio
@pytest.mark.parametrize(("ratio", "outcome"), [(0.25 / 0.2775, "raises"), (0.25 / 0.2255, "ok")])
async def test_the_branch_guard_measures_against_the_linear_rate(
    fake: Path, ratio: float, outcome: str
) -> None:
    """Linear 0.25: p_hat 0.2775 differs by 11 % of it and is refused; 0.2255 differs by 9.8 % and is
    accepted. Measured against p_hat instead, the two would be decided the other way round."""
    p_hat = 0.25 / ratio
    configure(fake, {"12": p_hat, "24": p_hat}, linear_ratio=ratio)
    if outcome == "raises":
        with pytest.raises(FormulaError) as raised:
            await roll()
        assert raised.value.code == "avl_roll_branch_inconsistent"
    else:
        assert math.isclose((await roll()).p_hat, p_hat, rel_tol=1e-12)


def test_the_array_limits_are_those_of_the_avl_source() -> None:
    """The adapter's constants are AVL 3.40's own: NSMAX, NVMAX and NFMAX of Avl/src/AVL.INC and
    KCMAX of Avl/src/amake.f (the tests above monkeypatch them)."""
    source = Path(__file__).resolve().parents[2] / "Avl" / "src"
    include = (source / "AVL.INC").read_text()
    found = {
        name: int(re.search(rf"{name}\s*=\s*(\d+)", include).group(1))  # type: ignore[union-attr]
        for name in ("NVMAX", "NSMAX", "NFMAX")
    }
    kcmax = int(re.search(r"KCMAX\s*=\s*(\d+)", (source / "amake.f").read_text()).group(1))  # type: ignore[union-attr]
    assert (found["NSMAX"], found["NVMAX"], found["NFMAX"], kcmax) == (500, 6000, 100, 50)
    assert (
        avl_module.AVL_MAX_STRIPS,
        avl_module.AVL_MAX_VORTICES,
        avl_module.AVL_MAX_SURFACES,
        avl_module.AVL_MAX_CHORD_VORTICES,
    ) == (500, 6000, 100, 50)


@pytest.mark.asyncio
async def test_the_roll_run_declares_a_bridged_gap(fake: Path) -> None:
    """Every run declares its joints (gh-1637): the fin 5 mm above the tail."""
    found = await roll(fin_lifted(0.005))
    (warning,) = [w for w in found.warnings if w.code.startswith("avl_joint")]
    assert warning.code == "avl_joint_gap_bridged"
    assert (warning.detail["first"], warning.detail["second"]) == ("Tail", "Fin")


@pytest.mark.asyncio
async def test_the_refined_roll_mesh_keeps_the_components_of_the_declared_one(fake: Path) -> None:
    """Fins on the wing at the fifth station of the refined roll mesh (sine-spaced, 48 strips over
    0.4 m: 0.0652 m), which lies between two stations of the declared one (24 strips)."""
    found = await roll(fins_on_the_wing(round(0.4 * math.sin(0.5 * math.pi * 5 / 48), 9)))
    assert "avl_joint_off_station" in [w.code for w in found.warnings]
    seen = json.loads((fake / "seen.json").read_text())  # the last run: the refined one
    assert seen["n_chord"] == 24
    lines = seen["geometry"].splitlines()
    names = [lines[i + 1] for i, line in enumerate(lines) if line == "SURFACE"]
    numbers = [int(lines[i + 1]) for i, line in enumerate(lines) if line == "COMPONENT"]
    by_name = dict(zip(names, numbers, strict=True))
    fins = {number for name, number in by_name.items() if name.startswith("Fin")}
    mains = {number for name, number in by_name.items() if name.startswith("Main")}
    assert len(fins) == len(mains) == 1
    assert fins != mains
