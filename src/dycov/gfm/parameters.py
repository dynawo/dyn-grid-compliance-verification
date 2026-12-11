#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# (c) 2023/24 RTE
# Developed by Grupo AIA
#     marinjl@aia.es
#     omsg@aia.es
#     demiguelm@aia.es

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional, TypeVar

import numpy as np

from dycov.configuration.cfg import config
from dycov.core.parameters import Parameters
from dycov.files import value_registry
from dycov.gfm import constants
from dycov.gfm.producer import GFMProducer
from dycov.logging import dycov_logging

_GFM_SECTION = "GFM Parameters"
_DEFAULT_SECTION = "DEFAULT"
_POSITIVE_VALUES = ("H", "H_Overdamped", "H_Underdamped", "Xeff")
_NON_NEGATIVE_VALUES = ("Dmax", "Dmin", "D", "D_Overdamped", "D_Underdamped")
_DAMPING_RANGE_KEYS = ("Dmax", "Dmin", "H")
# Read for one more release, when the producer gives neither Dmax nor Dmin
_FORMER_DAMPING_KEYS = ("D", "D_Overdamped", "H_Overdamped", "D_Underdamped", "H_Underdamped")
_REGIME_KEYS = ("D_Overdamped", "H_Overdamped", "D_Underdamped", "H_Underdamped")

_T = TypeVar("_T")


@dataclass(frozen=True)
class DampingSet:
    """A damping and an inertia the envelopes are calculated with.

    The name tells the outputs of the set from those of the others, and is None when the set is
    the only one.
    """

    name: Optional[str]
    damping: float
    inertia: float


