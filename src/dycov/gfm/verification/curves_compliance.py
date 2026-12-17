#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# (c) 2026 RTE
# Developed by Grupo AIA
#     marinjl@aia.es
#     omsg@aia.es
#     demiguelm@aia.es
#
"""Compliance of the producer curves of a Grid Forming test, as the DTR Fiche I18 defines it.

The producer delivers the RMS active and reactive currents, and the voltage, at the PGU
terminals, at least until the unit reaches its steady state. The current the envelope bounds
must stay inside it, and no oscillation of the currents between ``damping_f_min`` and
``damping_f_max`` may be damped less than ``thr_damping_ratio``, as the Matrix Pencil method
estimates it with the poles of the modes the curve holds. The fiche sets no filter for the
curves, so they are checked as they are.
"""

from collections import namedtuple
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

from dycov.configuration.cfg import config
from dycov.curves.importer.importer import CurvesImporter
from dycov.files import manage_files
from dycov.logging import dycov_logging
from dycov.model.compliance import Compliance
from dycov.sigpro import matrix_pencil, sigpro

# The producer curve of each magnitude, all of which the DTR Fiche I18 asks for
_CURVES = {
    "Ip": "BusPDR_BUS_ActiveCurrent",
    "Iq": "BusPDR_BUS_ReactiveCurrent",
    "U": "BusPDR_BUS_Voltage",
}
# The PGU terminals are the Node 1 of the Zone 1 of the DTR, so the curves may also be named
# after the Zone 1 bus (InternalNode1_BUS_*), which the importer translates for this zone
_PGU_ZONE = 1
# The DTR Fiche I18 asks for the damping of the active and reactive currents
_DAMPED_CURVES = ("Ip", "Iq")

EnvelopeCheck = namedtuple("EnvelopeCheck", ["within", "max_excess", "t_from", "t_to"])
DampedMode = namedtuple(
    "DampedMode", ["curve", "window", "frequency", "damping_ratio", "amplitude"]
)
CurvesCheck = namedtuple("CurvesCheck", ["compliance", "signal", "envelope", "modes"])


def check(
    curves_path: Path,
    working_path: Path,
    test_name: str,
    magnitude: str,
    time_array: np.ndarray,
    event_time: float,
    event_duration: float,
    lower_envelope: np.ndarray,
    upper_envelope: np.ndarray,
) -> CurvesCheck:
    """Checks the producer curves of a test against its envelope and the damping criterion.

    Parameters
    ----------
    curves_path: Path
        Directory of the producer curves, holding a CurvesFiles.ini and, for each test, a curve
        file named after the test with its DICT file.
    working_path: Path
        Working directory of the test, where the curve files are copied to be read.
    test_name: str
        Name of the test, '<PCS>.<benchmark>.<operating condition>'.
    magnitude: str
        Magnitude the envelope bounds, 'Ip' or 'Iq'.
    time_array: np.ndarray
        Time values of the envelope.
    event_time: float
        Time of the event in the envelope.
    event_duration: float
        Duration of the event, 0 for an event made of a single step.
    lower_envelope: np.ndarray
        Lower envelope.
    upper_envelope: np.ndarray
        Upper envelope.

    Returns
    -------
    CurvesCheck
        The compliance of the test, the producer curve on the time values of the envelope (NaN
        where the curve does not reach), the envelope check and every oscillating mode found.

    Raises
    ------
    ValueError
        If the event time declared by the producer lies outside its curves.
    """
    curves = _read_producer_curves(curves_path, working_path, test_name, event_time)
    if curves is None:
        dycov_logging.get_logger("GFMCompliance").warning(
            f"No producer curves for the test in '{curves_path}'"
        )
        return CurvesCheck(Compliance.WithoutProducerCurves, None, None, [])
    return check_curves(
        curves,
        magnitude,
        time_array,
        event_time,
        event_duration,
        lower_envelope,
        upper_envelope,
    )


