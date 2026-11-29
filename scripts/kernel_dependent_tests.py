"""List the test files outside ``aero_kernel`` that a kernel-only change must run (gh-1502).

``aero_kernel`` imports nothing from ``app`` or ``cad_designer``, so a change confined to the
kernel can only break code that imports it. The CI fast tier uses this list to run, besides the
kernel's own tests, the tests that import the kernel or a module that imports the kernel.

The reach is one import deep on purpose: followed further it arrives at ``app.main`` and selects
every test. Code that reaches the kernel only through such a longer chain is covered by the full
run on the push to ``main``.

Usage: ``python scripts/kernel_dependent_tests.py`` prints one path per line.
"""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

KERNEL = "aero_kernel"
SOURCE_ROOTS = ("app", "cad_designer", "scripts")
TEST_ROOTS = ("app/tests", "cad_designer/tests", "test")
_DOTTED_NAME = re.compile(r"[A-Za-z_]\w*(\.[A-Za-z_]\w*)+")


def _referenced_modules(path: Path) -> set[str]:
    """Every dotted name the file imports, anywhere in it; ``from a import b`` gives a and a.b.

    String literals count too: a test names the module it patches as a string
    (``patch("app.services.x.f")``) without importing it.
    """
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), filename=str(path))):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module)
            names.update(f"{node.module}.{alias.name}" for alias in node.names)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            if _DOTTED_NAME.fullmatch(node.value):
                names.add(node.value)
    return names


def _uses(names: set[str], modules: set[str]) -> bool:
    return any(
        name == module or name.startswith(module + ".") for name in names for module in modules
    )


def _is_test_file(root: Path, path: Path) -> bool:
    relative = path.relative_to(root).as_posix()
    return path.name.startswith("test_") and any(relative.startswith(r + "/") for r in TEST_ROOTS)


def _module_name(root: Path, path: Path) -> str:
    parts = path.relative_to(root).with_suffix("").parts
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def kernel_dependent_tests(root: Path) -> list[str]:
    """Paths, relative to ``root`` and sorted, of the tests that refer to the kernel or to a module importing it."""
    files = [
        p for source in SOURCE_ROOTS + ("test",) for p in sorted((root / source).rglob("*.py"))
    ]
    imports = {path: _referenced_modules(path) for path in files}
    kernel_users = {
        _module_name(root, path)
        for path, names in imports.items()
        if "tests" not in path.relative_to(root).parts
        and not path.name.startswith("test_")
        and _uses(names, {KERNEL})
    }
    return sorted(
        {
            path.relative_to(root).as_posix()
            for path, names in imports.items()
            if _is_test_file(root, path) and _uses(names, kernel_users | {KERNEL})
        }
    )


if __name__ == "__main__":
    sys.stdout.write("\n".join(kernel_dependent_tests(Path(__file__).resolve().parents[1])) + "\n")
