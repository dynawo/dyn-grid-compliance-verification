#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# (c) 2026 RTE
# Developed by Grupo AIA
#     marinjl@aia.es
#     omsg@aia.es
#     demiguelm@aia.es
#
"""The envelopes of a test are generated from the parameters of the unit, or read back from where
an envelope generation wrote them, and the producer curves are checked against them alike."""

import configparser
import copy
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import dycov
from dycov.configuration.cfg import config
from dycov.gfm import gfm
from dycov.gfm.gfm import GridForming
from dycov.gfm.parameters import DampingSet, GFMParameters
from dycov.gfm.producer import GFMProducer
from dycov.model.compliance import Compliance

_PCS, _BM, _OC = "PCS_RTE-I18z1", "S_VolAngStep1", "OC2"
_TEST = f"{_PCS}.{_BM}.{_OC}"
_UNIT = """[DEFAULT]
generator_type = BESS
p_max_injection = 100
p_max_consumption = 100
q_max = 30
q_min = -30
"""
_GFM_PARAMETERS = """[GFM Parameters]
Pnom = 100
Xeff = 0.27
D = 150
H = 5
"""
_EVENT_IN_CURVES = 1.0


@pytest.fixture
def i18_description():
    description = (
        Path(dycov.__file__).resolve().parent
        / "templates/revisions/20260723/PCS/gfm/BESS"
        / _PCS
        / "PCSDescription.ini"
    )
    config.load_pcs_config(description)
    yield
    config.load_pcs_config(None)


class _Run:
    def __init__(self, path: Path):
        self._path = path

    def get_working_dir(self):
        return self._path

    def get_output_dir(self):
        return self._path / "Results"


def _parameters(tmp_path, unit_text, **kwargs):
    tmp_path.mkdir(parents=True, exist_ok=True)
    ini = tmp_path / "Producer.ini"
    ini.write_text(unit_text)
    return GFMParameters(_Run(tmp_path), GFMProducer(ini), **kwargs)


def _generate(parameters, working_path):
    working_path.mkdir(parents=True, exist_ok=True)
    return GridForming().generate(working_path, parameters, _PCS, _BM, _OC, "Producer")


def _write_producer_curves(curves_path: Path, envelopes_csv: Path):
    """The ideal response of the envelopes, delivered as the producer curves of the test."""
    envelopes = pd.read_csv(envelopes_csv, sep=";")
    time = envelopes["Time (s)"].to_numpy()
    curves_path.mkdir(parents=True)
    (curves_path / "CurvesFiles.ini").write_text(
        "[Curves-Dictionary]\ntime = t\n\n[Curves-Dictionary-Zone1]\n"
        "InternalNode1_BUS_ActiveCurrent = ip\nInternalNode1_BUS_ReactiveCurrent = iq\n"
        "InternalNode1_BUS_Voltage = u\n\n[Curves-Dictionary-Zone3]\n"
    )
    pd.DataFrame(
        {
            "t": time + _EVENT_IN_CURVES,
            "ip": envelopes["Ip PGU (pu)"],
            "iq": np.zeros_like(time),
            "u": np.ones_like(time),
        }
    ).to_csv(curves_path / f"{_TEST}.csv", sep=";", index=False)
    (curves_path / f"{_TEST}.dict").write_text(
        f"[Curves-Metadata]\nsim_t_event_start = {_EVENT_IN_CURVES}\n\n[Curves-Dictionary]\n"
    )


