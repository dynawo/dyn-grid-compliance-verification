#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# (c) 2025 RTE
# Developed by Grupo AIA
#     marinjl@aia.es
#     omsg@aia.es
#     demiguelm@aia.es
#
"""Unit tests for the curve measurement helpers shared by every validator."""

import numpy as np
import pandas as pd
import pytest

from dycov.validation import common

COMMON_MODULE = "dycov.validation.common"

THRESHOLDS = {"thr_ss_tol": 0.002}


class DummyConfig:
    """Configuration stand-in serving THRESHOLDS, falling back to the requested default."""

    def __init__(self, **overrides):
        self._values = dict(THRESHOLDS, **overrides)

    def get_float(self, section: str, key: str, default: float) -> float:
        return self._values.get(key, default)


@pytest.fixture(autouse=True)
def dummy_config(monkeypatch):
    """Serve a deterministic steady-state tolerance regardless of the user configuration."""
    monkeypatch.setattr(f"{COMMON_MODULE}.config", DummyConfig())


# ---------------------------------------------------------------------------
# Steady-state tolerance
# ---------------------------------------------------------------------------


def test_get_ss_tolerance_returns_the_configured_tolerance():
    assert common.get_ss_tolerance() == pytest.approx(0.002)


# ---------------------------------------------------------------------------
# Time comparison
# ---------------------------------------------------------------------------


def test_check_time_within_the_tolerances_reports_the_relative_error():
    error, time_check = common.check_time(10.01, 10.0, 0.1, 0.05)

    assert time_check is True
    assert error == pytest.approx(0.1)


def test_check_time_outside_the_tolerances_fails():
    error, time_check = common.check_time(12.0, 10.0, 0.1)

    assert time_check is False
    assert error == pytest.approx(20.0)


def test_check_time_against_a_null_reference_reports_no_error():
    error, time_check = common.check_time(0.0, 0.0, 0.1)

    # A null reference makes the relative error meaningless.
    assert time_check is True
    assert error == "-"


@pytest.mark.parametrize("calculated", [1.111, 0.889], ids=["slower", "faster"])
def test_check_time_fails_the_same_deviation_on_either_side_of_the_reference(calculated):
    error, time_check = common.check_time(calculated, 1.0, 0.10)

    assert error == pytest.approx(11.1)
    assert time_check is False


@pytest.mark.parametrize("calculated", [1.0999, 0.9001, 1.1, 0.9])
def test_check_time_passes_up_to_the_threshold_on_either_side(calculated):
    error, time_check = common.check_time(calculated, 1.0, 0.10)

    assert error <= 10.0 + 1e-9
    assert time_check is True


@pytest.mark.parametrize("calculated", [1.176, 0.824])
def test_check_time_of_the_overshoot_fails_past_its_threshold_on_either_side(calculated):
    error, time_check = common.check_time(calculated, 1.0, 0.15, 1e-6)

    assert error == pytest.approx(17.6)
    assert time_check is False


def test_check_time_verdict_follows_the_error_it_reports():
    for calculated in (0.5, 0.85, 0.899, 0.95, 1.0, 1.05, 1.101, 1.111, 1.2, 2.0):
        error, time_check = common.check_time(calculated, 1.0, 0.10)

        assert time_check is (error <= 10.0 + 1e-9), calculated


def test_check_time_keeps_the_absolute_tolerance_as_its_floor():
    """Below the absolute tolerance the relative error means nothing: it is not reported, and
    the deviation is held to that tolerance instead."""
    within = common.check_time(0.0119, 0.01, 0.10, 0.002)
    beyond = common.check_time(0.0125, 0.01, 0.10, 0.002)

    assert within == ("-", True)
    assert beyond == ("-", False)


@pytest.mark.parametrize("calculated", [0.0201, 0.0161], ids=["above", "below"])
def test_check_time_held_to_its_floor_reports_no_relative_error_on_either_side(calculated):
    """A deviation of 11 % passes an overshoot of 0.0181 because its floor allows 0.002: the
    report must not show the 11 % next to the pass, nor treat the two sides apart."""
    assert common.check_time(calculated, 0.0181, 0.10, 0.002) == ("-", True)


def test_check_time_reports_a_relative_error_only_where_it_decides_the_verdict():
    for reference in (0.005, 0.0181, 0.02, 0.05, 1.0):
        for factor in (0.5, 0.85, 0.89, 0.95, 1.05, 1.11, 1.2, 1.5):
            error, time_check = common.check_time(reference * factor, reference, 0.10, 0.002)

            if error != "-":
                assert time_check is (error <= 10.0 + 1e-9), (reference, factor)


# ---------------------------------------------------------------------------
# Flat response detection
# ---------------------------------------------------------------------------


def test_is_invalid_test_with_flat_curves():
    time = [0, 1, 2, 3, 4, 5]

    result = common.is_invalid_test(time, [1] * 6, [2] * 6, [3] * 6, t_event=2)

    assert result is True


def test_is_invalid_test_with_a_responding_curve():
    time = [0, 1, 2, 3, 4, 5]
    active = [2, 2, 2, 2.5, 2.5, 2.5]

    result = common.is_invalid_test(time, [1] * 6, active, [3] * 6, t_event=2)

    assert result is False


# ---------------------------------------------------------------------------
# Stabilization
# ---------------------------------------------------------------------------


def test_is_stable_returns_the_first_index_of_the_steady_state():
    time = [0, 1, 2, 3, 4, 5, 6, 7, 8]
    curve = [1, 2, 3, 4, 5, 5, 5, 5, 5]

    stable, index = common.is_stable(time, curve, thr_ss_tol=0.002)

    assert stable is True
    assert index == 4


def test_is_stable_of_a_flat_curve_starts_at_the_first_sample():
    time = [0, 1, 2, 3, 4, 5, 6, 7, 8]
    curve = [1.0] * 9

    stable, index = common.is_stable(time, curve, thr_ss_tol=0.002)

    assert stable is True
    assert index == 0


def test_is_stable_tolerates_a_ripple_inside_the_band():
    time = [0, 1, 2, 3, 4, 5, 6, 7, 8]
    curve = [1.0, 1.0, 1.0, 1.0, 1.0001, 0.9999, 1.0001, 0.9999, 1.0]

    stable, index = common.is_stable(time, curve, thr_ss_tol=0.002)

    assert stable is True
    assert index == 0