def check_curves(
    curves: pd.DataFrame,
    magnitude: str,
    time_array: np.ndarray,
    event_time: float,
    event_duration: float,
    lower_envelope: np.ndarray,
    upper_envelope: np.ndarray,
) -> CurvesCheck:
    """Checks the curves of a test, with its event at the event time of the envelope, against
    its envelope and the damping criterion.

    Parameters
    ----------
    curves: pd.DataFrame
        The curves at the PGU terminals, in pu of Pnom, with a 'time' column.
    magnitude: str
        Magnitude the envelope bounds, 'Ip' or 'Iq'.
    time_array: np.ndarray
        Time values of the envelope.
    event_time: float
        Time of the event in the envelope and in the curves.
    event_duration: float
        Duration of the event, 0 for an event made of a single step.
    lower_envelope: np.ndarray
        Lower envelope.
    upper_envelope: np.ndarray
        Upper envelope.

    Returns
    -------
    CurvesCheck
        The compliance of the test, the curve on the time values of the envelope (NaN where
        the curve does not reach), the envelope check and every oscillating mode found.
    """
    logger = dycov_logging.get_logger("GFMCompliance")
    missing = [magnitude for magnitude, curve in _CURVES.items() if curve not in curves]
    if missing:
        logger.warning(f"The producer curves of the test miss {', '.join(missing)}")
        return CurvesCheck(Compliance.WithoutProducerCurves, None, None, [])

    signal = _on_envelope_time(curves, _CURVES[magnitude], time_array)
    reached = time_array[~np.isnan(signal)]
    if not reached.size:
        logger.warning("The producer curves of the test stop before the start of its envelope")
        return CurvesCheck(Compliance.WithoutProducerCurves, None, None, [])
    event_end = event_time + event_duration
    if reached[-1] < time_array[-2] and not _settled(
        time_array, signal, reached, lower_envelope, upper_envelope, event_end
    ):
        logger.warning(
            f"The producer curves of the test stop at {reached[-1]:.3f} s, before the end of its "
            f"envelope at {time_array[-1]:.3f} s and before the unit has stayed in its final "
            f"band for {_steady_state_duration():g} s, so they do not show its steady state"
        )
        return CurvesCheck(Compliance.WithoutProducerCurves, None, None, [])
    envelope = _check_envelope(time_array, signal, lower_envelope, upper_envelope)
    modes = _damped_modes(curves, event_time, event_duration, reached[-1])

    thr_damping_ratio = config.get_float("GFM", "thr_damping_ratio", 0.40)
    is_damped = all(mode.damping_ratio >= thr_damping_ratio for mode in modes)
    compliance = Compliance.Compliant if envelope.within and is_damped else Compliance.NonCompliant
    return CurvesCheck(compliance, signal, envelope, modes)


def _read_producer_curves(
    curves_path: Path, working_path: Path, test_name: str, event_time: float
) -> Optional[pd.DataFrame]:
    """The producer curves of the test, shifted so that the event they declare happens at the
    event time of the envelope; None when the producer delivers none for the test."""
    if not manage_files.copy_base_curves_files(curves_path, working_path, test_name):
        return None

    importer = CurvesImporter(working_path, test_name)
    curves = importer.get_curves_dataframe(_PGU_ZONE)
    if curves.empty:
        return None
    return sigpro.apply_time_shift(
        curves,
        t_event_curves=importer.metadata.get_float("sim_t_event_start"),
        t_event_reference=event_time,
    )


def on_envelope_time(curves: pd.DataFrame, magnitude: str, time_array: np.ndarray) -> np.ndarray:
    """
    The curve of the magnitude an envelope bounds, at the time values of the envelope.

    Parameters
    ----------
    curves: pd.DataFrame
        The curves at the PGU terminals, with a 'time' column.
    magnitude: str
        Magnitude the envelope bounds, 'Ip' or 'Iq'.
    time_array: np.ndarray
        Time values of the envelope.

    Returns
    -------
    np.ndarray
        The curve, NaN outside the time it covers.
    """
    return _on_envelope_time(curves, _CURVES[magnitude], time_array)


def _on_envelope_time(curves: pd.DataFrame, curve: str, time_array: np.ndarray) -> np.ndarray:
    """The curve at the time values of the envelope, NaN outside the time the curve covers."""
    time = curves["time"].to_numpy()
    return np.interp(time_array, time, curves[curve].to_numpy(), left=np.nan, right=np.nan)


