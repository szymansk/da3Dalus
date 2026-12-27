"""Service layer for airfoil profile management."""

from __future__ import annotations

import hashlib
import logging
import os
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import func
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import AIRFOILS_DIR, settings
from app.core.exceptions import (
    ConflictError,
    InternalError,
    NotFoundError,
    ValidationDomainError,
    ValidationError,
)
from app.models.airfoil import AirfoilModel
from app.schemas.airfoil import AirfoilImportResult, AirfoilRead, AirfoilSummary

logger = logging.getLogger(__name__)


def content_hash(coordinates) -> str:
    """The hash of a contour: sha256 hex of ``";".join(f"{x:.6f},{y:.6f}")``.

    Over the stored points in stored order; ``-0.000000`` is written as ``0.000000``. The one
    producer of ``airfoils.content_hash`` (ADR 0022). The migration that backfilled the column
    carries a frozen copy of this rule; a test pins that both agree.
    """

    def fmt(value: float) -> str:
        text = f"{float(value):.6f}"
        return "0.000000" if text == "-0.000000" else text

    joined = ";".join(f"{fmt(p[0])},{fmt(p[1])}" for p in coordinates)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()


def _find_by_name(db: Session, name: str) -> AirfoilModel | None:
    return db.query(AirfoilModel).filter(func.lower(AirfoilModel.name) == name.lower()).first()


def create_airfoil(
    db: Session,
    name: str,
    coordinates: list[list[float]],
    *,
    closed: bool,
    source: str | None = None,
    overwrite: bool = False,
) -> AirfoilModel:
    """Insert an airfoil, idempotently by name (case-insensitive) and content hash.

    A new name inserts a row (``closed`` or in work). The same name with the same hash returns
    the row unchanged. The same name with another hash is refused when the row is closed; when it
    is in work it is refused unless ``overwrite`` replaces the coordinates.

    Raises:
        ConflictError: For a name that exists with other coordinates, as described above.
        ValidationError: If ``coordinates`` has fewer than 3 points.
    """
    if len(coordinates) < 3:
        raise ValidationError(message=f"Airfoil '{name}' needs at least 3 coordinates.")
    new_hash = content_hash(coordinates)
    existing = _find_by_name(db, name)
    if existing is not None:
        if existing.content_hash == new_hash:
            return existing
        if existing.release_state == "closed":
            raise ConflictError(
                message=(
                    f"Airfoil '{existing.name}' is closed for change and has other coordinates. "
                    "Store the changed contour under a new name."
                ),
                details={"name": existing.name},
            )
        if not overwrite:
            raise ConflictError(
                message=(
                    f"Airfoil '{existing.name}' exists in work with other coordinates. "
                    "Pass overwrite to replace it."
                ),
                details={"name": existing.name},
            )
        existing.coordinates = [list(p) for p in coordinates]
        existing.content_hash = new_hash
        if source is not None:
            existing.source_file = source
        db.flush()
        invalidate_dependents(db, existing.name)
        return existing
    now = datetime.now(timezone.utc)
    row = AirfoilModel(
        name=name,
        coordinates=[list(p) for p in coordinates],
        source_file=source,
        content_hash=new_hash,
        release_state="closed" if closed else "in_work",
        closed_at=now if closed else None,
    )
    db.add(row)
    db.flush()
    return row


def close_airfoil(db: Session, name: str) -> AirfoilModel:
    """Close an airfoil for change; idempotent on a closed one. There is no way back.

    Raises:
        NotFoundError: If no airfoil of that name exists.
    """
    row = _find_by_name(db, name)
    if row is None:
        raise NotFoundError(entity="Airfoil", resource_id=name)
    if row.release_state != "closed":
        row.release_state = "closed"
        row.closed_at = datetime.now(timezone.utc)
        db.flush()
    return row


def find_airfoil(db: Session, name: str) -> AirfoilModel | None:
    """The row of an airfoil, looked up case-insensitively; ``None`` if there is none."""
    return _find_by_name(db, name)


