#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# (c) 2026 RTE
# Developed by Grupo AIA
#     marinjl@aia.es
#     omsg@aia.es
#     demiguelm@aia.es
#

from pathlib import Path

import pytest

from dycov.gfm import report as gfm_report
from dycov.gfm.report import GFMTestReport, PcsReport
from dycov.gfm.verification.curves_compliance import DampedMode, EnvelopeCheck
from dycov.model.compliance import Compliance
from dycov.report import report


@pytest.fixture(autouse=True)
def _fiche_i18_revision(dtr_revision):
    """The Fiche I18 is one the revision 20260723 of the DTR adds."""
    dtr_revision("20260723")


def _test(
    compliance=None, envelope=None, modes=(), benchmark="S_VolAngStep1", oc="OC2", simulated=False
):
    return GFMTestReport(
        producer_name="Producer",
        pcs="PCS_RTE-I18z1",
        benchmark=benchmark,
        operating_condition=oc,
        magnitude="Ip",
        parameters=["P0 = 0.500 pu", "Δθ_grid = 6.360°", "t_90% = 10.000 ms"],
        compliance=compliance,
        envelope=envelope,
        modes=list(modes),
        simulated=simulated,
    )


class _Producer:
    def get_sim_type_str(self):
        return "gfm/BESS"

    def get_producer_path(self):
        return Path("examples/GFM/Fusion")


class _Parameters:
    def __init__(self, tmp_path):
        self._tmp_path = tmp_path

    def get_working_dir(self):
        return self._tmp_path / "working"

    def get_output_dir(self):
        return self._tmp_path / "Results"

    def get_producer(self):
        return _Producer()

    def is_emt(self):
        return False


def test_parameters_are_set_in_latex():
    assert gfm_report._parameter_row("Δθ_grid = -6.360°") == [
        r"\ensuremath{\Delta}\ensuremath{\theta}\_grid",
        r"-6.360\ensuremath{^\circ}",
    ]
    assert gfm_report._parameter_row("t_90% = 10.000 ms") == [r"t\_90\%", "10.000 ms"]


def test_summary_of_an_envelope_generation_gives_no_verdict():
    rows = gfm_report._summary_rows([_test()])

    assert rows == [
        ["Producer", r"PCS\_RTE-I18z1", r"S\_VolAngStep1", "OC2", "Envelopes generated"]
    ]


def test_summary_of_an_envelope_generation_tells_a_test_it_could_not_generate():
    [row] = gfm_report._summary_rows([_test(compliance=Compliance.InvalidTest)])

    assert row[-1] == Compliance.InvalidTest.to_str()


def test_page_of_a_generated_test():
    values = gfm_report._test_map(_test(), outputs_by_producer=False)

    assert values["testname"] == r"S\_VolAngStep1.OC2"
    assert values["figure"] == (
        "../Producer/PCS_RTE-I18z1/S_VolAngStep1/OC2/PCS_RTE-I18z1.S_VolAngStep1.OC2.png"
    )
    # The output of an envelope generation drops the directory of the producer
    assert (
        "run:../PCS_RTE-I18z1/S_VolAngStep1/OC2/PCS_RTE-I18z1.S_VolAngStep1.OC2.html"
        in values["link"]
    )
    assert not values["checked"]
    assert values["envelope"] is None


def test_page_of_a_checked_test():
    values = gfm_report._test_map(
        _test(
            Compliance.NonCompliant,
            EnvelopeCheck(True, 0.0, 0.0, 4.998),
            [DampedMode("Ip", "after", 2.0, 0.1, 0.12), DampedMode("Iq", "after", 1.2, 0.5, 0.3)],
        ),
        outputs_by_producer=True,
    )

    assert values["checked"]
    assert values["envelope"][:4] == ["Ip", "0.000", "4.998", "0.0000"]
    assert [row[-1] for row in values["modes"]] == [r"\textcolor{red}{ False }", "{ True }"]
    # The output of a performance verification keeps a directory by producer
    assert "run:../Producer/PCS_RTE-I18z1/S_VolAngStep1/OC2/" in values["link"]