def _steady_state_duration() -> float:
    return config.get_float("GFM", "steady_state_duration", 1.0)


def _settled(
    time_array: np.ndarray,
    signal: np.ndarray,
    reached: np.ndarray,
    lower_envelope: np.ndarray,
    upper_envelope: np.ndarray,
    event_end: float,
) -> bool:
    """Whether the curve, which reaches the given time values of the envelope, ends in the
    steady state of the unit: inside the final band of the envelope, within its tolerance, over
    the last ``steady_state_duration`` it covers, all of it after the event."""
    since = reached[-1] - _steady_state_duration()
    if since < max(reached[0], event_end):
        return False
    tolerance = config.get_float("GFM", "envelope_tolerance", 0.005)
    lowest = min(lower_envelope[-1], upper_envelope[-1]) - tolerance
    highest = max(lower_envelope[-1], upper_envelope[-1]) + tolerance
    last = signal[(time_array >= since) & ~np.isnan(signal)]
    return bool(np.all((last >= lowest) & (last <= highest)))


def _check_envelope(
    time_array: np.ndarray,
    signal: np.ndarray,
    lower_envelope: np.ndarray,
    upper_envelope: np.ndarray,
) -> EnvelopeCheck:
    """Whether the curve stays inside the envelope over the time both cover."""
    covered = ~np.isnan(signal)
    if not covered.any():
        return EnvelopeCheck(False, None, None, None)

    # Depending on the direction of the event the calculators deliver the two bounds in either
    # order, the envelope being what lies between them
    lower = np.minimum(lower_envelope, upper_envelope)[covered]
    upper = np.maximum(lower_envelope, upper_envelope)[covered]
    excess = np.maximum(lower - signal[covered], signal[covered] - upper)
    max_excess = max(float(np.max(excess)), 0.0)
    tolerance = config.get_float("GFM", "envelope_tolerance", 0.005)
    return EnvelopeCheck(
        within=max_excess <= tolerance,
        max_excess=max_excess,
        t_from=float(time_array[covered][0]),
        t_to=float(time_array[covered][-1]),
    )


def _damped_modes(
    curves: pd.DataFrame, event_time: float, event_duration: float, t_end: float
) -> list[DampedMode]:
    """The oscillating modes of the currents, while the event lasts and after it, up to the end
    of the envelope or of the curves, whichever comes first. Each window starts a moment after
    the discontinuity that opens it, as in RTE's implementation, so that the fit does not read
    the step itself."""
    f_min = config.get_float("GFM", "damping_f_min", 0.1)
    min_amplitude = config.get_float("GFM", "damping_min_amplitude", 0.001)
    f_max = config.get_float("GFM", "damping_f_max", 10.0)
    delay = config.get_float("GFM", "damping_event_delay", 0.005)
    time_step = config.get_float("GFM", "damping_time_step", 0.005)
    rank_tolerance = config.get_float("GFM", "damping_rank_tolerance", 0.0001)
    rank_gap = config.get_float("GFM", "damping_rank_gap", 10.0)
    event_end = event_time + event_duration
    windows = {"during": (event_time + delay, event_end), "after": (event_end + delay, t_end)}
    time = curves["time"].to_numpy()

    modes = []
    for magnitude in _DAMPED_CURVES:
        values = curves[_CURVES[magnitude]].to_numpy()
        for window, (t_from, t_to) in windows.items():
            if t_to <= t_from:
                continue
            modes += [
                DampedMode(magnitude, window, *mode)
                for mode in matrix_pencil.oscillation_modes(
                    time,
                    values,
                    t_from,
                    t_to,
                    f_min,
                    f_max,
                    time_step,
                    rank_tolerance,
                    rank_gap,
                )
                if _oscillates_in(mode, t_to - t_from, min_amplitude)
            ]
    return modes


def _oscillates_in(mode: matrix_pencil.Mode, duration: float, min_amplitude: float) -> bool:
    """Whether a mode of the fit is an oscillation of the curve: one whose window holds half of
    its period, a swing, the fit following a trend with a slower one, such as the response to a
    ramp of the frequency, and whose amplitude is above the numerical noise of the curve."""
    return 2 * mode.frequency * duration >= 1 and mode.amplitude >= min_amplitude
