#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# (c) 2023/24 RTE
# Developed by Grupo AIA
#     marinjl@aia.es
#     omsg@aia.es
#     demiguelm@aia.es
#

import logging
import os
import shutil
import signal
import subprocess
import time
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
import pandas as pd
from jinja2 import Environment, FileSystemLoader

from dycov._build_info import commit_id, version
from dycov.configuration.cfg import config
from dycov.core.global_variables import (
    CASE_SEPARATOR,
    ELECTRIC_PERFORMANCE_BESS,
    ELECTRIC_PERFORMANCE_PPM,
    ELECTRIC_PERFORMANCE_SM,
    MODEL_VALIDATION,
    MODEL_VALIDATION_BESS,
    MODEL_VALIDATION_PPM,
    REPORT_NAME,
)
from dycov.curves import naming
from dycov.files import manage_files, value_registry
from dycov.logging import dycov_logging
from dycov.model.compliance import Compliance
from dycov.report import figure, html
from dycov.report.curve_classification import get_curve_style
from dycov.report.LatexReportException import LatexReportException
from dycov.report.tables import (
    active_power_recovery,
    characteristics_response,
    compliance,
    conditions,
    ran_with,
    results,
    signal_error,
    solver,
    steady_state_error,
    summary,
    thresholds,
)
from dycov.report.types import FigureDescription
from dycov.validate.parameters import ValidationParameters
from dycov.validate.producer import ModelProducer
from dycov.validation import compared_curves


# --- Process registry for LaTeX compilation ---
class _ReportProcRegistry:
    """Tracks LaTeX (pdflatex) subprocesses to allow graceful termination."""

    procs: list[subprocess.Popen] = []

    @classmethod
    def add(cls, p: subprocess.Popen) -> None:
        cls.procs.append(p)

    @classmethod
    def discard(cls, p: subprocess.Popen) -> None:
        try:
            cls.procs.remove(p)
        except ValueError:
            pass


def terminate_all_children(timeout: float = 5.0) -> None:
    """Terminate any running pdflatex processes (best-effort, idempotent)."""
    procs = [p for p in list(_ReportProcRegistry.procs) if p and p.poll() is None]
    if not procs:
        return
    for p in procs:
        try:
            os.killpg(os.getpgid(p.pid), signal.SIGTERM)
        except Exception:
            try:
                p.terminate()
            except Exception:
                pass
    deadline = time.time() + max(0.0, timeout)
    for p in procs:
        rem = deadline - time.time()
        if rem <= 0:
            break
        try:
            p.wait(timeout=rem)
        except Exception:
            pass
    for p in procs:
        if p.poll() is None:
            try:
                os.killpg(os.getpgid(p.pid), signal.SIGKILL)
            except Exception:
                pass


def run_pdflatex(working_path: Path, report_name_noext: str):
    """Run pdflatex in a controllable way (as a process group) so we can terminate it on abort."""
    proc = subprocess.Popen(
        ["pdflatex", "-shell-escape", "-halt-on-error", report_name_noext],
        cwd=working_path,
        # A missing file makes pdflatex prompt for another name, which no one would answer
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        preexec_fn=os.setsid,
    )
    _ReportProcRegistry.add(proc)
    try:
        stdout, stderr = proc.communicate()

        class _CP:
            def __init__(self, returncode, stdout, stderr):
                self.returncode = returncode
                self.stdout = stdout
                self.stderr = stderr

        return _CP(proc.returncode, stdout, stderr)
    finally:
        _ReportProcRegistry.discard(proc)


# The first pass writes the table of contents and the second sets it, which moves the pages it
# lists: when the contents span several pages, as they do with a page per test, a third pass
# numbers them right
_PDFLATEX_PASSES = 3


def compile_pdf(working_path: Path):
    """Compiles the main report in the working path, as many times as its table of contents
    needs.

    Parameters
    ----------
    working_path: Path
        Directory where the report is compiled

    Returns
    -------
    object
        The outcome of the last pdflatex run, with its return code and its standard error
    """
    report_name = REPORT_NAME.replace(".tex", "")
    for _ in range(_PDFLATEX_PASSES):
        proc = run_pdflatex(working_path, report_name)
    return proc