def require_airfoil(db: Session, name: str) -> AirfoilModel:
    """The row of an airfoil, looked up case-insensitively.

    Raises:
        NotFoundError: If the airfoil is not in the airfoil table.
    """
    row = _find_by_name(db, name)
    if row is None:
        raise NotFoundError(
            message=f"Airfoil '{name}' is not in the airfoil table.",
            entity="Airfoil",
            resource_id=name,
        )
    return row


def invalidate_dependents(db: Session, name: str) -> list[int]:
    """Drop and flag everything derived from the contour of an airfoil that was just replaced.

    Deletes the stored geometry statistics and low-Re polars of the airfoil (the caller schedules
    their recompute after the commit), and for every aeroplane whose cross-sections use it marks
    the operating points DIRTY, the AVL geometry files dirty and the tessellation cache stale, and
    publishes ``GeometryChanged`` (which schedules the retrim and the assumption recompute). The
    ``.dat`` cache needs no invalidation: its path carries the content hash.

    Returns:
        The ids of the aeroplanes that use the airfoil.
    """
    from sqlalchemy import update

    from app.core.events import GeometryChanged, event_bus
    from app.models.aeroplanemodel import WingModel, WingXSecModel
    from app.models.airfoil_low_re import AirfoilGeometryModel, AirfoilLowRePolarModel
    from app.models.avl_geometry_file import AvlGeometryFileModel
    from app.services import tessellation_cache_service
    from app.services.invalidation_service import mark_ops_dirty

    db.query(AirfoilGeometryModel).filter(AirfoilGeometryModel.airfoil_name == name).delete()
    db.query(AirfoilLowRePolarModel).filter(AirfoilLowRePolarModel.airfoil_name == name).delete()
    aeroplane_ids = sorted(
        {
            aeroplane_id
            for (aeroplane_id,) in db.query(WingModel.aeroplane_id)
            .join(WingXSecModel, WingXSecModel.wing_id == WingModel.id)
            .filter(func.lower(WingXSecModel.airfoil) == name.lower())
            .all()
        }
    )
    for aeroplane_id in aeroplane_ids:
        db.execute(
            update(AvlGeometryFileModel)
            .where(AvlGeometryFileModel.aeroplane_id == aeroplane_id)
            .values(is_dirty=True)
        )
        mark_ops_dirty(db, aeroplane_id)
        tessellation_cache_service.invalidate(db, aeroplane_id)
        event_bus.publish(GeometryChanged(aeroplane_id=aeroplane_id, source_model="AirfoilModel"))
    return aeroplane_ids


def airfoil_reference_name(reference: str) -> str:
    """The bare airfoil name of a stored reference: no folder, no trailing ``.dat``."""
    base = reference.replace("\\", "/").rsplit("/", 1)[-1]
    return base[:-4] if base.lower().endswith(".dat") else base


@contextmanager
def reader_session():
    """A short-lived session for readers that hold no session of their own.

    The same way ``cad_designer``'s airfoil reader opens one: ``SessionLocal`` looked up at call
    time, closed on exit.
    """
    from app.db import session as session_module

    db = session_module.SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def writer_session():
    """A short-lived session for writers that hold no session of their own, committed on success.

    For importers that run below the request layer (the OpenVSP importer, a callback of
    ``cad_designer``'s segment split). Airfoil rows are idempotent and content-keyed, so a row left
    behind by a failed outer operation is harmless (as the file it replaces was).
    """
    from app.db import session as session_module

    db = session_module.SessionLocal()
    try:
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def dat_text(row: AirfoilModel) -> str:
    """The text of a ``.dat`` file for a row: the name, then one ``repr``-exact ``x y`` per point."""
    lines = [row.name] + [f"{x!r} {y!r}" for x, y in row.coordinates]
    return "\n".join(lines) + "\n"


