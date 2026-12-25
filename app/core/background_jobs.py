"""In-memory background job tracker with asyncio debounce for auto-retrim."""

from __future__ import annotations

import asyncio
import logging
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Awaitable, Callable, Coroutine

logger = logging.getLogger(__name__)


class JobStatus(str, Enum):
    DEBOUNCING = "DEBOUNCING"
    COMPUTING = "COMPUTING"
    DONE = "DONE"
    FAILED = "FAILED"


@dataclass
class RetrimJob:
    aeroplane_id: int
    status: JobStatus = JobStatus.DEBOUNCING
    dirty_op_ids: list[int] = field(default_factory=list)
    completed_op_ids: list[int] = field(default_factory=list)
    failed_op_ids: list[int] = field(default_factory=list)
    started_at: datetime | None = None
    finished_at: datetime | None = None
    error: str | None = None


@dataclass
class RecomputeAssumptionsJob:
    aeroplane_id: int
    status: JobStatus = JobStatus.DEBOUNCING
    started_at: datetime | None = None
    finished_at: datetime | None = None
    error: str | None = None


class JobTracker:
    def __init__(self, debounce_seconds: float = 2.0) -> None:
        self.debounce_seconds = debounce_seconds
        self._jobs: dict[int, RetrimJob] = {}
        self._debounce_tasks: dict[int, asyncio.Task] = {}
        self._trim_function: Callable[[int], Awaitable[None]] | None = None
        self._recompute_jobs: dict[int, RecomputeAssumptionsJob] = {}
        self._recompute_debounce_tasks: dict[int, asyncio.Task] = {}
        self._recompute_function: Callable[[int], Awaitable[None]] | None = None
        # One recompute per aeroplane at a time (gh-1552). The recompute no
        # longer holds SQLite's write lock while it computes, so the lock
        # stops ordering two overlapping runs; a newer run waits for the
        # running one instead, which keeps the newest inputs written last.
        self._recompute_run_locks: dict[int, asyncio.Lock] = {}
        # Reference to the FastAPI event loop, captured at startup. Lets
        # us schedule from worker threads (asyncio.to_thread inside the
        # recompute pipeline) instead of silently failing with
        # "no running event loop".
        self._main_loop: asyncio.AbstractEventLoop | None = None

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        """Capture the application's main event loop. Call from lifespan."""
        self._main_loop = loop

    def _create_task_safe(self, coro: Coroutine[None, None, None]) -> asyncio.Task | None:
        """Create a task on the main loop regardless of caller thread.

        Returns None when no loop is bound and we're not running inside
        one — in that case the schedule is silently dropped (matching
        previous behaviour for non-server contexts like unit tests).
        """
        try:
            running = asyncio.get_running_loop()
            return running.create_task(coro)
        except RuntimeError:
            pass
        if self._main_loop is None:
            logger.debug("No bound event loop — skipping schedule")
            return None
        # asyncio.run_coroutine_threadsafe returns a concurrent.futures.Future.
        # We don't track it here because cancellation of cross-thread
        # tasks is awkward; the debounce-cancel path uses asyncio.Task,
        # so we only accept proper Task creation for tracking.
        # Workaround: schedule via call_soon_threadsafe so the actual
        # create_task happens on the main thread, returning a real Task
        # via a small wrapper.
        result: dict[str, asyncio.Task | None] = {"task": None}
        ready = threading.Event()

        def _make_task() -> None:
            try:
                result["task"] = self._main_loop.create_task(coro)  # type: ignore[union-attr]
            finally:
                ready.set()

        self._main_loop.call_soon_threadsafe(_make_task)
        ready.wait(timeout=2.0)
        return result["task"]

    def set_trim_function(self, fn: Callable[[int], Awaitable[None]]) -> None:
        self._trim_function = fn

    def schedule_retrim(self, aeroplane_id: int) -> None:
        existing_job = self._jobs.get(aeroplane_id)
        if existing_job and existing_job.status == JobStatus.COMPUTING:
            logger.debug(
                "Retrim already computing for aeroplane %d — will re-check after completion",
                aeroplane_id,
            )
            return

        existing_task = self._debounce_tasks.get(aeroplane_id)

        # Try to create the new task FIRST. Only cancel the existing
        # task and overwrite the job if creation succeeded — otherwise
        # we'd leave the job in DEBOUNCING with no task to fire it.
        new_task = self._create_task_safe(self._debounced_retrim(aeroplane_id))
        if new_task is None:
            logger.debug(
                "Cannot schedule retrim for aeroplane %d — no event loop available",
                aeroplane_id,
            )
            return

        if existing_task and not existing_task.done():
            existing_task.cancel()
        self._jobs[aeroplane_id] = RetrimJob(aeroplane_id=aeroplane_id)
        self._debounce_tasks[aeroplane_id] = new_task

    async def _debounced_retrim(self, aeroplane_id: int) -> None:
        # If the task is cancelled (replaced by a newer schedule),
        # CancelledError propagates from asyncio.sleep and the
        # coroutine ends. No catch needed — propagation is the
        # correct cooperative-cancellation pattern.
        await asyncio.sleep(self.debounce_seconds)

        if self._trim_function is None:
            logger.warning("No trim function registered — cannot retrim aeroplane %d", aeroplane_id)
            return

        job = self._jobs.get(aeroplane_id)
        if job is None:
            return

        job.status = JobStatus.COMPUTING
        job.started_at = datetime.now(timezone.utc)

        try:
            await self._trim_function(aeroplane_id)
            job.status = JobStatus.DONE
        except Exception as exc:
            logger.exception("Retrim failed for aeroplane %d", aeroplane_id)
            job.status = JobStatus.FAILED
            job.error = str(exc)
        finally:
            job.finished_at = datetime.now(timezone.utc)
            self._debounce_tasks.pop(aeroplane_id, None)

    def set_recompute_function(self, fn: Callable[[int], Awaitable[None]]) -> None:
        self._recompute_function = fn

    def schedule_recompute_assumptions(self, aeroplane_id: int) -> None:
        existing_task = self._recompute_debounce_tasks.get(aeroplane_id)

        # Same atomic-create pattern as schedule_retrim: build the task
        # before clobbering existing state. Otherwise a worker-thread
        # caller (no event loop) would cancel the in-flight debounce
        # and leave the job stuck in DEBOUNCING forever.
        new_task = self._create_task_safe(self._debounced_recompute(aeroplane_id))
        if new_task is None:
            logger.debug(
                "Cannot schedule recompute for aeroplane %d — no event loop available",
                aeroplane_id,
            )
            return

        # A run that is already computing is never cancelled (gh-1552):
        # cancelling would only abandon the await while its worker thread
        # keeps running. The new task waits for it in _debounced_recompute.
        existing_job = self._recompute_jobs.get(aeroplane_id)
        still_debouncing = existing_job is None or existing_job.status != JobStatus.COMPUTING
        if existing_task and not existing_task.done() and still_debouncing:
            existing_task.cancel()
        self._recompute_jobs[aeroplane_id] = RecomputeAssumptionsJob(aeroplane_id=aeroplane_id)
        self._recompute_debounce_tasks[aeroplane_id] = new_task

    async def _debounced_recompute(self, aeroplane_id: int) -> None:
        # See _debounced_retrim for the cancellation-propagation rationale.
        await asyncio.sleep(self.debounce_seconds)

        if self._recompute_function is None:
            logger.warning(
                "No recompute function registered — cannot recompute for aeroplane %d",
                aeroplane_id,
            )
            return

        run_lock = self._recompute_run_locks.setdefault(aeroplane_id, asyncio.Lock())
        async with run_lock:
            job = self._recompute_jobs.get(aeroplane_id)
            if job is None:
                return

            job.status = JobStatus.COMPUTING
            job.started_at = datetime.now(timezone.utc)

            try:
                await self._recompute_function(aeroplane_id)
                job.status = JobStatus.DONE
            except Exception as exc:
                logger.exception("Recompute assumptions failed for aeroplane %d", aeroplane_id)
                job.status = JobStatus.FAILED
                job.error = str(exc)
            finally:
                job.finished_at = datetime.now(timezone.utc)
                # Only drop our own entry: a newer task may be waiting.
                if self._recompute_debounce_tasks.get(aeroplane_id) is asyncio.current_task():
                    self._recompute_debounce_tasks.pop(aeroplane_id, None)

    def get_job(self, aeroplane_id: int) -> RetrimJob | None:
        return self._jobs.get(aeroplane_id)

    def is_active(self, aeroplane_id: int) -> bool:
        job = self._jobs.get(aeroplane_id)
        if job is None:
            return False
        return job.status in (JobStatus.DEBOUNCING, JobStatus.COMPUTING)

    def is_debouncing(self, aeroplane_id: int) -> bool:
        job = self._jobs.get(aeroplane_id)
        if job is None:
            return False
        return job.status == JobStatus.DEBOUNCING

    def get_recompute_job(self, aeroplane_id: int) -> RecomputeAssumptionsJob | None:
        return self._recompute_jobs.get(aeroplane_id)

    def is_recompute_active(self, aeroplane_id: int) -> bool:
        """True while a recompute is debouncing or running."""
        job = self._recompute_jobs.get(aeroplane_id)
        if job is None:
            return False
        return job.status in (JobStatus.DEBOUNCING, JobStatus.COMPUTING)

    async def shutdown(self) -> None:
        for task in self._debounce_tasks.values():
            if not task.done():
                task.cancel()
        if self._debounce_tasks:
            await asyncio.gather(*self._debounce_tasks.values(), return_exceptions=True)
        self._debounce_tasks.clear()
        for job in self._jobs.values():
            if job.status == JobStatus.COMPUTING:
                job.status = JobStatus.FAILED
                job.error = "Server shutdown"

        for task in self._recompute_debounce_tasks.values():
            if not task.done():
                task.cancel()
        if self._recompute_debounce_tasks:
            await asyncio.gather(*self._recompute_debounce_tasks.values(), return_exceptions=True)
        self._recompute_debounce_tasks.clear()
        for job in self._recompute_jobs.values():
            if job.status == JobStatus.COMPUTING:
                job.status = JobStatus.FAILED
                job.error = "Server shutdown"

    def schedule_airfoil_low_re_compute(self, airfoil_names: list[str]) -> None:
        """Schedule low-Re recompute for a list of newly imported airfoil names.

        Only the supplied names are scheduled. Callers are responsible for
        passing only *newly imported* names (not the entire library).
        If the list is empty, nothing is scheduled.
        """
        if not airfoil_names:
            logger.debug("schedule_airfoil_low_re_compute: empty list, nothing to do")
            return

        logger.info(
            "Scheduling low-Re recompute for %d new airfoil(s): %s",
            len(airfoil_names),
            airfoil_names,
        )
        new_task = self._create_task_safe(self._run_airfoil_low_re_compute(airfoil_names))
        if new_task is None:
            logger.debug("Cannot schedule airfoil low-Re compute — no event loop available")

    async def _run_airfoil_low_re_compute(self, airfoil_names: list[str]) -> None:
        """Execute the low-Re compute for the given airfoil names.

        Defers the CPU-bound NeuralFoil work to a worker thread via
        ``asyncio.to_thread`` so the event loop stays responsive.

        The actual DB work is handled by ``run_backfill`` from the backfill
        script, scoped to only the supplied names (not the full library).

        Any exception is logged but not re-raised — a failed background
        recompute is non-fatal; the airfoil is still usable, just without
        pre-computed low-Re polars.
        """
        await asyncio.sleep(0)  # yield to event loop (debounce-compatible)
        logger.info(
            "airfoil_low_re_compute: starting for %d airfoil(s): %s",
            len(airfoil_names),
            airfoil_names,
        )
        try:
            await asyncio.to_thread(self._run_backfill_for_names, airfoil_names)
        except Exception:
            logger.exception(
                "airfoil_low_re_compute: background compute failed for %s",
                airfoil_names,
            )
        else:
            logger.info(
                "airfoil_low_re_compute: completed for %d airfoil(s)",
                len(airfoil_names),
            )

    @staticmethod
    def _run_backfill_for_names(airfoil_names: list[str]) -> None:
        """Run the backfill scoped to the specified airfoil names.

        Executed inside a worker thread by ``_run_airfoil_low_re_compute``.
        Imports are deferred to this method so the module-level singleton
        (``job_tracker``) does not drag in DB / settings at import time.
        """
        from app.db.session import SessionLocal  # noqa: PLC0415

        with SessionLocal() as session:
            _backfill_names(session, airfoil_names)


