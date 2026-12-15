#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# (c) 2026 RTE
# Developed by Grupo AIA
#     marinjl@aia.es
#     omsg@aia.es
#     demiguelm@aia.es
#

import logging
import re
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from dycov.core.global_variables import (
    ELECTRIC_PERFORMANCE_BESS,
    MODEL_VALIDATION_PPM,
    REPORT_NAME,
)
from dycov.files import manage_files
from dycov.model.benchmark import Summary
from dycov.model.compliance import Compliance
from dycov.report import report
from dycov.report.curve_classification import is_setpoint
from dycov.report.types import FigureDescription


@pytest.fixture
def oc_results():
    return {
        "curves": pd.DataFrame(
            {"time": [0.0, 1.0, 2.0], "BusPDR_BUS_ActivePower": [0.0, 0.5, 1.0]}
        )
    }


@pytest.fixture
def figures_description():
    return {
        "PCS.Benchmark": [
            FigureDescription(
                name="fig_P",
                variables=[{"type": "bus", "variable": "ActivePower"}],
                ylabel="P [pu]",
            )
        ]
    }


def test_generate_figures_passes_zone_to_html(
    monkeypatch, tmp_path, oc_results, figures_description
):
    seen_zones = []
    monkeypatch.setattr(report.figure, "create_plot", lambda *a, **k: None)
    monkeypatch.setattr(
        report.html,
        "plotly_figures",
        lambda *a, **k: seen_zones.append(k.get("zone")) or ([], "", ""),
    )

    report._generate_figures(
        tmp_path,
        "Producer",
        figures_description,
        "PCS.Benchmark",
        oc_results,
        "PCS.Benchmark.OC",
        0.0,
        2.0,
        zone=1,
    )

    assert seen_zones == [1]


def test_generate_figures_default_zone(monkeypatch, tmp_path, oc_results, figures_description):
    seen_zones = []
    monkeypatch.setattr(report.figure, "create_plot", lambda *a, **k: None)
    monkeypatch.setattr(
        report.html,
        "plotly_figures",
        lambda *a, **k: seen_zones.append(k.get("zone")) or ([], "", ""),
    )

    report._generate_figures(
        tmp_path,
        "Producer",
        figures_description,
        "PCS.Benchmark",
        oc_results,
        "PCS.Benchmark.OC",
        0.0,
        2.0,
    )

    assert seen_zones == [0]


def test_generate_figures_passes_zone_to_the_pdf(
    monkeypatch, tmp_path, oc_results, figures_description
):
    seen_zones = []
    monkeypatch.setattr(
        report.figure, "create_plot", lambda *a, **k: seen_zones.append(k.get("zone"))
    )
    monkeypatch.setattr(report.html, "plotly_figures", lambda *a, **k: ([], "", ""))

    report._generate_figures(
        tmp_path,
        "Producer",
        figures_description,
        "PCS.Benchmark",
        oc_results,
        "PCS.Benchmark.OC",
        0.0,
        2.0,
        zone=1,
    )

    assert seen_zones == [1]


@pytest.mark.parametrize("in_pdf, expected_pdf_figures", [(True, ["fig_P"]), (False, [])])
def test_generate_figures_sends_every_figure_to_the_html_and_to_the_pdf_only_if_asked(
    monkeypatch, tmp_path, oc_results, in_pdf, expected_pdf_figures
):
    """#553: the power at InternalNode1 is always drawn in the HTML, and in the PDF only when
    it does not repeat the controlled power."""
    pdf_figures, html_figures = [], []
    monkeypatch.setattr(
        report.figure,
        "create_plot",
        lambda time, description, *a, **k: pdf_figures.append(description.name),
    )
    monkeypatch.setattr(
        report.html,
        "plotly_figures",
        lambda description, *a, **k: html_figures.append(description.name) or ([], "", ""),
    )
    figures_description = {
        "PCS.Benchmark": [
            FigureDescription(
                name="fig_P", variables="BusPDR_BUS_ActivePower", ylabel="P", in_pdf=in_pdf
            )
        ]
    }

    report._generate_figures(
        tmp_path,
        "Producer",
        figures_description,
        "PCS.Benchmark",
        oc_results,
        "PCS.Benchmark.OC",
        0.0,
        2.0,
        zone=1,
    )

    assert pdf_figures == expected_pdf_figures
    assert html_figures == ["fig_P"]


_OC = "PCS.Benchmark.OC"


def _zone1_figures() -> list:
    """The figures of a Zone 1 test whose converter controls InternalNode2, each naming the
    setpoint that drives what it draws."""
    return [
        FigureDescription(
            name="fig_V", variables=[{"type": "bus", "variable": "Voltage"}], ylabel="V"
        ),
        FigureDescription(
            name="fig_UIt",
            variables=[{"type": "generator", "variable": "VoltageNode2"}],
            ylabel="V",
            setpoint="VoltageSetpointPu",
        ),
        FigureDescription(
            name="fig_P",
            variables=[{"type": "generator", "variable": "ActivePowerControlledNode"}],
            ylabel="P",
            setpoint="ActivePowerSetpointPu",
        ),
        FigureDescription(
            name="fig_Q",
            variables=[{"type": "generator", "variable": "ReactivePowerControlledNode"}],
            ylabel="Q",
            setpoint="ReactivePowerSetpointPu",
        ),
    ]


