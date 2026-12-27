"""gh-1583 slice 1: ``scripts.import_airfoil_seed`` on a temp directory and a temp SQLite."""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.models.airfoil import AirfoilModel
from app.services.airfoil_service import content_hash
from app.tests.conftest import _add_xsec, make_aeroplane, make_wing
from scripts import import_airfoil_seed as seed

DAT_A = "a\n1 0\n0.5 0.06\n0 0\n0.5 -0.04\n1 0\n"
DAT_B = "b\n1 0\n0.5 0.05\n0 0\n0.5 -0.05\n1 0\n"
NACA = {
    "naca3411": [[1.0, 0.0], [0.5, 0.1], [0.0, 0.0], [0.5, -0.05], [1.0, 0.0]],
    "naca4411": [[1.0, 0.0], [0.5, 0.12], [0.0, 0.0], [0.5, -0.05], [1.0, 0.0]],
}


@pytest.fixture
def env(tmp_path):
    import app.models  # noqa: F401

    url = f"sqlite:///{tmp_path / 'seed.db'}"
    engine = create_engine(url)
    Base.metadata.create_all(bind=engine)
    directory = tmp_path / "foils"
    directory.mkdir()
    (directory / "a.dat").write_text(DAT_A)
    (directory / "b.dat").write_text(DAT_B)
    (directory / "bad.dat").write_text("x\n1 0\n")
    return url, engine, directory


def _names(engine):
    with sessionmaker(bind=engine)() as s:
        return sorted(r.name for r in s.query(AirfoilModel).all())


def _run(env, *extra, naca=NACA):
    url, _engine, directory = env
    lines: list[str] = []
    with sessionmaker(bind=create_engine(url))() as session:
        code = seed.run(
            session,
            directory,
            dry_run="--dry-run" in extra,
            skip_naca="--skip-naca" in extra,
            say=lines.append,
            naca_contour=lambda d: naca[d],
        )
    return code, "\n".join(lines)


def test_inserts_closed_rows_including_naca_and_skips_malformed(env):
    code, out = _run(env)
    assert code == 0
    assert _names(env[1]) == ["a", "b", "naca3411", "naca4411"]
    assert "skipped malformed file bad.dat" in out
    with sessionmaker(bind=env[1])() as s:
        rows = {r.name: r for r in s.query(AirfoilModel).all()}
    assert {r.release_state for r in rows.values()} == {"closed"}
    assert rows["naca3411"].content_hash == content_hash(NACA["naca3411"])
    assert rows["a"].source_file == "a.dat"


def test_second_run_is_a_noop(env):
    _run(env)
    with sessionmaker(bind=env[1])() as s:
        before = {r.name: (r.id, r.content_hash, r.closed_at) for r in s.query(AirfoilModel)}
    code, out = _run(env)
    assert code == 0
    assert "inserting 0 closed airfoil(s); 4 already present" in out
    with sessionmaker(bind=env[1])() as s:
        after = {r.name: (r.id, r.content_hash, r.closed_at) for r in s.query(AirfoilModel)}
    assert before == after


def test_dry_run_writes_nothing(env):
    code, out = _run(env, "--dry-run")
    assert code == 0
    assert "would insert 4 closed airfoil(s)" in out
    assert _names(env[1]) == []


def test_conflict_exits_nonzero_and_writes_nothing(env):
    with sessionmaker(bind=env[1])() as s:
        s.add(AirfoilModel(name="B", coordinates=[[1, 0], [0, 0.2], [1, 0]]))
        s.commit()
    code, out = _run(env)
    assert code == seed.EXIT_CONFLICT
    assert "conflict: b" in out
    assert _names(env[1]) == ["B"]


def test_naca_unavailable_exits_nonzero_unless_skipped(env):
    def unavailable(_designation):
        raise ModuleNotFoundError("No module named 'aerosandbox'")

    url, _engine, directory = env
    lines: list[str] = []
    with sessionmaker(bind=create_engine(url))() as session:
        code = seed.run(
            session,
            directory,
            dry_run=False,
            skip_naca=False,
            say=lines.append,
            naca_contour=unavailable,
        )
    assert code == seed.EXIT_NACA_UNAVAILABLE
    assert "AeroSandbox is unavailable" in "\n".join(lines)
    assert _names(env[1]) == []
    code, _out = _run(env, "--skip-naca")
    assert code == 0
    assert _names(env[1]) == ["a", "b"]


def test_missing_references_are_reported_per_aeroplane(env):
    with sessionmaker(bind=env[1])() as s:
        plane = make_aeroplane(s, name="bugatti")
        wing = make_wing(s, aeroplane_id=plane.id)
        for i, ref in enumerate(["./components/airfoils/a.dat", "naca13009"]):
            _add_xsec(s, wing, xyz_le=[0, i, 0], chord=0.2, twist=0, airfoil=ref, sort_index=i)
        s.commit()
    code, out = _run(env, "--dry-run")
    assert code == 0
    assert "(bugatti): naca13009" in out
    assert "a," not in out.split("references without")[1]


def test_main_wires_arguments(env, capsys):
    url, engine, directory = env
    code = seed.main(["--airfoils-dir", str(directory), "--database-url", url, "--skip-naca"])
    assert code == 0
    assert _names(engine) == ["a", "b"]
    assert "inserting 2 closed airfoil(s)" in capsys.readouterr().out


def test_naca_contour_delegates_to_the_kernel_producer(monkeypatch):
    import aero_kernel.solvers.asb_airplane as kernel

    monkeypatch.setattr(
        kernel, "designation_contour", lambda d: [[1.0, 0.0], [0.0, 0.0], [1.0, 0.0]]
    )
    assert seed._naca_contour("naca3411") == [[1.0, 0.0], [0.0, 0.0], [1.0, 0.0]]


def test_designation_without_contour_is_reported_and_skipped(env):
    code, out = _run(env, naca={"naca3411": None, "naca4411": NACA["naca4411"]})
    assert code == 0
    assert "no contour for designation naca3411; skipped" in out
    assert _names(env[1]) == ["a", "b", "naca4411"]
