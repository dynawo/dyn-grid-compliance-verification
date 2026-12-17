#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# (c) 2023/24 RTE
# Developed by Grupo AIA
#     marinjl@aia.es
#     omsg@aia.es
#     demiguelm@aia.es
#

import math
from typing import Iterable

import numpy as np

from dycov.configuration.cfg import config
from dycov.logging import dycov_logging
from dycov.sigpro import sigpro
from dycov.validation import compared_curves

# Magnitudes under it count as zero, and a time check allows at least this deviation
ATOL = 1.0e-6
# Threshold below which relative tolerance becomes meaningless
TUBE_TARGET_THRESHOLD = 0.01
# Absolute tolerance used when target is small
TUBE_ABSOLUTE_TOL = 0.02
# Fraction of the simulated time span over which a steady state must hold. Expressed as a
# fraction, and not as a duration, so that the criterion does not depend on how long the
# simulation runs: a duration longer than the post-event window can never be satisfied.
# The DTR fixes no such window, so 0.1 is a calibration choice -- equivalent to 10 s of the
# standard 100 s simulation -- and is the knob to turn if it proves too strict or too lax.
SS_WINDOW_FRACTION = 0.1
# Two samples are the least that can show whether a signal holds a value
MIN_SS_WINDOW_SAMPLES = 2


def get_ss_tolerance() -> float:
    return config.get_float("GridCode", "thr_ss_tol", 0.002)


# Absolute tube for small targets avoids unrealistic relative tolerances near zero
def _show_error(reference_value: float, rtol: float, atol: float) -> bool:
    return rtol * abs(reference_value) > atol and reference_value != 0.0


def _compute_tube(target: float, percent: float, step: float = 0.0) -> tuple[float, float]:
    """Compute tolerance tube around target value.

    The response to a step gets percent of the step, whichever its sign. Otherwise, if target
    is near zero (<TUBE_TARGET_THRESHOLD), use absolute ±TUBE_ABSOLUTE_TOL, and else percent of
    the target.
    """
    if step:
        delta = abs(percent * step)
    elif abs(target) < TUBE_TARGET_THRESHOLD:
        delta = TUBE_ABSOLUTE_TOL
    else:
        delta = abs(percent * target)
    return target - delta, target + delta


def check_time(
    calculated_time: float, reference_time: float, rtol: float, atol: float = ATOL
) -> tuple[float, bool]:
    """Check if the calculated time is within the tolerances of the reference time.

    Parameters
    ----------
    calculated_time: float
        Calculated time
    reference_time: float
        Reference time
    rtol: float
        Relative tolerance
    atol: float
        Absolute tolerance

    Returns
    -------
    float
        Relative error between the calculated and reference time
    bool
        True if the calculated time is within the tolerances of the reference time, False otherwise

    """
    # The report shows the error relative to the reference wherever the verdict judges it so
    deviation = abs(calculated_time - reference_time)
    allowed = max(rtol * abs(reference_time), atol)
    time_check = deviation <= allowed or math.isclose(deviation, allowed)
    if _show_error(reference_time, rtol, atol):
        return 100 * (abs(calculated_time - reference_time) / reference_time), time_check
    else:
        return "-", time_check


