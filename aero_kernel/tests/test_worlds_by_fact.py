"""A world set chosen by a geometry fact (ADR 0031 amended by ADR 0032, ARCHITECTURE ch. 8.13, #1206, #1559).

The plain ``worlds`` stays as it is; ``worlds_by_fact`` names one fact of the ``when`` vocabulary
and a world set for each of its values. The subtree carries the union until the facts of the
aircraft choose one set; asking an unchosen subtree for its worlds is a model error.
"""

from pathlib import Path
from typing import Any

import pytest
from aero_kernel.build import shipped_build
from aero_kernel.canon.model import CanonModel
from aero_kernel.errors import format_world_assignment
from aero_kernel.graph import CanonGraph, GraphModelError, NodeId, WhenFacts
from aero_kernel.importer.pipeline import import_canon
from aero_kernel.tests.graph_builders import formula, model_of, quantity
from aero_kernel.tests.importer_builders import MINI_CANON, MINI_TAXONOMY, write_canon
from pydantic import ValidationError

# The neutral point's sets: tailed textbook/Pappas/AVL, tailless textbook/AVL (ADR 0032, #1559; the
# tailless AeroBuildup world of #1206 is dropped). The tailless set is a subset of the tailed one, so
# the union is the tailed set.
TAILED = ["textbook", "pappas", "avl"]
TAILLESS = ["textbook", "avl"]
UNION = TAILED


def facts(*, horizontal_tail: bool) -> WhenFacts:
    """The facts of an aircraft with or without a horizontal tail, everything else false."""
    return WhenFacts(
        has_aileron=False,
        has_elevator=False,
        has_flap=False,
        has_horizontal_tail=horizontal_tail,
        has_no_aileron=True,
        has_rudder=False,
        has_separate_flap_and_aileron=False,
        has_vertical_tail=False,
    )


def by_fact(when_true: list[str], when_false: list[str]) -> dict[str, Any]:
    return {"fact": "has_horizontal_tail", "when_true": when_true, "when_false": when_false}


def layout_model(**declaration: Any) -> CanonModel:
    """An uncertain formula ``np`` read by a certain ``cg``; ``declaration`` sets its worlds."""
    return model_of(
        {"i": quantity("input"), "x": quantity(), "cg": quantity()},
        {
            "np": formula({"v": "i"}, {"o": "x"}, uncertainty="interval", **declaration),
            "cg": formula({"v": "x"}, {"o": "cg"}),
        },
    )


def assignments(model: CanonModel, chosen: WhenFacts | None) -> list[str]:
    subtree = CanonGraph(model).subtree(["cg"])
    if chosen is not None:
        subtree = subtree.for_facts(chosen)
    return [format_world_assignment(a) for a in subtree.world_assignments("cg")]


def test_plain_worlds_are_unchanged_with_or_without_facts() -> None:
    model = layout_model(worlds=TAILED)
    expected = ["np=textbook", "np=pappas", "np=avl"]
    assert assignments(model, None) == expected
    assert assignments(model, facts(horizontal_tail=False)) == expected
    assert assignments(model, facts(horizontal_tail=True)) == expected


def test_the_fact_true_chooses_the_first_set() -> None:
    model = layout_model(worlds=UNION, worlds_by_fact=by_fact(TAILED, TAILLESS))
    assert assignments(model, facts(horizontal_tail=True)) == [
        "np=textbook",
        "np=pappas",
        "np=avl",
    ]


def test_the_fact_false_chooses_the_other_set() -> None:
    model = layout_model(worlds=UNION, worlds_by_fact=by_fact(TAILED, TAILLESS))
    assert assignments(model, facts(horizontal_tail=False)) == ["np=textbook", "np=avl"]


def test_the_chosen_node_carries_its_set_and_no_declaration() -> None:
    model = layout_model(worlds=UNION, worlds_by_fact=by_fact(TAILED, TAILLESS))
    subtree = CanonGraph(model).subtree(["cg"]).for_facts(facts(horizontal_tail=False))
    (node,) = [n for n in subtree.nodes if n.id == NodeId(formula="calc:np", application="default")]
    assert node.worlds == tuple(TAILLESS)
    assert node.worlds_by_fact is None


def test_an_unchosen_world_set_is_a_model_error_never_the_union() -> None:
    model = layout_model(worlds=UNION, worlds_by_fact=by_fact(TAILED, TAILLESS))
    subtree = CanonGraph(model).subtree(["cg"])
    with pytest.raises(GraphModelError, match=r"np.*chosen"):
        subtree.world_assignments("cg")
    (cg,) = [n.id for n in subtree.nodes if n.id.formula == "calc:cg"]
    with pytest.raises(GraphModelError, match=r"np.*chosen"):
        subtree.node_assignments(cg)


def test_a_subtree_without_the_formula_needs_no_facts() -> None:
    model = layout_model(worlds=UNION, worlds_by_fact=by_fact(TAILED, TAILLESS))
    assert CanonGraph(model).subtree(["x"]).leaf_inputs == ("calc:i",)


