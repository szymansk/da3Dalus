"""Hand-written mission class tables for the tests of the class rules."""

from typing import Any

from aero_kernel.evaluation.mission_classes import MissionClassTable

DOCUMENT_ID = "doc-a"


def limit_dict(**overrides: Any) -> dict[str, Any]:
    """A stated, canon-checkable span limit of 1500 mm; override any field."""
    base: dict[str, Any] = {
        "id": "span",
        "title": "Wingspan",
        "quantity": "wing-span",
        "comparator": "<=",
        "value": 1500.0,
        "unit": "mm",
        "stated": True,
        "paragraph": "X.2.1",
        "page": "42",
        "quote": "Wingspan maximum 1500 mm",
        "checkable": "canon",
    }
    base.update(overrides)
    return base


def class_dict(limits: list[dict[str, Any]] | None = None, **overrides: Any) -> dict[str, Any]:
    """A competition class with the given limits (default: the span limit)."""
    base: dict[str, Any] = {
        "id": "X1",
        "name": "Test class",
        "kind": "competition",
        "status": "official",
        "family": "throw_glider",
        "document": DOCUMENT_ID,
        "limits": [limit_dict()] if limits is None else limits,
    }
    base.update(overrides)
    return base


def table_dict(*classes: dict[str, Any]) -> dict[str, Any]:
    """A table with one document and the given classes (default: one competition class)."""
    return {
        "documents": {
            DOCUMENT_ID: {
                "title": "Test Code",
                "edition": "2025",
                "effective": "2025-06-01",
                "extract": "f3_soaring_2025.md",
            }
        },
        "classes": list(classes) or [class_dict()],
    }


def table_of(*classes: dict[str, Any]) -> MissionClassTable:
    return MissionClassTable.model_validate(table_dict(*classes))