class GFMParameters(Parameters):
    """The parameters of a GFM envelope generation.

    Two sources feed it: the producer's INI file, which describes the unit, and the PCS
    configuration, which describes the test and is read from the most specific section that sets
    each option (the operating condition, then the benchmark, then the PCS).
    """

    def __init__(
        self,
        producer_ini: Path,
        selected_pcs: Optional[str],
        output_dir: Path,
        only_dtr: bool,
        emt: bool,
    ) -> None:
        """
        Initializes the parameters object with producer configuration and runtime options.

        Parameters
        ----------
        producer_ini : Path
            Path to the producer's INI configuration file.
        selected_pcs : str, optional
            The specific PCS to evaluate.
        output_dir : Path
            The directory path for saving outputs.
        only_dtr : bool
            Flag indicating if only DTR evaluation is required.
        emt : bool
            Flag to enable EMT simulation mode.
        """
        super().__init__(None, selected_pcs, output_dir, only_dtr)
        self._emt = emt
        self._producer = GFMProducer(producer_ini)

    def set_section(self, pcs_name: str, bm_name: str, oc_name: str) -> None:
        """
        Sets the operating condition whose PCS configuration the getters read.

        Parameters
        ----------
        pcs_name : str
            Name of the PCS.
        bm_name : str
            Name of the benchmark.
        oc_name : str
            Name of the operating condition.
        """
        self._pcs_section = pcs_name
        self._bm_section = f"{pcs_name}.{bm_name}"
        self._oc_section = f"{pcs_name}.{bm_name}.{oc_name}"
        self._eval_sections = (self._oc_section, self._bm_section, self._pcs_section)

    def check_producer_values(self) -> None:
        """
        Rejects the D, H and Xeff of the producer that the envelopes cannot be calculated with.

        Raises
        ------
        ValueError
            If any of them is not a finite number, if an H or Xeff is not above zero, if a D is
            below zero, if Dmax is below Dmin, or if the producer gives no complete damping and
            inertia: Dmax, Dmin and H, or else the former keys. The message names the producer
            file and every value that is not a valid number, or, when they all are, every problem
            of the damping and the inertia.
        """
        producer_config = self._producer.get_config()
        problems = []
        for option in _POSITIVE_VALUES + _NON_NEGATIVE_VALUES:
            if not producer_config.has_option(_GFM_SECTION, option):
                continue
            raw_value = producer_config.get(_GFM_SECTION, option)
            positive = option in _POSITIVE_VALUES
            if not _is_valid_number(raw_value, positive):
                requirement = "above zero" if positive else "not below zero"
                problems.append(
                    f"{option} = {raw_value or '(empty)'} must be a finite number {requirement}"
                )
        if not problems:
            problems = self.__damping_problems()
        if problems:
            raise ValueError(
                f"Invalid values in [{_GFM_SECTION}] of {self._producer.get_producer_ini()}: "
                + "; ".join(problems)
                + "."
            )

    def warn_of_former_damping_keys(self) -> None:
        """
        Warns of the keys of the damping and the inertia that a later release will not read.
        """
        producer_config = self._producer.get_config()
        given = [
            option
            for option in _FORMER_DAMPING_KEYS
            if producer_config.has_option(_GFM_SECTION, option)
        ]
        if not given:
            return
        names = ", ".join(given)
        source = f"[{_GFM_SECTION}] of {self._producer.get_producer_ini()}"
        if self.__producer_gives_damping_range():
            message = (
                f"{source} gives {names}, which {_verb(given)} ignored, since it gives Dmax and "
                "Dmin"
            )
        else:
            keys = "a key of earlier releases" if len(given) == 1 else "keys of earlier releases"
            message = (
                f"{source} gives {names}, {keys} that a later one will not read: give Dmax, "
                "Dmin and H instead"
            )
            if "D" in given:
                message += (
                    ", Dmax = Dmin for a single damping"
                    if not set(_REGIME_KEYS) <= set(given)
                    else "; D is ignored, since it gives the set of each regime"
                )
        dycov_logging.get_logger("GFMParameters").warning(message)

    def is_valid(self) -> bool:
        """
        Checks if the associated producer is a valid GFM model.

        Returns
        -------
        bool
            True if valid, False otherwise.
        """
        return self._producer.is_gfm()

    def is_emt(self) -> bool:
        """
        Returns whether EMT simulation mode is active.

        Returns
        -------
        bool
            True if EMT mode is enabled.
        """
        return self._emt

    def get_calculator_name(self) -> str:
        """
        Retrieves the name of the calculator to be used.

        Returns
        -------
        str
            The calculator identifier string.
        """
        return self.__get_value("calculator")

    def get_effective_reactance(self) -> float:
        """
        Retrieves the effective reactance (Xeff).

        Returns
        -------
        float
            The effective reactance value in pu.
        """
        return self.__get_producer_float("Xeff")

    def get_nominal_apparent_power(self) -> float:
        """
        Retrieves the nominal apparent power (Snom).

        Returns
        -------
        float
            The nominal apparent power.
        """
        return self.__get_producer_float("Snom")

    def get_initial_active_power(self) -> float:
        """
        Calculates and retrieves the initial active power (P0).

        Returns
        -------
        float
            The initial active power in pu.
        """
        p0_definition = self.__get_value("P0")
        return value_registry.extract_defined_value(
            p0_definition, "Pmax", self.get_max_active_power(), 1
        )

    def get_min_active_power(self) -> float:
        """
        Retrieves the minimum active power injection.

        Returns
        -------
        float
            The minimum active power in pu.
        """
        return self.__get_per_unit_power("p_min_injection")

    def get_max_active_power(self) -> float:
        """
        Retrieves the maximum active power injection.

        Returns
        -------
        float
            The maximum active power in pu.
        """
        return self.__get_per_unit_power("p_max_injection")

    def get_initial_reactive_power(self) -> float:
        """
        Calculates and retrieves the initial reactive power (Q0).

        Returns
        -------
        float
            The initial reactive power in pu.
        """
        q0_definition = self.__get_value("Q0")
        if "Qmin" in q0_definition:
            return value_registry.extract_defined_value(
                q0_definition, "Qmin", self.get_min_reactive_power(), 1
            )
        return value_registry.extract_defined_value(
            q0_definition, "Qmax", self.get_max_reactive_power(), 1
        )

    def get_min_reactive_power(self) -> float:
        """
        Retrieves the minimum reactive power.

        Returns
        -------
        float
            The minimum reactive power in pu.
        """
        return self.__get_per_unit_power("q_min")

    def get_max_reactive_power(self) -> float:
        """
        Retrieves the maximum reactive power.

        Returns
        -------
        float
            The maximum reactive power in pu.
        """
        return self.__get_per_unit_power("q_max")

    def get_initial_voltage(self) -> float:
        """
        Retrieves the initial voltage (U0).

        Returns
        -------
        float
            The initial voltage in pu.
        """
        return self.__get_float_value("U0", 1)

    def get_grid_voltage(self) -> float:
        """
        Retrieves the grid voltage (Ugr).

        Returns
        -------
        float
            The grid voltage in pu.
        """
        return self.__get_float_value("Ugr", 1)

    def get_time_to_90(self) -> float:
        """
        Retrieves the time to reach 90% of the steady-state response.

        Returns
        -------
        float
            The time in seconds.
        """
        return self.__get_float_value("TimeTo90", 0.0)

    def get_time_for_tunnel(self) -> float:
        """
        Retrieves the time constant for the margin tunnel decay.

        Returns
        -------
        float
            The time constant in seconds.
        """
        return self.__get_float_value("TimeforTunnel", 0.0)

    def get_final_allowed_tunnel_pn(self) -> float:
        """
        Retrieves the final allowed margin tunnel in absolute nominal power.

        Returns
        -------
        float
            The allowed tunnel margin in pu.
        """
        return self.__get_float_value("FinalAllowedTunnelPn", 0.0)

    def get_final_allowed_tunnel_variation(self) -> float:
        """
        Retrieves the final allowed margin tunnel relative to the signal variation.

        Returns
        -------
        float
            The allowed variation ratio.
        """
        return self.__get_float_value("FinalAllowedTunnelVariation", 0.0)

    def get_margin_low(self) -> float:
        """
        Retrieves the lower envelope margin multiplier.

        Returns
        -------
        float
            The lower margin ratio.
        """
        return self.__get_float_value("MarginLow", 0.0)

    def get_margin_high(self) -> float:
        """
        Retrieves the upper envelope margin multiplier.

        Returns
        -------
        float
            The upper margin ratio.
        """
        return self.__get_float_value("MarginHigh", 0.0)

    def get_pmax_mois_tunnel(self) -> float:
        """
        Retrieves the maximum power limit for the MOIS tunnel.

        Returns
        -------
        float
            The maximum power limit in pu.
        """
        return self.__get_float_value("PmaxMOISTunnel", 0.95)

    def get_pmin_mois_tunnel(self) -> float:
        """
        Retrieves the minimum power limit for the MOIS tunnel.

        Returns
        -------
        float
            The minimum power limit in pu.
        """
        return self.__get_float_value("PminMOISTunnel", 0.95)

    def get_min_ratio(self) -> float:
        """
        Retrieves the minimum parameter variation ratio.

        Returns
        -------
        float
            The minimum ratio.
        """
        return self.__get_float_value("RatioMin", 1.0)

    def get_max_ratio(self) -> float:
        """
        Retrieves the maximum parameter variation ratio.

        Returns
        -------
        float
            The maximum ratio.
        """
        return self.__get_float_value("RatioMax", 1.0)

    def get_base_angular_frequency(self) -> float:
        """
        Retrieves the base angular frequency (Wb) at the nominal frequency.

        The PCS give Wb for 50 Hz; it is scaled to the nominal frequency of the configuration,
        the one the frequencies of the PCS are turned into pu with.

        Returns
        -------
        float
            The base angular frequency in rad/s.
        """
        return self.__get_float_value("Wb", 0.0) * (
            self.get_nominal_frequency() / constants.PCS_WB_FREQUENCY_HZ
        )

    def get_delta_phase(self) -> float:
        """
        Calculates and retrieves the phase jump delta.

        Returns
        -------
        float
            The phase jump delta in degrees.
        """
        value_definition = self.__get_value("DeltaPhase")
        delta_rad = self.__times_total_reactance(value_definition)
        if delta_rad is None:
            delta_rad = float(value_definition)

        return delta_rad * 180 / np.pi

    def get_voltage_step_at_grid(self) -> float:
        """
        Calculates and retrieves the voltage step at the grid side.

        Returns
        -------
        float
            The voltage step at the grid in percentage.
        """
        value_definition = self.__get_value("VoltageStepAtGrid")
        voltage_step = self.__times_total_reactance(value_definition)
        if voltage_step is None:
            return float(value_definition)
        return voltage_step * 100

    def get_voltage_step_at_pdr(self) -> float:
        """
        Calculates and retrieves the voltage step at the point of delivery.

        Returns
        -------
        float
            The voltage step at PDR in percentage.
        """
        x_eff = self.get_effective_reactance()
        x_grid = self.get_grid_reactance()
        return self.get_voltage_step_at_grid() * x_eff / (x_grid + x_eff)

    def get_delta_step(self) -> float:
        """
        Calculates the angle step based on system reactances.

        Returns
        -------
        float
            The calculated angle step in degrees.
        """
        x_grid = self.get_grid_reactance()
        x_eff = self.get_effective_reactance()
        if (x_eff + x_grid) == 0:
            return 0.0
        return (x_eff / (x_eff + x_grid)) * self.get_delta_phase()

    def get_nominal_frequency(self) -> float:
        """
        Retrieves the nominal frequency of the producer, the base of the frequencies in pu.

        Returns
        -------
        float
            The nominal frequency in Hz.
        """
        return self._producer.get_nominal_frequency()

    def get_change_frequency(self) -> float:
        """
        Retrieves the Rate of Change of Frequency (RoCoF).

        Returns
        -------
        float
            The RoCoF value, in pu of the nominal frequency per second.
        """
        return self.__get_float_value("RoCoF", 0.0) / self.get_nominal_frequency()

    def get_change_frequency_duration(self) -> float:
        """
        Retrieves the duration of the RoCoF event.

        Returns
        -------
        float
            The RoCoF duration in seconds.
        """
        return self.__get_float_value("RoCoFDuration", 0.0)

    def get_initial_frequency(self) -> float:
        """
        Retrieves the initial system frequency.

        Returns
        -------
        float
            The initial frequency, in pu of the nominal frequency.
        """
        return self.__get_float_value("Frequency0", 0.0) / self.get_nominal_frequency()

    def get_t_expo_decrease(self) -> float:
        """
        Retrieves the time constant for exponential decrease.

        Returns
        -------
        float
            The exponential decrease time constant in seconds.
        """
        return self.__get_float_value("TimeExponentialDecrease", 0.0)

    def get_pll_time_constant(self) -> float:
        """
        Retrieves the PLL time constant (Tpll).

        Returns
        -------
        float
            The PLL time constant in seconds.
        """
        return self.__get_float_value("Tpll", 0.0)

    def get_margin_low_delay(self) -> float:
        """
        Retrieves the delay of the response scaled by the lower margin (MarginLowDelay).

        Returns
        -------
        float
            The delay in seconds.
        """
        return self.__get_float_value("MarginLowDelay", constants.PHASE_JUMP_MARGIN_LOW_DELAY_S)

    def get_angle_damping_slope(self) -> float:
        """
        Retrieves the slope of the angle damping on D (KddSlope).

        Returns
        -------
        float
            The angle damping per unit of D.
        """
        return self.__get_float_value("KddSlope", constants.ANGLE_DAMPING_PER_DAMPING)

    def get_angle_damping_offset(self) -> float:
        """
        Retrieves the angle damping at D = 0 (KddOffset).

        Returns
        -------
        float
            The angle damping in pu.
        """
        return self.__get_float_value("KddOffset", constants.ANGLE_DAMPING_OFFSET)

    def get_grid_reactance(self) -> float:
        """
        Calculates and retrieves the grid reactance based on SCR.

        Returns
        -------
        float
            The grid reactance in pu.
        """
        return 1 / self.get_scr()

    def get_scr(self) -> float:
        """
        Retrieves the Short-Circuit Ratio (SCR).

        The PCS configuration gives it as a number or as the name of an option of the ``[GFM]``
        section of the tool's configuration (``SCRmin``, ``SCRmax``); without it, ``SCRmax``.

        Returns
        -------
        float
            The Short-Circuit Ratio.
        """
        scr = self.__get_value("SCR")
        if not scr:
            return config.get_float("GFM", "SCRmax", 0.0)
        try:
            return float(scr)
        except ValueError:
            return config.get_float("GFM", scr, 0.0)

    def get_initial_scr(self) -> float:
        """
        Retrieves the initial Short-Circuit Ratio.

        Returns
        -------
        float
            The initial Short-Circuit Ratio.
        """
        return self.__get_float_value("SCRinitial", 0.0)

    def get_final_scr(self) -> float:
        """
        Retrieves the final Short-Circuit Ratio.

        Returns
        -------
        float
            The final Short-Circuit Ratio.
        """
        return self.__get_float_value("SCRfinal", 0.0)

    def get_damping_sets(self) -> list[DampingSet]:
        """
        Retrieves the sets of damping and inertia whose envelopes are merged.

        The producer gives the highest and the lowest damping of the unit, Dmax and Dmin, and
        its inertia H, which make a single set when both dampings are equal; or, for one more
        release, the former keys: one D and H, which is Dmax = Dmin = D, or a set named after
        each regime of the closed-form responses (D_Overdamped and H_Overdamped, D_Underdamped
        and H_Underdamped). The PCS may fix any key of the form the producer gives for its
        tests, the most specific section that fixes it prevailing; a D it fixes stands for
        Dmax and Dmin alike.

        Returns
        -------
        list[DampingSet]
            The sets, the first one being the one whose response the outputs show.

        Raises
        ------
        ValueError
            If the producer gives no complete set, if the PCS fixes a value that is not a valid
            number or a key of the other form, or if Dmax is below Dmin.
        """
        problems = self.__damping_problems()
        if problems:
            raise ValueError(
                f"[{_GFM_SECTION}] of {self._producer.get_producer_ini()}: {problems[0]}"
            )
        if self.__producer_gives_damping_range() or not all(
            self._producer.get_config().has_option(_GFM_SECTION, option) for option in _REGIME_KEYS
        ):
            return self.__damping_range_sets()
        return self.__regime_sets()

    def should_save_all_envelopes(self) -> bool:
        """
        Returns whether to save detailed envelope outputs for debugging.

        Returns
        -------
        bool
            True if all envelopes should be saved, False otherwise.
        """
        return self.__get_producer_option(
            "save_all_envelopes", self._producer.get_config().getboolean, False
        )

    def get_emt_delay(self) -> float:
        """
        Retrieves the EMT delay value for timing compensation.

        Returns
        -------
        float
            The EMT delay in seconds.
        """
        return self.__get_producer_option(
            "emt_delay", self._producer.get_config().getfloat, constants.EMT_DELAY_S
        )

    def __damping_problems(self) -> list[str]:
        """What keeps the dampings and the inertia of the producer from making a set."""
        producer_config = self._producer.get_config()
        given = {
            option
            for option in _DAMPING_RANGE_KEYS + _FORMER_DAMPING_KEYS
            if producer_config.has_option(_GFM_SECTION, option)
        }
        if self.__producer_gives_damping_range():
            missing = [option for option in _DAMPING_RANGE_KEYS if option not in given]
            if missing:
                return [_incomplete_damping_range(missing)]
            d_max = producer_config.getfloat(_GFM_SECTION, "Dmax")
            d_min = producer_config.getfloat(_GFM_SECTION, "Dmin")
            if d_max < d_min:
                return [f"Dmax = {d_max:g} must not be below Dmin = {d_min:g}"]
            return []
        if set(_REGIME_KEYS) <= given or {"D", "H"} <= given:
            return []
        if "D" in given:
            return ["H is missing beside D: give Dmax, Dmin and H instead"]
        regime_keys = [option for option in _REGIME_KEYS if option in given]
        if regime_keys:
            missing = [option for option in _REGIME_KEYS if option not in given]
            return [
                f"{_enumerate(missing)} {_verb(missing)} missing beside "
                f"{_enumerate(regime_keys)}: give Dmax, Dmin and H instead"
            ]
        if "H" in given:
            return [_incomplete_damping_range(["Dmax", "Dmin"])]
        return [_NO_DAMPING]

    def __producer_gives_damping_range(self) -> bool:
        producer_config = self._producer.get_config()
        return any(producer_config.has_option(_GFM_SECTION, option) for option in ("Dmax", "Dmin"))

    def __damping_range_sets(self) -> list[DampingSet]:
        """The sets of Dmax, Dmin and H, which the former D and H also give."""
        self.__reject_pcs_keys(_REGIME_KEYS, "fix Dmax, Dmin or H instead")
        self.__reject_pcs_damping_beside_both_bounds()
        (d_max, max_origin), (d_min, min_origin) = (
            self.__get_damping_bound(option) for option in ("Dmax", "Dmin")
        )
        inertia = self.__get_number("H")
        if d_max < d_min:
            raise ValueError(
                f"Dmax = {d_max:g} {max_origin} must not be below Dmin = {d_min:g} {min_origin}"
            )
        if d_max == d_min:
            return [DampingSet(None, d_max, inertia)]
        return [DampingSet("Dmax", d_max, inertia), DampingSet("Dmin", d_min, inertia)]

    def __regime_sets(self) -> list[DampingSet]:
        """The former set of each regime of the closed-form responses."""
        self.__reject_pcs_keys(
            ("Dmax", "Dmin", "D", "H"), "give Dmax, Dmin and H in the producer instead"
        )
        d_over, h_over, d_under, h_under = (self.__get_number(option) for option in _REGIME_KEYS)
        return [
            DampingSet("overdamped", d_over, h_over),
            DampingSet("underdamped", d_under, h_under),
        ]

    def __reject_pcs_keys(self, options: tuple[str, ...], instead: str) -> None:
        """Rejects the keys the PCS fixes that the form the producer gives has not."""
        settings = [self.__pcs_setting((option,)) for option in options]
        fixed = [f"{option} in [{section}]" for section, option in filter(None, settings)]
        if fixed:
            raise ValueError(
                f"the PCS fixes {_enumerate(fixed)}, which the damping and inertia the producer "
                f"gives do not take: {instead}"
            )

    def __reject_pcs_damping_beside_both_bounds(self) -> None:
        """Rejects a D that a section of the PCS fixes beside Dmax and Dmin, which prevail."""
        for section in self._eval_sections + (_DEFAULT_SECTION,):
            if all(config.has_option(section, option) for option in ("D", "Dmax", "Dmin")):
                raise ValueError(
                    f"[{section}] fixes D beside Dmax and Dmin, which leave it nothing to fix"
                )

    def __get_damping_bound(self, option: str) -> tuple[float, str]:
        """Dmax or Dmin, which a D the PCS fixes, or else the former D of the producer, gives,
        and where it comes from."""
        setting = self.__pcs_setting((option, "D"))
        if setting:
            return self.__get_pcs_number(*setting), f"in [{setting[0]}]"
        producer_option = option if self.__producer_gives_damping_range() else "D"
        value = self._producer.get_config().getfloat(_GFM_SECTION, producer_option)
        return value, "of the producer"

    def __get_number(self, option: str) -> float:
        """A number the PCS fixes, or else the producer gives."""
        setting = self.__pcs_setting((option,))
        if setting:
            return self.__get_pcs_number(*setting)
        return self._producer.get_config().getfloat(_GFM_SECTION, option)

    def __pcs_setting(self, options: tuple[str, ...]) -> Optional[tuple[str, str]]:
        """The most specific section of the PCS configuration that fixes one of the options,
        and the one it fixes."""
        for section in self._eval_sections + (_DEFAULT_SECTION,):
            for option in options:
                if config.has_option(section, option):
                    return section, option
        return None

    @staticmethod
    def __get_pcs_number(section: str, option: str) -> float:
        raw_value = config.get_value(section, option) or ""
        positive = option in _POSITIVE_VALUES
        if not _is_valid_number(raw_value, positive):
            requirement = "above zero" if positive else "not below zero"
            raise ValueError(
                f"{option} = {raw_value or '(empty)'} in [{section}] must be a finite number "
                f"{requirement}"
            )
        return float(raw_value)

    def __times_total_reactance(self, value_definition: str) -> Optional[float]:
        """The value of a definition ``k*(Xeff+Xgrid)``, or None if it is a plain number."""
        if "*" not in value_definition:
            return None
        multiplier = float(value_definition.split("*")[0])
        return multiplier * (self.get_effective_reactance() + self.get_grid_reactance())

    def __get_per_unit_power(self, option: str) -> float:
        return (
            float(self._producer.get_config().get(_DEFAULT_SECTION, option))
            / self.get_nominal_apparent_power()
        )

    def __get_producer_float(self, option: str) -> float:
        return float(self._producer.get_config().get(_GFM_SECTION, option))

    def __get_producer_option(
        self, option: str, read: Callable[[str, str], _T], fallback: _T
    ) -> _T:
        """An option of the producer's GFM section, or fallback when it is missing or malformed."""
        if not self._producer.get_config().has_option(_GFM_SECTION, option):
            return fallback
        try:
            return read(_GFM_SECTION, option)
        except ValueError:
            return fallback

    def __section_setting(self, option: str) -> str:
        """The most specific section of the PCS configuration that sets option."""
        setting = self.__pcs_setting((option,))
        return setting[0] if setting else _DEFAULT_SECTION

    def __get_value(self, option: str) -> str:
        return config.get_value(self.__section_setting(option), option)

    def __get_float_value(self, option: str, default_value: float) -> float:
        return config.get_float(self.__section_setting(option), option, default_value)


_NO_DAMPING = (
    "no damping and inertia: give Dmax, Dmin and H, with Dmax = Dmin for a single damping"
)


def _incomplete_damping_range(missing: list[str]) -> str:
    return f"{_enumerate(missing)} {_verb(missing)} missing: Dmax, Dmin and H go together"


def _enumerate(options: list[str]) -> str:
    if len(options) < 3:
        return " and ".join(options)
    return ", ".join(options[:-1]) + f" and {options[-1]}"


def _verb(options: list[str]) -> str:
    return "is" if len(options) == 1 else "are"


def _is_valid_number(raw_value: str, positive: bool) -> bool:
    try:
        value = float(raw_value)
    except ValueError:
        return False
    return math.isfinite(value) and (value > 0 if positive else value >= 0)