def _get_verification_type(sim_type: int) -> str:
    if sim_type > MODEL_VALIDATION:
        return "Model Validation"
    return "Electrical Performance Verification"


def _get_model_type(sim_type: int) -> str:
    if sim_type == ELECTRIC_PERFORMANCE_SM:
        return "Synchronous Machines"

    elif sim_type == ELECTRIC_PERFORMANCE_PPM or sim_type == MODEL_VALIDATION_PPM:
        return "Power Park Modules"

    elif sim_type == ELECTRIC_PERFORMANCE_BESS or sim_type == MODEL_VALIDATION_BESS:
        return "Battery Energy Storage Systems"


def _create_pcs_reports(
    pcs_results: dict,
    output_path: Path,
    working_path: Path,
) -> bool:
    pcs = pcs_results["pcs"]
    producer = pcs.get_producer()
    producer.set_zone(pcs.get_zone(), pcs_results["producer"])
    report_name = f"{pcs_results['producer'].replace('_', '')}.{pcs_results['report_name']}"
    return (
        True
        if _create_full_tex(
            pcs_results,
            working_path,
            output_path,
            pcs.get_figures_description(),
            report_name,
            producer,
        )
        > 0
        else False
    )


def _get_reports(
    sorted_summary: list,
    report_results: dict,
    working_path: Path,
) -> list:
    reports = []
    aborted = set()
    for pcs in sorted_summary:
        key = f"{pcs.producer_name}_{pcs.pcs}"
        pcs_results = report_results.get(key)
        if not pcs_results:
            if key not in aborted:
                aborted.add(key)
                dycov_logging.get_logger("Report").warning(
                    f"{pcs.producer_name} {pcs.pcs}: its execution was aborted, so the report "
                    "has no page of its tests"
                )
            continue

        report_name = f"{pcs_results['producer'].replace('_', '')}.{pcs_results['report_name']}"
        if any(report_name.replace(".tex", "") in report for report in reports):
            continue

        if (working_path / report_name).exists():
            reports.append(f"\\input{{{report_name.replace('.tex', '')}}}")
    return reports


def copy_pcs_latex_files(
    path_latex_files: Path,
    sim_type_str: str,
    pcs_name: str,
    producer_name: str,
    working_path: Path,
) -> None:
    """Copies the LaTeX templates of a PCS to the working path: the tool's, then those of the
    revision of the DTR, then the user's, so each one replaces a template of the same name.

    Parameters
    ----------
    path_latex_files: Path
        Path to the LaTeX templates, relative to the tool and to the configuration directory
    sim_type_str: str
        Directory of the kind of verification and producer, e.g. 'model/BESS'
    pcs_name: str
        Name of the PCS
    producer_name: str
        Name of the producer, which prefixes the copied templates
    working_path: Path
        Directory where the report is compiled
    """
    latex_template_path = path_latex_files / sim_type_str / pcs_name

    latex_user_path = config.get_config_dir() / latex_template_path
    dycov_logging.get_logger("Report").debug(f"{pcs_name}: User LaTeX path:{latex_user_path}")
    latex_tool_path = Path(__file__).resolve().parent.parent / latex_template_path
    dycov_logging.get_logger("Report").debug(f"{pcs_name}: Tool LaTeX path:{latex_tool_path}")

    latex_delta_path = manage_files.dtr_delta_path(latex_tool_path)
    if latex_delta_path is not None:
        dycov_logging.get_logger("Report").debug(
            f"{pcs_name}: DTR delta LaTeX path:{latex_delta_path}"
        )

    layers = [
        layer
        for layer in (latex_tool_path, latex_delta_path, latex_user_path)
        if layer is not None and layer.exists()
    ]
    if not layers:
        dycov_logging.get_logger("Report").error(f"{pcs_name}: Latex Template do not exist")
        return

    manage_files.copy_latex_files(
        layers,
        working_path,
        producer_name.replace("_", ""),
        manage_files.user_shared_latex_files(latex_user_path.parent),
    )


def _build_notice_block(color: str, title: str, items: list) -> str:
    escaped_items = [item.replace("_", r"\_") for item in items]
    item_lines = "\n".join(
        f"    \\item \\textcolor{{{color}}}{{{item}}}" for item in escaped_items
    )
    return (
        f"\\noindent\\textcolor{{{color}}}{{{title}}}\n"
        "\\begin{itemize}\n"
        f"{item_lines}\n"
        "\\end{itemize}\n"
    )


