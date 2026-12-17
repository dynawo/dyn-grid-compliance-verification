#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# (c) 2023/24 RTE
# Developed by Grupo AIA
#     marinjl@aia.es
#     omsg@aia.es
#     demiguelm@aia.es
#

import argparse
from importlib.metadata import version
from pathlib import Path
from typing import Optional

import shtab

from dycov.logging import dycov_logging


def setup_cli_parsers() -> argparse.ArgumentParser:
    """Sets up the command-line argument parsers for the DYCOV tool.

    This function defines the main parser and its subparsers for various
    DYCOV commands like validate, performance, excel2inputs and anonymize.

    Returns
    -------
    argparse.ArgumentParser
        The configured argument parser.
    """
    dycov_logging.get_logger("CliParsers").info("Setting up CLI parsers.")
    main_parser = argparse.ArgumentParser(
        prog="dycov",
        description="Dynamic grid Compliance Verification tool.",
        epilog="Use 'dycov <command> --help' for more information on a specific command.",
    )

    # Add global arguments
    main_parser.add_argument(
        "-v",
        "--version",
        action="version",
        version=f"%(prog)s {version('dycov')}",
        help="Show program's version number and exit.",
    )
    shtab.add_argument_to(
        main_parser,
        "--print-completion",
        help="Print the shell completion script for the tool and exit.",
    )
    _add_global_arguments(main_parser)

    # Set up subparsers for different commands
    subparsers = main_parser.add_subparsers(dest="command", help="Available commands")

    _add_generate_gfm_envelopes_subparser(subparsers)
    _add_validate_subparser(subparsers)
    _add_performance_subparser(subparsers)
    _add_excel2inputs_subparser(subparsers)
    _add_anonymize_subparser(subparsers)
    _add_migrate_inputs_subparser(subparsers)
    for command in subparsers.choices.values():
        _add_global_arguments(command, after_the_command=True)

    return main_parser


def _add_global_arguments(
    parser: argparse.ArgumentParser, after_the_command: bool = False
) -> None:
    """Adds the options every command takes, before its name or after it. After it, an option
    left out keeps the value given before the name, or its default, and only the long names are
    taken: a one-letter -d would turn the letters glued to it into options of their own.

    Parameters
    ----------
    parser: argparse.ArgumentParser
        The main parser, or the parser of a command.
    after_the_command: bool
        Whether *parser* is the parser of a command.
    """
    default = argparse.SUPPRESS if after_the_command else None
    _add_debug_argument(parser, default, short=not after_the_command)
    _add_diagnostic_argument(parser, default)
    _add_user_config_argument(parser, default)


def _add_argument(
    parser: argparse.ArgumentParser,
    *args,
    help_msg: str,
    action: Optional[str] = None,
    default: Optional[any] = None,
    arg_type: Optional[type] = None,
    choices: Optional[list] = None,
    nargs: Optional[str] = None,
    is_required: bool = False,
    completion: Optional[dict] = None,
) -> None:
    """Helper function to add an argument to a parser, dynamically including only
    non-None parameters and handling 'required' based on argument type (positional
    vs. optional).

    Parameters
    ----------
    parser: argparse.ArgumentParser
        The parser to which the argument will be added.
    *args: str
        The argument names (e.g., "-d", "--debug").
    help_msg: str
        The help message for the argument.
    action: Optional[str]
        The action to be taken when this argument is encountered.
    default: Optional[any]
        The default value for the argument if it's not provided.
    arg_type: Optional[type]
        The type to which the command-line argument should be converted.
    choices: Optional[list]
        A container of the allowable values for the argument.
    nargs: Optional[str]
        The number of command-line arguments that should be consumed.
    is_required: bool
        Whether the argument is required.
    completion: Optional[dict]
        The kind of value the shell completes for the argument, as one of shtab's constants.
    """
    kwargs = {"help": help_msg}

    # 'required' is only valid for optional arguments. Positional arguments are
    # required by default unless nargs is '?' or '*'.
    is_optional_arg = any(arg.startswith("-") for arg in args)

    if is_required and is_optional_arg:
        kwargs["required"] = True
    if action:
        kwargs["action"] = action
    if default is not None:
        kwargs["default"] = default
    if arg_type:
        kwargs["type"] = arg_type
    if choices:
        kwargs["choices"] = choices
    if nargs:
        kwargs["nargs"] = nargs

    argument = parser.add_argument(*args, **kwargs)
    if completion:
        argument.complete = completion
    dycov_logging.get_logger("CliParsers").debug(
        f"Added argument {args} to parser with help: {help_msg}"
    )


