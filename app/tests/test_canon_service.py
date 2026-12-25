"""Expert View backend (gh-1282, ADR 0030): the canon service with the kernel boundary stubbed."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable

import pytest
from aero_kernel.schema import (
    AircraftInput,
    ComputeRequest,
    ComputeResult,
    KernelError,
    Provenance,
    QuantityResult,
    QuantityStatus,
    Reason,
    ReasonCode,
    TimeBounds,
    Timing,
)

from app.core.exceptions import NotFoundError, ValidationError
from sqlalchemy.orm import Session

from app.schemas.canon import CanonComputeRequest, CanonFleetRef
from app.services import canon_service
from aero_kernel import CachedKernel

PROVENANCE = Provenance(build_digest="test")

# A fleet aircraft needs no database: the session of a fleet request is never used.
NO_DB = Session()


def ok(slug: str, value: float) -> QuantityResult:
    return QuantityResult(
        slug=slug, unit="m/s", status=QuantityStatus.OK, value=value, tool="APP", application="a"
    )


def skipped_long_run(slug: str) -> QuantityResult:
    return QuantityResult(
        slug=slug,
        status=QuantityStatus.SKIPPED,
        reason=Reason(code=ReasonCode.LONG_RUN_NOT_INCLUDED, message="needs minutes"),
    )


class StubKernel:
    """Replaces ``aero_kernel.compute``: records the call and answers with a prepared result."""

    def __init__(self, *quantities: QuantityResult) -> None:
        self.quantities = quantities
        self.calls: list[tuple[AircraftInput, ComputeRequest]] = []

    async def __call__(
        self, aircraft: AircraftInput, request: ComputeRequest, **_limits: int | None
    ) -> ComputeResult:
        self.calls.append((aircraft, request))
        logging.getLogger("aero_kernel.engine").debug(
            "node started", extra={"formula": "stall-speed", "quantity": "stall-speed"}
        )
        return ComputeResult(quantities=self.quantities, provenance=PROVENANCE)


class Facade:
    """Replaces the shared ``CachedKernel``: its ``compute`` is the given stub."""

    def __init__(
        self, stub: Callable[[AircraftInput, ComputeRequest], Awaitable[ComputeResult]]
    ) -> None:
        self.compute = stub


def use_kernel(
    monkeypatch: pytest.MonkeyPatch,
    stub: Callable[[AircraftInput, ComputeRequest], Awaitable[ComputeResult]],
) -> None:
    """Answer the cached path (the default) with ``stub``; the stateless one must not be used."""

    async def not_fresh(aircraft: AircraftInput, request: ComputeRequest) -> ComputeResult:
        raise AssertionError("the stateless compute ran although fresh was not requested")

    monkeypatch.setattr(canon_service, "KERNEL", Facade(stub))
    monkeypatch.setattr(canon_service, "compute", not_fresh)


def request_of(
    *quantities: str,
    fleet: str = "bryan",
    values: dict[str, float] | None = None,
    include_long_runs: bool = False,
    fresh: bool = False,
) -> CanonComputeRequest:
    return CanonComputeRequest(
        aircraft=CanonFleetRef(fleet=fleet),
        quantities=list(quantities),
        values=values or {},
        include_long_runs=include_long_runs,
        fresh=fresh,
    )


@pytest.fixture
def kernel(monkeypatch: pytest.MonkeyPatch) -> StubKernel:
    stub = StubKernel(ok("stall-speed", 7.5))
    use_kernel(monkeypatch, stub)
    return stub


# The first six, the 28 plan models of #1372, the three plan comparison models (gh-1448) and the two
# validation aircraft, by their fleet ids.
FLEET_IDS = {
    "bryan",
    "jaguar",
    "rv-7",
    "chekker",
    "wiesel",
    "belemnitos",
    "a6m2_zero",
    "aeronca_champ",
    "albatros_4",
    "barracuda",
    "bf109_e",
    "d520_dewoitine",
    "dardo",
    "estrela",
    "extra_300_ep",
    "f3a_competicion",
    "force_5",
    "force_four",
    "fw190_a8",
    "gee_bee_r3",
    "kastaway",
    "miles_magister",
    "mini_funtana",
    "p36_hawk",
    "p39",
    "snoopy",
    "sonas_40",
    "spirit_100",
    "sprite",
    "super_trident",
    "ultra_mini_stick",
    "voodoo",
    "windfreak",
    "wristocrat",
    "little_plank_iii",
    "spectre",
    "sting_ray",
    "rcm_flying_wing",
    "me_163b",
    "magnum_60",
    "cloud_niner",
    "avistar_elite",
    "ultra_stick_120",
}


def test_the_fleet_lists_every_reference_aircraft_with_its_values() -> None:
    fleet = {entry.id: entry for entry in canon_service.list_fleet()}
    assert set(fleet) == FLEET_IDS
    assert fleet["bryan"].name == "BRYAN"
    assert fleet["bryan"].mass_kg == pytest.approx(0.151)
    assert fleet["bryan"].flap_deflections == {}
    assert fleet["rv-7"].name == "RV-7"
    assert fleet["rv-7"].flap_deflections == {
        "flap-deflection-takeoff": 15.0,
        "flap-deflection-landing": 30.0,
    }


@pytest.mark.asyncio
async def test_the_kernel_gets_the_fleet_aircraft_with_the_callers_values(
    kernel: StubKernel,
) -> None:
    await canon_service.compute_canon(
        request_of(
            "stall-speed", fleet="rv-7", values={"aircraft-mass": 0.7}, include_long_runs=True
        ),
        NO_DB,
    )
    ((aircraft, request),) = kernel.calls
    assert aircraft.values["aircraft-mass"] == pytest.approx(0.7)
    assert aircraft.values["flap-deflection-landing"] == pytest.approx(30.0)
    assert request.quantities == ("stall-speed",)
    assert request.include_long_runs is True


@pytest.mark.asyncio
async def test_the_response_carries_the_results_and_the_provenance(kernel: StubKernel) -> None:
    response = await canon_service.compute_canon(request_of("stall-speed"), NO_DB)
    assert [q.slug for q in response.quantities] == ["stall-speed"]
    assert response.quantities[0].value == pytest.approx(7.5)
    assert response.provenance.build_digest == "test"
    assert response.input_errors == []


@pytest.mark.asyncio
async def test_the_measured_run_time_of_each_quantity_is_passed_through(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    timing = Timing.of(
        own=TimeBounds(lower=0.5, upper=1.5), before=TimeBounds(lower=2.0, upper=3.0)
    )
    timed = ok("stall-speed", 7.5).model_copy(update={"timing": timing})
    use_kernel(monkeypatch, StubKernel(timed))
    response = await canon_service.compute_canon(request_of("stall-speed"), NO_DB)
    assert response.quantities[0].timing == timing


@pytest.mark.asyncio
async def test_an_unknown_aircraft_is_not_found(kernel: StubKernel) -> None:
    request = request_of("stall-speed", fleet="nonexistent")
    with pytest.raises(NotFoundError):
        await canon_service.compute_canon(request, NO_DB)
    assert kernel.calls == []


@pytest.mark.asyncio
async def test_a_quantity_requested_twice_is_a_validation_error(kernel: StubKernel) -> None:
    request = request_of("stall-speed", "stall-speed")
    with pytest.raises(ValidationError):
        await canon_service.compute_canon(request, NO_DB)


@pytest.mark.asyncio
async def test_input_errors_of_the_kernel_are_passed_through(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    error = KernelError(
        code="not_an_input", category="invalid_input", message="m", hint="h", input_path="values"
    )

    async def refuse(aircraft: AircraftInput, request: ComputeRequest) -> ComputeResult:
        return ComputeResult(input_errors=(error,), provenance=PROVENANCE)

    use_kernel(monkeypatch, refuse)
    response = await canon_service.compute_canon(request_of("stall-speed"), NO_DB)
    assert [e.code for e in response.input_errors] == ["not_an_input"]
    assert response.quantities == []


@pytest.mark.asyncio
async def test_a_skipped_long_run_asks_for_confirmation(monkeypatch: pytest.MonkeyPatch) -> None:
    use_kernel(monkeypatch, StubKernel(skipped_long_run("neutral-point"), ok("a", 1.0)))
    response = await canon_service.compute_canon(request_of("neutral-point", "a"), NO_DB)
    assert response.needs_confirmation == ["neutral-point"]


@pytest.mark.asyncio
async def test_only_long_run_skips_ask_for_confirmation(monkeypatch: pytest.MonkeyPatch) -> None:
    # A dependent skipped for another reason and a not-applicable quantity are not offered.
    dependent = QuantityResult(
        slug="static-margin-measured",
        status=QuantityStatus.SKIPPED,
        reason=Reason(code=ReasonCode.DEPENDS_ON_SKIPPED, message="m"),
    )
    not_applicable = QuantityResult(
        slug="flap-effect",
        status=QuantityStatus.NOT_APPLICABLE,
        reason=Reason(code=ReasonCode.CONDITION_NOT_MET, message="m"),
    )
    use_kernel(
        monkeypatch, StubKernel(skipped_long_run("neutral-point"), dependent, not_applicable)
    )
    response = await canon_service.compute_canon(
        request_of("neutral-point", "static-margin-measured", "flap-effect"), NO_DB
    )
    assert response.needs_confirmation == ["neutral-point"]


@pytest.mark.asyncio
async def test_the_kernel_logs_of_the_request_are_returned(kernel: StubKernel) -> None:
    response = await canon_service.compute_canon(request_of("stall-speed"), NO_DB)
    started = [r for r in response.logs if r.message == "node started"]
    assert len(started) == 1
    assert started[0].level == "DEBUG"
    assert started[0].logger == "aero_kernel.engine"
    assert started[0].formula == "stall-speed"
    assert started[0].quantity == "stall-speed"
    assert started[0].time.endswith("Z")


@pytest.mark.asyncio
async def test_logs_of_other_loggers_are_not_returned(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def noisy(aircraft: AircraftInput, request: ComputeRequest) -> ComputeResult:
        logging.getLogger("app.something").warning("not the kernel")
        logging.getLogger("aero_kernel.engine").warning("the kernel")
        return ComputeResult(quantities=(ok("stall-speed", 1.0),), provenance=PROVENANCE)

    use_kernel(monkeypatch, noisy)
    response = await canon_service.compute_canon(request_of("stall-speed"), NO_DB)
    assert [r.message for r in response.logs] == ["the kernel"]


@pytest.mark.asyncio
async def test_file_paths_are_not_part_of_a_log_message(monkeypatch: pytest.MonkeyPatch) -> None:
    async def leaky(aircraft: AircraftInput, request: ComputeRequest) -> ComputeResult:
        logging.getLogger("aero_kernel.solvers.process").warning(
            "temp directory not removed: %s, speed 7.5 m/s",
            "/private/var/folders/xy/T/avl_abc",
        )
        return ComputeResult(quantities=(ok("stall-speed", 1.0),), provenance=PROVENANCE)

    use_kernel(monkeypatch, leaky)
    (record,) = (await canon_service.compute_canon(request_of("stall-speed"), NO_DB)).logs
    assert "/private" not in record.message
    assert record.message == "temp directory not removed: <path>, speed 7.5 m/s"


@pytest.mark.asyncio
async def test_concurrent_requests_keep_their_own_logs(monkeypatch: pytest.MonkeyPatch) -> None:
    async def answer(aircraft: AircraftInput, request: ComputeRequest) -> ComputeResult:
        slug = request.quantities[0]
        logging.getLogger("aero_kernel.engine").warning("start %s", slug)
        await asyncio.sleep(0.05)
        logging.getLogger("aero_kernel.engine").warning("end %s", slug)
        return ComputeResult(quantities=(ok(slug, 1.0),), provenance=PROVENANCE)

    use_kernel(monkeypatch, answer)
    first, second = await asyncio.gather(
        canon_service.compute_canon(request_of("a"), NO_DB),
        canon_service.compute_canon(request_of("b"), NO_DB),
    )
    assert [r.message for r in first.logs] == ["start a", "end a"]
    assert [r.message for r in second.logs] == ["start b", "end b"]


@pytest.mark.asyncio
async def test_the_kernel_logger_level_is_restored(kernel: StubKernel) -> None:
    kernel_logger = logging.getLogger("aero_kernel")
    before = kernel_logger.level
    kernel_logger.setLevel(logging.WARNING)
    try:
        response = await canon_service.compute_canon(request_of("stall-speed"), NO_DB)
        assert any(r.message == "node started" for r in response.logs)  # DEBUG was captured
        assert kernel_logger.level == logging.WARNING
    finally:
        kernel_logger.setLevel(before)


@pytest.mark.asyncio
async def test_verdicts_cover_the_requested_quantities_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    use_kernel(monkeypatch, StubKernel(ok("horizontal-tail-volume", 0.5)))
    response = await canon_service.compute_canon(request_of("horizontal-tail-volume"), NO_DB)
    assert response.verdicts
    assert {v.quantity for v in response.verdicts} == {"horizontal-tail-volume"}
    assert response.verdicts[0].value == pytest.approx(0.5)
    assert response.verdicts[0].text


@pytest.mark.asyncio
async def test_a_fresh_request_recomputes_with_the_stateless_compute(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stateless, cached = StubKernel(ok("stall-speed", 7.5)), StubKernel(ok("stall-speed", 1.0))
    monkeypatch.setattr(canon_service, "KERNEL", Facade(cached))
    monkeypatch.setattr(canon_service, "compute", stateless)
    response = await canon_service.compute_canon(request_of("stall-speed", fresh=True), NO_DB)
    assert (len(stateless.calls), len(cached.calls)) == (1, 0)
    assert response.quantities[0].value == pytest.approx(7.5)


@pytest.mark.asyncio
async def test_a_request_uses_the_shared_cached_kernel_by_default(kernel: StubKernel) -> None:
    await canon_service.compute_canon(request_of("stall-speed"), NO_DB)
    await canon_service.compute_canon(request_of("stall-speed"), NO_DB)
    assert len(kernel.calls) == 2  # both through the one facade


def test_the_shared_kernel_is_one_cached_kernel_of_the_named_size() -> None:
    assert isinstance(canon_service.KERNEL, CachedKernel)
    assert canon_service.KERNEL_CACHE_ENTRIES == 4096


@pytest.mark.asyncio
async def test_the_shared_kernel_runs_on_one_loop_that_is_not_the_callers() -> None:
    loops: list[asyncio.AbstractEventLoop] = []

    async def where() -> ComputeResult:
        loops.append(asyncio.get_running_loop())
        return ComputeResult(provenance=PROVENANCE)

    await canon_service._KERNEL_LOOP.run(where())
    await canon_service._KERNEL_LOOP.run(where())
    assert loops[0] is loops[1]
    assert loops[0] is not asyncio.get_running_loop()


@pytest.mark.asyncio
async def test_a_failure_on_the_kernel_loop_reaches_the_caller() -> None:
    async def broken() -> ComputeResult:
        raise LookupError("kernel defect")

    running = canon_service._KERNEL_LOOP.run(broken())
    with pytest.raises(LookupError, match="kernel defect"):
        await running


@pytest.mark.asyncio
async def test_a_caller_that_leaves_does_not_break_the_kernel_loop() -> None:

    async def slow() -> ComputeResult:
        await asyncio.sleep(0.05)
        return ComputeResult(provenance=PROVENANCE)

    kernel_loop_errors: list[dict[str, object]] = []
    loop = canon_service._KERNEL_LOOP._running()
    loop.set_exception_handler(lambda _loop, context: kernel_loop_errors.append(context))
    waiting = asyncio.create_task(canon_service._KERNEL_LOOP.run(slow()))
    await asyncio.sleep(0)
    waiting.cancel()
    await asyncio.gather(waiting, return_exceptions=True)
    # settling the left caller's future must not raise inside the kernel loop (InvalidStateError)
    try:
        await asyncio.sleep(0.1)  # the kernel task finishes after its caller left
        assert kernel_loop_errors == []
    finally:
        loop.set_exception_handler(None)
    assert (await canon_service._KERNEL_LOOP.run(slow())).quantities == ()


class ClosingKernel:
    """Stands in for the shared kernel; records the thread its ``aclose`` ran on."""

    def __init__(self) -> None:
        self.closed_on: list[str] = []

    async def aclose(self) -> None:
        import threading

        self.closed_on.append(threading.current_thread().name)


@pytest.mark.asyncio
async def test_closing_the_kernel_runs_its_aclose_on_the_kernel_loop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """gh-1336: the kernel's runtime belongs to the kernel loop, so it is closed there."""
    old = ClosingKernel()
    monkeypatch.setattr(canon_service, "KERNEL", old)

    async def where() -> ComputeResult:
        return ComputeResult(provenance=PROVENANCE)

    await canon_service._KERNEL_LOOP.run(where())  # the loop has started
    await canon_service.close_kernel()
    assert old.closed_on == ["aero-kernel"]
    assert isinstance(canon_service.KERNEL, CachedKernel)  # a fresh one takes its place
    assert canon_service.KERNEL is not old


