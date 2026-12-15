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
import logging
import tempfile
import time
import zipfile
from pathlib import Path
from typing import Optional

from dycov.configuration.cfg import config
from dycov.core.global_variables import ELECTRIC_PERFORMANCE, MODEL_VALIDATION
from dycov.core.parameters import Parameters
from dycov.curves import anonymizer
from dycov.excel import generator as excel_generator
from dycov.files import producer_ini_migration
from dycov.gfm.generator import GFMGeneration
from dycov.gfm.parameters import GFMParameters
from dycov.gfm.producer import GFMProducer
from dycov.gfm.verification.functional_tests import compare_csv_directories
from dycov.logging import dycov_logging
from dycov.validate.parameters import ValidationParameters
from dycov.validate.validation import Validation

# What each verification takes from a converted workbook, and the arguments that cannot be given
# alongside it: the workbook replaces them all. The rule lives here, and not in a mutually
# exclusive group, because argparse cannot express it for 'performance', where a model and curves
# are a valid combination with each other but not with a workbook.
_WORKBOOK_FLOWS = {
    MODEL_VALIDATION: {
        "purpose": "validate",
        "model": Path("Dynawo"),
        "reference": Path("ReferenceCurves"),
        "refuses": ("model", "curves", "reference"),
        "needs_metadata": True,
    },
    ELECTRIC_PERFORMANCE: {
        # Performance is a zone-3 workflow and needs no reference curves, so of everything the
        # conversion writes only that half is used.
        "purpose": "verify",
        "model": Path("Dynawo") / "Zone3",
        "reference": None,
        "refuses": ("model", "curves"),
        "needs_metadata": False,
    },
}


def handle_generate_gfm_envelopes_command(
    parser: argparse.ArgumentParser, args: argparse.Namespace
) -> int:
    """Handles the 'generate_gfm_envelopes' command.

    Generates the envelopes of the producer the arguments give.

    Parameters
    ----------
    parser: argparse.ArgumentParser
        The argument parser instance.
    args: argparse.Namespace
        Parsed command-line arguments.

    Returns
    -------
    int
        0 on success, 1 on failure.
    """
    logger = dycov_logging.get_logger("CommandHandlers")
    logger.info("Handling 'generate_gfm_envelopes' command.")
    if not args.producer_ini:
        logger.error("Missing arguments for 'generate_gfm_envelopes' command.")
        parser.error(
            "Missing arguments. Try 'dycov generate_gfm_envelopes -h' for more information."
        )

    producer_ini = Path(args.producer_ini)
    output_dir = producer_ini.parent / "Results" if args.output is None else Path(args.output)
    result_code = _generate_gfm_envelopes(
        output_dir=output_dir,
        producer_ini=producer_ini,
        emt=args.emt,
        user_pcs=args.pcs,
        only_dtr=args.only_dtr,
        functional_tests=args.functional_tests,
    )

    if result_code == -1:
        logger.critical("Validation failed. Check logs for details.")
        parser.error(
            "It is not possible to find the producer model or the producer curves. Exiting."
        )
    return result_code