def is_invalid_test(
    time: list, voltage: list, active: list, reactive: list, t_event: float
) -> bool:
    """Check if the results of a step-response test are completely flat (no response).
    This is used for checking for a common error, i.e., the event not producing any effect.

    Parameters
    ----------
    time: list
        List of time instants that make up the curve
    voltage: list
        PDR Voltage curve
    active: list
        PDR Active Power curve
    reactive: list
        PDR Reactive Power curve
    t_event: float
        Time at which the event takes place

    Returns
    -------
    bool
        True if all three curves (V, P, Q) are completely flat after the event
    """
    thr_ss_tol = config.get_float("GridCode", "thr_ss_tol", 0.002)

    # Calculate the point of the curves at which the event takes place
    # (-1 to make sure it's *before* the event, in case the closest point is right after)
    # TODO: we should assert(t_event >= time[0]), but not here -- do it at init time
    idx_t_event = np.argmin(abs(np.array(time) - t_event)) - 1
    dycov_logging.get_logger("Common Validation").debug(
        f"Start values: V: {voltage[0]}, P: {active[0]}, Q: {reactive[0]}"
    )

    v_init = voltage[idx_t_event]
    p_init = active[idx_t_event]
    q_init = reactive[idx_t_event]
    dycov_logging.get_logger("Common Validation").debug(
        f"Steady-state values: V: {v_init}, P: {p_init}, Q: {q_init}"
    )

    v_max_diff = max(abs(np.array(voltage[idx_t_event:]) - v_init))
    p_max_diff = max(abs(np.array(active[idx_t_event:]) - p_init))
    q_max_diff = max(abs(np.array(reactive[idx_t_event:]) - q_init))
    dycov_logging.get_logger("Common Validation").debug(
        f"Max diff: V: {v_max_diff}, P: {p_max_diff}, Q: {q_max_diff}"
    )

    rtol = thr_ss_tol  # i.e., 0.2% relative error
    atol = 0.1 * rtol  # i.e., when magnitudes are near 0.01, switch to abs error
    v_flat = math.isclose(v_max_diff, 0.0, rel_tol=rtol, abs_tol=atol)
    p_flat = math.isclose(p_max_diff, 0.0, rel_tol=rtol, abs_tol=atol)
    q_flat = math.isclose(q_max_diff, 0.0, rel_tol=rtol, abs_tol=atol)
    dycov_logging.get_logger("Common Validation").debug(
        f"Flat Curves: V: {v_flat}, P: {p_flat}, Q: {q_flat}"
    )

    return v_flat and p_flat and q_flat


def _steady_state_window_start(time: list) -> int | None:
    """Get the index at which the trailing steady-state window starts.

    Parameters
    ----------
    time: list
        List of time instants that make up the curve

    Returns
    -------
    int | None
        Index at which the window starts, or None if the curve is too short to hold one
    """
    if len(time) < MIN_SS_WINDOW_SAMPLES:
        return None

    window_span = SS_WINDOW_FRACTION * (time[-1] - time[0])
    window_start = int(np.searchsorted(np.asarray(time), time[-1] - window_span))
    return min(window_start, len(time) - MIN_SS_WINDOW_SAMPLES)


def is_stable(time: list, curve: list, thr_ss_tol: float = 0.002) -> tuple[bool, int]:
    """
    Detects whether the signal reaches a steady-state and returns the
    first index from which it remains within tolerance until the end.

    Stability is defined as:
    The signal enters the tolerance band and never leaves it afterwards.

    The band is centred on the mean value over the last SS_WINDOW_FRACTION of the simulated
    time span, and the whole of that window must lie inside it. A signal that is still moving
    when the simulation ends -- an oscillation, a drift, a late excursion -- therefore has no
    steady state, whereas a settled signal keeps one however long the simulation runs.

    Curves are in per unit, so the band never narrows below thr_ss_tol of the nominal 1 pu
    magnitude: a signal settling near zero has no meaningful relative tolerance.

    Parameters
    ----------
    time: list
        List of time instants that make up the curve
    curve: list
        List of values that make up the curve
    thr_ss_tol: float
        Tolerance defining the steady-state band around the settled value.

    Returns
    -------
    bool
        True if steady-state is reached, False otherwise
    int
        Index where steady-state begins, or -1 if not reached
    """
    if len(time) != len(curve):
        raise ValueError("the curve values and its time series have different length")

    window_start = _steady_state_window_start(time)
    if window_start is None:
        return False, -1

    settled_value = float(np.mean(curve[window_start:]))

    def in_band(value: float) -> bool:
        return math.isclose(value, settled_value, rel_tol=thr_ss_tol, abs_tol=thr_ss_tol)

    if not all(in_band(value) for value in curve[window_start:]):
        return False, -1

    first_steady = window_start
    while first_steady > 0 and in_band(curve[first_steady - 1]):
        first_steady -= 1

    return True, first_steady