def test_envelopes_read_back_check_the_curves_as_the_generated_ones(tmp_path, i18_description):
    generation = tmp_path / "generation"
    generated = _generate(
        _parameters(generation, _UNIT + _GFM_PARAMETERS), generation / _PCS / _BM / _OC
    )
    results = json.loads((generation / _PCS / _BM / _OC / "results.json").read_text())
    _write_producer_curves(
        tmp_path / "Curves" / "Producer", generation / _PCS / _BM / _OC / f"{_TEST}.csv"
    )

    # The unit of the validation declares no parameters: its envelopes are those given
    validation = tmp_path / "validation"
    checked = _generate(
        _parameters(
            validation,
            _UNIT,
            producer_curves=tmp_path / "Curves",
            envelopes=generation,
        ),
        validation / "Producer" / _PCS / _BM / _OC,
    )

    assert generated.compliance is None
    assert results["magnitude"] == "Ip"
    assert results["parameters"] == generated.parameters
    assert checked.compliance == Compliance.Compliant
    assert checked.parameters == generated.parameters
    assert (validation / "Producer" / _PCS / _BM / _OC / f"{_TEST}.png").exists()


_BEFORE_THE_EVENT = 20.0


class _Simulation:
    """The simulation of a test on the model of the PGU, which gives the ideal response of its
    envelopes after the event and, before it, the starting value of that response."""

    def __init__(self, envelopes_csv: Path):
        envelopes = pd.read_csv(envelopes_csv, sep=";")
        self._time = envelopes["Time (s)"].to_numpy()
        self._response = envelopes["Ip PGU (pu)"].to_numpy()

    def simulate(self, *args):
        before = np.linspace(-_BEFORE_THE_EVENT, self._time[0], 2001)[:-1]
        return pd.DataFrame(
            {
                "time": np.concatenate([before, self._time]),
                "BusPDR_BUS_ActiveCurrent": np.concatenate(
                    [np.full_like(before, self._response[0]), self._response]
                ),
                "BusPDR_BUS_ReactiveCurrent": 0.0,
                "BusPDR_BUS_Voltage": 1.0,
            }
        )


def _generate_drawing(monkeypatch, parameters, working_path):
    """Generates a test and gives what its figure was asked to draw."""
    figures = []
    monkeypatch.setattr(gfm, "plot_results", lambda **kwargs: figures.append(kwargs))
    test_report = _generate(parameters, working_path)
    (figure,) = figures
    return test_report, figure


@pytest.fixture
def simulated_test(tmp_path, monkeypatch, i18_description):
    """A test simulated on the model of the PGU: its report, what its figure was asked to draw,
    its directory and the simulation."""

    def generate(curves_only=False):
        generation = tmp_path / "generation"
        _generate(_parameters(generation, _UNIT + _GFM_PARAMETERS), generation / _PCS / _BM / _OC)
        simulation = _Simulation(generation / _PCS / _BM / _OC / f"{_TEST}.csv")
        parameters = _parameters(tmp_path / "validation", _UNIT + _GFM_PARAMETERS)
        parameters.get_model_simulation = lambda producer_name: simulation
        parameters.is_curves_only = lambda: curves_only
        test_path = tmp_path / "validation" / "Producer" / _PCS / _BM / _OC
        test_report, figure = _generate_drawing(monkeypatch, parameters, test_path)
        return test_report, figure, test_path, simulation

    return generate


def test_the_figure_of_a_simulated_test_draws_the_curve_from_before_the_event(simulated_test):
    test_report, figure, _, simulation = simulated_test()

    before = np.array([-1.0, -0.5, -0.01])
    assert test_report.compliance == Compliance.Compliant
    assert test_report.simulated
    assert figure["simulated_curve"](before) == pytest.approx(
        np.full_like(before, simulation._response[0])
    )
    assert np.isnan(figure["simulated_curve"](np.array([-_BEFORE_THE_EVENT - 1]))).all()


