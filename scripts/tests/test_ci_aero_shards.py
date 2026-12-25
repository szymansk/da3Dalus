"""Tests of scripts/ci_aero_shards.py: the nightly's duration-packed shards of the kernel tests."""

from __future__ import annotations

import pathlib
import sys

SCRIPTS = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

import ci_aero_shards  # noqa: E402

COUNT = 8
# Predicted longest shard for the committed table: 105 min (test_plan_batch_fleet.py alone). Before
# the packing the slowest shard took 246 min. The bound has headroom for the table's rounding.
LONGEST_SHARD_SECONDS = 6500


def _pack(names=None, table=None):
    return ci_aero_shards.pack(
        names if names is not None else ci_aero_shards.list_files(),
        table if table is not None else ci_aero_shards.load_table(),
        COUNT,
    )


def test_every_file_is_in_exactly_one_shard_and_the_union_is_the_file_list():
    names = ci_aero_shards.list_files()
    shards, _, _ = _pack()
    flat = [n for shard in shards for n in shard]
    assert sorted(flat) == names
    assert len(flat) == len(set(flat))


def test_the_assignment_is_deterministic():
    assert _pack() == _pack()
    assert _pack(list(reversed(ci_aero_shards.list_files()))) == _pack()


def test_a_file_missing_from_the_table_is_assigned_and_reported():
    table = {"default_seconds": 60, "files": {"test_a.py": 100, "test_b.py": 50}}
    shards, loads, missing = ci_aero_shards.pack(
        ["test_a.py", "test_b.py", "test_new.py"], table, 2
    )
    assert missing == ["test_new.py"]
    assert sorted(n for s in shards for n in s) == ["test_a.py", "test_b.py", "test_new.py"]
    assert max(loads) == 110


def test_the_committed_table_keeps_the_longest_shard_short():
    _, loads, _ = _pack()
    assert max(loads) < LONGEST_SHARD_SECONDS


def test_the_table_names_only_files_that_exist():
    stale = sorted(set(ci_aero_shards.load_table()["files"]) - set(ci_aero_shards.list_files()))
    assert not stale, (
        f"aero_kernel/tests/ci_shard_durations.json names files that no longer exist: {stale}. "
        "Remove them or refresh the table (see scripts/ci_aero_shards.py)."
    )


def test_the_script_prints_the_files_of_the_requested_shard(capsys):
    assert ci_aero_shards.main(["0", "--count", str(COUNT)]) == 0
    printed = capsys.readouterr().out.split()
    shards, _, _ = _pack()
    assert printed == [f"aero_kernel/tests/{n}" for n in shards[0]]


def test_the_missing_files_are_reported_in_one_order_whatever_the_input_order():
    table = {"default_seconds": 60, "files": {"test_a.py": 100}}
    names = ["test_a.py", "test_new_one.py", "test_new_two.py"]
    forward = ci_aero_shards.pack(names, table, 2)
    backward = ci_aero_shards.pack(list(reversed(names)), table, 2)
    assert forward == backward
    assert forward[2] == ["test_new_one.py", "test_new_two.py"]
