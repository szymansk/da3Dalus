"""Guard for clone_aeroplane_subgraph (gh-1549): no data column is forgotten.

The clone service builds each new row by hand (foreign keys are re-pointed), so a
column added to a model later is silently lost on snapshot / branch / restore --
exactly how ``wing_xsecs.dihedral`` was lost.  This test reads the keyword
arguments of every ``...Model(...)`` constructor call in the service and compares
them with the mapped columns of the model.  A column that is neither copied nor
listed in ``DELIBERATELY_NOT_COPIED`` (with its reason) fails the test.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
from sqlalchemy import inspect

import app.services.aeroplane_clone_service as clone_service
from app.models import aeroplanemodel, component_tree, computation_config
from app.models import mission_objective, stability_result

_PRIMARY_KEY = "new primary key of the new row"
_OWN_TIMESTAMP = "bookkeeping timestamp: the new row gets its own"

#: model class name -> {column attribute: why it is not copied}
DELIBERATELY_NOT_COPIED: dict[str, dict[str, str]] = {
    "AeroplaneModel": {
        "id": _PRIMARY_KEY,
        "created_at": _OWN_TIMESTAMP,
        "updated_at": _OWN_TIMESTAMP,
    },
    "AircraftComputationConfigModel": {"id": _PRIMARY_KEY},
    "ComponentTreeNodeModel": {
        "id": _PRIMARY_KEY,
        "created_at": _OWN_TIMESTAMP,
        "updated_at": _OWN_TIMESTAMP,
    },
    "DesignAssumptionModel": {"id": _PRIMARY_KEY, "updated_at": _OWN_TIMESTAMP},
    "FuselageModel": {"id": _PRIMARY_KEY},
    "FuselageXSecSuperEllipseModel": {"id": _PRIMARY_KEY},
    "LoadingScenarioModel": {"id": _PRIMARY_KEY, "created_at": _OWN_TIMESTAMP},
    "MissionObjectiveModel": {"id": _PRIMARY_KEY},
    "StabilityResultModel": {"id": _PRIMARY_KEY},
    "WeightItemModel": {"id": _PRIMARY_KEY},
    "WingModel": {"id": _PRIMARY_KEY},
    "WingXSecDetailModel": {"id": _PRIMARY_KEY},
    "WingXSecModel": {"id": _PRIMARY_KEY},
    "WingXSecSpareModel": {"id": _PRIMARY_KEY},
    "WingXSecTedServoModel": {"id": _PRIMARY_KEY},
    "WingXSecTrailingEdgeDeviceModel": {"id": _PRIMARY_KEY},
    "WingXSecTurbulatorModel": {"id": _PRIMARY_KEY},
}

_MODEL_MODULES = (
    aeroplanemodel,
    component_tree,
    computation_config,
    mission_objective,
    stability_result,
)


def _copied_keywords() -> dict[str, set[str]]:
    """Keyword names passed to every ``XyzModel(...)`` call of the clone service."""
    tree = ast.parse(Path(clone_service.__file__).read_text(encoding="utf-8"))
    copied: dict[str, set[str]] = {}
    for node in ast.walk(tree):
        is_model_call = (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id.endswith("Model")
        )
        if is_model_call:
            copied.setdefault(node.func.id, set()).update(k.arg for k in node.keywords)
    return copied


def _model_class(name: str):
    for module in _MODEL_MODULES:
        if hasattr(module, name):
            return getattr(module, name)
    raise AssertionError(f"model {name} not found")


def test_every_cloned_model_is_covered_by_the_guard():
    assert set(_copied_keywords()) == set(DELIBERATELY_NOT_COPIED)


@pytest.mark.parametrize("model_name", sorted(DELIBERATELY_NOT_COPIED))
def test_every_column_is_copied_or_deliberately_excluded(model_name):
    columns = {c.key for c in inspect(_model_class(model_name)).columns}
    handled = _copied_keywords()[model_name] | set(DELIBERATELY_NOT_COPIED[model_name])
    assert columns - handled == set()


@pytest.mark.parametrize("model_name", sorted(DELIBERATELY_NOT_COPIED))
def test_no_exclusion_is_stale(model_name):
    copied = _copied_keywords()[model_name]
    excluded = set(DELIBERATELY_NOT_COPIED[model_name])
    assert excluded & copied == set()