def test_is_stable_of_a_curve_settling_near_zero():
    time = [0, 1, 2, 3, 4, 5, 6, 7, 8]
    curve = [0.5, 0.2, 0.0005, -0.0005, 0.0005, -0.0005, 0.0005, -0.0005, 0.0005]

    stable, index = common.is_stable(time, curve, thr_ss_tol=0.002)

    # Near zero the relative band is meaningless: the ripple is 0.05% of the nominal magnitude.
    assert stable is True
    assert index == 2


def test_is_stable_ignores_a_steady_stretch_the_curve_leaves_again():
    time = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
    curve = [1.0, 1.0, 0.5, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0]

    stable, index = common.is_stable(time, curve, thr_ss_tol=0.002)

    # The band is entered twice; only the stretch that lasts until the end counts.
    assert stable is True
    assert index == 3


def test_is_stable_of_a_curve_that_jumps_on_its_last_sample():
    time = [0, 1, 2, 3, 4]
    curve = [0.5, 0.5, 0.5, 0.53, 0.5]

    stable, index = common.is_stable(time, curve, thr_ss_tol=0.002)

    # The final sample cannot certify its own steady state.
    assert stable is False
    assert index == -1


def test_is_stable_of_a_sustained_oscillation():
    time = [0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0]
    curve = [1.45, 0.55, 1.45, 0.55, 1.45, 0.55, 1.45, 0.55, 1.45, 0.55, 1.45]

    stable, index = common.is_stable(time, curve, thr_ss_tol=0.002)

    assert stable is False
    assert index == -1


def test_is_stable_of_a_slowly_drifting_curve():
    time = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
    curve = [1.0 + 0.02 * i for i in range(11)]

    stable, index = common.is_stable(time, curve, thr_ss_tol=0.002)

    assert stable is False
    assert index == -1


@pytest.mark.parametrize("time_step", [0.2, 2.0, 20.0])
def test_is_stable_does_not_depend_on_the_simulated_time_span(time_step):
    time = [time_step * i for i in range(11)]
    curve = [0.5, 0.9, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0]

    stable, index = common.is_stable(time, curve, thr_ss_tol=0.002)

    # The same response settles at the same sample whatever the total simulated time.
    assert stable is True
    assert index == 2


def test_is_stable_with_a_diverged_curve():
    time = [0, 1, 2]
    curve = [0.0, 1.0, float("nan")]

    stable, index = common.is_stable(time, curve, thr_ss_tol=0.002)

    # A non-finite final value can never be approached.
    assert stable is False
    assert index == -1


@pytest.mark.parametrize("samples", [0, 1])
def test_is_stable_of_a_curve_too_short_to_show_a_steady_state(samples):
    time = list(range(samples))
    curve = [1.0] * samples

    stable, index = common.is_stable(time, curve, thr_ss_tol=0.002)

    assert stable is False
    assert index == -1


def test_is_stable_raises_on_length_mismatch():
    with pytest.raises(ValueError, match="different length"):
        common.is_stable([0, 1, 2], [1, 2], thr_ss_tol=1)


def test_theta_pi_within_the_bounds():
    assert common.theta_pi([0, 1, 2], [0.0, 1.5, -1.5]) is True


def test_theta_pi_outside_the_bounds():
    assert common.theta_pi([0, 1, 2], [0.0, 3.2, 1.0]) is False


def test_theta_pi_raises_on_length_mismatch():
    with pytest.raises(ValueError, match="different length"):
        common.theta_pi([0, 1, 2], [0, 1])


# ---------------------------------------------------------------------------
# Static difference
# ---------------------------------------------------------------------------


def test_get_static_diff_relative_to_the_setpoint():
    result = common.get_static_diff([1.0, 1.05, 1.10], [1.0, 1.04, 1.00])

    assert result == pytest.approx(0.10)


def test_get_static_diff_against_a_null_setpoint_is_absolute():
    result = common.get_static_diff([1.0, 0.05], [0.0, 0.0])

    assert result == pytest.approx(0.05)


# ---------------------------------------------------------------------------
# Time to reach a tolerance tube
# ---------------------------------------------------------------------------


def test_get_txu_relative_measures_the_time_after_the_event():
    time = [0, 1, 2, 3, 4]
    curve = [0.0, 0.0, 0.5, 1.0, 1.0]

    result = common.get_txu_relative(0.1, time, curve, sim_t_event_end=1)

    # The last sample outside the [0.9, 1.1] tube is at t = 2 s.
    assert result == pytest.approx(1.0)


def test_get_txu_relative_of_a_flat_curve_uses_an_absolute_tube():
    time = [0, 1, 2, 3, 4]
    curve = [1.0, 1.0, 1.0, 1.0, 1.0]

    result = common.get_txu_relative(0.1, time, curve, sim_t_event_end=1)

    # The curve never leaves the tube, so the search reaches the first sample.
    assert result == 0


def test_get_txu_relative_raises_on_length_mismatch():
    with pytest.raises(ValueError, match="different length"):
        common.get_txu_relative(0.1, [0, 1, 2], [1, 2], sim_t_event_end=1)


def test_get_txp_measures_the_time_after_the_event():
    time = [0, 1, 2, 3]
    curve = [0.0, 0.0, 1.0, 1.0]

    result = common.get_txp(0.05, time, curve, sim_t_event_end=0.5)

    # The last sample outside the [0.95, 1.05] tube is at t = 1 s.
    assert result == pytest.approx(0.5)


def test_get_txp_of_a_near_zero_target_uses_an_absolute_tube():
    time = [0, 1, 2, 3]
    curve = [0.5, 0.01, 0.005, 0.005]

    result = common.get_txp(0.05, time, curve, sim_t_event_end=1)

    # Below 0.01 the tube becomes 0.005 +- 0.02, so only the first sample is outside it.
    assert result == 0


def test_get_txp_raises_on_length_mismatch():
    with pytest.raises(ValueError, match="different length"):
        common.get_txp(0.05, [0, 1, 2], [1, 2], sim_t_event_end=1)