def _build_oc_notices(oc_results: dict) -> tuple[str, str]:
    """Builds the notices block (missing curves, why a test has no curves, and warnings) and
    the watermark command of an operating-condition report page. Only missing curves invalidate
    the page."""
    notices = ""
    watermark = r"\SetWatermarkText{}"
    missing_curves = list(oc_results["missed_columns"])
    if oc_results.get("incomplete_curves"):
        missing_curves.insert(
            0, "no reference curves, the checks against a reference were not run"
        )
    if missing_curves:
        notices += _build_notice_block("red", "Missing curves:", missing_curves)
        watermark = r"\SetWatermarkText{INVALID}"
    if oc_results.get("summary") == Compliance.FaultDipUnachievable:
        notices += _build_notice_block(
            "orange",
            "Not simulated:",
            [
                "the fault search found no impedance that gives the voltage dip the test "
                "requires, so the test has no curves to compare"
            ],
        )
    return notices, watermark


def _pcs_replace(
    working_path: Path, pcs_results: dict, report_name: str, producer: ModelProducer
) -> int:
    # To avoid problems when compiling the LaTex doc, the name of the variables is abbreviated,
    #  eliminating potentially problematic characters and unnecessary information.
    producer_name = pcs_results["producer"].replace("_", "")
    thresholds_family = config.get_value(
        pcs_results["pcs"].get_name(), "setpoint_tracking_thresholds", ""
    )

    zone = pcs_results["pcs"].get_zone()
    _render_zone1_circuits(working_path, producer, zone, producer_name)
    operating_point_bus = "InternalNode1" if zone == 1 else "the PDR"

    subst_dict = {
        "producercommand": f"\\renewcommand{{\\Producer}}{{{pcs_results['producer']}}}"
        f"\\renewcommand{{\\ProducerFiles}}{{{producer_name}}}"
        f"\\renewcommand{{\\ControlledNodeNote}}{{{_controlled_node_note(producer, zone)}}}",
        "category": producer.get_category(),
    }
    subreports = []
    for (
        operating_condition,
        oc_results,
    ) in pcs_results.items():
        if not isinstance(oc_results, dict):
            continue

        # To avoid problems when compiling the LaTex doc, the name of the variables is abbreviated,
        #  eliminating potentially problematic characters and unnecessary information.
        operating_condition_ = operating_condition.replace(CASE_SEPARATOR, "").replace("_RTE-", "")

        html_link = f"./HTML/{pcs_results['producer']}.{operating_condition}.html"
        latex_link = f"\\href{{run:{html_link}}}{{html figures}}"
        subst_dict = subst_dict | {"link" + operating_condition_: latex_link}

        solver_map = solver.create_map(oc_results)
        results_map = results.create_map(oc_results)
        compliance_map = compliance.create_map(oc_results)
        thresholds_map = thresholds.create_map(
            oc_results, producer.is_field_measurements(), thresholds_family
        )
        error_map = signal_error.create_map(oc_results)
        steady_state_error_map = steady_state_error.create_map(oc_results)
        time_error_map = characteristics_response.create_map(oc_results)
        active_power_recovery_map = active_power_recovery.create_map(oc_results)

        oc_maps = {
            "solver": solver_map,
            "ranwith": ran_with.create_map(oc_results, operating_point_bus),
            "rm": results_map,
            "cm": compliance_map,
            "thm": thresholds_map,
            "em": error_map,
            "ssem": steady_state_error_map,
            "tem": time_error_map,
            "apr": active_power_recovery_map,
        }
        if "stabilized" in oc_results:
            oc_maps["stabilized"] = _stability_label(oc_results["stabilized"])
        subst_dict = subst_dict | {"producer": pcs_results["producer"].replace("_", r"\_")}
        subst_dict = subst_dict | {
            name + operating_condition_: value for name, value in oc_maps.items()
        }
        if "steady_state_threshold" not in subst_dict:
            subst_dict = subst_dict | {
                "steady_state_threshold": config.get_float("GridCode", "thr_final_ss_mae", 0.01)
                * 100
            }

        oc_report = config.get_value(operating_condition, "report_name")
        if oc_report is not None:
            benchmark, oc_name = operating_condition.split(CASE_SEPARATOR)[-2:]
            oc_report_name = f"{producer_name}.report.{operating_condition}.tex"
            if oc_results["summary"].show_report():
                subreports.append(f"\\input{{{oc_report_name.replace('.tex', '')}}}")

            oc_subst_dict2 = {k.replace("_", ""): v for k, v in subst_dict.items()}
            notices_block, watermark = _build_oc_notices(oc_results)
            oc_subst_dict2 |= {"missedColumns": notices_block}
            oc_subst_dict2 |= {"waterMarkText": watermark}
            # A template shared by every test of a PCS reads the maps of the test it renders
            # without the suffix that tells them apart in the whole-PCS dictionary.
            oc_subst_dict2 |= oc_maps
            oc_subst_dict2 |= {
                "benchmark": benchmark,
                "operatingcondition": oc_name,
                "link": latex_link,
                "conditions": conditions.create_map(
                    operating_condition, oc_results.get("ran_with")
                ),
                "trackedmagnitude": config.get_value(
                    operating_condition, "tracked_magnitude", ""
                ).replace("_", " "),
            }

            oc_template = get_template(working_path, f"{producer_name}.{oc_report}")
            oc_template.stream(oc_subst_dict2).dump(str(working_path / oc_report_name))

    subst_dict = subst_dict | {"subReports": subreports}
    # We want the LaTeX templates to be also valid LaTeX files before Jinja substitutions,
    # in order to compile them from the command line (for design purposes). Therefore, we
    # cannot use LaTeX's active characters to separate words in the Jinja placeholders. With
    # the following instruction we get the tool to use a character that separates words with
    # a valid (i.e. non-active LaTeX) character.
    template = get_template(working_path, report_name)
    subst_dict2 = {k.replace("_", ""): v for k, v in subst_dict.items()}
    template.stream(subst_dict2).dump(str(working_path / report_name))
    return len(subreports)


