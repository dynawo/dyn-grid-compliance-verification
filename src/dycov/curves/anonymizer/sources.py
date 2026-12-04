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
from pathlib import Path
from typing import Dict, List

from dycov.curves import naming, requested_curves
from dycov.files import manage_files
from dycov.files.simulation_files import SIMULATION_INPUTS_FILE
from dycov.logging import dycov_logging

# The extensions the importer reads, spelt for a case-insensitive glob.
CURVE_EXTENSIONS = ["*.[eE][xX][pP]", "*.[cC][sS][vV]", "*.[cC][fF][fF]", "*.[dD][aA][tT]"]


def curve_files(path: Path) -> List[Path]:
    return [file for extension in CURVE_EXTENSIONS for file in path.glob(extension)]


def log_files(path: Path) -> List[Path]:
    return list(path.glob("*.log"))


def copy_from_pipeline(results: Path, target_folder: Path) -> None:
    for producer_path in results.iterdir():
        if producer_path.is_dir() and producer_path.name != "Reports":
            dycov_logging.get_logger("Anonymizer").debug(
                f"Processing producer directory: {producer_path}"
            )
            manage_files.create_dir(target_folder / producer_path.name)
            # Copy files from the producer directory
            copy_from_producer(
                producer_path,
                target_folder / producer_path.name,
            )


def copy_from_producer(results: Path, target_folder: Path) -> None:
    # Define file types to copy and their target suffixes. Results produced before the
    # record of a simulation was named after what it holds still carry the old name.
    files_to_copy = {
        "curves_calculated.csv": ".csv",
        SIMULATION_INPUTS_FILE: ".log",
        "dycov.log": ".log",
    }

    for original_filename, target_suffix in files_to_copy.items():
        for file in results.rglob(original_filename):
            relative_path = file.relative_to(results).parent
            # Convert relative path to a dot-separated name
            target_name = ".".join(map(str, relative_path.parts)) + target_suffix
            target_file_path = target_folder / target_name
            manage_files.copy_file(file, target_file_path)
            dycov_logging.get_logger("Anonymizer").debug(f"Copied {file} to {target_file_path}")


def create_curves_files_ini(curves_folder: Path) -> None:
    curves_files_ini_path = curves_folder / "CurvesFiles.ini"
    if curves_files_ini_path.exists():
        dycov_logging.get_logger("Anonymizer").debug(
            f"{curves_files_ini_path} already exists. Skipping creation."
        )
        return

    curves_files_content: Dict[str, str] = {}
    for curves_file in curve_files(curves_folder):
        curves_files_content[curves_file.stem] = f"{curves_file.stem}{curves_file.suffix.lower()}"

    for curves_log in log_files(curves_folder):
        if curves_log.stem not in curves_files_content:
            curves_files_content[curves_log.stem] = f"{curves_log.stem}.csv"

    ini_sections = {
        "Curves-Files": sorted(curves_files_content.items()),
        "Curves-Dictionary": [
            (
                None,
                "# To represent a signal that is in raw abc three-phase form, "
                "the affected signal must be tripled\n"
                "# and the suffixes _a, _b and _c must be added as in the "
                "following example:\n"
                "#    SignalName_a =\n"
                "#    SignalName_b =\n"
                "#    SignalName_c =",
            )
        ],
        "Curves-Dictionary-Zone1": [],
        "Curves-Dictionary-Zone3": [],
    }

    with open(curves_files_ini_path, "w") as curves_ini:
        for section, items in ini_sections.items():
            curves_ini.write(f"[{section}]\n")
            for key, value in items:
                if key is None:  # For comments or multi-line descriptions
                    curves_ini.write(f"{value}\n")
                else:
                    curves_ini.write(f"{key} = {value}\n")
            curves_ini.write("\n\n")
    dycov_logging.get_logger("Anonymizer").debug(
        f"Created CurvesFiles.ini at {curves_files_ini_path}"
    )


def create_dict_files(curves_folder: Path, metadata: Dict[str, Dict]) -> None:
    for curves_file in curve_files(curves_folder):
        _create_dict_file(curves_file, metadata)


def _zone_of(csv_file: Path) -> int:
    """The zone a curve file belongs to, as its PCS names it."""
    return 1 if "z1" in csv_file.stem.split(".")[0] else 3


def _columns_of(csv_file: Path) -> List[str]:
    with open(csv_file, "r") as csv_f:
        return [header for header in csv_f.readline().strip().split(";") if header]