def _setpoints_by_figure(figures: list) -> dict:
    """The setpoints each figure draws, for the figures that draw any."""
    setpoints = {
        fd.name: [v["variable"] for v in fd.variables if is_setpoint(v["variable"])]
        for fd in figures
    }
    return {name: names for name, names in setpoints.items() if names}


@pytest.mark.parametrize(
    "test_type, expected",
    [
        ("PSetpoint", {"fig_P": ["ActivePowerSetpointPu"]}),
        ("QSetpoint", {"fig_Q": ["ReactivePowerSetpointPu"]}),
        ("USetpoint", {"fig_UIt": ["VoltageSetpointPu"]}),
        ("Others", {}),
    ],
)
def test_a_setpoint_step_draws_its_setpoint_over_the_magnitude_it_drives_and_nowhere_else(
    set_user_option, test_type, expected
):
    """#554: SetPointStep.Active, .Reactive and .Voltage of Zone 1, and a test that steps no
    setpoint of the unit, such as a grid voltage step."""
    set_user_option(_OC, "setpoint_change_test_type", test_type)

    drawn = [report._with_stepped_setpoint(fd, _OC, 1) for fd in _zone1_figures()]

    assert _setpoints_by_figure(drawn) == expected


def test_a_test_without_a_type_draws_no_setpoint():
    drawn = [report._with_stepped_setpoint(fd, _OC, 1) for fd in _zone1_figures()]

    assert _setpoints_by_figure(drawn) == {}


def test_a_setpoint_step_draws_its_setpoint_over_a_curve_of_internal_node1(set_user_option):
    """A Zone 1 that compares InternalNode1, as the Fiche I16.2 does, draws the active power
    of the bus, which the figure names in full."""
    set_user_option(_OC, "setpoint_change_test_type", "PSetpoint")
    fig_p = FigureDescription(
        name="fig_P",
        variables="BusPDR_BUS_ActivePower",
        ylabel="P",
        setpoint="ActivePowerSetpointPu",
    )

    drawn = report._with_stepped_setpoint(fig_p, _OC, 1)

    assert drawn.variables == [
        {"type": "bus", "variable": "ActivePower"},
        {"type": "generator", "variable": "ActivePowerSetpointPu"},
    ]


def test_a_setpoint_step_of_zone_3_draws_no_setpoint(set_user_option):
    set_user_option(_OC, "setpoint_change_test_type", "PSetpoint")
    fig_p = FigureDescription(name="fig_P", variables="BusPDR_BUS_ActivePower", ylabel="P")

    assert report._with_stepped_setpoint(fig_p, _OC, 3) == fig_p


def _step_results(magnitude: str, setpoint: str, reference_carries_setpoint: bool) -> dict:
    curves = pd.DataFrame(
        {"time": [0.0, 1.0, 2.0], magnitude: [0.85, 0.82, 0.80], setpoint: [0.85, 0.80, 0.80]}
    )
    reference = curves if reference_carries_setpoint else curves.drop(columns=setpoint)
    return {"curves": curves, "reference_curves": reference}


def test_generate_figures_draws_the_setpoint_of_the_step_in_the_pdf_and_in_the_html(
    monkeypatch, set_user_option, tmp_path
):
    set_user_option(_OC, "setpoint_change_test_type", "PSetpoint")
    pdf_variables, html_variables = [], []
    monkeypatch.setattr(
        report.figure,
        "create_plot",
        lambda time, description, *a, **k: pdf_variables.append(description.variables),
    )
    monkeypatch.setattr(
        report.html,
        "plotly_figures",
        lambda description, *a, **k: html_variables.append(description.variables) or ([], "", ""),
    )

    report._generate_figures(
        tmp_path,
        "Producer",
        {"PCS.Benchmark": [_zone1_figures()[2]]},
        "PCS.Benchmark",
        _step_results("WT_GEN_ActivePowerControlledNode", "WT_GEN_ActivePowerSetpointPu", True),
        _OC,
        0.0,
        2.0,
        zone=1,
    )

    expected = [
        {"type": "generator", "variable": "ActivePowerControlledNode"},
        {"type": "generator", "variable": "ActivePowerSetpointPu"},
    ]
    assert pdf_variables == [expected]
    assert html_variables == [expected]


@pytest.mark.parametrize("reference_carries_setpoint", [True, False])
@pytest.mark.parametrize(
    "test_type, figure_description, magnitude, setpoint",
    [
        (
            "PSetpoint",
            _zone1_figures()[2],
            "WT_GEN_ActivePowerControlledNode",
            "WT_GEN_ActivePowerSetpointPu",
        ),
        (
            "USetpoint",
            _zone1_figures()[1],
            "WT_GEN_VoltageNode2",
            "WT_GEN_VoltageSetpointPu",
        ),
        (
            "USetpoint",
            FigureDescription(
                name="fig_V",
                variables=[{"type": "bus", "variable": "Voltage"}],
                ylabel="V",
                setpoint="VoltageSetpointPu",
            ),
            "BusPDR_BUS_Voltage",
            "WT_GEN_VoltageSetpointPu",
        ),
    ],
    ids=["active power", "voltage at InternalNode2", "voltage at InternalNode1"],
)
def test_generate_figures_draws_a_setpoint_step_whether_the_reference_carries_it_or_not(
    set_user_option,
    tmp_path,
    test_type,
    figure_description,
    magnitude,
    setpoint,
    reference_carries_setpoint,
):
    set_user_option(_OC, "setpoint_change_test_type", test_type)

    plotted_curves, figures = report._generate_figures(
        tmp_path,
        "Producer",
        {"PCS.Benchmark": [figure_description]},
        "PCS.Benchmark",
        _step_results(magnitude, setpoint, reference_carries_setpoint),
        _OC,
        0.0,
        2.0,
        zone=1,
    )

    assert (tmp_path / f"Producer_{figure_description.name}_{_OC}.pdf").exists()
    assert plotted_curves == [magnitude, setpoint]
    assert [div_id for div_id, _ in figures] == [figure_description.name]


