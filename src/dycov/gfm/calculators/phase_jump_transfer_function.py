#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# (c) 2023/24 RTE
# Developed by Grupo AIA
#     marinjl@aia.es
#     omsg@aia.es
#     demiguelm@aia.es

from typing import Optional

import numpy as np
from scipy import signal
from scipy.integrate import trapezoid
from scipy.optimize import brentq

from dycov.gfm import constants
from dycov.gfm.calculators.gfm_calculator import GFMCalculator
from dycov.gfm.parameters import GFMParameters
from dycov.logging import dycov_logging


class PhaseJumpTransferFunction(GFMCalculator):
    """Handles the GFM response to a phase jump event, as RTE's notebook computes it.

    The responses are those of the transfer function of a virtual synchronous machine whose PLL
    is a washout filter, which serves any damping without telling overdamped from underdamped.
    """

    def __init__(self, gfm_params: GFMParameters) -> None:
        """
        Initializes the PhaseJumpTransferFunction calculator.

        Parameters
        ----------
        gfm_params : GFMParameters
            The shared configuration parameters.
        """
        super().__init__(gfm_params=gfm_params)
        self._delta_phase = gfm_params.get_delta_phase()
        self._initial_active_power = gfm_params.get_initial_active_power()
        self._min_active_power = gfm_params.get_min_active_power()
        self._max_active_power = gfm_params.get_max_active_power()
        self._t_pll = (
            gfm_params.get_pll_time_constant() or constants.PHASE_JUMP_PLL_TIME_CONSTANT_S
        )
        self._margin_low_delay = gfm_params.get_margin_low_delay()
        self._angle_damping_slope = gfm_params.get_angle_damping_slope()
        self._angle_damping_offset = gfm_params.get_angle_damping_offset()

    def get_plot_parameter_names(self) -> list[str]:
        """
        Retrieves parameters relevant for rendering Phase Jump plots.

        Returns
        -------
        list[str]
            A list of parameter names to be displayed.
        """
        return ["P0", "Q0", "DeltaPhase", "AngleStepAtPDR", "SCR", "Xeff", "D", "H"]

    def calculate_envelopes(
        self, D: float, H: float, Xeff: float, time_array: np.ndarray, event_time: float
    ) -> tuple[str, np.ndarray, np.ndarray, np.ndarray]:
        """
        Calculates the active power response and bounding envelopes for a Phase Jump.

        Parameters
        ----------
        D : float
            The damping constant.
        H : float
            The inertia constant.
        Xeff : float
            The effective reactance.
        time_array : np.ndarray
            The simulation time vector, equally spaced.
        event_time : float
            The timestamp of the event.

        Returns
        -------
        tuple[str, np.ndarray, np.ndarray, np.ndarray]
            The magnitude name ("Ip"),
            main signal, upper envelope, and lower envelope arrays.
        """
        logger = dycov_logging.get_logger("PhaseJumpTransferFunction")
        logger.debug(f"Input Params D={D} H={H} Xeff {Xeff}")
        logger.debug(
            f"Input Params Phase={self._delta_phase} SCR={self._scr} "
            f"P0={self._initial_active_power} "
            f"PMin={self._min_active_power} "
            f"PMax={self._max_active_power}"
        )

        x_total = Xeff + 1 / self._scr
        phase_jump = np.deg2rad(self._delta_phase)

        self._h_vals = np.array([H, H * self._min_ratio, H * self._max_ratio])
        self._d_vals = np.array([D, D * self._max_ratio, D * self._min_ratio])
        transfer_functions = [
            self._get_transfer_function(d_val, h_val, x_total)
            for d_val, h_val in zip(self._d_vals, self._h_vals)
        ]
        responses = [
            self._get_response(transfer_function, phase_jump, time_array, event_time)
            for transfer_function in transfer_functions
        ]

        nominal = responses[self._ORIGINAL_PARAMS_IDX]
        amplified = (1 + self._margin_high) * nominal
        reduced = (1 - self._margin_low) * nominal
        traces = responses + [
            amplified,
            reduced,
            self._delay(reduced, self._margin_low_delay, time_array),
        ]
        decay_bound = self._get_decay_bound(
            (1 + self._margin_high) * phase_jump,
            transfer_functions[self._ORIGINAL_PARAMS_IDX],
            time_array,
            event_time,
        )
        if decay_bound is not None:
            traces.append(decay_bound)

        p_peak = abs(phase_jump) * self._initial_voltage * self._grid_voltage / x_total
        tunnel = self._get_time_tunnel(p_peak=p_peak, time_array=time_array, event_time=event_time)
        final_tunnel = self._get_tunnel(p_peak)

        p_pcc = self._initial_active_power + nominal
        p_up = np.clip(
            self._initial_active_power + np.maximum.reduce(traces) + tunnel,
            final_tunnel - 1,
            self._max_active_power,
        )
        p_down = np.clip(
            self._initial_active_power + np.minimum.reduce(traces) - tunnel,
            self._min_active_power,
            1 - final_tunnel,
        )

        if self._is_emt_flag:
            pcc_signal, upper_envelope, lower_envelope = self._delay_by_emt_from_p0(
                p_pcc, p_up, p_down, time_array, event_time
            )
        else:
            upper_envelope, lower_envelope, pcc_signal = p_up, p_down, p_pcc

        return "Ip", pcc_signal, upper_envelope, lower_envelope

    def _delay_by_emt_from_p0(
        self,
        p_pcc: np.ndarray,
        p_up: np.ndarray,
        p_down: np.ndarray,
        time_array: np.ndarray,
        event_time: float,
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """
        Delays the response and its envelopes by the EMT delay, from the event.

        Meanwhile the response holds P0, and the envelopes span from P0 to the values they start
        from after the delay, so that both a unit still at P0 and one already responding stay
        within them.

        Parameters
        ----------
        p_pcc : np.ndarray
            The response of the nominal D and H.
        p_up : np.ndarray
            The upper envelope.
        p_down : np.ndarray
            The lower envelope.
        time_array : np.ndarray
            The simulation time vector, equally spaced.
        event_time : float
            The timestamp of the event.

        Returns
        -------
        tuple[np.ndarray, np.ndarray, np.ndarray]
            The delayed response, upper envelope and lower envelope.
        """
        p0 = self._initial_active_power
        event_index = int(np.argmax(time_array >= event_time))
        upper_meanwhile = max(p0, p_up[event_index])
        lower_meanwhile = min(p0, p_down[event_index])
        return (
            self._apply_delay(self._emt_delay, p0, time_array, p_pcc, event_time),
            self._apply_delay(self._emt_delay, upper_meanwhile, time_array, p_up, event_time),
            self._apply_delay(self._emt_delay, lower_meanwhile, time_array, p_down, event_time),
        )

    def _get_transfer_function(
        self, D: float, H: float, x_total: float
    ) -> signal.TransferFunction:
        """
        Builds the transfer function from the phase of the infinite bus to the active power.

        Parameters
        ----------
        D : float
            The damping constant.
        H : float
            The inertia constant.
        x_total : float
            The reactance between the converter and the infinite bus.

        Returns
        -------
        signal.TransferFunction
            The transfer function, in pu of active power per radian.
        """
        u_prod = self._initial_voltage * self._grid_voltage
        w_b = self._base_angular_frequency
        wn = np.sqrt(w_b * u_prod / (2 * H * x_total))
        xi = D / 2 * np.sqrt(x_total / (2 * H * w_b * u_prod))
        angle_damping = self._angle_damping_slope * D + self._angle_damping_offset
        t_pll = self._t_pll

        return signal.TransferFunction(
            [-2 * H * t_pll, -2 * H - D * t_pll, 0, 0],
            [
                w_b * t_pll / wn**2,
                w_b / wn**2 + w_b * t_pll * 2 * xi / wn + angle_damping * t_pll,
                w_b * t_pll + angle_damping,
                w_b,
            ],
        )

    @staticmethod
    def _get_response(
        transfer_function: signal.TransferFunction,
        phase_jump: float,
        time_array: np.ndarray,
        event_time: float,
    ) -> np.ndarray:
        """
        Simulates the active power deviation of the converter after the phase jump.

        Parameters
        ----------
        transfer_function : signal.TransferFunction
            The transfer function of the converter.
        phase_jump : float
            The phase jump of the infinite bus, in radians.
        time_array : np.ndarray
            The simulation time vector, equally spaced.
        event_time : float
            The timestamp of the event.

        Returns
        -------
        np.ndarray
            The active power deviation in pu, zero before the event.
        """
        phase_step = np.where(time_array >= event_time, phase_jump, 0.0)
        _, response, _ = signal.lsim(transfer_function, U=phase_step, T=time_array - time_array[0])
        return response

    @staticmethod
    def _delay(deviation: np.ndarray, delay: float, time_array: np.ndarray) -> np.ndarray:
        """
        Delays a deviation, which is zero meanwhile, its value before the event.

        Parameters
        ----------
        deviation : np.ndarray
            The deviation to delay.
        delay : float
            The delay in seconds.
        time_array : np.ndarray
            The simulation time vector.

        Returns
        -------
        np.ndarray
            The delayed deviation.
        """
        return np.interp(time_array - delay, time_array, deviation, left=0.0)

    def _get_decay_bound(
        self,
        phase_jump: float,
        transfer_function: signal.TransferFunction,
        time_array: np.ndarray,
        event_time: float,
    ) -> Optional[np.ndarray]:
        """
        Fits an exponential to the decay of the peaks of the response to a phase jump.

        The exponential starts at the largest peak within the time vector, the jump itself in
        practice, and decays as the response does, as _get_decay_time_constant measures it.
        The response is simulated on the steps of the time vector until its slowest mode has
        died out, past the end of the vector if need be, so that its whole decay is timed
        wherever the curves end. Only a response that still has not fallen to 10 % of its peak
        at the end of that simulation, capped at PHASE_JUMP_DECAY_MAX_HORIZON_S, takes the decay
        of the slowest mode instead.

        Parameters
        ----------
        phase_jump : float
            The phase jump, in radians, whose response it bounds.
        transfer_function : signal.TransferFunction
            The transfer function of the converter.
        time_array : np.ndarray
            The simulation time vector, equally spaced.
        event_time : float
            The timestamp of the event.

        Returns
        -------
        Optional[np.ndarray]
            The exponential on the time vector, zero before the event, or None when the
            converter has a mode that does not decay.
        """
        slowest_decay_rate = np.min(-np.real(transfer_function.poles))
        if slowest_decay_rate <= 0:
            return None
        if event_time > time_array[-1]:
            return np.zeros_like(time_array)

        horizon = min(
            np.log(1 / constants.PHASE_JUMP_DECAY_RESIDUE) / slowest_decay_rate,
            constants.PHASE_JUMP_DECAY_MAX_HORIZON_S,
        )
        time = _extend_until(time_array, event_time + horizon)
        response = self._get_response(transfer_function, phase_jump, time, event_time)
        after_event = time >= event_time
        time, values = time[after_event], response[after_event]
        largest = int(np.argmax(np.abs(values[: np.count_nonzero(time_array >= event_time)])))
        amplitude = abs(values[largest])
        if amplitude == 0:
            return np.zeros_like(time_array)

        time_constant = self._get_decay_time_constant(
            np.abs(values[largest:]) / amplitude, time[largest:]
        )
        if time_constant is None:
            time_constant = 1 / slowest_decay_rate
        bound = (
            np.sign(values[largest])
            * amplitude
            * np.exp(-(time_array - time[largest]) / time_constant)
        )
        return np.where(time_array >= event_time, bound, 0.0)

    @staticmethod
    def _get_decay_time_constant(magnitude: np.ndarray, time: np.ndarray) -> Optional[float]:
        """
        Measures how fast a deviation decays from its largest peak.

        The deviation falls below a level for good when the largest value it still reaches
        drops below it. RTE's notebook times the decay by when its peaks fall below 5 % of the
        largest one, and gives the exponential from that peak the time constant that takes it
        to 5 % then. That time jumps whenever a peak is close to 5 %, whether the peaks or the
        deviation itself are timed, and the envelopes jump with it. So the levels are taken
        from 2.5 % to 10 %, an octave either side of 5 %, and the time constant is that of the
        exponential that falls below them, on average, when the deviation does: the area of
        the decay of the deviation between those levels equals the exponential's. It is that
        of the deviation itself when the deviation decays as an exponential, and changes
        smoothly with the damping of the converter.

        Parameters
        ----------
        magnitude : np.ndarray
            The absolute value of the deviation from its largest peak on, relative to that peak.
        time : np.ndarray
            The times of the deviation.

        Returns
        -------
        Optional[float]
            The time constant, or None when the deviation does not fall below 10 % within the
            times given.
        """
        lowest, highest = constants.PHASE_JUMP_DECAY_LEVELS
        duration = time[-1] - time[0]
        decay = np.maximum.accumulate(magnitude[::-1])[::-1]
        area = trapezoid(np.clip(decay, lowest, highest) - lowest, time)
        if duration <= 0 or area >= duration * (highest - lowest):
            return None

        def exponential_area(time_constant: float) -> float:
            # The exponential stays above the levels below `crossed` for the whole duration,
            # and above every other level for time_constant * ln(1 / level)
            crossed = np.clip(np.exp(-duration / time_constant), lowest, highest)
            return duration * (crossed - lowest) + time_constant * (
                _level_integral(highest) - _level_integral(crossed)
            )

        upper = area / (_level_integral(highest) - _level_integral(lowest))
        while exponential_area(upper) < area:
            upper *= 2
        return brentq(lambda time_constant: exponential_area(time_constant) - area, 1e-9, upper)

    def _get_tunnel(self, p_peak: float) -> float:
        """
        Calculates the static tolerance margin ('tunnel') for Phase Jump.

        Parameters
        ----------
        p_peak : float
            The peak power of the jump.

        Returns
        -------
        float
            The calculated tunnel margin in pu.
        """
        return max(self._final_allowed_tunnel_pn, self._final_allowed_tunnel_variation * p_peak)


def _level_integral(level: float) -> float:
    """The integral of ln(1 / level) from 0 to the level."""
    return level * (1 - np.log(level))


def _extend_until(time_array: np.ndarray, end: float) -> np.ndarray:
    """An equally spaced time vector, followed by its own steps until it reaches the end."""
    step = time_array[1] - time_array[0]
    steps = max(int(np.ceil((end - time_array[-1]) / step)), 0)
    return np.concatenate((time_array, time_array[-1] + step * np.arange(1, steps + 1)))
