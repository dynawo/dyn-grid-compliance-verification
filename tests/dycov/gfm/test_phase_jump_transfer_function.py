#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# (c) 2025 RTE
# Developed by Grupo AIA
#     marinjl@aia.es
#     omsg@aia.es
#     demiguelm@aia.es
#

import configparser
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from scipy import signal

import dycov
from dycov.configuration.cfg import config
from dycov.core.parameters import Parameters
from dycov.gfm.calculators import calculator_factory
from dycov.gfm.calculators.phase_jump import PhaseJump
from dycov.gfm.calculators.phase_jump_transfer_function import PhaseJumpTransferFunction
from dycov.gfm.parameters import GFMParameters
from dycov.gfm.producer import GFMProducer

RESOURCES = Path(__file__).parent / "resources"

# The unit of RTE's example: 100 MVA, +/-120 MW, Xeff = 0.27 pu, H = 5 s
XEFF = 0.27
H = 5.0


def _phase_jump_params(p0: float, delta_phase: float, scr: float) -> str:
    return f"""
[DEFAULT]
P0={p0}
DeltaPhase={delta_phase}
SCR={scr}
RatioMin=0.7
RatioMax=1.3
Wb={2 * np.pi * 50}
U0=1.0
Ugr=1.0
MarginHigh=0.5
MarginLow=0.5
FinalAllowedTunnelVariation=0.05
FinalAllowedTunnelPn=0.02
Tpll=0.01
p_max_injection=1.2
p_min_injection=-1.2
[GFM Parameters]
Snom=1.0
"""


class ProducerHelper(GFMProducer):
    def __init__(self, config_str: str):
        self._config = configparser.ConfigParser(inline_comment_prefixes=("#",))
        self._config.read_string(config_str)
        self._f_nom = 50.0


class ParametersHelper(GFMParameters):
    def __init__(self, config_str: str):
        Parameters.__init__(self, None, "", None, False)
        self._emt = True
        self._producer = ProducerHelper(config_str)
        self._pcs_section = "DEFAULT"
        self._bm_section = "DEFAULT"
        self._oc_section = "DEFAULT"
        self._eval_sections = (self._oc_section, self._bm_section, self._pcs_section)

        config._pcs_default_config.read_string(config_str)


@pytest.fixture(autouse=True)
def _pcs_defaults_of_this_test_only():
    # The parameter strings go into the [DEFAULT] of the PCS layer, which outlives the test, so a
    # setting one test gives would reach the next
    layer_defaults = config._pcs_default_config.defaults()
    leftover_defaults = dict(layer_defaults)
    layer_defaults.clear()
    yield
    layer_defaults.clear()
    layer_defaults.update(leftover_defaults)