def _curve_lines(csv_file: Path) -> List[str]:
    """The dictionary of a curve file: what the zone asks for, then what the file also carries.

    The curves the zone asks for are always declared, so a set that lacks one says so instead
    of hiding it; their right side names the column of the file just written, and is empty when
    nothing in it carries that curve. Every other column follows, because the importer reads a
    curve file through its dictionary and would drop what the dictionary leaves out. A column of
    results written under a name the curves no longer have is declared under the one they have.
    """
    columns = {naming.from_legacy_name(column): column for column in _columns_of(csv_file)}
    requested = requested_curves.for_columns(_zone_of(csv_file), list(columns))

    lines = [f"{name} = {columns.get(name, '')}\n" for name in requested]
    lines += [f"{name} = {column}\n" for name, column in columns.items() if name not in requested]

    compared = requested_curves.compared_for_columns(_zone_of(csv_file), list(columns))
    unserved = [name for name in compared if name not in columns]
    if unserved:
        dycov_logging.get_logger("Anonymizer").warning(
            f"{csv_file.name} does not carry {unserved}: their dictionary entries are left "
            "empty, and the validation will report those curves as missing."
        )
    return lines


def adopt_test_dictionaries(curves_folder: Path) -> Dict[str, List[str]]:
    """Gives each curve file the dictionary the validation reads for it, under the name of the
    file, so that the file is anonymized with its metadata.

    The validation finds a dictionary whatever the case of its name. A curves file that the
    index gives a test under another name, and that has no dictionary of its own, takes the
    dictionary named after the test, which is how a workbook writes it; when several tests
    share one file, the first of them with a dictionary gives it.

    Parameters
    ----------
    curves_folder: Path
        A folder of curves, with its ``CurvesFiles.ini``.

    Returns
    -------
    Dict[str, List[str]]
        The tests whose dictionary each file took, by the name of the file without its
        extension.
    """
    _name_dictionaries_after_their_files(curves_folder)
    tests_of = {}
    for stem, tests in _tests_by_file(curves_folder).items():
        if (curves_folder / f"{stem}.dict").is_file():
            continue
        adopted = [test for test in tests if manage_files.dictionary_of(curves_folder, test)]
        if adopted:
            manage_files.copy_file(
                manage_files.dictionary_of(curves_folder, adopted[0]),
                curves_folder / f"{stem}.dict",
            )
            tests_of[stem] = adopted
    return tests_of


def _name_dictionaries_after_their_files(curves_folder: Path) -> None:
    for curves_file in curve_files(curves_folder):
        own = manage_files.dictionary_of(curves_folder, curves_file.stem)
        if own is not None and own.name != f"{curves_file.stem}.dict":
            own.rename(curves_folder / f"{curves_file.stem}.dict")


def _tests_by_file(curves_folder: Path) -> Dict[str, List[str]]:
    """The tests of the index whose curves file, in *curves_folder*, has another name than the
    test, by the name of that file without its extension."""
    index = configparser.ConfigParser(inline_comment_prefixes=("#",))
    index.optionxform = str
    index.read(curves_folder / "CurvesFiles.ini")
    if not index.has_section("Curves-Files"):
        return {}
    stems = {file.stem.lower(): file.stem for file in curve_files(curves_folder)}
    tests_by_file = {}
    for test, curves_file in index.items("Curves-Files"):
        source, base_name = manage_files.curve_source(curves_folder, test)
        stem = stems.get(base_name.lower())
        if curves_file and source == curves_folder and stem and stem.lower() != test.lower():
            tests_by_file.setdefault(stem, []).append(test)
    return tests_by_file


def write_test_dictionaries(
    curves_folder: Path, output_folder: Path, tests_of: Dict[str, List[str]]
) -> None:
    """Writes the dictionary of each test whose curves file was named freely, as the source
    had it, in place of the one of the file: the anonymized dictionary of the file with the
    metadata of the test, so that tests sharing one file keep their own.

    Parameters
    ----------
    curves_folder: Path
        The folder the curves were anonymized from.
    output_folder: Path
        The folder they were anonymized into.
    tests_of: Dict[str, List[str]]
        The tests of each such file, as ``adopt_test_dictionaries`` gives them.
    """
    for stem, tests in tests_of.items():
        anonymized = output_folder / f"{stem}.dict"
        if not anonymized.is_file():
            continue
        text = anonymized.read_text()
        for test in tests:
            kept = _kept_metadata(manage_files.dictionary_of(curves_folder, test))
            (output_folder / f"{test}.dict").write_text(_with_metadata(text, kept))
        anonymized.unlink()


