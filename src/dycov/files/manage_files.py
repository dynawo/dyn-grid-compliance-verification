#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# (c) 2023/24 RTE
# Developed by Grupo AIA
#     marinjl@aia.es
#     omsg@aia.es
#     demiguelm@aia.es
#

import configparser
import os
import re
import shutil
import subprocess
import tempfile
from collections import namedtuple
from pathlib import Path
from typing import Iterable, Set

import pandas as pd

import dycov
from dycov.configuration import cfg
from dycov.configuration.cfg import config
from dycov.core.global_variables import CASE_SEPARATOR
from dycov.logging import dycov_logging

ModelFiles = namedtuple("ModelFiles", ["model_path", "omega_path", "pcs_path", "benchmark"])
ProducerFiles = namedtuple("ProducerFiles", ["producer_dyd", "producer_par"])
_PKG_ROOT = Path(dycov.__file__).resolve().parent
_LATEX_ASSETS = [
    _PKG_ROOT / "templates/reports/step_response_characteristics.png",
    _PKG_ROOT / "templates/reports/TSO_logo.pdf",
    _PKG_ROOT / "templates/reports/fig_placeholder.pdf",
]
_REPORT_FILE_SUFFIXES = (".tex", ".tikz", ".pdf", ".png", ".jpg", ".jpeg")
CURVES_SET_ASIDE_FILE = "curves_set_aside.pkl"
_CURVES_FOR_THE_REPORT = ("curves", "reference_curves")
_CURVES_FOR_NO_ONE = ("curves_error",)


