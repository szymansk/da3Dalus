"""List the test files outside ``aero_kernel`` that a kernel-only change must run (gh-1502).

``aero_kernel`` imports nothing from ``app`` or ``cad_designer``, so a change confined to the
kernel can only break code that imports it. The CI fast tier uses this list to run, besides the
kernel's own tests, the tests that refer to the kernel or to a module within ``REACH`` imports of
it.

The reach is bounded on purpose: followed to the end it arrives at ``app.main`` through every
endpoint and selects every test. Two imports cover the modules that use the kernel and the modules
that expose their types (schemas, endpoints, ``app.main`` for the API contract). Code that reaches
the kernel only through a longer chain is covered by the full run on the push to ``main``.

Usage: ``python scripts/kernel_dependent_tests.py`` prints one path per line.
"""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

KERNEL = "aero_kernel"
REACH = 2
TEST_ROOTS = ("app/tests", "cad_designer/tests", "test")
SCANNED_ROOTS = ("app", "cad_designer", "scripts", "test")
_DOTTED_NAME = re.compile(r"[A-Za-z_]\w*(\.[A-Za-z_]\w*)+")


def _module_name(root: Path, path: Path) -> str:
    parts = path.relative_to(root).with_suffix("").parts
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def _referenced_modules(root: Path, path: Path) -> set[str]:
    """Every dotted name the file imports, anywhere in it; ``from a import b`` gives a and a.b.

    String literals count too: a test names the module it patches as a string
    (``patch("app.services.x.f")``) without importing it.
    """
    package = path.relative_to(root).parent.parts
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), filename=str(path))):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = list(package[: len(package) - node.level + 1]) if node.level else []
            module = ".".join(base + ([node.module] if node.module else []))
            names.add(module)
            names.update(f"{module}.{alias.name}" for alias in node.names)
        elif (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and _DOTTED_NAME.fullmatch(node.value)
        ):
            names.add(node.value)
    return names


def _uses(names: set[str], modules: set[str]) -> bool:
    return any(
        name == module or name.startswith(module + ".") for name in names for module in modules
    )


def _is_test_file(root: Path, path: Path) -> bool:
    relative = path.relative_to(root).as_posix()
    return path.name.startswith("test_") and any(relative.startswith(r + "/") for r in TEST_ROOTS)


def kernel_dependent_tests(root: Path) -> list[str]:
    """Paths, relative to ``root`` and sorted, of the tests within reach of the kernel."""
    files = [p for scanned in SCANNED_ROOTS for p in sorted((root / scanned).rglob("*.py"))]
    references = {path: _referenced_modules(root, path) for path in files}
    sources = {
        path: names
        for path, names in references.items()
        if "tests" not in path.relative_to(root).parts and not path.name.startswith("test_")
    }
    within_reach = {KERNEL}
    for _ in range(REACH):
        within_reach |= {
            _module_name(root, path)
            for path, names in sources.items()
            if _uses(names, within_reach)
        }
    return sorted(
        path.relative_to(root).as_posix()
        for path, names in references.items()
        if _is_test_file(root, path) and _uses(names, within_reach)
    )


if __name__ == "__main__":
    selected = kernel_dependent_tests(Path(__file__).resolve().parents[1])
    if not selected:
        sys.exit("no test outside the kernel refers to it: the selection is broken")
    sys.stdout.write("\n".join(selected) + "\n")
