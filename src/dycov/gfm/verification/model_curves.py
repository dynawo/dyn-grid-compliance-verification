#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# (c) 2026 RTE
# Developed by Grupo AIA
#     marinjl@aia.es
#     omsg@aia.es
#     demiguelm@aia.es
#
"""The curves of the Grid Forming tests of the DTR Fiche I18 simulated on the model of the PGU.

A performance verification given the Dynawo model of a storage installation (-m) checks those
tests on the PGU model of its Zone1 subdirectory, laid out as the Zone 1 of a model validation.
Each test is simulated as the version Type C/D of the Fiche I16 simulates it in its Zone 1, whose
tests run the same events, at the operating point of the I18 test: the active and reactive power
the fiche gives in pu of Pnom, the rated active power of the PGU.
"""

import configparser
import math
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import pandas as pd

from dycov.configuration.cfg import config
from dycov.core.global_variables import CASE_SEPARATOR, MODEL_VALIDATION
from dycov.curves import curves_factory
from dycov.files import manage_files
from dycov.logging import dycov_logging
from dycov.model import pcs_layers
from dycov.sanity_checks import parameter_checks
from dycov.validate.producer import ModelProducer

ZONE1 = "Zone1"
# The Zone 1 of the version Type C/D of the Fiche I16 simulates the events of the Fiche I18
_SIMULATING_PCS = "PCS_RTE-I16z1"
_SIM_TYPE = "model/BESS"
_CURVES = ("BusPDR_BUS_ActiveCurrent", "BusPDR_BUS_ReactiveCurrent", "BusPDR_BUS_Voltage")
_CURRENTS = _CURVES[:2]


class SimulationFailed(Exception):
    """Dynawo could not simulate the test on the model of the PGU."""


@dataclass(frozen=True)
class FicheTest:
    """What the simulation of a test takes from the Fiche I18, as the envelopes of the test take
    it: the operating point, in pu of Pnom, the short-circuit ratio of the grid, in the base of
    Pnom, the one it ends at in an SCR jump, and the event, named as the Zone 1 of the Fiche I16
    names it."""

    active_power: float
    reactive_power: float
    pnom: float
    scr: float
    final_scr: Optional[float]
    event: dict[str, float]


def fiche_test(parameters) -> FicheTest:
    """
    The operating point, the grid and the event of the test the parameters describe, those of
    its envelopes, so that a description of the user of the PCS reaches the simulation too.

    Parameters
    ----------
    parameters : GFMParameters
        The parameters of the test.

    Returns
    -------
    FicheTest
        What the simulation of the test takes.
    """
    calculator = parameters.get_calculator_name()
    scr, final_scr, event = parameters.get_scr(), None, {}
    if calculator == "SCRJump":
        scr, final_scr = parameters.get_initial_scr(), parameters.get_final_scr()
    elif calculator == "AmplitudeStep":
        event["grid_voltage_step"] = parameters.get_voltage_step_at_grid() / 100
    elif calculator == "RoCoF":
        f_nom = parameters.get_nominal_frequency()
        event["grid_frequency0"] = parameters.get_initial_frequency() * f_nom
        event["grid_rocof"] = parameters.get_change_frequency() * f_nom
        event["fault_duration"] = parameters.get_change_frequency_duration()
    else:
        event["grid_phase_jump"] = math.radians(parameters.get_delta_phase())
    return FicheTest(
        parameters.get_initial_active_power(),
        parameters.get_initial_reactive_power(),
        parameters.get_nominal_active_power(),
        scr,
        final_scr,
        event,
    )