def _controlled_node_note(producer: ModelProducer, zone: int) -> str:
    """The node a Zone 1 unit controls, in parentheses, for the captions of its powers.

    Only a Dynawo model states that node: curves supplied without one leave the captions
    without it.
    """
    if zone != 1 or not producer.is_dynawo_model():
        return ""
    return "~(InternalNode2)" if producer.controls_internal_node2() else "~(InternalNode1)"


def _stability_label(stabilized: bool | str) -> str:
    if stabilized == "N/A":
        return "N/A"
    return "stable" if stabilized else r"\textcolor{red}{unstable}"


def get_template(path, template_file):
    latex_jinja_env = Environment(
        block_start_string="\\BLOCK{",
        block_end_string="}",
        variable_start_string="{{",
        variable_end_string="}}",
        comment_start_string="\\#{",
        comment_end_string="}",
        line_statement_prefix="$%",
        line_comment_prefix="%#",
        trim_blocks=True,
        autoescape=False,
        loader=FileSystemLoader(path),
    )

    template = latex_jinja_env.get_template(template_file)

    return template


def _render_zone1_circuits(
    working_path: Path, producer: ModelProducer, zone: int, prefix: str
) -> None:
    """Render the Zone-1 circuit schematics, hiding the Group_Xfmr when absent.

    Zone 1 omits the external group transformer when ConverterLVControl is false: the
    converter's own transformer already reaches the internal node, so the schematic
    must not draw an external one.

    Only the report of a Zone 1 PCS renders them, because its producer describes the Zone 1
    model, and each unit renders its own, named after it as its other files are: every PCS and
    every unit renders into the same LaTeX directory.
    """
    if zone != 1:
        return
    group_xfmrs = getattr(producer, "group_xfmrs", None)
    has_group_xfmr = group_xfmrs is None or len(group_xfmrs) > 0
    for tikz_name in ("circuit_z1_fault.tikz", "circuit_z1_setpoint.tikz"):
        if (working_path / tikz_name).exists():
            tikz_template = get_template(working_path, tikz_name)
            tikz_template.stream(hasgroupxfmr=has_group_xfmr).dump(
                str(working_path / f"{prefix}.{tikz_name}")
            )
    switched_line = working_path / "circuit_z1_switched_line.tikz"
    if switched_line.exists():
        tikz_template = get_template(working_path, switched_line.name)
        for action, closes in (("closes", True), ("opens", False)):
            tikz_template.stream(hasgroupxfmr=has_group_xfmr, closes=closes).dump(
                str(working_path / f"{prefix}.circuit_z1_switched_line_{action}.tikz")
            )


