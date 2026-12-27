"""Content-hash airfoil naming (gh-795) + Kulfan morph (gh-796).

The naming/IO helpers are pure-Python (no OpenVSP/AeroSandbox) so they run
in the fast CI tier and contribute coverage. The morph tests gate on
``aerosandbox`` via ``importorskip`` (installed in the fast tier).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.converters import openvsp_airfoil as oa
from app.models.airfoil import AirfoilModel


# --------------------------------------------------------------------------- #
# gh-795 — content-hash naming + dedup
# --------------------------------------------------------------------------- #


def _sym(thick: float) -> list[tuple[float, float]]:
    """A tiny symmetric 'airfoil' of given half-thickness, valid coords."""
    return [(1.0, 0.0), (0.5, thick), (0.0, 0.0), (0.5, -thick), (1.0, 0.0)]


def test_coords_hash_deterministic_and_distinct():
    # Same geometry produced by two independent list instances must hash equal.
    coords_a = _sym(0.06)
    coords_b = _sym(0.06)
    assert oa._coords_hash(coords_a) == oa._coords_hash(coords_b)
    assert oa._coords_hash(_sym(0.06)) != oa._coords_hash(_sym(0.09))


def test_coords_hash_rounds_to_six_decimals():
    a = [(0.5, 0.0600001), (0.0, 0.0)]
    b = [(0.5, 0.0600002), (0.0, 0.0)]  # same to 6 dp
    assert oa._coords_hash(a) == oa._coords_hash(b)


def _rows(factory):
    with factory() as db:
        return {r.name: r for r in db.query(AirfoilModel).all()}


def test_write_imported_airfoil_dedup_and_distinct(fresh_airfoil_table):
    p1 = oa.write_imported_airfoil_dat(_sym(0.06))
    assert p1.startswith("vsp_imported_")
    assert not p1.endswith(".dat")
    assert _rows(fresh_airfoil_table)[p1].release_state == "closed"

    # Same geometry → same name, no second row inserted.
    p2 = oa.write_imported_airfoil_dat(_sym(0.06))
    assert p2 == p1
    assert len(_rows(fresh_airfoil_table)) == 1

    # Different geometry → different row.
    p3 = oa.write_imported_airfoil_dat(_sym(0.09))
    assert p3 != p1
    assert len(_rows(fresh_airfoil_table)) == 2


def test_write_then_read_roundtrip(fresh_airfoil_table):
    coords = _sym(0.08)
    name = oa.write_imported_airfoil_dat(coords)
    read_back = [tuple(p) for p in _rows(fresh_airfoil_table)[name].coordinates]
    assert read_back == [(round(x, 6), round(y, 6)) for x, y in coords]


def test_custom_tag_prefix(fresh_airfoil_table):
    name = oa.write_imported_airfoil_dat(_sym(0.05), tag="vsp_morph")
    assert name.startswith("vsp_morph_")


# --------------------------------------------------------------------------- #
# gh-796 — morphing
# --------------------------------------------------------------------------- #


def _max_upper_y(coords):
    return max(y for _x, y in coords)


def test_raw_blend_thickness_is_between_anchors():
    # Pure NumPy fallback: blend a 6% and a 10% symmetric section at 0.5
    # → ~8% half-thickness, valid finite coords.
    out = oa._raw_blend(_sym(0.06), _sym(0.10), 0.5)
    assert out is not None
    assert _max_upper_y(out) == pytest.approx(0.08, abs=0.01)


def test_morph_falls_back_to_raw_blend_when_kulfan_fails(fresh_airfoil_table, monkeypatch):
    # No AeroSandbox needed: resolve two anchors from the table, force the Kulfan
    # path to raise → raw-blend fallback still yields a content-hash row.
    a = oa.write_imported_airfoil_dat(_sym(0.06), tag="anchor_a")
    b = oa.write_imported_airfoil_dat(_sym(0.10), tag="anchor_b")

    def _boom(*_a, **_k):
        raise RuntimeError("kulfan unavailable")

    monkeypatch.setattr(oa, "_kulfan_morph", _boom)
    name = oa.morph_airfoils(a, b, 0.5)
    assert name is not None
    assert name.startswith("vsp_morph_")
    assert name in _rows(fresh_airfoil_table)


def test_morph_returns_none_when_anchor_unresolvable(fresh_airfoil_table):
    assert oa.morph_airfoils("does_not_exist_a", "does_not_exist_b", 0.5) is None


def test_raw_blend_degenerate_split_returns_none():
    # Fewer than 2 points per surface → _split bails → None (caller then
    # uses nearest-anchor airfoil).
    assert oa._raw_blend([(0.0, 0.0)], [(0.0, 0.0)], 0.5) is None


class _FakeSeligVsp:
    """Minimal VSP stub for _export_selig: writes a chosen sequence of
    file contents on successive WriteSeligAirfoil calls."""

    def __init__(self, contents):
        self._contents = list(contents)
        self.calls = 0

    def WriteSeligAirfoil(self, path, geom_id, u):  # noqa: N802 — VSP API name
        body = self._contents[min(self.calls, len(self._contents) - 1)]
        Path(path).write_text(body)
        self.calls += 1


def test_export_selig_routes_fallback_through_content_hash(fresh_airfoil_table, monkeypatch):
    # Temp export empty (unparseable) → fallback re-export yields coords →
    # still stored under a content-hash name (no legacy-named dedup bypass).
    monkeypatch.setattr(oa, "foilsurf_u_for_xs", lambda *a, **k: 0.0)
    vsp = _FakeSeligVsp(["", "fb\n1.0 0.0\n0.0 0.0\n1.0 -0.0\n"])
    name = oa._export_selig(vsp, "GEOM/UNSAFE\\ID", object(), 2)
    assert vsp.calls == 2  # temp empty → fallback re-export
    assert name.startswith("vsp_imported_")
    assert name in _rows(fresh_airfoil_table)


def test_export_selig_last_resort_name_without_a_row_when_unparseable(
    fresh_airfoil_table, monkeypatch
):
    # Both exports unparseable → last-resort sanitized name; no row is inserted.
    monkeypatch.setattr(oa, "foilsurf_u_for_xs", lambda *a, **k: 0.0)
    vsp = _FakeSeligVsp([""])  # always empty
    name = oa._export_selig(vsp, "GEOM/UNSAFE\\ID", object(), 0)
    assert name.startswith("vsp_imported_")
    assert _rows(fresh_airfoil_table) == {}
    assert "/" not in name and "\\" not in name  # geom_id sanitized


def test_kulfan_morph_thickness_between_anchors(fresh_airfoil_table):
    """Real Kulfan interpolation between two symmetric NACA sections."""
    pytest.importorskip("aerosandbox")
    # asb resolves bare NACA names; 18% and 8% symmetric → ~13% at t=0.5.
    name = oa.morph_airfoils("naca0018", "naca0008", 0.5)
    assert name is not None
    assert name.startswith("vsp_morph_")
    coords = _rows(fresh_airfoil_table)[name].coordinates
    assert _max_upper_y(coords) == pytest.approx(0.065, abs=0.02)  # ~half of 13%