@pytest.mark.asyncio
async def test_closing_a_kernel_before_the_loop_started_closes_it_directly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    old = ClosingKernel()
    monkeypatch.setattr(canon_service, "KERNEL", old)
    monkeypatch.setattr(canon_service, "_KERNEL_LOOP", canon_service._KernelLoop())
    await canon_service.close_kernel()
    assert len(old.closed_on) == 1
    assert not canon_service._KERNEL_LOOP.started()


def test_the_app_shutdown_closes_the_shared_kernel(monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi.testclient import TestClient

    from app.main import create_app

    closed: list[bool] = []

    async def close() -> None:
        closed.append(True)

    monkeypatch.setattr(canon_service, "close_kernel", close)
    with TestClient(create_app()):
        assert closed == []
    assert closed == [True]


def test_the_shared_kernel_keeps_two_model_functions_per_worker() -> None:
    assert canon_service.KERNEL_MODELS_PER_WORKER == 2


def test_the_app_runs_the_kernel_on_four_workers() -> None:
    """Maintainer 2026-11-01: four workers, so the model functions stay near 2.2 GB."""
    assert canon_service.KERNEL_WORKERS == 4
    kernel = canon_service._new_kernel()  # pyright: ignore[reportPrivateUsage]  # the factory under test
    assert kernel._max_workers == 4  # pyright: ignore[reportPrivateUsage]  # the setting under test
    assert kernel._max_concurrency == 4  # pyright: ignore[reportPrivateUsage]  # the setting under test


def test_a_fresh_compute_runs_on_four_workers(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, object] = {}

    async def fake_compute(aircraft: object, request: object, **limits: object) -> str:
        seen.update(limits)
        return "result"

    monkeypatch.setattr(canon_service, "compute", fake_compute)
    assert canon_service._run_fresh(None, None) == "result"  # type: ignore[arg-type]  # pyright: ignore[reportPrivateUsage, reportArgumentType]  # stubbed compute
    assert seen == {"max_workers": 4, "max_concurrency": 4}