def _get_iq_last_val(plot_curves: list) -> float | None:
    """Return the last value of the first Iq curve found, or None."""
    for curve in plot_curves:
        if "ReactiveCurrentNode2" in curve["name"]:
            return curve["curve"][-1]
    return None


def _add_current_magnitude(plot_curves: list) -> None:
    """Compute |I| = hypot(Ip, Iq) and append it to plot_curves if both are present."""
    ip_curves = [c for c in plot_curves if "ActiveCurrentNode2" in c["name"]]
    iq_curves = [c for c in plot_curves if "ReactiveCurrentNode2" in c["name"]]
    if not ip_curves or not iq_curves:
        return

    curve_style = get_curve_style("modINode2")
    insert_pos = 0
    for ip, iq in zip(ip_curves, iq_curves):
        gen_id = ip["name"].split("_GEN_")[0] if "_GEN_" in ip["name"] else ""
        mag_name = f"{gen_id}_GEN_modINode2" if gen_id else "modINode2"
        plot_curves.insert(
            insert_pos,
            {
                "name": mag_name,
                "curve": list(np.hypot(ip["curve"], iq["curve"])),
                "color": curve_style.color,
                "style": curve_style.style,
            },
        )
        insert_pos += 1


def _inject_current_magnitude_df(curves: pd.DataFrame) -> pd.DataFrame:
    """Return a copy of curves with current_magnitude columns added if Ip and Iq are present."""
    ip_cols = [c for c in curves.columns if "ActiveCurrentNode2" in c]
    iq_cols = [c for c in curves.columns if "ReactiveCurrentNode2" in c]
    if not ip_cols or not iq_cols:
        return curves

    curves = curves.copy()
    for ip_col, iq_col in zip(ip_cols, iq_cols):
        gen_id = ip_col.split("_GEN_")[0] if "_GEN_" in ip_col else ""
        mag_name = f"{gen_id}_GEN_modINode2" if gen_id else "modINode2"
        curves[mag_name] = np.hypot(curves[ip_col], curves[iq_col])
    return curves


def _with_stepped_setpoint(
    figure_description: FigureDescription, operating_condition: str, zone: int
) -> FigureDescription:
    """The figure as the test draws it: in a setpoint step, the figure of the magnitude the
    stepped setpoint drives also draws that setpoint, both as simulated and as the reference
    curves carry it, which is how a reference that stepped another setpoint shows."""
    test_type = config.get_value(operating_condition, "setpoint_change_test_type")
    stepped = compared_curves.setpoint_stepped_by(zone, test_type)
    if stepped is None or figure_description.setpoint != stepped:
        return figure_description
    return replace(
        figure_description,
        variables=[
            *_as_typed_variables(figure_description.variables),
            {"type": "generator", "variable": stepped},
        ],
    )


def _as_typed_variables(variables: str | list) -> list:
    """The variables of a figure as a list of typed ones, which is what a figure that draws
    more than one curve takes: a curve of the bus named in full becomes the bus variable."""
    if isinstance(variables, str):
        return [{"type": "bus", "variable": variables.removeprefix(naming.INTERNAL_BUS_PREFIX)}]
    return variables