def handle_validate_command(
    parser: argparse.ArgumentParser, args: argparse.Namespace, dwo_launcher: Path
) -> int:
    """Handles the 'validate' command.

    Initializes and runs a model validation based on the provided arguments.

    Parameters
    ----------
    parser: argparse.ArgumentParser
        The argument parser instance.
    args: argparse.Namespace
        Parsed command-line arguments.
    dwo_launcher: Path
        Path to the Dynawo launcher.
    """
    dycov_logging.get_logger("CommandHandlers").info("Handling 'validate' command.")
    if args.excel:
        return _verify_from_workbook(parser, args, dwo_launcher, MODEL_VALIDATION)
    if args.model and args.curves:
        parser.error("A model validation runs on a model or on curves, not on both.")
        return 1
    if _curves_only_without_model(parser, args):
        return 1

    producer_model: Optional[Path] = None
    producer_curves: Optional[Path] = None
    reference_curves: Optional[Path] = None
    output_dir: Optional[Path] = None

    if args.model:
        producer_model = Path(args.model)
        output_dir = args.output if args.output else producer_model.parent / "Results"
        dycov_logging.get_logger("CommandHandlers").debug(f"Producer model: {producer_model}")
    elif args.curves:
        producer_curves = Path(args.curves)
        output_dir = args.output if args.output else producer_curves.parent / "Results"
        dycov_logging.get_logger("CommandHandlers").debug(f"Producer curves: {producer_curves}")

    if args.reference:
        reference_curves = Path(args.reference)
        dycov_logging.get_logger("CommandHandlers").debug(f"Reference curves: {reference_curves}")

    if (not producer_model and not producer_curves) or not reference_curves:
        dycov_logging.get_logger("CommandHandlers").error(
            "Missing arguments for 'validate' command."
        )
        parser.error("Missing arguments. Try 'dycov validate -h' for more information.")
        return

    result_code = _run_verification(
        dwo_launcher=dwo_launcher,
        output_dir=output_dir,
        producer_model=producer_model,
        producer_curves=producer_curves,
        reference_curves=reference_curves,
        user_pcs=args.pcs,
        only_dtr=args.only_dtr,
        testing=args.testing,
        verification_type=MODEL_VALIDATION,
        curves_only=args.curves_only,
    )

    if result_code == -1:
        dycov_logging.get_logger("CommandHandlers").critical(
            "Validation failed. Check logs for details."
        )
        parser.error(
            "It is not possible to find the producer model or the producer curves. Exiting."
        )
    return result_code


def _curves_only_without_model(parser: argparse.ArgumentParser, args: argparse.Namespace) -> bool:
    """Whether --curves-only was asked for without a model, which leaves nothing to simulate."""
    if args.curves_only and not args.model:
        parser.error("--curves-only keeps the curves of the simulations, so it needs a model.")
        return True
    return False


def _convert_workbook(
    parser: argparse.ArgumentParser, workbook: Path, target: Path, purpose: str
) -> bool:
    """Write the inputs a workbook describes into *target*; False when it could not.

    Whatever the conversion refuses is reported as such — a workbook that is not an .xlsx, a row
    that is empty or not a number, a topology that is not supported — instead of surfacing later
    as a missing file.
    """
    logger = dycov_logging.get_logger("CommandHandlers")
    logger.info(f"Converting {workbook} into the inputs to {purpose}.")
    try:
        logger.info(excel_generator.generate(workbook, target))
    except zipfile.BadZipFile:
        parser.error(
            f"{workbook} is not a readable .xlsx workbook (a legacy .xls file has to be "
            f"saved as .xlsx first)."
        )
        return False
    except ValueError as e:
        parser.error(f"The workbook cannot be converted: {e}")
        return False
    return True


def _workbook_replaces(
    parser: argparse.ArgumentParser, args: argparse.Namespace, refuses: tuple
) -> bool:
    """Whether the workbook is the only input given; the ones it replaces are refused."""
    given = [name for name in refuses if getattr(args, name, None)]
    if given:
        pronoun = "it" if len(given) == 1 else "they"
        parser.error(
            f"The workbook provides the {' and '.join(given)}, so {pronoun} cannot be given "
            f"as well."
        )
        return False
    return True