class Zone1Simulation:
    """Simulates the Grid Forming tests of a producer on the PGU model of its Zone1 directory.

    Parameters
    ----------
    run : object
        The parameters of the run, which give its working and output directories and the
        Dynawo launcher.
    model_path : Path
        The directory of the Dynawo model of the installation, whose Zone1 subdirectory holds
        the model of the PGU.
    producer_name : str
        The name of the producer, that of the model of the installation.
    """

    def __init__(self, run, model_path: Path, producer_name: str):
        self._run = run
        self._model_path = model_path
        self._producer_name = producer_name
        self._producer: Optional[ModelProducer] = None
        self._unit: Optional[str] = None

    def simulate(
        self,
        working_path: Path,
        bm_name: str,
        oc_name: str,
        test: FicheTest,
        event_time: float,
        duration_after_event: float,
    ) -> Optional[pd.DataFrame]:
        """
        Simulates a Grid Forming test on the model of the PGU.

        Parameters
        ----------
        working_path : Path
            The working directory of the test, under which Dynawo runs.
        bm_name : str
            The benchmark of the test, the name of the scenario of the fiche.
        oc_name : str
            The operating condition of the test.
        test : FicheTest
            The operating point, the grid and the event of the test, as its envelopes take them.
        event_time : float
            The time the event happens at in the envelopes, at which the curves place it too.
        duration_after_event : float
            How long after the event the envelopes last, which the simulation covers.

        Returns
        -------
        Optional[pd.DataFrame]
            The active and reactive currents and the voltage at the PGU terminals, the currents
            in pu of Pnom, with the time of the envelopes; None when the Zone 1 of the Fiche I16
            does not run the operating condition, as for the jumps of the short-circuit ratio at
            no power, which move no current.

        Raises
        ------
        SimulationFailed
            If Dynawo cannot simulate the test.
        ValueError
            If the model of the PGU cannot be read or set up.
        """
        producer = self.__get_producer()
        kept = config.pcs_description_paths()
        layer = working_path / "FicheI18Test.ini"
        try:
            self.__load_layers(producer, layer, bm_name, oc_name, test, None)
            if not config.get_options(_section(bm_name, oc_name)):
                return None
            self.__load_layers(
                producer,
                layer,
                bm_name,
                oc_name,
                test,
                _simulation_stop(_section(bm_name, oc_name), duration_after_event),
            )
            curves, start_time = self.__run_dynawo(producer, working_path, bm_name, oc_name)
        finally:
            config.load_pcs_config(*kept)
            layer.unlink(missing_ok=True)
        return _on_envelope_time(
            _in_pnom_base(curves, producer.s_nom, test.pnom), start_time, event_time
        )

    def __load_layers(
        self,
        producer: ModelProducer,
        layer: Path,
        bm_name: str,
        oc_name: str,
        test: FicheTest,
        simulation_stop: Optional[float],
    ) -> None:
        """Loads the description of the Zone 1 of the Fiche I16, with the test of the Fiche I18
        as the description of the user."""
        _write_test(layer, bm_name, oc_name, test, producer.p_max_injection_pu, simulation_stop)
        config.load_pcs_config(
            *pcs_layers.description_layers(
                _SIMULATING_PCS, _SIM_TYPE, producer.get_installation_category(), layer
            )
        )

    def __get_producer(self) -> ModelProducer:
        """The model of the PGU, read once, as a model validation reads its Zone 1."""
        if self._producer is None:
            units = sorted(path.stem for path in (self._model_path / ZONE1).glob("*.[dD][yY][dD]"))
            if len(units) != 1:
                raise ValueError(
                    f"{self._model_path / ZONE1} holds {len(units)} PGU models: the Grid Forming "
                    "tests are simulated on a single one"
                )
            layout = _model_validation_layout(
                self._model_path,
                self._run.get_working_dir() / self._producer_name / "Zone1Model",
            )
            producer = ModelProducer(layout, None, layout / "ReferenceCurves", MODEL_VALIDATION)
            self._unit = units[0]
            producer.set_zone(1, self._unit)
            self._producer = producer
        return self._producer

    def __run_dynawo(
        self, producer: ModelProducer, working_path: Path, bm_name: str, oc_name: str
    ) -> tuple[pd.DataFrame, float]:
        generator = curves_factory.get_producer(
            self._run,
            producer,
            _SIMULATING_PCS + CASE_SEPARATOR + bm_name,
            config.get_float("GridCode", "thr_ss_tol", 0.002),
            Path(config.get_value("Global", "lib_path")),
            Path(config.get_value("Global", "templates_path")),
            _SIMULATING_PCS,
        )
        simulation_path = working_path / "Dynawo"
        manage_files.create_dir(simulation_path)
        _, event_params, simulation, curves = generator.obtain_simulated_curve(
            simulation_path, self._unit, _SIMULATING_PCS, bm_name, oc_name, None
        )
        if not simulation.success or curves.empty:
            reason = f": {simulation.error}" if simulation.error else ""
            raise SimulationFailed(f"Dynawo could not simulate the test on the PGU model{reason}")
        missing = [curve for curve in _CURVES if curve not in curves]
        if missing:
            raise SimulationFailed(f"The simulation of the test gives no {', '.join(missing)}")
        dycov_logging.get_logger("GFMSimulation").info(
            f"Simulated on the PGU model {self._unit} of {self._model_path / ZONE1}"
        )
        return curves[["time", *_CURVES]], event_params["start_time"]