def _backfill_names(session, airfoil_names: list[str]) -> None:
    """Run the low-Re compute for specific airfoil names in the DB.

    Factored out of ``JobTracker._run_backfill_for_names`` to make it
    testable without an async context.
    """
    import numpy as np  # noqa: PLC0415

    from app.models.airfoil import AirfoilModel  # noqa: PLC0415
    from app.models.airfoil_low_re import AirfoilGeometryModel, AirfoilLowRePolarModel  # noqa: PLC0415
    from app.services.airfoil_low_re_service import (  # noqa: PLC0415
        classify_family,
        compute_airfoil_low_re,
    )
    from app.settings import get_settings  # noqa: PLC0415

    settings = get_settings()
    re_grid = settings.low_re_grid
    model_size = settings.low_re_neuralfoil_model_size
    n_crit = settings.low_re_n_crit
    confidence_gate = settings.low_re_confidence_gate

    airfoils = session.query(AirfoilModel).filter(AirfoilModel.name.in_(airfoil_names)).all()
    for af in airfoils:
        name = af.name
        coords = af.coordinates
        if not coords or len(coords) < 10:
            logger.warning(
                "_backfill_names: skipping '%s' — too few coordinates (%d < 10)",
                name,
                len(coords) if coords else 0,
            )
            continue

        coords_arr = np.asarray(coords, dtype=float)

        # Geometry classification
        try:
            family = classify_family(coords_arr)
            from scripts.backfill_airfoil_low_re import _compute_geometry_stats  # noqa: PLC0415
            from datetime import datetime, timezone  # noqa: PLC0415

            max_thickness_pct, max_camber_pct, camber_at_te = _compute_geometry_stats(coords_arr)
            geo = (
                session.query(AirfoilGeometryModel)
                .filter(AirfoilGeometryModel.airfoil_name == name)
                .first()
            )
            if geo is None:
                geo = AirfoilGeometryModel(airfoil_name=name)
                session.add(geo)
            geo.max_thickness_pct = max_thickness_pct
            geo.max_camber_pct = max_camber_pct
            geo.camber_at_te = camber_at_te
            geo.family = family
            geo.computed_at = datetime.now(timezone.utc)
        except Exception:
            logger.exception("_backfill_names: geometry failed for '%s'", name)

        # Polar compute
        try:
            polar_results = compute_airfoil_low_re(
                name,
                coords_arr,
                re_grid,
                model_size=model_size,
                n_crit=n_crit,
                confidence_gate=confidence_gate,
            )
        except Exception:
            logger.exception("_backfill_names: compute failed for '%s'", name)
            polar_results = []

        for row in polar_results:
            re_val = float(row["reynolds"])
            polar_row = (
                session.query(AirfoilLowRePolarModel)
                .filter(
                    AirfoilLowRePolarModel.airfoil_name == name,
                    AirfoilLowRePolarModel.reynolds == re_val,
                )
                .first()
            )
            if polar_row is None:
                polar_row = AirfoilLowRePolarModel(airfoil_name=name, reynolds=re_val)
                session.add(polar_row)
            for field_name, value in row.items():
                if field_name != "reynolds" and hasattr(polar_row, field_name):
                    setattr(polar_row, field_name, value)

        logger.info("_backfill_names: '%s' done (%d polar points)", name, len(polar_results))

    session.commit()


# Module-level singleton
job_tracker = JobTracker()


def schedule_airfoil_low_re(airfoil_names: list[str]) -> None:
    """Module-level convenience: schedule low-Re recompute for newly imported airfoils.

    Delegates to job_tracker.schedule_airfoil_low_re_compute.
    Pass only *newly imported* names — not the full library.
    """
    if not airfoil_names:
        return
    job_tracker.schedule_airfoil_low_re_compute(airfoil_names)