def _with_metadata(text: str, metadata: Dict[str, str]) -> str:
    """A dictionary whose [Curves-Metadata] states *metadata* where it names the same keys."""
    lines, section = [], None
    for line in text.splitlines(keepends=True):
        stripped = line.strip()
        if stripped.startswith("["):
            section = stripped
        elif section == "[Curves-Metadata]" and "=" in stripped and not stripped.startswith("#"):
            key = stripped.split("=", 1)[0].strip()
            if key.lower() in metadata:
                line = f"{key} = {metadata[key.lower()]}\n"
        lines.append(line)
    return "".join(lines)


def _kept_metadata(dict_file: Path | None) -> Dict[str, str]:
    """The metadata an existing dictionary already states, which describes the user's own file."""
    if dict_file is None or not dict_file.is_file():
        return {}
    parser = configparser.ConfigParser(inline_comment_prefixes=("#",))
    try:
        parser.read(dict_file)
    except configparser.Error:
        return {}
    return dict(parser["Curves-Metadata"]) if parser.has_section("Curves-Metadata") else {}


def _create_dict_file(csv_file: Path, metadata: Dict[str, Dict]) -> None:
    dict_file = csv_file.with_suffix(".dict")
    kept = _kept_metadata(dict_file)

    if csv_file.stem not in metadata and not kept:
        dycov_logging.get_logger("Anonymizer").warning(
            f"No simulation record found for {csv_file.name}: its dictionary declares the event "
            f"at t = 0, which is almost certainly wrong. Check the results directory."
        )
    stem_metadata = metadata.get(
        csv_file.stem,
        {
            "is_field_measurements": False,
            "sim_t_event_start": 0.0,
            "fault_duration": 0.0,
            "frequency_sampling": 15.0,
        },
    )
    stem_metadata = {**stem_metadata, **kept}

    with open(dict_file, "w") as dict_f:
        dict_f.write("[Curves-Metadata]\n")
        dict_f.write(
            f"# True when the reference curves are field measurements\n"
            f"is_field_measurements = {stem_metadata['is_field_measurements']}\n"
            f"# Instant of time at which the event or fault starts\n"
            f"# Variable sim_t_event_start is called simply sim_t_event in the DTR\n"
            f"sim_t_event_start = {stem_metadata['sim_t_event_start']}\n"
            f"# Duration of the event or fault\n"
            f"fault_duration = {stem_metadata['fault_duration']}\n"
            f"# Frequency sampling of the reference curves\n"
            f"frequency_sampling = {stem_metadata['frequency_sampling']}\n"
        )
        dict_f.write("\n")

        dict_f.write("[Curves-Dictionary]\n")
        dict_f.write(
            "# To represent a signal that is in raw abc three-phase form, "
            "the affected signal must be tripled\n"
            "# and the suffixes _a, _b and _c must be added as in the "
            "following example:\n"
            "#    SignalName_a =\n"
            "#    SignalName_b =\n"
            "#    SignalName_c =\n"
        )

        try:
            dict_f.writelines(_curve_lines(csv_file))
        except FileNotFoundError:
            dycov_logging.get_logger("Anonymizer").warning(
                f"CSV file {csv_file} not found when creating dictionary. "
                "Headers will not be added."
            )
    dycov_logging.get_logger("Anonymizer").debug(f"Created dictionary file {dict_file}")


def extract_metadata_from_logs(curves_folder: Path) -> Dict[str, Dict]:
    metadata: Dict[str, Dict] = {}
    for log_file in curves_folder.glob("*.log"):
        stem = log_file.stem
        metadata[stem] = {
            "is_field_measurements": False,
            "frequency_sampling": 15.0,
            "sim_t_event_start": 0.0,
            "fault_duration": 0.0,
        }
        with open(log_file, "r") as log_f:
            for line in log_f:
                for name in ("sim_t_event_start", "fault_duration", "frequency_sampling"):
                    if name in line:
                        metadata[stem][name] = float(line.split("=")[-1])
                        break
        log_file.unlink()  # Delete the log file after extraction
        dycov_logging.get_logger("Anonymizer").debug(
            f"Extracted metadata from {log_file} and deleted it."
        )
    return metadata