def _write_test(
    path: Path,
    bm_name: str,
    oc_name: str,
    test: FicheTest,
    p_max_pu: float,
    simulation_stop: Optional[float],
) -> None:
    """Writes the test of the Fiche I18 as a description of the user of the Zone 1 of the Fiche
    I16. The Dynawo model takes the operating point in pu of its base power, and the Zone 1 the
    short-circuit ratio in the base of the maximum active power of the unit, where the fiche
    takes it in that of Pnom."""
    s_nref = config.get_float("Dynawo", "s_nref", 100.0)
    to_unit_base = test.pnom / (p_max_pu * s_nref)
    description = configparser.ConfigParser()
    description.optionxform = str
    model = {
        "pdr_P": f"{test.active_power * test.pnom / s_nref:.12g}",
        "pdr_Q": f"{test.reactive_power * test.pnom / s_nref:.12g}",
        "SCR": f"{test.scr * to_unit_base:.12g}",
    }
    if test.final_scr is not None:
        # The grids of the jumps of the Zone 1 switch a line in parallel, which an SCR jump up
        # closes and one down opens: its SCR is the weaker grid, whichever comes first
        weaker, stronger = sorted((test.scr, test.final_scr))
        model["SCR"] = f"{weaker * to_unit_base:.12g}"
        model["switched_SCR"] = f"{stronger * to_unit_base:.12g}"
    description[f"{_section(bm_name, oc_name)}.Model"] = model
    description[f"{_section(bm_name, oc_name)}.Event"] = {
        key: f"{value:.12g}" for key, value in test.event.items()
    }
    if simulation_stop is not None:
        description["Dynawo"] = {"simulation_stop": f"{simulation_stop:.12g}"}
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as file:
        description.write(file)


def _simulation_stop(section: str, duration_after_event: float) -> float:
    """When the simulation of a test stops: a second after its envelopes end, and no sooner than
    the shortest simulation of the tool."""
    event_start = config.get_float(section + ".Event", "sim_t_event_start", 0.0)
    simulation_start = config.get_float("Dynawo", "simulation_start", 0.0)
    return max(
        event_start + duration_after_event + 1.0,
        simulation_start + parameter_checks.MIN_SIMULATION_DURATION,
    )


def _section(bm_name: str, oc_name: str) -> str:
    return CASE_SEPARATOR.join((_SIMULATING_PCS, bm_name, oc_name))


def _model_validation_layout(model_path: Path, layout: Path) -> Path:
    """The model of the installation laid out as a model validation reads it: its PGU in Zone1
    and the installation, the files at the root of the model, in Zone3, with an empty directory
    of reference curves."""
    shutil.rmtree(layout, ignore_errors=True)
    shutil.copytree(model_path / ZONE1, layout / ZONE1)
    zone3 = layout / "Zone3"
    zone3.mkdir(parents=True)
    for path in model_path.iterdir():
        if path.is_file():
            shutil.copy2(path, zone3 / path.name)
    for unit in (layout / ZONE1).glob("*.ini"):
        index = layout / "ReferenceCurves" / unit.stem / "CurvesFiles.ini"
        index.parent.mkdir(parents=True, exist_ok=True)
        index.write_text("[Curves-Files]\n", encoding="utf-8")
    return layout


def _in_pnom_base(curves: pd.DataFrame, s_nom: float, pnom: float) -> pd.DataFrame:
    """The currents a simulation gives in pu of the nominal apparent power of the unit, in pu of
    its rated active power."""
    rebased = curves.copy()
    for current in _CURRENTS:
        rebased[current] = curves[current] * s_nom / pnom
    return rebased


def _on_envelope_time(curves: pd.DataFrame, start_time: float, event_time: float) -> pd.DataFrame:
    shifted = curves.copy()
    shifted["time"] = curves["time"] - start_time + event_time
    return shifted