def theta_pi(time: list, curve: list) -> bool:
    """Check whether the angle remains within the ±pi bounds.

    This check ensures that the angle does not exceed ±π during the simulation.

    Parameters
    ----------
    time: list
        List of time instants that make up the curve
    curve: list
        List of values that make up the curve

    Returns
    -------
    bool
        True if the stabilization is reached, False otherwise
    """
    if len(time) != len(curve):
        raise ValueError("curve values and time values have different length")

    # Get the first position of pi
    pi_value = True
    for i in range(len(curve)):
        pos = len(curve) - (i + 1)
        if curve[pos] < -3.141592 or curve[pos] > 3.141592:
            pi_value = False
            break

    return pi_value


def get_static_diff(primary_voltages: list, voltage_setpoint: list) -> float:
    """Gets the static difference between the controlled quantity injected into the primary voltage
    regulator and the voltage adjustment setpoint.

    Parameters
    ----------
    primary_voltages: list
        the controlled quantity injected into the primary voltage regulator
    voltage_setpoint: list
        the voltage adjustment setpoint

    Returns
    -------
    float
        percentage value
    """

    end_val = primary_voltages[-1]
    cons_val = voltage_setpoint[-1]
    if abs(cons_val) < ATOL:
        return math.fabs(end_val - cons_val)
    else:
        return math.fabs((end_val - cons_val) / cons_val)


def step_band(percent: float, curve: list) -> tuple[float, float]:
    """The band a curve settles in after a step: a percentage of the change it made, around its
    final value, or that percentage in pu when it barely changed.

    Parameters
    ----------
    percent: float
        Percentage of the change
    curve: list
        List of values that make up the curve

    Returns
    -------
    tuple[float, float]
        The lower and the upper limit of the band
    """
    change = curve[-1] - curve[0]
    delta = abs(percent) if abs(change) < ATOL else abs(percent * change)
    return curve[-1] - delta, curve[-1] + delta


def final_value_band(percent: float, curve: list) -> tuple[float, float]:
    """The band a curve settles in around its final value: a percentage of that value, or an
    absolute tolerance when it is close to zero.

    Parameters
    ----------
    percent: float
        Percentage of the final value
    curve: list
        List of values that make up the curve

    Returns
    -------
    tuple[float, float]
        The lower and the upper limit of the band
    """
    return _compute_tube(curve[-1], percent)


def floor_band(percent: float, curve: list) -> tuple[float | None, float | None]:
    """The side of the final value band that faces zero, the only one a floor bounds.

    Parameters
    ----------
    percent: float
        Percentage of the final value
    curve: list
        List of values that make up the curve

    Returns
    -------
    tuple[float | None, float | None]
        The lower and the upper limit of the band, None on the side it does not bound
    """
    lower, upper = final_value_band(percent, curve)
    return (lower, None) if curve[-1] >= 0 else (None, upper)


def get_txu_relative(percent: float, time: list, curve: list, sim_t_event_end: float) -> float:
    """Gets the time when the curve reaches a value equivalent to a percentage of the
    difference between the end and the initial value.

    Parameters
    ----------
    percent: float
        Percentage of the target value
    time: list
        List of time instants that make up the curve
    curve: list
        List of values that make up the curve
    sim_t_event_end: float
        Instant of time when the event is triggered

    Returns
    -------
    float
        Time when the percent is reached after the event
    """
    if len(time) != len(curve):
        raise ValueError("curve values and time values have different length")

    mean_val_min, mean_val_max = step_band(percent, curve)

    for i in range(len(curve)):
        pos = len(curve) - (i + 1)
        if curve[pos] < mean_val_min or curve[pos] > mean_val_max:
            break

    if time[pos] < sim_t_event_end:
        ret_val = 0
    else:
        ret_val = time[pos] - sim_t_event_end
    return ret_val


