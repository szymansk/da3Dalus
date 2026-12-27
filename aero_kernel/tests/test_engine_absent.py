"""The absent outcome of a catalogue read (ARCHITECTURE ch. 8.5, 8.11, 8.13; gh-1575 slice 1).

A world-free catalogue read (tool ``KAT``) may return ``Absent`` for an output its entry lists in
``optional:``: the caller left the field out of the pushed components. Then

- requested directly, the quantity is ``not_applicable`` with reason ``not_given`` naming the datum;
- a reader that lists the parameter in ``optional:`` receives ``None``;
- any other reader is ``missing_input`` with ``input_path`` = the datum;
- a reader that takes the value's canon default does so through ``ctx.default``: recorded in
  ``provenance.defaults_used`` and declared by the ``catalogue_default_used`` notice.

No new status is introduced.
"""

import logging
from collections.abc import Mapping
from typing import Any

import pytest
from aero_kernel.build import Build
from aero_kernel.cache import DedupedCache, MemoryCache
from aero_kernel.canon.model import CanonModel
from aero_kernel.context import Absent, Context, Inputs
from aero_kernel.engine import evaluate
from aero_kernel.errors import ErrorCategory, FormulaError
from aero_kernel.registry import Registry
from aero_kernel.schema import (
    AircraftInput,
    ComputeResult,
    QuantityResult,
    QuantityStatus,
    ReasonCode,
)
from aero_kernel.tests.engine_builders import NO_SOLVERS, Impl, request
from aero_kernel.tests.graph_builders import formula, model_of, quantity
from aero_kernel.tests.wing_builders import airplane_document
from pydantic import ValidationError

pytestmark = pytest.mark.asyncio

DATUM = "components.motor.efficiency_pct"
SOURCE = "test source: a starting value"
DEFAULTS: dict[str, dict[str, Any]] = {
    "cat-eff": {
        "value": 0.75,
        "unit": "1",
        "basis": "start",
        "source": SOURCE,
        "regime": "RC and UAV, test value",
    }
}


def _model(**catalogue_extra: Any) -> CanonModel:
    quantities: dict[str, dict[str, Any]] = {
        "airplane": quantity("input", type="airplane"),
        "components": quantity("input", type="components"),
        "cat-eff": quantity("derived", data=["component:brushless_motor.efficiency_pct"]),
        "cat-kv": quantity("derived"),
        "opt-read-q": quantity("output"),
        "req-read-q": quantity("output"),
        "default-read-q": quantity("output"),
        "after-req-q": quantity("output"),
        "blame-q": quantity("output"),
    }
    catalogue = formula(
        {"c": "components"}, {"eff": "cat-eff", "kv": "cat-kv"}, optional=["eff"], tool="KAT"
    )
    catalogue.update(catalogue_extra)
    formulas: dict[str, dict[str, Any]] = {
        "catalogue": catalogue,
        "opt-reader": formula(
            {"eff": "cat-eff", "kv": "cat-kv"}, {"r": "opt-read-q"}, optional=["eff"]
        ),
        "req-reader": formula({"kv": "cat-kv", "eff": "cat-eff"}, {"r": "req-read-q"}),
        "default-reader": formula({"eff": "cat-eff"}, {"r": "default-read-q"}, optional=["eff"]),
        "after-req": formula({"r": "req-read-q"}, {"r2": "after-req-q"}),
        "blame": formula({"eff": "cat-eff"}, {"r": "blame-q"}, optional=["eff"]),
    }
    return model_of(quantities, formulas, defaults=DEFAULTS)


async def _catalogue_absent(x: Inputs, ctx: Context) -> Mapping[str, object]:
    return {"eff": Absent(datum=DATUM), "kv": 900.0}


async def _catalogue_present(x: Inputs, ctx: Context) -> Mapping[str, object]:
    return {"eff": 0.8, "kv": 900.0}


SEEN: list[object] = []


async def _opt_reader(x: Inputs, ctx: Context) -> Mapping[str, object]:
    SEEN.append(x["eff"])
    return {"r": 1.0}


async def _req_reader(x: Inputs, ctx: Context) -> Mapping[str, object]:
    return {"r": 2.0}


async def _default_reader(x: Inputs, ctx: Context) -> Mapping[str, object]:
    eff = x["eff"]
    value = ctx.default("eff") if eff is None else eff
    assert isinstance(value, float)
    return {"r": value}


async def _after_req(x: Inputs, ctx: Context) -> Mapping[str, object]:
    return {"r2": 3.0}


async def _blame(x: Inputs, ctx: Context) -> Mapping[str, object]:
    raise FormulaError(
        ErrorCategory.INVALID_INPUT,
        "missing_input",
        "blame needs the efficiency after all",
        "Push it.",
        parameter="eff",
    )


def _build(catalogue: Impl = _catalogue_absent) -> Build:
    from aero_kernel.graph import CanonGraph

    model = _model()
    registry = Registry()
    implementations: dict[str, Impl] = {
        "catalogue": catalogue,
        "opt-reader": _opt_reader,
        "req-reader": _req_reader,
        "default-reader": _default_reader,
        "after-req": _after_req,
        "blame": _blame,
    }
    for slug, implementation in implementations.items():
        registry.formula(slug)(implementation)
    return Build(
        model=model,
        graph=CanonGraph(model),
        digest="sha256:" + "cd" * 32,
        registry=registry,
        report=registry.check_traceability(model),
    )


def _aircraft() -> AircraftInput:
    return AircraftInput.model_validate(
        {"airplane": airplane_document(), "values": {}, "components": {"schema_version": 3}}
    )


