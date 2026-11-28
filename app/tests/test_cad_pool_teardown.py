"""gh-1475: a CAD worker that is still busy must not outlive the pool's shutdown."""

from __future__ import annotations

import multiprocessing
import os
import signal
import time
from concurrent.futures.process import BrokenProcessPool

import pytest

from app.core import process_pool
from app.services import cad_service

BUSY_S = 30.0  # long against the test, short enough that a leftover worker ends by itself


def _busy(seconds: float) -> float:
    time.sleep(seconds)
    return seconds


def test_shutdown_ends_a_worker_that_is_still_busy():
    """``shutdown(wait=False)`` alone leaves a running worker alive; at interpreter exit
    ``concurrent.futures`` then joins the pool's manager thread, which waits for that worker,
    and the process does not end (the nightly test run, and a server asked to stop)."""
    pool = cad_service._get_executor()
    call = pool.submit(_busy, BUSY_S)
    # Only a call that was handed to a worker is the case in question; one still
    # waiting in the pool is merely cancelled by the shutdown.
    deadline = time.monotonic() + 20.0
    while not call.running() and time.monotonic() < deadline:
        time.sleep(0.05)
    assert call.running(), "the call was not handed to a worker"
    workers = list(pool._processes.values())
    assert workers, "the pool did not start a worker"
    assert all(w.is_alive() for w in workers)

    cad_service.shutdown_executor()

    assert all(process_pool.has_ended(w) for w in workers)
    assert cad_service._executor is None
    with pytest.raises(BrokenProcessPool):
        call.result(timeout=10.0)


class _StubbornWorker:
    """A worker process that ignores ``terminate`` and ends only on ``kill``.

    Like a real process it has a sentinel that becomes ready when it ends: the
    read end of a pipe whose write end is closed at that moment.
    """

    pid = 4711

    def __init__(self, *, ends_on_kill: bool = True) -> None:
        self.sentinel, self._write_end = os.pipe()
        self.ends_on_kill = ends_on_kill
        self.calls: list[str] = []

    def end(self) -> None:
        if self._write_end is not None:
            os.close(self._write_end)
            self._write_end = None

    def terminate(self) -> None:
        self.calls.append("terminate")

    def kill(self) -> None:
        self.calls.append("kill")
        if self.ends_on_kill:
            self.end()

    def join(self, timeout: float | None = None) -> None:
        self.calls.append("join")


@pytest.fixture
def stubborn_worker():
    workers: list[_StubbornWorker] = []

    def make(**kwargs) -> _StubbornWorker:
        workers.append(_StubbornWorker(**kwargs))
        return workers[-1]

    yield make
    for worker in workers:
        worker.end()
        os.close(worker.sentinel)


def test_a_worker_that_ignores_terminate_is_killed(monkeypatch, caplog, stubborn_worker):
    monkeypatch.setattr(process_pool, "WORKER_GRACE_S", 0.0)
    worker = stubborn_worker()
    with caplog.at_level("WARNING", logger=process_pool.logger.name):
        process_pool.end_workers([worker], pool_name="CAD")
    assert worker.calls == ["terminate", "kill", "join"]
    assert process_pool.has_ended(worker)
    assert "did not end on terminate" in caplog.text
    assert "still alive after kill" not in caplog.text


def test_a_worker_that_survives_kill_is_reported(monkeypatch, caplog, stubborn_worker):
    monkeypatch.setattr(process_pool, "WORKER_GRACE_S", 0.0)
    worker = stubborn_worker(ends_on_kill=False)
    with caplog.at_level("WARNING", logger=process_pool.logger.name):
        process_pool.end_workers([worker], pool_name="CAD")
    assert "still alive after kill" in caplog.text


def test_a_worker_that_has_already_ended_is_left_alone(stubborn_worker):
    worker = stubborn_worker()
    worker.end()
    process_pool.end_workers([worker], pool_name="CAD")
    assert worker.calls == ["join"]


def test_a_worker_reaped_by_somebody_else_counts_as_ended(caplog):
    """``is_alive()`` keeps answering ``True`` for a child whose exit status was
    collected elsewhere in the process; the nightly run on Linux reported such a
    worker as "still alive after kill" (gh-1475)."""
    worker = multiprocessing.get_context("spawn").Process(target=_busy, args=(BUSY_S,))
    worker.start()
    worker.kill()
    os.waitpid(worker.pid, 0)
    try:
        assert worker.is_alive(), "the premise: is_alive() does not see the exit"

        with caplog.at_level("WARNING", logger=process_pool.logger.name):
            process_pool.end_workers([worker], pool_name="CAD")

        assert process_pool.has_ended(worker)
        assert caplog.text == ""
    finally:
        # multiprocessing never learns the exit status of a child reaped behind
        # its back: it would keep the process registered and call ``waitpid`` on
        # its pid at every later ``Process.start()`` in this test session.
        worker._popen.returncode = -signal.SIGKILL
        worker.close()
