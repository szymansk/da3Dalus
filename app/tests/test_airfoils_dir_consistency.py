"""Regression: the airfoils directory must be one absolute, CWD-independent
path across the API serving endpoint and the reader (wing-config resolver).

Since gh-1583 slice 3 no writer produces files there: the OpenVSP importer inserts rows, so an
airfoil it generates is found by name regardless of the working directory. See
app.core.config.AIRFOILS_DIR.
"""

import os
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.db import session as session_module
from app.models.airfoil import AirfoilModel


def test_airfoils_dir_is_single_absolute_path_across_modules():
    from app.api.v2.endpoints import airfoils as api_airfoils
    from app.core.config import AIRFOILS_DIR as canonical
    from app.services import airfoil_service

    assert canonical.is_absolute()
    assert api_airfoils.AIRFOILS_DIR == canonical, "API serving dir diverged"
    assert airfoil_service.AIRFOILS_DIR == canonical, "airfoil reader dir diverged"


def test_generated_airfoil_is_found_regardless_of_cwd(tmp_path, monkeypatch):
    """Generating a NACA airfoil from a foreign CWD inserts a row the reader resolves, and
    writes no file under the foreign CWD."""
    from app.converters import openvsp_airfoil
    from app.services.create_wing_configuration import _resolve_airfoil_reference

    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    AirfoilModel.__table__.create(bind=engine)
    monkeypatch.setattr(
        session_module, "SessionLocal", sessionmaker(bind=engine, expire_on_commit=False)
    )
    monkeypatch.setattr(settings, "AIRFOIL_CACHE_DIR", tmp_path / "cache")
    name = "naca23091"
    cwd = os.getcwd()
    try:
        os.chdir(tmp_path)
        stored = openvsp_airfoil.ensure_naca5_dat(
            name=name, camber=0.3, camber_loc=0.15, reflex=0.0, thick_chord=0.091
        )
        assert stored == name
        assert not (Path(tmp_path) / "components").exists()
        assert os.path.isfile(_resolve_airfoil_reference(name))
    finally:
        os.chdir(cwd)
