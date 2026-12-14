#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# (c) 2023-2025 RTE
# Developed by Grupo AIA
#     marinjl@aia.es
#     omsg@aia.es
#     demiguelm@aia.es
#
"""
This module provides functions for validating the presence, structure, and consistency
of various files related to Dynawo models and curves.
"""

import configparser
import errno
import os
import re
from pathlib import Path
from typing import Optional

from lxml import etree

from dycov.curves.importer.metadata import CurvesMetadata
from dycov.files.producer_curves import create_producer_curves, is_left_to_complete
from dycov.logging import dycov_logging


def model_file_regex(extension: str, filename: Optional[str] = None) -> str:
    """The regular expression of a model file with the given extension, in any case, named
    filename when one is given. It is matched against the whole path of a file, and reads only
    what follows the last separator, so the folders above the file play no part.

    Parameters
    ----------
    extension : str
        The extension of the file, without its dot.
    filename : Optional[str]
        The name of the file, without its extension; any name when it is empty or None.

    Returns
    -------
    str
        The regular expression to match the path of the file against.
    """
    name = re.escape(filename) if filename else r"[^/\\]+"
    suffix = "".join(f"[{letter.lower()}{letter.upper()}]" for letter in extension)
    return rf"(?:.*[/\\])?{name}\.{suffix}$"


def missing_model_file(directory: Path, extension: str, filename: Optional[str] = None) -> str:
    """The message of a producer model that lacks a file in a directory.

    Parameters
    ----------
    directory : Path
        The directory the file was looked for in.
    extension : str
        The extension of the file, without its dot.
    filename : Optional[str]
        The name of the file, without its extension; any name when it is empty or None.

    Returns
    -------
    str
        The message, naming the file and the directory.
    """
    expected = f"{filename}.{extension}" if filename else f".{extension} file"
    return f"The producer has no {expected} in {directory}"


def check_dynawo_model_files(model_path: Path, filename: str = "") -> None:
    """
    Checks for the presence of essential Dynawo model files (.dyd, .par, .ini)
    within the specified model path.

    Parameters
    ----------
    model_path : Path
        The path to the directory containing the Dynawo model files.
    filename : str, optional
        The base name of the model files (e.g., "model_name"). If empty,
        it checks for any .dyd, .par, .ini files. By default, "".

    Raises
    ------
    FileNotFoundError
        If any of the required .dyd, .par, or .ini files are missing,
        or if their base names do not match.
    """
    dyd_pattern = re.compile(model_file_regex("dyd", filename))
    par_pattern = re.compile(model_file_regex("par", filename))
    ini_pattern = re.compile(model_file_regex("ini", filename))

    has_dyd = None
    has_par = None
    has_ini = None
    for file in model_path.resolve().iterdir():
        if dyd_pattern.match(str(file)):
            has_dyd = file.stem
        if par_pattern.match(str(file)):
            has_par = file.stem
        if ini_pattern.match(str(file)):
            has_ini = file.stem

    for extension, found in (("dyd", has_dyd), ("par", has_par), ("ini", has_ini)):
        if not found:
            raise FileNotFoundError(missing_model_file(model_path, extension, filename))
    if has_dyd != has_par or has_dyd != has_ini:
        raise FileNotFoundError(
            f"The .dyd, .par and .ini files of the producer in {model_path} do not have the same "
            f"name: {has_dyd}, {has_par} and {has_ini}"
        )


def validate_xml_syntax(xml_file: Path) -> None:
    """
    Checks if the supplied file is a well-formed XML file.

    Parameters
    ----------
    xml_file : Path
        Path to the XML file.

    Raises
    ------
    lxml.etree.XMLSyntaxError
        If the XML file is not well-formed.
    """
    etree.parse(open(xml_file))


def check_curves_files(
    model_path: Path, curves_path: Path, template: str, category: str | None = None
) -> None:
    """
    Checks that a unit of the reference curves has its index, `CurvesFiles.ini`, and that it
    is not the one generated from the model and left to complete. A missing index is generated
    from the model, when there is one, in each unit directory of the reference curves that has
    none, and the run stops so the producer completes it.

    Parameters
    ----------
    model_path : Path
        Path to the Dynawo model the index is generated from.
    curves_path : Path
        Directory of the reference curves of the unit, under the root of the reference curves.
    template : str
        Kind of the model, as the producer gives it: 'model/PPM' or 'model/BESS'.
    category : str | None
        Category of the installation, which decides the tests of the index generated when the
        selected revision of the DTR gives the fiche a version by category.

    Raises
    ------
    FileNotFoundError
        If `CurvesFiles.ini` is not found.
    ValueError
        If `CurvesFiles.ini` is the one generated from the model, left to complete.
    """
    if not curves_path:
        return

    index = curves_path / "CurvesFiles.ini"
    if index.exists():
        if is_left_to_complete(index):
            message = (
                f"CurvesFiles.ini in {curves_path} was generated from the model and names no "
                "curve file yet: complete it."
            )
            dycov_logging.get_logger("Sanity Checks").error(message)
            raise ValueError(message)
        return

    message = ""
    # The index of every unit is written at once, from the root of the reference curves, where
    # each unit has the directory of its name
    if model_path:
        references_path = curves_path.parent
        create_producer_curves(
            model_path,
            references_path,
            template.replace("/", "_"),
            delivery=True,
            category=category,
        )
        message = (
            f" One has been generated from the model in each unit directory of "
            f"{references_path} that had none: complete it."
        )
    dycov_logging.get_logger("Sanity Checks").error(
        f"CurvesFiles.ini not found in {curves_path}.{message}"
    )
    raise FileNotFoundError(errno.ENOENT, os.strerror(errno.ENOENT), "CurvesFiles.ini")