def test_get_txpfloor_only_considers_the_lower_bound():
    time = [0, 1, 2, 3]
    curve = [2.0, 0.5, 1.0, 1.0]

    result = common.get_txpfloor(0.1, time, curve, sim_t_event_end=0.5)

    # The overshoot at t = 0 s is ignored; only the 0.5 sample is below the 0.9 floor.
    assert result == pytest.approx(0.5)


def test_get_txpfloor_in_consumption_only_considers_the_upper_bound():
    time = [0, 1, 2, 3]
    curve = [-2.0, -0.5, -1.0, -1.0]

    result = common.get_txpfloor(0.1, time, curve, sim_t_event_end=0.5)

    # The overshoot into consumption at t = 0 s is ignored; only the -0.5 sample is above the
    # -0.9 floor.
    assert result == pytest.approx(0.5)


def test_get_txpfloor_in_consumption_ignores_an_overshoot_after_the_recovery():
    time = [0, 1, 2, 3, 4]
    curve = [-1.0, -0.2, -1.0, -1.6, -1.0]

    result = common.get_txpfloor(0.1, time, curve, sim_t_event_end=0.5)

    # The power is back at t = 2 s; going further into consumption at t = 3 s is no delay.
    assert result == pytest.approx(0.5)


def test_get_txpfloor_of_an_event_after_the_deviation_returns_zero():
    time = [0, 1, 2]
    curve = [0.5, 1.0, 1.0]

    result = common.get_txpfloor(0.1, time, curve, sim_t_event_end=1.5)

    # The only sample below the floor precedes the end of the event.
    assert result == 0


def test_get_txpfloor_raises_on_length_mismatch():
    with pytest.raises(ValueError, match="different length"):
        common.get_txpfloor(0.1, [0, 1, 2], [1, 2], sim_t_event_end=1)


def test_get_txu_measures_the_time_to_reach_the_threshold():
    time = [0, 1, 2, 3, 4, 5]
    curve = [1, 2, 3, 4, 5, 6]

    result = common.get_txu(4, time, curve, sim_t_event_end=2)

    assert result == pytest.approx(1.0)


def test_get_txu_of_an_unreached_threshold_returns_the_last_instant():
    time = [0, 1, 2, 3, 4]
    curve = [0, 0, 0, 0, 0]

    result = common.get_txu(10, time, curve, sim_t_event_end=1)

    assert result == pytest.approx(3.0)


def test_get_txu_of_a_curve_already_above_the_threshold_returns_zero():
    time = [0, 1, 2, 3]
    curve = [5, 5, 5, 5]

    result = common.get_txu(1, time, curve, sim_t_event_end=2)

    # The threshold is already exceeded before the event.
    assert result == 0


def test_get_txu_raises_on_length_mismatch():
    with pytest.raises(ValueError, match="different length"):
        common.get_txu(1, [0, 1, 2], [1, 2], sim_t_event_end=1)


def test_get_txu_of_a_dip_on_a_regular_grid_measures_its_recovery():
    """The sample before the event holds the voltage before the fault, above the threshold."""
    time = [0, 1, 2, 3, 4, 5, 6]
    curve = [1.0, 1.0, 0.2, 0.5, 0.9, 1.0, 1.0]

    result = common.get_txu(0.85, time, curve, sim_t_event_end=2)

    assert result == pytest.approx(2.0)


def test_get_txu_of_a_dip_written_before_the_event_measures_its_recovery():
    """Dynawo writes the discontinuity of the event a few microseconds before its instant."""
    time = [0, 1, 1.999999, 2, 3, 4, 5]
    curve = [1.0, 1.0, 0.2, 0.2, 0.5, 0.9, 1.0]

    result = common.get_txu(0.85, time, curve, sim_t_event_end=2)

    assert result == pytest.approx(2.0)


def test_get_txu_of_curves_starting_after_the_event():
    time = [5, 6, 7]
    curve = [0.2, 0.9, 1.0]

    result = common.get_txu(0.85, time, curve, sim_t_event_end=4)

    assert result == pytest.approx(2.0)


def test_get_txu_of_a_fault_that_leaves_the_voltage_above_is_zero_whatever_follows():
    """#682: T85U is when the voltage gets back above 0.85 pu after the fault, regardless of
    any undershoot later on; measuring from it would make the composed checks more lenient."""
    time = np.round(np.arange(29.0, 36.0, 0.001), 6)
    curve = np.where((time >= 30) & (time < 30.15), 0.9, 1.0)
    curve = np.where((time >= 33) & (time < 33.2), 0.8, curve)

    result = common.get_txu(0.85, list(time), list(curve), 30.0, sim_t_event_clear=30.15)

    assert result == 0


def test_get_txu_ends_the_fault_at_a_clearing_sampled_just_before_it():
    """#874: a sample within the integrator tolerance before the clearing is the clearing's, as
    the filter windows have it; an undershoot after it is no dip of the fault."""
    time = [0.0, 1.0, 2.0, 3.0 - 1e-9, 4.0, 5.0]
    curve = [1.0, 1.0, 1.0, 1.0, 0.5, 1.0]

    assert common.get_txu(0.85, time, curve, 1.0, sim_t_event_clear=3.0) == 0


def test_get_txu_finds_a_dip_reached_a_few_samples_into_the_fault():
    time = [0, 1, 2, 3, 4, 5, 6, 7]
    curve = [1.0, 1.0, 0.95, 0.9, 0.5, 0.6, 0.9, 1.0]

    within = common.get_txu(0.85, time, curve, 2, sim_t_event_clear=5)
    at_its_instant = common.get_txu(0.85, time, curve, 2)

    assert within == pytest.approx(4.0)
    assert at_its_instant == 0


def _recovering_voltage(time: np.ndarray) -> np.ndarray:
    """A dip to 0.05 pu from 30 s to 30.15 s, then a ramp back to 1 pu at 31 s."""
    ramp = 0.05 + (time - 30.15) * 0.95 / 0.85
    return np.where(time < 30.0, 1.0, np.where(time < 30.15, 0.05, np.minimum(ramp, 1.0)))


