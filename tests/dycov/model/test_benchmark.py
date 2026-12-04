#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# (c) 2026 RTE
# Developed by Grupo AIA
#     marinjl@aia.es
#     omsg@aia.es
#     demiguelm@aia.es
#
"""Tests for the Benchmark: its construction, its report figures and its compliance labels."""

from pathlib import Path

import pytest

from dycov.configuration.cfg import Config
from dycov.model import benchmark
from dycov.model.benchmark import (
    Benchmark,
    _compliance_for_missing_curves,
    _compliance_for_simulation_error,
)
from dycov.model.compliance import Compliance
from dycov.model.parameters import CurvesAvailability, SimulationError
from dycov.report.types import CheckBand, FrequencyBand

_PCS_BENCHMARK = "PCS.Bench"
_INTERNAL_NODE1_FIGURES = {
    "fig_InternalNode1P": [_PCS_BENCHMARK],
    "fig_InternalNode1Q": [_PCS_BENCHMARK],
}


class DummyProducer:
    def __init__(self, gfm: bool = False, zone: int = 1, controls_internal_node2: bool = True):
        self._gfm = gfm
        self._zone = zone
        self._controls_internal_node2 = controls_internal_node2

    def get_sim_type(self):
        return 0

    def is_gfm(self):
        return self._gfm

    def is_dynawo_model(self):
        return False

    def is_user_curves(self):
        return True

    def get_zone(self):
        return self._zone

    def controls_internal_node2(self):
        return self._controls_internal_node2


class DummyParams:
    def __init__(self, producer: DummyProducer):
        self._producer = producer

    def get_working_dir(self):
        return Path("/tmp")

    def get_output_dir(self):
        return Path("/tmp")

    def get_producer(self):
        return self._producer


def _make_benchmark(
    monkeypatch, producer: DummyProducer, report_curves: dict = None, validations: dict = None
):
    """A benchmark whose configuration enables nothing but the given report figures and
    performance validations."""
    lists = {"ReportCurves": report_curves or {}, "Performance-Validations": validations or {}}
    monkeypatch.setattr(
        Config, "get_list", lambda self, section, key: lists.get(section, {}).get(key, [])
    )
    monkeypatch.setattr(benchmark.manage_files, "create_dir", lambda path: None)
    return Benchmark(
        pcs_name="PCS",
        pcs_id=1,
        pcs_zone=producer.get_zone(),
        producer_name="Prod",
        report_name="Report",
        benchmark_name="Bench",
        parameters=DummyParams(producer),
        producer=producer,
    )


def _run_operating_conditions(
    monkeypatch, optional: dict, asked: set, condition: str = None
) -> list:
    """Builds a benchmark of OC1, OC2 and OC3 whose sections in ``optional`` are optional
    operating points of the DTR, the PCS asking to run the points in ``asked``."""
    lists = {"PCS-OperatingConditions": {_PCS_BENCHMARK: ["OC1", "OC2", "OC3"]}}
    monkeypatch.setattr(
        Config, "get_list", lambda self, section, key: lists.get(section, {}).get(key, [])
    )
    monkeypatch.setattr(
        Config,
        "get_boolean",
        lambda self, section, key, default=False: (
            section == "PCS" and key.removeprefix("run_") in asked
        ),
    )
    get_value = Config.get_value

    def _value(self, section, key, default=None):
        if key == "optional_operating_point":
            return optional.get(section, default)
        if (section, key) == ("PCS", "optional_operating_point_condition") and condition:
            return condition
        return get_value(self, section, key, default)

    monkeypatch.setattr(Config, "get_value", _value)
    monkeypatch.setattr(benchmark.manage_files, "create_dir", lambda path: None)
    bm = Benchmark(
        pcs_name="PCS",
        pcs_id=1,
        pcs_zone=1,
        producer_name="Prod",
        report_name="Report",
        benchmark_name="Bench",
        parameters=DummyParams(DummyProducer()),
        producer=DummyProducer(),
    )
    return [oc.get_name() for oc in bm._oc_list]


def _told_not_run(monkeypatch) -> list:
    told = []

    class _Logger:
        def info(self, message):
            if "not run" in message:
                told.append(message)

        def __getattr__(self, name):
            return lambda *args, **kwargs: None

    monkeypatch.setattr(benchmark.dycov_logging, "get_logger", lambda name: _Logger())
    return told


def test_an_optional_operating_point_runs_when_its_pcs_asks_for_it(monkeypatch):
    optional = {f"{_PCS_BENCHMARK}.OC1": "OC1", f"{_PCS_BENCHMARK}.OC3": "OC3"}

    names = _run_operating_conditions(monkeypatch, optional, asked={"OC3"})

    assert names == ["OC2", "OC3"]