def _generate_figures(
    working_path: Path,
    producer_name: str,
    figures_description: dict,
    figure_key: str,
    oc_results: dict,
    operating_condition: str,
    xmin: float,
    xmax: float,
    zone: int = 0,
) -> tuple[list, list]:
    plotted_curves = list()
    figures = list()

    curves = _inject_current_magnitude_df(oc_results["curves"])
    if "reference_curves" in oc_results:
        reference_curves = oc_results["reference_curves"]
    else:
        reference_curves = None

    for figure_description in figures_description[figure_key]:
        figure_description = _with_stepped_setpoint(figure_description, operating_condition, zone)
        plot_curves = figure.get_curves2plot(figure_description.variables, curves)
        if len(plot_curves) == 0:
            continue
        _add_current_magnitude(plot_curves)
        iq_last_val = _get_iq_last_val(plot_curves)

        if figure_description.in_pdf:
            plot_reference_curves = None
            if reference_curves is not None:
                plot_reference_curves = figure.get_curves2plot(
                    figure_description.variables, reference_curves, is_reference=True
                )
            figure.create_plot(
                list(curves["time"]),
                figure_description,
                plot_curves,
                list(reference_curves["time"]) if reference_curves is not None else None,
                plot_reference_curves,
                {"min": xmin, "max": xmax},
                working_path
                / (f"{producer_name}_{figure_description.name}_{operating_condition}.pdf"),
                oc_results,
                band_ref_val=iq_last_val,
                zone=zone,
            )

        try:
            html_curves, div_id, html_figure = html.plotly_figures(
                figure_description,
                curves,
                reference_curves,
                oc_results,
                band_ref_val=iq_last_val,
                zone=zone,
            )
            plotted_curves.extend(html_curves)
            if html_figure:
                figures.append((div_id, html_figure))
        except Exception as e:
            dycov_logging.get_logger("Report").error(
                f"{figure_description.name}.{operating_condition}: "
                "A non fatal error occurred while generating the plotly figures"
            )
            dycov_logging.get_logger("Report").exception(
                f"{figure_description.name}.{operating_condition}: {e}"
            )

    return plotted_curves, figures


def _create_full_tex(
    pcs_results: dict,
    working_path: Path,
    output_path: Path,
    figures_description: dict,
    report_name: str,
    producer: ModelProducer,
) -> int:
    """Creates the pcs LaTeX report.

    Parameters
    ----------
    pcs_results: dict
        Results of the validations applied in the pcs
    working_path: Path
        Temporal working path
    output_path: Path
        Final output path
    figures_description: dict
        Description of every figure to plot by PCS
    report_name: str
        Name of the LaTex file template
    producer: Producer
        Producer model
    """
    for operating_condition, oc_results in pcs_results.items():
        if not isinstance(oc_results, dict):
            continue
        oc_results = manage_files.take_curves_back(oc_results)

        figure_key = operating_condition.rsplit(".", 1)[0]
        if figure_key not in figures_description:
            dycov_logging.get_logger("Report").warning("Curves of " + figure_key + " do not exist")
            continue

        if oc_results["curves"] is None:
            continue

        unit_characteristics = value_registry.unit_characteristics(producer, oc_results["udim"])
        unit_characteristics["Unom"] = producer.u_nom

        xmin, xmax = figure.get_common_time_range(
            operating_condition,
            unit_characteristics,
            figures_description,
            oc_results,
        )
        if config.get_boolean("Debug", "show_figs_t0", False):
            xmin = None
        if config.get_boolean("Debug", "show_figs_tend", False):
            xmax = None

        plotted_curves, figures = _generate_figures(
            working_path,
            pcs_results["producer"],
            figures_description,
            figure_key,
            oc_results,
            operating_condition,
            xmin,
            xmax,
            zone=pcs_results.get("zone", 0),
        )
        try:
            if config.get_boolean("Debug", "plot_all_curves_in_html", False):
                figures.extend(
                    html.plotly_all_curves(
                        plotted_curves, oc_results, zone=pcs_results.get("zone", 0)
                    )
                )
            html.create_html(pcs_results["producer"], figures, operating_condition, output_path)
        except Exception:
            dycov_logging.get_logger("Report").exception(
                f"{operating_condition}: "
                "A non fatal error occurred while generating the HTML report"
            )

    return _pcs_replace(working_path, pcs_results, report_name, producer)


@dataclass(frozen=True)
class _RunDescription:
    """What a run ran on, as the summary of the log and the one of the report state it."""

    timestamp: str
    dtr_revision: str
    dynawo_version: str | None
    model_label: str
    model_template: str
    reference_template: str | None

    def lines(self) -> list:
        lines = [
            f"Run on: {self.timestamp}",
            f"Dycov version: {version} commit: {commit_id}",
            f"DTR revision: {self.dtr_revision}",
        ]
        if self.dynawo_version:
            lines.append(f"Dynawo version: {self.dynawo_version}")
        lines.append(f"{self.model_label}: {self.model_template}")
        if self.reference_template:
            lines.append(f"Reference curves dir: {self.reference_template}")
        return lines