async def _run(
    *slugs: str,
    catalogue: Impl = _catalogue_absent,
    build: Build | None = None,
    cache: DedupedCache | None = None,
) -> ComputeResult:
    return await evaluate(
        build or _build(catalogue), _aircraft(), request(*slugs), solvers=NO_SOLVERS, cache=cache
    )


def _by_slug(result: ComputeResult) -> dict[str, QuantityResult]:
    return {q.slug: q for q in result.quantities}


async def test_an_absent_output_requested_directly_is_not_applicable_not_given_naming_the_datum() -> (
    None
):
    result = _by_slug(await _run("cat-eff", "cat-kv"))
    eff = result["cat-eff"]
    assert eff.status is QuantityStatus.NOT_APPLICABLE
    assert eff.value is None
    assert eff.error is None
    assert eff.reason is not None
    assert eff.reason.code is ReasonCode.NOT_GIVEN
    assert f"`{DATUM}`" in eff.reason.message
    assert "`cat-eff`" in eff.reason.message
    # the sibling output of the same read is unaffected
    assert result["cat-kv"].status is QuantityStatus.OK
    assert result["cat-kv"].value == 900.0


async def test_a_reader_that_lists_the_parameter_as_optional_receives_none() -> None:
    SEEN.clear()
    result = _by_slug(await _run("opt-read-q"))
    assert result["opt-read-q"].status is QuantityStatus.OK
    assert SEEN == [None]


async def test_a_reader_that_does_not_list_it_is_missing_input_with_the_datum_as_input_path() -> (
    None
):
    result = _by_slug(await _run("req-read-q", "after-req-q"))
    req = result["req-read-q"]
    assert req.status is QuantityStatus.ERROR
    assert req.error is not None
    assert req.error.code == "missing_input"
    assert req.error.category is ErrorCategory.INVALID_INPUT
    assert req.error.input_path == DATUM
    assert f"`{DATUM}`" in req.error.message
    assert "`cat-eff`" in req.error.message
    assert req.error.detail == {"inputs": ["cat-eff"], "data": [DATUM]}
    # its dependents inherit the failure as usual (row 4)
    after = result["after-req-q"]
    assert after.error is not None
    assert after.error.code == "upstream_failed"


async def test_a_present_value_reaches_every_reader_unchanged() -> None:
    SEEN.clear()
    result = _by_slug(
        await _run("cat-eff", "opt-read-q", "req-read-q", catalogue=_catalogue_present)
    )
    assert result["cat-eff"].value == 0.8
    assert result["req-read-q"].status is QuantityStatus.OK
    assert SEEN == [0.8]


async def test_a_default_taken_through_the_context_is_declared_and_in_the_provenance(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="aero_kernel.engine")
    result = await _run("default-read-q")
    got = result.quantities[0]
    assert got.status is QuantityStatus.OK
    assert got.value == 0.75
    [notice] = [w for w in got.warnings if w.code == "catalogue_default_used"]
    assert notice.severity.value == "notice"
    assert f"`{DATUM}`" in notice.message
    assert "0.75" in notice.message
    assert SOURCE in notice.message
    assert notice.detail == {
        "datum": DATUM,
        "quantity": "cat-eff",
        "value": 0.75,
        "unit": "1",
        "source": SOURCE,
    }
    [used] = result.provenance.defaults_used
    assert (used.slug, used.value, used.unit, used.source) == ("cat-eff", 0.75, "1", SOURCE)
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("default used")]
    assert lines == [f"default used: cat-eff = 0.75 1 ({SOURCE})"]


async def test_a_reader_that_does_not_take_the_default_claims_none() -> None:
    result = await _run("opt-read-q")
    assert result.provenance.defaults_used == ()
    assert result.quantities[0].warnings == ()


async def test_a_default_taken_is_declared_again_on_a_cache_hit() -> None:
    build, cache = _build(), DedupedCache(MemoryCache(max_entries=16))
    first = await _run("default-read-q", build=build, cache=cache)
    second = await _run("default-read-q", build=build, cache=cache)
    assert second.quantities[0].from_cache is True
    assert second.provenance.defaults_used == first.provenance.defaults_used
    assert [w.code for w in second.quantities[0].warnings] == ["catalogue_default_used"]


async def test_an_absent_output_survives_the_cache() -> None:
    build, cache = _build(), DedupedCache(MemoryCache(max_entries=16))
    await _run("cat-eff", build=build, cache=cache)
    again = await _run("cat-eff", "req-read-q", build=build, cache=cache)
    assert again.quantities[0].from_cache is False  # a not_applicable result has no from_cache
    by = _by_slug(again)
    assert by["cat-eff"].status is QuantityStatus.NOT_APPLICABLE
    assert by["req-read-q"].error is not None
    assert by["req-read-q"].error.input_path == DATUM


async def test_a_formula_that_blames_an_absent_optional_parameter_points_at_the_datum() -> None:
    result = await _run("blame-q")
    error = result.quantities[0].error
    assert error is not None
    assert error.code == "missing_input"
    assert error.input_path == DATUM


async def test_absent_for_an_output_the_entry_does_not_declare_optional_is_a_defect() -> None:
    async def wrong(x: Inputs, ctx: Context) -> Mapping[str, object]:
        return {"eff": 0.8, "kv": Absent(datum="components.motor.kv_rpm_per_volt")}

    result = await _run("cat-kv", catalogue=wrong)
    error = result.quantities[0].error
    assert error is not None
    assert error.category is ErrorCategory.INTERNAL


async def test_only_a_world_free_catalogue_read_may_declare_an_optional_output() -> None:
    with pytest.raises(ValidationError, match="optional output"):
        _model(tool="APP")
    assert _model().formula("calc:catalogue") is not None


async def test_optional_still_refuses_a_name_that_is_neither_input_nor_output() -> None:
    with pytest.raises(ValidationError, match="no input"):
        _model(optional=["nothing"])