def materialise_dat(db: Session, name: str) -> Path:
    """The path of a ``.dat`` file holding an airfoil of the table (the only writer of the cache).

    ``<AIRFOIL_CACHE_DIR>/<content_hash[:16]>/<name>.dat``: one header line with the name, then one
    ``x y`` line per point, each float written with ``repr`` so it reads back bit-exactly. The hash
    is in the path, so a changed airfoil is a new file and nothing is ever invalidated. Written to
    a temporary file in the same directory and moved with ``os.replace``; an existing file is
    returned as it is.

    Raises:
        NotFoundError: If no airfoil of that name exists.
    """
    row = _find_by_name(db, name)
    if row is None:
        raise NotFoundError(
            message=f"Airfoil '{name}' is not in the airfoil table.",
            entity="Airfoil",
            resource_id=name,
        )
    directory = Path(settings.AIRFOIL_CACHE_DIR) / row.content_hash[:16]
    target = directory / f"{row.name}.dat"
    if target.is_file():
        return target
    directory.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(dir=directory, prefix=".tmp-", suffix=".dat")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(dat_text(row))
        os.replace(temp_name, target)
    except BaseException:
        Path(temp_name).unlink(missing_ok=True)
        raise
    return target


def reference_for_storage(db: Session, reference: str) -> str:
    """The reference a writer stores for an airfoil: its bare name (gh-1583).

    A path form (``./components/airfoils/x.dat``) or a name with ``.dat`` becomes the bare name,
    in the spelling of the table row where one exists. A URL is passed through unchanged.
    """
    if "://" in reference:
        return reference
    name = airfoil_reference_name(reference)
    row = _find_by_name(db, name) if name else None
    return row.name if row is not None else name


def _referenced_names(aeroplane) -> dict[str, str]:
    """The airfoil names an aeroplane's cross-sections reference: lower case -> first spelling.

    Accepts today's path form (``./components/airfoils/x.dat``) and bare names.
    """
    names: dict[str, str] = {}
    for wing in aeroplane.wings:
        for xsec in wing.x_secs:
            name = airfoil_reference_name(xsec.airfoil or "")
            if name:
                names.setdefault(name.lower(), name)
    return names


def missing_airfoils(db: Session, aeroplane) -> list[str]:
    """The names an aeroplane's cross-sections reference that have no airfoil row.

    Sorted, unique (case-insensitive, first spelling kept).
    """
    known = {name.lower() for (name,) in db.query(AirfoilModel.name).all()}
    return sorted(
        name for lower, name in _referenced_names(aeroplane).items() if lower not in known
    )


def airfoils_blocking_a_version(db: Session, aeroplane) -> tuple[list[str], list[str]]:
    """The airfoils of an aeroplane that stop a version from being created.

    Returns:
        ``(in_work, missing)``: the referenced airfoils that are in work, and those that have no
        row. Both sorted. A version may hold only closed airfoils.
    """
    state_by_name = {
        name.lower(): (name, state)
        for name, state in db.query(AirfoilModel.name, AirfoilModel.release_state).all()
    }
    in_work = sorted(
        state_by_name[lower][0]
        for lower in _referenced_names(aeroplane)
        if lower in state_by_name and state_by_name[lower][1] != "closed"
    )
    return in_work, missing_airfoils(db, aeroplane)


def legacy_dat_file(reference: str) -> Path | None:
    """A tracked seed ``.dat`` file for a reference that has no row in the table.

    Stop-gap until the folder is switched off as a source (gh-1583 slice 5). Since slice 3 no
    writer produces files; what remains is a fresh clone, whose tracked files under
    ``components/airfoils`` have no rows until the seed command ran. A file that exists as given,
    else ``AIRFOILS_DIR/<name>.dat``. Never a substitute: ``None`` when neither exists.
    """
    if not reference:
        return None
    given = Path(reference)
    if given.is_file():
        return given.resolve()
    candidate = AIRFOILS_DIR / f"{airfoil_reference_name(reference)}.dat"
    return candidate if candidate.is_file() else None