def _latex_escaped(text: str) -> str:
    return text.replace("\\", "\\textbackslash")


def _describe_run(parameters: ValidationParameters) -> _RunDescription:
    timestamp = time.strftime("%Y-%m-%d %H:%M %Z", time.localtime(time.time()))
    dtr_revision = config.get_value("DTR", "current")
    producer = parameters.get_producer()
    dynawo_version = None
    if producer.is_dynawo_model():
        dynawo_version = _latex_escaped(
            str(manage_files.get_dynawo_version(parameters.get_launcher_dwo()))
        )

    workbook = parameters.get_producer_workbook()
    if workbook:
        # The model and its reference curves were generated into a directory that is removed
        # when the run ends, so the input worth naming is the workbook they came from.
        return _RunDescription(
            timestamp,
            dtr_revision,
            dynawo_version,
            "Workbook",
            _latex_escaped(str(workbook)),
            None,
        )

    reference_template = None
    if producer.has_reference_curves_path():
        reference_template = _latex_escaped(str(producer.get_reference_path()))
    return _RunDescription(
        timestamp,
        dtr_revision,
        dynawo_version,
        "Model dir",
        _latex_escaped(str(producer.get_producer_path())),
        reference_template,
    )


def _summary_log(summary_list: list, run: _RunDescription) -> None:
    header_txt = "\n\n\nSummary Report\n==============\n\n"
    header_txt += "".join(f"***{line}***\n" for line in run.lines())

    header_txt += (
        "\n\n"
        f"{'Producer':20}{'PCS':15}{'Benchmark':25}"
        f"{'Operating Condition':40}{'Overall Result':30}\n"
    )
    header_txt += "-" * (20 + 15 + 25 + 40 + 30)
    header_txt += "\n"

    body_txt = ""
    for i in summary_list:
        body_txt += (
            f"{i.producer_name:20}{i.pcs:15}{i.benchmark:25}"
            f"{i.operating_condition:40}{i.compliance.to_str():30}\n"
        )
    body_txt += "\n"
    # Show the summary report on the console and save it to file
    dycov_logging.get_logger("Report").info(f"{header_txt + body_txt}")


def clean_latex_outputs(working_path: Path) -> None:
    """Deletes the auxiliary files of the LaTeX compilation, and its log once the PDF exists."""
    extensions_to_clean = [
        "*.toc",
        "*.aux",
        "*.out",
        "*.bbl",
        "*.blg",
        "*.run.xml",
        "*.bcf",
    ]
    # If the PDF report exists delete all log files
    pdf_file = working_path / (REPORT_NAME.split(CASE_SEPARATOR)[0] + ".pdf")
    if pdf_file.exists():
        extensions_to_clean.append("*.log")

    for ext in extensions_to_clean:
        for file_to_delete in working_path.glob(ext):
            try:
                file_to_delete.unlink()
            except OSError as e:
                dycov_logging.get_logger("Report").warning(f"Error deleting {file_to_delete}: {e}")


def prepare_pcs_report(
    pcs_results: dict, parameters: ValidationParameters, path_latex_files: Path
) -> None:
    """Prepares the report for the PCS validation.

    This includes copying LaTeX templates, generating figures, and creating
    intermediate PCS reports


    Parameters
    ----------
    pcs_results: dict
        Results of the PCS validation
    parameters: ValidationParameters
        Validation parameters
    path_latex_files: Path
        Path to the LaTex templates
    """
    output_path = parameters.get_working_dir() / "Reports"
    working_path = parameters.get_working_dir() / "Latex"

    copy_pcs_latex_files(
        path_latex_files,
        parameters.get_producer().get_sim_type_str(),
        pcs_results["pcs"].get_name(),
        pcs_results["producer"],
        working_path,
    )

    _create_pcs_reports(
        pcs_results,
        output_path,
        working_path,
    )


