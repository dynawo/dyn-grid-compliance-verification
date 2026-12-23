#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# (c) 2026 RTE
# Developed by Grupo AIA
#     marinjl@aia.es
#     omsg@aia.es
#     demiguelm@aia.es
#
"""The Grid Forming tests of the DTR Fiche I18 simulated on the PGU model of a Zone1 directory."""

import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from tests.dycov.utils import MODEL

from dycov.configuration.cfg import config
from dycov.curves import curves_factory
from dycov.gfm.gfm import GridForming
from dycov.gfm.outputs import Envelopes
from dycov.gfm.verification import model_curves
from dycov.gfm.verification.model_curves import FicheTest, SimulationFailed, Zone1Simulation
from dycov.model.compliance import Compliance

_EXAMPLE = MODEL / "BESS" / "GridFormingDroop" / "Dynawo"
_UNIT_S_NOM = 5.0
_UNIT_P_MAX = 4.5
_PNOM = 4.5
_EVENT_IN_SIMULATION = 20.0


@pytest.fixture(autouse=True)
def _fiche_i18_revision(dtr_revision):
    dtr_revision("20260723")


@pytest.fixture
def model(tmp_path) -> Path:
    """The model of a storage installation, the files at its root, and that of its PGU in
    Zone1."""
    model = tmp_path / "Model"
    model.mkdir()
    for path in (_EXAMPLE / "Zone3").iterdir():
        shutil.copy2(path, model / path.name)
    shutil.copytree(_EXAMPLE / "Zone1", model / "Zone1")
    return model


class _Run:
    def __init__(self, path: Path):
        self._path = path

    def get_working_dir(self):
        return self._path / "working"

    def get_output_dir(self):
        return self._path / "Results"

    def get_launcher_dwo(self):
        return Path("dynawo.sh")


class _Dynawo:
    """Stands for the simulation of a test, keeping what the configuration asked of it."""

    def __init__(self, succeeds: bool = True):
        self.succeeds = succeeds
        self.operating_point = None
        self.called_with = None
        self.settings = {}
        self.curves = None
        self.reports_failure = False

    def obtain_simulated_curve(self, working_oc_dir, producer_name, pcs_name, bm_name, oc_name, _):
        section = f"{pcs_name}.{bm_name}.{oc_name}.Model"
        self.operating_point = (
            config.get_value(section, "pdr_P"),
            config.get_value(section, "pdr_Q"),
        )
        event = f"{pcs_name}.{bm_name}.{oc_name}.Event"
        self.settings = {
            "SCR": config.get_value(section, "SCR"),
            "switched_SCR": config.get_value(section, "switched_SCR"),
            "grid_phase_jump": config.get_value(event, "grid_phase_jump"),
            "grid_rocof": config.get_value(event, "grid_rocof"),
            "simulation_stop": config.get_value("Dynawo", "simulation_stop"),
        }
        self.called_with = (working_oc_dir, producer_name, pcs_name, bm_name, oc_name)
        if not self.succeeds:
            raise SimulationFailed("diverged")
        time = [19.0, 20.0, 21.0, 30.0]
        curves = pd.DataFrame(
            {
                "time": time,
                # In pu of the nominal apparent power of the unit
                "BusPDR_BUS_ActiveCurrent": [0.45] * 4,
                "BusPDR_BUS_ReactiveCurrent": [0.09] * 4,
                "BusPDR_BUS_Voltage": [1.0] * 4,
            }
        )
        simulation = type(
            "Simulation",
            (),
            {"success": not self.reports_failure, "error": "the solver diverged"},
        )
        if self.curves is not None:
            curves = self.curves
        return Path("outputs"), {"start_time": _EVENT_IN_SIMULATION}, simulation, curves


@pytest.fixture
def dynawo(monkeypatch) -> _Dynawo:
    simulation = _Dynawo()
    monkeypatch.setattr(curves_factory, "get_producer", lambda *args: simulation)
    return simulation


_PHASE_JUMP = FicheTest(0.5, -0.1, _PNOM, 10.0, None, {"grid_phase_jump": 0.111})


def _simulate(tmp_path, model, bm_name="S_VolAngStep1", oc_name="OC2", test=_PHASE_JUMP):
    return Zone1Simulation(_Run(tmp_path), model, "Producer").simulate(
        tmp_path / "test", bm_name, oc_name, test, 0.0, 5.0
    )