@pytest.mark.parametrize(
    "time",
    [
        np.round(np.arange(29.0, 32.0, 0.001), 6),
        np.round(np.arange(29.0, 32.0, 0.01), 6),
        np.sort(np.append(np.round(np.arange(29.0, 32.0, 0.01), 6), 29.99999)),
    ],
    ids=["1 ms grid", "10 ms grid", "event written before its instant"],
)
def test_get_txu_finds_the_recovery_whatever_the_sampling(time):
    curve = _recovering_voltage(time)
    if 29.99999 in time:
        curve[np.where(time == 29.99999)[0][0]] = 0.05
    recovery = 30.15 + (0.85 - 0.05) * 0.85 / 0.95

    result = common.get_txu(0.85, list(time), list(curve), sim_t_event_end=30.0)

    assert result == pytest.approx(recovery - 30.0, abs=0.0101)


# ---------------------------------------------------------------------------
# Bands of the time checks
# ---------------------------------------------------------------------------


def test_step_band_is_a_percentage_of_the_change_around_the_final_value():
    """#694: the I2 example changes its voltage by 0.00013 pu, and its band is that narrow."""
    lower, upper = common.step_band(0.05, [1.04445, 1.0444, 1.04458])

    assert (lower, upper) == (
        pytest.approx(1.04458 - 0.0000065),
        pytest.approx(1.04458 + 0.0000065),
    )


def test_step_band_of_a_curve_that_barely_changes_is_the_percentage_in_pu():
    assert common.step_band(0.10, [1.0, 1.2, 1.0]) == (pytest.approx(0.9), pytest.approx(1.1))


@pytest.mark.parametrize(
    "final, band", [(0.833, (0.7497, 0.9163)), (1.5, (1.35, 1.65)), (-0.6, (-0.66, -0.54))]
)
def test_final_value_band_is_a_percentage_of_the_final_value(final, band):
    """#694: below 1 pu too, where the figures drew a percentage of 1 pu instead."""
    assert common.final_value_band(0.1, [0.0, final]) == pytest.approx(band)


def test_final_value_band_near_zero_is_an_absolute_tolerance():
    assert common.final_value_band(0.1, [0.5, 0.001]) == pytest.approx((-0.019, 0.021))


@pytest.mark.parametrize(
    "final, band", [(0.833, (pytest.approx(0.7497), None)), (-0.6, (None, pytest.approx(-0.54)))]
)
def test_floor_band_bounds_the_side_of_zero_only(final, band):
    assert common.floor_band(0.1, [0.0, final]) == band


def _first_inside(time, curve, band):
    """The instant from which the curve stays within the band for good."""
    lower, upper = band
    for pos in range(len(curve) - 1, -1, -1):
        if (lower is not None and curve[pos] < lower) or (
            upper is not None and curve[pos] > upper
        ):
            return time[pos + 1]
    return time[0]


@pytest.mark.parametrize(
    "check, band",
    [
        (lambda t, c: common.get_txp(0.05, t, c, 0.0), lambda c: common.final_value_band(0.05, c)),
        (lambda t, c: common.get_txp(0.1, t, c, 0.0), lambda c: common.final_value_band(0.1, c)),
        (lambda t, c: common.get_txpfloor(0.1, t, c, 0.0), lambda c: common.floor_band(0.1, c)),
        (
            lambda t, c: common.get_txu_relative(0.05, t, c, 0.0),
            lambda c: common.step_band(0.05, c),
        ),
    ],
    ids=["time_5P", "time_10P", "time_10Pfloor", "time_5U"],
)
@pytest.mark.parametrize("sign", [1, -1], ids=["injection", "consumption"])
def test_each_time_check_measures_the_instant_its_curve_enters_its_band(check, band, sign):
    time = [0.1 * step for step in range(30)]
    curve = [sign * value for value in [0.3] * 5 + [0.9 - 0.6 * 0.8**step for step in range(25)]]

    assert check(time, curve) == pytest.approx(_first_inside(time, curve, band(curve)) - 0.1)


# ---------------------------------------------------------------------------
# Generator current limit
# ---------------------------------------------------------------------------


def test_check_generator_imax_accepts_a_current_within_the_limit():
    time = [0, 1, 2, 3]

    first_time, respected = common.check_generator_imax(5, time, [1, 3, 5, 5], [1, 1, 3, 4])

    assert respected is True
    assert first_time == -1


def test_check_generator_imax_accepts_more_active_current_as_the_reactive_current_falls():
    time = [0, 1, 2]

    first_time, respected = common.check_generator_imax(5, time, [5, 5, 5], [1, 2, 3])

    # At the limit the active current takes the room the reactive current leaves.
    assert respected is True
    assert first_time == -1


def test_check_generator_imax_detects_active_current_beyond_the_limit():
    time = [0, 1, 2]

    first_time, respected = common.check_generator_imax(5, time, [4, 6, 5], [1, 1, 1])

    assert respected is False
    assert first_time == 1


def test_check_generator_imax_accepts_a_reactive_current_alone_beyond_the_limit():
    time = [0, 1]

    first_time, respected = common.check_generator_imax(5, time, [6, 6], [0, 0])

    assert respected is True
    assert first_time == -1


def test_check_generator_imax_measures_the_active_current_in_consumption():
    time = [0, 1]

    first_time, respected = common.check_generator_imax(5, time, [5, 6], [-1, -1])

    assert respected is False
    assert first_time == 1


@pytest.mark.parametrize(
    "current, active",
    [
        ([0.5, float("nan"), 0.5], [0.1, 0.1, 0.1]),
        ([0.5, 0.5, 0.5], [0.1, float("nan"), 0.1]),
        ([0.5, float("inf"), 0.5], [0.1, 0.1, 0.1]),
    ],
)
def test_check_generator_imax_does_not_take_a_current_that_is_not_a_number_for_zero(
    current, active
):
    """#675: a current that is not a number does not keep the reactive priority."""
    first_time, check = common.check_generator_imax(1.0, [0, 1, 2], current, active)

    assert check is False
    assert first_time == 1


def test_check_generator_imax_raises_on_length_mismatch():
    with pytest.raises(ValueError, match="All input lists must have the same length"):
        common.check_generator_imax(5, [0, 1, 2], [1, 2], [1, 2])


# ---------------------------------------------------------------------------
# AVR tracking
# ---------------------------------------------------------------------------


def test_get_AVR_x_within_the_tolerance():
    time = [0, 1, 2, 3, 4]
    curve = [1.0, 1.05, 1.04, 1.03, 1.02]
    target_values = [1.0, 1.0, 1.0, 1.0, 1.0]

    pass_check, error_time = common.get_AVR_x(time, curve, target_values, sim_t_event_end=2)

    assert pass_check is True
    assert error_time == -1