@pytest.mark.parametrize("curves_only", [False, True])
def test_the_check_and_the_outputs_of_a_simulated_test_keep_the_time_of_the_envelopes(
    simulated_test, curves_only
):
    test_report, figure, test_path, _ = simulated_test(curves_only=curves_only)

    outputs = pd.read_csv(test_path / f"{_TEST}.csv", sep=";")
    results = json.loads((test_path / "results.json").read_text())
    assert test_report.compliance == (
        Compliance.Simulated if curves_only else Compliance.Compliant
    )
    assert results["compliance"] == test_report.compliance.to_str()
    assert outputs["Time (s)"].to_numpy() == pytest.approx(figure["time_array"], abs=1e-3)
    assert outputs["Time (s)"].iloc[0] >= 0.0
    assert outputs["Ip producer (pu)"].to_numpy() == pytest.approx(
        figure["producer_signal"], abs=1e-3
    )
    assert figure["simulated_curve"] is not None
    if not curves_only:
        assert results["envelope"]["t_from"] == pytest.approx(figure["time_array"][0])


def test_the_figure_of_producer_curves_draws_them_on_the_time_of_the_envelopes(
    tmp_path, monkeypatch, i18_description
):
    generation = tmp_path / "generation"
    _generate(_parameters(generation, _UNIT + _GFM_PARAMETERS), generation / _PCS / _BM / _OC)
    _write_producer_curves(
        tmp_path / "Curves" / "Producer", generation / _PCS / _BM / _OC / f"{_TEST}.csv"
    )

    test_report, figure = _generate_drawing(
        monkeypatch,
        _parameters(
            tmp_path / "validation", _UNIT + _GFM_PARAMETERS, producer_curves=tmp_path / "Curves"
        ),
        tmp_path / "validation" / "Producer" / _PCS / _BM / _OC,
    )

    assert test_report.compliance == Compliance.Compliant
    assert figure["producer_signal"] is not None
    assert figure["simulated_curve"] is None
    assert not test_report.simulated


def test_a_unit_without_parameters_nor_envelopes_has_no_envelopes(tmp_path, i18_description):
    test_report = _generate(
        _parameters(tmp_path, _UNIT, producer_curves=tmp_path / "Curves"), tmp_path / "test"
    )

    assert test_report.compliance == Compliance.WithoutEnvelopes
    assert list((tmp_path / "test").iterdir()) == []


def test_a_test_missing_from_the_envelopes_given_has_no_envelopes(tmp_path, i18_description):
    (tmp_path / "Envelopes").mkdir()

    test_report = _generate(
        _parameters(
            tmp_path,
            _UNIT + _GFM_PARAMETERS,
            producer_curves=tmp_path / "Curves",
            envelopes=tmp_path / "Envelopes",
        ),
        tmp_path / "test",
    )

    assert test_report.compliance == Compliance.WithoutEnvelopes


def _set_section(parameters):
    parameters.set_section(_PCS, _BM, _OC)
    return parameters


def test_the_fiche_fixes_the_effective_reactance_and_the_inertia(tmp_path, i18_description):
    unit_parameters = _GFM_PARAMETERS.replace("Xeff = 0.27", "Xeff = 0.15").replace(
        "H = 5", "H = 2"
    )
    parameters = _set_section(_parameters(tmp_path, _UNIT + unit_parameters))

    assert parameters.get_effective_reactance() == pytest.approx(0.27)
    assert parameters.get_damping_sets() == [DampingSet(None, 150, 5)]


def test_the_fiche_asks_a_unit_given_the_set_of_each_regime_for_its_dampings(
    tmp_path, i18_description
):
    regimes = "D_Overdamped = 280\nH_Overdamped = 5\nD_Underdamped = 95\nH_Underdamped = 5\n"
    unit_parameters = _GFM_PARAMETERS.replace("D = 150\nH = 5\n", regimes)
    parameters = _set_section(_parameters(tmp_path, _UNIT + unit_parameters))

    with pytest.raises(ValueError, match="give Dmax, Dmin and H in the producer instead"):
        parameters.get_damping_sets()


def test_a_higher_effective_reactance_of_the_producer_does_not_replace_the_fiche(
    tmp_path, i18_description
):
    parameters = _set_section(
        _parameters(tmp_path, _UNIT + _GFM_PARAMETERS.replace("Xeff = 0.27", "Xeff = 0.35"))
    )

    assert parameters.get_effective_reactance() == pytest.approx(0.27)