def test_build_oc_notices_without_missing_or_warnings():
    notices, watermark = report._build_oc_notices({"missed_columns": []})

    assert notices == ""
    assert watermark == "\\SetWatermarkText{}"


def test_build_oc_notices_with_missed_columns():
    notices, watermark = report._build_oc_notices(
        {"missed_columns": ["Wind_Turbine_GEN_ActiveCurrentNode2"]}
    )

    assert "\\noindent\\textcolor{red}{Missing curves:}" in notices
    assert "\\item \\textcolor{red}{Wind\\_Turbine\\_GEN\\_ActiveCurrentNode2}" in notices
    assert watermark == "\\SetWatermarkText{INVALID}"


def test_build_oc_notices_without_reference_curves():
    notices, watermark = report._build_oc_notices(
        {"missed_columns": [], "incomplete_curves": True}
    )

    assert "\\noindent\\textcolor{red}{Missing curves:}" in notices
    assert "no reference curves" in notices
    assert watermark == "\\SetWatermarkText{INVALID}"


@pytest.mark.parametrize(
    "summary, says_why", [(Compliance.FaultDipUnachievable, True), (Compliance.Compliant, False)]
)
def test_the_page_of_a_test_whose_dip_is_out_of_reach_says_why_it_has_no_curves(summary, says_why):
    """#831: the page said only that the test had no figure, not that it was never simulated."""
    notices, watermark = report._build_oc_notices({"missed_columns": [], "summary": summary})

    assert ("the fault search found no impedance" in notices) is says_why
    assert watermark == "\\SetWatermarkText{}"


def test_build_oc_notices_without_reference_curves_and_with_missed_columns():
    notices, watermark = report._build_oc_notices(
        {"missed_columns": ["BusPDR_BUS_Voltage"], "incomplete_curves": True}
    )

    assert notices.count("Missing curves:") == 1
    assert "\\item \\textcolor{red}{BusPDR\\_BUS\\_Voltage}" in notices
    assert watermark == "\\SetWatermarkText{INVALID}"


def test_a_stable_test_is_labelled_as_such():
    assert report._stability_label(True) == "stable"


def test_a_test_whose_stability_is_unknown_is_labelled_not_available():
    assert report._stability_label("N/A") == "N/A"


def test_an_unstable_test_is_labelled_with_a_latex_command_in_red():
    label = report._stability_label(False)

    assert label == r"\textcolor{red}{unstable}"
    assert "\t" not in label


def test_main_template_of_a_verification_keeps_dynawo_and_the_step_response_appendix():
    templates = Path(report.__file__).resolve().parent.parent / "templates" / "reports"

    rendered = report.get_template(templates, REPORT_NAME).render(
        {"summaryReport": [], "reports": []}
    )

    assert r"using \Dynawo~\cite{Dynawo}" in rendered
    assert "step_response_characteristics" in rendered


def test_a_report_whose_tests_have_no_page_brings_the_logo_it_includes(tmp_path, monkeypatch):
    monkeypatch.setattr(type(report.config), "get_config_dir", lambda self: tmp_path / "config")

    class Producer:
        def is_dynawo_model(self):
            return False

        def get_producer_path(self):
            return tmp_path / "ProducerCurves"

        def has_reference_curves_path(self):
            return False

        def get_sim_type(self):
            return ELECTRIC_PERFORMANCE_BESS

        def get_sim_type_str(self):
            return "performance/BESS"

    class Parameters:
        def get_working_dir(self):
            return tmp_path

        def get_producer(self):
            return Producer()

        def get_sim_type(self):
            return ELECTRIC_PERFORMANCE_BESS

        def get_producer_workbook(self):
            return None

    (tmp_path / "Latex").mkdir()
    test_without_envelopes = Summary(
        producer_name="Producer",
        id=18,
        zone=1,
        pcs="PCS_RTE-I18z1",
        benchmark="S_VolAngStep1",
        operating_condition="OC2",
        compliance=Compliance.WithoutEnvelopes,
        report_name="report.RTE-I18z1.tex",
    )
    pcs_results = {"producer": "Producer", "report_name": "report.RTE-I18z1.tex"}

    report.create_pdf(
        [test_without_envelopes],
        {"Producer_PCS_RTE-I18z1": pcs_results},
        Parameters(),
        Path("templates/reports"),
        dry_run=True,
    )

    assert (tmp_path / "Latex" / "TSO_logo.pdf").is_file()


class _SummaryProducer:
    def is_dynawo_model(self):
        return True

    def get_producer_path(self):
        return Path("examples/Model/Wind/IECA2015/Dynawo")

    def has_reference_curves_path(self):
        return True

    def get_reference_path(self):
        return Path("examples/Model/Wind/IECA2015/ReferenceCurves")