def test_the_test_is_simulated_at_its_operating_point_in_pu_of_pnom(tmp_path, model, dynawo):
    _simulate(tmp_path, model)

    s_nref = config.get_float("Dynawo", "s_nref", 100.0)
    assert dynawo.operating_point == (
        f"{0.5 * _PNOM / s_nref:.12g}",
        f"{-0.1 * _PNOM / s_nref:.12g}",
    )
    assert dynawo.called_with[1:] == ("Producer", "PCS_RTE-I16z1", "S_VolAngStep1", "OC2")


def test_the_grid_and_the_event_are_those_of_the_test_of_the_fiche(tmp_path, model, dynawo):
    _simulate(tmp_path, model)

    # The fiche takes the short-circuit ratio in the base of Pnom, the Zone 1 in that of Pmax
    assert float(dynawo.settings["SCR"]) == pytest.approx(10.0 * _PNOM / _UNIT_P_MAX)
    assert dynawo.settings["switched_SCR"] is None
    assert float(dynawo.settings["grid_phase_jump"]) == pytest.approx(0.111)
    # The simulation lasts as long as the envelopes, though no less than the tool's shortest
    assert float(dynawo.settings["simulation_stop"]) == pytest.approx(60.0)


def test_the_short_circuit_ratio_is_rebased_from_pnom_to_the_pmax_of_the_unit(
    tmp_path, model, dynawo
):
    test = FicheTest(0.5, 0.0, 4.0, 10.0, None, {"grid_phase_jump": 0.111})

    _simulate(tmp_path, model, test=test)

    assert float(dynawo.settings["SCR"]) == pytest.approx(10.0 * 4.0 / _UNIT_P_MAX)


def test_a_simulation_lasts_as_long_as_the_envelopes_after_the_event(tmp_path, model, dynawo):
    Zone1Simulation(_Run(tmp_path), model, "Producer").simulate(
        tmp_path / "test", "S_VolAngStep1", "OC2", _PHASE_JUMP, 0.0, 50.0
    )

    assert float(dynawo.settings["simulation_stop"]) == pytest.approx(_EVENT_IN_SIMULATION + 51.0)


@pytest.mark.parametrize(
    "bm_name, initial_scr, final_scr",
    [("S_SCRup1", 2.0, 20.0), ("S_SCRdown1", 20.0, 2.0)],
)
def test_an_scr_jump_switches_the_line_that_gives_the_stronger_grid(
    tmp_path, model, dynawo, bm_name, initial_scr, final_scr
):
    test = FicheTest(0.5, 0.0, _PNOM, initial_scr, final_scr, {})

    _simulate(tmp_path, model, bm_name, "OC2", test)

    # The line in parallel is closed by a jump up and opened by a jump down
    assert float(dynawo.settings["SCR"]) == pytest.approx(2.0 * _PNOM / _UNIT_P_MAX)
    assert float(dynawo.settings["switched_SCR"]) == pytest.approx(20.0 * _PNOM / _UNIT_P_MAX)


def test_the_event_of_a_rocof_test_is_that_of_the_fiche(tmp_path, model, dynawo):
    test = FicheTest(0.5, 0.0, _PNOM, 2.0, None, {"grid_frequency0": 49.5, "grid_rocof": 0.7})

    _simulate(tmp_path, model, "S_Rocof1", "OC2", test)

    assert float(dynawo.settings["grid_rocof"]) == pytest.approx(0.7)


def test_the_currents_are_in_pu_of_pnom_and_the_event_at_that_of_the_envelopes(
    tmp_path, model, dynawo
):
    curves = _simulate(tmp_path, model)

    assert curves["time"].tolist() == [-1.0, 0.0, 1.0, 10.0]
    assert curves["BusPDR_BUS_ActiveCurrent"].tolist() == pytest.approx([0.5] * 4)
    assert curves["BusPDR_BUS_ReactiveCurrent"].tolist() == pytest.approx([0.1] * 4)
    assert curves["BusPDR_BUS_Voltage"].tolist() == [1.0] * 4


def test_the_layers_of_the_run_are_put_back(tmp_path, model, dynawo):
    kept = config.pcs_description_paths()

    _simulate(tmp_path, model)

    assert config.pcs_description_paths() == kept
    assert not (tmp_path / "test" / "FicheI18Test.ini").exists()


def test_the_layers_of_the_run_are_put_back_when_dynawo_fails(tmp_path, model, dynawo):
    kept = config.pcs_description_paths()
    dynawo.succeeds = False

    with pytest.raises(SimulationFailed):
        _simulate(tmp_path, model)

    assert config.pcs_description_paths() == kept