def test_without_a_fixed_effective_reactance_the_producer_gives_it(tmp_path, monkeypatch):
    parameters = _parameters(
        tmp_path, _UNIT + _GFM_PARAMETERS.replace("Xeff = 0.27", "Xeff = 0.15")
    )
    monkeypatch.setattr(GFMParameters, "_GFMParameters__get_value", lambda self, option: None)

    assert parameters.get_effective_reactance() == pytest.approx(0.15)


def test_the_pgu_is_described_apart_from_the_installation(tmp_path, i18_description):
    pgu = "p_max_injection = 4.5\np_max_consumption = 4.5\nq_max = 2\nq_min = -2\n"
    installation = _UNIT.replace("p_max_injection = 100", "p_max_injection = 40")
    parameters = _set_section(
        _parameters(
            tmp_path, installation + _GFM_PARAMETERS.replace("Pnom = 100", "Pnom = 5") + pgu
        )
    )

    assert parameters.get_max_active_power() == pytest.approx(0.9)
    assert parameters.get_min_active_power() == pytest.approx(-0.9)
    assert parameters.get_max_reactive_power() == pytest.approx(0.4)
    assert parameters.get_min_reactive_power() == pytest.approx(-0.4)


def test_the_minimum_power_of_the_pgu_wins_over_the_consumption_of_the_installation(
    tmp_path, i18_description
):
    installation = _UNIT.replace("p_max_consumption = 100", "p_max_consumption = 45")
    pgu = _GFM_PARAMETERS.replace("Pnom = 100", "Pnom = 5") + "p_min_injection = -6\n"
    parameters = _set_section(_parameters(tmp_path, installation + pgu))

    assert parameters.get_min_active_power() == pytest.approx(-1.2)


def test_a_verification_warns_of_a_pgu_given_the_limits_of_the_installation(
    tmp_path, i18_description, caplog
):
    pgu = _GFM_PARAMETERS.replace("Pnom = 100", "Pnom = 5")
    parameters = _set_section(
        _parameters(tmp_path, _UNIT + pgu, producer_curves=tmp_path / "Curves")
    )

    parameters.get_max_active_power()
    parameters.get_max_active_power()

    warnings = [record for record in caplog.records if "p_max_injection of 100" in record.message]
    assert len(warnings) == 1


def test_a_single_pgu_whose_maximum_is_above_its_pnom_is_not_warned(
    tmp_path, i18_description, caplog
):
    unit = _UNIT.replace("p_max_injection = 100", "p_max_injection = 120").replace(
        "p_max_consumption = 100", "p_max_consumption = 120"
    )
    parameters = _set_section(
        _parameters(tmp_path, unit + _GFM_PARAMETERS, producer_curves=tmp_path / "Curves")
    )

    assert parameters.get_max_active_power() == pytest.approx(1.2)
    assert parameters.get_min_active_power() == pytest.approx(-1.2)
    assert not [record for record in caplog.records if "times the Pnom" in record.message]


def test_a_pgu_declaring_its_own_powers_above_its_pnom_is_not_warned(
    tmp_path, i18_description, caplog
):
    pgu = _GFM_PARAMETERS + "p_max_injection = 120\np_max_consumption = 120\n"
    parameters = _set_section(
        _parameters(tmp_path, _UNIT + pgu, producer_curves=tmp_path / "Curves")
    )

    assert parameters.get_max_active_power() == pytest.approx(1.2)
    assert not [record for record in caplog.records if "times the Pnom" in record.message]