def get_txp(percent: float, time: list, curve: list, sim_t_event_end: float) -> float:
    """Gets the time when the curve reaches a value equivalent to a percentage of its target value.

    Parameters
    ----------
    percent: float
        Percentage of the target value
    time: list
        List of time instants that make up the curve
    curve: list
        List of values that make up the curve
    sim_t_event_end: float
        Instant of time when the event is triggered

    Returns
    -------
    float
        Time when the percent is reached after the event
    """
    if len(time) != len(curve):
        raise ValueError("curve values and time values have different length")

    mean_val_min, mean_val_max = final_value_band(percent, curve)

    for i in range(len(curve)):
        pos = len(curve) - (i + 1)
        if curve[pos] < mean_val_min or curve[pos] > mean_val_max:
            break

    if time[pos] < sim_t_event_end:
        ret_val = 0
    else:
        ret_val = time[pos] - sim_t_event_end
    return ret_val


def get_txpfloor(percent: float, time: list, curve: list, sim_t_event_end: float) -> float:
    """Gets the time when the curve reaches a value equivalent to a percentage of its target value,
    only applies to the side of zero: below the target when it is positive, above it when it is
    negative.

    Parameters
    ----------
    percent: float
        Percentage of the target value
    time: list
        List of time instants that make up the curve
    curve: list
        List of values that make up the curve
    sim_t_event_end: float
        Instant of time when the event is triggered

    Returns
    -------
    float
        Time when the percent is reached after the event
    """
    # Get curves file and steady time
    if len(time) != len(curve):
        raise ValueError("curve values and time values have different length")

    lower, upper = floor_band(percent, curve)
    for i in range(len(curve)):
        pos = len(curve) - (i + 1)
        if (lower is not None and curve[pos] < lower) or (
            upper is not None and curve[pos] > upper
        ):
            break

    if time[pos] < sim_t_event_end:
        ret_val = 0
    else:
        ret_val = time[pos] - sim_t_event_end
    return ret_val


def get_txu(
    threshold: float,
    time: list,
    curve: list,
    sim_t_event_end: float,
    sim_t_event_clear: float | None = None,
) -> float:
    """Gets the time the curve takes, from the event, to get back to the threshold after the
    event took it below; 0 when the event leaves it above, whatever undershoot follows.

    Parameters
    ----------
    threshold: float
        Threshold that the curve must get back to
    time: list
        List of time instants that make up the curve
    curve: list
        List of values that make up the curve
    sim_t_event_end: float
        Instant of time when the event is triggered
    sim_t_event_clear: float | None
        Instant of time when the event ends, the instant it is triggered by default

    Returns
    -------
    float
        Time, from the event, when the curve is back to the threshold
    """
    if len(time) != len(curve):
        raise ValueError("curve values and time values have different length")

    pos_t_event = _position_at(time, sim_t_event_end)
    clear = sim_t_event_end if sim_t_event_clear is None else sim_t_event_clear
    pos_t_clear = max(pos_t_event, _position_at(time, clear))

    # Dynawo writes the discontinuity of the event a few microseconds before its instant, so the
    # sample before the event may already hold the curve under the threshold; on a regular grid
    # that sample is still the one before the event, above it
    first = max(pos_t_event - 1, 0)
    below = next(
        (pos for pos in range(first, pos_t_clear + 1) if abs(curve[pos]) < threshold), None
    )
    if below is None:
        return 0

    recovered = next(
        (pos for pos in range(below, len(curve)) if abs(curve[pos]) >= threshold), len(curve) - 1
    )
    return max(time[recovered] - sim_t_event_end, 0)


def check_generator_imax(
    imax: float,
    time: list,
    current_at_converter: list,
    active_current_at_converter: list,
) -> tuple[float, bool]:
    """Check that the reactive current keeps its priority at the current limit, as the DTR
    states it: the active current fits in what the reactive current leaves under Imax,
    IA² <= IMAX² - IQ².

    Parameters
    ----------
    imax : float
        IMax value of the generator
    time : list
        Time vector
    current_at_converter : list
        Total current magnitude |I|
    active_current_at_converter : list
        Active current IA

    Returns
    -------
    float
        First time the active current exceeds that room. -1 if it never does.
    bool
        True if the condition is respected, False otherwise
    """
    if not (len(time) == len(current_at_converter) == len(active_current_at_converter)):
        raise ValueError("All input lists must have the same length")

    TOL = 1e-3

    current = np.asarray(current_at_converter, dtype=float)
    active = np.abs(np.asarray(active_current_at_converter, dtype=float))
    reactive_squared = np.maximum(current**2 - active**2, 0.0)
    room = np.sqrt(np.maximum(imax**2 - reactive_squared, 0.0))
    invalid = ~(np.isfinite(current) & np.isfinite(active))
    exceeded = np.nonzero(invalid | (active > room + TOL))[0]
    if len(exceeded) == 0:
        return -1, True
    return time[exceeded[0]], False


