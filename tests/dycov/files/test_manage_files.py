#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# (c) 2026 RTE
# Developed by Grupo AIA
#     marinjl@aia.es
#     omsg@aia.es
#     demiguelm@aia.es
#
"""Tests for the file management helpers (copy, versions, reports, curves)."""

import logging
import re
import shutil
import threading
from pathlib import Path
from unittest.mock import Mock, patch

import pandas as pd
import pytest

from dycov.files.manage_files import (
    _copy_curve_files_by_name,
    _copy_producer_tables,
    check_output_dir,
    clone_as_subdirectory,
    copy_base_curves_files,
    copy_file,
    copy_from_path,
    copy_latex_files,
    create_config_file,
    create_dir,
    discard_curves_set_aside,
    get_dynawo_version,
    get_latex_version,
    get_uv_version,
    list_directories,
    move_report,
    read_curves,
    remove_dir,
    rename_path,
    set_curves_aside,
    should_copy,
    take_curves_back,
)

# ---------------------------------------------------------------------------
# Versions
# ---------------------------------------------------------------------------


def test_get_dynawo_version_ok():
    mock_result = Mock(returncode=0, stdout="Dynawo 1.0\nother")

    with patch("subprocess.run", return_value=mock_result):
        res = get_dynawo_version(Path("dynawo"))

    assert res == "Dynawo 1.0"


def test_get_dynawo_version_not_found():
    with patch("subprocess.run", side_effect=FileNotFoundError):
        res = get_dynawo_version(Path("dynawo"))

    assert res == "not found"


def test_get_latex_version_ok():
    mock_result = Mock(returncode=0, stdout="pdfTeX 3.0\n")

    with patch("subprocess.run", return_value=mock_result):
        res = get_latex_version()

    assert res == "pdfTeX 3.0"


def test_get_uv_version_fail():
    mock_result = Mock(returncode=1, stdout="")

    with patch("subprocess.run", return_value=mock_result):
        res = get_uv_version()

    assert res == "not found"


# ---------------------------------------------------------------------------
# Basic file helpers
# ---------------------------------------------------------------------------


def test_should_copy(tmp_path):
    f = tmp_path / "file.txt"
    f.write_text("x")

    assert should_copy(f) is True
    assert should_copy(f, [re.compile(r".*\.txt")]) is False


def test_copy_file(tmp_path):
    src = tmp_path / "a.txt"
    dst = tmp_path / "b.txt"
    src.write_text("x")

    copy_file(src, dst)

    assert dst.exists()


def test_rename_path(tmp_path):
    src = tmp_path / "a"
    dst = tmp_path / "b"
    src.mkdir()

    rename_path(src, dst)

    assert dst.exists()


def test_create_and_remove_dir(tmp_path):
    d = tmp_path / "dir"

    create_dir(d)
    assert d.exists()

    remove_dir(d)
    assert not d.exists()


def test_create_dir_without_cleaning_keeps_what_the_directory_holds(tmp_path):
    d = tmp_path / "dir"
    d.mkdir()
    (d / "kept.txt").write_text("x")

    create_dir(d, clean_first=False)

    assert (d / "kept.txt").exists()


def test_create_dir_accepts_a_directory_created_after_it_looked(tmp_path, monkeypatch):
    d = tmp_path / "dir"
    d.mkdir()
    monkeypatch.setattr(Path, "exists", lambda path: False)

    create_dir(d)

    assert d.is_dir()


# ---------------------------------------------------------------------------
# Directory helpers
# ---------------------------------------------------------------------------


def test_list_directories(tmp_path):
    (tmp_path / "d1").mkdir()
    (tmp_path / ".hidden").mkdir()

    res = list_directories(tmp_path)

    assert "d1" in res
    assert ".hidden" not in res


def test_copy_from_path_file(tmp_path):
    src = tmp_path / "a.txt"
    dst = tmp_path / "out"
    dst.mkdir()

    src.write_text("x")

    copy_from_path(src, dst)

    assert (dst / "a.txt").exists()


def test_copy_from_path_dir(tmp_path):
    src = tmp_path / "src"
    dst = tmp_path / "dst"

    src.mkdir()
    dst.mkdir()

    f = src / "a.txt"
    f.write_text("x")

    copy_from_path(src, dst)

    assert (dst / "a.txt").exists()


