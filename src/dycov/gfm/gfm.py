#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# (c) 2023/24 RTE
# Developed by Grupo AIA
#     marinjl@aia.es
#     omsg@aia.es
#     demiguelm@aia.es

import configparser
import functools
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, NamedTuple, Optional

import numpy as np
import pandas as pd

from dycov.gfm import constants
from dycov.gfm.calculators import calculator_factory
from dycov.gfm.calculators.gfm_calculator import GFMCalculator
from dycov.gfm.outputs import (
    Envelopes,
    plot_results,
    read_envelopes,
    save_ini_dump,
    save_results,
    save_results_to_csv,
)
from dycov.gfm.parameters import DampingSet, GFMParameters
from dycov.gfm.report import GFMTestReport
from dycov.gfm.verification import curves_compliance, model_curves
from dycov.gfm.verification.model_curves import SimulationFailed
from dycov.logging import dycov_logging
from dycov.model.compliance import Compliance

LOGGER = dycov_logging.get_logger(__name__)


class _PlotParameter(NamedTuple):
    """A line of the parameter box of the figures."""

    name: str
    text: str
    value: Callable[[GFMParameters], float]


# In the order the figures show them.
_PLOT_PARAMETERS = (
    _PlotParameter("P0", "P0 = {:.3f} pu", lambda p: p.get_initial_active_power()),
    _PlotParameter("Q0", "Q0 = {:.3f} pu", lambda p: p.get_initial_reactive_power()),
    _PlotParameter("TimeTo90", "t_90% = {:.3f} ms", lambda p: p.get_time_to_90() * 1000),
    _PlotParameter("Pmax", "Pmax = {:.3f} pu", lambda p: p.get_max_active_power()),
    _PlotParameter("Qmax", "Qmax = {:.3f} pu", lambda p: p.get_max_reactive_power()),
    _PlotParameter("Pmin", "Pmin = {:.3f} pu", lambda p: p.get_min_active_power()),
    _PlotParameter("Qmin", "Qmin = {:.3f} pu", lambda p: p.get_min_reactive_power()),
    _PlotParameter("DeltaPhase", "Δθ_grid = {:.3f}°", lambda p: p.get_delta_phase()),
    _PlotParameter("SCR", "SCR = {:.3f}", lambda p: p.get_scr()),
    _PlotParameter(
        "VoltageStepAtGrid", "ΔV_Grid = {:.3f} pu", lambda p: p.get_voltage_step_at_grid() / 100
    ),
    _PlotParameter(
        "VoltageStepAtPDR", "ΔV_Node1 = {:.3f} pu", lambda p: p.get_voltage_step_at_pdr() / 100
    ),
    _PlotParameter("AngleStepAtPDR", "Δθ_Node1 = {:.3f}°", lambda p: p.get_delta_step()),
    _PlotParameter("SCRinitial", "SCR_initial = {:.3f}", lambda p: p.get_initial_scr()),
    _PlotParameter("SCRfinal", "SCR_final = {:.3f}", lambda p: p.get_final_scr()),
    _PlotParameter(
        "Frequency0",
        "f0 = {:.3f} Hz",
        lambda p: p.get_initial_frequency() * p.get_nominal_frequency(),
    ),
    _PlotParameter(
        "RoCoF",
        "RoCoF = {:.3f} Hz/s",
        lambda p: p.get_change_frequency() * p.get_nominal_frequency(),
    ),
    _PlotParameter(
        "RoCoFDuration",
        "RoCoF Duration = {:.3f} ms",
        lambda p: p.get_change_frequency_duration() * 1000,
    ),
    _PlotParameter("Xeff", "Xeff = {:.3f} pu", lambda p: p.get_effective_reactance()),
)


class _CheckedCurves(NamedTuple):
    """The check of the producer curves of a test and, for a test simulated on the model of the
    PGU, the simulated curves, which cover the time before the event too."""

    check: Optional[curves_compliance.CurvesCheck]
    simulated: Optional[pd.DataFrame] = None


@dataclass
class _Calculation:
    """
    What a calculation of a set of D and H gives: the expected signal and the envelopes around
    it.
    """

    magnitude_name: str
    pcc_signal: np.ndarray
    upper_envelope: np.ndarray
    lower_envelope: np.ndarray
    extra_envelopes: Optional[dict[str, np.ndarray]] = None

    def clipped(self, max_current: float) -> "_Calculation":
        """The calculation with every signal bounded by a maximum current."""
        return _Calculation(
            self.magnitude_name,
            np.clip(self.pcc_signal, -max_current, max_current),
            np.clip(self.upper_envelope, -max_current, max_current),
            np.clip(self.lower_envelope, -max_current, max_current),
            _clipped(self.extra_envelopes, max_current),
        )