def test_an_optional_operating_point_is_not_run_unless_its_pcs_asks_for_it(monkeypatch):
    names = _run_operating_conditions(monkeypatch, {f"{_PCS_BENCHMARK}.OC1": "OC1"}, asked=set())

    assert names == ["OC2", "OC3"]


def test_operating_conditions_of_one_point_run_together(monkeypatch):
    optional = {f"{_PCS_BENCHMARK}.OC1": "OC1", f"{_PCS_BENCHMARK}.OC3": "OC1"}

    assert _run_operating_conditions(monkeypatch, optional, asked={"OC1"}) == ["OC1", "OC2", "OC3"]
    assert _run_operating_conditions(monkeypatch, optional, asked=set()) == ["OC2"]


@pytest.mark.parametrize(
    "optional, message",
    [
        (
            {f"{_PCS_BENCHMARK}.OC1": "OC1"},
            "OC1 not run: the DTR asks for it only under a condition the tool does not check; "
            "set run_OC1 to true in the [PCS] section of the configuration to run it",
        ),
        (
            {f"{_PCS_BENCHMARK}.OC1": "OC1", f"{_PCS_BENCHMARK}.OC3": "OC4"},
            "OC1, OC3 not run: the DTR asks for them only under a condition the tool does not "
            "check; set run_OC1 and run_OC4 to true in the [PCS] section of the configuration "
            "to run them",
        ),
    ],
)
def test_the_operating_points_left_out_say_so_once_and_how_to_run_them(
    monkeypatch, optional, message
):
    told = _told_not_run(monkeypatch)

    _run_operating_conditions(monkeypatch, optional, asked=set())

    assert told == [message]


def test_an_operating_point_left_out_names_the_condition_its_pcs_gives(monkeypatch):
    told = _told_not_run(monkeypatch)

    _run_operating_conditions(
        monkeypatch,
        {f"{_PCS_BENCHMARK}.OC1": "OC1"},
        asked=set(),
        condition="current limitation",
    )

    assert told == [
        "OC1 not run: the DTR asks for it only under current limitation; set run_OC1 to true "
        "in the [PCS] section of the configuration to run it"
    ]


def _internal_node1_figures(bm: Benchmark) -> list:
    return [
        (figure.name, figure.variables, figure.in_pdf)
        for figure in bm.get_figures_description()
        if figure.name.startswith("fig_InternalNode1")
    ]


# ---------------------------------------------------------------------------
# Construction
# ---------------------------------------------------------------------------


def test_benchmark_keeps_its_name(monkeypatch):
    bm = _make_benchmark(monkeypatch, DummyProducer())

    assert bm.get_name() == "Bench"


def test_benchmark_of_a_gfm_producer_describes_no_figures(monkeypatch):
    bm = _make_benchmark(monkeypatch, DummyProducer(gfm=True), _INTERNAL_NODE1_FIGURES)

    assert bm.get_figures_description() is None


# ---------------------------------------------------------------------------
# Power at InternalNode1
# ---------------------------------------------------------------------------


def test_internal_node1_power_goes_to_the_pdf_when_the_converter_controls_internal_node2(
    monkeypatch,
):
    """#553: with the controlled point at InternalNode2, the power at InternalNode1 is not the
    controlled power, so the PDF draws it besides the HTML."""
    bm = _make_benchmark(
        monkeypatch, DummyProducer(controls_internal_node2=True), _INTERNAL_NODE1_FIGURES
    )

    assert _internal_node1_figures(bm) == [
        ("fig_InternalNode1P", "BusPDR_BUS_ActivePower", True),
        ("fig_InternalNode1Q", "BusPDR_BUS_ReactivePower", True),
    ]


def test_internal_node1_power_stays_out_of_the_pdf_when_the_converter_controls_it(monkeypatch):
    """#553: with the controlled point at InternalNode1, its power repeats the figures of the
    controlled power, so only the HTML draws it."""
    bm = _make_benchmark(
        monkeypatch, DummyProducer(controls_internal_node2=False), _INTERNAL_NODE1_FIGURES
    )

    assert _internal_node1_figures(bm) == [
        ("fig_InternalNode1P", "BusPDR_BUS_ActivePower", False),
        ("fig_InternalNode1Q", "BusPDR_BUS_ReactivePower", False),
    ]