def test_clone_as_subdirectory(tmp_path):
    src = tmp_path / "src"
    src.mkdir()

    f = src / "a.txt"
    f.write_text("x")

    res = clone_as_subdirectory(src, "clone")

    assert res.exists()
    assert (res / "a.txt").exists()


def test_copy_producer_tables(tmp_path):
    producer = tmp_path / "Zone1"
    producer.mkdir()
    (producer / "Producer.par").write_text("the par")
    (producer / "LHVRT.txt").write_text("the curves")
    (producer / "notes.md").write_text("not an input")
    target = tmp_path / "working"
    target.mkdir()

    _copy_producer_tables(producer, target)

    assert (target / "LHVRT.txt").read_text() == "the curves"
    assert sorted(p.name for p in target.iterdir()) == ["LHVRT.txt"]


def test_copy_producer_tables_lowercases_the_extension(tmp_path):
    producer = tmp_path / "Zone1"
    producer.mkdir()
    (producer / "LHVRT.TXT").write_text("the curves")
    target = tmp_path / "working"
    target.mkdir()

    _copy_producer_tables(producer, target)

    assert (target / "LHVRT.txt").read_text() == "the curves"


# ---------------------------------------------------------------------------
# Reports
# ---------------------------------------------------------------------------


def test_move_report_pdf(tmp_path):
    src = tmp_path / "src"
    dst = tmp_path / "dst"

    src.mkdir()
    dst.mkdir()

    pdf = src / "case.pdf"
    pdf.write_text("x")

    res = move_report(src, dst, "case")

    assert res is True
    assert (dst / "case.pdf").exists()


def test_move_report_log(tmp_path):
    src = tmp_path / "src"
    dst = tmp_path / "dst"

    src.mkdir()
    dst.mkdir()

    log = src / "case.log"
    log.write_text("x")

    res = move_report(src, dst, "case")

    assert res is False
    assert (dst / "case.log").exists()


# ---------------------------------------------------------------------------
# Read curves
# ---------------------------------------------------------------------------


def test_read_curves(tmp_path):
    f = tmp_path / "data.csv"
    f.write_text("time;value\n0;1\n1;2")

    df = read_curves(f)

    assert isinstance(df, pd.DataFrame)
    assert "time" in df.columns


# ---------------------------------------------------------------------------
# Curves copy
# ---------------------------------------------------------------------------


CANONICAL_NAME = "PCS_RTE-I2.USetPointStep.AReactance"


def _write_curve_pair(directory: Path, stem: str) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / f"{stem}.csv").write_text("time;P\n0;1\n")
    (directory / f"{stem}.dict").write_text("[Curves-Dictionary]\n")


def _write_curves_ini(directory: Path, mapping: str = "") -> None:
    directory.mkdir(parents=True, exist_ok=True)
    files_section = f"{CANONICAL_NAME} = {mapping}\n" if mapping else ""
    (directory / "CurvesFiles.ini").write_text(f"[Curves-Files]\n{files_section}")


def test_copy_curve_files_by_name(tmp_path):
    src = tmp_path / "src"
    dst = tmp_path / "dst"
    dst.mkdir()
    _write_curve_pair(src, "curve")

    res = _copy_curve_files_by_name(src, dst, "curve", "curve")

    assert len(res) == 2
    assert (dst / "curve.csv").exists()
    assert (dst / "curve.dict").exists()


def test_copy_curve_files_by_name_renames_to_target_stem(tmp_path):
    src = tmp_path / "src"
    dst = tmp_path / "dst"
    dst.mkdir()
    _write_curve_pair(src, "MyCurves")

    res = _copy_curve_files_by_name(src, dst, "MyCurves", CANONICAL_NAME)

    assert sorted(res) == [f"{CANONICAL_NAME}.csv", f"{CANONICAL_NAME}.dict"]
    assert (dst / f"{CANONICAL_NAME}.csv").exists()
    assert (dst / f"{CANONICAL_NAME}.dict").exists()


def test_copy_curve_files_by_name_missing_source(tmp_path):
    res = _copy_curve_files_by_name(tmp_path / "missing", tmp_path, "curve", "curve")

    assert res == []


def test_copy_curve_files_by_name_ignores_unsupported_extensions(tmp_path):
    src = tmp_path / "src"
    dst = tmp_path / "dst"
    dst.mkdir()
    src.mkdir()
    (src / "curve.txt").write_text("x")

    res = _copy_curve_files_by_name(src, dst, "curve", "curve")

    assert res == []