def stored_airfoil_name(db: Session, reference: str) -> str | None:
    """The name of an airfoil as stored, for a reference in any case; ``None`` if it has none.

    The table row first, else the stop-gap file of :func:`legacy_dat_file`.
    """
    name = airfoil_reference_name(reference)
    row = _find_by_name(db, name) if name else None
    if row is not None:
        return row.name
    legacy = legacy_dat_file(reference)
    return legacy.stem if legacy is not None else None


def require_airfoils(db: Session, aeroplane) -> None:
    """Refuse an aeroplane whose airfoil references resolve neither in the table nor to a file.

    Raises:
        ValidationDomainError: Naming the aircraft and the unresolved airfoils (ADR 0020: nothing
            is substituted).
    """
    unresolved = [n for n in missing_airfoils(db, aeroplane) if legacy_dat_file(n) is None]
    if unresolved:
        raise ValidationDomainError(
            message=(
                f"Aircraft '{aeroplane.name}' cannot be computed: airfoil(s) "
                f"{', '.join(unresolved)} are not in the airfoil table."
            ),
            details={"aeroplane": aeroplane.name, "airfoils": unresolved},
        )


def parse_dat_bytes(content: bytes) -> list[list[float]]:
    """The ``[x, y]`` points of Selig ``.dat`` content: a header line is skipped, bad lines too.

    Raises:
        ValidationError: If fewer than 3 points can be read.
    """
    coords: list[list[float]] = []
    for line in content.decode("utf-8", errors="replace").splitlines():
        parts = line.split()
        if len(parts) < 2:
            continue
        try:
            coords.append([float(parts[0]), float(parts[1])])
        except ValueError:
            continue
    if len(coords) < 3:
        raise ValidationError(
            message="The DAT file holds fewer than 3 readable coordinate lines.",
            details={"coordinate_count": len(coords)},
        )
    return coords


@dataclass(frozen=True)
class AirfoilSaveResult:
    """The outcome of :func:`save_airfoil_dat`."""

    row: AirfoilModel
    existed: bool  # a row of that name existed before
    replaced: bool  # its contour was replaced (overwrite of an airfoil in work)


def save_airfoil_dat(
    db: Session, file_name: str, content: bytes, overwrite: bool, closed: bool = False
) -> AirfoilSaveResult:
    """Store the contour of a Selig ``.dat`` upload as an airfoil row (gh-1583).

    The name is the file name without ``.dat``. A new airfoil is created in work, or closed when
    ``closed`` is set (standard and plan-read contours). The same name with the same contour is a
    no-op; another contour replaces an airfoil in work only with ``overwrite``, and is refused for
    a closed airfoil (see :func:`create_airfoil`).

    Args:
        db: The session; the caller commits.
        file_name: A bare file name ending in ``.dat`` (no path segments).
        content: The file content.
        overwrite: Replace the contour of an airfoil in work.
        closed: Create a new airfoil closed instead of in work.

    Raises:
        ValidationError: If the content is empty or has fewer than 3 readable points.
        ConflictError: If the name exists with another contour that may not be replaced.
    """
    if not content:
        raise ValidationError(message="The DAT file must not be empty.")
    name = airfoil_reference_name(file_name)
    coordinates = parse_dat_bytes(content)
    before = _find_by_name(db, name)
    old_hash = before.content_hash if before is not None else None
    row = create_airfoil(
        db, name, coordinates, closed=closed, source=file_name, overwrite=overwrite
    )
    return AirfoilSaveResult(
        row=row,
        existed=before is not None,
        replaced=before is not None and row.content_hash != old_hash,
    )


def list_airfoils(db: Session) -> list[AirfoilSummary]:
    """List all airfoil names."""
    try:
        airfoils = db.query(AirfoilModel).order_by(AirfoilModel.name).all()
        return [AirfoilSummary.model_validate(a) for a in airfoils]
    except SQLAlchemyError as e:
        logger.error("DB error listing airfoils: %s", e)
        raise InternalError(message=f"Database error: {e}") from e


