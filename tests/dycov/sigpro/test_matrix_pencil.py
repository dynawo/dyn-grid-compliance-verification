#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# (c) 2026 RTE
# Developed by Grupo AIA
#     marinjl@aia.es
#     omsg@aia.es
#     demiguelm@aia.es
#

import numpy as np
import pytest

from dycov.sigpro import matrix_pencil

_TIME = np.arange(0.0, 5.0, 0.001)
_RANK_TOLERANCE = 0.0001
_RANK_GAP = 10.0


def _modes(
    signal, time=_TIME, t_from=0.005, t_to=5.0, f_min=0.1, f_max=10.0, tolerance=_RANK_TOLERANCE
):
    return matrix_pencil.oscillation_modes(
        time, signal, t_from, t_to, f_min, f_max, 0.005, tolerance, _RANK_GAP
    )


def _oscillation(amplitude, damping_ratio, frequency):
    natural = 2 * np.pi * frequency / np.sqrt(1 - damping_ratio**2)
    return (
        amplitude
        * np.exp(-damping_ratio * natural * _TIME)
        * np.sin(2 * np.pi * frequency * _TIME)
    )


def _damped_oscillation(damping_ratio: float, frequency: float = 2.0) -> np.ndarray:
    natural = 2 * np.pi * frequency
    damped = natural * np.sqrt(1 - damping_ratio**2)
    return 0.5 + 0.3 * np.exp(-damping_ratio * natural * _TIME) * np.cos(damped * _TIME)


@pytest.mark.parametrize("damping_ratio", [0.05, 0.2, 0.4, 0.6])
def test_damping_ratio_of_a_damped_oscillation(damping_ratio):
    [mode] = _modes(_damped_oscillation(damping_ratio))

    assert mode.damping_ratio == pytest.approx(damping_ratio, abs=0.01)
    assert mode.frequency == pytest.approx(2.0 * np.sqrt(1 - damping_ratio**2), rel=0.02)


def test_lightly_damped_oscillation_on_top_of_a_decay():
    decay = 0.5 + 0.3 * np.exp(-_TIME / 0.2)
    oscillation = 0.05 * np.exp(-0.1 * 2 * np.pi * 2 * _TIME) * np.sin(2 * np.pi * 2 * _TIME)

    modes = _modes(decay + oscillation)

    assert [round(mode.damping_ratio, 2) for mode in modes] == [0.1]


def test_the_amplitude_is_in_the_units_of_the_signal():
    oscillation = 0.05 * np.exp(-0.1 * 2 * np.pi * 2 * _TIME) * np.sin(2 * np.pi * 2 * _TIME)

    [mode] = _modes(0.5 + oscillation)

    assert mode.amplitude == pytest.approx(0.05, rel=0.02)


def test_aperiodic_decay_does_not_oscillate():
    assert _modes(0.5 + 0.3 * np.exp(-_TIME / 0.2)) == []


def test_flat_signal_does_not_oscillate():
    assert _modes(np.full_like(_TIME, 0.5)) == []


def test_a_ramp_up_to_a_limit_does_not_oscillate():
    assert _modes(np.clip(_TIME / 0.5, 0.0, 1.0) * 0.5) == []


def test_oscillation_outside_the_band_is_ignored():
    assert _modes(_damped_oscillation(0.1), f_min=5.0) == []


def test_oscillation_outside_the_window_is_ignored():
    signal = np.where(_TIME < 2.0, 0.5 + 0.1 * np.sin(2 * np.pi * 2 * _TIME), 0.5)

    assert _modes(signal, t_from=2.005) == []


def test_window_with_too_few_samples_for_the_pencil_has_no_mode():
    assert _modes(_damped_oscillation(0.1), t_to=0.05) == []


@pytest.mark.parametrize("time", [np.array([]), np.array([1.0])])
def test_signal_without_two_instants_has_no_mode(time):
    assert _modes(np.ones_like(time), time=time) == []


def test_a_small_oscillation_on_top_of_a_transient_is_found():
    transient = 0.5 + 0.3 * np.exp(-_TIME / 0.2)

    [mode] = _modes(transient + _oscillation(0.01, 0.05, 1.0))

    assert mode.frequency == pytest.approx(1.0, rel=0.02)
    assert mode.damping_ratio == pytest.approx(0.05, abs=0.01)


def test_noise_gives_no_mode():
    noise = np.random.default_rng(0).normal(0, 1e-4, _TIME.size)

    assert _modes(0.5 + noise) == []


def test_an_oscillation_under_noise_is_found():
    noise = np.random.default_rng(0).normal(0, 1e-4, _TIME.size)

    [mode] = _modes(0.5 + _oscillation(0.05, 0.05, 1.0) + noise)

    assert mode.damping_ratio == pytest.approx(0.05, abs=0.01)


def test_the_rounding_of_the_values_gives_no_mode():
    response = 0.6 - 0.3 * np.exp(-_TIME / 0.3) - 0.1 * np.exp(-_TIME / 0.05)
    as_written = np.array([float(f"{value:.3e}") for value in response])

    assert _modes(as_written) == []


def test_a_well_damped_oscillation_shorter_than_a_period_is_not_cut_in_two():
    rise = 0.5 + 0.1 * (1 - np.exp(-_TIME / 0.2))
    natural = 2 * np.pi * 1.2 / np.sqrt(1 - 0.45**2)
    oscillation = 0.05 * np.exp(-0.45 * natural * _TIME) * np.sin(2 * np.pi * 1.2 * _TIME + 3.0)

    [mode] = _modes(rise + oscillation, t_to=0.5)

    assert mode.frequency == pytest.approx(1.2, rel=0.01)
    assert mode.damping_ratio == pytest.approx(0.45, abs=0.01)


def test_a_mode_below_the_rank_tolerance_gives_no_pole():
    signal = 0.5 + _oscillation(1e-5, 0.05, 1.0)

    assert _modes(signal) == []
    assert len(_modes(signal, tolerance=1e-7)) == 1


def _six_exponentials(rng):
    """A level, a decay and two oscillations, with the frequency and damping ratio of the two."""
    response = 0.5 + rng.uniform(0.1, 0.3) * np.exp(-_TIME / rng.uniform(0.5, 2.0))
    modes = []
    for frequency in (rng.uniform(1.0, 4.0), rng.uniform(5.0, 9.0)):
        decay, phase, amplitude = rng.uniform(0.1, 0.5), rng.uniform(0, 6), rng.uniform(0.05, 0.3)
        response += (
            amplitude * np.exp(-decay * _TIME) * np.cos(2 * np.pi * frequency * _TIME + phase)
        )
        modes.append((frequency, decay / np.sqrt((2 * np.pi * frequency) ** 2 + decay**2)))
    return response, modes


def test_the_modes_are_those_the_curve_holds():
    rng = np.random.default_rng(0)
    for _ in range(20):
        response, expected = _six_exponentials(rng)

        modes = matrix_pencil.oscillation_modes(
            _TIME, response, 1.005, 4.5, 0.1, 10.0, 0.005, _RANK_TOLERANCE, _RANK_GAP
        )

        found = [value for m in modes for value in (m.frequency, m.damping_ratio)]
        assert found == pytest.approx([value for mode in expected for value in mode], abs=1e-4)
