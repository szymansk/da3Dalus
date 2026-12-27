from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    Index,
    JSON,
    String,
    func,
    text,
)

from app.db.base import Base

RELEASE_STATES = ("in_work", "closed")


def _default_content_hash(context) -> str:
    """Fill ``content_hash`` from the row's coordinates when the caller gave none.

    The hash is produced by ``airfoil_service.content_hash`` only (ADR 0022); this default
    calls it, so a row created outside the service still carries the one authoritative value.
    """
    from app.services.airfoil_service import content_hash

    return content_hash(context.get_current_parameters()["coordinates"])


class AirfoilModel(Base):
    """Airfoil profile stored as coordinate pairs.

    ``release_state`` is ``in_work`` (changeable) or ``closed`` (closed for change; never
    reopened). ``content_hash`` identifies the stored contour (see
    ``airfoil_service.content_hash``).
    """

    __tablename__ = "airfoils"
    __table_args__ = (
        CheckConstraint("release_state IN ('in_work', 'closed')", name="ck_airfoils_release_state"),
        Index("ix_airfoils_name_lower", func.lower(text("name")), unique=True),
    )

    name = Column(String, nullable=False, unique=True, index=True)
    coordinates = Column(JSON, nullable=False)
    source_file = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    content_hash = Column(String(64), nullable=False, index=True, default=_default_content_hash)
    release_state = Column(String(16), nullable=False, default="closed", server_default="closed")
    closed_at = Column(DateTime(timezone=True), nullable=True)