@pytest.mark.parametrize("benchmark, fraction", [("S_VolAngStep1", 0.95), ("S_Rocof1", 0.98)])
def test_the_tunnel_of_the_envelopes_is_a_fraction_of_pn_as_the_operating_points(
    tmp_path, i18_description, benchmark, fraction
):
    unit = _UNIT.replace("p_max_injection = 100", "p_max_injection = 120")
    parameters = _parameters(tmp_path, unit + _GFM_PARAMETERS)
    parameters.set_section(_PCS, benchmark, "OC4")

    assert parameters.get_pmax_mois_tunnel() == pytest.approx(fraction)
    assert parameters.get_pmin_mois_tunnel() == pytest.approx(-fraction)


@pytest.mark.parametrize("oc, p0", [("OC2", 0.5), ("OC3", -0.5), ("OC4", 0.95), ("OC5", -0.95)])
def test_the_operating_points_are_fractions_of_pnom_whatever_pmax(
    tmp_path, i18_description, oc, p0
):
    unit = _UNIT.replace("p_max_injection = 100", "p_max_injection = 120").replace(
        "p_max_consumption = 100", "p_max_consumption = 120"
    )
    parameters = _parameters(tmp_path, unit + _GFM_PARAMETERS)
    parameters.set_section(_PCS, _BM, oc)

    assert parameters.get_max_active_power() == pytest.approx(1.2)
    assert parameters.get_initial_active_power() == pytest.approx(p0)


def test_a_power_a_pcs_gives_as_a_fraction_of_pmax_keeps_that_meaning(tmp_path, monkeypatch):
    unit = _UNIT.replace("p_max_injection = 100", "p_max_injection = 120")
    parameters = _parameters(tmp_path, unit + _GFM_PARAMETERS)
    monkeypatch.setattr(
        GFMParameters,
        "_GFMParameters__get_value",
        lambda self, option: "0.95*Pmax" if option == "P0" else None,
    )

    assert parameters.get_initial_active_power() == pytest.approx(1.14)


def test_a_unit_declaring_snom_has_it_read_as_pnom_and_is_warned_once(tmp_path, caplog):
    parameters = _parameters(tmp_path, _UNIT + _GFM_PARAMETERS.replace("Pnom = 100", "Snom = 50"))

    assert parameters.get_nominal_active_power() == pytest.approx(50)
    assert parameters.get_max_active_power() == pytest.approx(2.0)

    warnings = [record for record in caplog.records if "declares Snom" in record.message]
    assert len(warnings) == 1


def test_snom_is_reported_before_the_tests_are_shared_out_and_not_again(tmp_path, caplog):
    parameters = _parameters(tmp_path, _UNIT + _GFM_PARAMETERS.replace("Pnom = 100", "Snom = 50"))
    parameters.check_producer_values()
    shared_out = [copy.deepcopy(parameters) for _ in range(4)]

    for parameters_of_a_pcs in shared_out:
        assert parameters_of_a_pcs.get_nominal_active_power() == pytest.approx(50)

    warnings = [record for record in caplog.records if "declares Snom" in record.message]
    assert len(warnings) == 1


def test_a_leftover_snom_next_to_pnom_is_not_checked(tmp_path):
    parameters = _parameters(tmp_path, _UNIT + _GFM_PARAMETERS + "Snom = 0\n")

    parameters.check_producer_values()

    assert parameters.get_nominal_active_power() == pytest.approx(100)


def test_pnom_wins_over_snom_without_a_warning(tmp_path, caplog):
    parameters = _parameters(tmp_path, _UNIT + _GFM_PARAMETERS + "Snom = 50\n")

    assert parameters.get_nominal_active_power() == pytest.approx(100)
    assert not [record for record in caplog.records if "declares Snom" in record.message]


def test_an_operating_point_beyond_the_limits_of_the_unit_is_warned(
    tmp_path, i18_description, caplog
):
    unit = _UNIT.replace("p_max_consumption = 100", "p_max_consumption = 50")
    parameters = _parameters(tmp_path, unit + _GFM_PARAMETERS)
    parameters.set_section(_PCS, _BM, "OC5")

    assert parameters.get_initial_active_power() == pytest.approx(-0.95)
    parameters.get_initial_active_power()

    warnings = [record for record in caplog.records if "beyond the limits" in record.message]
    assert len(warnings) == 1


