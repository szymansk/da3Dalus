"""gh-1552: the background recompute must not hold the SQLite write lock
while a solver runs.

A file-based WAL database with a short busy timeout stands in for the real
one. The "solver" is a fake that blocks on an event; while it is blocked a
second session tries to insert a row, exactly as the next ``put_geometry``
does.
"""

from __future__ import annotations

import asyncio
import threading
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pytest
from sqlalchemy import create_engine, event, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.models.aeroplanemodel import AeroplaneModel
from app.services.assumption_compute_service import recompute_assumptions_in_own_session
from app.tests.conftest import make_aeroplane, make_operating_point

_SVC = "app.services.assumption_compute_service"
_BLOCK_TIMEOUT_S = 20.0


class _Blocker:
    """Fake solver step: signals it was entered, then waits to be released."""

    def __init__(self, result):
        self.entered = threading.Event()
        self.release = threading.Event()
        self._result = result

    def __call__(self, *args, **kwargs):
        self.entered.set()
        self.release.wait(_BLOCK_TIMEOUT_S)
        return self._result


@pytest.fixture
def wal_session_factory(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'lock.db'}",
        connect_args={"check_same_thread": False, "timeout": 0.3},
    )

    @event.listens_for(engine, "connect")
    def _short_busy_timeout(dbapi_connection, _record):
        # Runs after the global listener of app.db.session (30 s) and wins.
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=300")
        cursor.close()

    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)
    yield factory
    engine.dispose()


def _fake_airplane():
    return SimpleNamespace(
        wings=[
            SimpleNamespace(
                name="main_wing",
                area=lambda: 0.30,
                mean_aerodynamic_chord=lambda: 0.20,
                span=lambda: 1.5,
            )
        ],
        main_wing_name="main_wing",
        xyz_ref=[0.08, 0.0, 0.0],
        s_ref=0.30,
        c_ref=0.20,
        b_ref=1.5,
    )


def _sweep_result():
    return (
        1.35,
        np.array([0.2, 0.4, 0.6, 0.8, 1.0, 1.2]),
        np.array([0.021, 0.023, 0.027, 0.034, 0.043, 0.055]),
        np.linspace(9.0, 28.0, 6),
        np.zeros(6),
    )


def _other_writer_insert(factory) -> None:
    """What the next put_geometry does first: take the write lock."""
    with factory() as other:
        other.add(AeroplaneModel(name="next-aircraft"))
        other.commit()


def _run_recompute_blocked_in(factory, target, step_result) -> None:
    with factory() as db:
        aeroplane_id = make_aeroplane(db).id

    blocker = _Blocker(step_result)
    patches = [
        patch(f"{_SVC}._build_asb_airplane", return_value=_fake_airplane()),
        patch(f"{_SVC}._stability_run_at_cruise", return_value=(0.085, 0.20, 0.020, 0.30)),
        patch(f"{_SVC}._coarse_alpha_sweep", return_value=14.0),
        patch(f"{_SVC}._fine_sweep_cl_max", return_value=_sweep_result()),
        patch(f"{_SVC}._extract_cl_alpha_from_linear_sweep", return_value=(5.7, -2.3)),
        patch(f"{_SVC}._load_flight_profile_speeds", return_value=(18.0, 28.0, True)),
        patch(target, blocker),
    ]
    failures: list[BaseException] = []

    def _job():
        try:
            recompute_assumptions_in_own_session(factory, aeroplane_id)
        except BaseException as exc:  # noqa: BLE001 - collected for the test thread
            failures.append(exc)

    for p in patches:
        p.start()
    worker = threading.Thread(target=_job)
    worker.start()
    try:
        assert blocker.entered.wait(_BLOCK_TIMEOUT_S), "the job never reached the solver"
        _other_writer_insert(factory)
    finally:
        blocker.release.set()
        worker.join(_BLOCK_TIMEOUT_S)
        for p in patches:
            p.stop()


def test_writer_gets_the_lock_while_the_stability_solver_runs(wal_session_factory):
    """Fresh aeroplane: the seeded rows must not keep the write lock."""
    _run_recompute_blocked_in(
        wal_session_factory, f"{_SVC}._stability_run_at_cruise", (0.085, 0.20, 0.020, 0.30)
    )


def test_writer_gets_the_lock_while_the_polar_fit_runs(wal_session_factory):
    """The first calculated values are written before the polar fit: not held either."""
    _run_recompute_blocked_in(
        wal_session_factory,
        f"{_SVC}._fit_parabolic_polar_with_refinement",
        (0.02, 0.8, 0.99, None, False),
    )


def test_writer_gets_the_lock_while_the_forward_cg_solver_runs(wal_session_factory):
    """The forward-CG limit runs AeroBuildup after the polar fits."""
    forward_cg = SimpleNamespace(cg_fwd_m=None, warnings=[], model_dump=lambda: {"cg_fwd_m": None})
    _run_recompute_blocked_in(
        wal_session_factory,
        "app.services.elevator_authority_service.compute_forward_cg_limit",
        forward_cg,
    )


def test_the_lock_is_really_held_by_an_open_write(wal_session_factory):
    """Guards the test set-up: a held write lock does fail the second writer."""
    with wal_session_factory() as holder:
        holder.execute(text("INSERT INTO aeroplanes (name, uuid) VALUES ('h', 'u-h')"))
        with pytest.raises(OperationalError):
            _other_writer_insert(wal_session_factory)
        holder.rollback()


class _AbortRetrim(BaseException):
    """Not an Exception: escapes the per-OP handlers like a cancellation does."""