class _SummaryParameters:
    def __init__(self, workbook=None):
        self._workbook = workbook

    def get_producer(self):
        return _SummaryProducer()

    def get_launcher_dwo(self):
        return Path("dynawo.sh")

    def get_producer_workbook(self):
        return self._workbook


def _logged_summary(caplog) -> str:
    [summary] = [record.getMessage() for record in caplog.records if record.name == "DyCoV.Report"]
    return summary


def test_the_summary_names_the_model_and_the_outcome_of_every_test(monkeypatch, caplog):
    monkeypatch.setattr(report.manage_files, "get_dynawo_version", lambda launcher: "2.0.0")
    tests = [
        Summary(
            producer_name="Producer",
            id=1,
            zone=3,
            pcs="PCS_RTE-I16z3",
            benchmark="USetPointStep",
            operating_condition="AReactance",
            compliance=Compliance.Simulated,
            report_name="report",
        )
    ]

    with caplog.at_level(logging.INFO, logger="DyCoV"):
        report.log_summary(tests, _SummaryParameters())

    summary = _logged_summary(caplog)
    assert "***Dynawo version: 2.0.0***" in summary
    assert "***Model dir: examples/Model/Wind/IECA2015/Dynawo***" in summary
    assert "***Reference curves dir: examples/Model/Wind/IECA2015/ReferenceCurves***" in summary
    [row] = [line for line in summary.splitlines() if "PCS_RTE-" in line]
    assert row.split()[1:4] == ["PCS_RTE-I16z3", "USetPointStep", "AReactance"]
    assert row[20 + 15 + 25 + 40 :].strip() == "Simulated"


def test_the_summary_of_a_workbook_names_the_workbook_alone(monkeypatch, caplog):
    monkeypatch.setattr(report.manage_files, "get_dynawo_version", lambda launcher: "2.0.0")

    with caplog.at_level(logging.INFO, logger="DyCoV"):
        report.log_summary([], _SummaryParameters(workbook=Path("Producer.xlsx")))

    summary = _logged_summary(caplog)
    assert "***Workbook: Producer.xlsx***" in summary
    assert "Model dir" not in summary
    assert "Reference curves dir" not in summary


@pytest.mark.parametrize("group_xfmrs, has_group_xfmr", [([], False), (None, True)])
def test_each_unit_draws_the_switched_line_closing_and_opening_for_the_jumps_of_the_scr(
    tmp_path, group_xfmrs, has_group_xfmr
):
    templates = (
        Path(report.__file__).resolve().parent.parent
        / "templates/revisions/20260723/reports/model/BESS/PCS_RTE-I16z1"
    )
    (tmp_path / "circuit_z1_switched_line.tikz").write_text(
        (templates / "circuit_z1_switched_line.tikz").read_text()
    )

    report._render_zone1_circuits(
        tmp_path, type("Producer", (), {"group_xfmrs": group_xfmrs}), 1, "Unit"
    )

    drawn_closing = (tmp_path / "Unit.circuit_z1_switched_line_closes.tikz").read_text()
    drawn_opening = (tmp_path / "Unit.circuit_z1_switched_line_opens.tikz").read_text()
    assert "[cspst]" in drawn_closing and "[ospst]" not in drawn_closing
    assert "[ospst]" in drawn_opening and "[cspst]" not in drawn_opening
    for drawn in (drawn_closing, drawn_opening):
        assert "BLOCK" not in drawn
        assert ("Group\\\\ transformer" in drawn) is has_group_xfmr

    report._render_zone1_circuits(
        tmp_path, type("Producer", (), {"group_xfmrs": [object()]}), 1, "Other"
    )

    assert (tmp_path / "Unit.circuit_z1_switched_line_closes.tikz").read_text() == drawn_closing
    assert (tmp_path / "Unit.circuit_z1_switched_line_opens.tikz").read_text() == drawn_opening
    assert (tmp_path / "Other.circuit_z1_switched_line_closes.tikz").exists()
    assert (tmp_path / "Other.circuit_z1_switched_line_opens.tikz").exists()


def test_no_report_of_a_pcs_defines_a_macro_its_copy_for_another_unit_would_define_again():
    templates = Path(report.__file__).resolve().parent.parent / "templates"
    reports_of_a_pcs = [
        path
        for path in templates.rglob("report.*.tex")
        if "reports" in path.relative_to(templates).parts
    ]

    assert reports_of_a_pcs
    for path in reports_of_a_pcs:
        assert "\\newcommand" not in path.read_text(encoding="utf-8"), path


_PACKAGED_REPORTS = Path(report.__file__).resolve().parent.parent / "templates"
_PCS_REPORTS = Path("reports/model/PPM/PCS_RTE-I16z3")


def _copy_the_templates(tmp_path: Path, monkeypatch, user_templates: dict) -> Path:
    config_dir = tmp_path / "config"
    user_dir = config_dir / "templates" / _PCS_REPORTS
    user_dir.mkdir(parents=True)
    for name, text in user_templates.items():
        (user_dir / name).write_text(text)
    monkeypatch.setattr(type(report.config), "get_config_dir", lambda self: config_dir)
    latex_dir = tmp_path / "Latex"
    latex_dir.mkdir()
    report.copy_pcs_latex_files(
        Path("templates/reports"), "model/PPM", "PCS_RTE-I16z3", "Producer", latex_dir
    )
    return latex_dir


