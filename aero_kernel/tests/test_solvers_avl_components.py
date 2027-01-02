"""The ``COMPONENT`` every AVL run writes: one for surfaces that touch, own ones for the rest (gh-1637).

Measured on HANG_150_CROSS (AVL 3.40, lateral run): the fin and the tail in one component give
``C_n,beta`` 0.0752, in two 0.0536 (the finite core between components damps the fin). The main
wing must never share a component with the tail surfaces: its centre trailing leg passes the fin's
control points, and without the finite core the value jumps between 0.01 and 170 with the wing's
height. So the geometry file of every run is read back here, not the mesh.
"""

from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from aero_kernel.geometry import AirplaneGeometry
from aero_kernel.runtime import SolverRuntime
from aero_kernel.solvers.air import AirState
from aero_kernel.solvers.avl import AvlAdapter, Contour
from aero_kernel.solvers.avl_writer import GEOMETRY_FILE
from aero_kernel.tests.hinge_builders import (
    conventional,
    device,
    dorsal_fin,
    t_tail_on_the_wing,
    wing_document,
)

AIR = AirState(density=1.225, dynamic_viscosity=1.8e-5, speed_of_sound=340.0)

Run = Callable[[AvlAdapter, AirplaneGeometry], Awaitable[object]]

RUNS: dict[str, Run] = {
    "neutral point": lambda avl, plane: avl.neutral_point(plane, 0.5),
    "spanwise loads": lambda avl, plane: avl.spanwise_loads(plane, 0.5),
    "steady roll": lambda avl, plane: avl.steady_roll(plane, 0.5, 10.0),
    "lateral derivatives": lambda avl, plane: avl.lateral_derivatives(plane, 0.5, 0.1),
    "hinge moments": lambda avl, plane: avl.hinge_moments(
        plane, cl=0.5, role="rudder", delta_deg=5.0, speed_ms=15.0, air=AIR
    ),
    "trim": lambda avl, plane: avl.trim(plane, 0.5, 0.1),
}


class _GeometrySeenError(Exception):
    """Carries the geometry file out of the run before any process starts."""


class Recorder(AvlAdapter):
    """The adapter with AeroSandbox's contour work replaced and availability assumed."""

    def available(self) -> bool:
        return True

    async def _contours(self, airfoils: tuple[object, ...]) -> tuple[Contour, ...]:
        return tuple(
            Contour(coordinates=((1.0, 0.0), (0.0, 0.0), (1.0, 0.0)), claf=1.0924) for _ in airfoils
        )


def fin_behind_the_tail() -> AirplaneGeometry:
    """The builders' airplane with the fin moved behind the tail's trailing edge: nothing touches."""
    wings = {
        "Main": wing_document(
            "Main wing",
            "main_wing",
            [(0.0, y, 0.0, 0.2) for y in (0.0, 0.2, 0.4)],
            {1: device("aileron", "aileron", 0.75)},
        ),
        "Tail": wing_document(
            "Tail",
            "horizontal_tail",
            [(0.6, 0.0, 0.0, 0.1), (0.6, 0.15, 0.0, 0.1)],
            {0: device("elevator", "elevator", 0.6)},
        ),
        "Fin": wing_document(
            "Fin",
            "vertical_tail",
            [(0.9, 0.0, 0.0, 0.12), (0.9, 0.0, 0.12, 0.1)],
            {0: device("rudder", "rudder", 0.6)},
            symmetric=False,
        ),
    }
    return AirplaneGeometry.model_validate({"name": "plane", "wings": wings})


async def written_components(
    run: Run, plane: AirplaneGeometry, monkeypatch: pytest.MonkeyPatch
) -> dict[str, set[int]]:
    """The components the first geometry file of a run declares, by wing (Main, Tail, Fin)."""

    async def capture(files: dict[str, str | bytes], *_args: Any, **_kwargs: Any) -> None:
        raise _GeometrySeenError(files[GEOMETRY_FILE])

    monkeypatch.setattr("avl_binary.avl_path", lambda: Path("avl"), raising=False)
    async with SolverRuntime() as runtime:
        monkeypatch.setattr(runtime, "run_process", capture)
        with pytest.raises(_GeometrySeenError) as seen:
            await run(Recorder(runtime), plane)
    lines = str(seen.value.args[0]).splitlines()
    names = [lines[i + 1] for i, line in enumerate(lines) if line == "SURFACE"]
    numbers = [int(lines[i + 1]) for i, line in enumerate(lines) if line == "COMPONENT"]
    assert len(names) == len(numbers)  # every surface declares its component, none takes a default
    found: dict[str, set[int]] = {"Main": set(), "Tail": set(), "Fin": set()}
    for name, number in zip(names, numbers, strict=True):
        found[name.split()[0]].add(number)
    return found


@pytest.mark.asyncio
@pytest.mark.parametrize("name", list(RUNS))
async def test_a_fin_standing_on_the_tail_shares_the_tails_component_and_never_the_wings(
    name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    found = await written_components(RUNS[name], conventional(), monkeypatch)
    assert len(found["Main"]) == 1
    assert found["Tail"] == found["Fin"]
    assert len(found["Tail"]) == 1
    assert found["Main"] != found["Tail"]


@pytest.mark.asyncio
@pytest.mark.parametrize("name", list(RUNS))
async def test_surfaces_that_do_not_touch_have_three_components(
    name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    found = await written_components(RUNS[name], fin_behind_the_tail(), monkeypatch)
    assert [len(found[wing]) for wing in ("Main", "Tail", "Fin")] == [1, 1, 1]
    assert len(found["Main"] | found["Tail"] | found["Fin"]) == 3


@pytest.mark.asyncio
@pytest.mark.parametrize("name", list(RUNS))
@pytest.mark.parametrize("layout", [dorsal_fin, t_tail_on_the_wing])
async def test_the_wing_never_shares_a_component_with_the_tail_through_the_fin(
    name: str, layout: Callable[[], AirplaneGeometry], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The fin meets the wing and the tail: it is joined to the tail, the wing stays alone.

    Measured on HANG_150_CROSS with such fins (``C_n,beta``, dorsal fin / fin on the wing root with
    a T-tail): fin and tail joined 0.0642 / 0.0235, the wing joined too 0.0644 / 0.0243, wing and
    fin without the tail 0.0338 / 0.0206, all separate 0.0360 / 0.0199.
    """
    found = await written_components(RUNS[name], layout(), monkeypatch)
    assert [len(found[wing]) for wing in ("Main", "Tail", "Fin")] == [1, 1, 1]
    assert found["Tail"] == found["Fin"]
    assert found["Main"] != found["Tail"]
