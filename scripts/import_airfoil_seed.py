"""Seed the ``airfoils`` table from the airfoil directory (gh-1583, slice 1).

Release states of an airfoil row: ``in_work`` (changeable) and ``closed`` (closed for change;
never reopened). Standard airfoils and airfoils read from a plan are closed; an airfoil designed
for one aircraft starts in work and is closed by its author. The seed creates closed rows only.

Usage::

    python -m scripts.import_airfoil_seed [--dry-run] [--airfoils-dir PATH]
                                          [--database-url URL] [--skip-naca]

Per ``*.dat`` file in the directory (not recursive; the name is the file stem):

========================  ==========================================================
no row of that name       insert, closed
row, same content hash    skip
row, different content    conflict: all conflicts are printed, exit 1, nothing written
========================  ==========================================================

``naca3411`` and ``naca4411`` are generated with the kernel's producer of a NACA designation
contour (``aero_kernel.solvers.asb_airplane.designation_contour``) and follow the same rules. If
AeroSandbox is unavailable the command says so and exits 2, unless ``--skip-naca``. All decisions
are made before the first write, and all writes happen in one transaction. At the end the
references without a row are printed per aeroplane. The command is idempotent; ``--dry-run``
prints what would happen and writes nothing.

A row created here has no ``airfoil_geometry`` row and no low-Re polars; the existing
``scripts/backfill_airfoil_low_re.py`` fills both for every airfoil.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

NACA_DESIGNATIONS = ("naca3411", "naca4411")

EXIT_OK = 0
EXIT_CONFLICT = 1
EXIT_NACA_UNAVAILABLE = 2


def _naca_contour(designation: str) -> list[list[float]] | None:
    """The kernel's contour of a NACA designation; imports lazily so that its absence is reportable."""
    from aero_kernel.solvers.asb_airplane import designation_contour

    return designation_contour(designation)


def _candidates(
    airfoils_dir: Path, say: Callable[[str], None]
) -> list[tuple[str, list[list[float]], str]]:
    """(name, coordinates, source) for every readable ``*.dat``; malformed files are reported."""
    from app.services.airfoil_service import _parse_dat_file

    found = []
    for dat in sorted(airfoils_dir.glob("*.dat")):
        try:
            name, coords = _parse_dat_file(dat)
        except ValueError as exc:
            say(f"skipped malformed file {dat.name}: {exc}")
            continue
        found.append((name, coords, dat.name))
    return found


def run(
    session,
    airfoils_dir: Path,
    *,
    dry_run: bool,
    skip_naca: bool,
    say: Callable[[str], None] = print,
    naca_contour: Callable[[str], list[list[float]] | None] = _naca_contour,
) -> int:
    """Decide every row, then write in one transaction; return the exit code."""
    from app.models.aeroplanemodel import AeroplaneModel
    from app.models.airfoil import AirfoilModel
    from app.services.airfoil_service import content_hash, create_airfoil, missing_airfoils

    candidates = _candidates(airfoils_dir, say)

    naca_unavailable = False
    if not skip_naca:
        for designation in NACA_DESIGNATIONS:
            try:
                contour = naca_contour(designation)
            except ImportError as exc:
                say(
                    "AeroSandbox is unavailable on this platform "
                    f"({exc}); cannot generate {', '.join(NACA_DESIGNATIONS)}. "
                    "Re-run with --skip-naca to seed without them."
                )
                naca_unavailable = True
                break
            if contour is None:
                say(f"no contour for designation {designation}; skipped")
                continue
            candidates.append((designation, contour, f"generated:{designation}"))
    if naca_unavailable:
        return EXIT_NACA_UNAVAILABLE

    existing = {row.name.lower(): row.content_hash for row in session.query(AirfoilModel).all()}
    to_insert: list[tuple[str, list[list[float]], str]] = []
    skipped = 0
    conflicts: list[str] = []
    for name, coords, source in candidates:
        digest = content_hash(coords)
        known = existing.get(name.lower())
        if known is None:
            existing[name.lower()] = digest
            to_insert.append((name, coords, source))
        elif known == digest:
            skipped += 1
        else:
            conflicts.append(name)

    if conflicts:
        say(f"{len(conflicts)} airfoil(s) exist with different content; nothing was written:")
        for name in conflicts:
            say(f"  conflict: {name}")
        return EXIT_CONFLICT

    verb = "would insert" if dry_run else "inserting"
    say(f"{verb} {len(to_insert)} closed airfoil(s); {skipped} already present")
    for name, _coords, _source in to_insert:
        say(f"  + {name}")
    if not dry_run:
        for name, coords, source in to_insert:
            create_airfoil(session, name, coords, closed=True, source=source)
        session.commit()

    pending = {name.lower() for name, _c, _s in to_insert} if dry_run else set()
    say("references without an airfoil row:")
    any_missing = False
    for plane in session.query(AeroplaneModel).order_by(AeroplaneModel.id).all():
        missing = [n for n in missing_airfoils(session, plane) if n.lower() not in pending]
        if missing:
            any_missing = True
            say(f"  aeroplane {plane.id} ({plane.name}): {', '.join(missing)}")
    if not any_missing:
        say("  none")
    return EXIT_OK


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--dry-run", action="store_true", help="print the plan, write nothing")
    parser.add_argument("--airfoils-dir", type=Path, default=None)
    parser.add_argument("--database-url", default=None)
    parser.add_argument("--skip-naca", action="store_true", help="do not generate naca3411/4411")
    args = parser.parse_args(argv)

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    import app.models  # noqa: F401  registers every mapper
    from app.core.config import AIRFOILS_DIR
    from app.db.session import SQLALCHEMY_DATABASE_URL

    engine = create_engine(args.database_url or SQLALCHEMY_DATABASE_URL)
    airfoils_dir = args.airfoils_dir or AIRFOILS_DIR
    with sessionmaker(bind=engine)() as session:
        return run(session, airfoils_dir, dry_run=args.dry_run, skip_naca=args.skip_naca)


if __name__ == "__main__":
    sys.exit(main())
