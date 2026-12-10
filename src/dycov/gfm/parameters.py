#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# (c) 2023/24 RTE
# Developed by Grupo AIA
#     marinjl@aia.es
#     omsg@aia.es
#     demiguelm@aia.es

import math
from pathlib import Path
from typing import Callable, Optional, TypeVar

import numpy as np

from dycov.configuration.cfg import config
from dycov.core.parameters import Parameters
from dycov.files import value_registry
from dycov.gfm import constants
from dycov.gfm.producer import GFMProducer
from dycov.logging import dycov_logging

_POWER_TOLERANCE = 1e-9
# A single PGU reaches no power of twice its rated one, so the installation [DEFAULT] describes
# then holds several
_SEVERAL_UNITS = 2.0

_GFM_SECTION = "GFM Parameters"
_DEFAULT_SECTION = "DEFAULT"
_POSITIVE_PRODUCER_VALUES = ("H", "H_Overdamped", "H_Underdamped", "Xeff", "Pnom", "Snom")
_NON_NEGATIVE_PRODUCER_VALUES = ("D", "D_Overdamped", "D_Underdamped")

_T = TypeVar("_T")


class GFMParameters:
    """What the Grid Forming tests of a unit are generated or checked with: the unit, the PCS
    description of the test at hand and the run the tests belong to."""

    def __init__(
        self,
        run: Parameters,
        producer: GFMProducer,
        emt: bool = False,
        producer_curves: Optional[Path] = None,
        envelopes: Optional[Path] = None,
    ) -> None:
        """
        Initializes the parameters of the tests of a unit.

        Parameters
        ----------
        run : Parameters
            The parameters of the run the tests belong to, which owns their working and output
            directories and the selection of PCS: an envelope generation, or the performance
            verification of the producer.
        producer : GFMProducer
            The unit the tests are for.
        emt : bool, optional
            Whether the envelopes are for EMT simulations, whatever the INI file of the unit
            declares. Defaults to False.
        producer_curves : Optional[Path], optional
            Directory of the producer curves to check against the envelopes, one subdirectory
            per unit. Defaults to None, in which case only the envelopes are generated.
        envelopes : Optional[Path], optional
            Directory the envelopes of the unit are read from, as 'dycov generate_gfm_envelopes'
            writes them, instead of being generated. Defaults to None.
        """
        self._run = run
        self._producer = producer
        self._emt = emt
        self._producer_curves = producer_curves
        self._envelopes = envelopes
        # What the producer declares holds for every test, and is reported once
        self._reported_declarations = set()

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

    def get_working_dir(self) -> Path:
        """
        Retrieves the working directory of the run.

        Returns
        -------
        Path
            The working directory.
        """
        return self._run.get_working_dir()

    def get_output_dir(self) -> Path:
        """
        Retrieves the output directory of the run.

        Returns
        -------
        Path
            The output directory.
        """
        return self._run.get_output_dir()

    def get_selected_pcs(self) -> str:
        """
        Retrieves the PCS the run is limited to.

        Returns
        -------
        str
            The PCS name, None when the run is not limited to one.
        """
        return self._run.get_selected_pcs()

    def get_only_dtr(self) -> bool:
        """
        Returns whether the run uses only the PCS of the DTR.

        Returns
        -------
        bool
            True if the PCS of the user are left out.
        """
        return self._run.get_only_dtr()

    def get_producer(self) -> GFMProducer:
        """
        Retrieves the unit the tests are for.

        Returns
        -------
        GFMProducer
            The unit.
        """
        return self._producer

    def check_producer_values(self) -> None:
        """
        Rejects the D, H, Xeff and Pnom of the producer that the envelopes cannot be calculated
        with.

        Raises
        ------
        ValueError
            If any of them is not a finite number, if an H, Xeff or Pnom is not above zero, or
            if a D is below zero; the message names every such value and the producer file.
        """
        producer_config = self._producer.get_config()
        if self.__reads_snom_as_pnom():
            self.__report_snom_read_as_pnom()
        problems = []
        for option in _POSITIVE_PRODUCER_VALUES + _NON_NEGATIVE_PRODUCER_VALUES:
            if not producer_config.has_option(_GFM_SECTION, option):
                continue
            if option == "Snom" and not self.__reads_snom_as_pnom():
                continue
            raw_value = producer_config.get(_GFM_SECTION, option)
            positive = option in _POSITIVE_PRODUCER_VALUES
            if not _is_valid_producer_value(raw_value, positive):
                requirement = "above zero" if positive else "not below zero"
                problems.append(
                    f"{option} = {raw_value or '(empty)'} must be a finite number {requirement}"
                )
        if problems:
            raise ValueError(
                f"Invalid values in [{_GFM_SECTION}] of {self._producer.get_producer_ini()}: "
                + "; ".join(problems)
                + "."
            )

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
        Returns whether the envelopes are for EMT simulations: when the run asks for it, or when
        the INI file of the unit declares that its curves come from them.

        Returns
        -------
        bool
            True if EMT mode is enabled.
        """
        return self._emt or self._producer.get_config().getboolean(
            "GFM Parameters", "emt", fallback=False
        )

    def declares_unit_parameters(self) -> bool:
        """
        Checks whether the INI file of the unit declares the parameters its envelopes are
        generated from.

        Returns
        -------
        bool
            True if the INI file has a [GFM Parameters] section.
        """
        return self._producer.get_config().has_section("GFM Parameters")

    def get_envelopes_path(self) -> Optional[Path]:
        """
        Retrieves the directory the envelopes of the unit are read from.

        Returns
        -------
        Optional[Path]
            The directory of the envelopes, or None when they are generated.
        """
        return self._envelopes

    def get_producer_curves_path(self) -> Optional[Path]:
        """
        Retrieves the directory of the producer curves to check against the envelopes.

        Returns
        -------
        Optional[Path]
            The directory of the producer curves, or None when only envelopes are generated.
        """
        return self._producer_curves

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
        Retrieves the effective reactance (Xeff): the one the PCS fixes, as the Fiche I18 does
        for its ideal converter, or else the one the producer declares.

        Returns
        -------
        float
            The effective reactance value in pu.
        """
        fixed = self.__get_value("Xeff")
        if fixed:
            return float(fixed)
        declared = self._producer.get_config().getfloat("GFM Parameters", "Xeff", fallback=None)
        if declared is None:
            raise ValueError(
                f"{self._producer.get_producer_path()} declares no Xeff in its [GFM Parameters] "
                "section"
            )
        return declared

    def get_damping_constant(self) -> float:
        """
        Retrieves the damping constant (D), which the PCS may fix in place of the producer.

        Returns
        -------
        float
            The damping constant.
        """
        return self._get_optional_float("D")

    def get_inertia_constant(self) -> float:
        """
        Retrieves the inertia constant (H), which the PCS may fix in place of the producer: the
        Fiche I18 sets TR = 10 s, an H of 5 s.

        Returns
        -------
        float
            The inertia constant in seconds.
        """
        return self._get_optional_float("H")

    def get_nominal_active_power(self) -> float:
        """
        Retrieves the rated active power of the PGU (Pnom), the Pn of the DTR Fiche I18, which
        is the base of every per unit value of the Grid Forming tests, their operating points
        included.

        Returns
        -------
        float
            The rated active power, in MW.
        """
        if not self.__reads_snom_as_pnom():
            return self.__get_producer_float("Pnom")
        self.__report_snom_read_as_pnom()
        return self.__get_producer_float("Snom")

    def __reads_snom_as_pnom(self) -> bool:
        producer_config = self._producer.get_config()
        return producer_config.has_option(_GFM_SECTION, "Snom") and not producer_config.has_option(
            _GFM_SECTION, "Pnom"
        )

    def __report_snom_read_as_pnom(self) -> None:
        """Warns that the former Snom is read as Pnom. The run reports it once, before the tests
        are shared out among processes, each of which takes a copy of what was reported."""
        self.__report_once(
            "Snom",
            f"[{_GFM_SECTION}] of {self._producer.get_producer_ini()} declares Snom, which is "
            "now Pnom, the rated active power of the PGU: it is read as Pnom, and the next "
            "release will accept Pnom only",
        )

    def get_initial_active_power(self) -> float:
        """
        Calculates and retrieves the initial active power (P0).

        Returns
        -------
        float
            The initial active power in pu.
        """
        p0 = self.__active_power(self.__get_value("P0"))
        self.__report_beyond_limits(p0)
        return p0

    def __active_power(self, definition: str) -> float:
        """An active power the PCS defines as a number, in pu of Pnom, or as a fraction of Pnom
        or of Pmax, in pu of Pnom."""
        if definition and "pnom" in definition.lower():
            return value_registry.extract_defined_value(definition, "Pnom", 1.0, 1)
        return value_registry.extract_defined_value(
            definition, "Pmax", self.get_max_active_power(), 1
        )

    def __report_beyond_limits(self, p0: float) -> None:
        """Warns of an operating point the unit cannot reach, whose envelopes its limits cut."""
        try:
            p_min, p_max = self.get_min_active_power(), self.get_max_active_power()
        except ValueError:
            return
        if p_min - _POWER_TOLERANCE <= p0 <= p_max + _POWER_TOLERANCE:
            return
        self.__report_once(
            f"P0 of {self._oc_section}",
            f"The active power of {p0:.4g} pu of {self._oc_section} lies beyond the limits of "
            f"the unit, from {p_min:.4g} to {p_max:.4g} pu: its envelopes are bounded by them",
        )

    def get_min_active_power(self) -> float:
        """
        Retrieves the minimum active power, the opposite of the maximum consumption for a storage
        unit whose INI file declares it.

        Returns
        -------
        float
            The minimum active power in pu.
        """
        # The INI file of a verification declares the consumption of a storage unit as
        # p_max_consumption, that of an envelope generation as a negative p_min_injection
        option, p_min = self.__unit_power("p_max_consumption", "p_min_injection")
        return -p_min if option == "p_max_consumption" else p_min

    def get_max_active_power(self) -> float:
        """
        Retrieves the maximum active power injection.

        Returns
        -------
        float
            The maximum active power in pu.
        """
        return self.__unit_power("p_max_injection")[1]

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
        return self.__unit_power("q_min")[1]

    def get_max_reactive_power(self) -> float:
        """
        Retrieves the maximum reactive power.

        Returns
        -------
        float
            The maximum reactive power in pu.
        """
        return self.__unit_power("q_max")[1]

    def __unit_power(self, *options: str) -> tuple[str, float]:
        """A power of the unit under test, in pu of its Pnom, and the name it is declared under.
        In a performance verification [DEFAULT] describes the whole installation, and a power
        that no single PGU reaches is one of its limits that [GFM Parameters] does not restate
        for the PGU."""
        option, value, of_installation = self.__unit_option(*options)
        pnom = self.get_nominal_active_power()
        several_units = abs(float(value)) >= _SEVERAL_UNITS * pnom
        if self._producer_curves is not None and of_installation and several_units:
            self.__report_once(
                option,
                f"The {option} of {value} the producer declares is at least {_SEVERAL_UNITS:g} "
                f"times the Pnom of {pnom} MW of the PGU, as for an installation of several "
                "units: the [GFM Parameters] section is then to declare the limits of the PGU",
            )
        return option, float(value) / pnom

    def __report_once(self, declaration: str, message: str) -> None:
        if declaration not in self._reported_declarations:
            self._reported_declarations.add(declaration)
            dycov_logging.get_logger("GFMParameters").warning(message)

    def __unit_option(self, *options: str) -> tuple[str, str, bool]:
        """A power of the unit under test. The [GFM Parameters] section describes the PGU and
        overrides [DEFAULT], which describes the whole installation when the INI file also
        serves the tests of the PDR, such as those of a performance verification.

        Parameters
        ----------
        *options : str
            The names the power may be declared under, as [DEFAULT] writes them, the preferred
            one first.

        Returns
        -------
        tuple[str, str, bool]
            The name the power is declared under, its value, in MW or MVAr, and whether it is
            that of the installation, [GFM Parameters] not declaring it.

        Raises
        ------
        ValueError
            If neither section declares the power.
        """
        producer_config = self._producer.get_config()
        defaults = producer_config.defaults()
        if producer_config.has_section("GFM Parameters"):
            pgu = producer_config["GFM Parameters"]
            for option in options:
                # Every option of [DEFAULT] shows in the section too
                if option in pgu and pgu.get(option, raw=True) != defaults.get(option):
                    return option, pgu[option], False
        for option in options:
            if option in defaults:
                return option, producer_config.get("DEFAULT", option), True
        raise ValueError(f"The INI file of the producer declares no {' nor '.join(options)}")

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
        Retrieves the maximum power limit for the MOIS tunnel, which the PCS may give as a
        fraction of Pnom, as it gives its operating points.

        Returns
        -------
        float
            The maximum power limit in pu.
        """
        return self.__power_limit("PmaxMOISTunnel", 0.95)

    def get_pmin_mois_tunnel(self) -> float:
        """
        Retrieves the minimum power limit for the MOIS tunnel, which the PCS may give as a
        fraction of Pnom, as it gives its operating points.

        Returns
        -------
        float
            The minimum power limit in pu.
        """
        return self.__power_limit("PminMOISTunnel", 0.95)

    def __power_limit(self, option: str, default_value: float) -> float:
        definition = self.__get_value(option)
        if not definition:
            return default_value
        return self.__active_power(definition)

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
        section of the tool's configuration (``SCRmin``, ``SCRmed``, ``SCRmax``); without it,
        ``SCRmax``.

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
            self.__warn_of_the_new_scr_max(scr)
            return config.get_float("GFM", scr, 0.0)

    def __warn_of_the_new_scr_max(self, scr: str) -> None:
        """A description of the user written for the SCRmax of 10 the tool had before the DTR
        Fiche I18 now gets the 20 of the fiche."""
        if scr != "SCRmax":
            return
        section = next(
            (section for section in self._eval_sections if config.has_option(section, "SCR")),
            None,
        )
        if section is not None and config.is_set_by_user(section, "SCR"):
            self.__report_once(
                f"SCR of {section}",
                f"The SCR of [{section}] of the user's configuration names SCRmax, which is now "
                "20, the maximum short-circuit ratio of the DTR Fiche I18; the 10 it was before "
                "is SCRmed",
            )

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

    def get_hybrid_parameters(self) -> Optional[tuple[float, ...]]:
        """
        Retrieves the D and H parameters for hybrid (over/underdamped) conditions.

        Returns
        -------
        Optional[tuple[float, ...]]
            A tuple containing
            (D_Overdamped, H_Overdamped, D_Underdamped, H_Underdamped), or None unless all four
            are given.
        """
        return self.__all_or_none(
            ("D_Overdamped", "H_Overdamped", "D_Underdamped", "H_Underdamped")
        )

    def get_standard_parameters(self) -> Optional[tuple[float, ...]]:
        """
        Retrieves standard D and H parameters.

        Returns
        -------
        Optional[tuple[float, ...]]
            A tuple containing (D, H), or None unless both are given.
        """
        return self.__all_or_none(("D", "H"))

    def _get_optional_float(self, option: str) -> Optional[float]:
        """
        Retrieves a number the PCS configuration or the producer may give.

        Parameters
        ----------
        option : str
            The configuration key to evaluate.

        Returns
        -------
        Optional[float]
            The number the PCS configuration gives, else the one the producer gives, or None
            when neither gives a number.
        """
        val_str = self.__get_value(option)
        if val_str:
            try:
                return float(val_str)
            except ValueError:
                pass
        return self.__get_producer_option(option, self._producer.get_config().getfloat, None)

    def get_envelope_magnitude(self, default: str) -> str:
        """
        Retrieves the magnitude the envelopes of the test bound, when the PCS names one in place
        of the one its calculator bounds by default.

        Parameters
        ----------
        default : str
            The magnitude the calculator bounds when the PCS names none.

        Returns
        -------
        str
            The name of the magnitude, such as "P" or "Ip".
        """
        return self.__get_value("envelope_magnitude") or default

    def get_max_current(self) -> Optional[float]:
        """
        Retrieves the short-duration maximum current of the unit (Imax), when declared.

        Returns
        -------
        Optional[float]
            The maximum current in pu of Pnom, or None when the producer declares none.
        """
        return self._producer.get_config().getfloat("GFM Parameters", "Imax", fallback=None)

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

    def __all_or_none(self, options: tuple[str, ...]) -> Optional[tuple[float, ...]]:
        values = tuple(self._get_optional_float(option) for option in options)
        return values if None not in values else None

    def __times_total_reactance(self, value_definition: str) -> Optional[float]:
        """The value of a definition ``k*(Xeff+Xgrid)``, or None if it is a plain number."""
        if "*" not in value_definition:
            return None
        multiplier = float(value_definition.split("*")[0])
        return multiplier * (self.get_effective_reactance() + self.get_grid_reactance())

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
        return next(
            (section for section in self._eval_sections if config.has_option(section, option)),
            _DEFAULT_SECTION,
        )

    def __get_value(self, option: str) -> str:
        return config.get_value(self.__section_setting(option), option)

    def __get_float_value(self, option: str, default_value: float) -> float:
        return config.get_float(self.__section_setting(option), option, default_value)


def _is_valid_producer_value(raw_value: str, positive: bool) -> bool:
    try:
        value = float(raw_value)
    except ValueError:
        return False
    return math.isfinite(value) and (value > 0 if positive else value >= 0)
