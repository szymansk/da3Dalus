"""Importer stage 5 (write) and the command line: all or nothing, atomic, idempotent."""

import json
import os
import re
import tempfile
from pathlib import Path

import pytest
from aero_kernel.canon.load import load_canon_model
from aero_kernel.importer import IMPORTER_VERSION
from aero_kernel.importer.cli import main
from aero_kernel.tests.importer_builders import (
    MINI_CANON,
    formula_text,
    quantity_text,
    write_canon,
)
from aero_kernel.tests.importer_golden import GOLDEN_DIR

MODEL = "canon_model.json"
REPORT = "IMPORT_REPORT.md"


def import_to(canon: Path, out: Path, *extra: str) -> int:
    """Run the command line on ``canon`` and return its exit code."""
    return main([str(canon), "--out", str(out), *extra])


def test_the_import_writes_a_loadable_model_and_a_report(tmp_path: Path) -> None:
    out = tmp_path / "out"
    assert import_to(write_canon(tmp_path), out) == 0
    model = load_canon_model(out / MODEL)
    assert model.importer_version == IMPORTER_VERSION
    assert model.schema_version == 2
    assert sorted(path.name for path in out.iterdir()) == [REPORT, MODEL]


def test_the_model_file_has_the_stable_format(tmp_path: Path) -> None:
    out = tmp_path / "out"
    import_to(write_canon(tmp_path), out)
    text = (out / MODEL).read_text(encoding="utf-8")
    document = json.loads(text)
    assert text == json.dumps(document, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def test_the_report_names_version_hash_counts_and_the_formula_table(tmp_path: Path) -> None:
    out = tmp_path / "out"
    import_to(write_canon(tmp_path), out)
    report = (out / REPORT).read_text(encoding="utf-8")
    model = load_canon_model(out / MODEL)
    assert IMPORTER_VERSION in report
    assert model.content_hash in report
    assert "| formula | kind | tool | cost | applications |" in report
    assert "| weighing | procedure | AB | seconds | clean, flapped |" in report
    assert "| outer | optimization | OPT | minutes | default |" in report
    assert "- formulas: 5" in report
    assert "- quantities: 10" in report
    assert "- defaults: 1" in report
    assert str(tmp_path) not in report


def test_importing_twice_is_byte_identical(tmp_path: Path) -> None:
    """Q13, also from another directory and with another canon directory name."""
    first, second = tmp_path / "first", tmp_path / "second"
    canon = write_canon(tmp_path)
    assert import_to(canon, first) == 0
    moved = canon.rename(tmp_path / "other-name")
    assert import_to(moved, second) == 0
    for name in (MODEL, REPORT):
        assert (first / name).read_bytes() == (second / name).read_bytes()


def test_a_finding_writes_nothing_and_prints_file_field_message(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Q14: an unknown unit is a finding naming file and field; no file appears."""
    out = tmp_path / "out"
    canon = write_canon(
        tmp_path,
        {"quantities/gravity.md": MINI_CANON["quantities/gravity.md"].replace("m/s^2", "furlong")},
    )
    assert import_to(canon, out) == 1
    assert not out.exists()
    printed = capsys.readouterr().out
    assert "quantities/gravity.md: unit: " in printed
    assert "furlong" in printed
    assert "Traceback" not in printed


def test_a_finding_leaves_an_existing_model_untouched(tmp_path: Path) -> None:
    out = tmp_path / "out"
    good = write_canon(tmp_path)
    import_to(good, out)
    before = {name: (out / name).read_bytes() for name in (MODEL, REPORT)}
    bad = write_canon(
        tmp_path / "bad",
        {"quantities/gravity.md": MINI_CANON["quantities/gravity.md"].replace("m/s^2", "furlong")},
    )
    assert import_to(bad, out) == 1
    assert {name: (out / name).read_bytes() for name in (MODEL, REPORT)} == before


def test_a_failing_write_leaves_the_old_files_and_no_temporary_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    canon = write_canon(tmp_path)
    import_to(canon, out)
    before = {name: (out / name).read_bytes() for name in (MODEL, REPORT)}
    changed = write_canon(
        tmp_path / "changed",
        {"defaults.yaml": MINI_CANON["defaults.yaml"].replace("9.80665", "9.8")},
    )

    def refuse(*_: object) -> None:
        msg = "disk full"
        raise OSError(msg)

    monkeypatch.setattr(os, "replace", refuse)
    assert import_to(changed, out) == 1
    assert "disk full" in capsys.readouterr().out
    assert {name: (out / name).read_bytes() for name in (MODEL, REPORT)} == before
    assert sorted(path.name for path in out.iterdir()) == [REPORT, MODEL]


def test_a_failure_while_writing_the_second_temporary_file_removes_the_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    import_to(write_canon(tmp_path), out)
    before = {name: (out / name).read_bytes() for name in (MODEL, REPORT)}
    changed = write_canon(
        tmp_path / "changed",
        {"defaults.yaml": MINI_CANON["defaults.yaml"].replace("9.80665", "9.8")},
    )
    real_mkstemp = tempfile.mkstemp
    calls: list[int] = []

    def second_refuses(*args: object, **kwargs: object) -> tuple[int, str]:
        calls.append(1)
        if len(calls) == 2:
            msg = "disk full"
            raise OSError(msg)
        return real_mkstemp(*args, **kwargs)  # type: ignore[arg-type]  # pass-through spy

    monkeypatch.setattr(tempfile, "mkstemp", second_refuses)
    assert import_to(changed, out) == 1
    assert len(calls) == 2
    captured = capsys.readouterr()
    assert "disk full" in captured.out + captured.err
    assert "nothing written" in captured.out + captured.err
    assert {name: (out / name).read_bytes() for name in (MODEL, REPORT)} == before
    assert sorted(path.name for path in out.iterdir()) == [REPORT, MODEL]


def test_an_unreadable_canon_directory_is_a_finding(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert import_to(tmp_path / "missing", tmp_path / "out") == 1
    assert "missing" in capsys.readouterr().out


@pytest.mark.parametrize("existing", [False, True])
def test_the_outputs_have_normal_permissions_under_the_umask(
    tmp_path: Path, existing: bool
) -> None:
    """mkstemp makes 0600 files; the committed model must be 0666 minus the umask (S6)."""
    out = tmp_path / "out"
    previous = os.umask(0o022)
    try:
        canon = write_canon(tmp_path)
        if existing:
            import_to(canon, out)
            (out / MODEL).chmod(0o600)
        import_to(canon, out)
    finally:
        os.umask(previous)
    for name in (MODEL, REPORT):
        assert (out / name).stat().st_mode & 0o777 == 0o644


# --- golden outputs (S9, S16) ---------------------------------------------------------------------


@pytest.mark.parametrize("name", [MODEL, REPORT])
def test_the_outputs_match_the_golden_files_byte_for_byte(tmp_path: Path, name: str) -> None:
    """Pins every byte: values, key order, separators, trailing newline, row order.

    Regenerate with ``python -m aero_kernel.tests.importer_golden`` after a deliberate change.
    """
    out = tmp_path / "out"
    assert import_to(write_canon(tmp_path), out) == 0
    assert (out / name).read_bytes() == (GOLDEN_DIR / name).read_bytes()


def test_a_non_ascii_symbol_is_written_raw(tmp_path: Path) -> None:
    rho = "\N{GREEK SMALL LETTER RHO}"
    density = MINI_CANON["quantities/gravity.md"].replace("symbol: g", f"symbol: {rho}")
    out = tmp_path / "out"
    assert import_to(write_canon(tmp_path, {"quantities/gravity.md": density}), out) == 0
    text = (out / MODEL).read_text(encoding="utf-8")
    assert f'"symbol": "{rho}"' in text
    assert "\\u03c1" not in text


def test_the_report_carries_no_date(tmp_path: Path) -> None:
    out = tmp_path / "out"
    import_to(write_canon(tmp_path), out)
    # a content hash is hex: its digits can look like a time ("56:19") by chance, so it is cut out
    text = re.sub(r"sha256:[0-9a-f]{64}", "", (out / REPORT).read_text(encoding="utf-8"))
    assert re.search(r"\d{4}-\d{2}-\d{2}|\d{2}:\d{2}", text) is None


# --- where and how the files are written (S17, S18) ----------------------------------------------


def test_a_nested_output_directory_is_created(tmp_path: Path) -> None:
    out = tmp_path / "a" / "b" / "out"
    assert import_to(write_canon(tmp_path), out) == 0
    assert (out / MODEL).is_file()


def test_the_temporary_file_is_next_to_its_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A rename within one directory stays on one filesystem, hence atomic."""
    out = tmp_path / "out"
    seen: list[tuple[Path, Path]] = []
    real = os.replace

    def spy(source: str | Path, target: str | Path) -> None:
        seen.append((Path(source), Path(target)))
        real(source, target)

    monkeypatch.setattr(os, "replace", spy)
    import_to(write_canon(tmp_path), out)
    assert sorted(target.name for _, target in seen) == [REPORT, MODEL]
    assert all(source.parent == out == target.parent for source, target in seen)


def test_the_default_output_directory_is_the_packaged_model_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    package = tmp_path / "package"
    monkeypatch.setattr("aero_kernel.importer.cli.default_model_path", lambda: package / MODEL)
    canon = write_canon(tmp_path)
    assert main([str(canon)]) == 0
    assert (package / MODEL).is_file()
    assert (package / REPORT).is_file()


# --- a failure after the first rename (H3) ---------------------------------------------------------


def test_a_failure_after_the_first_rename_says_which_file_was_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    canon = write_canon(tmp_path)
    import_to(canon, out)
    old_report = (out / REPORT).read_bytes()
    changed = write_canon(
        tmp_path / "changed",
        {"defaults.yaml": MINI_CANON["defaults.yaml"].replace("9.80665", "9.8")},
    )
    real = os.replace
    calls: list[str] = []

    def second_fails(source: str | Path, target: str | Path) -> None:
        calls.append(str(target))
        if len(calls) == 2:
            msg = "disk full"
            raise OSError(msg)
        real(source, target)

    monkeypatch.setattr(os, "replace", second_fails)
    assert import_to(changed, out) == 1
    captured = capsys.readouterr()
    printed = captured.out + captured.err
    assert "IMPORT_REPORT.md: write: disk full" in printed  # the label names the file that failed
    assert "IMPORT_REPORT.md was not written" in printed
    assert "canon_model.json was written" in printed or "canon_model.json was replaced" in printed
    assert "nothing written" not in printed
    assert "disk full" in printed
    assert (out / REPORT).read_bytes() == old_report
    assert sorted(path.name for path in out.iterdir()) == [REPORT, MODEL]


def test_a_failure_of_the_first_rename_says_nothing_was_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def refuse(*_: object) -> None:
        msg = "disk full"
        raise OSError(msg)

    monkeypatch.setattr(os, "replace", refuse)
    assert import_to(write_canon(tmp_path), tmp_path / "out") == 1
    printed = capsys.readouterr()
    assert "nothing written" in printed.err
    assert "disk full" in printed.out


def test_imports_leave_nothing_in_the_system_temp_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A run, a failing run and a failing write create nothing under ``tempfile.gettempdir()``.

    The system temp directory is redirected to an empty directory of this test, so a stray
    ``mkdtemp`` or ``TemporaryDirectory`` of the importer would show up in it.
    """
    system_temp = tmp_path / "system-temp"
    system_temp.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(system_temp))
    good = write_canon(tmp_path / "good")
    bad = write_canon(tmp_path / "bad", {"quantities/gravity.md": "no front matter\n"})
    assert import_to(good, tmp_path / "out") == 0
    assert import_to(bad, tmp_path / "out-bad") == 1
    with monkeypatch.context() as patch:

        def refuse(*_: object) -> None:
            msg = "disk full"
            raise OSError(msg)

        patch.setattr(os, "replace", refuse)
        assert import_to(good, tmp_path / "out-failing") == 1
    assert list(system_temp.iterdir()) == []


def test_regenerating_the_golden_files_fails_loudly_on_a_failing_import(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from aero_kernel.tests import importer_golden

    def failing(_: list[str]) -> int:
        return 1

    monkeypatch.setattr(importer_golden, "main", failing)
    with pytest.raises(SystemExit) as raised:
        importer_golden.regenerate()
    assert raised.value.code == 1


# --- stage 4: the diff against the committed model (gh-1443) -------------------------------------

CHANGES = "## Changes against the committed model"


def changes_section(report: str) -> str:
    """Return the text of the report's changes section."""
    return report.split(CHANGES)[1].split("\n## ")[0]


def test_a_first_import_says_there_is_no_committed_model(tmp_path: Path) -> None:
    out = tmp_path / "out"
    assert import_to(write_canon(tmp_path), out) == 0
    section = changes_section((out / REPORT).read_text(encoding="utf-8"))
    assert "No committed canon model to compare with." in section


def test_an_unchanged_reimport_lists_no_change(tmp_path: Path) -> None:
    out = tmp_path / "out"
    canon = write_canon(tmp_path)
    import_to(canon, out)
    assert import_to(canon, out) == 0
    section = changes_section((out / REPORT).read_text(encoding="utf-8"))
    assert "No changes in formulas, inputs, outputs, applications or units." in section
    assert "- formula" not in section
    assert "- quantity" not in section


def test_a_changed_input_and_unit_are_named(tmp_path: Path) -> None:
    out = tmp_path / "out"
    import_to(write_canon(tmp_path), out)
    changed = write_canon(
        tmp_path / "second",
        {
            "formulas/weight-from-mass.md": MINI_CANON["formulas/weight-from-mass.md"].replace(
                "inputs: {m: aircraft-mass, g: gravity}", "inputs: {m: aircraft-mass}"
            ),
            "quantities/weight.md": MINI_CANON["quantities/weight.md"].replace('"N"', "kg"),
        },
    )
    assert import_to(changed, out) == 0
    section = changes_section((out / REPORT).read_text(encoding="utf-8"))
    assert "- formula `weight-from-mass`: input `g` removed (was `calc:gravity`)" in section
    assert "- quantity `weight`: unit `N` → `kg`" in section


def test_added_and_removed_entries_and_a_rebound_output_are_listed(tmp_path: Path) -> None:
    out = tmp_path / "out"
    import_to(write_canon(tmp_path), out)
    changed = write_canon(
        tmp_path / "second",
        {
            "quantities/weight-new.md": quantity_text("weight-new", "W_n", "N", "derived"),
            "quantities/weight-outer.md": None,
            "quantities/weight-twice.md": None,
            "formulas/outer.md": None,
            "formulas/weigh-twice.md": MINI_CANON["formulas/weigh-twice.md"].replace(
                "outputs: {w: weight-twice}", "outputs: {w: weight-new}"
            ),
        },
    )
    assert import_to(changed, out) == 0
    section = changes_section((out / REPORT).read_text(encoding="utf-8"))
    assert "- quantity added: `weight-new`" in section
    assert "- quantity removed: `weight-outer`" in section
    assert "- formula removed: `outer`" in section
    assert (
        "- formula `weigh-twice`: output `w` changed `calc:weight-twice` → `calc:weight-new`"
    ) in section


def test_a_formula_added_and_an_application_binding_change_are_listed(tmp_path: Path) -> None:
    out = tmp_path / "out"
    import_to(write_canon(tmp_path), out)
    changed = write_canon(
        tmp_path / "second",
        {
            "formulas/weigh-again.md": formula_text(
                "weigh-again",
                "kind: procedure\ntool: APP\ninputs: {m: aircraft-mass}\n"
                "outputs: {w: weight-new}\n",
            ),
            "quantities/weight-new.md": quantity_text("weight-new", "W_n", "N", "derived"),
            "formulas/weighing.md": MINI_CANON["formulas/weighing.md"].replace(
                "{const: 9.81, source: test source}", "gravity"
            ),
        },
    )
    assert import_to(changed, out) == 0
    section = changes_section((out / REPORT).read_text(encoding="utf-8"))
    assert "- formula added: `weigh-again`" in section
    assert (
        "- formula `weighing`: application `flapped` binding `g` changed "
        '`{"const": 9.81, "source": "test source"}` → `calc:gravity`'
    ) in section


def test_an_unloadable_committed_model_is_named_and_does_not_fail_the_import(
    tmp_path: Path,
) -> None:
    out = tmp_path / "out"
    out.mkdir()
    (out / MODEL).write_text("not json", encoding="utf-8")
    assert import_to(write_canon(tmp_path), out) == 0
    section = changes_section((out / REPORT).read_text(encoding="utf-8"))
    assert "The committed canon model cannot be compared:" in section
    assert str(tmp_path) not in section


def test_check_ignores_the_changes_section(tmp_path: Path) -> None:
    out = tmp_path / "out"
    canon = write_canon(tmp_path)
    import_to(canon, out)
    report = (out / REPORT).read_bytes()
    assert import_to(canon, out, "--check") == 0
    assert (out / REPORT).read_bytes() == report
