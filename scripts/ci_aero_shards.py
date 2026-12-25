#!/usr/bin/env python3
"""Print the kernel test files of one nightly shard, packed by measured duration.

Usage: ci_aero_shards.py INDEX [--count 8]

The nightly job runs the files of `aero_kernel/tests/test_*.py` in COUNT shards. Every file goes to
exactly one shard: longest file first into the currently lightest shard (greedy, ties broken by the
lower shard index and the file name, so the result is deterministic). The weights are in
`aero_kernel/tests/ci_shard_durations.json` (seconds, measured on a nightly run). A file that is not
in the table gets the table's `default_seconds` and is named on stderr.

Refresh the table when a shard drifts: take the log of a nightly run, derive the wall time of each
test file from the timestamps of the `pytest -v` lines of its shard, and write the numbers into the
JSON together with the run id and date. `scripts/tests/test_ci_aero_shards.py` fails when the table
names a file that no longer exists.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import sys

REPO = pathlib.Path(__file__).resolve().parents[1]
TESTS = REPO / "aero_kernel" / "tests"
TABLE = TESTS / "ci_shard_durations.json"


def load_table(path: pathlib.Path = TABLE) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def list_files(tests: pathlib.Path = TESTS) -> list[str]:
    return sorted(p.name for p in tests.glob("test_*.py"))


def pack(
    names: list[str], table: dict, count: int
) -> tuple[list[list[str]], list[float], list[str]]:
    """Return (files per shard, seconds per shard, files missing from the table)."""
    weights = table["files"]
    default = float(table["default_seconds"])
    missing = sorted(n for n in names if n not in weights)
    ordered = sorted(names, key=lambda n: (-float(weights.get(n, default)), n))
    shards: list[list[str]] = [[] for _ in range(count)]
    loads = [0.0] * count
    for name in ordered:
        lightest = min(range(count), key=lambda i: (loads[i], i))
        shards[lightest].append(name)
        loads[lightest] += float(weights.get(name, default))
    return [sorted(s) for s in shards], loads, missing


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("index", type=int)
    parser.add_argument("--count", type=int, default=8)
    args = parser.parse_args(argv)
    if not 0 <= args.index < args.count:
        parser.error(f"index must be in 0..{args.count - 1}")
    shards, _, missing = pack(list_files(), load_table(), args.count)
    for name in missing:
        print(
            f"ci_aero_shards: {name} is not in ci_shard_durations.json, weighted with the default",
            file=sys.stderr,
        )
    print(" ".join(f"aero_kernel/tests/{n}" for n in shards[args.index]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
