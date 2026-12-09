#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# (c) 2026 RTE
# Developed by Grupo AIA
#     marinjl@aia.es
#     omsg@aia.es
#     demiguelm@aia.es
#

import logging
from types import SimpleNamespace

import pandas as pd
import pytest

from dycov.core.global_variables import ELECTRIC_PERFORMANCE_PPM, MODEL_VALIDATION_PPM
from dycov.curves.manager import CurvesManager, _fix_after_windows
from dycov.model.parameters import CurvesAvailability
from dycov.validation import common


def test_fix_after_windows():
    calc = {
        "validate": {"after": (0, 10)},
        "sigpro": {"after": (0, 8)},
    }
    ref = {
        "validate": {"after": (0, 5)},
        "sigpro": {"after": (0, 6)},
    }

    c, r = _fix_after_windows(calc, ref)

    assert c["validate"]["after"][1] == 5
    assert c["sigpro"]["after"][1] == 6


def test_get_missed_curves():
    cm = CurvesManager.__new__(CurvesManager)
    cm._missed_curves = {"calculated": ["a"], "reference": []}

    assert cm.get_missed_curves("calculated") == ["a"]


def test_get_curves_empty():
    cm = CurvesManager.__new__(CurvesManager)
    cm._curves = {"calculated": pd.DataFrame()}

    res = cm.get_curves("calculated")

    assert res.empty


def test_get_exclusion_windows():
    cm = CurvesManager.__new__(CurvesManager)
    cm._windows = {
        "calculated": {
            "validate": {
                "before": (0, 1),
                "during": (1, 2),
                "after": (2, 3),
            }
        }
    }

    res = cm.get_exclusion_windows()

    assert res.event_start == 1


def test_wrappers():
    cm = CurvesManager.__new__(CurvesManager)
    cm._producer_curves_generator = SimpleNamespace(
        get_voltage_dip=lambda: 0.5,
        get_generators_imax=lambda: {"g": 1},
        get_declared_units=lambda: {"g"},
    )

    assert cm.get_voltage_dip() == 0.5
    assert cm.get_generators_imax()["g"] == 1
    assert cm.get_declared_units() == {"g"}


def _manager_for_required_curves(monkeypatch, tmp_path, sim_type, reference):
    cm = CurvesManager.__new__(CurvesManager)
    cm._curves = {
        "calculated": pd.DataFrame({"a": [1]}),
        "reference": reference,
    }
    cm._missed_curves = {"calculated": [], "reference": []}
    cm.get_curves = lambda x: cm._curves[x]
    cm._producer = SimpleNamespace(
        is_dynawo_model=lambda: False,
        has_reference_curves_path=lambda: True,
        get_sim_type=lambda: sim_type,
        get_zone=lambda: 0,
    )
    cm._working_dir = tmp_path
    dummy_sim = SimpleNamespace(
        success=True,
        time_exceeds=False,
        error=None,
        appicable=True,
        has_simulated_curves=True,
    )
    monkeypatch.setattr(
        cm,
        "_CurvesManager__obtain_curve",
        lambda *a, **k: (tmp_path, tmp_path, {"start_time": 1}, dummy_sim),
    )
    return cm


def test_has_required_curves_all(monkeypatch, tmp_path):
    cm = _manager_for_required_curves(
        monkeypatch, tmp_path, MODEL_VALIDATION_PPM, pd.DataFrame({"a": [1]})
    )

    res = cm.has_required_curves(["a"], "bm", "oc")

    assert res.availability == CurvesAvailability.ALL


def test_has_required_curves_model_validation_requires_reference(monkeypatch, tmp_path):
    cm = _manager_for_required_curves(monkeypatch, tmp_path, MODEL_VALIDATION_PPM, pd.DataFrame())

    res = cm.has_required_curves(["a"], "bm", "oc")

    assert res.availability == CurvesAvailability.NO_REFERENCE


def test_has_required_curves_performance_does_not_require_reference(monkeypatch, tmp_path):
    cm = _manager_for_required_curves(
        monkeypatch, tmp_path, ELECTRIC_PERFORMANCE_PPM, pd.DataFrame()
    )

    res = cm.has_required_curves(["a"], "bm", "oc")

    assert res.availability == CurvesAvailability.ALL
    assert cm.get_missed_curves("reference") == []


