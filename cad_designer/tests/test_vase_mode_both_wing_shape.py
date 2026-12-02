"""The two-sided vase-mode eHawk main wing keeps its shape (gh-1515).

``VaseModeWingCreator._create_shape`` fuses the right half and its mirror image
into one body. This test pins that body for the eHawk main wing, so that a
change to how the halves are fused cannot change the shape unnoticed: one
valid solid, its volume, its face count and its extent.
"""

from pathlib import Path

import pytest

pytestmark = [pytest.mark.requires_cadquery, pytest.mark.slow]

REPO_ROOT = Path(__file__).resolve().parents[2]

# Measured on 2026-12-01 with CadQuery 2.8.0 / OCP 7.9.3 (the locked versions).
VOLUME_MM3 = 934_074.622
FACES = 1109
HALF_SPAN_MM = 747.066


@pytest.mark.timeout(900)
def test_ehawk_vase_mode_wing_both_sides_is_one_solid_of_unchanged_shape(tmp_path):
    from cad_designer.airplane.creator.wing.VaseModeWingCreator import VaseModeWingCreator
    from test.ehawk_workflow_helpers import build_ehawk_workflow

    workflow = build_ehawk_workflow(repo_root=REPO_ROOT, export_dir=tmp_path)
    creator = VaseModeWingCreator(
        creator_id="vase_wing",
        wing_index="main_wing",
        leading_edge_offset_factor=0.1,
        trailing_edge_offset_factor=0.15,
        minimum_rib_angle=45,
        wing_side="BOTH",
    )
    creator._wing_config = {"main_wing": workflow.main_wing}
    creator._servo_information = workflow.servo_information
    creator._printer_settings = workflow.printer_settings

    shapes = creator._create_shape(shapes_of_interest={}, input_shapes={})

    wing = shapes["vase_wing"].val()
    solids = wing.Solids()
    assert len(solids) == 1
    assert wing.isValid()
    assert wing.Volume() == pytest.approx(VOLUME_MM3, rel=1e-5)
    assert len(wing.Faces()) == FACES
    box = wing.BoundingBox()
    assert box.ymin == pytest.approx(-HALF_SPAN_MM, abs=0.01)
    assert box.ymax == pytest.approx(HALF_SPAN_MM, abs=0.01)