def test_internal_node1_power_is_drawn_in_power_units_of_snom(monkeypatch):
    bm = _make_benchmark(monkeypatch, DummyProducer(), _INTERNAL_NODE1_FIGURES)

    ylabels = [figure.ylabel for figure in bm.get_figures_description()]

    assert ylabels == ["P (pu base Snom)", "Q (pu base Snom)"]


# ---------------------------------------------------------------------------
# Frequency
# ---------------------------------------------------------------------------


def test_frequency_figures_are_drawn_in_hz(monkeypatch):
    report_curves = {"fig_W": [_PCS_BENCHMARK], "fig_WRef": [_PCS_BENCHMARK]}
    bm = _make_benchmark(monkeypatch, DummyProducer(), report_curves)

    drawn = {figure.name: (figure.ylabel, figure.in_hz) for figure in bm.get_figures_description()}

    assert drawn == {"fig_W": (r"$\omega$ (Hz)", True), "fig_WRef": (r"$\omega$ (Hz)", True)}


def test_frequency_figure_draws_every_declared_band(monkeypatch):
    validations = {"freq_200": [_PCS_BENCHMARK], "freq_250": [_PCS_BENCHMARK]}
    bm = _make_benchmark(monkeypatch, DummyProducer(), {"fig_WRef": [_PCS_BENCHMARK]}, validations)

    bands = {figure.name: figure.frequency_bands for figure in bm.get_figures_description()}

    assert bands == {
        "fig_WRef": [
            FrequencyBand(upper=0.2, lower=0.2, color="#55a868"),
            FrequencyBand(upper=0.25, lower=0.25, color="#c44e52"),
        ]
    }


def _bands_of(bm: Benchmark) -> dict:
    return {
        figure.name: [(band.upper, band.lower, band.bounds) for band in figure.frequency_bands]
        for figure in bm.get_figures_description()
    }


def test_freq_1_has_a_band_on_the_figure_of_each_frequency_it_may_bound(monkeypatch):
    """#625: the network frequency the units measure, and that of the synchronous condenser."""
    report_curves = {"fig_WRef": [_PCS_BENCHMARK], "fig_SyncCondFreq": [_PCS_BENCHMARK]}
    validations = {"freq_1": [_PCS_BENCHMARK], "freq_200": [_PCS_BENCHMARK]}
    bm = _make_benchmark(monkeypatch, DummyProducer(), report_curves, validations)

    assert _bands_of(bm) == {
        "fig_WRef": [(1.0, 1.0, "units"), (0.2, 0.2, None)],
        "fig_SyncCondFreq": [(1.0, 1.0, "sync_condenser")],
    }


def test_the_condenser_frequency_is_drawn_in_hz_as_its_curves_are(monkeypatch):
    bm = _make_benchmark(monkeypatch, DummyProducer(), {"fig_SyncCondFreq": [_PCS_BENCHMARK]})

    (figure,) = bm.get_figures_description()

    assert (figure.in_hz, figure.curves_in_hz, figure.frequency_bands) == (False, True, [])


@pytest.mark.parametrize(
    "figure, check, band",
    [
        ("fig_V", "time_5U", "time_5U_band"),
        ("fig_V", "time_10U", "time_10U_band"),
        ("fig_P", "time_5P", "time_5P_band"),
        ("fig_P", "time_10P", "time_10P_band"),
        ("fig_P", "time_10P_85U", "time_10P_band"),
        ("fig_P", "time_85U", "time_5P_band"),
        ("fig_P", "time_clear", "time_5P_band"),
        ("fig_P", "time_10Pfloor_85U", "time_10Pfloor_band"),
        ("fig_P", "time_10Pfloor_clear", "time_10Pfloor_band"),
    ],
)
def test_a_figure_draws_the_band_of_the_check_it_illustrates(monkeypatch, figure, check, band):
    """#694: the band the check measures against, which the check leaves in the results."""
    validations = {check: [_PCS_BENCHMARK]}
    bm = _make_benchmark(monkeypatch, DummyProducer(), {figure: [_PCS_BENCHMARK]}, validations)

    (described,) = bm.get_figures_description()

    assert isinstance(described.tolerance_band, CheckBand)
    assert described.tolerance_band.source_key == band


def test_wref_figure_reads_the_network_frequency_curve(monkeypatch):
    """#489: NetworkFrequencyPu is the name the simulated and the reference curves share, so the
    reference is drawn beside the simulated frequency."""
    bm = _make_benchmark(monkeypatch, DummyProducer(zone=3), {"fig_WRef": [_PCS_BENCHMARK]})

    figures = bm.get_figures_description()

    assert [figure.variables for figure in figures] == ["NetworkFrequencyPu"]