def _verify_from_workbook(
    parser: argparse.ArgumentParser,
    args: argparse.Namespace,
    dwo_launcher: Path,
    verification_type: int,
) -> int:
    """Convert the workbook, then run the verification on what came out.

    The conversion goes to a temporary directory that is removed when the run ends: the input the
    user keeps is the workbook itself, and the report names it instead of the temporary copy. That
    directory sits next to the output, where the user chose to write, rather than in the system
    temporary directory, which current distributions keep in memory.
    """
    logger = dycov_logging.get_logger("CommandHandlers")
    flow = _WORKBOOK_FLOWS[verification_type]
    workbook = Path(args.excel)
    if not workbook.is_file():
        parser.error(f"Workbook not found: {workbook}")
        return 1
    if not _workbook_replaces(parser, args, flow["refuses"]):
        return 1

    output_dir = args.output if args.output else workbook.parent / "Results"
    scratch_parent = Path(output_dir).parent
    scratch_parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="dycov_excel2inputs_", dir=scratch_parent) as tmpdir:
        generated = Path(tmpdir)
        if not _convert_workbook(parser, workbook, generated, flow["purpose"]):
            return 1

        unfilled = (
            excel_generator.tests_without_metadata(generated) if flow["needs_metadata"] else []
        )
        if unfilled:
            parser.error(
                f"{len(unfilled)} test(s) have no curve metadata in the workbook, and DyCoV "
                f"cannot read their reference curves: {', '.join(unfilled[:4])}. Fill in the "
                f"metadata columns of the signal sheets."
            )
            return 1

        result_code = _run_verification(
            dwo_launcher=dwo_launcher,
            output_dir=output_dir,
            producer_model=generated / flow["model"],
            producer_curves=None,
            reference_curves=generated / flow["reference"] if flow["reference"] else None,
            user_pcs=args.pcs,
            only_dtr=args.only_dtr,
            testing=args.testing,
            verification_type=verification_type,
            producer_workbook=workbook,
            gfm_envelopes=getattr(args, "gfm_envelopes", None),
            curves_only=args.curves_only,
        )

    if result_code == -1:
        logger.critical("The verification failed. Check logs for details.")
        parser.error("It is not possible to generate the producer model from the workbook.")
    return result_code


def handle_performance_command(
    parser: argparse.ArgumentParser, args: argparse.Namespace, dwo_launcher: Path
) -> int:
    """Handles the 'performance' command.

    Analyzes the performance of a Dynawo model or its results.

    Parameters
    ----------
    parser: argparse.ArgumentParser
        The argument parser instance.
    args: argparse.Namespace
        Parsed command-line arguments.
    dwo_launcher: Path
        Path to the Dynawo launcher.
    """
    dycov_logging.get_logger("CommandHandlers").info("Handling 'performance' command.")
    if args.gfm_envelopes and not Path(args.gfm_envelopes).is_dir():
        parser.error(f"Grid Forming envelopes not found: {args.gfm_envelopes}")
        return 1
    if args.excel:
        return _verify_from_workbook(parser, args, dwo_launcher, ELECTRIC_PERFORMANCE)
    if _curves_only_without_model(parser, args):
        return 1

    producer_model: Optional[Path] = None
    producer_curves: Optional[Path] = None
    reference_curves: Optional[Path] = None
    output_dir: Optional[Path] = None

    if args.model:
        producer_model = Path(args.model)
        output_dir = args.output if args.output else producer_model.parent / "Results"
        dycov_logging.get_logger("CommandHandlers").debug(f"Producer model: {producer_model}")
        if args.curves:
            # With a model, the -c curves are used only for graphing (see the CLI help):
            # they ride the reference-curves channel, which the figures already plot as
            # an overlay and the performance validations never consume.
            reference_curves = Path(args.curves)
            dycov_logging.get_logger("CommandHandlers").debug(
                f"Producer curves (graphing only): {reference_curves}"
            )
    elif args.curves:
        producer_curves = Path(args.curves)
        output_dir = args.output if args.output else producer_curves.parent / "Results"
        dycov_logging.get_logger("CommandHandlers").debug(f"Producer curves: {producer_curves}")
    else:
        dycov_logging.get_logger("CommandHandlers").error(
            "Missing model or output directory for 'performance' command."
        )
        parser.error("Missing arguments. Try 'dycov performance -h' for more information.")
        return

    result_code = _run_verification(
        dwo_launcher=dwo_launcher,
        output_dir=output_dir,
        producer_model=producer_model,
        producer_curves=producer_curves,
        reference_curves=reference_curves,
        user_pcs=args.pcs,
        only_dtr=args.only_dtr,
        testing=args.testing,
        verification_type=ELECTRIC_PERFORMANCE,
        gfm_envelopes=args.gfm_envelopes,
        curves_only=args.curves_only,
    )

    if result_code == -1:
        dycov_logging.get_logger("CommandHandlers").critical(
            "Performance analysis failed. Check logs for details."
        )
        parser.error(
            "It is not possible to find the producer model or the producer curves. Exiting."
        )
    return result_code