def get_AVR_x(
    time: list, curve: list, target_values: list, sim_t_event_end: float
) -> tuple[bool, float]:
    """Gets the time required, from the trigger of the event, for the values of the curve to be
    within 5% of the values of a target curve.

    Parameters
    ----------
    time: list
        List of time instants that make up the curve
    curve: list
        List of values that make up the curve
    target_values: list
        List of target values that make up the curve
    sim_t_event_end: float
        Instant of time when the event is triggered

    Returns
    -------
    bool
        True if the curve is within 5% of the target value, False otherwise
    int
        Time in which the curve values are not within 5% of the values of a target curve
    """
    pos_t_event = _position_at(time, sim_t_event_end)

    # Cut list values
    curve = curve[pos_t_event:]
    target_values = target_values[pos_t_event:]
    time = time[pos_t_event:]

    pass_AVR_check = True
    error_time = -1
    for i in range(len(curve)):
        if abs(target_values[i]) < ATOL:
            error = abs(curve[i] - target_values[i])
        else:
            error = abs(curve[i] - target_values[i]) / target_values[i]
        if 0.05 < error:
            pass_AVR_check = False
            error_time = time[i] - sim_t_event_end
            break

    return pass_AVR_check, error_time


def check_frequency(threshold: float, frequency: list, time: list) -> tuple[bool, float]:
    """Gets the time when the frequency is within the given threshold.

    Parameters
    ----------
    threshold: float
        Threshold that the curve must reach
    frequency: list
        Frequency curve
    time: list
        List of time instants that make up the curve

    Returns
    -------
    bool
        True if the frequency is within the given threshold, False otherwise
    float
        time when the frequency is not within the given threshold
    """
    error_time = -1
    pass_test = True
    for i in range(len(frequency)):
        if frequency[i] > (1.0 + threshold) or frequency[i] < (1.0 - threshold):
            pass_test = False
            error_time = time[i]
            break

    return pass_test, error_time


def mean_error(signal: list, reference: list, step_magnitude: float) -> float:
    """Gets the mean error between two signals.

    Parameters
    ----------
    signal: list
        Input signal
    reference: list
        Reference signal
    step_magnitude: float
        Magnitude of the variation

    Returns
    -------
    float
        The mean error
    """
    if len(signal) != len(reference):
        raise ValueError("signal and reference values have different length")

    # Only the array is needed for error calculations, it is not required to modify values so
    # it is not necessary to make a copy of the list.
    return (np.asarray(signal) - np.asarray(reference)).mean() / step_magnitude


def mean_absolute_error(signal: list, reference: list, step_magnitude: float) -> float:
    """Gets the mean absolute error between two signals.

    Parameters
    ----------
    signal: list
        Input signal
    reference: list
        Reference signal
    step_magnitude: float
        Magnitude of the variation

    Returns
    -------
    float
        The mean absolute error
    """
    if len(signal) != len(reference):
        raise ValueError("signal and reference values have different length")

    # Only the array is needed for error calculations, it is not required to modify values so
    # it is not necessary to make a copy of the list.
    return abs(np.asarray(signal) - np.asarray(reference)).mean() / step_magnitude


def maximum_error(signal: list, reference: list, step_magnitude: float) -> float:
    """Gets the maximum error between two signals.

    Parameters
    ----------
    signal: list
        Input signal
    reference: list
        Reference signal
    step_magnitude: float
        Magnitude of the variation

    Returns
    -------
    float
        The maximum error
    """
    if len(signal) != len(reference):
        raise ValueError("signal and reference values have different length")

    total_values = len(signal)
    if total_values == 0:
        return 0

    return max(abs(signal - reference)) / step_magnitude