def test_a_user_report_template_replaces_the_packaged_one_of_the_same_name(
    tmp_path, monkeypatch, set_user_option
):
    set_user_option("DTR", "current", "20240215")

    latex_dir = _copy_the_templates(
        tmp_path, monkeypatch, {"report.GridVoltageSwell.QMax.tex": "USER TEMPLATE"}
    )

    assert (latex_dir / "Producer.report.GridVoltageSwell.QMax.tex").read_text() == (
        "USER TEMPLATE"
    )
    packaged = _PACKAGED_REPORTS / _PCS_REPORTS / "report.GridVoltageSwell.QMin.tex"
    assert (latex_dir / "Producer.report.GridVoltageSwell.QMin.tex").read_text() == (
        packaged.read_text()
    )


def test_a_user_report_template_replaces_the_one_of_the_revision_of_the_dtr(
    tmp_path, monkeypatch, set_user_option
):
    set_user_option("DTR", "current", "20260723")

    latex_dir = _copy_the_templates(
        tmp_path, monkeypatch, {"report.GridVoltageDip.Qzero.tex": "USER TEMPLATE"}
    )

    assert (latex_dir / "Producer.report.GridVoltageDip.Qzero.tex").read_text() == (
        "USER TEMPLATE"
    )


@pytest.mark.parametrize(
    "order", [("PCS_RTE-I16z3", "PCS_RTE-F16z3"), ("PCS_RTE-F16z3", "PCS_RTE-I16z3")]
)
def test_a_file_of_the_user_that_several_pcs_share_is_the_one_every_pcs_copies(
    tmp_path, monkeypatch, set_user_option, order
):
    set_user_option("DTR", "current", "20240215")
    config_dir = tmp_path / "config"
    user_dir = config_dir / "templates" / "reports" / "model" / "PPM" / "PCS_RTE-F16z3"
    user_dir.mkdir(parents=True)
    (user_dir / "commonz3.tex").write_text("USER COMMON")
    monkeypatch.setattr(type(report.config), "get_config_dir", lambda self: config_dir)
    latex_dir = tmp_path / "Latex"
    latex_dir.mkdir()

    for name in order:
        report.copy_pcs_latex_files(
            Path("templates/reports"),
            "model/PPM",
            name,
            "Producer",
            latex_dir,
        )

        assert (latex_dir / "commonz3.tex").read_text() == "USER COMMON"


def test_the_report_warns_of_a_shared_file_the_user_holds_in_different_copies(tmp_path, caplog):
    for pcs, text in (("PCS_B", "B"), ("PCS_A", "A"), ("PCS_C", "A"), ("PCS_D", "D")):
        (tmp_path / pcs).mkdir()
        (tmp_path / pcs / "commonz3.tex").write_text(text)
        (tmp_path / pcs / "circuit_GridV.tikz").write_text("same")

    with caplog.at_level(logging.WARNING, logger="DyCoV"):
        report._warn_of_differing_user_shared_files(tmp_path)

    [warning] = [r.getMessage() for r in caplog.records if r.name == "DyCoV.Report"]
    assert warning == (
        "Your report templates hold different copies of commonz3.tex, which the pages of "
        "several PCS share: the report takes the one of PCS_A, not the copies of PCS_B, PCS_D"
    )


def _user_shared_commonz3(tmp_path: Path, monkeypatch, copies: dict) -> Path:
    config_dir = tmp_path / "config"
    for pcs, text in copies.items():
        user_dir = config_dir / "templates" / "reports" / "model" / "PPM" / pcs
        user_dir.mkdir(parents=True)
        (user_dir / "commonz3.tex").write_text(text)
    monkeypatch.setattr(type(report.config), "get_config_dir", lambda self: config_dir)
    latex_dir = tmp_path / "Latex"
    latex_dir.mkdir()
    return latex_dir


def test_a_shared_file_of_the_user_replaces_the_one_of_the_revision_of_the_dtr(
    tmp_path, monkeypatch
):
    delta = tmp_path / "delta"
    delta.mkdir()
    (delta / "commonz3.tex").write_text("REVISION COMMON")
    monkeypatch.setattr(report.manage_files, "dtr_delta_path", lambda path: delta)
    latex_dir = _user_shared_commonz3(tmp_path, monkeypatch, {"PCS_RTE-F16z3": "USER COMMON"})

    report.copy_pcs_latex_files(
        Path("templates/reports"),
        "model/PPM",
        "PCS_RTE-I16z3",
        "Producer",
        latex_dir,
    )

    assert (latex_dir / "commonz3.tex").read_text() == "USER COMMON"


def test_a_pcs_copies_the_shared_file_of_the_first_pcs_by_name_over_its_own(
    tmp_path, monkeypatch, set_user_option
):
    set_user_option("DTR", "current", "20240215")
    latex_dir = _user_shared_commonz3(
        tmp_path, monkeypatch, {"PCS_RTE-F16z3": "FIRST", "PCS_RTE-I16z3": "ITS OWN"}
    )

    report.copy_pcs_latex_files(
        Path("templates/reports"),
        "model/PPM",
        "PCS_RTE-I16z3",
        "Producer",
        latex_dir,
    )

    assert (latex_dir / "commonz3.tex").read_text() == "FIRST"