def _add_user_config_argument(parser: argparse.ArgumentParser, default=None) -> None:
    """Adds the '--user-config' argument, a configuration file read on top of the user's own.

    Parameters
    ----------
    parser: argparse.ArgumentParser
        The parser to which the argument will be added.
    default: optional
        The value when the option is left out; None leaves it None.
    """
    _add_argument(
        parser,
        "--user-config",
        help_msg=(
            "Path to a configuration file read on top of the user's config.ini for this run;"
            " its options take precedence. A file that cannot be read stops the run."
        ),
        arg_type=Path,
        default=default,
        completion=shtab.FILE,
    )


def _add_diagnostic_argument(parser: argparse.ArgumentParser, default=None) -> None:
    """Adds the '--diagnostic' argument to the parser.

    Parameters
    ----------
    parser: argparse.ArgumentParser
        The parser to which the argument will be added.
    default: optional
        The value when the option is left out; None keeps the action's own.
    """
    _add_argument(
        parser,
        "--diagnostic",
        action="store_true",
        default=default,
        help_msg=(
            "Run in diagnostic mode: enables debug logging, "
            "forces serial execution and dumps full configuration and PCS."
        ),
    )


def _add_debug_argument(parser: argparse.ArgumentParser, default=None, short: bool = True) -> None:
    """Adds the '--debug' argument to the given parser.

    Parameters
    ----------
    parser: argparse.ArgumentParser
        The parser to which the argument will be added.
    default: optional
        The value when the option is left out; None keeps the action's own.
    short: bool
        Whether '-d' names it too.
    """
    _add_argument(
        parser,
        *(("-d", "--debug") if short else ("--debug",)),
        action="store_true",
        default=default,
        help_msg="Enable debug logging.",
    )


def _add_launcher_argument(parser: argparse.ArgumentParser) -> None:
    """Adds the '--launcher' argument to the given parser.

    Parameters
    ----------
    parser: argparse.ArgumentParser
        The parser to which the argument will be added.
    """
    _add_argument(
        parser,
        "-l",
        "--launcher",
        arg_type=str,
        help_msg=(
            "Dynawo launcher for the tool (e.g., dynawo.sh). If not "
            "provided, the tool will try to find it from the PATH "
            "environment variable."
        ),
        completion=shtab.FILE,
    )


def _add_ini_argument(
    parser: argparse.ArgumentParser,
    explain: str = "",
    is_required: bool = False,
) -> None:
    """Adds the '--producer_ini' argument to the given parser.

    Parameters
    ----------
    parser: argparse.ArgumentParser
        The parser to which the argument will be added.
    explain: str
        Additional explanation for the help message.
    is_required: bool
        Whether the argument is required.
    """
    help_msg = "producer file describing the physical and control parameters of the installation."
    if explain:
        help_msg += f" {explain}"
    _add_argument(
        parser,
        "-i",
        "--producer_ini",
        arg_type=Path,
        help_msg=help_msg,
        is_required=is_required,
        completion=shtab.FILE,
    )


def _add_emt_argument(
    parser: argparse.ArgumentParser,
    explain: str = "",
    is_required: bool = False,
) -> None:
    """Adds the '--emt' argument to the given parser.

    Parameters
    ----------
    parser: argparse.ArgumentParser
        The parser to which the argument will be added.
    explain: str
        Additional explanation for the help message.
    is_required: bool
        Whether the argument is required.
    """
    _add_argument(
        parser,
        "-e",
        "--emt",
        action="store_true",
        help_msg="Enable the EMT simulation type.",
    )


def _add_model_argument(
    parser: argparse.ArgumentParser,
    explain: str = "",
    is_required: bool = False,
) -> None:
    """Adds the '--model' argument to the given parser.

    Parameters
    ----------
    parser: argparse.ArgumentParser
        The parser to which the argument will be added.
    explain: str
        Additional explanation for the help message.
    is_required: bool
        Whether the argument is required.
    """
    help_msg = "Path to the Dynawo model files (DYD, PAR, INI)."
    if explain:
        help_msg += f" {explain}"
    _add_argument(
        parser,
        "-m",
        "--model",
        arg_type=Path,
        help_msg=help_msg,
        is_required=is_required,
        completion=shtab.DIRECTORY,
    )


