#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# (c) 2026 RTE
# Developed by Grupo AIA
#     marinjl@aia.es
#     omsg@aia.es
#     demiguelm@aia.es
#

import re

import numpy as np
import pandas as pd
import pytest

from dycov.gfm.verification import curves_compliance
from dycov.model.compliance import Compliance

_TEST = "PCS_RTE-IGFM1.S_VolAngStep2.OC2"
_EVENT_IN_CURVES = 1.0
_ENVELOPE_TIME = np.linspace(0.0, 5.0, 2501)
_IDEAL = 0.5 + 0.3 * np.exp(-_ENVELOPE_TIME / 0.2)

_CURVES_FILES = """[Curves-Dictionary]
time = t

[Curves-Dictionary-Zone1]
InternalNode1_BUS_ActiveCurrent = ip
InternalNode1_BUS_ReactiveCurrent = iq
InternalNode1_BUS_Voltage = u

[Curves-Dictionary-Zone3]
"""


def _write_curves(curves_path, ip, with_iq=True, u=np.ones_like, duration=5.0):
    curves_path.mkdir()
    (curves_path / "CurvesFiles.ini").write_text(_CURVES_FILES)
    time = np.arange(0.0, duration, 0.001)
    data = {"t": time + _EVENT_IN_CURVES, "ip": ip(time), "u": u(time)}
    if with_iq:
        data["iq"] = np.zeros_like(time)
    pd.DataFrame(data).to_csv(curves_path / f"{_TEST}.csv", sep=";", index=False)
    (curves_path / f"{_TEST}.dict").write_text(
        f"[Curves-Metadata]\nsim_t_event_start = {_EVENT_IN_CURVES}\n\n[Curves-Dictionary]\n"
    )


def _check(tmp_path, lower=_IDEAL - 0.05, upper=_IDEAL + 0.05):
    working_path = tmp_path / "working"
    working_path.mkdir()
    return curves_compliance.check(
        tmp_path / "curves",
        working_path,
        _TEST,
        "Ip",
        _ENVELOPE_TIME,
        0.0,
        0.0,
        lower,
        upper,
    )


def _ideal(time):
    return 0.5 + 0.3 * np.exp(-time / 0.2)


def test_curve_inside_its_envelope_without_oscillation_is_compliant(tmp_path):
    _write_curves(tmp_path / "curves", _ideal)

    result = _check(tmp_path)

    assert result.compliance == Compliance.Compliant
    assert result.envelope.within
    assert result.envelope.t_from == pytest.approx(0.0)
    assert result.modes == []
    # The curve is checked as it is, without a filter that would round off the start of the decay
    assert np.nanmax(np.abs(result.signal - _IDEAL)) < 1e-3


def test_envelope_bounds_may_come_in_either_order(tmp_path):
    _write_curves(tmp_path / "curves", _ideal)

    result = _check(tmp_path, lower=_IDEAL + 0.05, upper=_IDEAL - 0.05)

    assert result.compliance == Compliance.Compliant


def test_curve_leaving_its_envelope_is_not_compliant(tmp_path):
    _write_curves(
        tmp_path / "curves", lambda time: _ideal(time) + np.where((time > 1) & (time < 2), 0.2, 0)
    )

    result = _check(tmp_path)

    assert result.compliance == Compliance.NonCompliant
    assert not result.envelope.within
    assert result.envelope.max_excess == pytest.approx(0.15, abs=0.01)


def test_lightly_damped_oscillation_inside_the_envelope_is_not_compliant(tmp_path):
    def oscillating(time):
        return _ideal(time) + 0.03 * np.exp(-0.1 * 2 * np.pi * 2 * time) * np.sin(
            2 * np.pi * 2 * time
        )

    _write_curves(tmp_path / "curves", oscillating)

    result = _check(tmp_path)

    assert result.compliance == Compliance.NonCompliant
    assert result.envelope.within
    assert [(mode.curve, round(mode.damping_ratio, 1)) for mode in result.modes] == [("Ip", 0.1)]


def test_an_oscillation_below_the_numerical_noise_does_not_fail_the_damping(tmp_path):
    def faintly_oscillating(time):
        return _ideal(time) + 1e-4 * np.sin(2 * np.pi * 2 * time)

    _write_curves(tmp_path / "curves", faintly_oscillating)

    result = _check(tmp_path)

    assert result.compliance == Compliance.Compliant
    assert result.modes == []


def _check_during_an_event(tmp_path, response, event_duration):
    _write_curves(tmp_path / "curves", response)
    working_path = tmp_path / "working"
    working_path.mkdir()
    return curves_compliance.check(
        tmp_path / "curves",
        working_path,
        _TEST,
        "Ip",
        _ENVELOPE_TIME,
        0.0,
        event_duration,
        np.full_like(_ENVELOPE_TIME, 0.0),
        np.full_like(_ENVELOPE_TIME, 1.0),
    )


def test_a_mode_whose_window_holds_less_than_half_its_period_does_not_fail_the_damping(
    tmp_path,
):
    def slow_trend_during_the_event(time):
        return 0.5 + 0.4 * np.sin(2 * np.pi * 0.4 * np.minimum(time, 0.5))

    result = _check_during_an_event(tmp_path, slow_trend_during_the_event, 0.5)

    assert result.compliance == Compliance.Compliant
    assert result.modes == []