def test_the_pdf_of_the_report_warns_of_a_shared_file_the_user_holds_in_different_copies(
    tmp_path, monkeypatch, caplog
):
    from types import SimpleNamespace

    from dycov.core.global_variables import MODEL_VALIDATION_PPM

    _user_shared_commonz3(tmp_path, monkeypatch, {"PCS_A": "A", "PCS_B": "B"})
    monkeypatch.setattr(report, "_describe_run", lambda parameters: SimpleNamespace(lines=list))
    parameters = SimpleNamespace(
        get_working_dir=lambda: tmp_path,
        get_producer=lambda: SimpleNamespace(get_sim_type_str=lambda: "model/PPM"),
        get_sim_type=lambda: MODEL_VALIDATION_PPM,
    )

    with caplog.at_level(logging.WARNING, logger="DyCoV"):
        report.create_pdf([], {}, parameters, Path("templates/reports"), dry_run=True)

    [warning] = [r.getMessage() for r in caplog.records if r.name == "DyCoV.Report"]
    assert "different copies of commonz3.tex" in warning


def test_the_revision_of_the_dtr_replaces_the_packaged_report_template(
    tmp_path, monkeypatch, set_user_option
):
    set_user_option("DTR", "current", "20260723")

    latex_dir = _copy_the_templates(tmp_path, monkeypatch, {})

    delta = _PACKAGED_REPORTS / "revisions/20260723" / _PCS_REPORTS
    assert (latex_dir / "Producer.report.GridVoltageDip.Qzero.tex").read_text() == (
        (delta / "report.GridVoltageDip.Qzero.tex").read_text()
    )


def test_a_user_report_template_under_a_new_name_is_added_to_the_packaged_ones(
    tmp_path, monkeypatch, set_user_option
):
    set_user_option("DTR", "current", "20240215")

    latex_dir = _copy_the_templates(
        tmp_path, monkeypatch, {"report.GridVoltageSwell.QMaxBis.tex": "USER TEMPLATE"}
    )

    assert (latex_dir / "Producer.report.GridVoltageSwell.QMaxBis.tex").exists()
    assert (latex_dir / "Producer.report.GridVoltageSwell.QMax.tex").exists()


def test_the_report_templates_of_a_pcs_only_the_revision_of_the_dtr_has_are_copied(
    tmp_path, monkeypatch
):
    delta = tmp_path / "delta"
    delta.mkdir()
    (delta / "report.NewTest.OC.tex").write_text("REVISION TEMPLATE")
    monkeypatch.setattr(report.manage_files, "dtr_delta_path", lambda path: delta)
    monkeypatch.setattr(type(report.config), "get_config_dir", lambda self: tmp_path / "config")
    latex_dir = tmp_path / "Latex"
    latex_dir.mkdir()

    report.copy_pcs_latex_files(
        Path("templates/reports"),
        "model/PPM",
        "PCS_RTE-OnlyInTheRevision",
        "Producer",
        latex_dir,
    )

    assert (latex_dir / "Producer.report.NewTest.OC.tex").read_text() == "REVISION TEMPLATE"
    assert (latex_dir / "TSO_logo.pdf").exists()


class _CircuitPcs:
    def __init__(self, zone: int):
        self._zone = zone

    def get_name(self):
        return f"PCS_RTE-I16z{self._zone}"

    def get_zone(self):
        return self._zone


class _CircuitProducer:
    def __init__(
        self, group_xfmrs: list, dynawo_model: bool = True, controls_internal_node2: bool = True
    ):
        self.group_xfmrs = group_xfmrs
        self._dynawo_model = dynawo_model
        self._controls_internal_node2 = controls_internal_node2

    def get_category(self):
        return "B"

    def is_field_measurements(self):
        return False

    def is_dynawo_model(self):
        return self._dynawo_model

    def controls_internal_node2(self):
        return self._controls_internal_node2


_ZONE1_SCHEMATIC = "circuit_z1_setpoint.tikz"


def _latex_dir_with_the_zone1_schematic(tmp_path: Path) -> Path:
    shipped = (
        Path(report.__file__).resolve().parent.parent
        / "templates/reports/model/PPM/PCS_RTE-I16z1"
        / _ZONE1_SCHEMATIC
    )
    (tmp_path / _ZONE1_SCHEMATIC).write_text(shipped.read_text())
    (tmp_path / "report.tex").write_text("")
    return tmp_path


def _prepare(
    latex_dir: Path,
    zone: int,
    group_xfmrs: list,
    producer: str = "Producer",
    model: _CircuitProducer | None = None,
) -> None:
    pcs_results = {"producer": producer, "pcs": _CircuitPcs(zone)}
    model = model or _CircuitProducer(group_xfmrs)
    report._pcs_replace(latex_dir, pcs_results, "report.tex", model)


def _schematic_of(latex_dir: Path, unit: str = "Producer") -> str:
    return (latex_dir / f"{unit}.{_ZONE1_SCHEMATIC}").read_text()