def maximum_error_position(
    time: list, signal: list, reference: list, name: str
) -> tuple[float, float, float] | None:
    """Gets the position of the maximum error between two signals.

    Parameters
    ----------
    time: list
        Time values corresponding to the signals
    signal: list
        Input signal
    reference: list
        Reference signal
    name: str
        Signal name

    Returns
    -------
    tuple[float, float, float] | None
        Time, signal value and reference value at the maximum error, or None when there is
        nothing to compare against, i.e. the position is not computable.
    """
    if len(signal) != len(reference):
        raise ValueError(
            "signal and reference values have different length: "
            f"{len(signal)} != {len(reference)}."
        )

    if len(reference) == 0 or np.isnan(reference).all():
        dycov_logging.warn_once("Common Validation", f"No reference values in {name}")
        return None

    errors = abs(signal - reference)
    pos = errors.idxmax()
    return time.iloc[pos], signal.iloc[pos], reference.iloc[pos]


def _position_at(time: list, instant: float) -> int:
    """The position of the first sample at or after an instant, as the filter windows place it,
    the last one when none is."""
    return min(sigpro.first_position_at(time, instant), len(time) - 1)


def value_before(time: list, curve: list, instant: float) -> float:
    """The value of a curve at its last sample before an instant, as the filter windows place
    it, its first value when none is."""
    return curve[max(sigpro.first_position_at(time, instant) - 1, 0)]


def get_response_time(
    percent: float, time: list, curve: list, sim_t_event_start: float, step: float = 0.0
) -> float:
    """Gets the time when the curve reaches a value equivalent to a percentage of its target value
    for the first time.

    Parameters
    ----------
    percent: float
        Percentage of the target value, or of the step when there is one
    time: list
        List of time instants that make up the curve
    curve: list
        List of values that make up the curve
    sim_t_event_start: float
        Instant of time when the event is triggered
    step: float
        Magnitude of the setpoint step the curve responds to, 0 when there is none

    Returns
    -------
    float
        Time when the percent is reached after the event
    """
    if len(time) != len(curve):
        raise ValueError("curve values and time values have different length")

    pos_t_event = _position_at(time, sim_t_event_start)

    # Cut list values
    time = time[pos_t_event:]
    curve = curve[pos_t_event:]

    # Get the tube
    mean_val = curve[-1]
    mean_val_min, mean_val_max = _compute_tube(mean_val, percent, step)

    for pos in range(len(curve)):
        if mean_val_min < curve[pos] < mean_val_max:
            pos -= 1
            break

    if pos < 0:
        pos = 0

    if time[pos] < sim_t_event_start:
        ret_val = 0
    else:
        ret_val = time[pos] - sim_t_event_start
    return ret_val


def get_settling_time(
    percent: float, time: list, curve: list, sim_t_event_start: float, step: float = 0.0
) -> tuple[float, int, float, float, float]:
    """Gets the time when the curve reaches a value equivalent to a percentage of its target value.

    Parameters
    ----------
    percent: float
        Percentage of the target value, or of the step when there is one
    time: list
        List of time instants that make up the curve
    curve: list
        List of values that make up the curve
    sim_t_event_start: float
        Instant of time when the event is triggered
    step: float
        Magnitude of the setpoint step the curve responds to, 0 when there is none

    Returns
    -------
    float
        Time when the percent is reached after the event
    int
        Position in the curve
    float
        Min value in the tolerance tube
    float
        Max value in the tolerance tube
    float
        First value in the tolerance tube
    """
    if len(time) != len(curve):
        raise ValueError("curve values and time values have different length")

    # Get the tube
    mean_val = curve[-1]
    mean_val_min, mean_val_max = _compute_tube(mean_val, percent, step)

    for i in range(len(curve)):
        pos = len(curve) - (i + 1)
        if curve[pos] < mean_val_min or curve[pos] > mean_val_max:
            break

    if time[pos] < sim_t_event_start:
        ret_val = 0
    else:
        ret_val = time[pos] - sim_t_event_start

    return ret_val, pos, mean_val_min, mean_val_max, curve[pos]


