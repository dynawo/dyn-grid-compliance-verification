#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# (c) 2026 RTE
# Developed by Grupo AIA
#     marinjl@aia.es
#     omsg@aia.es
#     demiguelm@aia.es
#
"""Damping of the oscillations of a signal, estimated with the Matrix Pencil method.

The DTR Fiche I18 names RTE's implementation of the method for checking the compliance of an
installation: the signal is sampled at a fixed step, a pencil is fitted to it, and each of its
poles gives the frequency, the damping ratio and the amplitude of a mode. That implementation
fits a fixed number of poles whatever the signal holds, so the noise of a curve, or the rounding
of its values, decides the poles the signal does not need, and a small oscillation on top of a
transient goes unseen. Here the pencil takes only the poles of the modes the signal holds, as
Hua and Sarkar's method does: the pencil parameter is a third of the samples, and the poles are
those of the largest singular values of the Hankel matrix of the samples, down to the last one
that stands out from the next. A sum of exponentials under noise or rounding has that gap
between its modes and the noise; a signal that is not one, such as one that ramps up to a limit,
has none, and gives no pole for its kink.
"""

from collections import namedtuple

import numpy as np
import numpy.typing as npt
from scipy import linalg

Mode = namedtuple("Mode", ["frequency", "damping_ratio", "amplitude"])

_MIN_PENCIL = 6
# Singular values below this fraction of the largest are the rounding of the arithmetic
_NUMERICAL_FLOOR = 1e-10


def oscillation_modes(
    time: npt.ArrayLike,
    signal: npt.ArrayLike,
    t_from: float,
    t_to: float,
    f_min: float,
    f_max: float,
    time_step: float,
    rank_tolerance: float,
    rank_gap: float,
) -> list[Mode]:
    """Gets the oscillating modes of a window of a signal whose frequency lies in a band.

    Parameters
    ----------
    time: npt.ArrayLike
        Time values of the whole signal, in seconds.
    signal: npt.ArrayLike
        Signal values.
    t_from: float
        Start of the window analysed, in seconds.
    t_to: float
        End of the window analysed, in seconds. The window must not hold any discontinuity of
        the signal.
    f_min: float
        Lowest frequency of interest, in Hz.
    f_max: float
        Highest frequency of interest, in Hz.
    time_step: float
        Step the signal is sampled at for the fit, in seconds.
    rank_tolerance: float
        Smallest singular value of the Hankel matrix of the samples that gives a pole, relative to
        the largest one.
    rank_gap: float
        Factor by which the last singular value that gives a pole exceeds the next one.

    Returns
    -------
    list[Mode]
        Damped frequency (Hz), damping ratio and amplitude (in the units of the signal) of every
        mode found in the band, by increasing frequency; an empty list when there is none, or
        when the window holds too few samples for the pencil.
    """
    values = _sampled(time, signal, t_from, t_to, time_step)
    pencil = len(values) // 3
    if pencil < _MIN_PENCIL:
        return []

    poles = _poles(values, pencil, rank_tolerance, rank_gap)
    with np.errstate(divide="ignore", invalid="ignore"):
        decay = np.log(np.abs(poles)) / time_step
        frequency = np.angle(poles) / (2 * np.pi * time_step)
        damping_ratio = -decay / np.sqrt((2 * np.pi * frequency) ** 2 + decay**2)
    amplitude = np.abs(2 * _amplitudes(poles, values))

    in_band = (frequency >= f_min) & (frequency <= f_max)
    return sorted(
        Mode(float(f), float(z), float(a))
        for f, z, a in zip(frequency[in_band], damping_ratio[in_band], amplitude[in_band])
    )


def _sampled(
    time: npt.ArrayLike, signal: npt.ArrayLike, t_from: float, t_to: float, time_step: float
) -> np.ndarray:
    """The signal on a grid of the given step that starts with the signal, inside the window."""
    # An instant repeated at a discontinuity keeps the value before it
    instants, first = np.unique(np.asarray(time, dtype=float), return_index=True)
    if instants.size < 2:
        return np.array([])
    values = np.asarray(signal, dtype=float)[first]
    grid = np.arange(instants[0], instants[-1], time_step)
    grid = grid[(grid >= t_from) & (grid <= t_to)]
    return np.interp(grid, instants, values)


def _poles(values: np.ndarray, pencil: int, rank_tolerance: float, rank_gap: float) -> np.ndarray:
    """Poles of the exponentials that fit a uniformly sampled signal, one per mode it holds."""
    hankel = np.lib.stride_tricks.sliding_window_view(values, pencil + 1)
    _, singular, right = np.linalg.svd(hankel, full_matrices=False)
    order = min(_order(singular, rank_tolerance, rank_gap), pencil)
    if order == 0:
        return np.array([], dtype=complex)
    signal_space = right[:order].T
    return linalg.eigvals(np.linalg.pinv(signal_space[:-1]) @ signal_space[1:])


def _order(singular: np.ndarray, rank_tolerance: float, rank_gap: float) -> int:
    """The number of modes: the singular values down to the last one above the tolerance, relative
    to the largest, that is rank_gap times the next one, and past it while the next drop is
    steeper. An oscillation that spans less than a period in the window has two singular values
    far apart, and a cut between them would leave a pole of a mode the signal does not hold."""
    above = singular[:-1] > rank_tolerance * singular[0]
    gaps = np.flatnonzero(above & (singular[:-1] >= rank_gap * singular[1:]))
    order = int(gaps[-1]) + 1 if gaps.size else 0
    while 0 < order < singular.size - 1 and _steeper_after(singular, order):
        order += 1
    return order


def _steeper_after(singular: np.ndarray, order: int) -> bool:
    """Whether the singular values drop more from the one at the cut to the next than they do
    to it."""
    at_cut = singular[order]
    return (
        at_cut > _NUMERICAL_FLOOR * singular[0]
        and at_cut * at_cut > singular[order - 1] * singular[order + 1]
    )


def _amplitudes(poles: np.ndarray, values: np.ndarray) -> np.ndarray:
    """Complex amplitudes of the exponentials of the given poles, in the least-squares sense."""
    with np.errstate(over="ignore", invalid="ignore"):
        vandermonde = poles[np.newaxis, :] ** np.arange(len(values))[:, np.newaxis]
    # A growing pole overflows over a long window, and least squares needs finite values
    vandermonde[~np.isfinite(vandermonde)] = np.finfo(float).max
    return np.linalg.lstsq(vandermonde, values.astype(complex), rcond=None)[0]