def _add_output_argument(
    parser: argparse.ArgumentParser,
    explain: str = "",
    is_required: bool = False,
) -> None:
    """Adds the '--output' argument to the given parser.

    Parameters
    ----------
    parser: argparse.ArgumentParser
        The parser to which the argument will be added.
    explain: str
        Additional explanation for the help message.
    is_required: bool
        Whether the argument is required.
    """
    help_msg = "Path to the output directory."
    if explain:
        help_msg += f" {explain}"
    _add_argument(
        parser,
        "-o",
        "--output",
        arg_type=Path,
        help_msg=help_msg,
        is_required=is_required,
        completion=shtab.DIRECTORY,
    )


def _add_curves_argument(
    parser: argparse.ArgumentParser,
    explain: str = "",
    is_required: bool = False,
) -> None:
    """Adds the '--curves' argument to the given parser.

    Parameters
    ----------
    parser: argparse.ArgumentParser
        The parser to which the argument will be added.
    explain: str
        Additional explanation for the help message.
    is_required: bool
        Whether the argument is required.
    """
    help_msg = "Path to the directory containing the curves to be used."
    if explain:
        help_msg += f" {explain}"
    _add_argument(
        parser,
        "-c",
        "--curves",
        arg_type=Path,
        help_msg=help_msg,
        is_required=is_required,
        completion=shtab.DIRECTORY,
    )


def _add_excel_argument(
    parser: argparse.ArgumentParser,
    explain: str = "",
    is_required: bool = False,
    as_option: bool = False,
) -> None:
    """Adds the 'excel' argument to the given parser.

    Parameters
    ----------
    parser: argparse.ArgumentParser
        The parser to which the argument will be added.
    explain: str
        Additional explanation for the help message.
    is_required: bool
        Whether the argument is required.
    as_option: bool
        Add it as '-e' / '--excel' instead of as the positional argument, for the commands whose
        input can also be a model or a set of curves.
    """
    help_msg = "Path to the workbook describing the model."
    if explain:
        help_msg += f" {explain}"
    names = ("-e", "--excel") if as_option else ("excel",)
    _add_argument(
        parser,
        *names,
        arg_type=Path,
        help_msg=help_msg,
        is_required=is_required,
        completion=shtab.FILE,
    )


def _add_reference_argument(
    parser: argparse.ArgumentParser,
    explain: str = "",
    is_required: bool = False,
    nargs: Optional[str] = None,
) -> None:
    """Adds the 'reference' argument to the given parser.

    Parameters
    ----------
    parser: argparse.ArgumentParser
        The parser to which the argument will be added.
    explain: str
        Additional explanation for the help message.
    is_required: bool
        Whether the argument is required.
    nargs: Optional[str]
        Use '?' to let the positional be omitted, as when the curves come from a workbook.
    """
    help_msg = "Path to the directory containing the reference curves to be used."
    if explain:
        help_msg += f" {explain}"
    _add_argument(
        parser,
        "reference",
        arg_type=Path,
        help_msg=help_msg,
        is_required=is_required,
        nargs=nargs,
        completion=shtab.DIRECTORY,
    )


def _add_gfm_envelopes_argument(parser: argparse.ArgumentParser) -> None:
    """Adds the '--gfm-envelopes' argument to the given parser.

    Parameters
    ----------
    parser: argparse.ArgumentParser
        The parser to which the argument will be added.
    """
    _add_argument(
        parser,
        "-g",
        "--gfm-envelopes",
        arg_type=Path,
        help_msg=(
            "Path to the output of 'dycov generate_gfm_envelopes', whose envelopes the curves "
            "of the Grid Forming tests of the DTR Fiche I18, delivered or simulated on the model "
            "of the PGU, are checked against instead of being generated from the INI files of "
            "the producers: a subdirectory per producer, named after it, or one output for all "
            "of them."
        ),
        completion=shtab.DIRECTORY,
    )


def _add_pcs_argument(parser: argparse.ArgumentParser) -> None:
    """Adds the '--pcs' argument to the given parser.

    Parameters
    ----------
    parser: argparse.ArgumentParser
        The parser to which the argument will be added.
    """
    _add_argument(
        parser,
        "-p",
        "--pcs",
        help_msg="Enter one Performance Checking Sheet (PCS) to validate.",
    )


