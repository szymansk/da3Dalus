"""Background auto-retrim — query dirty OPs, trim each, recompute stability."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from pydantic import ValidationError as PydanticValidationError
from sqlalchemy import update

from app.core.exceptions import ValidationDomainError
from app.db.session import SessionLocal
from app.models.aeroplanemodel import (
    AeroplaneModel,
    WingModel,
    WingXSecDetailModel,
    WingXSecModel,
    WingXSecTrailingEdgeDeviceModel,
)
from app.models.analysismodels import OperatingPointModel
from app.schemas.aeroanalysisschema import AeroBuildupTrimRequest
from app.schemas.AeroplaneRequest import AnalysisToolUrlType
from app.services.aerobuildup_trim_service import trim_with_aerobuildup
from app.services.operating_point_resolver import operating_point_model_to_schema
from app.services.stability_service import get_stability_summary

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

_PITCH_ROLES = {"elevator", "stabilator", "elevon", "ruddervator"}


def _find_pitch_control_name(db: Session, aeroplane_id: int) -> str | None:
    """Find the name of the first pitch control surface on the aeroplane."""
    row = (
        db.query(WingXSecTrailingEdgeDeviceModel.name)
        .join(
            WingXSecDetailModel,
            WingXSecTrailingEdgeDeviceModel.wing_xsec_detail_id == WingXSecDetailModel.id,
        )
        .join(WingXSecModel, WingXSecDetailModel.wing_xsec_id == WingXSecModel.id)
        .join(WingModel, WingXSecModel.wing_id == WingModel.id)
        .filter(
            WingModel.aeroplane_id == aeroplane_id,
            WingXSecTrailingEdgeDeviceModel.role.in_(_PITCH_ROLES),
        )
        .first()
    )
    return row[0] if row else None


def _reset_in_flight_ops(op_ids: set[int]) -> None:
    """Put OPs this job marked COMPUTING back to DIRTY, in a transaction of its own.

    Reached when the job ends on anything but a normal per-OP result
    (unexpected exception, cancellation). An OP left COMPUTING would never
    be retrimmed again: ``mark_ops_dirty`` and the retrim query skip it.
    """
    reset_db = SessionLocal()
    try:
        reset_db.execute(
            update(OperatingPointModel)
            .where(OperatingPointModel.id.in_(op_ids), OperatingPointModel.status == "COMPUTING")
            .values(status="DIRTY")
        )
        reset_db.commit()
    except Exception:
        reset_db.rollback()
        logger.exception("Retrim: could not reset OPs %s from COMPUTING to DIRTY", sorted(op_ids))
    finally:
        reset_db.close()


async def retrim_dirty_ops(aeroplane_id: int) -> None:
    """Re-trim all DIRTY operating points for an aeroplane.

    Called by the background job tracker after debounce. Uses AeroBuildup
    solver. After all OPs are processed, recomputes stability.
    """
    db = SessionLocal()
    in_flight_op_ids: set[int] = set()
    try:
        aeroplane = db.query(AeroplaneModel).filter_by(id=aeroplane_id).first()
        if aeroplane is None:
            logger.error("Retrim: aeroplane %d not found", aeroplane_id)
            return

        pitch_control = _find_pitch_control_name(db, aeroplane_id)
        if pitch_control is None:
            logger.warning(
                "Retrim: no pitch control surface on aeroplane %d — "
                "OPs remain DIRTY until an elevator/elevon/stabilator is added",
                aeroplane_id,
            )
            return

        dirty_ops = (
            db.query(OperatingPointModel).filter_by(aircraft_id=aeroplane_id, status="DIRTY").all()
        )
        if not dirty_ops:
            logger.debug("Retrim: no dirty OPs for aeroplane %d", aeroplane_id)
            return

        aeroplane_uuid = aeroplane.uuid
        any_trimmed = False

        for op in dirty_ops:
            op.status = "COMPUTING"
            # Commit, not flush (gh-1552): a flush would keep SQLite's write
            # lock for the whole trim and block every other writer.
            db.commit()
            in_flight_op_ids.add(op.id)

            try:
                op_schema = operating_point_model_to_schema(op)
                request = AeroBuildupTrimRequest(
                    operating_point=op_schema,
                    trim_variable=pitch_control,
                    target_coefficient="Cm",
                    target_value=0.0,
                )
                result = await trim_with_aerobuildup(db, aeroplane_uuid, request)

                if result.converged:
                    op.status = "TRIMMED"
                    any_trimmed = True
                    op.control_deflections = {
                        **(op.control_deflections or {}),
                        pitch_control: result.trimmed_deflection,
                    }
                else:
                    op.status = "LIMIT_REACHED"
            except (ValidationDomainError, PydanticValidationError) as exc:
                # gh-623: data-integrity error — the row itself is broken
                # (NOT-NULL column arrived NULL, or a Pydantic validator
                # rejected the persisted model). Retrying the trim cannot
                # fix this; the user must re-create the OP. Distinct from
                # NOT_TRIMMED so the UI can give the actionable signal.
                logger.exception(
                    "Retrim: OP %d (%s) on aeroplane %d is corrupt — %s",
                    op.id,
                    op.name,
                    aeroplane_id,
                    exc,
                )
                op.status = "INVALID"
                op.warnings = [
                    *(op.warnings or []),
                    f"Operating point row is corrupt and must be re-created: {exc}",
                ]
            except Exception:
                logger.exception(
                    "Retrim failed for OP %d (%s) on aeroplane %d",
                    op.id,
                    op.name,
                    aeroplane_id,
                )
                op.status = "NOT_TRIMMED"

            db.commit()  # releases the write lock before the next solver run
            in_flight_op_ids.discard(op.id)

        if any_trimmed:
            first_trimmed = next((op for op in dirty_ops if op.status == "TRIMMED"), None)
            if first_trimmed:
                try:
                    op_schema = operating_point_model_to_schema(first_trimmed)
                    await get_stability_summary(
                        db, aeroplane_uuid, op_schema, AnalysisToolUrlType.AEROBUILDUP
                    )
                except Exception:
                    logger.exception(
                        "Stability recomputation failed for aeroplane %d — "
                        "trim results committed but stability data may be stale",
                        aeroplane_id,
                    )

        db.commit()
    except Exception:
        logger.exception("Retrim transaction failed for aeroplane %d", aeroplane_id)
        db.rollback()
        raise
    finally:
        db.close()
        if in_flight_op_ids:
            _reset_in_flight_ops(in_flight_op_ids)