def _peak_change(response: list, pre_event: float) -> float:
    """The change from the value before the event to the point of the response farthest from
    it, with its sign."""
    changes = np.asarray(response, dtype=float) - pre_event
    return float(changes[np.argmax(np.abs(changes))])


def get_reached_time(
    percentage: float,
    time: list,
    curve: list,
    sim_t_event_start: float,
    transient: bool = False,
) -> tuple[float, float]:
    """Gets the time when the curve reaches a given threshold.

    Parameters
    ----------
    percentage: float
        Percentage of the change of the curve that it must reach: from its value before the
        event to its final value or, for a transient it returns from, to its peak
    time: list
        List of time instants that make up the curve
    curve: list
        List of values that make up the curve
    sim_t_event_start: float
        Instant of time when the event is triggered
    transient: bool
        True for a transient the curve returns from: its final value gives it no change

    Returns
    -------
    float
        Time when the percent is reached after the event
    float
        Target value
    """
    if len(time) != len(curve):
        raise ValueError("curve values and time values have different length")

    pos_t_event = _position_at(time, sim_t_event_start)

    stable_value = curve[max(pos_t_event - 1, 0)]

    if transient:
        difference_val = _peak_change(curve[pos_t_event:], stable_value)
    else:
        difference_val = curve[-1] - stable_value
    if difference_val == 0:
        return 0.0, stable_value
    objective_value = stable_value + percentage * difference_val

    # Cut list values
    time = time[pos_t_event:]
    curve = curve[pos_t_event:]

    pos = 0
    if difference_val > 0:
        while pos < len(curve) and curve[pos] < objective_value:
            pos += 1
    else:
        while pos < len(curve) and curve[pos] > objective_value:
            pos += 1

    if pos == len(curve):
        pos = len(curve) - 1

    if time[pos] < sim_t_event_start:
        ret_val = 0
    else:
        ret_val = time[pos] - sim_t_event_start
    return ret_val, objective_value


def get_rise_time(
    time: list, curve: list, sim_t_event_start: float, transient: bool = False
) -> tuple[float, float]:
    """Gets the time the curve takes from 10 % to 90 % of its variation after the event.

    Parameters
    ----------
    time: list
        List of time instants that make up the curve
    curve: list
        List of values that make up the curve
    sim_t_event_start: float
        Instant of time when the event is triggered
    transient: bool
        True for a transient the curve returns from, whose variation is its peak

    Returns
    -------
    float
        Time between the 10 % and the 90 % crossings
    float
        Target value of the 90 % crossing
    """
    reaction_time, _ = get_reached_time(0.1, time, curve, sim_t_event_start, transient)
    reached_time, target = get_reached_time(0.9, time, curve, sim_t_event_start, transient)
    return reached_time - reaction_time, target


def get_overshoot(
    time: list, curve: list, sim_t_event_start: float, transient: bool = False
) -> float:
    """Gets how far the curve goes beyond its final value, in the direction of the step, after
    the event: the undershoot of a downward step is its overshoot.

    Parameters
    ----------
    time: list
        List of time instants that make up the curve
    curve: list
        List of values that make up the curve
    sim_t_event_start: float
        Instant of time when the event is triggered
    transient: bool
        True for a transient the curve returns from, whose overshoot is taken in the direction
        of its peak: it has no step to give one

    Returns
    -------
    float
        Overshoot of the curve compared to its final value, never negative
    """
    if len(time) != len(curve):
        raise ValueError("curve values and time values have different length")

    pos_t_event = _position_at(time, sim_t_event_start)
    response = np.asarray(curve[pos_t_event:], dtype=float)
    final_value = response[-1]
    pre_event = curve[max(pos_t_event - 1, 0)]
    change = _peak_change(response, pre_event) if transient else final_value - pre_event
    direction = -1.0 if change < 0 else 1.0
    return float(max(direction * (response - final_value)))