class GridForming:
    """Generates the envelopes of one operating condition of a GFM test."""

    def generate(
        self,
        working_path: Path,
        parameters: GFMParameters,
        pcs_name: str,
        bm_name: str,
        oc_name: str,
        producer_name: str,
    ) -> GFMTestReport:
        """
        Obtains the envelopes of an operating condition and writes them, with the figures and,
        when the producer curves are given, their check, under working_path.

        Parameters
        ----------
        working_path : Path
            The directory path for intermediate and final outputs.
        parameters : GFMParameters
            The parsed parameter configuration object.
        pcs_name : str
            The name of the PCS.
        bm_name : str
            The name of the benchmark.
        oc_name : str
            The name of the operating condition.
        producer_name : str
            The name of the producer, that of the directory holding its curves.

        Returns
        -------
        GFMTestReport
            What the report shows of the test: its parameters and, when the producer curves are
            given, their compliance and checks.
        """
        parameters.set_section(pcs_name, bm_name, oc_name)
        title = f"{pcs_name}.{bm_name}.{oc_name}"

        try:
            envelopes = self._obtain_envelopes(working_path, parameters, pcs_name, title)
            compliance = Compliance.WithoutEnvelopes
        except (ValueError, configparser.Error) as e:
            LOGGER.error(f"The envelopes of {title} cannot be obtained: {e}")
            envelopes = None
            compliance = Compliance.InvalidTest
        if envelopes is None:
            return GFMTestReport(
                producer_name=producer_name,
                pcs=pcs_name,
                benchmark=bm_name,
                operating_condition=oc_name,
                magnitude="",
                parameters=[],
                compliance=compliance,
                envelope=None,
                modes=[],
            )

        checked = self._check_producer_curves(
            working_path, parameters, producer_name, title, envelopes
        )
        curves_check = checked.check
        producer_signal = curves_check.signal if curves_check else None

        self._export_csv(working_path, title, envelopes, producer_signal)
        save_results(working_path / "results.json", envelopes, curves_check)
        self._plot(working_path, title, envelopes, producer_signal, checked.simulated)

        return GFMTestReport(
            producer_name=producer_name,
            pcs=pcs_name,
            benchmark=bm_name,
            operating_condition=oc_name,
            magnitude=envelopes.magnitude,
            parameters=envelopes.parameters,
            compliance=curves_check.compliance if curves_check else None,
            envelope=curves_check.envelope if curves_check else None,
            modes=curves_check.modes if curves_check else [],
            simulated=checked.simulated is not None,
        )

    def _obtain_envelopes(
        self, working_path: Path, parameters: GFMParameters, pcs_name: str, title: str
    ) -> Optional[Envelopes]:
        """
        Obtains the envelopes of the test: read from the directory of envelopes given, or else
        calculated from the parameters of the unit.

        Parameters
        ----------
        working_path : Path
            The directory path for intermediate and final outputs.
        parameters : GFMParameters
            The parsed parameter configuration object.
        pcs_name : str
            The name of the PCS.
        title : str
            The name of the test.

        Returns
        -------
        Optional[Envelopes]
            The envelopes of the test, None when the directory given lacks them or when the unit
            declares no parameters to calculate them.

        Raises
        ------
        ValueError
            If the envelopes are calculated and the unit declares a value no envelope can be
            obtained with, which the performance verification reads without the check the
            envelope generation makes.
        """
        envelopes_path = parameters.get_envelopes_path()
        if envelopes_path is None:
            if not parameters.declares_unit_parameters():
                return None
            parameters.check_producer_values()
            return self._calculate_test_envelopes(working_path, parameters, pcs_name, title)

        test_path = envelopes_path.joinpath(*title.split("."))
        try:
            envelopes = read_envelopes(test_path, title)
        except (OSError, ValueError, KeyError) as e:
            LOGGER.error(f"The envelopes in '{test_path}' cannot be read. {e}")
            return None
        if envelopes is None:
            LOGGER.warning(f"No envelopes for the test in '{test_path}'")
        return envelopes

    def _calculate_test_envelopes(
        self, working_path: Path, parameters: GFMParameters, pcs_name: str, title: str
    ) -> Envelopes:
        """
        Calculates the envelopes of the test from the parameters of the unit, writing the
        simulation dump of each set of D and H.

        The producer gives the sets of D and H of the unit (GFMParameters.get_damping_sets), and
        the envelopes cover them all.

        Parameters
        ----------
        working_path : Path
            The directory path for intermediate and final outputs.
        parameters : GFMParameters
            The parsed parameter configuration object.
        pcs_name : str
            The name of the PCS.
        title : str
            The name of the test.

        Returns
        -------
        Envelopes
            The envelopes of the test.

        Raises
        ------
        ValueError
            If the dampings and the inertia the producer and the PCS give make no set.
        """
        x_eff = parameters.get_effective_reactance()

        calculator_name = parameters.get_calculator_name()
        calculator = calculator_factory.get_calculator(calculator_name, parameters)

        time_array, event_time = self._get_time(calculator_name)
        params_list = calculator.get_plot_parameter_names() if calculator else None

        damping_sets = parameters.get_damping_sets()
        if len(damping_sets) > 1:
            LOGGER.info(
                f"Merging the envelopes of {', '.join(s.name for s in damping_sets)} "
                f"for {pcs_name}."
            )
        calculation, other_responses = self._calculate_merged_envelopes(
            working_path,
            title,
            parameters,
            calculator,
            time_array,
            event_time,
            damping_sets,
            x_eff,
        )
        max_current = parameters.get_max_current()
        if max_current is not None:
            # The DTR Fiche I18 bounds every envelope by the short-duration maximum current
            calculation = calculation.clipped(max_current)
            other_responses = _clipped(other_responses, max_current)

        return Envelopes(
            magnitude=calculation.magnitude_name,
            emt=parameters.is_emt(),
            time=time_array,
            event_time=event_time,
            event_duration=calculator.get_event_duration(),
            response=calculation.pcc_signal,
            lower=calculation.lower_envelope,
            upper=calculation.upper_envelope,
            extra=calculation.extra_envelopes,
            parameters=self._get_params_plot_info(
                parameters, params_list, calculator, damping_sets
            ),
            other_responses=other_responses,
            response_name=damping_sets[0].name,
        )

    def _calculate_merged_envelopes(
        self,
        working_path: Path,
        title: str,
        parameters: GFMParameters,
        calculator: GFMCalculator,
        time_array: np.ndarray,
        event_time: float,
        damping_sets: list[DampingSet],
        x_eff: float,
    ) -> tuple[_Calculation, Optional[dict[str, np.ndarray]]]:
        """
        Calculates the envelopes of every set of D and H and merges them.

        Each calculation writes the simulation dump of its own set, named after it.

        Parameters
        ----------
        working_path : Path
            The directory the dumps are written to.
        title : str
            The name of the operating condition, which the dumps start with.
        parameters : GFMParameters
            The parsed parameter configuration object.
        calculator : GFMCalculator
            The instantiated calculator object.
        time_array : np.ndarray
            The simulation time vector.
        event_time : float
            The timestamp of the grid event.
        damping_sets : list[DampingSet]
            The sets, the first one being the one whose response the outputs show.
        x_eff : float
            The effective reactance.

        Returns
        -------
        tuple[_Calculation, Optional[dict[str, np.ndarray]]]
            The signal of the first set and the envelopes that cover every set, with the
            envelopes of each set when the producer asks for them; and the response of every
            other set, by the name of the set, which the figures draw besides them.
        """
        calculated = []
        for damping_set in damping_sets:
            calculated.append(
                self._calculate_envelopes(
                    calculator,
                    time_array,
                    event_time,
                    damping_set.damping,
                    damping_set.inertia,
                    x_eff,
                )
            )
            suffix = f"_{damping_set.name}" if damping_set.name else ""
            self._save_dump(working_path / f"{title}_ini_dump{suffix}.txt", parameters, calculator)

        first = calculated[0]
        upper_envelope, lower_envelope = self._merge_envelopes(calculated)
        extra_envelopes = None
        if len(damping_sets) > 1 and parameters.should_save_all_envelopes():
            extra_envelopes = {}
            for damping_set, calculation in zip(damping_sets, calculated):
                extra_envelopes[f"upper_{damping_set.name}"] = calculation.upper_envelope
                extra_envelopes[f"lower_{damping_set.name}"] = calculation.lower_envelope
        other_responses = {
            damping_set.name: calculation.pcc_signal
            for damping_set, calculation in zip(damping_sets[1:], calculated[1:])
        }
        return (
            _Calculation(
                first.magnitude_name,
                first.pcc_signal,
                upper_envelope,
                lower_envelope,
                extra_envelopes,
            ),
            other_responses or None,
        )

    @staticmethod
    def _merge_envelopes(calculated: list[_Calculation]) -> tuple[np.ndarray, np.ndarray]:
        """
        Merges the envelopes of the sets of D and H into the widest band.

        The envelopes are compared all with all, since the envelopes of a set can cross.

        Parameters
        ----------
        calculated : list[_Calculation]
            The envelopes of every set.

        Returns
        -------
        tuple[np.ndarray, np.ndarray]
            The upper and lower envelopes.
        """
        if len(calculated) == 1:
            return calculated[0].upper_envelope, calculated[0].lower_envelope
        bounds = [
            bound
            for calculation in calculated
            for bound in (calculation.upper_envelope, calculation.lower_envelope)
        ]
        return np.maximum.reduce(bounds), np.minimum.reduce(bounds)

    @staticmethod
    def _save_dump(path: Path, parameters: GFMParameters, calculator: GFMCalculator) -> None:
        producer = parameters.get_producer()
        save_ini_dump(
            path=path,
            parameters=parameters,
            producer_config=producer.get_config() if producer else None,
            calculator=calculator,
        )

    def _check_producer_curves(
        self,
        working_path: Path,
        parameters: GFMParameters,
        producer_name: str,
        title: str,
        envelopes: Envelopes,
    ) -> _CheckedCurves:
        """
        Checks the producer curves of the test against its envelopes, when they are given.

        Parameters
        ----------
        working_path : Path
            The directory path for intermediate and final outputs.
        parameters : GFMParameters
            The parsed parameter configuration object.
        producer_name : str
            The name of the producer, that of the directory holding its curves.
        title : str
            The name of the test.
        envelopes : Envelopes
            The envelopes of the test.

        Returns
        -------
        _CheckedCurves
            The result of the check, whose check is None when no producer curves are given,
            and the curves of a test simulated on the model of the PGU.
        """
        curves_path = parameters.get_producer_curves_path()
        if curves_path is None:
            return self._check_simulated_curves(
                working_path, parameters, producer_name, title, envelopes
            )

        try:
            return _CheckedCurves(
                curves_compliance.check(
                    curves_path / producer_name,
                    working_path,
                    title,
                    envelopes.magnitude,
                    envelopes.time,
                    envelopes.event_time,
                    envelopes.event_duration,
                    envelopes.lower,
                    envelopes.upper,
                )
            )
        except (OSError, ValueError, TypeError, KeyError, configparser.Error) as e:
            # The envelopes are still delivered: only the producer curves cannot be judged
            LOGGER.error(f"The producer curves of {title} cannot be checked. {e}")
            return _CheckedCurves(
                curves_compliance.CurvesCheck(Compliance.InvalidTest, None, None, [])
            )

    def _check_simulated_curves(
        self,
        working_path: Path,
        parameters: GFMParameters,
        producer_name: str,
        title: str,
        envelopes: Envelopes,
    ) -> _CheckedCurves:
        """
        Checks against its envelopes the test simulated on the model of the PGU, when the run
        is given the Dynawo model of the installation.

        Parameters
        ----------
        working_path : Path
            The directory path for intermediate and final outputs.
        parameters : GFMParameters
            The parsed parameter configuration object.
        producer_name : str
            The name of the producer, that of the model of the installation.
        title : str
            The name of the test.
        envelopes : Envelopes
            The envelopes of the test.

        Returns
        -------
        _CheckedCurves
            The result of the check, whose check is None when the run has no model to
            simulate, and the simulated curves when the simulation gives them.
        """
        simulation = parameters.get_model_simulation(producer_name)
        if simulation is None:
            return _CheckedCurves(None)

        if not parameters.declares_unit_parameters():
            LOGGER.error(
                f"The test {title} cannot be simulated on the model of the PGU: it runs at the "
                "operating point of the fiche, in pu of the Pnom of the PGU, which the "
                "[GFM Parameters] section of the INI file of the producer is to declare"
            )
            return _CheckedCurves(
                curves_compliance.CurvesCheck(Compliance.InvalidTest, None, None, [])
            )

        _, bm_name, oc_name = title.split(".")
        try:
            curves = simulation.simulate(
                working_path,
                bm_name,
                oc_name,
                model_curves.fiche_test(parameters),
                envelopes.event_time,
                envelopes.time[-1] - envelopes.event_time,
            )
        except SimulationFailed as e:
            LOGGER.error(f"The test {title} cannot be simulated. {e}")
            return _CheckedCurves(
                curves_compliance.CurvesCheck(Compliance.FailedSimulation, None, None, [])
            )
        except (OSError, ValueError, KeyError, configparser.Error) as e:
            LOGGER.error(f"The test {title} cannot be simulated on the model of the PGU: {e}")
            return _CheckedCurves(
                curves_compliance.CurvesCheck(Compliance.InvalidTest, None, None, [])
            )
        if curves is None:
            LOGGER.info(
                f"The Zone 1 of the Fiche I16 does not simulate {bm_name} at {oc_name}, where "
                "the event moves no current"
            )
            return _CheckedCurves(
                curves_compliance.CurvesCheck(Compliance.NotApplicableTest, None, None, [])
            )
        if parameters.is_curves_only():
            return _CheckedCurves(
                curves_compliance.CurvesCheck(
                    Compliance.Simulated,
                    curves_compliance.on_envelope_time(
                        curves, envelopes.magnitude, envelopes.time
                    ),
                    None,
                    [],
                ),
                curves,
            )
        return _CheckedCurves(
            curves_compliance.check_curves(
                curves,
                envelopes.magnitude,
                envelopes.time,
                envelopes.event_time,
                envelopes.event_duration,
                envelopes.lower,
                envelopes.upper,
            ),
            curves,
        )

    def _get_time(self, calculator_name: str) -> tuple[np.ndarray, float]:
        """
        Generates the simulation time array and event time based on calculator type.

        Parameters
        ----------
        calculator_name : str
            The name identifier of the calculator in use.

        Returns
        -------
        tuple[np.ndarray, float]
            The simulation time steps and the event time.
        """
        if calculator_name in ["SCRJump", "RoCoF"]:
            start_time = constants.SIMULATION_START_TIME_EXTENDED
        else:
            start_time = constants.SIMULATION_START_TIME_DEFAULT

        time_array = np.linspace(
            start_time, constants.SIMULATION_END_TIME, constants.SIMULATION_POINTS
        )
        return time_array, constants.SIMULATION_EVENT_TIME

    def _calculate_envelopes(
        self,
        calculator: GFMCalculator,
        time_array: np.ndarray,
        event_time: float,
        damping_constant: float,
        inertia_constant: float,
        x_eff: float,
    ) -> _Calculation:
        """
        Computes the response envelopes delegating to the specific calculator.

        Parameters
        ----------
        calculator : GFMCalculator
            The instantiated calculator object.
        time_array : np.ndarray
            The simulation time vector.
        event_time : float
            The timestamp of the grid event.
        damping_constant : float
            The system damping parameter (D).
        inertia_constant : float
            The system inertia parameter (H).
        x_eff : float
            The effective reactance.

        Returns
        -------
        _Calculation
            The magnitude identifier, the expected signal and the upper and lower envelopes.
        """
        magnitude_name, pcc_signal, upper_envelope, lower_envelope = (
            calculator.calculate_envelopes(
                D=damping_constant,
                H=inertia_constant,
                Xeff=x_eff,
                time_array=time_array,
                event_time=event_time,
            )
        )
        return _Calculation(magnitude_name, pcc_signal, upper_envelope, lower_envelope)

    def _export_csv(
        self,
        csv_path: Path,
        title: str,
        envelopes: Envelopes,
        producer_signal: np.ndarray = None,
    ) -> None:
        """
        Exports the envelopes to a CSV file.

        Parameters
        ----------
        csv_path : Path
            The directory path to save the CSV.
        title : str
            The file name for the CSV (without extension).
        envelopes : Envelopes
            The envelopes of the test.
        producer_signal : np.ndarray, optional
            The producer curve on the same time values.
        """
        save_results_to_csv(
            path=csv_path / f"{title}.csv",
            magnitude=envelopes.magnitude,
            time_array=envelopes.time,
            pcc_signal=envelopes.response,
            lower_envelope=envelopes.lower,
            upper_envelope=envelopes.upper,
            extra_envelopes=envelopes.extra,
            producer_signal=producer_signal,
        )

    def _get_params_plot_info(
        self,
        parameters: GFMParameters,
        params_list: Optional[list],
        calculator: GFMCalculator,
        damping_sets: list[DampingSet],
    ) -> list[str]:
        """
        Extracts and formats key simulation variables for UI rendering.

        Parameters
        ----------
        parameters : GFMParameters
            The main parameter configuration object.
        params_list : list, optional
            The list of parameter names requested by the calculator.
        calculator : GFMCalculator
            The instantiated calculator object to query, which holds the calculation of the
            last set.
        damping_sets : list[DampingSet]
            The sets of D and H the envelopes cover, each named in the figures.

        Returns
        -------
        list[str]
            A list of formatted string lines for display on plots, with the D and H of every
            set, and the maximum current when the producer gives one.
        """
        if params_list is None:
            return []
        lines = [
            parameter.text.format(parameter.value(parameters))
            for parameter in _PLOT_PARAMETERS
            if parameter.name in params_list
        ]
        if "D" in params_list:
            lines += _damping_lines(damping_sets)
        if "Epsilon" in params_list and len(damping_sets) == 1:
            lines.append(f"Epsilon = {calculator.get_damping_ratio():.3f}")
        max_current = parameters.get_max_current()
        if max_current is not None:
            lines.append(f"Imax = {max_current:.3f} pu")
        return lines

    def _plot(
        self,
        png_path: Path,
        title: str,
        envelopes: Envelopes,
        producer_signal: np.ndarray = None,
        simulated: Optional[pd.DataFrame] = None,
    ) -> None:
        """
        Dispatches variables to render visual plots in PNG and HTML format.

        Parameters
        ----------
        png_path : Path
            The directory path to save the visual plots.
        title : str
            The title of the plot and filename.
        envelopes : Envelopes
            The envelopes of the test, with the response of every other set of D and H.
        producer_signal : np.ndarray, optional
            The producer curve on the same time values.
        simulated : pd.DataFrame, optional
            The curves of a test simulated on the model of the PGU, whose curve the figures
            draw from before the event too.
        """
        plot_results(
            path=png_path / f"{title}.png",
            title=title,
            magnitude=envelopes.magnitude,
            time_array=envelopes.time,
            event_time=envelopes.event_time,
            shift_time=0,
            pcc_signal=envelopes.response,
            lower_envelope=envelopes.lower,
            upper_envelope=envelopes.upper,
            output_format="png&html",
            params_list=envelopes.parameters,
            extra_envelopes=_plot_signals(envelopes),
            producer_signal=producer_signal,
            response_name=envelopes.response_name,
            simulated_curve=(
                functools.partial(
                    curves_compliance.on_envelope_time, simulated, envelopes.magnitude
                )
                if simulated is not None
                else None
            ),
        )