@pytest.mark.parametrize(
    ("declaration", "message"),
    [
        (by_fact(TAILED, ["textbook", "other"]), "union"),
        (by_fact(TAILED, ["textbook"]), "at least 2"),
        (by_fact(TAILED, ["avl", "avl"]), "unique"),
        ({"fact": "has_canard", "when_true": TAILED, "when_false": TAILLESS}, "fact"),
        ({"fact": "has_horizontal_tail", "when_true": TAILED}, "when_false"),
    ],
)
def test_a_malformed_declaration_is_refused_by_the_model(
    declaration: dict[str, Any], message: str
) -> None:
    with pytest.raises(ValidationError, match=message):
        layout_model(worlds=UNION, worlds_by_fact=declaration)


def test_the_shipped_neutral_point_has_two_worlds_tailless_and_three_tailed() -> None:
    """The canon's own declaration (ADR 0032, #1559): AeroBuildup is no neutral-point world for any
    layout; a tailless aircraft has textbook and AVL, a tailed one textbook, Pappas and AVL."""
    model = shipped_build().model
    neutral_point = model.formula("neutral-point")
    assert neutral_point is not None
    assert neutral_point.worlds == tuple(TAILED)
    assert neutral_point.worlds_by_fact is not None
    assert neutral_point.worlds_by_fact.fact == "has_horizontal_tail"
    assert neutral_point.worlds_by_fact.when_true == tuple(TAILED)
    assert neutral_point.worlds_by_fact.when_false == tuple(TAILLESS)
    assert {"mu", "a"}.isdisjoint(neutral_point.inputs)  # read by the AeroBuildup world only


def test_a_declaration_needs_the_worlds_it_chooses_from() -> None:
    with pytest.raises(ValidationError, match="worlds"):
        layout_model(worlds_by_fact=by_fact(TAILED, TAILLESS))


# --- importer -------------------------------------------------------------------------------------

ESTIMATE = "formulas/estimate.md"
PLAIN = "worlds: [simple, detailed]\n"
TAXONOMY = MINI_TAXONOMY + "  - {id: rough, tool: APP}\n"


def with_declaration(declaration: str) -> dict[str, str | None]:
    text = MINI_CANON[ESTIMATE]
    assert PLAIN in text
    return {
        ESTIMATE: text.replace(PLAIN, "worlds: [simple, detailed, rough]\n" + declaration, 1),
        "taxonomy.yaml": TAXONOMY,
    }


def test_the_importer_carries_the_declaration(tmp_path: Path) -> None:
    declaration = (
        "worlds_by_fact:\n  fact: has_horizontal_tail\n"
        "  when_true: [simple, detailed]\n  when_false: [simple, rough]\n"
    )
    result = import_canon(write_canon(tmp_path, with_declaration(declaration)))
    assert result.findings == ()
    assert result.model is not None
    estimate = result.model.formula("estimate")
    assert estimate is not None
    assert estimate.worlds == ("simple", "detailed", "rough")
    assert estimate.worlds_by_fact is not None
    assert estimate.worlds_by_fact.fact == "has_horizontal_tail"
    assert estimate.worlds_by_fact.when_true == ("simple", "detailed")
    assert estimate.worlds_by_fact.when_false == ("simple", "rough")


def test_the_importer_refuses_a_declaration_outside_the_worlds(tmp_path: Path) -> None:
    declaration = (
        "worlds_by_fact:\n  fact: has_horizontal_tail\n"
        "  when_true: [simple, detailed]\n  when_false: [simple, nowhere]\n"
    )
    result = import_canon(write_canon(tmp_path, with_declaration(declaration)))
    # a check across two fields (the declaration and `worlds`) is reported for the entry
    assert [(f.file, f.field) for f in result.findings] == [(ESTIMATE, "entry")]
    assert result.findings[0].message.startswith("worlds_by_fact:")
    assert "union" in result.findings[0].message


def test_the_importer_refuses_a_declaration_that_is_no_mapping(tmp_path: Path) -> None:
    result = import_canon(write_canon(tmp_path, with_declaration("worlds_by_fact: [simple]\n")))
    assert [(f.file, f.field) for f in result.findings] == [(ESTIMATE, "worlds_by_fact")]


def test_a_fact_without_an_implementation_chooses_no_set(monkeypatch: pytest.MonkeyPatch) -> None:
    """A vocabulary term whose fact is pending (PENDING_WHEN_TERMS) cannot choose a world set: a
    model error naming the ticket, never the union."""
    from aero_kernel import graph

    monkeypatch.setattr(graph, "PENDING_WHEN_TERMS", {"has_horizontal_tail": "#9999"})
    model = layout_model(worlds=UNION, worlds_by_fact=by_fact(TAILED, TAILLESS))
    subtree = CanonGraph(model).subtree(["cg"])
    with pytest.raises(GraphModelError, match="#9999"):
        subtree.for_facts(facts(horizontal_tail=True))