def handle_excel2inputs_command(parser: argparse.ArgumentParser, args: argparse.Namespace) -> int:
    """Handles the 'excel2inputs' command.

    Writes the input files of a model — both zones and the reference curves — from the workbook
    that describes it.

    Parameters
    ----------
    parser: argparse.ArgumentParser
        The argument parser instance.
    args: argparse.Namespace
        Parsed command-line arguments.
    """
    logger = dycov_logging.get_logger("CommandHandlers")
    logger.info("Handling 'excel2inputs' command.")
    excel = Path(args.excel)
    if not excel.is_file():
        parser.error(f"Workbook not found: {excel}")
        return 1

    output = Path(args.output) if args.output else excel.parent
    logger.debug(f"Input files will be written under: {output}")
    try:
        report = excel_generator.generate(excel, output)
    except zipfile.BadZipFile:
        parser.error(
            f"{excel} is not a readable .xlsx workbook (a legacy .xls file has to be saved as "
            f".xlsx first)."
        )
        return 1
    except ValueError as e:
        parser.error(f"The workbook cannot be converted: {e}")
        return 1
    except Exception as e:
        if logger.isEnabledFor(logging.DEBUG):
            logger.exception("Error generating the input files")
        else:
            logger.error(f"Error generating the input files: {e}")
        parser.error(f"Failed to generate the input files: {e}")
        return 1

    logger.info(report)
    logger.info(f"Input files written under {output}")
    return 0


def handle_migrate_inputs_command(
    parser: argparse.ArgumentParser, args: argparse.Namespace
) -> int:
    """Handles the 'migrate_inputs' command.

    Renames the magnitude keys a producer's INI files declare to the names DyCoV reads, so a
    case written for an earlier version runs unchanged.

    Parameters
    ----------
    parser: argparse.ArgumentParser
        The argument parser instance.
    args: argparse.Namespace
        Parsed command-line arguments.
    """
    logger = dycov_logging.get_logger("CommandHandlers")
    logger.info("Handling 'migrate_inputs' command.")
    inputs = Path(args.inputs)
    if not inputs.exists():
        parser.error(f"Input files not found: {inputs}")
        return 1

    try:
        renamed = producer_ini_migration.migrate(inputs, dry_run=args.dry_run)
    except OSError as e:
        parser.error(f"Failed to migrate the input files: {e}")
        return 1

    if not renamed:
        logger.info(f"Nothing to rename under {inputs}.")
        return 0

    for ini_file, keys in renamed.items():
        logger.info(f"{ini_file}: {', '.join(keys)}")
    keys_renamed = sum(len(keys) for keys in renamed.values())
    outcome = "would be renamed" if args.dry_run else "renamed"
    logger.info(f"{keys_renamed} keys {outcome} in {len(renamed)} files.")
    return 0


def _anonymize_refusal(args: argparse.Namespace) -> str | None:
    """Why the arguments of anonymize cannot run, if they cannot: the output directory is
    emptied before the curves are read, so it can hold none of them."""
    if not args.curves and not args.results:
        return "anonymize needs the curves to anonymize: give --curves or --results."
    if args.curves:
        output, curves = Path(args.output).resolve(), Path(args.curves).resolve()
        if output == curves or output in curves.parents:
            return (
                "The output directory would replace the curves it anonymizes: choose one that "
                "neither is the --curves directory nor holds it."
            )
    return None


def handle_anonymize_command(parser: argparse.ArgumentParser, args: argparse.Namespace) -> int:
    """Handles the 'anonymize' command.

    Generates a new set of curves with generic variable names, optional noise,
    and optional simplification of the curve points.

    Parameters
    ----------
    parser: argparse.ArgumentParser
        The argument parser instance.
    args: argparse.Namespace
        Parsed command-line arguments.
    """
    dycov_logging.get_logger("CommandHandlers").info("Handling 'anonymize' command.")
    refusal = _anonymize_refusal(args)
    if refusal:
        parser.error(refusal)
        return 1
    try:
        anonymizer.anonymize(
            output_folder=Path(args.output),
            noisestd=args.noisestd,
            frequency=args.frequency,
            results=Path(args.results) if args.results else None,
            curves_folder=Path(args.curves) if args.curves else None,
            compression=args.compression,
            deripple=args.deripple,
        )
        dycov_logging.get_logger("CommandHandlers").info("Anonymization completed successfully.")
        result_code = 0
    except Exception as e:
        if dycov_logging.get_logger("CommandHandlers").isEnabledFor(logging.DEBUG):
            dycov_logging.get_logger("CommandHandlers").exception("Error during anonymization")
        else:
            dycov_logging.get_logger("CommandHandlers").error(f"Error during anonymization: {e}")
        parser.error(f"Failed to anonymize curves: {e}")
        result_code = 1
    return result_code