def _clipped(
    signals: Optional[dict[str, np.ndarray]], max_current: float
) -> Optional[dict[str, np.ndarray]]:
    if signals is None:
        return None
    return {name: np.clip(signal, -max_current, max_current) for name, signal in signals.items()}


def _plot_signals(envelopes: Envelopes) -> Optional[dict[str, np.ndarray]]:
    """What the figures draw besides the response and the envelopes: the response of every other
    set of D and H, and the envelopes of each set when the producer asks for them."""
    signals = {
        f"response_{name}": signal for name, signal in (envelopes.other_responses or {}).items()
    }
    signals.update(envelopes.extra or {})
    return signals or None


def _damping_lines(damping_sets: list[DampingSet]) -> list[str]:
    """The lines of the parameter box that give the D and H of every set."""
    if len(damping_sets) == 1:
        return [f"D = {damping_sets[0].damping:.3f}", f"H = {damping_sets[0].inertia:.3f} s"]
    lines = [
        f"{_damping_name(damping_set)} = {damping_set.damping:.3f}" for damping_set in damping_sets
    ]
    inertias = {damping_set.inertia for damping_set in damping_sets}
    if len(inertias) == 1:
        return lines + [f"H = {inertias.pop():.3f} s"]
    return lines + [
        f"H {damping_set.name} = {damping_set.inertia:.3f} s" for damping_set in damping_sets
    ]


def _damping_name(damping_set: DampingSet) -> str:
    """Dmax and Dmin name themselves; a set named after a regime takes D before its name."""
    return damping_set.name if damping_set.name.startswith("D") else f"D {damping_set.name}"