def test_get_AVR_x_outside_the_tolerance_reports_the_instant():
    time = [0, 1, 2]
    curve = [1.0, 1.0, 2.0]
    target_values = [1.0, 1.0, 1.0]

    pass_check, error_time = common.get_AVR_x(time, curve, target_values, sim_t_event_end=1)

    assert pass_check is False
    assert error_time == pytest.approx(1.0)


def test_get_AVR_x_against_a_null_target_uses_the_absolute_error():
    time = [0, 1, 2]
    curve = [0.0, 0.0, 0.02]
    target_values = [0.0, 0.0, 0.0]

    pass_check, error_time = common.get_AVR_x(time, curve, target_values, sim_t_event_end=0)

    assert pass_check is True
    assert error_time == -1


def test_get_AVR_x_checks_the_sample_the_filter_gives_to_the_event():
    """#874: a sample within the integrator tolerance before the event is filtered with it."""
    time = [0.0, 1.0, 2.0 - 1e-9, 3.0, 4.0]
    curve = [1.0, 1.0, 2.0, 1.0, 1.0]

    pass_check, _ = common.get_AVR_x(time, curve, [1.0] * 5, sim_t_event_end=2.0)

    assert pass_check is False


# ---------------------------------------------------------------------------
# Frequency band
# ---------------------------------------------------------------------------


def test_check_frequency_within_the_threshold():
    frequency = [1.0, 1.01, 0.99, 1.0, 1.005]
    time = [0, 1, 2, 3, 4]

    pass_test, error_time = common.check_frequency(0.02, frequency, time)

    assert pass_test is True
    assert error_time == -1


def test_check_frequency_outside_the_threshold_reports_the_instant():
    frequency = [1.0, 1.05, 1.0]
    time = [0, 1, 2]

    pass_test, error_time = common.check_frequency(0.02, frequency, time)

    assert pass_test is False
    assert error_time == 1


# ---------------------------------------------------------------------------
# Error metrics
# ---------------------------------------------------------------------------


def test_mean_error_is_signed():
    result = common.mean_error([1, 2, 3, 4], [1, 2, 2, 2], step_magnitude=2)

    assert result == pytest.approx(0.375)


def test_mean_error_raises_on_length_mismatch():
    with pytest.raises(ValueError, match="different length"):
        common.mean_error([1, 2, 3], [1, 2], step_magnitude=1)


def test_mean_absolute_error_ignores_the_sign():
    result = common.mean_absolute_error([1, 2, 1, 0], [1, 2, 2, 2], step_magnitude=2)

    assert result == pytest.approx(0.375)


def test_mean_absolute_error_raises_on_length_mismatch():
    with pytest.raises(ValueError, match="different length"):
        common.mean_absolute_error([1, 2, 3], [1, 2], step_magnitude=1)


def test_maximum_error_returns_the_largest_deviation():
    result = common.maximum_error(np.array([1, 2, 3, 4]), np.array([1, 2, 2, 2]), step_magnitude=2)

    assert result == pytest.approx(1.0)


def test_maximum_error_of_empty_signals_is_zero():
    result = common.maximum_error(np.array([]), np.array([]), step_magnitude=1)

    assert result == 0


def test_maximum_error_raises_on_length_mismatch():
    with pytest.raises(ValueError, match="different length"):
        common.maximum_error(np.array([1, 2, 3]), np.array([1, 2]), step_magnitude=1)


def test_maximum_error_position_raises_value_error_on_length_mismatch():
    time = pd.Series([0, 1, 2])
    signal = pd.Series([1, 2, 3])
    reference = pd.Series([1, 2])
    with pytest.raises(ValueError, match="different length"):
        common.maximum_error_position(time, signal, reference, "")


class _RecordingLogger:
    """Captures the warnings emitted through dycov_logging."""

    def __init__(self):
        self.warnings = []

    def get_logger(self, name):
        return self

    def warning(self, msg):
        self.warnings.append(msg)

    def warn_once(self, name, msg):
        self.warnings.append(msg)


@pytest.fixture
def logged_warnings(monkeypatch):
    logger = _RecordingLogger()
    monkeypatch.setattr("dycov.validation.common.dycov_logging", logger)
    return logger.warnings


def test_maximum_error_position_locates_the_largest_deviation():
    time = pd.Series([0.0, 0.5, 1.0])
    signal = pd.Series([1.0, 3.0, 1.0])
    reference = pd.Series([1.0, 1.0, 1.0])

    position = common.maximum_error_position(time, signal, reference, "BusPDR_BUS_ActivePower")

    assert position == (0.5, 3.0, 1.0)


def test_maximum_error_position_without_reference_values_is_not_computable(logged_warnings):
    """Issue #373: an all-NaN reference used to return a two-element tuple, which broke the
    three-value unpacking done by the caller; it is now a single "not computable" answer."""
    time = pd.Series([0.0, 0.5, 1.0])
    signal = pd.Series([1.0, 3.0, 1.0])
    reference = pd.Series([np.nan, np.nan, np.nan])

    position = common.maximum_error_position(time, signal, reference, "BusPDR_BUS_Voltage")

    assert position is None
    assert logged_warnings == ["No reference values in BusPDR_BUS_Voltage"]


def test_maximum_error_position_of_empty_curves_is_not_computable(logged_warnings):
    """Issue #373: empty curves used to return the bare scalar 0 instead of a tuple."""
    empty = pd.Series([], dtype=float)

    position = common.maximum_error_position(empty, empty, empty, "BusPDR_BUS_Voltage")

    assert position is None
    assert logged_warnings == ["No reference values in BusPDR_BUS_Voltage"]


def test_get_reached_time_returns_correct_time_and_value():
    # Curve starts at 2, ends at 10, 50% of the way is 2 + 0.5*(10-2) = 6
    time = [0, 1, 2, 3, 4, 5]
    curve = [2, 3, 5, 6, 8, 10]
    percentage = 0.5
    sim_t_event_start = 1
    ret_val, objective_value = common.get_reached_time(percentage, time, curve, sim_t_event_start)
    # After event at t=1, curve[2]=5, curve[3]=6, so first >=6 is at t=3
    assert ret_val == 2  # time[3] - sim_t_event_start = 3 - 1 = 2
    assert pytest.approx(objective_value, rel=1e-9) == 6