def _get_unfilled_metadata_options(dict_file: Path) -> list:
    """Gets the mandatory metadata options that a curves dictionary leaves without a value.

    Parameters
    ----------
    dict_file : Path
        Path to the curves dictionary.

    Returns
    -------
    list
        Names of the mandatory options declared without a value; empty when the dictionary
        cannot be parsed, a case that the curves importer reports for every operating
        condition using it.
    """
    try:
        return CurvesMetadata.from_dict_file(dict_file).get_unfilled_options()
    except configparser.Error:
        return []


def _find_unfilled_curves_metadata(curves_paths: tuple) -> list:
    """Finds the curves dictionaries that leave mandatory metadata options without a value.

    Parameters
    ----------
    curves_paths : tuple
        Paths to the directories holding the curve files.

    Returns
    -------
    list
        Pairs of curves dictionary and names of its unfilled mandatory options.
    """
    unfilled_dicts = []
    for curves_path in curves_paths:
        if not curves_path:
            continue

        for dict_file in sorted(curves_path.rglob("*.[dD][iI][cC][tT]")):
            unfilled_options = _get_unfilled_metadata_options(dict_file)
            if unfilled_options:
                unfilled_dicts.append((dict_file, unfilled_options))

    return unfilled_dicts


def check_curves_metadata(*curves_paths: Path) -> None:
    """Checks that every curves dictionary declares a value for its mandatory metadata.

    The metadata describes the curve files supplied by the producer, so an option declared
    without a value cannot be replaced by a default: validating against an event placed at
    another instant of time would report a compliance failure instead of an unfilled input.

    Parameters
    ----------
    *curves_paths : Path
        Paths to the directories holding the curve files. Undefined paths are ignored.

    Raises
    ------
    ValueError
        If any curves dictionary declares a mandatory metadata option without a value.
    """
    unfilled_dicts = _find_unfilled_curves_metadata(curves_paths)
    if not unfilled_dicts:
        return

    unfilled_detail = "\n".join(
        f"  {dict_file}: {', '.join(unfilled_options)}"
        for dict_file, unfilled_options in unfilled_dicts
    )
    dycov_logging.get_logger("Sanity Checks").error(
        "The metadata of the following curves dictionaries has options without a value, "
        "fill them in with the values that describe the supplied curves:\n"
        f"{unfilled_detail}"
    )
    raise ValueError("Curves dictionaries with unfilled metadata options.")


def check_performance_model(model_path: Path) -> None:
    """
    Checks if the Dynawo model files (.dyd, .par, .ini) are present in the
    specified performance model path.

    Parameters
    ----------
    model_path : Path
        Path to the Dynawo performance model.
    """
    # Delegate to the private helper function to check Dynawo input files
    check_dynawo_model_files(model_path)


def check_performance_curves(curves_path: Path) -> None:
    """
    Checks if configuration files (.ini) and their corresponding curve directories
    are present in the performance curves path.

    Parameters
    ----------
    curves_path : Path
        Path to the performance curves files.

    Raises
    ------
    FileNotFoundError
        If any configuration file or its corresponding curve directory is missing.
    """
    if not any(curves_path.glob("*.[iI][nN][iI]")):
        dycov_logging.get_logger("Sanity Checks").error(
            "Configuration file is not present in the curves path."
        )
        raise FileNotFoundError(
            errno.ENOENT,
            os.strerror(errno.ENOENT),
            "Configuration file is not present in the curves path.",
        )

    for ini_file in curves_path.glob("*.[iI][nN][iI]"):
        if not (curves_path / ini_file.stem).exists():
            dycov_logging.get_logger("Sanity Checks").error(
                f"Curves files for {ini_file.stem} are not present in the curves path."
            )
            raise FileNotFoundError(
                errno.ENOENT,
                os.strerror(errno.ENOENT),
                f"Curves files for {ini_file.stem} are not present in the curves path.",
            )