def _run_verification(
    dwo_launcher: Path,
    output_dir: Path,
    producer_model: Optional[Path],
    producer_curves: Optional[Path],
    reference_curves: Optional[Path],
    user_pcs: bool,
    only_dtr: bool,
    testing: bool,
    verification_type: int,
    producer_workbook: Optional[Path] = None,
    gfm_envelopes: Optional[Path] = None,
    curves_only: bool = False,
) -> int:
    """Initializes and runs a model validation or performance verification.

    This is a centralized function to handle both `_performance_verification`
    and `_model_validation` logic, reducing code duplication.

    Parameters
    ----------
    dwo_launcher: Path
        Path to the Dynawo launcher.
    output_dir: Path
        User output directory.
    producer_model: Optional[Path]
        Producer Model directory, if applicable.
    producer_curves: Optional[Path]
        Producer Curves directory, if applicable.
    reference_curves: Optional[Path]
        Reference Curves directory, if applicable.
    user_pcs: bool
        Flag indicating if PCS are included.
    only_dtr: bool
        If True, only create DTR files without running simulation.
    testing: bool
        If True, run in testing mode.
    verification_type: int
        Type of verification (MODEL_VALIDATION or ELECTRIC_PERFORMANCE).
    producer_workbook: Optional[Path]
        Workbook the producer inputs were generated from, if applicable.
    gfm_envelopes: Optional[Path]
        Directory of the Grid Forming envelopes to check the producer curves against, if given.
    curves_only: bool
        If True, run the simulations and keep their curves, without the checks or the report.

    Returns
    -------
    int
        Result code of the verification (0 for success, non-zero for failure).
    """
    dycov_logging.get_logger("CommandHandlers").info(
        f"Running verification of type: {verification_type}"
    )
    try:
        # Initialize Parameters for the tool
        params = ValidationParameters(
            launcher_dwo=dwo_launcher,
            producer_model=producer_model,
            producer_curves_path=producer_curves,
            reference_curves_path=reference_curves,
            selected_pcs=user_pcs,
            output_dir=output_dir,
            only_dtr=only_dtr,
            verification_type=verification_type,
            producer_workbook=producer_workbook,
            gfm_envelopes=gfm_envelopes,
            curves_only=curves_only,
        )
    except (ValueError, FileNotFoundError) as e:
        dycov_logging.get_logger("CommandHandlers").error(f"{e}")
        return 1

    dycov_logging.add_run_handler(params.get_working_dir())

    try:
        # Determine if the execution parameters are valid or complete based on the
        # verification type.
        is_ready = (
            params.is_valid()
            if verification_type == ELECTRIC_PERFORMANCE
            else params.is_complete()
        )

        if not is_ready:
            return -1

        use_parallel = config.get_boolean("Global", "parallel_pcs_validation", True)
        num_processes = config.get_int("Global", "parallel_num_processes", 4)

        # Initialize the Validation object
        validation = Validation(params)
        validation.set_testing(testing)

        start_time = time.time()
        validation.validate(use_parallel=use_parallel, num_processes=num_processes)
        end_time = time.time()

        parallel_status = "parallel" if use_parallel else "sequential"
        verification_name = (
            "Performance Verification"
            if verification_type == ELECTRIC_PERFORMANCE
            else "Model Validation"
        )
        dycov_logging.get_logger("CommandHandlers").info(
            f"{verification_name} completed in {end_time - start_time:.2f} seconds."
            f" ({parallel_status})"
        )

        # SUCCESS: always delete the temporary directory
        params.cleanup_working_dir()
        return 0

    except KeyboardInterrupt:
        dycov_logging.get_logger("CommandHandlers").error("Execution interrupted by user")
        # Keep artifacts if we are in DEBUG mode (rename to output_dir); otherwise, delete.
        params.cleanup_working_dir()
        return 130

    except Exception as e:
        if dycov_logging.get_logger("CommandHandlers").isEnabledFor(logging.DEBUG):
            dycov_logging.get_logger("CommandHandlers").exception("Error during verification")
        else:
            dycov_logging.get_logger("CommandHandlers").error(f"Error during verification: {e}")
        try:
            params.cleanup_working_dir()
        finally:
            pass

    # fallback
    return 1