def _add_only_dtr_argument(parser: argparse.ArgumentParser) -> None:
    """Adds the '--only-dtr' argument to the given parser.

    Parameters
    ----------
    parser: argparse.ArgumentParser
        The parser to which the argument will be added.
    """
    _add_argument(
        parser,
        "-od",
        "--only-dtr",
        action="store_true",
        help_msg="Run only the official PCS's defined in the DTR"
        " (i.e., ignore any custom defined PCS).",
    )


def _add_curves_only_argument(parser: argparse.ArgumentParser) -> None:
    """Adds the '--curves-only' argument to the given parser.

    Parameters
    ----------
    parser: argparse.ArgumentParser
        The parser to which the argument will be added.
    """
    _add_argument(
        parser,
        "--curves-only",
        action="store_true",
        help_msg="Run the simulations and keep their curves, without the checks, the figures"
        " or the report. The summary gives the outcome of each simulation. Needs a model.",
    )


def _add_testing_argument(parser: argparse.ArgumentParser) -> None:
    """Adds the '--testing' argument to the given parser.

    Parameters
    ----------
    parser: argparse.ArgumentParser
        The parser to which the argument will be added.
    """
    _add_argument(
        parser,
        "--testing",
        action="store_true",
        help_msg=argparse.SUPPRESS,  # Suppress help message for testing purposes
    )


def _add_functional_testing_argument(parser: argparse.ArgumentParser) -> None:
    """Adds the '--functional_tests' argument to the given parser.

    Parameters
    ----------
    parser: argparse.ArgumentParser
        The parser to which the argument will be added.
    """
    _add_argument(
        parser,
        "-t",
        "--functional_tests",
        arg_type=str,
        help_msg=(
            "Path to the baseline directory containing verified CSVs "
            "to compare against the output."
        ),
        completion=shtab.DIRECTORY,
    )


def _add_dynamic_model_argument(parser: argparse.ArgumentParser) -> None:
    """Adds the '--dynamic-model' argument to the given parser.

    Parameters
    ----------
    parser: argparse.ArgumentParser
        The parser to which the argument will be added.
    """
    _add_argument(
        parser,
        "-dm",
        "--dynamic-model",
        arg_type=str,
        help_msg="Name of the dynamic model to compile (e.g., 'MyModel.xml')."
        " If not provided, all models will be compiled.",
    )


def _add_force_argument(parser: argparse.ArgumentParser) -> None:
    """Adds the '--force' argument to the given parser.

    Parameters
    ----------
    parser: argparse.ArgumentParser
        The parser to which the argument will be added.
    """
    _add_argument(
        parser,
        "-f",
        "--force",
        action="store_true",
        help_msg="Force recompilation of models, removing existing ones.",
    )


def _add_noisestd_argument(parser: argparse.ArgumentParser) -> None:
    """Adds the '--noisestd' argument to the given parser.

    Parameters
    ----------
    parser: argparse.ArgumentParser
        The parser to which the argument will be added.
    """
    _add_argument(
        parser,
        "-n",
        "--noisestd",
        arg_type=float,
        default=0.01,
        help_msg="Standard deviation of the noise added to the curves, in pu"
        " (default: 0.01, 0 to add none).",
    )


def _add_frequency_argument(parser: argparse.ArgumentParser) -> None:
    """Adds the '--frequency' argument to the given parser.

    Parameters
    ----------
    parser: argparse.ArgumentParser
        The parser to which the argument will be added.
    """
    _add_argument(
        parser,
        "-fr",
        "--frequency",
        arg_type=float,
        default=15.0,
        help_msg="Cut-off frequency of the filter used for smoothing the noise, in Hz. The"
        " verification filters every curve at the 'cutoff' of its configuration, 15.0 Hz by"
        " default, so noise above that is erased before anything is checked, and noise well"
        " below it reads as a slow wobble instead of a measurement (default: 15.0).",
    )


def _add_results_argument(parser: argparse.ArgumentParser) -> None:
    """Adds the '--results' argument to the given parser.

    Parameters
    ----------
    parser: argparse.ArgumentParser
        The parser to which the argument will be added.
    """
    _add_argument(
        parser,
        "-r",
        "--results",
        arg_type=Path,
        help_msg="Path to a verification results directory. If provided,"
        " 'curves_calculated.csv' and 'simulation_inputs.ini' files will be copied"
        " from here.",
        completion=shtab.DIRECTORY,
    )