# ---------------------------------------------------------------------------
# Response and settling times
# ---------------------------------------------------------------------------


def test_get_response_time_measures_the_time_after_the_event():
    time = [0, 1, 2, 3, 4]
    curve = [0, 0, 0.9, 1.0, 1.0]

    result = common.get_response_time(0.1, time, curve, sim_t_event_start=1)

    assert result == pytest.approx(1.0)


def test_get_response_time_of_a_curve_already_in_the_tube_is_zero():
    time = [0, 1, 2]
    curve = [1.0, 1.0, 1.0]

    result = common.get_response_time(0.05, time, curve, sim_t_event_start=0)

    assert result == pytest.approx(0.0)


def test_get_response_time_of_an_event_after_the_curve_is_zero():
    time = [0, 1, 2]
    curve = [1.0, 1.0, 1.0]

    result = common.get_response_time(0.05, time, curve, sim_t_event_start=5)

    # The event is outside the simulated window.
    assert result == 0


def test_get_response_time_raises_on_length_mismatch():
    with pytest.raises(ValueError, match="different length"):
        common.get_response_time(0.05, [0, 1, 2], [1, 2], sim_t_event_start=1)


def test_get_settling_time_measures_the_time_and_the_tube():
    time = [0, 1, 2, 3]
    curve = [0.0, 0.0, 1.0, 1.0]

    ret_val, pos, tube_min, tube_max, tube_value = common.get_settling_time(
        0.05, time, curve, sim_t_event_start=0.5
    )

    assert ret_val == pytest.approx(0.5)
    assert pos == 1
    assert tube_min == pytest.approx(0.95)
    assert tube_max == pytest.approx(1.05)
    assert tube_value == pytest.approx(0.0)


def test_get_settling_time_of_an_event_after_the_curve_is_zero():
    time = [0, 1, 2]
    curve = [0.0, 1.0, 1.0]

    ret_val, pos, _, _, _ = common.get_settling_time(0.05, time, curve, sim_t_event_start=5)

    assert ret_val == 0
    assert pos == 0


def test_get_settling_time_raises_on_length_mismatch():
    with pytest.raises(ValueError, match="different length"):
        common.get_settling_time(0.05, [0, 1, 2], [1, 2], sim_t_event_start=1)


@pytest.mark.parametrize("step", [0.0222, -0.0222])
def test_get_settling_time_of_a_step_takes_its_band_from_the_step(step):
    time = [0, 1, 2, 3, 4]
    curve = [0.0, 0.0, 0.0195, 0.0191, 0.0192]

    ret_val, pos, tube_min, tube_max, _ = common.get_settling_time(
        0.005, time, curve, sim_t_event_start=1, step=step
    )

    assert tube_min == pytest.approx(0.0192 - 0.005 * 0.0222)
    assert tube_max == pytest.approx(0.0192 + 0.005 * 0.0222)
    assert pos == 2
    assert ret_val == pytest.approx(1.0)


def test_get_response_time_of_a_step_takes_its_band_from_the_step():
    time = [0, 1, 2, 3, 4]
    curve = [0.0, 0.0, 0.018, 0.0191, 0.0192]

    result = common.get_response_time(0.005, time, curve, sim_t_event_start=1, step=0.0222)

    assert result == pytest.approx(1.0)


# ---------------------------------------------------------------------------
# Reached time
# ---------------------------------------------------------------------------


def test_get_reached_time_of_a_rising_curve():
    time = [0, 1, 2, 3, 4, 5]
    curve = [2, 3, 5, 6, 8, 10]

    ret_val, objective_value = common.get_reached_time(0.5, time, curve, sim_t_event_start=1)

    # The target is 2 + 0.5 * (10 - 2) = 6, first reached at t = 3 s.
    assert ret_val == pytest.approx(2.0)
    assert objective_value == pytest.approx(6.0)


def test_get_reached_time_of_a_falling_curve():
    time = [0, 1, 2, 3]
    curve = [1.0, 1.0, 0.5, 0.0]

    ret_val, objective_value = common.get_reached_time(0.5, time, curve, sim_t_event_start=1)

    # The target is 1 + 0.5 * (0 - 1) = 0.5, first reached at t = 2 s.
    assert ret_val == pytest.approx(1.0)
    assert objective_value == pytest.approx(0.5)


def test_get_reached_time_of_a_flat_curve_has_reached_its_target():
    time = [0, 1, 2]
    curve = [1.0, 1.0, 1.0]

    ret_val, objective_value = common.get_reached_time(0.5, time, curve, sim_t_event_start=1)

    assert ret_val == pytest.approx(0.0)
    assert objective_value == pytest.approx(1.0)


@pytest.mark.parametrize("residue", [1e-7, -1e-7, 1e-5, -1e-3])
def test_the_times_of_a_transient_aim_at_its_peak_whatever_it_ends_at(residue):
    time = [0.0, 0.1, 0.2, 0.3, 0.4, 0.5]
    curve = [1.0, 1.0, 1.1, 1.3, 1.1, 1.0 + residue]

    reaction_time, reaction_target = common.get_reached_time(0.1, time, curve, 0.1, True)
    rise_time, rise_target = common.get_rise_time(time, curve, 0.1, transient=True)

    assert reaction_time == pytest.approx(0.1)
    assert reaction_target == pytest.approx(1.03)
    assert rise_time == pytest.approx(0.1)
    assert rise_target == pytest.approx(1.27)


def test_the_times_of_a_transient_follow_a_downward_peak():
    time = [0.0, 0.1, 0.2, 0.3, 0.4, 0.5]
    curve = [1.0, 1.0, 0.9, 0.7, 0.9, 1.0]

    ret_val, objective_value = common.get_reached_time(0.5, time, curve, 0.1, transient=True)

    assert ret_val == pytest.approx(0.2)
    assert objective_value == pytest.approx(0.85)