def test_a_test_the_zone_1_of_the_fiche_i16_does_not_run_is_not_simulated(tmp_path, model, dynawo):
    assert _simulate(tmp_path, model, "S_SCRup1", "OC1") is None
    assert dynawo.called_with is None


def test_a_simulation_dynawo_ends_as_a_failure_fails(tmp_path, model, dynawo):
    dynawo.reports_failure = True

    with pytest.raises(SimulationFailed, match="the solver diverged"):
        _simulate(tmp_path, model)


def test_a_simulation_without_a_curve_the_fiche_checks_fails(tmp_path, model, dynawo):
    dynawo.curves = pd.DataFrame({"time": [19.0, 21.0], "BusPDR_BUS_ActiveCurrent": [0.45, 0.45]})

    with pytest.raises(SimulationFailed, match="BusPDR_BUS_ReactiveCurrent, BusPDR_BUS_Voltage"):
        _simulate(tmp_path, model)


def test_a_zone1_of_several_pgu_is_rejected(tmp_path, model, dynawo):
    for extension in ("dyd", "par", "ini"):
        shutil.copy2(
            model / "Zone1" / f"Producer.{extension}", model / "Zone1" / f"Two.{extension}"
        )

    with pytest.raises(ValueError, match="holds 2 PGU models"):
        _simulate(tmp_path, model)


def test_the_model_is_laid_out_as_a_model_validation_reads_it(tmp_path, model):
    layout = model_curves._model_validation_layout(model, tmp_path / "layout")

    assert sorted(path.name for path in (layout / "Zone1").iterdir()) == sorted(
        path.name for path in (model / "Zone1").iterdir()
    )
    assert sorted(path.name for path in (layout / "Zone3").iterdir()) == sorted(
        path.name for path in model.iterdir() if path.is_file()
    )
    assert (layout / "ReferenceCurves" / "Producer" / "CurvesFiles.ini").is_file()


def test_the_unit_of_the_example_has_the_nominal_power_the_tests_assume(tmp_path, model):
    producer = model_curves.ModelProducer(
        model_curves._model_validation_layout(model, tmp_path / "layout"),
        None,
        tmp_path / "layout" / "ReferenceCurves",
        model_curves.MODEL_VALIDATION,
    )
    producer.set_zone(1, "Producer")

    assert producer.s_nom == pytest.approx(_UNIT_S_NOM)


class _Simulation:
    def __init__(self, outcome):
        self._outcome = outcome
        self.duration_after_event = None

    def simulate(self, *args):
        self.duration_after_event = args[-1]
        if isinstance(self._outcome, Exception):
            raise self._outcome
        return self._outcome


class _Parameters:
    def __init__(self, outcome, declares_unit=True, curves_only=False):
        self._simulation = _Simulation(outcome)
        self._declares_unit = declares_unit
        self._curves_only = curves_only

    def get_model_simulation(self, producer_name):
        return self._simulation

    def declares_unit_parameters(self):
        return self._declares_unit

    def is_curves_only(self):
        return self._curves_only

    def get_calculator_name(self):
        return "PhaseJump"

    def get_scr(self):
        return 10.0

    def get_delta_phase(self):
        return 6.36

    def get_initial_active_power(self):
        return 0.5

    def get_initial_reactive_power(self):
        return 0.0

    def get_nominal_active_power(self):
        return _PNOM


def _envelopes() -> Envelopes:
    time = np.linspace(-1.0, 5.0, 601)
    return Envelopes(
        magnitude="Ip",
        emt=False,
        time=time,
        event_time=0.0,
        event_duration=0.0,
        response=np.full_like(time, 0.5),
        lower=np.full_like(time, 0.45),
        upper=np.full_like(time, 0.55),
        extra=None,
        parameters=[],
    )


def _checked(tmp_path, outcome, **kwargs):
    return GridForming()._check_simulated_curves(
        tmp_path,
        _Parameters(outcome, **kwargs),
        "Producer",
        "PCS_RTE-I18z1.S_VolAngStep1.OC2",
        _envelopes(),
    )


def _check(tmp_path, outcome, **kwargs):
    return _checked(tmp_path, outcome, **kwargs).check


def _curves_at(active_current: float) -> pd.DataFrame:
    time = np.linspace(-1.0, 5.0, 601)
    return pd.DataFrame(
        {
            "time": time,
            "BusPDR_BUS_ActiveCurrent": np.full_like(time, active_current),
            "BusPDR_BUS_ReactiveCurrent": np.zeros_like(time),
            "BusPDR_BUS_Voltage": np.ones_like(time),
        }
    )