def test_a_slow_oscillation_whose_window_holds_half_its_period_fails_the_damping(tmp_path):
    def oscillating_after_a_long_ramp(time):
        after = np.maximum(time - 3.0, 0.0)
        decay = np.exp(-0.05 * 2 * np.pi * 0.4 * after)
        return 0.5 + 0.2 * decay * np.sin(2 * np.pi * 0.4 * after)

    result = _check_during_an_event(tmp_path, oscillating_after_a_long_ramp, 3.0)

    assert result.compliance == Compliance.NonCompliant
    assert [(mode.window, round(mode.frequency, 1)) for mode in result.modes] == [("after", 0.4)]


def test_curves_without_the_reactive_current_are_missing(tmp_path):
    _write_curves(tmp_path / "curves", _ideal, with_iq=False)

    assert _check(tmp_path).compliance == Compliance.WithoutProducerCurves


def test_test_without_curves_is_missing(tmp_path):
    (tmp_path / "curves").mkdir()

    assert _check(tmp_path).compliance == Compliance.WithoutProducerCurves


def test_pre_event_value_held_during_the_admitted_delay_stays_inside():
    # A phase-jump envelope: the response may hold its pre-event value P0 during the first
    # 10 ms, while the time tunnel narrows the envelope by 0.0034 pu then
    time = np.linspace(0.0, 0.1, 61)
    lower = np.where(time < 0.01, 0.5034, 0.65)
    upper = np.full_like(time, 0.947)
    signal = np.where(time < 0.01, 0.5, 0.7)

    assert curves_compliance._check_envelope(time, signal, lower, upper).within


def test_curves_without_the_voltage_are_missing(tmp_path):
    _write_curves(tmp_path / "curves", _ideal)
    curves = pd.read_csv(tmp_path / "curves" / f"{_TEST}.csv", sep=";").drop(columns=["u"])
    curves.to_csv(tmp_path / "curves" / f"{_TEST}.csv", sep=";", index=False)

    assert _check(tmp_path).compliance == Compliance.WithoutProducerCurves


def _cut(curves_path, seconds_after_the_event):
    curves = pd.read_csv(curves_path / f"{_TEST}.csv", sep=";")
    curves[curves["t"] < _EVENT_IN_CURVES + seconds_after_the_event].to_csv(
        curves_path / f"{_TEST}.csv", sep=";", index=False
    )


def test_curves_that_stop_once_the_unit_is_settled_are_checked_up_to_their_end(tmp_path):
    _write_curves(tmp_path / "curves", _ideal)
    _cut(tmp_path / "curves", 3.0)

    result = _check(tmp_path)

    assert result.compliance == Compliance.Compliant
    assert result.envelope.t_to == pytest.approx(2.998)


def test_curves_that_stop_before_the_unit_has_settled_for_a_second_are_missing(tmp_path, caplog):
    _write_curves(tmp_path / "curves", _ideal)
    _cut(tmp_path / "curves", 1.0)

    assert _check(tmp_path).compliance == Compliance.WithoutProducerCurves
    assert re.search(
        r"stop at 0\.99\d s, before the end of its envelope at 5\.000 s and before the unit has "
        r"stayed in its final band for 1 s",
        caplog.text,
    )


def test_curves_that_stop_with_the_unit_out_of_the_final_band_are_missing(tmp_path):
    _write_curves(tmp_path / "curves", lambda time: np.where(time < 2.5, 0.7, _ideal(time)))
    _cut(tmp_path / "curves", 3.0)

    assert _check(tmp_path).compliance == Compliance.WithoutProducerCurves


def test_curves_that_reach_the_end_of_the_envelope_are_checked_settled_or_not(tmp_path):
    _write_curves(tmp_path / "curves", lambda time: np.full_like(time, 0.7))

    result = _check(tmp_path)

    assert result.compliance == Compliance.NonCompliant
    assert not result.envelope.within


@pytest.fixture
def short_steady_state():
    curves_compliance.config.set_value("GFM", "steady_state_duration", "0.2")
    yield
    curves_compliance.config.set_value("GFM", "steady_state_duration", "1.0")


def test_the_steady_state_duration_is_a_setting(tmp_path, short_steady_state):
    _write_curves(tmp_path / "curves", _ideal)
    _cut(tmp_path / "curves", 1.0)

    assert _check(tmp_path).compliance == Compliance.Compliant


def test_an_oscillation_of_the_voltage_alone_does_not_fail_the_damping(tmp_path):
    _write_curves(tmp_path / "curves", _ideal, u=lambda time: 1 + 0.03 * np.sin(4 * np.pi * time))

    result = _check(tmp_path)

    assert result.compliance == Compliance.Compliant
    assert result.modes == []


def test_an_oscillation_after_the_end_of_the_envelope_is_not_read(tmp_path):
    def oscillating_later(time):
        return _ideal(time) + np.where(time > 5.0, 0.03 * np.sin(4 * np.pi * time), 0.0)

    _write_curves(tmp_path / "curves", oscillating_later, duration=8.0)

    assert _check(tmp_path).modes == []