def test_the_zone1_schematic_follows_the_zone1_model_when_a_zone3_pcs_gets_there_first(
    tmp_path,
):
    latex_dir = _latex_dir_with_the_zone1_schematic(tmp_path)

    _prepare(latex_dir, zone=3, group_xfmrs=[])
    _prepare(latex_dir, zone=1, group_xfmrs=["Group_Xfmr"])

    schematic = _schematic_of(latex_dir)
    assert "Group\\\\ transformer" in schematic
    assert "BLOCK" not in schematic


def test_the_zone1_schematic_draws_no_group_transformer_the_zone1_model_lacks(tmp_path):
    latex_dir = _latex_dir_with_the_zone1_schematic(tmp_path)

    _prepare(latex_dir, zone=1, group_xfmrs=[])

    schematic = _schematic_of(latex_dir)
    assert "transformer" not in schematic
    assert "BLOCK" not in schematic


def test_a_zone3_pcs_leaves_the_zone1_schematic_to_the_zone1_pcs(tmp_path):
    latex_dir = _latex_dir_with_the_zone1_schematic(tmp_path)
    template = (latex_dir / _ZONE1_SCHEMATIC).read_text()

    _prepare(latex_dir, zone=3, group_xfmrs=[])

    assert (latex_dir / _ZONE1_SCHEMATIC).read_text() == template
    assert not (latex_dir / f"Producer.{_ZONE1_SCHEMATIC}").exists()


def test_each_zone1_unit_draws_its_own_schematic_from_the_shared_template(tmp_path):
    latex_dir = _latex_dir_with_the_zone1_schematic(tmp_path)
    template = (latex_dir / _ZONE1_SCHEMATIC).read_text()

    _prepare(latex_dir, zone=1, group_xfmrs=["Group_Xfmr"], producer="Unit_A")
    _prepare(latex_dir, zone=1, group_xfmrs=[], producer="Unit_B")

    assert "Group\\\\ transformer" in _schematic_of(latex_dir, "UnitA")
    assert "transformer" not in _schematic_of(latex_dir, "UnitB")
    assert (latex_dir / _ZONE1_SCHEMATIC).read_text() == template


def test_the_report_of_a_unit_names_the_files_of_the_unit(tmp_path):
    latex_dir = _latex_dir_with_the_zone1_schematic(tmp_path)
    (latex_dir / "report.tex").write_text("{{ producercommand }}")

    _prepare(latex_dir, zone=1, group_xfmrs=[], producer="Unit_B")

    assert "\\renewcommand{\\ProducerFiles}{UnitB}" in (latex_dir / "report.tex").read_text()


@pytest.mark.parametrize(
    "controls_internal_node2, note",
    [(True, "~(InternalNode2)"), (False, "~(InternalNode1)")],
)
def test_the_captions_of_the_powers_of_a_zone1_model_name_the_node_it_controls(
    tmp_path, controls_internal_node2, note
):
    latex_dir = _latex_dir_with_the_zone1_schematic(tmp_path)
    (latex_dir / "report.tex").write_text("{{ producercommand }}")
    model = _CircuitProducer([], controls_internal_node2=controls_internal_node2)

    _prepare(latex_dir, zone=1, group_xfmrs=[], model=model)

    assert (
        f"\\renewcommand{{\\ControlledNodeNote}}{{{note}}}"
        in (latex_dir / "report.tex").read_text()
    )


@pytest.mark.parametrize(
    "zone, dynawo_model", [(1, False), (3, True)], ids=["curves without a model", "zone 3"]
)
def test_the_captions_name_no_node_the_tool_does_not_know_or_that_zone_3_has_not(
    tmp_path, zone, dynawo_model
):
    latex_dir = _latex_dir_with_the_zone1_schematic(tmp_path)
    (latex_dir / "report.tex").write_text("{{ producercommand }}")

    _prepare(latex_dir, zone=zone, group_xfmrs=[], model=_CircuitProducer([], dynawo_model))

    assert "\\renewcommand{\\ControlledNodeNote}{}" in (latex_dir / "report.tex").read_text()


@pytest.mark.parametrize("installation", ["PPM", "BESS"])
def test_every_caption_of_the_controlled_powers_of_zone1_names_the_node(installation):
    templates = Path(report.__file__).resolve().parent.parent / "templates/reports"
    common = (templates / f"model/{installation}/PCS_RTE-I16z1/commonz1.tex").read_text()

    for figure in ("fig_P", "fig_Q"):
        for macro in ("GridCurveDescriptionZone", "GridCurveZone"):
            entry = common.split(f"\\{macro}{{{figure}}}", 1)[1].split("\\GridCurve", 1)[0]
            assert "\\ControlledNodeNote." in entry, (macro, figure)
    assert "\\newcommand{\\ControlledNodeNote}{}" in (templates / "report.tex").read_text()


def _test_of(pcs: str, operating_condition: str = "OC", zone: int = 3) -> Summary:
    return Summary(
        producer_name="Producer",
        id=1,
        zone=zone,
        pcs=pcs,
        benchmark="Benchmark",
        operating_condition=operating_condition,
        compliance=Compliance.Compliant,
        report_name="report.tex",
    )