@pytest.mark.parametrize(
    "test, curve",
    [
        (_test(), ""),
        (_test(Compliance.Compliant, EnvelopeCheck(True, 0.0, 0.0, 4.998)), "provided curve"),
        (
            _test(Compliance.Compliant, EnvelopeCheck(True, 0.0, 0.0, 4.998), simulated=True),
            "simulated curve",
        ),
    ],
)
def test_the_caption_names_the_curve_checked(test, curve):
    assert gfm_report._test_map(test, outputs_by_producer=True)["curve"] == curve


@pytest.mark.parametrize(
    "test, caption",
    [
        (_test(), "behind the effective reactance, all at Node~1."),
        (
            _test(Compliance.Compliant, EnvelopeCheck(True, 0.0, 0.0, 4.998)),
            "behind the effective reactance, with the provided curve, all at Node~1.",
        ),
        (
            _test(Compliance.Compliant, EnvelopeCheck(True, 0.0, 0.0, 4.998), simulated=True),
            "behind the effective reactance, with the simulated curve, all at Node~1.",
        ),
    ],
)
def test_the_caption_puts_every_curve_at_node_1(tmp_path, test, caption):
    gfm_report.prepare_pcs_report(
        PcsReport("Producer", "PCS_RTE-I18z1", "report.RTE-I18z1.tex", [test]),
        tmp_path,
        "gfm/BESS",
        outputs_by_producer=True,
    )

    page = (tmp_path / "Producer.report.PCS_RTE-I18z1.S_VolAngStep1.OC2.tex").read_text()
    assert caption in " ".join(page.split())


def test_create_pdf_renders_every_test_of_every_pcs(monkeypatch, tmp_path):
    compiled = []

    def fake_pdflatex(working_path, name):
        compiled.append(name)
        (working_path / f"{name}.pdf").write_text("pdf")
        return type("Proc", (), {"returncode": 0, "stderr": b""})()

    monkeypatch.setattr(report, "run_pdflatex", fake_pdflatex)
    pcs_reports = [
        PcsReport("Producer", "PCS_RTE-I18z1", "report.RTE-I18z1.tex", [_test(), _test(oc="OC3")]),
        PcsReport("Producer", "PCS_RTE-IGFM2", "report.RTE-IGFM2.tex", []),
    ]

    gfm_report.create_pdf(pcs_reports, _Parameters(tmp_path))

    latex_path = tmp_path / "working" / "Latex"
    main = (latex_path / "report.tex").read_text()
    section = (latex_path / "Producer.report.RTE-I18z1.tex").read_text()
    assert compiled == ["report", "report", "report"]
    assert (tmp_path / "Results" / "Reports" / "report.pdf").exists()
    assert "Envelopes generated" in main
    assert r"\input{Producer.report.RTE-I18z1}" in main
    assert "Producer.report.RTE-IGFM2" not in main
    assert "Dynawo~" not in main.split(r"\begin{document}")[0].split("lhead")[-1]
    assert "step_response_characteristics" not in main
    assert r"\input{Producer.report.PCS_RTE-I18z1.S_VolAngStep1.OC3}" in section
    assert r"\section{Results for PCS I18 (Producer)}" in section
    assert "a current at Node~1:" in section
    assert (latex_path / "Producer.report.PCS_RTE-I18z1.S_VolAngStep1.OC2.tex").exists()


def test_create_pdf_gives_a_page_only_to_the_tests_whose_envelopes_were_generated(
    monkeypatch, tmp_path
):
    def fake_pdflatex(working_path, name):
        (working_path / f"{name}.pdf").write_text("pdf")
        return type("Proc", (), {"returncode": 0, "stderr": b""})()

    monkeypatch.setattr(report, "run_pdflatex", fake_pdflatex)
    invalid = _test(compliance=Compliance.InvalidTest, oc="OC3")
    pcs_reports = [
        PcsReport("Producer", "PCS_RTE-I18z1", "report.RTE-I18z1.tex", [_test(), invalid])
    ]

    gfm_report.create_pdf(pcs_reports, _Parameters(tmp_path))

    latex_path = tmp_path / "working" / "Latex"
    section = (latex_path / "Producer.report.RTE-I18z1.tex").read_text()
    assert Compliance.InvalidTest.to_str() in (latex_path / "report.tex").read_text()
    assert "S_VolAngStep1.OC2" in section
    assert "S_VolAngStep1.OC3" not in section