def check_zone_curves_and_references(
    zone_name: str, curves_path: Path, reference_path: Path
) -> None:
    """
    Helper function to check curves and references for a given zone (e.g., "Zone1" or "Zone3").

    Parameters
    ----------
    zone_name : str
        The name of the zone (e.g., "Zone1", "Zone3").
    curves_path : Path
        Base path to the curves files.
    reference_path : Path
        Base path to the reference curves.

    Raises
    ------
    FileNotFoundError
        If the zone directory or its configuration files are missing in the curves path.
    """
    zone_path = curves_path / zone_name
    if not zone_path.is_dir():
        dycov_logging.get_logger("Sanity Checks").error(
            f"{zone_name} configuration files are not present in the curves path."
        )
        raise FileNotFoundError(
            errno.ENOENT, os.strerror(errno.ENOENT), f"{zone_name} configuration files not found."
        )

    has_ini_file = any(zone_path.glob("*.[iI][nN][iI]"))
    if not has_ini_file:
        dycov_logging.get_logger("Sanity Checks").error(
            f"{zone_name} configuration files are not present in the curves path."
        )
        raise FileNotFoundError(
            errno.ENOENT, os.strerror(errno.ENOENT), f"{zone_name} configuration files not found."
        )

    # For each .ini file in the zone, check if its corresponding curves directory and reference
    # curves exist
    for ini_file in zone_path.glob("*.[iI][nN][iI]"):
        if not (curves_path / ini_file.stem).exists():
            dycov_logging.get_logger("Sanity Checks").error(
                f"Curves files for {ini_file.stem} are not present in the curves path."
            )
            raise FileNotFoundError(
                errno.ENOENT,
                os.strerror(errno.ENOENT),
                f"Curves files for {ini_file.stem} are not present in the curves path.",
            )
        if not (reference_path / ini_file.stem).exists():
            dycov_logging.get_logger("Sanity Checks").warning(
                f"Reference curves for {ini_file.stem} are not present in the reference path."
            )


def check_validation_model(
    model_path: Path,
    reference_path: Path,
    z3_generators: int,
    z3_names: list,
    z1_names: list,
    zone1_required: bool = True,
    reference_curves_required: bool = True,
) -> None:
    """
    Checks if the Dynawo model files for Zone3 are present, that Zone1 is delivered when a PCS
    of zone 1 needs it, and if the number of Zone3 generators matches the number of Zone1 files.
    Also warns about missing reference curve files for Zone1 generators.

    Parameters
    ----------
    model_path : Path
        Path to the base directory of the Dynawo model (containing Zone1 and Zone3 subdirectories).
    reference_path : Path
        Path to the reference curves directory.
    z3_generators : int
        Number of Zone3 generators.
    z3_names : list
        List of Zone3 generator names.
    z1_names : list
        List of Zone1 generator names, empty when no Zone1 model is delivered.
    zone1_required : bool
        Whether a PCS of zone 1 is going to be validated.
    reference_curves_required : bool
        Whether the tests are compared with the reference curves: a run that only keeps the
        curves of its simulations simulates without them.

    Raises
    ------
    FileNotFoundError
        If the Zone1 model is required and not delivered, or the reference curves are
        required and their directory does not exist.
    ValueError
        If the number of Zone3 generators does not match the number of Zone1 files.
    """
    check_dynawo_model_files(model_path / "Zone3")
    if zone1_required and not z1_names:
        raise FileNotFoundError(
            f"The producer has no Zone1 model in {model_path / 'Zone1'}: the PCS of zone 1 "
            "need it."
        )
    if z1_names and z3_generators != len(z1_names):
        dycov_logging.get_logger("Sanity Checks").error(
            "The number of Zone3 generators must match the number of Zone1 files."
        )
        raise ValueError("Zone3 generators and Zone1 files count mismatch.")
    for z1_name in z1_names:
        check_dynawo_model_files(model_path / "Zone1", z1_name)

    if not reference_curves_required and not reference_path.is_dir():
        return
    for file in reference_path.resolve().iterdir():
        if not file.is_dir():
            continue

        # Warn if a Zone1 generator's reference curve files are missing
        if file.name not in z1_names + z3_names:
            dycov_logging.get_logger("Sanity Checks").warning(
                f"Zone1 generator {file.stem} has not Reference curve files."
            )


def check_validation_curves(
    curves_path: Path, reference_path: Path, zone1_required: bool = True
) -> None:
    """
    Checks if the curves files are present for Zone3, and for Zone1 when a PCS of zone 1 needs
    them or they are delivered, within the specified curves path, and if corresponding reference
    files exist.

    Parameters
    ----------
    curves_path : Path
        Path to the curves files directory (containing Zone1 and Zone3 subdirectories).
    reference_path : Path
        Path to the reference curves directory.
    zone1_required : bool
        Whether a PCS of zone 1 is going to be validated.
    """
    if zone1_required or (curves_path / "Zone1").is_dir():
        check_zone_curves_and_references("Zone1", curves_path, reference_path)
    check_zone_curves_and_references("Zone3", curves_path, reference_path)
