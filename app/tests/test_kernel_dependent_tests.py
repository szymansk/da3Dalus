"""The selection of tests outside the kernel that a kernel-only change must run (gh-1502)."""

from __future__ import annotations

from pathlib import Path

import pytest

from scripts.kernel_dependent_tests import kernel_dependent_tests


def _write(root: Path, relative: str, text: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def _tree(tmp_path: Path) -> Path:
    _write(tmp_path, "aero_kernel/__init__.py", "")
    _write(tmp_path, "app/services/bridge.py", "from aero_kernel import api\n")
    _write(tmp_path, "app/services/plain.py", "import json\n")
    _write(tmp_path, "app/services/lazy.py", "def f():\n    import aero_kernel.api\n")
    _write(tmp_path, "app/tests/test_direct.py", "import aero_kernel\n")
    _write(tmp_path, "app/tests/test_bridge.py", "from app.services.bridge import run\n")
    _write(tmp_path, "app/tests/test_bridge_module.py", "from app.services import bridge\n")
    _write(tmp_path, "app/tests/test_lazy.py", "import app.services.lazy\n")
    _write(tmp_path, "app/tests/test_patch.py", 'TARGET = "app.services.bridge.run"\n')
    _write(tmp_path, "app/services/sibling.py", "from . import bridge\n")
    _write(tmp_path, "app/api/endpoint.py", "from app.services.sibling import f\n")
    _write(tmp_path, "app/main.py", "from app.api import endpoint\n")
    _write(tmp_path, "app/tests/test_sibling.py", "import app.services.sibling\n")
    _write(tmp_path, "app/tests/test_endpoint.py", "import app.api.endpoint\n")
    _write(tmp_path, "app/tests/test_main.py", "import app.main\n")
    _write(tmp_path, "app/tests/test_plain.py", "from app.services.plain import x\n")
    _write(tmp_path, "app/tests/conftest.py", "import aero_kernel\n")
    _write(tmp_path, "cad_designer/tests/test_cad.py", "from aero_kernel.api import y\n")
    _write(tmp_path, "aero_kernel/tests/test_own.py", "import aero_kernel\n")
    return tmp_path


def test_a_test_that_imports_the_kernel_is_selected(tmp_path):
    assert "app/tests/test_direct.py" in kernel_dependent_tests(_tree(tmp_path))


def test_a_test_of_a_module_that_imports_the_kernel_is_selected(tmp_path):
    selected = kernel_dependent_tests(_tree(tmp_path))
    assert "app/tests/test_bridge.py" in selected
    assert "app/tests/test_bridge_module.py" in selected


def test_an_import_inside_a_function_counts(tmp_path):
    assert "app/tests/test_lazy.py" in kernel_dependent_tests(_tree(tmp_path))


def test_a_test_that_names_such_a_module_as_a_patch_target_is_selected(tmp_path):
    assert "app/tests/test_patch.py" in kernel_dependent_tests(_tree(tmp_path))


def test_a_relative_import_of_such_a_module_counts(tmp_path):
    assert "app/tests/test_sibling.py" in kernel_dependent_tests(_tree(tmp_path))


def test_the_reach_ends_two_imports_from_the_kernel(tmp_path):
    selected = kernel_dependent_tests(_tree(tmp_path))
    assert "app/tests/test_sibling.py" in selected  # sibling -> bridge -> kernel
    assert "app/tests/test_endpoint.py" not in selected  # one import further
    assert "app/tests/test_main.py" not in selected


def test_a_file_that_does_not_parse_stops_the_selection(tmp_path):
    root = _tree(tmp_path)
    _write(root, "app/services/broken.py", "def (:\n")
    with pytest.raises(SyntaxError):
        kernel_dependent_tests(root)


def test_a_test_without_a_path_to_the_kernel_is_left_out(tmp_path):
    assert "app/tests/test_plain.py" not in kernel_dependent_tests(_tree(tmp_path))


def test_only_test_files_outside_the_kernel_are_listed(tmp_path):
    assert kernel_dependent_tests(_tree(tmp_path)) == [
        "app/tests/test_bridge.py",
        "app/tests/test_bridge_module.py",
        "app/tests/test_direct.py",
        "app/tests/test_lazy.py",
        "app/tests/test_patch.py",
        "app/tests/test_sibling.py",
        "cad_designer/tests/test_cad.py",
    ]


def test_the_repository_selection_holds_the_canon_bridge_tests():
    selected = kernel_dependent_tests(Path(__file__).resolve().parents[2])
    assert "app/tests/test_canon_service.py" in selected
    assert "app/tests/test_canon_endpoint.py" in selected
    assert "app/tests/test_json_contract_openapi.py" in selected  # the API exposes kernel types