def test_figures_read_the_voltages_then_the_powers_then_the_currents(monkeypatch):
    """#553: the power at InternalNode1 sits under the controlled power it is checked against,
    and the figure of the currents with the currents it draws, as the PDF lays them out."""
    compared_figures = ("fig_V", "fig_UIt", "fig_P", "fig_Q", "fig_Ip", "fig_Iq", "fig_I")
    report_curves = {name: [_PCS_BENCHMARK] for name in compared_figures}
    bm = _make_benchmark(monkeypatch, DummyProducer(), report_curves | _INTERNAL_NODE1_FIGURES)

    names = [figure.name for figure in bm.get_figures_description()]

    assert names == [
        "fig_V",
        "fig_UIt",
        "fig_P",
        "fig_Q",
        "fig_InternalNode1P",
        "fig_InternalNode1Q",
        "fig_Ip",
        "fig_Iq",
        "fig_I",
    ]


def test_internal_node1_power_is_not_drawn_outside_zone_1(monkeypatch):
    """#553: in Zone 3 the same columns are the compared power, which fig_P and fig_Q draw."""
    bm = _make_benchmark(monkeypatch, DummyProducer(zone=3), _INTERNAL_NODE1_FIGURES)

    assert _internal_node1_figures(bm) == []


def test_internal_node1_power_is_not_drawn_where_the_benchmark_does_not_declare_it(monkeypatch):
    bm = _make_benchmark(monkeypatch, DummyProducer())

    assert _internal_node1_figures(bm) == []


# ---------------------------------------------------------------------------
# Setpoints drawn over the magnitude they drive
# ---------------------------------------------------------------------------

_SETPOINT_FIGURES = {name: [_PCS_BENCHMARK] for name in ("fig_V", "fig_UIt", "fig_P", "fig_Q")}


def _setpoints(bm: Benchmark) -> dict:
    return {figure.name: figure.setpoint for figure in bm.get_figures_description()}


@pytest.mark.parametrize(
    "controls_internal_node2, voltage_figure", [(True, "fig_UIt"), (False, "fig_V")]
)
def test_zone_1_names_the_setpoint_that_drives_what_each_figure_draws(
    monkeypatch, controls_internal_node2, voltage_figure
):
    """#554: the voltage setpoint drives the voltage of the node the converter controls."""
    producer = DummyProducer(controls_internal_node2=controls_internal_node2)
    bm = _make_benchmark(monkeypatch, producer, _SETPOINT_FIGURES)

    expected = {
        "fig_V": None,
        "fig_UIt": None,
        "fig_P": "ActivePowerSetpointPu",
        "fig_Q": "ReactivePowerSetpointPu",
    }
    assert _setpoints(bm) == expected | {voltage_figure: "VoltageSetpointPu"}


def test_zone_3_names_no_setpoint(monkeypatch):
    bm = _make_benchmark(monkeypatch, DummyProducer(zone=3), _SETPOINT_FIGURES)

    assert set(_setpoints(bm).values()) == {None}


# ---------------------------------------------------------------------------
# Compliance labels
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "availability, expected",
    [
        (CurvesAvailability.NO_PRODUCER, Compliance.WithoutProducerCurves),
        (CurvesAvailability.NO_REFERENCE, Compliance.WithoutReferenceCurves),
        (CurvesAvailability.NONE, Compliance.WithoutCurves),
    ],
)
def test_compliance_for_missing_curves(availability, expected):
    assert _compliance_for_missing_curves(availability) == expected


@pytest.mark.parametrize(
    "error, expected",
    [
        (SimulationError.FAULT_SIMULATION_FAILS, Compliance.FaultSimulationFails),
        (SimulationError.FAULT_DIP_UNACHIEVABLE, Compliance.FaultDipUnachievable),
        (SimulationError.VOLTAGE_CURVE_MISSING, Compliance.VoltageCurveMissing),
    ],
)
def test_compliance_for_simulation_error(error, expected):
    assert _compliance_for_simulation_error(error) == expected


def test_the_grid_forming_criteria_the_user_changed_only_concern_the_grid_forming_tests(
    monkeypatch,
):
    class _Config:
        @staticmethod
        def overridden_norm_options():
            return [("GFM", "thr_damping_ratio"), ("GridCode", "thr_P_mxe_before")]

    monkeypatch.setattr(benchmark, "config", _Config())

    assert benchmark.altered_criteria() == ("thr_P_mxe_before of [GridCode]",)
    assert benchmark.altered_criteria(grid_forming=True) == (
        "thr_damping_ratio of [GFM]",
        "thr_P_mxe_before of [GridCode]",
    )