def get_response_step(
    time: list, curve: list, sim_t_event_start: float, transient: bool = False
) -> float:
    """Gets the magnitude of the response of a curve to an event that steps no setpoint: its
    change from before the event to its end or, for a transient it returns from, its peak.

    Parameters
    ----------
    time: list
        List of time instants that make up the curve
    curve: list
        List of values that make up the curve
    sim_t_event_start: float
        Instant of time when the event is triggered
    transient: bool
        True for a transient the curve returns from

    Returns
    -------
    float
        The magnitude of the response, never negative
    """
    if len(time) != len(curve):
        raise ValueError("curve values and time values have different length")

    pos_t_event = _position_at(time, sim_t_event_start)
    response = np.asarray(curve[pos_t_event:], dtype=float)
    pre_event = curve[max(pos_t_event - 1, 0)]
    if transient:
        return abs(_peak_change(response, pre_event))
    return float(abs(response[-1] - pre_event))


def get_overshoot_tolerance(curve: list, setpoint_variation: float) -> float:
    """Gets the half-width of the tolerance band around the final value of the curve, the band
    the settling time is measured against: an excursion that never leaves it is no overshoot.

    Parameters
    ----------
    curve: list
        List of values that make up the curve
    setpoint_variation: float
        Magnitude of the setpoint step

    Returns
    -------
    float
        Half-width of the tolerance band
    """
    band_min, band_max = _compute_tube(curve[-1], get_ss_tolerance(), setpoint_variation)
    return (band_max - band_min) / 2


def get_value_error(
    time: list,
    curve: list,
    sim_t_event_start: float,
    event_duration: float,
    freq0: float,
    freq_peak: float,
) -> float:
    """Gets the difference between the curve and the ideal ramp values

    Parameters
    ----------
    time: list
        List of time instants that make up the curve
    curve: list
        List of values that make up the curve
    sim_t_event_start: float
        Instant of time when the event is triggered
    event_duration: float
        Duration of the event
    freq0: float
        Initial frequency in pu
    freq_peak: float
        Frequency peak in pu

    Returns
    -------
    float
        Ramp error of the curve compared to the ideal ramp
    """
    # Get start and ending indexes of the ramp
    ind = _position_at(time, sim_t_event_start - event_duration)
    ind_fin = _position_at(time, sim_t_event_start)

    # Cut list values
    curve = curve[ind:ind_fin]

    # Frequency ramp from +500 mHz to 2 Hz/s on the AC source
    ideal_ramp = np.linspace(freq0, freq0 + freq_peak, len(curve), False)
    ramp_error = max(abs(curve - ideal_ramp))
    return ramp_error


def get_time_lag(
    time: list,
    curve: list,
    sim_t_event_start: float,
    event_duration: float,
) -> float:
    """Gets the difference between the calculated time of the curve and the ideal time values

    Parameters
    ----------
    time: list
        List of time instants that make up the curve
    curve: list
        List of values that make up the curve
    sim_t_event_start: float
        Instant of time when the event is triggered
    event_duration: float
        Duration of the event

    Returns
    -------
    float
        Ramp time error of the curve
    """
    if len(time) != len(curve):
        raise ValueError("curve values and time values have different length")

    # Get start and ending indexes of the ramp
    ind = _position_at(time, sim_t_event_start - event_duration)
    ind_fin = _position_at(time, sim_t_event_start)

    # Cut list values
    time = time[ind:ind_fin]

    ideal_time = np.linspace(
        sim_t_event_start - event_duration, sim_t_event_start, len(time), False
    )
    # The curves now are not in per unit => the error is big
    ramp_time_lag = max(abs(time - ideal_time))
    return ramp_time_lag


def get_measurement_name(
    modified_setpoint: str,
    zone: int = 3,
    columns: Iterable[str] = (),
) -> str:
    """The curve a setpoint step is tracked on, in the frame the zone compares.

    Electrical performance measures at the PDR, which is the frame of Zone 3, so that is the
    default; Zone 1 tracks the magnitudes at the converter instead.
    """
    return compared_curves.for_setpoint(zone, modified_setpoint, columns)