def test_a_test_without_reference_lists_no_missing_curve_of_the_test_before(monkeypatch, tmp_path):
    cm = _manager_for_required_curves(
        monkeypatch, tmp_path, MODEL_VALIDATION_PPM, pd.DataFrame({"b": [1]})
    )
    cm.has_required_curves(["a"], "bm", "oc1")
    assert cm.get_missed_curves("reference") == ["a"]

    cm._curves["reference"] = pd.DataFrame()
    res = cm.has_required_curves(["a"], "bm", "oc2")

    assert res.availability == CurvesAvailability.NO_REFERENCE
    assert cm.get_missed_curves("reference") == []


def test_a_test_whose_reference_is_not_checked_lists_no_missing_curve_of_the_test_before(
    monkeypatch, tmp_path
):
    cm = _manager_for_required_curves(
        monkeypatch, tmp_path, MODEL_VALIDATION_PPM, pd.DataFrame({"b": [1]})
    )
    cm.has_required_curves(["a"], "bm", "oc1")
    assert cm.get_missed_curves("reference") == ["a"]

    monkeypatch.setattr(cm, "_CurvesManager__has_reference_curves", lambda: False)
    cm.has_required_curves(["a"], "bm", "oc2")

    assert cm.get_missed_curves("reference") == []


def _manager_for_obtain_curve(tmp_path, sim_type, reference):
    cm = CurvesManager.__new__(CurvesManager)
    cm._working_dir = tmp_path
    cm._producer_name = "Producer"
    cm._pcs_name = "PCS"
    cm._reference_curves_path = tmp_path
    cm._curves = {"calculated": pd.DataFrame(), "reference": pd.DataFrame()}
    cm._before_filters_curves = {"calculated": pd.DataFrame(), "reference": pd.DataFrame()}
    cm._producer = SimpleNamespace(
        has_reference_curves_path=lambda: True,
        get_sim_type=lambda: sim_type,
    )
    cm._reference_curves_generator = SimpleNamespace(
        obtain_reference_curve=lambda *args: (30.0, reference)
    )
    forwarded_start_times = []

    def _obtain_simulated_curve(*args):
        forwarded_start_times.append(args[-1])
        return ".", {"start_time": 20.0}, None, pd.DataFrame({"time": [0.0]})

    cm._producer_curves_generator = SimpleNamespace(obtain_simulated_curve=_obtain_simulated_curve)
    return cm, forwarded_start_times


def test_obtain_curve_model_validation_aligns_simulation_with_reference(tmp_path):
    cm, forwarded_start_times = _manager_for_obtain_curve(
        tmp_path, MODEL_VALIDATION_PPM, pd.DataFrame({"time": [0.0]})
    )

    cm._CurvesManager__obtain_curve("bm", "oc")

    assert forwarded_start_times == [30.0]
    assert cm._reference_event_start_time == 30.0


def test_obtain_curve_performance_does_not_align_simulation_with_reference(tmp_path):
    cm, forwarded_start_times = _manager_for_obtain_curve(
        tmp_path, ELECTRIC_PERFORMANCE_PPM, pd.DataFrame({"time": [0.0]})
    )

    cm._CurvesManager__obtain_curve("bm", "oc")

    assert forwarded_start_times == [None]
    assert cm._reference_event_start_time is None
    assert not cm._curves["reference"].empty


def test_curves_of_the_producer_take_the_event_of_the_reference_curves(tmp_path):
    cm, _ = _manager_for_obtain_curve(
        tmp_path, MODEL_VALIDATION_PPM, pd.DataFrame({"time": [0.0]})
    )

    _, _, event_params, _ = cm._CurvesManager__obtain_curve("bm", "oc")

    assert event_params["start_time"] == 30.0
    assert cm._simulated_event_start_time == 20.0


def test_curves_of_the_producer_keep_their_event_when_the_reference_does_not_drive(tmp_path):
    cm, _ = _manager_for_obtain_curve(
        tmp_path, ELECTRIC_PERFORMANCE_PPM, pd.DataFrame({"time": [0.0]})
    )

    _, _, event_params, _ = cm._CurvesManager__obtain_curve("bm", "oc")

    assert event_params["start_time"] == 20.0


