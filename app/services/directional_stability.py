"""The directional (weathercock) stability of a design among the flown plan models (gh-1605).

The design's ``weathercock-stability-md`` comes from the kernel; the plan models' values come from
the generated reference (``scripts/build_evaluation_reference.py``): the kernel's golden values of
the plan documents as delivered, regression values and not measurements. The block compares and
never judges: no bound is given because no sourced threshold for model size exists (ADR 0022: the
kernel stays the one producer of the design's number).
"""

from __future__ import annotations

import statistics
from typing import Any

from app.schemas.agent_evaluation import (
    AgentDirectional,
    AgentDirectionalFleet,
    AgentWorldValues,
    FleetNeighbour,
)
from app.schemas.agent_interface import AgentMessage, AgentQuantityResult

QUANTITY = "weathercock-stability-md"
SPEED = "at the minimum-drag speed"
# AVL's default axes (aero_kernel/solvers/avl.py, lateral derivatives). A body-axis C_n_beta mixes in
# the dihedral effect with the angle of attack and is not comparable (szymansk/da3Dalus_simulation#2).
AXES = "stability axes"
NEAREST = 3
REFERENCE_KEY = "weathercock_stability_md"

SOURCE = (
    "Kernel golden values of the reference fleet (aero_kernel/tests/test_plan_batch_fleet.py): "
    "regression values of the plan documents as delivered, not measurements. A plan model "
    "without a value in a world (not applicable or failed) is not counted there."
)
CAVEAT = (
    "The fleet contains flown plan models whose value is near zero (see `minimum` and "
    "`minimum_model` per world): a small value alone does not say that a design cannot fly, and "
    "the kernel's value of such a model may itself be in question. No sourced threshold for model "
    "size exists, so none is given; the comparison is over the whole fleet, with or without a "
    "mission."
)


def _by_value(item: tuple[float, dict[str, Any]]) -> float:
    """Sort key: the value of a (value, member) pair."""
    return item[0]


def _fleet_world(
    members: list[dict[str, Any]], world: str, design: float | None
) -> AgentDirectionalFleet | None:
    """The statistics of one world, and the nearest models when the design has a value there."""
    found = [(m["worlds"][world], m) for m in members if world in m["worlds"]]
    if not found:
        return None
    values = [value for value, _ in found]
    nearest: list[FleetNeighbour] = []
    if design is not None:
        ranked = sorted(found, key=lambda item: (abs(item[0] - design), item[1]["member"]))
        nearest = [
            FleetNeighbour(name=m["member"], value=value, mission_class=m["mission_class"])
            for value, m in ranked[:NEAREST]
        ]
    smallest, largest = min(found, key=_by_value), max(found, key=_by_value)
    return AgentDirectionalFleet(
        median=statistics.median(values),
        minimum=smallest[0],
        minimum_model=smallest[1]["member"],
        maximum=largest[0],
        maximum_model=largest[1]["member"],
        count=len(values),
        nearest=nearest,
    )


def _message(result: AgentQuantityResult) -> AgentMessage:
    """Why the kernel gave no value: its own error or reason, never a substitute (ADR 0020)."""
    found = result.error or result.reason
    if found is not None:
        return found
    return AgentMessage(
        code="notice:no_value", message=f"The kernel gave no value (status {result.status})."
    )


def directional_block(
    result: AgentQuantityResult, design: AgentWorldValues | None, data: dict[str, Any]
) -> AgentDirectional | None:
    """The block for the kernel's answer ``result`` (``design``: its values per world).

    Args:
        result: The kernel's ``weathercock-stability-md`` answer.
        design: Its values per world, or null when it has none.
        data: The generated reference file's content.

    Returns:
        The block, or null when the reference carries no plan-model values.
    """
    entry = data.get(REFERENCE_KEY)
    if entry is None or not entry["members"]:
        return None
    members = entry["members"]
    worlds = sorted({world for m in members for world in m["worlds"]})
    fleet = {}
    for world in worlds:
        value = None if design is None else design.worlds.get(world)
        stats = _fleet_world(members, world, value)
        if stats is not None:
            fleet[world] = stats
    return AgentDirectional(
        quantity=QUANTITY,
        unit=entry["unit"],
        speed=SPEED,
        axes=AXES,
        status=result.status,
        design=design,
        message=None if design is not None else _message(result),
        fleet=fleet,
        source=SOURCE,
        caveat=CAVEAT,
    )