def get_dynawo_version(launcher_dwo: Path) -> str:
    """
    Return the version of the Dynawo launcher.

    Parameters
    ----------
    launcher_dwo : Path
        Path to the Dynawo launcher executable.

    Returns
    -------
    str
        The version string of the Dynawo launcher, or "not found" if it cannot be determined.
    """
    try:
        result = subprocess.run(
            [launcher_dwo, "version"],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0 or not result.stdout:
            return "not found"

        # Usually the first line contains the version info
        first_line = result.stdout.splitlines()[0]
        return first_line.strip()

    except FileNotFoundError:
        return "not found"
    except Exception:
        return "unknown"


def get_latex_version() -> str:
    """
    Return the LaTeX version available in the system.

    This function queries the pdflatex executable, which is expected
    to be present if LaTeX is installed.

    Returns
    -------
    str
        The LaTeX version string, or "not found" if pdflatex is not available.
    """
    try:
        result = subprocess.run(
            ["pdflatex", "--version"],
            capture_output=True,
            text=True,
            check=False,
        )

        if result.returncode != 0 or not result.stdout:
            return "not found"

        # Usually the first line contains the version info
        first_line = result.stdout.splitlines()[0]
        return first_line.strip()

    except FileNotFoundError:
        return "not found"
    except Exception:
        return "unknown"


def get_uv_version() -> str:
    """
    Return the uv version available in the system.

    Returns
    -------
    str
        The uv version string, or "not found" if uv is not available.
    """
    try:
        result = subprocess.run(
            ["uv", "--version"],
            capture_output=True,
            text=True,
            check=False,
        )

        if result.returncode != 0:
            return "not found"

        return result.stdout.strip()

    except FileNotFoundError:
        return "not found"
    except Exception:
        return "unknown"


def should_copy(file: Path, extra_excludes: Iterable[re.Pattern] = ()) -> bool:
    """Checks if a file should be copied based on exclusion patterns.

    Parameters
    ----------
    file : Path
        File to evaluate
    extra_excludes : Iterable[re.Pattern], optional
        Additional regex patterns to exclude

    Returns
    -------
    bool
        True if the file should be copied, False otherwise
    """
    return file.is_file() and not any(p.match(str(file)) for p in extra_excludes)


def copy_file(source: Path, target: Path) -> None:
    """Copy from source to target.

    Parameters
    ----------
    source : Path
        Path to the file to copy
    target : Path
        Path where the copy of the file is created
    """
    dycov_logging.get_logger("Manage files").debug(f"Copying {source} to {target}")
    shutil.copy(source, target)


def copy_file_atomically(source: Path, target: Path) -> None:
    """Copy source to target through a copy of its own beside target, moved into place once
    whole, so whoever reads target meanwhile finds the former file or the new one, never one
    half written.

    Parameters
    ----------
    source : Path
        Path to the file to copy
    target : Path
        Path of the copy, in a directory that exists
    """
    with tempfile.NamedTemporaryFile(
        dir=target.parent, prefix=f".{target.name}.", delete=False
    ) as copy:
        copy_path = Path(copy.name)
    try:
        shutil.copy(source, copy_path)
        os.replace(copy_path, target)
    except BaseException:
        copy_path.unlink(missing_ok=True)
        raise


def rename_path(source: Path, target: Path) -> None:
    """Rename a file or directory from source to target.

    Parameters
    ----------
    source : Path
        Path to the file or directory to rename.
    target : Path
        New path for the file or directory.
    """
    if target.is_dir() and target.exists():
        shutil.rmtree(target)
    shutil.move(source, target)


def create_dir(path: Path, clean_first: bool = True, all_permissions: bool = False) -> None:
    """Create a directory at the specified path.

    Parameters
    ----------
    path : Path
        Directory path to create.
    clean_first : bool, optional
        If True, remove existing directory before creating (default is True).
    all_permissions : bool, optional
        If True, set permissions to 777 for the created directory (default is False).
    """
    if path.exists() and clean_first:
        shutil.rmtree(path)
    elif path.exists():
        return
    path.mkdir(parents=True, exist_ok=True)
    if all_permissions:
        path.chmod(0o777)


def remove_dir(path: Path) -> None:
    """Remove a directory and all its contents.

    Parameters
    ----------
    path : Path
        Directory path to remove.
    """
    if path.exists():
        shutil.rmtree(path)


def list_directories(source_path: Path) -> Set[str]:
    """List all non-hidden directories in the given path.

    Parameters
    ----------
    source_path : Path
        Path to search for directories.

    Returns
    -------
    Set[str]
        Set of directory names excluding hidden ones.
    """
    exclude_hidden = re.compile(r"^\.")
    return {
        entry.name
        for entry in source_path.iterdir()
        if entry.is_dir() and not exclude_hidden.match(entry.name)
    }


def check_output_dir(path: Path, force_overwrite: bool = False) -> bool:
    """Check if an output directory exists and handle overwrite confirmation.

    Parameters
    ----------
    path : Path
        Path to the output directory.
    force_overwrite : bool, optional
        If True, overwrite without asking (default is False).

    Returns
    -------
    bool
        True if the directory should NOT be overwritten, False otherwise.
    """
    if path.exists() and next(path.iterdir(), None):
        if not force_overwrite and not _confirms_overwrite():
            return True
        shutil.rmtree(path)
    return False


def _confirms_overwrite() -> bool:
    """Asks until the answer is a yes or a no; no answer at all keeps the results."""
    while True:
        try:
            option = input("Do you want to overwrite the results directory? (y/[N]) ")
        except EOFError:
            return False
        option = option.strip().lower()
        if option in ("y", "yes"):
            return True
        if option in ("n", "no", ""):
            return False
        print("Please answer y or n.")


def copy_from_path(source: Path, target: Path, extra_excludes: Iterable[re.Pattern] = ()) -> None:
    """Copy files from source to target, applying exclusion patterns.

    Parameters
    ----------
    source : Path
        Source file or directory.
    target : Path
        Destination directory.
    extra_excludes : Iterable[re.Pattern], optional
        Regex patterns for files to exclude.
    """
    if source.is_file():
        copy_file(source, target)
        return
    if not source.exists():
        return
    for file in source.iterdir():
        if should_copy(file, extra_excludes):
            copy_file(file, target / (file.stem + file.suffix.lower()))


def copy_directory(
    source: Path,
    target: Path,
    subpath: str = None,
    clean_init: bool = False,
    dirs_exist_ok: bool = False,
) -> None:
    """Copy a directory tree from source to target.

    Parameters
    ----------
    source : Path
        Source directory.
    target : Path
        Destination directory.
    subpath : str, optional
        Subdirectory to copy (default is None).
    clean_init : bool, optional
        If True, remove __init__.py and __pycache__ after copy (default is False).
    dirs_exist_ok : bool, optional
        If True, allow existing directories (default is False).
    """
    src = source / subpath if subpath else source
    dst = target / subpath if subpath else target
    shutil.copytree(src, dst, dirs_exist_ok=dirs_exist_ok)
    if clean_init:
        for file in dst.glob("**/__init__.py"):
            file.unlink()
        for cache_dir in dst.glob("**/__pycache__"):
            shutil.rmtree(cache_dir)


def clone_as_subdirectory(source_path: Path, name: str) -> Path:
    """Clone a directory as a subdirectory, excluding CSV files.

    Parameters
    ----------
    source_path : Path
        Source directory.
    name : str
        Name of the new subdirectory.

    Returns
    -------
    Path
        Path to the created subdirectory.
    """
    created_path = source_path / name
    create_dir(created_path)
    exclude_csv = [re.compile(r".*\.[cC][sS][vV]$")]
    copy_from_path(source_path, created_path, extra_excludes=exclude_csv)
    return created_path


def dtr_delta_path(path: Path) -> Path:
    """The same directory inside the delta of the selected revision of the DTR, if it has one.

    A revision keeps its whole delta in a directory of its own, which mirrors the shipped
    templates, so the delta of ``templates/<kind>/<rest>`` is
    ``templates/revisions/<revision>/<kind>/<rest>``.

    Parameters
    ----------
    path : Path
        Directory of the shipped templates.

    Returns
    -------
    Path
        The directory of the delta, or None when the revision does not write one.
    """
    revision = config.get_value("DTR", "current")
    if cfg.is_base_revision(revision):
        return None

    templates = Path(config.get_value("Global", "templates_path")).parts[0]
    parts = path.parts
    if templates not in parts:
        return None

    index = parts.index(templates)
    delta = Path(*parts[:index], templates, "revisions", revision, *parts[index + 1 :])
    return delta if delta.is_dir() else None


def copy_base_case_files(
    model_files: ModelFiles, producer_files: ProducerFiles, target_path: Path
) -> None:
    """Copy base case files for models and producers to target directory.

    Parameters
    ----------
    model_files : ModelFiles
        Named tuple containing model-related paths.
    producer_files : ProducerFiles
        Named tuple containing producer-related files.
    target_path : Path
        Destination directory.
    """
    # Context-specific exclusions
    exclude_patterns = [
        re.compile(r".*__init__.py"),
        re.compile(r".*__pycache__.*"),
        re.compile(r".*\.[iI][nN][iI]$"),
        re.compile(r".*\.[cC][rR][vV]$"),
    ]
    copy_from_path(model_files.model_path, target_path)
    copy_from_path(model_files.omega_path, target_path)
    copy_from_path(model_files.pcs_path, target_path, extra_excludes=exclude_patterns)
    benchmark_path = model_files.pcs_path / model_files.benchmark
    if benchmark_path.exists():
        copy_from_path(benchmark_path, target_path, extra_excludes=exclude_patterns)
    copy_from_path(
        model_files.model_path.parent.parent, target_path, extra_excludes=exclude_patterns
    )
    _copy_pcs_delta_files(model_files, target_path, exclude_patterns)
    for file in [producer_files.producer_dyd, producer_files.producer_par]:
        copy_file(file, target_path / (file.stem + file.suffix.lower()))
    _copy_producer_tables(producer_files.producer_par.parent, target_path)


def _copy_producer_tables(producer_path: Path, target_path: Path) -> None:
    """Copy the table files of the producer model, which its PAR reaches by name.

    A parameter such as the ride-through protection's ``lhvrt_TablesFile`` names a file, and
    Dynawo looks for it next to the inputs, so it travels with the DYD and the PAR.
    """
    for file in sorted(producer_path.glob("*.[tT][xX][tT]")):
        copy_file(file, target_path / (file.stem + file.suffix.lower()))


def _curve_files(source_path: Path, base_name: str) -> list[Path]:
    """The files of a curve, which share its base name."""
    if not source_path.exists():
        return []

    supported_exts = {".csv", ".exp", ".cff", ".dat", ".cfg", ".dict"}
    return [
        file
        for file in source_path.iterdir()
        if file.is_file()
        and file.stem.lower() == base_name.lower()
        and file.suffix.lower() in supported_exts
    ]


def dictionary_of(source_path: Path, base_name: str) -> Path | None:
    """The dictionary of the curve *base_name* in *source_path*, whatever the case of its name."""
    return next(
        (file for file in _curve_files(source_path, base_name) if file.suffix.lower() == ".dict"),
        None,
    )


def curve_source(curves_dir: Path, prefix_name: str) -> tuple[Path, str]:
    """The directory and the base name of the curve of a test, which the [Curves-Files]
    section of CurvesFiles.ini may give another name and place (relative or absolute)."""
    curves_cfg = configparser.ConfigParser(inline_comment_prefixes=("#",))
    curves_cfg.read(curves_dir / "CurvesFiles.ini")
    curves_filename = curves_cfg.get("Curves-Files", prefix_name, fallback=None)
    if not curves_filename:
        return curves_dir, prefix_name

    main_file = Path(curves_filename)
    if main_file.is_absolute():
        return main_file.parent, main_file.stem
    return curves_dir / main_file.parent, main_file.stem


def _copy_curve_files_by_name(
    source_path: Path, target_path: Path, base_name: str, target_stem: str
) -> list[str]:
    """Copy curve files by base name, renamed to target_stem, and return the copied names."""
    copied_files: list[str] = []

    try:
        for file in _curve_files(source_path, base_name):
            target_name = f"{target_stem}{file.suffix.lower()}"
            copy_file(file, target_path / target_name)
            copied_files.append(target_name)

        return copied_files
    except OSError:
        return []


def _has_dictionary(copied_files: list[str]) -> bool:
    return any(name.endswith(".dict") for name in copied_files)


def _copy_test_dictionary(curves_dir: Path, target_path: Path, prefix_name: str) -> list[str]:
    """The dictionary named after the test, which is how a workbook writes it whatever the name
    of its curves file, so that several tests may share one recording."""
    dictionary = dictionary_of(curves_dir, prefix_name)
    if dictionary is None:
        return []
    copy_file(dictionary, target_path / f"{prefix_name}.dict")
    return [f"{prefix_name}.dict"]


def copy_base_curves_files(source_path: Path, target_path: Path, prefix_name: str) -> bool:
    """Copy all files that compose a curve from source to target.

    The function looks for the curve files and copies:
        - CurvesFiles.ini
        - The curve files (.csv, .cfg, .dat, etc.)
        - The associated dictionary file (.dict) - Mandatory for all curve types

    A curve renamed through the [Curves-Files] section (relative or absolute path) is
    copied under prefix_name, the canonical test name every downstream lookup uses. Its
    dictionary is the one of its own name or, without one, the one of the test's name next
    to CurvesFiles.ini.

    Parameters
    ----------
    source_path : Path
        Directory containing the curve files.
    target_path : Path
        Destination directory where the files will be copied.
    prefix_name : str
        Prefix used to identify the curve (e.g. 'BaseLoad', 'PVProfile', etc.).

    Returns
    -------
    bool
        True if **all** files that compose the curve were successfully copied
        (main curve file + associated .dict file).
        Returns False if any essential file is missing or if an error occurs.
    """
    curves_dir = source_path
    if not curves_dir.exists():
        return False

    try:
        ini_file = curves_dir / "CurvesFiles.ini"
        if not ini_file.exists():
            return False

        copy_file(ini_file, target_path)

        base_source_path, base_name = curve_source(curves_dir, prefix_name)
        copied_files = _copy_curve_files_by_name(
            base_source_path, target_path, base_name, prefix_name
        )
        if copied_files and not _has_dictionary(copied_files):
            copied_files += _copy_test_dictionary(curves_dir, target_path, prefix_name)

        has_dict_file = _has_dictionary(copied_files)
        if copied_files and not has_dict_file:
            test_dictionary = (
                f" nor '{prefix_name}.dict' in '{curves_dir}'"
                if (base_source_path, base_name.lower()) != (curves_dir, prefix_name.lower())
                else ""
            )
            dycov_logging.get_logger("Manage files").warning(
                f"Expected curve dictionary '{base_name}.dict' not found in "
                f"'{base_source_path}'{test_dictionary}, the test runs as if it had no curves"
            )

        return len(copied_files) >= 2 and has_dict_file

    except OSError:
        dycov_logging.get_logger("Manage files").warning(
            "The supplied curves set has not been updated"
        )
        return False


def _copy_pcs_delta_files(
    model_files: "ModelFiles", target_path: Path, exclude_patterns: list
) -> None:
    """Copies what the selected revision of the DTR writes differently for this PCS.

    It runs after the shipped files, so a file of the revision replaces the shipped one of
    the same name, such as a voltage table whose levels the revision moved.
    """
    delta_path = dtr_delta_path(model_files.pcs_path)
    if delta_path is None:
        return

    copy_from_path(delta_path, target_path, extra_excludes=exclude_patterns)
    benchmark_path = delta_path / model_files.benchmark
    if benchmark_path.exists():
        copy_from_path(benchmark_path, target_path, extra_excludes=exclude_patterns)


def set_curves_aside(results: dict, working_oc_dir: Path) -> dict:
    """The results of a test without its curves, which wait in a file of its working directory
    until the report draws them, so that a PCS of many tests holds the curves of none in memory.

    Parameters
    ----------
    results: dict
        Results of the test, its curves included.
    working_oc_dir: Path
        Working directory of the test.

    Returns
    -------
    dict
        The results without the curves, and the file that holds them.
    """
    if results.get("curves") is None:
        return results
    path = working_oc_dir / CURVES_SET_ASIDE_FILE
    pd.to_pickle({key: results[key] for key in _CURVES_FOR_THE_REPORT if key in results}, path)
    left_out = _CURVES_FOR_THE_REPORT + _CURVES_FOR_NO_ONE
    return {key: value for key, value in results.items() if key not in left_out} | {
        "curves_set_aside": path
    }


def take_curves_back(results: dict) -> dict:
    """The results of a test with the curves set aside for its report, whose file goes.

    Parameters
    ----------
    results: dict
        Results of the test, as `set_curves_aside` left them.

    Returns
    -------
    dict
        The results with their curves.
    """
    path = results.get("curves_set_aside")
    if path is None:
        return results
    curves = pd.read_pickle(path)
    path.unlink()
    return {key: value for key, value in results.items() if key != "curves_set_aside"} | curves


def discard_curves_set_aside(pcs_working_dir: Path) -> None:
    """Removes the curves set aside that no report took back, however the validation of the PCS
    ended, so that none reaches the results.

    Parameters
    ----------
    pcs_working_dir: Path
        Working directory of the PCS, which holds those of its tests.
    """
    for path in pcs_working_dir.rglob(CURVES_SET_ASIDE_FILE):
        path.unlink()


def _latex_assets() -> list:
    """The resources every report uses, each one the user's when the root of the user's report
    templates holds a file of its name."""
    user_root = config.get_config_dir() / config.get_value("Global", "latex_templates_path")
    return [
        user_root / asset.name if (user_root / asset.name).is_file() else asset
        for asset in _LATEX_ASSETS
    ]


def _is_shared_latex_file(name: str) -> bool:
    """The pages of several PCS, units or producers share a file of the report under its own
    name: every one but the templates of the pages of a producer, which take its prefix."""
    return not re.match(r".*\.tex", name) or bool(re.match(r"common*", name))


def _is_shared_report_file(file: Path) -> bool:
    """A file the report reads, a LaTeX source or a figure, that the pages of several PCS share:
    a Makefile, a README or a hidden file beside the templates is no part of the report."""
    return file.suffix in _REPORT_FILE_SUFFIXES and _is_shared_latex_file(file.name)


def _user_shared_copies(user_templates: Path) -> dict:
    """Every copy of each shared file of the report that the directories of the PCS of the
    user's report templates hold, the copy of the first PCS by name first."""
    copies = {}
    if not user_templates.is_dir():
        return copies
    pcs_dirs = sorted(
        path
        for path in user_templates.iterdir()
        if path.is_dir() and not path.name.startswith(".")
    )
    for pcs_dir in pcs_dirs:
        for file in sorted(pcs_dir.iterdir()):
            if file.is_file() and _is_shared_report_file(file):
                copies.setdefault(file.name, []).append(file)
    return copies


def user_shared_latex_files(user_templates: Path) -> dict:
    """The files of the user's report templates that the pages of several PCS share, by name.

    The report is compiled in one folder, so each one replaces the shipped file of its name for
    every PCS, whichever PCS directory holds it: the copy of the first PCS by name, when several
    do.

    Parameters
    ----------
    user_templates : Path
        Directory of the user's report templates of one kind of verification and installation,
        which holds a directory per PCS.

    Returns
    -------
    dict
        The file that the report takes for each shared name.
    """
    return {name: copies[0] for name, copies in _user_shared_copies(user_templates).items()}


def differing_user_shared_latex_files(user_templates: Path) -> dict:
    """The shared files that the directories of several PCS of the user's report templates hold
    with different contents.

    Parameters
    ----------
    user_templates : Path
        Directory of the user's report templates of one kind of verification and installation.

    Returns
    -------
    dict
        For each such name, the copy the report takes and then the copies that differ from it.
    """
    differing = {}
    for name, copies in _user_shared_copies(user_templates).items():
        others = [copy for copy in copies[1:] if copy.read_bytes() != copies[0].read_bytes()]
        if others:
            differing[name] = [copies[0], *others]
    return differing


def _latex_name(file: Path, prefix_name: str) -> str:
    """The name a LaTeX file takes in the directory of the report: a template of the pages of a
    producer takes its prefix, the files its pages share keep their own."""
    if _is_shared_latex_file(file.name):
        return file.name
    return f"{prefix_name}.{file.name}"


def copy_latex_files(
    layers: list, target: Path, prefix_name: str, user_shared: dict | None = None
) -> None:
    """Copy the LaTeX files of a PCS, and the resources every report uses, to the directory the
    report is compiled in.

    A file of a layer replaces the file of the same name of the layers before it, and of the
    resources, the ones the user leaves at the root of the report templates included
    (``_latex_assets``), so each file is copied once, from the last layer that has it. A shared
    file of the user replaces the one of its name, of a layer or a resource, so the report of
    every PCS copies the same one. The reports of several PCS, units or producers may be
    prepared at the same time in that directory and read back what they copy, so each file is
    moved into place once whole (``copy_file_atomically``): none of them reads a file half
    written, and the reports of a PCS, which copy the same layers, never put the file of an
    earlier layer back over a later one.

    Parameters
    ----------
    layers : list
        Directories containing LaTeX files, the shipped ones first.
    target : Path
        Destination directory.
    prefix_name : str
        Prefix for LaTeX file names.
    user_shared : dict, optional
        The shared files of the user, by name (``user_shared_latex_files``).
    """
    files = {asset.name: asset for asset in _latex_assets()}
    for layer in layers:
        for file in layer.iterdir():
            files[_latex_name(file, prefix_name)] = file
    files.update({name: file for name, file in (user_shared or {}).items() if name in files})
    for name, source in files.items():
        dycov_logging.get_logger("Manage files").debug(f"Copying {source} to {target / name}")
        copy_file_atomically(source, target / name)


def create_config_file(config_file: Path, target_file: Path) -> None:
    """Create a configuration file by commenting non-essential lines.

    Parameters
    ----------
    config_file : Path
        Source configuration file.
    target_file : Path
        Destination configuration file.
    """
    with open(config_file, "r") as input_file, open(target_file, "w") as output_file:
        for line in input_file:
            if (
                line.startswith("[")
                or len(line) == 1
                or line.startswith(("version = ", "type = "))
            ):
                output_file.write(line)
            else:
                output_file.write("# " + line)


def move_report(source: Path, target: Path, report_name: str) -> bool:
    """Move a report file (PDF or log) from source to target.

    Parameters
    ----------
    source : Path
        Directory containing the report.
    target : Path
        Destination directory.
    report_name : str
        Name of the report (used to derive file name).

    Returns
    -------
    bool
        True if PDF report was moved, False otherwise.
    """
    pdf_file = source / (report_name.split(CASE_SEPARATOR)[0] + ".pdf")
    dycov_logging.get_logger("Manage files").debug(f"Moving report {pdf_file} to {target}")
    if not pdf_file.exists():
        copy_file(source / (report_name.split(CASE_SEPARATOR)[0] + ".log"), target)
        return False
    copy_file(pdf_file, target)
    return True


def leave_latex_assets(target: Path, user_shared: dict | None = None) -> None:
    """Leave in the directory of the report the resources the report itself uses, the logo and
    the figures, unless the LaTeX files of a PCS left them there already, the user's perhaps.

    Parameters
    ----------
    target : Path
        Directory the report is compiled in.
    user_shared : dict, optional
        The shared files of the user, by name (``user_shared_latex_files``), which replace the
        resources of their names.
    """
    for asset in _latex_assets():
        if not (target / asset.name).exists():
            copy_file((user_shared or {}).get(asset.name, asset), target / asset.name)


def read_curves(file: Path) -> pd.DataFrame:
    """Read a curves CSV file into a pandas DataFrame.

    Parameters
    ----------
    file : Path
        Path to the CSV file.

    Returns
    -------
    pd.DataFrame
        DataFrame containing curve data.
    """
    return pd.read_csv(file, sep=";", skipinitialspace=True)