def _retrim_patches(factory, trim):
    from app.services import retrim_service

    return [
        patch.object(retrim_service, "SessionLocal", factory),
        patch.object(retrim_service, "_find_pitch_control_name", return_value="elevator"),
        patch.object(retrim_service, "operating_point_model_to_schema", return_value=None),
        patch.object(retrim_service, "AeroBuildupTrimRequest", lambda **kw: SimpleNamespace()),
        patch.object(retrim_service, "trim_with_aerobuildup", trim),
    ]


def _op_statuses(factory) -> list[str]:
    with factory() as db:
        return [row[0] for row in db.execute(text("SELECT status FROM operating_points"))]


def _make_dirty_ops(factory, count: int = 2) -> int:
    with factory() as db:
        aeroplane_id = make_aeroplane(db).id
        for n in range(count):
            make_operating_point(db, aircraft_id=aeroplane_id, name=f"op{n}", status="DIRTY")
    return aeroplane_id


def test_writer_gets_the_lock_while_the_retrim_solver_runs(wal_session_factory):
    """gh-1552: the retrim marks an OP COMPUTING, then trims; it must not hold the lock."""
    from app.services import retrim_service

    aeroplane_id = _make_dirty_ops(wal_session_factory, count=1)
    blocker = _Blocker(SimpleNamespace(converged=False, trimmed_deflection=0.0))

    async def _blocked_trim(*args, **kwargs):
        return await asyncio.to_thread(blocker, *args, **kwargs)

    patches = _retrim_patches(wal_session_factory, _blocked_trim)
    for p in patches:
        p.start()
    worker = threading.Thread(
        target=lambda: asyncio.run(retrim_service.retrim_dirty_ops(aeroplane_id))
    )
    worker.start()
    try:
        assert blocker.entered.wait(_BLOCK_TIMEOUT_S), "the retrim never reached the solver"
        _other_writer_insert(wal_session_factory)
    finally:
        blocker.release.set()
        worker.join(_BLOCK_TIMEOUT_S)
        for p in patches:
            p.stop()


def test_unexpected_exception_leaves_no_op_computing(wal_session_factory):
    from app.services import retrim_service

    aeroplane_id = _make_dirty_ops(wal_session_factory)

    async def _failing_trim(*args, **kwargs):
        # The lock is free while the solver runs, and the OP is marked COMPUTING.
        _other_writer_insert(wal_session_factory)
        assert "COMPUTING" in _op_statuses(wal_session_factory)
        raise _AbortRetrim()

    patches = _retrim_patches(wal_session_factory, _failing_trim)
    for p in patches:
        p.start()
    try:
        with pytest.raises(_AbortRetrim):
            asyncio.run(retrim_service.retrim_dirty_ops(aeroplane_id))
    finally:
        for p in patches:
            p.stop()
    assert _op_statuses(wal_session_factory) == ["DIRTY", "DIRTY"]


def test_cancelled_retrim_leaves_no_op_computing(wal_session_factory):
    from app.services import retrim_service

    aeroplane_id = _make_dirty_ops(wal_session_factory)
    entered = threading.Event()

    async def _hanging_trim(*args, **kwargs):
        entered.set()
        await asyncio.sleep(_BLOCK_TIMEOUT_S)

    async def _scenario():
        task = asyncio.create_task(retrim_service.retrim_dirty_ops(aeroplane_id))
        while not entered.is_set():
            await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    patches = _retrim_patches(wal_session_factory, _hanging_trim)
    for p in patches:
        p.start()
    try:
        asyncio.run(_scenario())
    finally:
        for p in patches:
            p.stop()
    assert _op_statuses(wal_session_factory) == ["DIRTY", "DIRTY"]


def _recompute_with_failing_step(factory, target, *, context):
    with factory() as db:
        aeroplane = make_aeroplane(db)
        aeroplane.assumption_computation_context = context
        db.commit()
        aeroplane_id = aeroplane.id
    patches = [
        patch(f"{_SVC}._build_asb_airplane", return_value=_fake_airplane()),
        patch(f"{_SVC}._stability_run_at_cruise", return_value=(0.085, 0.20, 0.020, 0.30)),
        patch(f"{_SVC}._coarse_alpha_sweep", return_value=14.0),
        patch(f"{_SVC}._fine_sweep_cl_max", return_value=_sweep_result()),
        patch(f"{_SVC}._load_flight_profile_speeds", return_value=(18.0, 28.0, True)),
        patch(target, side_effect=RuntimeError("solver exploded")),
    ]
    for p in patches:
        p.start()
    try:
        with pytest.raises(RuntimeError):
            recompute_assumptions_in_own_session(factory, aeroplane_id)
    finally:
        for p in patches:
            p.stop()
    with factory() as db:
        return db.get(AeroplaneModel, aeroplane_id).assumption_computation_context


def test_failure_after_results_were_committed_is_marked_in_the_context(wal_session_factory):
    context = _recompute_with_failing_step(
        wal_session_factory,
        f"{_SVC}._fit_parabolic_polar_with_refinement",
        context={"v_cruise_mps": 17.0},
    )
    assert context["v_cruise_mps"] == pytest.approx(17.0)
    assert "solver exploded" in context["recompute_incomplete"]["error"]


def test_failure_before_any_result_is_committed_is_not_marked(wal_session_factory):
    context = _recompute_with_failing_step(
        wal_session_factory,
        f"{_SVC}._load_or_create_config",
        context={"v_cruise_mps": 17.0},
    )
    assert context == {"v_cruise_mps": 17.0}