def _generate_gfm_envelopes(
    output_dir: Path,
    producer_ini: Path,
    emt: bool,
    user_pcs: Optional[str],
    only_dtr: bool,
    functional_tests: Optional[str] = None,
) -> int:
    """Generates the envelopes and, if asked, compares them with a baseline.

    Parameters
    ----------
    output_dir: Path
        The directory the envelopes are written to.
    producer_ini: Path
        The producer's INI file.
    emt: bool
        Whether the envelopes are for EMT simulations.
    user_pcs: str, optional
        The only PCS to generate.
    only_dtr: bool
        Whether to leave out the PCS of the user's configuration directory.
    functional_tests: str, optional
        The directory of the envelopes to compare the generated ones with.

    Returns
    -------
    int
        0 on success, -1 when the producer is not a GFM one, 1 on any other failure. The
        working directory is removed at the end, or kept when running in debug, except when
        returning -1, when the producer declares no GFM parameters or when the envelopes
        differ from the baseline, which leave it in place.
    """
    logger = dycov_logging.get_logger("CommandHandlers")
    logger.info("Running generation of envelopes")
    run = None
    try:
        run = Parameters(None, user_pcs, output_dir, only_dtr)
        params = GFMParameters(run, GFMProducer(producer_ini), emt=emt)
        if not params.is_valid():
            return -1
        if not params.declares_unit_parameters():
            logger.error(
                f"{producer_ini} declares no [GFM Parameters] section: there are no parameters "
                "to generate the envelopes from"
            )
            return 1
        params.check_producer_values()
        params.warn_of_former_damping_keys()

        use_parallel = config.get_boolean("Global", "parallel_pcs_validation", True)
        num_processes = config.get_int("Global", "parallel_num_processes", 4)

        gfm = GFMGeneration(params)
        start_time = time.time()
        if not gfm.generate(use_parallel=use_parallel, num_processes=num_processes):
            logger.error("No envelope was generated")
            return 1
        logger.info(f"Generation completed in {time.time() - start_time:.2f} seconds.")

        if functional_tests and not _passes_functional_tests(output_dir, functional_tests):
            return 1

        run.cleanup_working_dir()
        return 0

    except Exception as e:
        if logger.isEnabledFor(logging.DEBUG):
            logger.exception("Error during generation")
        else:
            logger.error(f"Error during generation: {e}")
        if run is not None:
            try:
                run.cleanup_working_dir(preserve_on_debug=True)
            except Exception:
                pass
        return 1


def _passes_functional_tests(output_dir: Path, functional_tests: str) -> bool:
    """Whether the envelopes generated match those of a baseline directory.

    Parameters
    ----------
    output_dir: Path
        The directory of the generated envelopes.
    functional_tests: str
        The baseline directory.

    Returns
    -------
    bool
        True if every CSV of the baseline is matched.
    """
    logger = dycov_logging.get_logger("CommandHandlers")
    logger.info(
        f"Running Functional Tests comparing Output '{output_dir}' "
        f"against Baseline '{functional_tests}'..."
    )
    try:
        baseline_path = Path(functional_tests)
        if not baseline_path.exists():
            logger.error(f"Baseline directory not found: {baseline_path}")
            return False

        success, error_msg = compare_csv_directories(
            baseline_dir=baseline_path, output_dir=output_dir
        )
        if not success:
            logger.error(f"Functional test failed: {error_msg}")
            print(f"\n❌ FAILED: Functional tests found discrepancies.\n{error_msg}")
            return False

        logger.info("SUCCESS: All functional tests passed. Output matches baseline perfectly.")
        print("\n✅ SUCCESS: All functional tests passed. Output matches baseline perfectly.")
        return True
    except Exception as e:
        logger.exception(f"Unexpected error during functional testing: {e}")
        return False