def test_copy_base_curves_files_fail(tmp_path):
    src = tmp_path / "src"
    dst = tmp_path / "dst"

    src.mkdir()
    dst.mkdir()

    res = copy_base_curves_files(src, dst, "test")

    assert res is False


def test_copy_base_curves_files_missing_source_dir(tmp_path):
    res = copy_base_curves_files(tmp_path / "missing", tmp_path, CANONICAL_NAME)

    assert res is False


def test_copy_base_curves_files_canonical_name(tmp_path):
    src = tmp_path / "src"
    dst = tmp_path / "dst"
    dst.mkdir()
    _write_curves_ini(src)
    _write_curve_pair(src, CANONICAL_NAME)

    res = copy_base_curves_files(src, dst, CANONICAL_NAME)

    assert res is True
    assert (dst / f"{CANONICAL_NAME}.csv").exists()
    assert (dst / f"{CANONICAL_NAME}.dict").exists()


def test_copy_base_curves_files_custom_relative_name(tmp_path):
    src = tmp_path / "src"
    dst = tmp_path / "dst"
    dst.mkdir()
    _write_curves_ini(src, "MyCurves.csv")
    _write_curve_pair(src, "MyCurves")

    res = copy_base_curves_files(src, dst, CANONICAL_NAME)

    assert res is True
    assert (dst / f"{CANONICAL_NAME}.csv").exists()
    assert (dst / f"{CANONICAL_NAME}.dict").exists()


def test_copy_base_curves_files_custom_subdirectory(tmp_path):
    src = tmp_path / "src"
    dst = tmp_path / "dst"
    dst.mkdir()
    _write_curves_ini(src, "sub/MyCurves.csv")
    _write_curve_pair(src / "sub", "MyCurves")

    res = copy_base_curves_files(src, dst, CANONICAL_NAME)

    assert res is True
    assert (dst / f"{CANONICAL_NAME}.csv").exists()
    assert (dst / f"{CANONICAL_NAME}.dict").exists()


def test_copy_base_curves_files_custom_absolute_path(tmp_path):
    src = tmp_path / "src"
    dst = tmp_path / "dst"
    other = tmp_path / "other"
    dst.mkdir()
    _write_curves_ini(src, str(other / "MyCurves.csv"))
    _write_curve_pair(other, "MyCurves")

    res = copy_base_curves_files(src, dst, CANONICAL_NAME)

    assert res is True
    assert (dst / f"{CANONICAL_NAME}.csv").exists()
    assert (dst / f"{CANONICAL_NAME}.dict").exists()


def test_copy_base_curves_files_missing_dict(tmp_path, monkeypatch, caplog):
    _patch_dycov_logging(monkeypatch)
    src = tmp_path / "src"
    dst = tmp_path / "dst"
    dst.mkdir()
    _write_curves_ini(src, "MyCurves.csv")
    src.mkdir(exist_ok=True)
    (src / "MyCurves.csv").write_text("time;P\n0;1\n")

    caplog.set_level(logging.WARNING)
    res = copy_base_curves_files(src, dst, CANONICAL_NAME)

    assert res is False
    assert any("'MyCurves.dict'" in record.message for record in caplog.records)
    assert any(f"'{CANONICAL_NAME}.dict'" in record.message for record in caplog.records)


def _write_curves_named_freely(src: Path, mapping: str, csv_dir: Path) -> None:
    """The layout a workbook writes: the dictionary named after the test next to
    CurvesFiles.ini, the curves under the name the tests table gives them."""
    _write_curves_ini(src, mapping)
    csv_dir.mkdir(parents=True, exist_ok=True)
    (csv_dir / "Rise_noFRT.csv").write_text("time;P\n0;1\n")
    (src / f"{CANONICAL_NAME}.dict").write_text("[Curves-Dictionary]\n")


@pytest.mark.parametrize("subdirectory", ["", "sub"])
def test_a_curve_named_freely_takes_the_dictionary_of_its_test(tmp_path, subdirectory):
    """#863: the Excel route names the dictionary after the test and the curves file as the
    workbook does, and the test was left without its curves."""
    src = tmp_path / "src"
    dst = tmp_path / "dst"
    dst.mkdir()
    mapping = f"{subdirectory}/Rise_noFRT.csv" if subdirectory else "Rise_noFRT.csv"
    _write_curves_named_freely(src, mapping, src / subdirectory)

    res = copy_base_curves_files(src, dst, CANONICAL_NAME)

    assert res is True
    assert (dst / f"{CANONICAL_NAME}.csv").exists()
    assert (dst / f"{CANONICAL_NAME}.dict").exists()