def _processed(tmp_path, producer: tuple, reference: tuple) -> CurvesManager:
    """The curves manager once it has compared the curves of the producer with the reference
    curves, each given as its event and its curves."""
    producer_event, producer_curves = producer
    reference_event, reference_curves = reference
    cm, _ = _manager_for_obtain_curve(tmp_path, MODEL_VALIDATION_PPM, reference_curves)
    cm._reference_curves_generator = SimpleNamespace(
        obtain_reference_curve=lambda *args: (reference_event, reference_curves.copy())
    )
    cm._producer_curves_generator = SimpleNamespace(
        obtain_simulated_curve=lambda *args: (
            ".",
            {"start_time": producer_event, "duration_time": 0.0},
            None,
            producer_curves.copy(),
        )
    )
    cm._windows = {}
    _, _, event_params, _ = cm._CurvesManager__obtain_curve("bm", "oc")
    cm.apply_signal_processing(tmp_path, event_params, False)
    return cm


def _voltage_step(t_event: float) -> pd.DataFrame:
    time = [step / 1000 for step in range(int((t_event + 3.0) * 1000) + 1)]
    return pd.DataFrame(
        {"time": time, "BusPDR_BUS_Voltage": [1.0 if t < t_event else 0.5 for t in time]}
    )


def test_curves_whose_events_differ_are_compared_at_the_aligned_event(tmp_path):
    """#874: the producer declares its event one second after the reference does."""
    cm = _processed(tmp_path, (3.0, _voltage_step(3.0)), (2.0, _voltage_step(2.0)))

    for window, voltage in (("before", 1.0), ("after", 0.5)):
        for curves in cm.get_curves_by_windows(window):
            assert not curves.empty
            assert curves["BusPDR_BUS_Voltage"].to_numpy() == pytest.approx(voltage, abs=1e-3)


def _record(t_start: float, t_event: float) -> pd.DataFrame:
    time = [t_start + step / 2000 for step in range(20001)]
    return pd.DataFrame(
        {"time": time, "BusPDR_BUS_Voltage": [1.0 if t < t_event else 0.5 for t in time]}
    )


@pytest.mark.parametrize(
    "producer_shift, reference_shift",
    [(60.0, 0.0), (3.3, 0.0), (0.0, 0.04152523220962223)],
)
def test_a_moved_record_is_compared_as_the_record_itself(
    tmp_path, producer_shift, reference_shift
):
    """#874: the record moved, as producer or reference curves. The time grid of the moved
    record and the rounding of the shift may leave its sample at the event a few femtoseconds
    before it, where the reference has it on the event."""
    producer_event = 5.0 + producer_shift
    reference_event = 5.0 + reference_shift
    (tmp_path / "moved").mkdir()
    cm = _processed(
        tmp_path / "moved",
        (producer_event, _record(producer_shift, producer_event)),
        (reference_event, _record(reference_shift, reference_event)),
    )
    (tmp_path / "itself").mkdir()
    itself = _processed(tmp_path / "itself", (5.0, _record(0.0, 5.0)), (5.0, _record(0.0, 5.0)))

    for window in ("before", "after"):
        calculated, reference = cm.get_curves_by_windows(window)
        expected, _ = itself.get_curves_by_windows(window)
        assert calculated["time"].to_numpy() == pytest.approx(reference["time"].to_numpy())
        assert calculated["time"].to_numpy() == pytest.approx(
            expected["time"].to_numpy() + reference_shift
        )
        for curves in (calculated, reference):
            assert curves["BusPDR_BUS_Voltage"].to_numpy() == pytest.approx(
                expected["BusPDR_BUS_Voltage"].to_numpy(), abs=1e-9
            )


@pytest.mark.parametrize("time_base", [0.0, 3.3, 31.99])
def test_the_indicators_read_the_event_where_the_filter_placed_it(tmp_path, time_base):
    """#874: a time base that leaves a sample of the common time grid a few picoseconds before
    the event. The filter gives that sample to the event, and so must the indicators, or they
    read the start of the response as the value before the event."""
    event = 5.0 + time_base
    cm = _processed(
        tmp_path, (event, _record(time_base, event)), (event, _record(time_base, event))
    )

    for curves in (cm.get_curves("calculated"), cm.get_curves("reference")):
        step = common.get_response_step(
            list(curves["time"]), list(curves["BusPDR_BUS_Voltage"]), event
        )
        assert step == pytest.approx(0.5, abs=1e-3)