def test_a_pcs_whose_execution_was_aborted_leaves_the_others_in_the_report(tmp_path, caplog):
    (tmp_path / "Producer.report.RTE-I16z3.tex").write_text("")
    tests = [
        _test_of("PCS_RTE-I16z1", "First"),
        _test_of("PCS_RTE-I16z1", "Second"),
        _test_of("PCS_RTE-I16z3"),
    ]
    report_results = {
        "Producer_PCS_RTE-I16z1": {},
        "Producer_PCS_RTE-I16z3": {"producer": "Producer", "report_name": "report.RTE-I16z3.tex"},
    }

    with caplog.at_level(logging.WARNING, logger="DyCoV"):
        reports = report._get_reports(tests, report_results, tmp_path)

    assert reports == ["\\input{Producer.report.RTE-I16z3}"]
    [warning] = [r.getMessage() for r in caplog.records if r.name == "DyCoV.Report"]
    assert warning.endswith(
        "Producer PCS_RTE-I16z1: its execution was aborted, so the report has no page of its tests"
    )


def test_the_summary_table_breaks_across_pages_with_its_header_on_each():
    template = (
        Path(report.__file__).resolve().parent.parent / "templates/reports/report.tex"
    ).read_text()
    summary = template[
        template.index("\\section{Summary}") : template.index("{for report in reports}")
    ]

    assert "\\begin{longtable}" in summary
    assert "\\endhead" in summary
    assert "tabularx" not in summary


def test_every_image_of_the_report_itself_is_left_where_it_is_compiled(tmp_path):
    """The report draws a figure it does not find, under its name or that name with .pdf, as
    the placeholder of a figure missing, without an error (#891)."""
    template = (
        Path(report.__file__).resolve().parent.parent / "templates/reports/report.tex"
    ).read_text()
    images = re.findall(r"\\includegraphics(?:\[[^]]*\])?\{([^}]*)\}", template)
    templates = tmp_path / "templates"
    templates.mkdir()

    manage_files.copy_latex_files([templates], tmp_path, "Producer")

    assert images
    for image in images:
        assert (tmp_path / image).is_file() or (tmp_path / f"{image}.pdf").is_file(), image


def _parameters_of_a_run(working_dir: Path) -> SimpleNamespace:
    producer = SimpleNamespace(
        is_dynawo_model=lambda: False,
        has_reference_curves_path=lambda: False,
        get_producer_path=lambda: working_dir / "Producer",
        get_sim_type_str=lambda: "model/PPM",
    )
    return SimpleNamespace(
        get_working_dir=lambda: working_dir,
        get_producer=lambda: producer,
        get_producer_workbook=lambda: None,
        get_sim_type=lambda: MODEL_VALIDATION_PPM,
    )


def _report_of_a_run_whose_zone1_pcs_aborted(tmp_path, monkeypatch, latex_files: dict) -> str:
    monkeypatch.setattr(type(report.config), "get_config_dir", lambda self: tmp_path / "config")
    latex_dir = tmp_path / "Latex"
    latex_dir.mkdir()
    for name, text in latex_files.items():
        (latex_dir / name).write_text(text)
    tests = [
        _test_of("PCS_RTE-I16z1", "First", zone=1),
        _test_of("PCS_RTE-I16z3"),
    ]
    report_results = {
        "Producer_PCS_RTE-I16z1": {},
        "Producer_PCS_RTE-I16z3": {"producer": "Producer", "report_name": "report.RTE-I16z3.tex"},
    }

    report.create_pdf(
        tests, report_results, _parameters_of_a_run(tmp_path), Path("templates/reports"), True
    )
    return (latex_dir / "report.tex").read_text()


def test_the_report_inputs_the_common_file_of_a_zone_only_when_a_pcs_of_it_has_pages(
    tmp_path, monkeypatch
):
    """#851: the PCS of Zone 1 was aborted during its tests and copied no LaTeX file."""
    rendered = _report_of_a_run_whose_zone1_pcs_aborted(
        tmp_path, monkeypatch, {"commonz3.tex": "", "Producer.report.RTE-I16z3.tex": ""}
    )

    assert "commonz1" not in rendered
    assert "\\input{{commonz3}}" in rendered
    assert "\\input{Producer.report.RTE-I16z3}" in rendered


def test_the_report_has_its_logo_and_figures_when_no_pcs_copied_them(tmp_path, monkeypatch):
    """#851: every PCS of the run was aborted during its tests."""
    _report_of_a_run_whose_zone1_pcs_aborted(tmp_path, monkeypatch, {})

    assert sorted(path.name for path in (tmp_path / "Latex").iterdir()) == [
        "TSO_logo.pdf",
        "fig_placeholder.pdf",
        "report.tex",
        "step_response_characteristics.png",
    ]


def test_the_report_keeps_the_logo_a_pcs_copied_from_the_templates_of_the_user(
    tmp_path, monkeypatch
):
    _report_of_a_run_whose_zone1_pcs_aborted(tmp_path, monkeypatch, {"TSO_logo.pdf": "user logo"})

    assert (tmp_path / "Latex" / "TSO_logo.pdf").read_text() == "user logo"


def test_the_report_takes_the_logo_of_the_templates_of_the_user_when_no_pcs_copied_it(
    tmp_path, monkeypatch
):
    user_pcs = tmp_path / "config" / "templates" / "reports" / "model" / "PPM" / "PCS_RTE-I16z3"
    user_pcs.mkdir(parents=True)
    (user_pcs / "TSO_logo.pdf").write_text("user logo")

    _report_of_a_run_whose_zone1_pcs_aborted(tmp_path, monkeypatch, {})

    assert (tmp_path / "Latex" / "TSO_logo.pdf").read_text() == "user logo"