def test_the_declaration_and_not_the_curve_decides_what_the_times_aim_at():
    time = [0.0, 0.1, 0.2, 0.3, 0.4]
    curve = [1.0, 1.0, 1.3, 1.2, 1.2]

    _, step_target = common.get_reached_time(0.1, time, curve, 0.1)
    _, transient_target = common.get_reached_time(0.1, time, curve, 0.1, transient=True)

    assert step_target == pytest.approx(1.02)
    assert transient_target == pytest.approx(1.03)


def test_get_reached_time_of_an_unreachable_target_returns_the_last_instant():
    time = [0, 1, 2]
    curve = [0.0, 0.5, 1.0]

    ret_val, objective_value = common.get_reached_time(1.5, time, curve, sim_t_event_start=1)

    # A percentage above the whole variation is never reached, so the search is clamped.
    assert ret_val == pytest.approx(1.0)
    assert objective_value == pytest.approx(1.5)


def test_get_reached_time_of_an_event_after_the_curve_is_zero():
    time = [0, 1, 2]
    curve = [0, 1, 2]

    ret_val, _ = common.get_reached_time(0.9, time, curve, sim_t_event_start=5)

    assert ret_val == 0


def test_get_reached_time_of_a_curve_starting_at_its_event_starts_from_its_first_value():
    time = [0.0, 0.1, 0.2, 0.3, 0.4, 0.5]
    curve = [0.0, 0.0, 0.5, 1.0, 1.0, 1.0]

    ret_val, objective_value = common.get_reached_time(0.1, time, curve, sim_t_event_start=0.0)

    assert ret_val == pytest.approx(0.2)
    assert objective_value == pytest.approx(0.1)


def test_get_rise_time_of_a_curve_starting_at_its_event():
    time = [0.0, 0.1, 0.2, 0.3, 0.4, 0.5]
    curve = [0.0, 0.0, 0.5, 1.0, 1.0, 1.0]

    rise_time, target = common.get_rise_time(time, curve, sim_t_event_start=0.0)

    assert rise_time == pytest.approx(0.1)
    assert target == pytest.approx(0.9)


def test_get_reached_time_raises_on_length_mismatch():
    with pytest.raises(ValueError, match="different length"):
        common.get_reached_time(0.9, [0, 1, 2], [1, 2], sim_t_event_start=1)


# ---------------------------------------------------------------------------
# Overshoot
# ---------------------------------------------------------------------------


def test_get_overshoot_measures_the_peak_above_the_final_value():
    time = [0, 1, 2, 3, 4]

    result = common.get_overshoot(time, [1.0, 2.0, 3.5, 2.5, 2.0], sim_t_event_start=1)

    assert result == pytest.approx(1.5)


def test_get_overshoot_ignores_the_samples_before_the_event():
    """Issue #586: a sample before the event is not part of the response."""
    time = [0, 1, 2, 3, 4]

    result = common.get_overshoot(time, [2.0, 0.0, 0.0, 1.2, 1.0], sim_t_event_start=2)

    assert result == pytest.approx(0.2)


def test_get_overshoot_of_a_downward_step_is_its_undershoot():
    """Issue #586: a step from 1.0 to 0.5 that dips 8 % of the step below its final value."""
    time = [0, 1, 2, 3, 4]

    result = common.get_overshoot(time, [1.0, 1.0, 0.5, 0.46, 0.5], sim_t_event_start=2)

    assert result == pytest.approx(0.04)


def test_get_overshoot_of_a_monotone_response_is_zero():
    time = [0, 1, 2, 3]

    result = common.get_overshoot(time, [0.0, 0.0, 0.5, 1.0], sim_t_event_start=1)

    assert result == pytest.approx(0.0)


def test_get_overshoot_raises_on_length_mismatch():
    with pytest.raises(ValueError, match="different length"):
        common.get_overshoot([0, 1, 2], [1, 2], sim_t_event_start=1)


def test_the_overshoot_of_a_transient_is_taken_towards_its_peak():
    """A response that returns to 0.5 after a peak of 0.8 ends a hair below where it started,
    which as a step would make the dip below its end the overshoot."""
    time = [0, 1, 2, 3, 4, 5]
    curve = [0.5, 0.5, 0.8, 0.45, 0.49, 0.499]

    assert common.get_overshoot(time, curve, 1, transient=True) == pytest.approx(0.301)
    assert common.get_overshoot(time, curve, 1) == pytest.approx(0.049)


def test_the_response_step_of_a_transient_is_its_peak():
    time = [0, 1, 2, 3, 4]

    step = common.get_response_step(time, [0.5, 0.5, 0.2, 0.45, 0.5], 1, transient=True)

    assert step == pytest.approx(0.3)


def test_the_response_step_of_a_step_is_its_change():
    time = [0, 1, 2, 3, 4]

    assert common.get_response_step(time, [0.0, 0.0, 0.2, 0.16, 0.15], 1) == pytest.approx(0.15)


def test_the_sample_the_filter_gives_to_an_event_starts_its_response():
    """#874: a sample within the integrator tolerance before an event is filtered with it."""
    time = [0.0, 0.5, 1.0 - 1e-9, 1.5, 2.0]

    assert common.get_response_step(time, [0.0, 0.0, 1.0, 1.0, 1.0], 1.0) == pytest.approx(1.0)


@pytest.mark.parametrize(
    "measure, curve",
    [
        (
            lambda time, curve: common.get_reached_time(0.9, time, curve, 2.0)[0],
            [0.0, 0.0, 1.2, 0.9, 1.0, 1.0],
        ),
        (
            lambda time, curve: common.get_response_time(0.05, time, curve, 2.0),
            [0.0, 0.0, 1.0, 1.0, 1.0, 1.0],
        ),
        (
            lambda time, curve: common.get_overshoot(time, curve, 2.0),
            [0.0, 0.0, 1.2, 0.9, 1.0, 1.0],
        ),
        (
            lambda time, curve: common.get_txu(0.85, time, curve, 2.0, sim_t_event_clear=4.0),
            [1.0, 0.5, 1.0, 0.5, 1.0, 1.0],
        ),
    ],
    ids=["reached_time", "response_time", "overshoot", "txu"],
)
def test_a_sample_just_before_the_event_measures_as_a_sample_on_it(measure, curve):
    """#874: a sample within the integrator tolerance before the event is the event's, as the
    filter windows have it. Each curve makes the measure depend on the side that sample falls."""
    on_the_event = [0.0, 1.0, 2.0, 3.0, 4.0, 5.0]
    just_before = [0.0, 1.0, 2.0 - 1e-9, 3.0, 4.0, 5.0]

    assert measure(just_before, curve) == pytest.approx(measure(on_the_event, curve), abs=1e-6)