def test_obtain_curve_performance_warns_when_reference_is_missing(tmp_path, caplog):
    cm, _ = _manager_for_obtain_curve(tmp_path, ELECTRIC_PERFORMANCE_PPM, pd.DataFrame())

    with caplog.at_level(logging.WARNING):
        cm._CurvesManager__obtain_curve("bm", "oc")

    assert "Test without reference curves" in caplog.text


def _manager_with_curves(zone: int) -> CurvesManager:
    cm = CurvesManager.__new__(CurvesManager)
    cm._producer = SimpleNamespace(get_zone=lambda: zone)
    cm._curves = {
        "calculated": pd.DataFrame(
            {
                "time": [0.0, 1.0],
                "BusPDR_BUS_Voltage": [1.0, 0.9],
                "Wind_Turbine_GEN_InjectedActiveCurrent": [0.5, 0.6],
            }
        ),
        "reference": pd.DataFrame(
            {
                "time": [0.0, 1.0],
                "BusPDR_BUS_Voltage": [1.0, 0.95],
            }
        ),
    }
    cm.get_curves = lambda x: cm._curves[x]
    return cm


def test_save_curves_zone1_renames_bus_columns(tmp_path):
    cm = _manager_with_curves(zone=1)

    cm._CurvesManager__save_curves(tmp_path)

    calculated = pd.read_csv(tmp_path / "curves_calculated.csv", sep=";")
    reference = pd.read_csv(tmp_path / "curves_reference.csv", sep=";")
    assert "InternalNode1_BUS_Voltage" in calculated.columns
    assert "BusPDR_BUS_Voltage" not in calculated.columns
    assert "Wind_Turbine_GEN_InjectedActiveCurrent" in calculated.columns
    assert "InternalNode1_BUS_Voltage" in reference.columns
    assert list(cm._curves["calculated"].columns)[1] == "BusPDR_BUS_Voltage"


def _manager_for_signal_processing(reference: pd.DataFrame) -> CurvesManager:
    time = [step / 1000 for step in range(4001)]
    calculated = pd.DataFrame(
        {
            "time": time,
            "BusPDR_BUS_Voltage": [1.0 if t < 2.0 else 0.5 for t in time],
        }
    )
    cm = CurvesManager.__new__(CurvesManager)
    cm._before_filters_curves = {"calculated": calculated, "reference": reference}
    cm._curves = {"calculated": pd.DataFrame(), "reference": reference}
    cm._windows = {}
    return cm


def test_apply_signal_processing_without_reference_filters_the_calculated_curves(tmp_path):
    cm = _manager_for_signal_processing(pd.DataFrame())

    cm.apply_signal_processing(tmp_path, {"start_time": 2.0, "duration_time": 1.0}, False)

    assert not cm.get_curves("calculated").empty
    assert "validate" in cm._windows["calculated"]
    assert cm._windows["reference"] == {}


def test_a_test_without_reference_drops_the_reference_windows_of_the_test_before(tmp_path):
    cm = _manager_for_signal_processing(pd.DataFrame())
    cm._windows = {"reference": {"validate": {"after": (2.0, 4.0)}}}

    cm.apply_signal_processing(tmp_path, {"start_time": 2.0, "duration_time": 1.0}, False)
    calculated, reference = cm.get_curves_by_windows("after")

    assert not calculated.empty
    assert reference.empty


def test_get_curves_by_windows_without_reference_returns_an_empty_reference():
    cm = CurvesManager.__new__(CurvesManager)
    cm._curves = {
        "calculated": pd.DataFrame({"time": [0.0, 1.0, 2.0], "BusPDR_BUS_Voltage": [1, 1, 1]}),
        "reference": pd.DataFrame(),
    }
    cm._windows = {"calculated": {"validate": {"during": (0.0, 2.0)}}, "reference": {}}

    calculated, reference = cm.get_curves_by_windows("during")

    assert not calculated.empty
    assert reference.empty


def test_save_curves_zone3_keeps_bus_columns(tmp_path):
    cm = _manager_with_curves(zone=3)

    cm._CurvesManager__save_curves(tmp_path)

    calculated = pd.read_csv(tmp_path / "curves_calculated.csv", sep=";")
    assert "BusPDR_BUS_Voltage" in calculated.columns
    assert "InternalNode1_BUS_Voltage" not in calculated.columns