def test_a_test_dynawo_cannot_simulate_fails_its_simulation(tmp_path):
    check = _check(tmp_path, SimulationFailed("diverged"))

    assert check.compliance == Compliance.FailedSimulation


def test_a_test_the_zone_1_does_not_simulate_is_not_applicable(tmp_path):
    assert _check(tmp_path, None).compliance == Compliance.NotApplicableTest


def test_the_simulation_lasts_as_long_as_the_envelopes_after_the_event(tmp_path):
    parameters = _Parameters(_curves_at(0.5))
    envelopes = _envelopes()._replace(event_time=0.5)

    GridForming()._check_simulated_curves(
        tmp_path, parameters, "Producer", "PCS_RTE-I18z1.S_VolAngStep1.OC2", envelopes
    )

    assert parameters.get_model_simulation("Producer").duration_after_event == pytest.approx(4.5)


def test_simulated_curves_inside_the_envelope_comply(tmp_path):
    check = _check(tmp_path, _curves_at(0.5))

    assert check.compliance == Compliance.Compliant
    assert check.envelope.within


def test_simulated_curves_outside_the_envelope_do_not_comply(tmp_path):
    assert _check(tmp_path, _curves_at(0.7)).compliance == Compliance.NonCompliant


def test_a_unit_without_its_parameters_cannot_be_simulated(tmp_path, caplog):
    check = _check(tmp_path, _curves_at(0.5), declares_unit=False)

    assert check.compliance == Compliance.InvalidTest
    assert "which the [GFM Parameters] section" in caplog.text


def test_a_run_for_the_curves_only_stops_once_the_test_is_simulated(tmp_path):
    check = _check(tmp_path, _curves_at(0.7), curves_only=True)

    assert check.compliance == Compliance.Simulated
    assert check.signal[-1] == pytest.approx(0.7)
    assert check.envelope is None


@pytest.mark.parametrize("curves_only", [False, True])
def test_a_simulated_test_gives_its_curves_to_its_figure(tmp_path, curves_only):
    curves = _curves_at(0.5)

    checked = _checked(tmp_path, curves, curves_only=curves_only)

    assert checked.simulated is curves


@pytest.mark.parametrize(
    "outcome, kwargs",
    [(SimulationFailed("diverged"), {}), (None, {}), (_curves_at(0.5), {"declares_unit": False})],
)
def test_a_test_without_a_simulation_gives_no_curves_to_its_figure(tmp_path, outcome, kwargs):
    assert _checked(tmp_path, outcome, **kwargs).simulated is None


class _FicheParameters:
    """The parameters of a test of the Fiche I18 of a given calculator."""

    def __init__(self, calculator: str):
        self._calculator = calculator

    def get_calculator_name(self):
        return self._calculator

    def get_scr(self):
        return 7.0

    def get_initial_scr(self):
        return 2.0

    def get_final_scr(self):
        return 20.0

    def get_delta_phase(self):
        return 6.36

    def get_voltage_step_at_grid(self):
        return 5.55

    def get_nominal_frequency(self):
        return 50.0

    def get_initial_frequency(self):
        return 0.99

    def get_change_frequency(self):
        return 0.01

    def get_change_frequency_duration(self):
        return 3.0

    def get_initial_active_power(self):
        return 0.5

    def get_initial_reactive_power(self):
        return -0.3

    def get_nominal_active_power(self):
        return _PNOM


@pytest.mark.parametrize(
    "calculator, scr, final_scr, event",
    [
        ("PhaseJump", 7.0, None, {"grid_phase_jump": 0.111003}),
        ("AmplitudeStep", 7.0, None, {"grid_voltage_step": 0.0555}),
        ("SCRJump", 2.0, 20.0, {}),
        ("RoCoF", 7.0, None, {"grid_frequency0": 49.5, "grid_rocof": 0.5, "fault_duration": 3}),
    ],
)
def test_the_test_of_the_fiche_is_that_of_its_envelopes(calculator, scr, final_scr, event):
    test = model_curves.fiche_test(_FicheParameters(calculator))

    assert (test.active_power, test.reactive_power, test.pnom) == (0.5, -0.3, _PNOM)
    assert (test.scr, test.final_scr) == (scr, final_scr)
    assert test.event == pytest.approx(event, abs=1e-6)