def test_the_value_before_an_event_is_read_before_the_sample_the_filter_gives_to_it():
    assert common.value_before([0.0, 1.0 - 1e-9, 2.0], [5.0, 0.0, 0.0], 1.0) == 5.0


def test_the_value_before_the_first_sample_is_the_first_value():
    assert common.value_before([1.0, 2.0], [5.0, 0.0], 0.5) == 5.0


def test_get_overshoot_tolerance_of_a_step_is_the_settling_band_of_the_step():
    result = common.get_overshoot_tolerance([0.0, 0.5, 2.0], setpoint_variation=0.1)

    assert result == pytest.approx(0.0002)


def test_get_overshoot_tolerance_without_a_step_is_the_settling_band_of_the_value():
    result = common.get_overshoot_tolerance([0.0, 0.5, 2.0], setpoint_variation=0.0)

    assert result == pytest.approx(0.004)


# ---------------------------------------------------------------------------
# Rise time
# ---------------------------------------------------------------------------


def _first_order_response(time: np.ndarray, start: float) -> list:
    """A unit first-order response of 1 s time constant starting at a given instant."""
    return list(np.where(time < start, 0.0, 1.0 - np.exp(-(time - start))))


def test_get_rise_time_of_a_delayed_response_is_the_same():
    """Issue #586: a pure delay moves the reaction time, not the rise time (CdC, annex 2)."""
    time = np.linspace(0.0, 10.0, 1001)

    rise_time, target = common.get_rise_time(
        list(time), _first_order_response(time, 1.0), sim_t_event_start=1.0
    )
    delayed_rise_time, _ = common.get_rise_time(
        list(time), _first_order_response(time, 1.3), sim_t_event_start=1.0
    )

    # From 10 % to 90 % of a first-order response takes ln(9) time constants.
    assert rise_time == pytest.approx(2.2)
    assert delayed_rise_time == pytest.approx(rise_time)
    assert target == pytest.approx(0.9, abs=1e-3)


# ---------------------------------------------------------------------------
# Ideal ramp deviation
# ---------------------------------------------------------------------------


def test_get_value_error_of_a_curve_following_the_ideal_ramp_is_zero():
    time = np.linspace(0, 1, 5)
    curve = np.linspace(0, 1, 5)

    result = common.get_value_error(
        time, curve, sim_t_event_start=1, event_duration=1, freq0=0, freq_peak=1
    )

    assert result == pytest.approx(0.0)


def test_get_value_error_measures_the_deviation_from_the_ideal_ramp():
    time = [0.0, 1.0, 2.0, 3.0]
    curve = [1.0, 1.0, 1.1, 1.2]

    result = common.get_value_error(
        time, curve, sim_t_event_start=3, event_duration=1, freq0=1.0, freq_peak=0.2
    )

    # Only the sample at t = 2 s belongs to the ramp window, where the ideal value is 1.0 pu.
    assert result == pytest.approx(0.1)


def test_get_value_error_of_a_ramp_sampled_just_before_its_instants_is_zero():
    """#874: each sample falls within the integrator tolerance before its instant."""
    time = [t - 1e-9 for t in (0.0, 0.5, 1.0, 1.5, 2.0, 2.5)]
    curve = [1.0, 1.0, 1.05, 1.10, 1.15, 1.20]

    result = common.get_value_error(
        time, curve, sim_t_event_start=2.5, event_duration=2.0, freq0=1.0, freq_peak=0.2
    )

    assert result == pytest.approx(0.0, abs=1e-9)


def test_get_time_lag_of_an_evenly_sampled_ramp_is_zero():
    time = [0.0, 0.5, 1.0, 1.5, 2.0]
    curve = [1.0, 1.05, 1.10, 1.15, 1.20]

    result = common.get_time_lag(time, curve, sim_t_event_start=2.0, event_duration=2.0)

    assert result == pytest.approx(0.0)


def test_get_time_lag_of_a_ramp_sampled_just_before_its_instants_is_their_offset():
    """#874: each sample falls within the integrator tolerance before its instant."""
    time = [t - 1e-9 for t in (0.0, 0.5, 1.0, 1.5, 2.0, 2.5)]
    curve = [1.0, 1.0, 1.05, 1.10, 1.15, 1.20]

    result = common.get_time_lag(time, curve, sim_t_event_start=2.5, event_duration=2.0)

    assert result == pytest.approx(0.0, abs=1e-6)


def test_get_time_lag_measures_the_sampling_deviation():
    time = [0.0, 0.5, 1.5, 2.0]
    curve = [1.0, 1.05, 1.15, 1.20]

    result = common.get_time_lag(time, curve, sim_t_event_start=2.0, event_duration=2.0)

    # The ramp samples are compared against [0, 2/3, 4/3].
    assert result == pytest.approx(1.5 - 4 / 3)


def test_get_time_lag_restricts_the_comparison_to_the_ramp_window():
    time = [0.0, 1.0, 2.0, 3.0]
    curve = [1.0, 1.0, 1.1, 1.2]

    result = common.get_time_lag(time, curve, sim_t_event_start=3.0, event_duration=1.0)

    # Only the sample at t = 2 s belongs to the ramp window, and it is evenly sampled.
    assert result == pytest.approx(0.0)


def test_get_time_lag_raises_on_length_mismatch():
    with pytest.raises(ValueError, match="different length"):
        common.get_time_lag([0, 1, 2], [1, 2], sim_t_event_start=1, event_duration=1)


def test_get_measurement_name_mapping():
    assert common.get_measurement_name("ActivePowerSetpointPu") == "BusPDR_BUS_ActivePower"
    assert common.get_measurement_name("ReactivePowerSetpointPu") == "BusPDR_BUS_ReactivePower"
    assert common.get_measurement_name("VoltageSetpointPu") == "BusPDR_BUS_Voltage"
    assert common.get_measurement_name("NetworkFrequencyPu") == "NetworkFrequencyPu"
    assert common.get_measurement_name("UnknownSetpoint") == "BusPDR_BUS_ReactivePower"
