"""The class rule checker: a pure comparison of computed values with the published limits."""

import math
from typing import Any

import pytest
from aero_kernel.evaluation.class_rules import (
    ClassRuleResult,
    ClassRuleStatus,
    QuantityValue,
    check_class,
)
from aero_kernel.tests.mission_class_builders import class_dict, limit_dict, table_of


def scalar(x: float, unit: str = "m") -> QuantityValue:
    return QuantityValue(low=x, high=x, unit=unit)


def only(limit: dict[str, Any], values: dict[str, QuantityValue], **kw: Any) -> ClassRuleResult:
    table = table_of(class_dict([limit], **kw))
    (result,) = check_class(table.classes[0], table.documents["doc-a"], values)
    return result


def test_a_span_inside_the_limit_is_met() -> None:
    result = only(limit_dict(), {"wing-span": scalar(1.2)})
    assert result.status is ClassRuleStatus.MET


def test_a_span_beyond_the_limit_is_not_met() -> None:
    assert only(limit_dict(), {"wing-span": scalar(1.6)}).status is ClassRuleStatus.NOT_MET


def test_unit_conversion_1500_mm_against_1_49_m() -> None:
    result = only(limit_dict(), {"wing-span": scalar(1.49)})
    assert result.status is ClassRuleStatus.MET
    assert result.value is not None
    assert math.isclose(result.value, 1490.0)
    assert result.limit is not None
    assert math.isclose(result.limit, 1500.0)
    assert result.unit == "mm"


def test_a_value_on_the_limit_is_met_for_a_closed_comparator() -> None:
    assert only(limit_dict(), {"wing-span": scalar(1.5)}).status is ClassRuleStatus.MET


def test_a_value_on_the_limit_fails_an_open_comparator() -> None:
    result = only(limit_dict(comparator="<"), {"wing-span": scalar(1.5)})
    assert result.status is ClassRuleStatus.NOT_MET


def test_an_interval_that_straddles_the_limit_is_partly() -> None:
    value = QuantityValue(low=1.45, high=1.55, unit="m")
    assert only(limit_dict(), {"wing-span": value}).status is ClassRuleStatus.PARTLY


def test_an_interval_inside_the_limit_is_met() -> None:
    value = QuantityValue(low=1.40, high=1.45, unit="m")
    assert only(limit_dict(), {"wing-span": value}).status is ClassRuleStatus.MET


def test_an_interval_beyond_the_limit_is_not_met() -> None:
    value = QuantityValue(low=1.55, high=1.60, unit="m")
    assert only(limit_dict(), {"wing-span": value}).status is ClassRuleStatus.NOT_MET


def test_a_lower_limit_and_a_between_limit() -> None:
    low = only(limit_dict(comparator=">=", value=1000.0), {"wing-span": scalar(0.9)})
    assert low.status is ClassRuleStatus.NOT_MET
    between = limit_dict(comparator="between", value=None, min=1000.0, max=1500.0)
    assert only(between, {"wing-span": scalar(1.2)}).status is ClassRuleStatus.MET
    assert only(between, {"wing-span": scalar(1.6)}).status is ClassRuleStatus.NOT_MET
    assert only(between, {"wing-span": scalar(0.9)}).status is ClassRuleStatus.NOT_MET
    assert only(between, {"wing-span": QuantityValue(low=1.4, high=1.6, unit="m")}).status is (
        ClassRuleStatus.PARTLY
    )


def test_a_missing_quantity_is_not_checkable_with_a_reason() -> None:
    result = only(limit_dict(), {})
    assert result.status is ClassRuleStatus.NOT_CHECKABLE
    assert result.reason is not None
    assert "wing-span" in result.reason


def test_a_given_reason_for_a_missing_quantity_is_passed_on() -> None:
    table = table_of(class_dict())
    (result,) = check_class(
        table.classes[0], table.documents["doc-a"], {}, missing={"wing-span": "no geometry"}
    )
    assert result.reason == "no geometry"


def test_an_information_limit_is_reported_as_information() -> None:
    nose = limit_dict(
        id="nose",
        title="Nose radius",
        quantity=None,
        comparator=">=",
        value=5.0,
        checkable="information",
    )
    result = only(nose, {})
    assert result.status is ClassRuleStatus.INFORMATION
    assert "5" in result.text


def test_a_not_stated_limit_says_so() -> None:
    entry = {"id": "area", "title": "Surface area", "stated": False, "checkable": "information"}
    result = only(entry, {})
    assert result.status is ClassRuleStatus.INFORMATION
    assert "not state" in result.text


def test_the_text_is_self_contained_and_cites_the_source() -> None:
    result = only(limit_dict(), {"wing-span": scalar(1.6)})
    for part in (
        "X1",
        "Test class",
        "Wingspan",
        "1600",
        "1500",
        "X.2.1",
        "42",
        "Test Code",
        "2025",
    ):
        assert part in result.text
    assert (result.source.document, result.source.edition) == ("Test Code", "2025")
    assert (result.source.paragraph, result.source.page) == ("X.2.1", "42")


def test_a_provisional_class_is_marked_in_the_text() -> None:
    result = only(limit_dict(), {"wing-span": scalar(1.2)}, status="provisional")
    assert "provisional" in result.text


def test_a_non_competition_class_has_no_rules() -> None:
    table = table_of(class_dict([], kind="non_competition", status="none", document=None))
    assert check_class(table.classes[0], None, {}) == ()


def test_a_unit_mismatch_between_value_and_canon_is_refused() -> None:
    with pytest.raises(ValueError, match="kg"):
        only(limit_dict(), {"wing-span": scalar(1.2, "kg")})