def _envelopes(
    params: str,
    D: float,
    time_array: np.ndarray,
    event_time: float = 0.0,
    emt: bool = False,
    inertia: float = H,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    test_params = ParametersHelper(params)
    test_params._emt = emt
    _, response, upper, lower = PhaseJumpTransferFunction(
        gfm_params=test_params
    ).calculate_envelopes(D=D, H=inertia, Xeff=XEFF, time_array=time_array, event_time=event_time)
    return response, upper, lower


def test_phase_jump_initialization():
    test_params = ParametersHelper(_phase_jump_params(0.95, np.deg2rad(30), 2))
    phase_jump = PhaseJumpTransferFunction(gfm_params=test_params)

    assert phase_jump._delta_phase == pytest.approx(30)


_RTE_EXAMPLES = [
    ("PhaseJump_RTE_SCR2_30deg_P095_D200", 0.95, np.deg2rad(30), 2, 200),
    ("PhaseJump_RTE_SCR2_30deg_P095_D350", 0.95, np.deg2rad(30), 2, 350),
    ("PhaseJump_RTE_SCR10_neg_Pm05_D95", -0.5, -0.3 * (XEFF + 0.1), 10, 95),
]
# How much the bound of the decay of the peaks narrows the band of each example
_NARROWING = {
    "PhaseJump_RTE_SCR2_30deg_P095_D200": 0.0318,
    "PhaseJump_RTE_SCR2_30deg_P095_D350": 0.0642,
    "PhaseJump_RTE_SCR10_neg_Pm05_D95": 0.0105,
}


def _on_the_grid_of_rte(p0, delta_phase, scr, D):
    # RTE's notebook simulates from 1 s before the jump in steps of 5 ms
    time_array = np.linspace(-1, 5, 1201)
    return time_array, _envelopes(_phase_jump_params(p0, delta_phase, scr), D, time_array)


@pytest.mark.parametrize("title, p0, delta_phase, scr, D", _RTE_EXAMPLES)
def test_phase_jump_reproduces_the_envelopes_of_rte_but_the_decay_of_the_peaks(
    title, p0, delta_phase, scr, D
):
    time_array, (response, upper, lower) = _on_the_grid_of_rte(p0, delta_phase, scr, D)

    reference = pd.read_csv(RESOURCES / f"{title}.csv", sep=";")
    shown = (time_array >= -0.05 - 1e-9) & (time_array <= 4 + 1e-9)
    assert time_array[shown] == pytest.approx(reference["Time (s)"].to_numpy(), abs=1e-9)
    assert response[shown] == pytest.approx(reference["Ip PGU (pu)"].to_numpy(), abs=1e-6)
    # The decay of the peaks is timed over the levels from 2.5 % to 10 % rather than at the peak
    # where the notebook sees it fall below 5 %, which only narrows these bands, during the decay
    narrowing = np.concatenate(
        (
            reference["Ip upper (pu)"].to_numpy() - upper[shown],
            lower[shown] - reference["Ip lower (pu)"].to_numpy(),
        )
    )
    assert narrowing.min() > -1e-6
    assert narrowing.max() == pytest.approx(_NARROWING[title], abs=1e-3)
    decayed = np.tile(time_array[shown] > 3.5, 2)
    assert narrowing[decayed].max() < 1e-3


def test_phase_jump_envelopes_on_a_time_vector_that_starts_at_the_jump():
    # DyCoV's own time vectors start at the jump, which the notebook ramps over its last 5 ms
    title, p0, delta_phase, scr, D = _RTE_EXAMPLES[0]
    time_array = np.linspace(0, 4, 801)
    response, upper, lower = _envelopes(_phase_jump_params(p0, delta_phase, scr), D, time_array)
    grid_of_rte, on_the_grid_of_rte = _on_the_grid_of_rte(p0, delta_phase, scr, D)

    reference = pd.read_csv(RESOURCES / f"{title}.csv", sep=";")
    reference = reference[reference["Time (s)"] >= -1e-9]
    first_10_ms = time_array < 0.01
    assert upper[first_10_ms] == pytest.approx(
        reference["Ip upper (pu)"].to_numpy()[first_10_ms], abs=1e-6
    )
    same_times = (grid_of_rte >= -1e-9) & (grid_of_rte <= 4 + 1e-9)
    for curve, on_the_other_grid in zip((response, upper, lower), on_the_grid_of_rte):
        assert curve == pytest.approx(on_the_other_grid[same_times], abs=0.015)


def test_phase_jump_envelopes_do_not_change_regime_at_critical_damping():
    scr = 2
    params = _phase_jump_params(0.5, np.deg2rad(30), scr)
    # The damping that made the formulas of the swing equation switch regime
    critical_damping = 2 / np.sqrt((XEFF + 1 / scr) / (2 * H * 2 * np.pi * 50))
    time_array = np.linspace(0, 5, 3000)

    _, upper_below, lower_below = _envelopes(params, critical_damping * 0.999, time_array)
    _, upper_above, lower_above = _envelopes(params, critical_damping * 1.001, time_array)

    assert upper_above == pytest.approx(upper_below, abs=1e-3)
    assert lower_above == pytest.approx(lower_below, abs=1e-3)


@pytest.mark.parametrize(
    "jump, scr, inertia, dampings",
    [
        # Below D = 52 the peaks no longer fall to 5 % within the 5 s of the curves, where the
        # notebook takes the decay of the slowest mode instead
        (0.6, 2, H, np.arange(46, 58, 0.5)),
        # Around D = 1934 the overshoot of the response peaks at 5 %
        (0.3, 2, H, np.arange(1912, 1952, 1.0)),
        (0.6, 10, H, np.arange(1120, 1150, 1.0)),
        (0.3, 20, 2.0, np.arange(750, 780, 1.0)),
        # Around D = 493 a peak of the response is at 5 %, an extremum fading out after it
        (0.3, 10, H, np.arange(470, 520, 0.5)),
        (0.6, 10, H, np.arange(470, 520, 0.5)),
    ],
)
def test_phase_jump_envelopes_do_not_jump_where_a_peak_is_close_to_5_percent(
    jump, scr, inertia, dampings
):
    params = _phase_jump_params(0.0, jump * (XEFF + 1 / scr), scr)
    time_array = np.linspace(0, 5, 3000)

    envelopes = [_envelopes(params, D, time_array, inertia=inertia)[1:] for D in dampings]

    for (upper, lower), (next_upper, next_lower) in zip(envelopes, envelopes[1:]):
        assert next_upper == pytest.approx(upper, abs=0.01)
        assert next_lower == pytest.approx(lower, abs=0.01)


@pytest.mark.parametrize(
    "scr, inertia, dampings",
    [
        # Below these values of D the response still exceeds 10 % of its peak after 5 s
        (10, H, np.geomspace(1.5, 2.0, 15)),
        (10, 10.0, np.geomspace(16, 18.5, 15)),
        (20, H, np.geomspace(2.6, 3.3, 15)),
    ],
)
def test_phase_jump_envelopes_do_not_jump_where_the_response_outlasts_the_curves(
    scr, inertia, dampings
):
    params = _phase_jump_params(0.0, 0.6 * (XEFF + 1 / scr), scr)
    time_array = np.linspace(0, 5, 3000)

    envelopes = [_envelopes(params, D, time_array, inertia=inertia)[1:] for D in dampings]

    for (upper, lower), (next_upper, next_lower) in zip(envelopes, envelopes[1:]):
        assert next_upper == pytest.approx(upper, abs=0.01)
        assert next_lower == pytest.approx(lower, abs=0.01)


def test_phase_jump_envelopes_do_not_depend_on_where_the_curves_end():
    params = _phase_jump_params(0.0, 0.6 * (XEFF + 0.1), 10)
    time_array = np.linspace(0, 5, 3000)
    step = time_array[1] - time_array[0]
    twice_as_long = np.concatenate((time_array, time_array[-1] + step * np.arange(1, 3000)))

    # A response that still oscillates at 20 % of its peak after 5 s
    envelopes = _envelopes(params, 1.7, time_array)
    longer_envelopes = _envelopes(params, 1.7, twice_as_long)

    for curve, longer_curve in zip(envelopes, longer_envelopes):
        assert curve == pytest.approx(longer_curve[: time_array.size], abs=1e-9)


def test_a_phase_jump_after_the_end_of_the_curves_leaves_them_at_p0():
    params = _phase_jump_params(0.0, 0.6 * (XEFF + 0.1), 10)
    time_array = np.linspace(0, 5, 3000)

    response, _, _ = _envelopes(params, 200, time_array, event_time=6.0)

    assert not response.any()


def test_the_decay_bound_starts_at_the_largest_peak_within_the_curves():
    # The response to this transfer function, t * exp(-t / 10), keeps rising until t = 10 s
    transfer_function = signal.TransferFunction([1, 0], [1, 0.2, 0.01])
    time_array = np.linspace(0, 5, 501)
    phase_jump = PhaseJumpTransferFunction(
        gfm_params=ParametersHelper(_phase_jump_params(0.0, 0.1, 10))
    )

    bound = phase_jump._get_decay_bound(1.0, transfer_function, time_array, 0.0)

    assert bound[-1] == pytest.approx(5 * np.exp(-0.5), rel=1e-3)


@pytest.mark.parametrize("time_constant", [0.05, 0.3, 1.0, 2.0])
def test_the_decay_of_an_exponential_is_its_own_time_constant(time_constant):
    time = np.linspace(0, 5, 3000)

    measured = PhaseJumpTransferFunction._get_decay_time_constant(
        np.exp(-time / time_constant), time
    )

    assert measured == pytest.approx(time_constant, rel=1e-3)


def test_the_decay_of_a_damped_oscillation_follows_its_peaks():
    time = np.linspace(0, 5, 3000)
    decay_rate = 2.0

    measured = PhaseJumpTransferFunction._get_decay_time_constant(
        np.abs(np.exp(-decay_rate * time) * np.cos(2 * np.pi * 2 * time)), time
    )

    # The largest value the oscillation still reaches is the next peak, below the exponential
    assert 0.8 / decay_rate < measured < 1 / decay_rate


@pytest.mark.parametrize("time_constant", [np.inf, 20.0])
def test_a_deviation_that_does_not_fall_to_10_percent_has_no_decay_time_constant(time_constant):
    time = np.linspace(0, 5, 3000)

    assert (
        PhaseJumpTransferFunction._get_decay_time_constant(np.exp(-time / time_constant), time)
        is None
    )


def test_phase_jump_envelopes_ignore_the_rounding_noise_of_a_settled_response():
    # The tail of this response, which does not oscillate, is rounding noise of about 1e-16
    params = _phase_jump_params(0.0, 0.3 * (XEFF + 1 / 10), 10)
    time_array = np.linspace(0, 5, 3000)

    envelopes = [_envelopes(params, D, time_array, inertia=2.0)[1:] for D in (369.9, 370, 370.1)]

    for (upper, lower), (next_upper, next_lower) in zip(envelopes, envelopes[1:]):
        assert next_upper == pytest.approx(upper, abs=0.01)
        assert next_lower == pytest.approx(lower, abs=0.01)


@pytest.mark.parametrize("D", [20.0, 200.0, 5000.0])
def test_phase_jump_envelopes_bound_the_response(D):
    time_array = np.linspace(0, 5, 3000)
    response, upper, lower = _envelopes(
        _phase_jump_params(0.5, -np.deg2rad(30), 10), D, time_array
    )

    # The envelopes stop at the limits of the unit, which the ideal response ignores
    limited_response = np.clip(response, -1.2, 1.2)
    assert np.isfinite(upper).all() and np.isfinite(lower).all()
    assert (lower <= limited_response + 1e-9).all()
    assert (limited_response <= upper + 1e-9).all()


def test_opposite_phase_jumps_give_mirrored_envelopes():
    time_array = np.linspace(0, 5, 3000)
    _, upper, lower = _envelopes(_phase_jump_params(0.0, np.deg2rad(20), 10), 200, time_array)
    _, upper_opposite, lower_opposite = _envelopes(
        _phase_jump_params(0.0, -np.deg2rad(20), 10), 200, time_array
    )

    assert upper_opposite == pytest.approx(-lower)
    assert lower_opposite == pytest.approx(-upper)


def test_phase_jump_envelopes_start_at_the_event():
    time_array = np.linspace(0, 5, 1001)
    event_index = 40

    response, upper, lower = _envelopes(
        _phase_jump_params(0.5, np.deg2rad(30), 2), 200, time_array, time_array[event_index]
    )

    assert (response[:event_index] == 0.5).all()
    assert (upper[:event_index] == 0.5).all() and (lower[:event_index] == 0.5).all()
    assert response[event_index] < 0.5
    assert (lower <= response + 1e-9).all() and (response <= upper + 1e-9).all()


def test_phase_jump_emt_delays_the_envelopes():
    params = _phase_jump_params(0.5, np.deg2rad(30), 2)
    time_array = np.linspace(0, 5, 1001)
    delay_samples = int(0.02 / (time_array[1] - time_array[0])) + 1

    response, upper, lower = _envelopes(params, 200, time_array)
    response_emt, upper_emt, lower_emt = _envelopes(params, 200, time_array, emt=True)

    assert (response_emt[:delay_samples] == 0.5).all()
    assert response_emt[delay_samples:] == pytest.approx(response[:-delay_samples])
    assert upper_emt[delay_samples:] == pytest.approx(upper[:-delay_samples])
    assert lower_emt[delay_samples:] == pytest.approx(lower[:-delay_samples])


@pytest.mark.parametrize("delta_phase", [np.deg2rad(30), np.deg2rad(-30)])
def test_phase_jump_emt_band_spans_from_p0_to_the_envelopes_after_the_delay(delta_phase):
    params = _phase_jump_params(0.5, delta_phase, 2)
    time_array = np.linspace(0, 5, 1001)
    delay_samples = int(0.02 / (time_array[1] - time_array[0])) + 1

    _, upper, lower = _envelopes(params, 200, time_array)
    _, upper_emt, lower_emt = _envelopes(params, 200, time_array, emt=True)

    assert (upper_emt[:delay_samples] == max(0.5, upper[0])).all()
    assert (lower_emt[:delay_samples] == min(0.5, lower[0])).all()
    assert upper_emt[0] - lower_emt[0] > 0.1


def test_phase_jump_emt_delay_starts_at_the_event():
    params = _phase_jump_params(0.5, np.deg2rad(30), 2)
    time_array = np.linspace(0, 5, 1001)
    event_index = 40
    event_time = time_array[event_index]
    delay_samples = int(0.02 / (time_array[1] - time_array[0])) + 1

    response, upper, lower = _envelopes(params, 200, time_array, event_time)
    response_emt, upper_emt, lower_emt = _envelopes(params, 200, time_array, event_time, emt=True)

    assert (response_emt[: event_index + delay_samples] == 0.5).all()
    assert (upper_emt[:event_index] == 0.5).all() and (lower_emt[:event_index] == 0.5).all()
    during_delay = slice(event_index, event_index + delay_samples)
    assert (upper_emt[during_delay] == max(0.5, upper[event_index])).all()
    assert (lower_emt[during_delay] == min(0.5, lower[event_index])).all()
    assert upper_emt[event_index + delay_samples :] == pytest.approx(
        upper[event_index : len(time_array) - delay_samples]
    )


def _with_settings(params: str, **settings: float) -> str:
    return params.replace(
        "[GFM Parameters]", "".join(f"{k}={v}\n" for k, v in settings.items()) + "[GFM Parameters]"
    )


def test_phase_jump_settings_default_to_those_of_the_notebook_of_rte():
    params = _phase_jump_params(0.95, np.deg2rad(30), 2)
    time_array = np.linspace(0, 5, 3000)

    default = _envelopes(params, 200, time_array)
    explicit = _envelopes(
        _with_settings(params, KddSlope=0.1656, KddOffset=2.0022, MarginLowDelay=0.01),
        200,
        time_array,
    )

    for curve, explicit_curve in zip(default, explicit):
        assert explicit_curve == pytest.approx(curve, abs=1e-12)


def test_phase_jump_angle_damping_is_the_linear_fit_of_its_settings():
    params = _phase_jump_params(0.95, np.deg2rad(30), 2)
    time_array = np.linspace(0, 5, 3000)
    D = 200

    default = _envelopes(params, D, time_array, inertia=H)
    fit_as_a_constant = _envelopes(
        _with_settings(params, KddSlope=0, KddOffset=0.1656 * D + 2.0022), D, time_array
    )
    steeper = _envelopes(_with_settings(params, KddSlope=0.3), D, time_array)

    # The variations of D take other angle dampings, so only the nominal response is the same
    assert fit_as_a_constant[0] == pytest.approx(default[0], abs=1e-9)
    assert np.max(np.abs(steeper[0] - default[0])) > 0.01


@pytest.mark.parametrize("delay, reaches_p0", [(0.05, True), (0.0, False)])
def test_phase_jump_margin_low_delay_keeps_the_band_at_p0_meanwhile(delay, reaches_p0):
    params = _with_settings(_phase_jump_params(0.5, np.deg2rad(30), 2), MarginLowDelay=delay)
    time_array = np.linspace(0, 1, 1001)
    within_the_delay = time_array < 0.045

    _, upper, _ = _envelopes(params, 200, time_array)

    # Give or take the tunnel, which starts slightly negative as in the notebook
    assert (np.abs(upper - 0.5) < 0.005)[within_the_delay].all() == reaches_p0


def test_the_factory_keeps_the_former_phase_jump_beside_the_transfer_function():
    params = ParametersHelper(_phase_jump_params(0.95, np.deg2rad(30), 2))

    assert type(calculator_factory.get_calculator("PhaseJump", params)) is PhaseJump
    assert (
        type(calculator_factory.get_calculator("PhaseJumpTransferFunction", params))
        is PhaseJumpTransferFunction
    )


@pytest.mark.parametrize("tpll", [None, 0])
def test_phase_jump_pll_time_constant_defaults_to_10_ms(tpll):
    params = _phase_jump_params(0.95, np.deg2rad(30), 2)
    time_array = np.linspace(0, 5, 3000)
    unset = params.replace("Tpll=0.01\n", "" if tpll is None else f"Tpll={tpll}\n")

    default = _envelopes(params, 200, time_array)
    unset_envelopes = _envelopes(unset, 200, time_array)

    for curve, unset_curve in zip(default, unset_envelopes):
        assert unset_curve == pytest.approx(curve, abs=1e-12)


def test_phase_jump_follows_the_pll_time_constant():
    params = _phase_jump_params(0.95, np.deg2rad(30), 2)
    time_array = np.linspace(0, 5, 3000)

    default = _envelopes(params, 200, time_array)
    slower = _envelopes(params.replace("Tpll=0.01", "Tpll=0.05"), 200, time_array)

    assert np.max(np.abs(slower[0] - default[0])) > 0.01


def test_only_pcs_rte_igfm1_names_the_transfer_function():
    templates = Path(dycov.__file__).parent / "templates"
    igfm1 = templates / "PCS" / "gfm" / "PCS_RTE-IGFM1" / "PCSDescription.ini"
    description = configparser.ConfigParser(interpolation=None)
    description.read(igfm1)

    naming_it = [
        path
        for path in templates.rglob("*.ini")
        if "PhaseJumpTransferFunction" in path.read_text()
    ]
    calculators = {
        description[section]["calculator"]
        for section in description.sections()
        if "calculator" in description[section]
    }
    assert naming_it == [igfm1]
    assert calculators == {"PhaseJumpTransferFunction"}