def test_an_operating_point_within_the_limits_of_the_unit_is_not_warned(
    tmp_path, i18_description, caplog
):
    parameters = _parameters(tmp_path, _UNIT + _GFM_PARAMETERS)
    parameters.set_section(_PCS, _BM, "OC5")

    parameters.get_initial_active_power()

    assert not [record for record in caplog.records if "beyond the limits" in record.message]


def test_a_unit_whose_parameters_are_incomplete_has_an_invalid_test(tmp_path, i18_description):
    test_report = _generate(
        _parameters(tmp_path, _UNIT + _GFM_PARAMETERS.replace("Pnom = 100\n", "")),
        tmp_path / "test",
    )

    assert test_report.compliance == Compliance.InvalidTest


@pytest.mark.parametrize("magnitude, expected", [(None, "P"), ("Ip", "Ip")])
def test_the_rocof_bounds_the_power_unless_the_pcs_names_the_current(
    tmp_path, monkeypatch, magnitude, expected
):
    parameters = _parameters(tmp_path, _UNIT + _GFM_PARAMETERS)
    monkeypatch.setattr(
        GFMParameters,
        "_GFMParameters__get_value",
        lambda self, option: magnitude if option == "envelope_magnitude" else None,
    )

    assert parameters.get_envelope_magnitude("P") == expected


def test_a_user_description_naming_the_old_scr_max_is_warned(tmp_path, caplog):
    description = (
        Path(dycov.__file__).resolve().parent
        / "templates/revisions/20260723/PCS/gfm/BESS"
        / _PCS
        / "PCSDescription.ini"
    )
    user_description = tmp_path / "PCSDescription.ini"
    user_description.write_text(f"[{_TEST}]\nSCR = SCRmax\n")
    config.load_pcs_config(description, user_description)
    try:
        parameters = _set_section(_parameters(tmp_path, _UNIT + _GFM_PARAMETERS))

        assert parameters.get_scr() == pytest.approx(20.0)
    finally:
        config.load_pcs_config(None)
    assert any("names SCRmax" in record.getMessage() for record in caplog.records)


_SECTION = "GFMFigureTest"


class _Producer(GFMProducer):
    def __init__(self, f_nom: float):
        self._config = configparser.ConfigParser()
        self._f_nom = f_nom


class _Parameters(GFMParameters):
    def __init__(self, f_nom: float):
        self._producer = _Producer(f_nom)
        self._eval_sections = (_SECTION,)


class _StepParameters(_Parameters):
    def get_voltage_step_at_pdr(self):
        return 4.1

    def get_delta_step(self):
        return 4.641


def test_figures_give_the_steps_at_node_1():
    lines = GridForming()._get_params_plot_info(
        _StepParameters(50.0),
        ["VoltageStepAtPDR", "AngleStepAtPDR"],
        calculator=None,
        damping_sets=[],
    )

    assert lines == ["ΔV_Node1 = 0.041 pu", "Δθ_Node1 = 4.641°"]


@pytest.fixture
def rocof_test():
    config._pcs_default_config.read_string(f"[{_SECTION}]\nFrequency0 = 49.5\nRoCoF = 0.5\n")
    yield
    config._pcs_default_config.remove_section(_SECTION)


@pytest.mark.parametrize("f_nom", [50.0, 60.0])
def test_figures_show_the_frequencies_of_the_pcs(rocof_test, f_nom):
    lines = GridForming()._get_params_plot_info(
        _Parameters(f_nom), ["Frequency0", "RoCoF"], calculator=None, damping_sets=[]
    )

    assert lines == ["f0 = 49.500 Hz", "RoCoF = 0.500 Hz/s"]