def log_summary(sorted_summary: list, parameters: ValidationParameters) -> None:
    """Logs the summary of the run, the one the report opens with, without the report.

    Parameters
    ----------
    sorted_summary: list
        Sorted list of the overall test results per pcs
    parameters: ValidationParameters
        Validation parameters
    """
    _summary_log(sorted_summary, _describe_run(parameters))


def _warn_of_differing_user_shared_files(user_templates: Path) -> None:
    for name, copies in manage_files.differing_user_shared_latex_files(user_templates).items():
        taken, *others = copies
        left_aside = "the copy" if len(others) == 1 else "the copies"
        dycov_logging.get_logger("Report").warning(
            f"Your report templates hold different copies of {name}, which the pages of several "
            f"PCS share: the report takes the one of {taken.parent.name}, not {left_aside} of "
            + ", ".join(copy.parent.name for copy in others)
        )


def _common_input(working_path: Path, zone: int, zones: set) -> str:
    """The input of the file the pages of a zone share, when a PCS of the zone prepared its
    pages: a PCS whose execution was aborted during its tests leaves none, nor any page, and the
    Grid Forming PCS of zone 1 bring none."""
    if zone not in zones or not (working_path / f"commonz{zone}.tex").exists():
        return ""
    return f"\\input{{{{commonz{zone}}}}}"


def create_pdf(
    sorted_summary: list,
    report_results: dict,
    parameters: ValidationParameters,
    path_latex_files: Path,
    dry_run: bool = False,
) -> None:
    """Creates the dycov final report.

    Parameters
    ----------
    sorted_summary: list
        Sorted list of the overall test results per pcs (compliance/non-compliance)
    report_results: dict
        Results of the validations applied in each pcs
    parameters: Parameters
        Temporal working path
    path_latex_files: Path
        Path to the LaTex templates
    dry_run: bool
        If True, skip the actual PDF generation (useful for testing/report design)
    """

    output_path = parameters.get_working_dir() / "Reports"
    working_path = parameters.get_working_dir() / "Latex"

    latex_root_path = Path(__file__).resolve().parent.parent / path_latex_files
    user_templates = (
        config.get_config_dir() / path_latex_files / parameters.get_producer().get_sim_type_str()
    )
    dycov_logging.get_logger("Report").debug(f"Root LaTeX path:{latex_root_path}")
    if latex_root_path.exists():
        shutil.copy(latex_root_path / REPORT_NAME, working_path)
        manage_files.leave_latex_assets(
            working_path, manage_files.user_shared_latex_files(user_templates)
        )
    else:
        dycov_logging.get_logger("Report").error("Latex Template do not exist")
        return

    reports = _get_reports(sorted_summary, report_results, working_path)
    _warn_of_differing_user_shared_files(user_templates)

    run = _describe_run(parameters)
    summary_description = "".join(f"{line} \\\\" for line in run.lines())
    _summary_log(sorted_summary, run)
    summary_map = summary.create_map(sorted_summary)

    zones = set(summary_item.zone for summary_item in sorted_summary)
    commonz1_include = _common_input(working_path, 1, zones)
    commonz3_include = _common_input(working_path, 3, zones)

    oc_template = get_template(working_path, REPORT_NAME)
    oc_template.stream(
        {
            "commonz1": commonz1_include,
            "commonz3": commonz3_include,
            "summary_description": summary_description.replace("_", r"\_"),
            "summaryReport": summary_map,
            "reports": reports,
            "verificationtype": _get_verification_type(parameters.get_sim_type()),
            "modeltype": _get_model_type(parameters.get_sim_type()),
        }
    ).dump(str(working_path / REPORT_NAME))

    if dry_run:
        dycov_logging.get_logger("Report").info("Dry run enabled - skipping PDF generation.")
        return

    proc = compile_pdf(working_path)

    if dycov_logging.get_logger("Report").getEffectiveLevel() != logging.DEBUG:
        clean_latex_outputs(working_path)

    dycov_logging.get_logger("Report").debug(proc.stderr.decode("utf-8"))
    report_moved = manage_files.move_report(working_path, output_path, REPORT_NAME)
    if proc.returncode != 0 or not report_moved:
        dycov_logging.get_logger("Report").error("PDFLatex Error.")
        raise LatexReportException("pdflatex did not produce the final report.")

    dycov_logging.get_logger("Report").info("PDF done.")