def test_two_tests_share_one_recording_each_with_its_dictionary(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    (src / "CurvesFiles.ini").write_text(
        "[Curves-Files]\nPCS.Bm.Rise = shared.csv\nPCS.Bm.Drop = shared.csv\n"
    )
    (src / "shared.csv").write_text("time;P\n0;1\n")
    for test in ("PCS.Bm.Rise", "PCS.Bm.Drop"):
        (src / f"{test}.dict").write_text(f"[Curves-Metadata]\n# {test}\n")

    for test in ("PCS.Bm.Rise", "PCS.Bm.Drop"):
        dst = tmp_path / test
        dst.mkdir()
        assert copy_base_curves_files(src, dst, test) is True
        assert f"# {test}" in (dst / f"{test}.dict").read_text()


def test_the_dictionary_of_the_curve_wins_over_that_of_the_test(tmp_path):
    src = tmp_path / "src"
    dst = tmp_path / "dst"
    dst.mkdir()
    _write_curves_named_freely(src, "Rise_noFRT.csv", src)
    (src / "Rise_noFRT.dict").write_text("[Curves-Dictionary]\n# of the curve\n")

    assert copy_base_curves_files(src, dst, CANONICAL_NAME) is True
    assert "# of the curve" in (dst / f"{CANONICAL_NAME}.dict").read_text()


def _patch_dycov_logging(monkeypatch):
    monkeypatch.setattr(
        "dycov.logging.dycov_logging.get_logger",
        logging.getLogger,
        raising=True,
    )


def _write_curves_source(directory: Path, with_dict: bool = True, dict_stem: str = "curve"):
    directory.mkdir()
    (directory / "CurvesFiles.ini").write_text("[Curves-Files]\n")
    (directory / "curve.csv").write_text("time;P\n0;1\n")
    if with_dict:
        (directory / f"{dict_stem}.dict").write_text("[Curves-Dictionary]\n")


def test_copy_base_curves_files_warns_missing_dict(tmp_path, monkeypatch, caplog):
    _patch_dycov_logging(monkeypatch)
    src = tmp_path / "src"
    dst = tmp_path / "dst"
    dst.mkdir()
    _write_curves_source(src, with_dict=False)

    caplog.set_level(logging.WARNING)
    res = copy_base_curves_files(src, dst, "curve")

    assert res is False
    assert any("'curve.dict'" in record.message for record in caplog.records)


def test_copy_base_curves_files_warns_misnamed_dict(tmp_path, monkeypatch, caplog):
    _patch_dycov_logging(monkeypatch)
    src = tmp_path / "src"
    dst = tmp_path / "dst"
    dst.mkdir()
    _write_curves_source(src, dict_stem="other")

    caplog.set_level(logging.WARNING)
    res = copy_base_curves_files(src, dst, "curve")

    assert res is False
    assert any("'curve.dict'" in record.message for record in caplog.records)


def test_copy_base_curves_files_complete_set_without_warning(tmp_path, monkeypatch, caplog):
    _patch_dycov_logging(monkeypatch)
    src = tmp_path / "src"
    dst = tmp_path / "dst"
    dst.mkdir()
    _write_curves_source(src)

    caplog.set_level(logging.WARNING)
    res = copy_base_curves_files(src, dst, "curve")

    assert res is True
    assert not any(".dict" in record.message for record in caplog.records)


# ---------------------------------------------------------------------------
# Config file
# ---------------------------------------------------------------------------


def test_create_config_file(tmp_path):
    src = tmp_path / "config.ini"
    dst = tmp_path / "out.ini"

    src.write_text("[section]\nvalue=1\nother=2\n")

    create_config_file(src, dst)

    content = dst.read_text()

    assert "[section]" in content
    assert "# other=2" in content


# ---------------------------------------------------------------------------
# Output dir
# ---------------------------------------------------------------------------


def _results_dir(tmp_path):
    results = tmp_path / "out"
    results.mkdir()
    (results / "MARKER.txt").write_text("x")
    return results


@pytest.mark.parametrize("answer", ["y", "yes", "Y", "YES", "Yes", " y", "yes "])
def test_check_output_dir_deletes_on_a_yes(tmp_path, answer):
    results = _results_dir(tmp_path)

    with patch("builtins.input", return_value=answer):
        keep = check_output_dir(results)

    assert keep is False
    assert not results.exists()


@pytest.mark.parametrize("answer", ["n", "no", "", "N", "NO", " n", "n "])
def test_check_output_dir_keeps_on_a_no(tmp_path, answer):
    results = _results_dir(tmp_path)

    with patch("builtins.input", return_value=answer) as prompt:
        keep = check_output_dir(results)

    assert keep is True
    assert (results / "MARKER.txt").is_file()
    assert prompt.call_count == 1


@pytest.mark.parametrize("unexpected", ["non", "q", "nope", "abort", "yy", "si", "1"])
def test_check_output_dir_asks_again_on_an_unexpected_answer(tmp_path, unexpected):
    results = _results_dir(tmp_path)

    with patch("builtins.input", side_effect=[unexpected, "n"]) as prompt:
        keep = check_output_dir(results)

    assert keep is True
    assert (results / "MARKER.txt").is_file()
    assert prompt.call_count == 2


def test_check_output_dir_deletes_on_a_yes_given_after_an_unexpected_answer(tmp_path):
    results = _results_dir(tmp_path)

    with patch("builtins.input", side_effect=["nope", "abort", "y"]) as prompt:
        keep = check_output_dir(results)

    assert keep is False
    assert not results.exists()
    assert prompt.call_count == 3


def test_check_output_dir_keeps_the_directory_when_no_answer_can_be_read(tmp_path):
    results = _results_dir(tmp_path)

    with patch("builtins.input", side_effect=EOFError):
        keep = check_output_dir(results)

    assert keep is True
    assert (results / "MARKER.txt").is_file()


def test_check_output_dir_asks_nothing_for_an_empty_or_missing_directory(tmp_path):
    (tmp_path / "empty").mkdir()

    with patch("builtins.input", side_effect=AssertionError("asked")):
        assert check_output_dir(tmp_path / "empty") is False
        assert check_output_dir(tmp_path / "missing") is False

    assert (tmp_path / "empty").is_dir()


def test_check_output_dir_forced_deletes_without_asking(tmp_path):
    results = _results_dir(tmp_path)

    with patch("builtins.input", side_effect=AssertionError("asked")):
        keep = check_output_dir(results, force_overwrite=True)

    assert keep is False
    assert not results.exists()


def test_check_output_dir_overwrite(tmp_path):
    d = tmp_path / "out"
    d.mkdir()
    (d / "file.txt").write_text("x")

    with patch("builtins.input", return_value="y"):
        res = check_output_dir(d)

    assert res is False


def test_check_output_dir_no_overwrite(tmp_path):
    d = tmp_path / "out"
    d.mkdir()
    (d / "file.txt").write_text("x")

    with patch("builtins.input", return_value="n"):
        res = check_output_dir(d)

    assert res is True


def _given_revision(monkeypatch, revision, base="20240215"):
    """Config is frozen, so the double replaces the method on the class."""
    from dycov.configuration.cfg import Config

    values = {
        ("Global", "templates_path"): "templates/PCS",
        ("DTR", "current"): revision,
        ("DTR", "base"): base,
    }
    monkeypatch.setattr(
        Config, "get_value", lambda self, section, key, default=None: values[(section, key)]
    )


def test_the_delta_of_a_revision_mirrors_the_templates(monkeypatch, tmp_path):
    from dycov.files import manage_files

    _given_revision(monkeypatch, "20250801")
    shipped = tmp_path / "templates" / "reports" / "PPM" / "PCS_RTE-I6"
    delta = tmp_path / "templates" / "revisions" / "20250801" / "reports" / "PPM" / "PCS_RTE-I6"
    delta.mkdir(parents=True)

    assert manage_files.dtr_delta_path(shipped) == delta


def test_a_revision_that_writes_no_delta_of_a_directory_has_none(monkeypatch, tmp_path):
    from dycov.files import manage_files

    _given_revision(monkeypatch, "20250801")

    assert (
        manage_files.dtr_delta_path(tmp_path / "templates" / "PCS" / "SM" / "PCS_RTE-I6") is None
    )


def test_a_path_outside_the_templates_has_no_delta(monkeypatch, tmp_path):
    from dycov.files import manage_files

    _given_revision(monkeypatch, "20250801")

    assert manage_files.dtr_delta_path(tmp_path / "model_lib" / "Omega") is None


def test_the_base_revision_has_no_delta_directory(monkeypatch, tmp_path):
    """The base is the catalogue itself, so nothing looks for a delta of it."""
    from dycov.files import manage_files

    _given_revision(monkeypatch, "20240215")
    delta = tmp_path / "templates" / "revisions" / "20240215" / "PCS" / "SM" / "PCS_RTE-I6"
    delta.mkdir(parents=True)

    assert (
        manage_files.dtr_delta_path(tmp_path / "templates" / "PCS" / "SM" / "PCS_RTE-I6") is None
    )


def _results_with_curves() -> dict:
    curves = pd.DataFrame({"time": [0.0, 0.001], "BusPDR_BUS_Voltage": [1.0, 0.99]})
    return {
        "compliance": True,
        "curves": curves,
        "reference_curves": curves * 2,
        "curves_error": {"before": 0.0},
    }


def test_the_curves_of_a_test_wait_on_disk_until_its_report_takes_them_back(tmp_path):
    results = _results_with_curves()

    set_aside = set_curves_aside(results, tmp_path)

    assert set(set_aside) == {"compliance", "curves_set_aside"}
    assert set_aside["curves_set_aside"].exists()

    taken_back = take_curves_back(set_aside)

    assert not set_aside["curves_set_aside"].exists()
    assert set(taken_back) == {"compliance", "curves", "reference_curves"}
    pd.testing.assert_frame_equal(taken_back["curves"], results["curves"])
    pd.testing.assert_frame_equal(taken_back["reference_curves"], results["reference_curves"])


def test_a_test_without_curves_keeps_its_results_as_they_are(tmp_path):
    failed = {"compliance": False, "curves": None}

    assert set_curves_aside(failed, tmp_path) is failed
    assert take_curves_back(failed) is failed
    assert not list(tmp_path.iterdir())


def test_the_curves_no_report_took_back_are_discarded(tmp_path):
    first, second = tmp_path / "Bench" / "OC1", tmp_path / "Bench" / "OC2"
    first.mkdir(parents=True)
    second.mkdir()
    take_curves_back(set_curves_aside(_results_with_curves(), first))
    set_curves_aside(_results_with_curves(), second)

    discard_curves_set_aside(tmp_path)

    assert not list(first.iterdir())
    assert not list(second.iterdir())


def test_copy_latex_files_prefixes_the_templates_and_lets_the_source_replace_a_resource(
    tmp_path,
):
    source = tmp_path / "templates"
    source.mkdir()
    (source / "report.Benchmark.OC.tex").write_text("template")
    (source / "commonz3.tex").write_text("common")
    (source / "TSO_logo.pdf").write_text("user logo")
    target = tmp_path / "Latex"
    target.mkdir()

    copy_latex_files([source], target, "Producer")

    assert (target / "Producer.report.Benchmark.OC.tex").read_text() == "template"
    assert (target / "commonz3.tex").read_text() == "common"
    assert (target / "TSO_logo.pdf").read_text() == "user logo"
    assert (target / "fig_placeholder.pdf").exists()


def _user_report_templates(monkeypatch, tmp_path) -> Path:
    from dycov.configuration.cfg import Config

    monkeypatch.setattr(Config, "get_config_dir", lambda self: tmp_path / "user")
    root = tmp_path / "user" / "templates" / "reports"
    root.mkdir(parents=True)
    return root


@pytest.mark.parametrize("in_the_pcs", [False, True])
def test_copy_latex_files_takes_a_resource_the_user_left_at_the_root_of_the_report_templates(
    monkeypatch, tmp_path, in_the_pcs
):
    from dycov.files import manage_files

    (_user_report_templates(monkeypatch, tmp_path) / "TSO_logo.pdf").write_text("user logo")
    source = tmp_path / "templates"
    source.mkdir()
    if in_the_pcs:
        (source / "TSO_logo.pdf").write_text("logo of the PCS")
    target = tmp_path / "Latex"
    target.mkdir()

    copy_latex_files([source], target, "Producer")

    logo = "logo of the PCS" if in_the_pcs else "user logo"
    assert (target / "TSO_logo.pdf").read_text() == logo
    shipped = Path(manage_files.__file__).resolve().parent.parent / "templates" / "reports"
    placeholder = (target / "fig_placeholder.pdf").read_bytes()
    assert placeholder == (shipped / "fig_placeholder.pdf").read_bytes()


def test_leave_latex_assets_takes_a_resource_the_user_left_at_the_root_of_the_report_templates(
    monkeypatch, tmp_path
):
    from dycov.files import manage_files

    (_user_report_templates(monkeypatch, tmp_path) / "TSO_logo.pdf").write_text("user logo")
    target = tmp_path / "Latex"
    target.mkdir()

    manage_files.leave_latex_assets(target)

    assert (target / "TSO_logo.pdf").read_text() == "user logo"


def _user_pcs_templates(root: Path, files: dict) -> None:
    for relative, text in files.items():
        (root / relative).parent.mkdir(parents=True, exist_ok=True)
        (root / relative).write_text(text)


def test_user_shared_latex_files_takes_each_from_the_first_pcs_by_name_that_holds_it(tmp_path):
    from dycov.files.manage_files import user_shared_latex_files

    _user_pcs_templates(
        tmp_path,
        {
            "PCS_B/commonz3.tex": "B",
            "PCS_B/circuit_GridV.tikz": "B",
            "PCS_B/TSO_logo.pdf": "B",
            "PCS_B/report.Benchmark.OC.tex": "B",
            "PCS_B/Makefile": "B",
            "PCS_B/README.md": "B",
            "PCS_B/.DS_Store": "B",
            "PCS_A/commonz3.tex": "A",
            "PCS_A/Makefile": "A",
            ".DummySample/commonDummy.tex": "sample",
        },
    )

    shared = user_shared_latex_files(tmp_path)

    assert shared == {
        "commonz3.tex": tmp_path / "PCS_A" / "commonz3.tex",
        "circuit_GridV.tikz": tmp_path / "PCS_B" / "circuit_GridV.tikz",
        "TSO_logo.pdf": tmp_path / "PCS_B" / "TSO_logo.pdf",
    }
    assert user_shared_latex_files(tmp_path / "none") == {}


def test_differing_user_shared_latex_files_names_the_copies_that_differ(tmp_path):
    from dycov.files.manage_files import differing_user_shared_latex_files

    _user_pcs_templates(
        tmp_path,
        {
            "PCS_A/commonz3.tex": "A",
            "PCS_B/commonz3.tex": "B",
            "PCS_C/commonz3.tex": "A",
            "PCS_A/circuit_GridV.tikz": "same",
            "PCS_B/circuit_GridV.tikz": "same",
        },
    )

    assert differing_user_shared_latex_files(tmp_path) == {
        "commonz3.tex": [tmp_path / "PCS_A" / "commonz3.tex", tmp_path / "PCS_B" / "commonz3.tex"]
    }


def test_copy_latex_files_copies_the_shared_files_of_the_user_in_place_of_the_shipped_ones(
    tmp_path,
):
    source = tmp_path / "templates"
    _user_pcs_templates(
        source,
        {
            "report.Benchmark.OC.tex": "template",
            "commonz3.tex": "shipped",
            "circuit.tikz": "shipped",
        },
    )
    _user_pcs_templates(tmp_path / "user", {"commonz3.tex": "user", "TSO_logo.pdf": "user logo"})
    target = tmp_path / "Latex"
    target.mkdir()

    copy_latex_files(
        [source],
        target,
        "Producer",
        {name: tmp_path / "user" / name for name in ("commonz3.tex", "TSO_logo.pdf")},
    )

    assert (target / "Producer.report.Benchmark.OC.tex").read_text() == "template"
    assert (target / "commonz3.tex").read_text() == "user"
    assert (target / "circuit.tikz").read_text() == "shipped"
    assert (target / "TSO_logo.pdf").read_text() == "user logo"


def test_every_pcs_ships_the_same_copy_of_each_file_the_report_shares_among_them():
    from dycov.files.manage_files import _LATEX_ASSETS, _is_shared_report_file

    templates = Path(__file__).resolve().parents[3] / "src" / "dycov" / "templates"
    deltas = [None, *sorted((templates / "revisions").glob("*/reports"))]
    sim_types = sorted(
        path.relative_to(templates / "reports")
        for path in (templates / "reports").glob("*/*")
        if path.is_dir() and not path.name.startswith(("_", "."))
    )
    assert sim_types
    for sim_type in sim_types:
        for delta in deltas:
            layers = [templates / "reports" / sim_type]
            if delta is not None:
                layers.append(delta / sim_type)
            pcs_names = {
                pcs_dir.name
                for layer in layers
                if layer.is_dir()
                for pcs_dir in layer.iterdir()
                if pcs_dir.is_dir() and not pcs_dir.name.startswith(("_", "."))
            }
            contents = {asset.name: {asset.read_bytes()} for asset in _LATEX_ASSETS}
            for pcs_name in pcs_names:
                files = {}
                for layer in layers:
                    if (layer / pcs_name).is_dir():
                        files.update({file.name: file for file in (layer / pcs_name).iterdir()})
                for name, file in files.items():
                    if _is_shared_report_file(file):
                        contents.setdefault(name, set()).add(file.read_bytes())

            differing = sorted(name for name, texts in contents.items() if len(texts) > 1)
            assert not differing, (sim_type, delta, differing)


def _latex_layers(tmp_path, content: dict) -> list:
    layers = []
    for name, files in content.items():
        layer = tmp_path / name
        layer.mkdir()
        for file, text in files.items():
            (layer / file).write_text(text)
        layers.append(layer)
    return layers


def test_a_latex_file_of_a_later_layer_replaces_the_one_of_an_earlier_layer(tmp_path):
    layers = _latex_layers(
        tmp_path,
        {
            "tool": {"commonz1.tex": "tool", "circuit_z1_fault.tikz": "tool", "x.tex": "tool"},
            "revision": {"circuit_z1_fault.tikz": "revision"},
            "user": {"commonz1.tex": "user"},
        },
    )
    target = tmp_path / "Latex"
    target.mkdir()

    copy_latex_files(layers, target, "Producer")

    assert (target / "commonz1.tex").read_text() == "user"
    assert (target / "circuit_z1_fault.tikz").read_text() == "revision"
    assert (target / "Producer.x.tex").read_text() == "tool"


def test_each_latex_file_is_written_aside_and_moved_into_place_once(tmp_path, monkeypatch):
    """#849: a report never reads a file another one is writing, nor the file of a layer it is
    about to replace."""
    layers = _latex_layers(
        tmp_path,
        {"tool": {"commonz1.tex": "tool"}, "user": {"commonz1.tex": "user"}},
    )
    target = tmp_path / "Latex"
    target.mkdir()
    destinations = []
    copy = shutil.copy

    def recording_copy(source, destination):
        destinations.append(Path(destination))
        return copy(source, destination)

    monkeypatch.setattr(shutil, "copy", recording_copy)

    copy_latex_files(layers, target, "Producer")

    names = sorted(path.name for path in target.iterdir())
    assert names == ["TSO_logo.pdf", "commonz1.tex", "fig_placeholder.pdf"] + [
        "step_response_characteristics.png"
    ]
    assert len(destinations) == len(names)
    assert not {destination.name for destination in destinations} & set(names)
    assert all(destination.parent == target for destination in destinations)


def test_reports_copying_the_same_templates_at_once_never_show_a_partial_one(tmp_path):
    """#849: the shared templates are read back while other reports copy them."""
    user_text = "user " * 200_000
    layers = _latex_layers(
        tmp_path,
        {
            "tool": {"commonz1.tex": "tool " * 200_000},
            "user": {"commonz1.tex": user_text},
        },
    )
    target = tmp_path / "Latex"
    target.mkdir()
    shared = target / "commonz1.tex"
    copying = threading.Event()
    seen = set()

    def read_while_copying():
        while not copying.is_set():
            if shared.exists():
                seen.add(shared.read_text())

    reader = threading.Thread(target=read_while_copying)
    reader.start()
    for _ in range(5):
        writers = [
            threading.Thread(target=copy_latex_files, args=(layers, target, f"Producer{n}"))
            for n in range(4)
        ]
        for writer in writers:
            writer.start()
        for writer in writers:
            writer.join()
    copying.set()
    reader.join()

    assert seen <= {user_text}
    assert shared.read_text() == user_text
    assert not [path for path in target.iterdir() if path.name.startswith(".")]
