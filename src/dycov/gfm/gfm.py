#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# (c) 2023/24 RTE
# Developed by Grupo AIA
#     marinjl@aia.es
#     omsg@aia.es
#     demiguelm@aia.es

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, NamedTuple, Optional

import numpy as np

from dycov.gfm import constants
from dycov.gfm.calculators import calculator_factory
from dycov.gfm.calculators.gfm_calculator import GFMCalculator
from dycov.gfm.outputs import plot_results, save_ini_dump, save_results_to_csv
from dycov.gfm.parameters import DampingSet, GFMParameters
from dycov.logging import dycov_logging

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
        "VoltageStepAtPDR", "ΔV_PGU = {:.3f} pu", lambda p: p.get_voltage_step_at_pdr() / 100
    ),
    _PlotParameter("AngleStepAtPDR", "Δθ_PGU = {:.3f}°", lambda p: p.get_delta_step()),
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


@dataclass
class _Envelopes:
    """
    What a calculation gives: the expected signal and the envelopes around it.
    """

    magnitude_name: str
    pcc_signal: np.ndarray
    upper_envelope: np.ndarray
    lower_envelope: np.ndarray
    extra_envelopes: Optional[dict[str, np.ndarray]] = None


class GridForming:
    """Generates the envelopes of one operating condition of a GFM test."""

    def generate(
        self,
        working_path: Path,
        parameters: GFMParameters,
        pcs_name: str,
        bm_name: str,
        oc_name: str,
    ) -> None:
        """
        Calculates the envelopes of an operating condition and writes them, with the
        simulation dump and the figures, under working_path.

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
        bm_name : str
            The name of the benchmark.
        oc_name : str
            The name of the operating condition.

        Raises
        ------
        ValueError
            If the dampings and the inertia the producer and the PCS give make no set.
        """
        parameters.set_section(pcs_name, bm_name, oc_name)
        x_eff = parameters.get_effective_reactance()

        calculator_name = parameters.get_calculator_name()
        calculator = calculator_factory.get_calculator(calculator_name, parameters)

        time_array, event_time = self._get_time(calculator_name)
        params_list = calculator.get_plot_parameter_names() if calculator else None

        damping_sets = parameters.get_damping_sets()
        title = f"{pcs_name}.{bm_name}.{oc_name}"
        if len(damping_sets) > 1:
            LOGGER.info(
                f"Merging the envelopes of {', '.join(s.name for s in damping_sets)} "
                f"for {pcs_name}."
            )
        envelopes, plot_signals = self._calculate_merged_envelopes(
            working_path,
            title,
            parameters,
            calculator,
            time_array,
            event_time,
            damping_sets,
            x_eff,
        )

        save_results_to_csv(
            path=working_path / f"{title}.csv",
            magnitude=envelopes.magnitude_name,
            time_array=time_array,
            pcc_signal=envelopes.pcc_signal,
            lower_envelope=envelopes.lower_envelope,
            upper_envelope=envelopes.upper_envelope,
            extra_envelopes=envelopes.extra_envelopes,
        )

        self._plot(
            working_path,
            title,
            _Envelopes(
                envelopes.magnitude_name,
                envelopes.pcc_signal,
                envelopes.upper_envelope,
                envelopes.lower_envelope,
                plot_signals,
            ),
            time_array,
            event_time,
            self._get_params_plot_info(parameters, params_list, calculator, damping_sets),
            damping_sets[0].name,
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
    ) -> tuple[_Envelopes, Optional[dict[str, np.ndarray]]]:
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
        tuple[_Envelopes, Optional[dict[str, np.ndarray]]]
            The signal of the first set and the envelopes that cover every set, with the
            envelopes of each set when the producer asks for them; and what the figures draw
            besides them, the response of every other set and those envelopes.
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
            for damping_set, envelopes in zip(damping_sets, calculated):
                extra_envelopes[f"upper_{damping_set.name}"] = envelopes.upper_envelope
                extra_envelopes[f"lower_{damping_set.name}"] = envelopes.lower_envelope
        plot_signals = {
            f"response_{damping_set.name}": envelopes.pcc_signal
            for damping_set, envelopes in zip(damping_sets[1:], calculated[1:])
        }
        plot_signals.update(extra_envelopes or {})
        return (
            _Envelopes(
                first.magnitude_name,
                first.pcc_signal,
                upper_envelope,
                lower_envelope,
                extra_envelopes,
            ),
            plot_signals or None,
        )

    @staticmethod
    def _merge_envelopes(calculated: list[_Envelopes]) -> tuple[np.ndarray, np.ndarray]:
        """
        Merges the envelopes of the sets of D and H into the widest band.

        The envelopes are compared all with all, since the envelopes of a set can cross.

        Parameters
        ----------
        calculated : list[_Envelopes]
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
            for envelopes in calculated
            for bound in (envelopes.upper_envelope, envelopes.lower_envelope)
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
    ) -> _Envelopes:
        """
        Computes analytical response envelopes delegating to the specific calculator.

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
        _Envelopes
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
        return _Envelopes(magnitude_name, pcc_signal, upper_envelope, lower_envelope)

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
            A list of formatted string lines for display on plots.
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
        return lines

    def _plot(
        self,
        png_path: Path,
        title: str,
        envelopes: _Envelopes,
        time_array: np.ndarray,
        event_time: float,
        params_info: list[str],
        response_name: Optional[str],
    ) -> None:
        """
        Draws the envelopes in PNG and HTML format.

        Parameters
        ----------
        png_path : Path
            The directory path to save the visual plots.
        title : str
            The title of the plot and filename.
        envelopes : _Envelopes
            The signal and envelopes to draw, and the other signals the figure draws.
        time_array : np.ndarray
            The simulation time vector.
        event_time : float
            The timestamp when the grid event happens.
        params_info : list[str]
            The lines of the parameter box of the figure.
        response_name : str, optional
            The name of the set whose response is the main signal, when there are several.
        """
        plot_results(
            path=png_path / f"{title}.png",
            title=title,
            magnitude=envelopes.magnitude_name,
            time_array=time_array,
            event_time=event_time,
            shift_time=0,
            pcc_signal=envelopes.pcc_signal,
            lower_envelope=envelopes.lower_envelope,
            upper_envelope=envelopes.upper_envelope,
            output_format="png&html",
            params_list=params_info,
            extra_envelopes=envelopes.extra_envelopes,
            response_name=response_name,
        )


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