def test_create_pdf_writes_no_report_when_no_envelope_was_generated(monkeypatch, tmp_path):
    monkeypatch.setattr(report, "run_pdflatex", lambda *args: pytest.fail("pdflatex ran"))
    invalid = _test(compliance=Compliance.InvalidTest)
    pcs_reports = [PcsReport("Producer", "PCS_RTE-I18z1", "report.RTE-I18z1.tex", [invalid])]

    gfm_report.create_pdf(pcs_reports, _Parameters(tmp_path))

    assert not (tmp_path / "Results" / "Reports").exists()


def test_a_section_without_tests_to_show_is_not_written(tmp_path):
    pcs_report = PcsReport("Producer", "PCS_RTE-I18z1", "report.RTE-I18z1.tex", [])

    assert (
        gfm_report.prepare_pcs_report(pcs_report, tmp_path, "gfm/BESS", outputs_by_producer=True)
        is None
    )
    assert list(tmp_path.iterdir()) == []


def test_create_pdf_fails_when_pdflatex_produces_no_report(monkeypatch, tmp_path):
    from dycov.report.LatexReportException import LatexReportException

    def failing_pdflatex(working_path, name):
        (working_path / f"{name}.log").write_text("! LaTeX Error")
        return type("Proc", (), {"returncode": 1, "stderr": b""})()

    monkeypatch.setattr(report, "run_pdflatex", failing_pdflatex)
    pcs_reports = [PcsReport("Producer", "PCS_RTE-I18z1", "report.RTE-I18z1.tex", [_test()])]

    with pytest.raises(LatexReportException):
        gfm_report.create_pdf(pcs_reports, _Parameters(tmp_path))
    assert (tmp_path / "Results" / "Reports" / "report.log").exists()


@pytest.mark.parametrize("users_own", [False, True])
def test_the_page_of_a_test_is_copied_once_whole_from_the_last_layer_that_has_it(
    monkeypatch, tmp_path, users_own
):
    """The sections of several producers may be prepared at the same time and read back the
    page of a test, so it is never written in place nor the tool's put back over the user's."""
    from dycov.files import manage_files

    monkeypatch.setattr(type(gfm_report.config), "get_config_dir", lambda self: tmp_path / "user")
    if users_own:
        user_page = tmp_path / "user" / "templates" / "reports" / "gfm" / "report.GFMTest.tex"
        user_page.parent.mkdir(parents=True)
        user_page.write_text("user page")
    latex_path = tmp_path / "Latex"
    latex_path.mkdir()
    copies = []
    monkeypatch.setattr(manage_files, "copy_file", lambda *args: pytest.fail("copied in place"))
    atomic_copy = manage_files.copy_file_atomically
    monkeypatch.setattr(
        manage_files,
        "copy_file_atomically",
        lambda source, target: copies.append(source) or atomic_copy(source, target),
    )

    gfm_report._copy_test_template(Path("templates/reports"), latex_path)

    assert len(copies) == 1
    page = (latex_path / "report.GFMTest.tex").read_text()
    assert (page == "user page") == users_own


@pytest.mark.parametrize("pcs", ["IGFM1", "IGFM2", "IGFM3", "IGFM4"])
def test_the_sections_of_the_power_park_modules_put_the_envelopes_at_node_1(pcs):
    section = (
        Path(gfm_report.__file__).parent.parent
        / "templates/reports/gfm/PPM"
        / f"PCS_RTE-{pcs}"
        / f"report.RTE-{pcs}.tex"
    ).read_text()

    assert "at Node~1." in section
    assert "PGU" not in section