def _add_compression_argument(parser: argparse.ArgumentParser) -> None:
    """Adds the '--compression' argument to the given parser.

    Parameters
    ----------
    parser: argparse.ArgumentParser
        The parser to which the argument will be added.
    """
    _add_argument(
        parser,
        "-comp",
        "--compression",
        arg_type=float,
        default=0.00005,
        help_msg="Relative epsilon for curve simplification using the Ramer-Douglas-Peucker"
        " algorithm, as a fraction of each signal's range"
        " (e.g. 0.001 = 0.1%%). Default: 0.00005, 0 to keep every sample."
        " It also holds the curve to a sampling rate, finer around the event.",
    )


def _add_deripple_argument(parser: argparse.ArgumentParser) -> None:
    """Adds the '--deripple' argument to the given parser.

    Parameters
    ----------
    parser: argparse.ArgumentParser
        The parser to which the argument will be added.
    """
    _add_argument(
        parser,
        "-dr",
        "--deripple",
        arg_type=float,
        default=5.0,
        help_msg="Cut-off frequency, in Hz, of the filter that removes the oscillation the"
        " simulation adds to the curves. It must sit well below that oscillation."
        " Default: 5.0, 0 to keep the oscillation.",
    )


def _add_inputs_argument(parser: argparse.ArgumentParser) -> None:
    """Adds the positional path of the producer input files."""
    _add_argument(
        parser,
        "inputs",
        help_msg="Path to the producer's input files, searched recursively, or to a single "
        "INI file.",
        completion=shtab.DIRECTORY,
    )


def _add_dry_run_argument(parser: argparse.ArgumentParser) -> None:
    """Adds the '--dry-run' argument, which reports the changes instead of making them."""
    _add_argument(
        parser,
        "-n",
        "--dry-run",
        help_msg="Report what would be renamed, without writing anything.",
        action="store_true",
    )


def _add_generate_gfm_envelopes_subparser(subparsers: argparse._SubParsersAction) -> None:
    """Adds the 'generate_gfm_envelopes' subparser to the given subparsers action.

    Parameters
    ----------
    subparsers: argparse._SubParsersAction
        The subparsers action to which the 'generate_gfm_envelopes' subparser will be added.
    """
    envelops = subparsers.add_parser(
        "generate_gfm_envelopes",
        help="create all the envelopes based on the description of the different test cases",
    )
    _add_ini_argument(envelops, is_required=True)
    _add_emt_argument(envelops)
    _add_output_argument(envelops)
    _add_pcs_argument(envelops)
    _add_only_dtr_argument(envelops)
    _add_functional_testing_argument(envelops)
    dycov_logging.get_logger("CliParsers").debug("Added 'generate_gfm_envelopes' subparser.")


def _add_validate_subparser(subparsers: argparse._SubParsersAction) -> None:
    """Adds the 'validate' subparser to the given subparsers action.

    Parameters
    ----------
    subparsers: argparse._SubParsersAction
        The subparsers action to which the 'validate' subparser will be added.
    """
    validate = subparsers.add_parser(
        "validate",
        help="Validate a Dynawo model against a set of curves.",
        # One line per way of calling it: the inputs exclude each other, which argparse cannot
        # express on its own.
        usage=(
            "dycov validate -e EXCEL            [-h] [-l LAUNCHER] [-o OUTPUT] [-p PCS] [-od]"
            " [--curves-only]\n"
            "       dycov validate -m MODEL  reference [-h] [-l LAUNCHER] [-o OUTPUT] [-p PCS]"
            " [-od] [--curves-only]\n"
            "       dycov validate -c CURVES reference [-h] [-l LAUNCHER] [-o OUTPUT] [-p PCS]"
            " [-od]\n"
            "       each also takes [--debug] [--diagnostic] [--user-config USER_CONFIG]"
        ),
    )
    _add_launcher_argument(validate)
    validate_inputs = validate.add_argument_group("input options (give one)")
    _add_model_argument(validate_inputs)
    _add_curves_argument(validate_inputs, explain="(when using curves instead of an RMS model)")
    _add_excel_argument(
        validate_inputs,
        as_option=True,
        explain=(
            "The model and its reference curves are generated from it, so neither the model, "
            "the curves nor the reference directory are given."
        ),
    )
    _add_reference_argument(validate, nargs="?")
    _add_output_argument(validate)
    _add_pcs_argument(validate)
    _add_only_dtr_argument(validate)
    _add_curves_only_argument(validate)
    _add_testing_argument(validate)
    dycov_logging.get_logger("CliParsers").debug("Added 'validate' subparser.")