def get_airfoil(db: Session, name: str) -> AirfoilRead:
    """Get airfoil by name (case-insensitive)."""
    try:
        airfoil = (
            db.query(AirfoilModel).filter(func.lower(AirfoilModel.name) == name.lower()).first()
        )
        if airfoil is None:
            raise NotFoundError(entity="Airfoil", resource_id=name)
        return AirfoilRead.model_validate(airfoil)
    except NotFoundError:
        raise
    except SQLAlchemyError as e:
        logger.error("DB error getting airfoil '%s': %s", name, e)
        raise InternalError(message=f"Database error: {e}") from e


def get_airfoil_coordinates(db: Session, name: str) -> list[tuple[float, float]] | None:
    """Get airfoil coordinates as list of (x, y) tuples.

    Used by the CadQuery airfoil plugin as a DB-backed alternative
    to reading .dat files from the filesystem.
    """
    airfoil = db.query(AirfoilModel).filter(func.lower(AirfoilModel.name) == name.lower()).first()
    if airfoil is None:
        return None
    return [(p[0], p[1]) for p in airfoil.coordinates]


def _parse_dat_file(path: Path) -> tuple[str, list[list[float]]]:
    """Parse a Selig-format .dat file.

    Returns (airfoil_name, [[x, y], ...]).
    Raises ValueError if the file cannot be parsed.
    """
    lines = path.read_text(encoding="utf-8", errors="replace").strip().splitlines()
    if len(lines) < 3:
        raise ValueError(f"Too few lines ({len(lines)})")

    # Use the filename stem as the canonical name (e.g. "rg15" from "rg15.dat").
    # This matches how the CQ plugin looks up airfoils (by file stem, not Selig header).
    airfoil_name = path.stem

    # Parse coordinate lines
    coords = []
    for line in lines[1:]:
        parts = line.split()
        if len(parts) < 2:
            continue
        try:
            x = float(parts[0])
            y = float(parts[1])
            coords.append([x, y])
        except ValueError:
            continue

    if len(coords) < 3:
        raise ValueError(f"Too few valid coordinates ({len(coords)})")

    return airfoil_name, coords


def import_directory(db: Session, directory: str) -> AirfoilImportResult:
    """Recursively scan a directory for .dat files and import new airfoils.

    - Case-insensitive dedup: if an airfoil with the same name (ignoring case)
      already exists, it is skipped.
    - Malformed files are skipped with a warning.
    """
    dir_path = Path(directory).resolve()
    # Security: restrict import to the project's components directory
    project_root = Path(__file__).resolve().parent.parent.parent
    allowed_base = project_root / "components"
    try:
        dir_path.relative_to(allowed_base)
    except ValueError:
        from app.core.exceptions import ValidationError as VE

        raise VE(message=f"Import directory must be within {allowed_base}")
    if not dir_path.is_dir():
        raise NotFoundError(entity="Directory", resource_id=directory)

    # Load existing names for dedup (lowercase)
    try:
        existing_names = {name.lower() for (name,) in db.query(AirfoilModel.name).all()}
    except SQLAlchemyError as e:
        raise InternalError(message=f"Database error: {e}") from e

    result = AirfoilImportResult()

    for dat_file in sorted(dir_path.rglob("*.dat")):
        try:
            airfoil_name, coords = _parse_dat_file(dat_file)
        except Exception as exc:
            logger.warning("Skipping malformed airfoil file %s: %s", dat_file.name, exc)
            result.errors += 1
            result.error_files.append(dat_file.name)
            continue

        if airfoil_name.lower() in existing_names:
            result.skipped += 1
            continue

        try:
            create_airfoil(db, airfoil_name, coords, closed=True, source=dat_file.name)
            existing_names.add(airfoil_name.lower())
            result.imported += 1
            result.imported_names.append(airfoil_name)
        except SQLAlchemyError as exc:
            logger.warning("Failed to import airfoil '%s': %s", airfoil_name, exc)
            db.rollback()  # Required: reset session state so next iteration can proceed
            result.errors += 1
            result.error_files.append(dat_file.name)

    logger.info(
        "Airfoil import: %d imported, %d skipped, %d errors",
        result.imported,
        result.skipped,
        result.errors,
    )
    return result