def _add_performance_subparser(subparsers: argparse._SubParsersAction) -> None:
    """Adds the 'performance' subparser to the given subparsers action.

    Parameters
    ----------
    subparsers: argparse._SubParsersAction
        The subparsers action to which the 'performance' subparser will be added.
    """
    performance = subparsers.add_parser(
        "performance",
        help="Analyze the performance of a Dynawo model (or its results).",
        # One line per way of calling it: a model may be drawn against the producer curves, but a
        # workbook replaces both.
        usage=(
            "dycov performance -e EXCEL  [-h] [-l LAUNCHER] [-o OUTPUT] [-p PCS] [-od]"
            " [--curves-only]\n"
            "       dycov performance -m MODEL  [-c CURVES] [-h] [-l LAUNCHER] [-g GFM_ENVELOPES]"
            " [-o OUTPUT] [-p PCS] [-od] [--curves-only]\n"
            "       dycov performance -c CURVES [-h] [-l LAUNCHER] [-g GFM_ENVELOPES] [-o OUTPUT]"
            " [-p PCS] [-od]"
        ),
    )
    _add_launcher_argument(performance)
    performance_inputs = performance.add_argument_group("input options (give one)")
    _add_model_argument(performance_inputs)
    _add_curves_argument(
        performance_inputs,
        explain="(if a model is also provided, these are used only for graphing)",
    )
    _add_excel_argument(
        performance_inputs,
        as_option=True,
        explain=("The model is generated from it, so neither the model nor the curves are given."),
    )
    _add_gfm_envelopes_argument(performance)
    _add_output_argument(performance)
    _add_pcs_argument(performance)
    _add_only_dtr_argument(performance)
    _add_curves_only_argument(performance)
    _add_testing_argument(performance)
    dycov_logging.get_logger("CliParsers").debug("Added 'performance' subparser.")


def _add_excel2inputs_subparser(subparsers: argparse._SubParsersAction) -> None:
    """Adds the 'excel2inputs' subparser to the given subparsers action.

    Parameters
    ----------
    subparsers: argparse._SubParsersAction
        The subparsers action to which the 'excel2inputs' subparser will be added.
    """
    excel2inputs = subparsers.add_parser(
        "excel2inputs",
        help="Create the input files of a model from the workbook that describes it.",
    )
    _add_excel_argument(excel2inputs, is_required=True)
    _add_output_argument(
        excel2inputs,
        explain=(
            "The Dynawo and ReferenceCurves trees are written under it; "
            "defaults to the directory holding the workbook."
        ),
    )
    dycov_logging.get_logger("CliParsers").debug("Added 'excel2inputs' subparser.")


def _add_anonymize_subparser(subparsers: argparse._SubParsersAction) -> None:
    """Adds the 'anonymize' subparser to the given subparsers action.

    Parameters
    ----------
    subparsers: argparse._SubParsersAction
        The subparsers action to which the 'anonymize' subparser will be added.
    """
    anonymize = subparsers.add_parser(
        "anonymize",
        help="Generate a new set of curves from a given one, using generic "
        "variable names and with (optional) noise added.",
    )
    _add_curves_argument(anonymize, is_required=False)
    _add_output_argument(
        anonymize,
        explain=(
            "Its content is replaced by the anonymized curves, so it can be neither the "
            "--curves directory nor one that holds it."
        ),
        is_required=True,
    )
    _add_noisestd_argument(anonymize)
    _add_frequency_argument(anonymize)
    _add_results_argument(anonymize)
    _add_compression_argument(anonymize)
    _add_deripple_argument(anonymize)
    dycov_logging.get_logger("CliParsers").debug("Added 'anonymize' subparser.")


def _add_migrate_inputs_subparser(subparsers: argparse._SubParsersAction) -> None:
    """Adds the 'migrate_inputs' subparser to the given subparsers action.

    Parameters
    ----------
    subparsers: argparse._SubParsersAction
        The subparsers action to which the 'migrate_inputs' subparser will be added.
    """
    migrate_inputs = subparsers.add_parser(
        "migrate_inputs",
        help="Rename the magnitude keys of a producer's INI files to the names DyCoV reads.",
    )
    _add_inputs_argument(migrate_inputs)
    _add_dry_run_argument(migrate_inputs)
    dycov_logging.get_logger("CliParsers").debug("Added 'migrate_inputs' subparser.")
