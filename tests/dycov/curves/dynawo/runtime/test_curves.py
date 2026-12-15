#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# (c) 2025 RTE
# Developed by Grupo AIA
#     marinjl@aia.es
#     omsg@aia.es
#     demiguelm@aia.es
#
"""Tests for the post-processing of the curves Dynawo writes into the curves the tool compares."""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from dycov.curves.dynawo.runtime import _curves as curves_module
from dycov.curves.dynawo.runtime._curves import (
    ABS_TOLERANCE_FACTOR,
    VOLTAGE_DIP_THRESHOLD,
    _get_magnitude_controlled_by_avr,
    _get_modulus,
    _get_node2_curves,
    _get_node2_powers,
    build_output_curves,
    convert_columns,
    create_curves,
    report_unserved_requests,
    translate_curves,
)

_PDR_TRANSLATIONS = {
    "BusPDR_BUS_Voltage": ["BusPDR_BUS_Voltage"],
    "BusPDR_BUS_ActivePower": ["BusPDR_BUS_ActivePower"],
    "BusPDR_BUS_ReactivePower": ["BusPDR_BUS_ReactivePower"],
}

_TERMINAL_POWER_REQUEST = {
    "Gen_injector_PInjPu": ["Gen_GEN_ActivePowerNode2"],
    "Gen_GEN_ActivePowerNode2": 1,
    "Gen_injector_QInjPu": ["Gen_GEN_ReactivePowerNode2"],
    "Gen_GEN_ReactivePowerNode2": 1,
}

_TERMINAL_AMPLITUDE_REQUEST = {
    "Gen_injector_UPu": ["Gen_GEN_VoltageNode2"],
    "Gen_GEN_VoltageNode2": 1,
}

_TERMINAL_COMPONENTS_REQUEST = {
    "Gen_injector_terminal_V_re": ["Gen_GEN_VoltageNode2Re"],
    "Gen_GEN_VoltageNode2Re": 1,
    "Gen_injector_terminal_V_im": ["Gen_GEN_VoltageNode2Im"],
    "Gen_GEN_VoltageNode2Im": 1,
}


class DummyGenerator:
    def __init__(
        self, id_, use_voltage_droop=False, voltage_droop=0.0, s_nom=100.0, unit_base=False
    ):
        self.id = id_
        self.use_voltage_droop = use_voltage_droop
        self.voltage_droop = voltage_droop
        self.s_nom = s_nom
        self.powers_in_unit_base = unit_base


class RecordingLogger:
    def __init__(self):
        self.messages = []

    def warning(self, message):
        self.messages.append(message)


@pytest.fixture
def recorded_warnings(monkeypatch):
    logger = RecordingLogger()
    monkeypatch.setattr(curves_module.dycov_logging, "get_logger", lambda name: logger)
    return logger.messages


def _injector_terminal_curves(voltage_request: dict, voltage_columns: dict) -> dict:
    """The InternalNode2 curves the tool emits for a unit whose terminal voltage Dynawo writes in
    the columns given, asked for as the request declares."""
    df_curves_imported = pd.DataFrame(
        {
            "time": [0.0, 1.0],
            "Gen_injector_PInjPu": [0.5, 0.25],
            "Gen_injector_QInjPu": [0.25, -0.1],
            **voltage_columns,
        }
    )
    df_curves = translate_curves(
        {**_TERMINAL_POWER_REQUEST, **voltage_request}, df_curves_imported
    )

    curves_dict = {}
    _get_node2_curves(100.0, 100.0, [DummyGenerator("Gen")], df_curves, curves_dict)
    return curves_dict


# ---------------------------------------------------------------------------
# Curve creation
# ---------------------------------------------------------------------------


def test_create_curves_raises_on_a_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        create_curves(_PDR_TRANSLATIONS, tmp_path / "missing.csv", [], 1.0, 1.0)


def test_create_curves_raises_on_a_file_without_time(recorded_warnings, tmp_path):
    malformed_file = tmp_path / "malformed.csv"
    malformed_file.write_text("not,a,valid,csv\n1,2,3\n")

    with pytest.raises(KeyError, match="time"):
        create_curves(_PDR_TRANSLATIONS, malformed_file, [], 1.0, 1.0)


def test_create_curves_divides_the_pdr_powers_by_the_pdr_voltage(monkeypatch, tmp_path):
    input_file = tmp_path / "curves.csv"
    input_file.write_text("time;\n0.0;\n1.0;\n2.0;\n")
    translated = pd.DataFrame(
        {
            "Measurements_BUS_Voltage": [1.0, 0.5, 1.0],
            "Measurements_BUS_ActivePower": [0.5, 0.5, 0.5],
            "Measurements_BUS_ReactivePower": [0.3, 0.3, 0.3],
        }
    )
    monkeypatch.setattr(curves_module, "translate_curves", lambda *args: translated)

    result = create_curves({}, input_file, [], 100.0, 100.0)

    assert result["time"].tolist() == [0.0, 1.0, 2.0]
    assert result["BusPDR_BUS_ActiveCurrent"].tolist() == pytest.approx([0.5, 1.0, 0.5])
    assert result["BusPDR_BUS_ReactiveCurrent"].tolist() == pytest.approx([0.3, 0.6, 0.3])


def test_convert_columns_emits_the_amplitude_of_a_complex_curve():
    df_curves = pd.DataFrame({"SomeComplex": np.array([3 + 4j, 5 + 12j], dtype=np.complex128)})
    curves_dict = {}

    convert_columns(df_curves, curves_dict)

    assert curves_dict["SomeComplex"] == pytest.approx([5.0, 13.0])


def test_convert_columns_keeps_the_frequency_in_per_unit():
    df_curves = pd.DataFrame({"Wind_Turbine_GEN_NetworkFrequencyPu": [1.0, 0.99]})
    curves_dict = {}

    convert_columns(df_curves, curves_dict)

    assert curves_dict["Wind_Turbine_GEN_NetworkFrequencyPu"] == [1.0, 0.99]


# ---------------------------------------------------------------------------
# Translation of the Dynawo columns
# ---------------------------------------------------------------------------


def test_translate_curves_applies_the_sign_of_each_part_of_a_complex_curve():
    df_curves_imported = pd.DataFrame(
        {"time": [0.0, 1.0, 2.0], "x_re": [1.0, 2.0, 3.0], "x_im": [4.0, 5.0, 6.0]}
    )
    variable_translations = {
        "x_re": ["translated_testRe"],
        "translated_testRe": -1,
        "x_im": ["translated_testIm"],
        "translated_testIm": 2,
    }

    result = translate_curves(variable_translations, df_curves_imported)["translated_test"]

    complex_result = np.array(result.tolist(), dtype=np.complex128)
    assert complex_result.real == pytest.approx([-1.0, -2.0, -3.0])
    assert complex_result.imag == pytest.approx([8.0, 10.0, 12.0])


def test_translate_curves_joins_two_parts_whatever_the_dynawo_variables_they_come_from():
    """#813: the droop converter gives the voltage at Node2 on the d and q axes of its converter,
    which are no `_re` and `_im` variables."""
    df_curves_imported = pd.DataFrame(
        {
            "time": [0.0, 1.0],
            "Bess_converter_udFilterPu": [0.6, 0.3],
            "Bess_converter_uqFilterPu": [0.8, 0.4],
        }
    )
    variable_translations = {
        "Bess_converter_udFilterPu": ["Bess_GEN_VoltageNode2Re"],
        "Bess_GEN_VoltageNode2Re": 1,
        "Bess_converter_uqFilterPu": ["Bess_GEN_VoltageNode2Im"],
        "Bess_GEN_VoltageNode2Im": 1,
    }

    result_df = translate_curves(variable_translations, df_curves_imported)

    assert list(result_df.columns) == ["time", "Bess_GEN_VoltageNode2"]
    assert result_df["Bess_GEN_VoltageNode2"].tolist() == pytest.approx(
        [complex(0.6, 0.8), complex(0.3, 0.4)]
    )


def test_translate_curves_skips_the_columns_dynawo_did_not_write():
    df_curves_imported = pd.DataFrame(
        {"time": [0.0, 1.0, 2.0], "existing_column": [1.0, 2.0, 3.0]}
    )
    variable_translations = {
        "existing_column": ["translated_existing"],
        "missing_column_re": ["missing_translated_Re"],
        "missing_column_im": ["missing_translated_Im"],
        "translated_existing": 1,
    }

    result_df = translate_curves(variable_translations, df_curves_imported)

    assert list(result_df.columns) == ["time", "translated_existing"]
    assert result_df["translated_existing"].tolist() == pytest.approx([1.0, 2.0, 3.0])


def test_translate_curves_names_a_complex_curve_after_its_components():
    df_curves_imported = pd.DataFrame(
        {
            "time": [0.0, 1.0],
            "Gen_injector_terminal_V_re": [0.6, 0.3],
            "Gen_injector_terminal_V_im": [0.8, -0.4],
        }
    )

    result_df = translate_curves(_TERMINAL_COMPONENTS_REQUEST, df_curves_imported)

    assert list(result_df.columns) == ["time", "Gen_GEN_VoltageNode2"]
    assert result_df["Gen_GEN_VoltageNode2"].tolist() == pytest.approx(
        [complex(0.6, 0.8), complex(0.3, -0.4)]
    )


# ---------------------------------------------------------------------------
# Magnitude controlled by the AVR
# ---------------------------------------------------------------------------


def test_get_magnitude_controlled_by_avr_takes_or_composes_the_magnitude():
    generators = [
        DummyGenerator("GEN1", use_voltage_droop=True, voltage_droop=0.1),
        DummyGenerator("GEN2", use_voltage_droop=True, voltage_droop=0.1),
        DummyGenerator("GEN3", use_voltage_droop=True, voltage_droop=0.1),
    ]
    df_curves = pd.DataFrame(
        {
            "GEN1_GEN_MagnitudeControlledByAVRPu": [0.1, 0.2, 0.3],
            "GEN2_GEN_MagnitudeControlledByAVRPu": [0.4, 0.5, 0.6],
            "GEN3_GEN_MagnitudeControlledByAVRUPu": [0.2, 0.3, 0.4],
            "GEN3_GEN_MagnitudeControlledByAVRQPu": [0.2, 0.1, 0.2],
            "OtherColumn": [1.0, 2.0, 3.0],
        }
    )
    curves_dict = {}

    _get_magnitude_controlled_by_avr(generators, df_curves, curves_dict)

    assert curves_dict["GEN1_GEN_MagnitudeControlledByAVRPu"] == [0.1, 0.2, 0.3]
    assert curves_dict["GEN2_GEN_MagnitudeControlledByAVRPu"] == [0.4, 0.5, 0.6]
    assert curves_dict["GEN3_GEN_MagnitudeControlledByAVRPu"] == pytest.approx([0.22, 0.31, 0.42])
    assert list(df_curves.columns) == ["OtherColumn"]


def test_get_magnitude_controlled_by_avr_without_generators():
    df_curves = pd.DataFrame({"OtherColumn1": [1.0, 2.0, 3.0], "OtherColumn2": [4.0, 5.0, 6.0]})
    original_df = df_curves.copy()
    curves_dict = {}

    _get_magnitude_controlled_by_avr([], df_curves, curves_dict)

    assert curves_dict == {}
    assert df_curves.equals(original_df)


# ---------------------------------------------------------------------------
# Injector terminal
# ---------------------------------------------------------------------------


def test_get_modulus_correct_calculation():
    result = _get_modulus([complex(3, 4), complex(5, 12)])

    assert result == [5.0, 13.0]


def test_injector_terminal_currents_divided_by_terminal_voltage():
    df_curves = pd.DataFrame(
        {
            "GEN1_GEN_VoltageNode2": [complex(0.8, 0.6), complex(0.5, 0.0)],
            "GEN1_GEN_ActivePowerNode2": [0.5, 1.0],
            "GEN1_GEN_ReactivePowerNode2": [0.25, 0.5],
        }
    )
    curves_dict = {}

    _get_node2_curves(90.0, 45.0, [DummyGenerator("GEN1")], df_curves, curves_dict)

    assert curves_dict["GEN1_GEN_VoltageNode2"] == pytest.approx([1.0, 0.5])
    assert curves_dict["GEN1_GEN_ActiveCurrentNode2"] == pytest.approx([1.0, 4.0])
    assert curves_dict["GEN1_GEN_ReactiveCurrentNode2"] == pytest.approx([0.5, 2.0])
    assert df_curves.columns.empty


def test_the_powers_at_node2_come_from_its_voltage_and_current_when_the_model_gives_none():
    df_curves = pd.DataFrame(
        {
            "GEN1_GEN_VoltageNode2": [complex(1.0, 0.0), complex(0.0, 0.5)],
            "GEN1_GEN_CurrentNode2": [complex(0.5, -0.2), complex(0.4, 0.2)],
        }
    )

    _get_node2_powers([DummyGenerator("GEN1")], df_curves)

    assert list(df_curves["GEN1_GEN_ActivePowerNode2"]) == pytest.approx([0.5, 0.1])
    assert list(df_curves["GEN1_GEN_ReactivePowerNode2"]) == pytest.approx([0.2, 0.2])
    assert "GEN1_GEN_CurrentNode2" not in df_curves.columns


def test_the_powers_at_node2_a_model_gives_are_kept():
    df_curves = pd.DataFrame(
        {
            "GEN1_GEN_VoltageNode2": [complex(1.0, 0.0)],
            "GEN1_GEN_ActivePowerNode2": [0.7],
        }
    )

    _get_node2_powers([DummyGenerator("GEN1")], df_curves)

    assert list(df_curves["GEN1_GEN_ActivePowerNode2"]) == pytest.approx([0.7])
    assert "GEN1_GEN_ReactivePowerNode2" not in df_curves.columns


def test_the_injector_currents_are_emitted_under_their_own_name():
    df_curves = pd.DataFrame(
        {
            "GEN1_GEN_VoltageNode2": [complex(1.0, 0.0)],
            "GEN1_GEN_ActivePowerNode2": [1.0],
            "GEN1_GEN_ReactivePowerNode2": [0.5],
        }
    )
    curves_dict = {}

    _get_node2_curves(100.0, 100.0, [DummyGenerator("GEN1")], df_curves, curves_dict)

    assert "GEN1_GEN_ActiveCurrentNode2" in curves_dict
    assert "GEN1_GEN_ReactiveCurrentNode2" in curves_dict
    assert "GEN1_GEN_ActivePowerNode2" not in curves_dict
    assert "GEN1_GEN_ReactivePowerNode2" not in curves_dict


def test_the_currents_at_node2_are_zero_where_its_voltage_is_within_the_tolerance_of_a_dip():
    df_curves = pd.DataFrame(
        {
            "GEN1_GEN_VoltageNode2": [
                0j,
                complex(1e-4, 0.0),
                complex(2e-4, 0.0),
                complex(3e-4, 0.0),
                1 + 0j,
            ],
            "GEN1_GEN_ActivePowerNode2": [1.0, 1e-4, 2e-4, 3e-4, 1.0],
            "GEN1_GEN_ReactivePowerNode2": [0.5, 5e-5, 1e-4, 1.5e-4, 0.5],
        }
    )
    curves_dict = {}

    _get_node2_curves(100.0, 100.0, [DummyGenerator("GEN1")], df_curves, curves_dict)

    assert curves_dict["GEN1_GEN_ActiveCurrentNode2"] == pytest.approx([0.0, 0.0, 0.0, 1.0, 1.0])
    assert curves_dict["GEN1_GEN_ReactiveCurrentNode2"] == pytest.approx([0.0, 0.0, 0.0, 0.5, 0.5])


def test_injector_terminal_curves_skip_a_unit_without_all_its_terminal_curves():
    df_curves = pd.DataFrame(
        {
            "GEN1_GEN_VoltageNode2": [1.0],
            "GEN1_GEN_ActivePowerNode2": [1.0],
        }
    )
    curves_dict = {}

    _get_node2_curves(100.0, 100.0, [DummyGenerator("GEN1")], df_curves, curves_dict)

    assert curves_dict == {}
    assert list(df_curves.columns) == [
        "GEN1_GEN_VoltageNode2",
        "GEN1_GEN_ActivePowerNode2",
    ]


def test_the_injector_currents_divide_by_the_amplitude_dynawo_publishes():
    """#555: an amplitude is read as it is, without the sign conventions of components the
    model does not publish."""
    curves = _injector_terminal_curves(
        _TERMINAL_AMPLITUDE_REQUEST, {"Gen_injector_UPu": [1.0, 0.5]}
    )

    assert curves["Gen_GEN_VoltageNode2"] == pytest.approx([1.0, 0.5])
    assert curves["Gen_GEN_ActiveCurrentNode2"] == pytest.approx([0.5, 0.5])
    assert curves["Gen_GEN_ReactiveCurrentNode2"] == pytest.approx([0.25, -0.2])


def test_the_injector_curves_are_the_same_from_the_amplitude_or_from_the_components():
    """#555: a model declares the voltage at InternalNode2 in either form, and the curves the
    tool emits do not depend on which."""
    from_amplitude = _injector_terminal_curves(
        _TERMINAL_AMPLITUDE_REQUEST, {"Gen_injector_UPu": [1.0, 0.5]}
    )
    from_components = _injector_terminal_curves(
        _TERMINAL_COMPONENTS_REQUEST,
        {"Gen_injector_terminal_V_re": [0.6, 0.3], "Gen_injector_terminal_V_im": [0.8, -0.4]},
    )

    assert from_components.keys() == from_amplitude.keys()
    assert pd.DataFrame(from_components).to_numpy() == pytest.approx(
        pd.DataFrame(from_amplitude).to_numpy()
    )


_FILTER_CAPACITOR_REQUEST = {
    "Bess_converter_PFilterPu": [
        "Bess_GEN_ActivePowerNode2",
        "Bess_GEN_ActivePowerControlledNode",
    ],
    "Bess_GEN_ActivePowerNode2": 1,
    "Bess_GEN_ActivePowerControlledNode": 1,
    "Bess_converter_QFilterPu": [
        "Bess_GEN_ReactivePowerNode2",
        "Bess_GEN_ReactivePowerControlledNode",
    ],
    "Bess_GEN_ReactivePowerNode2": 1,
    "Bess_GEN_ReactivePowerControlledNode": 1,
    "Bess_converter_udFilterPu": ["Bess_GEN_VoltageNode2Re"],
    "Bess_GEN_VoltageNode2Re": 1,
    "Bess_converter_uqFilterPu": ["Bess_GEN_VoltageNode2Im"],
    "Bess_GEN_VoltageNode2Im": 1,
}


def _filter_capacitor_curves(unit_base: bool) -> pd.DataFrame:
    """The curves of a unit of 50 MVA whose model, as the droop Grid Forming converter of Dynawo,
    gives Node2 at its filter capacitor: the powers in the base of the unit and the voltage on
    the d and q axes of the converter."""
    df_curves_imported = pd.DataFrame(
        {
            "time": [0.0, 1.0],
            "Measurements_measurements_UPu": [1.0, 1e-4],
            "Measurements_measurements_PPu": [0.25, 0.0],
            "Measurements_measurements_QPu": [0.0, 5e-5],
            "Bess_converter_PFilterPu": [0.5, 0.1],
            "Bess_converter_QFilterPu": [0.1, 0.5],
            "Bess_converter_udFilterPu": [0.6, 0.3],
            "Bess_converter_uqFilterPu": [0.8, 0.4],
        }
    )
    df_curves = translate_curves(
        {
            "Measurements_measurements_UPu": ["Measurements_BUS_Voltage"],
            "Measurements_BUS_Voltage": 1,
            "Measurements_measurements_PPu": ["Measurements_BUS_ActivePower"],
            "Measurements_BUS_ActivePower": 1,
            "Measurements_measurements_QPu": ["Measurements_BUS_ReactivePower"],
            "Measurements_BUS_ReactivePower": 1,
            **_FILTER_CAPACITOR_REQUEST,
        },
        df_curves_imported,
    )
    generators = [DummyGenerator("Bess", s_nom=50.0, unit_base=unit_base)]
    return build_output_curves(df_curves, df_curves_imported, generators, 50.0, 100.0)


def test_the_voltage_a_model_gives_on_two_axes_is_their_modulus_at_node2():
    """#813: the d and q axes of the converter are not those of the grid, but their modulus is
    the voltage at Node2 all the same."""
    curves = _filter_capacitor_curves(unit_base=True)

    assert list(curves["Bess_GEN_VoltageNode2"]) == pytest.approx([1.0, 0.5])
    assert not any(column.startswith("Bess_GEN_VoltageNode2R") for column in curves.columns)


def test_the_powers_a_model_gives_in_the_base_of_its_unit_are_not_rebased_twice():
    """#813: the curves of Zone 1 are in the base of the unit, which these powers already are."""
    curves = _filter_capacitor_curves(unit_base=True)

    assert list(curves["Bess_GEN_ActivePowerControlledNode"]) == pytest.approx([0.5, 0.1])
    assert list(curves["Bess_GEN_ReactivePowerControlledNode"]) == pytest.approx([0.1, 0.5])
    assert list(curves["Bess_GEN_ActiveCurrentNode2"]) == pytest.approx([0.5, 0.2])
    assert list(curves["Bess_GEN_ReactiveCurrentNode2"]) == pytest.approx([0.1, 1.0])


def test_the_powers_a_model_gives_in_snref_are_rebased_to_the_unit():
    curves = _filter_capacitor_curves(unit_base=False)

    assert list(curves["Bess_GEN_ActivePowerControlledNode"]) == pytest.approx([1.0, 0.2])
    assert list(curves["Bess_GEN_ActiveCurrentNode2"]) == pytest.approx([1.0, 0.4])


def test_the_currents_at_node2_still_show_the_unit_when_internal_node1_drops_to_zero():
    """#813: a bolted fault at InternalNode1 takes its voltage to about zero, where its currents
    say nothing, while those of Node2, behind the transformer, still show what the unit gives."""
    curves = _filter_capacitor_curves(unit_base=True)

    assert curves["BusPDR_BUS_ReactiveCurrent"].iloc[1] == 0.0
    assert curves["Bess_GEN_ReactiveCurrentNode2"].iloc[1] == pytest.approx(1.0)


def test_the_currents_of_a_unit_without_a_transformer_vanish_with_those_of_its_bus():
    """#916: a bolted fault at the connection point takes the terminal of a unit that has no
    transformer to the noise of the six decimals Dynawo writes, whose quotient is no current."""
    df_curves_imported = pd.DataFrame(
        {
            "time": [0.0, 1.0],
            "Measurements_measurements_UPu": [1.0, 6e-6],
            "Measurements_measurements_PPu": [-0.0225, -1e-6],
            "Measurements_measurements_QPu": [0.0, 2e-6],
            "Bess_gfm_measurements_PPuSnRef": [0.0225, 1e-6],
            "Bess_gfm_measurements_QPuSnRef": [0.0, -2e-6],
            "Bess_gfm_measurements_UPu": [1.0, 6e-6],
        }
    )
    df_curves = translate_curves(
        {
            "Measurements_measurements_UPu": ["Measurements_BUS_Voltage"],
            "Measurements_BUS_Voltage": 1,
            "Measurements_measurements_PPu": ["Measurements_BUS_ActivePower"],
            "Measurements_BUS_ActivePower": 1,
            "Measurements_measurements_QPu": ["Measurements_BUS_ReactivePower"],
            "Measurements_BUS_ReactivePower": 1,
            "Bess_gfm_measurements_PPuSnRef": ["Bess_GEN_ActivePowerNode2"],
            "Bess_GEN_ActivePowerNode2": 1,
            "Bess_gfm_measurements_QPuSnRef": ["Bess_GEN_ReactivePowerNode2"],
            "Bess_GEN_ReactivePowerNode2": 1,
            "Bess_gfm_measurements_UPu": ["Bess_GEN_VoltageNode2"],
            "Bess_GEN_VoltageNode2": 1,
        },
        df_curves_imported,
    )
    generators = [DummyGenerator("Bess", s_nom=2.25)]

    curves = build_output_curves(df_curves, df_curves_imported, generators, 2.25, 100.0)

    for current in ("ActiveCurrent", "ReactiveCurrent"):
        assert curves[f"BusPDR_BUS_{current}"].iloc[1] == 0.0
        assert curves[f"Bess_GEN_{current}Node2"].iloc[1] == 0.0
    assert curves["Bess_GEN_ActiveCurrentNode2"].iloc[0] == pytest.approx(1.0)


def test_voltage_guard_matches_documented_value():
    assert ABS_TOLERANCE_FACTOR * VOLTAGE_DIP_THRESHOLD == pytest.approx(2e-4)


# ---------------------------------------------------------------------------
# Unserved requests
# ---------------------------------------------------------------------------


def test_a_request_dynawo_did_not_serve_is_warned_with_the_curves_it_feeds(recorded_warnings):
    variable_translations = {
        "Main_Xfmr_transformer_tap": ["Main_Xfmr_XFMR_Tap"],
        "Main_Xfmr_XFMR_Tap": 1,
    }
    df_curves_imported = pd.DataFrame({"time": [0.0, 1.0]})

    report_unserved_requests(variable_translations, df_curves_imported)

    assert recorded_warnings == [
        "Dynawo did not provide the requested curves: "
        "Main_Xfmr_transformer_tap (Main_Xfmr_XFMR_Tap)"
    ]


def test_every_unserved_request_is_named_in_a_single_warning(recorded_warnings):
    variable_translations = {
        "InfiniteBus_infiniteBus_omegaRefPu": ["InfiniteBus_BUS_NetworkFrequencyPu"],
        "Main_Xfmr_transformer_tap": ["Main_Xfmr_XFMR_Tap"],
    }
    df_curves_imported = pd.DataFrame({"time": [0.0, 1.0]})

    report_unserved_requests(variable_translations, df_curves_imported)

    assert recorded_warnings == [
        "Dynawo did not provide the requested curves: "
        "InfiniteBus_infiniteBus_omegaRefPu (InfiniteBus_BUS_NetworkFrequencyPu), "
        "Main_Xfmr_transformer_tap (Main_Xfmr_XFMR_Tap)"
    ]


def test_a_served_request_is_not_warned_about(recorded_warnings):
    variable_translations = {
        "Measurements_measurements_UPu": ["BusPDR_BUS_Voltage"],
        "BusPDR_BUS_Voltage": 1,
    }
    df_curves_imported = pd.DataFrame(
        {"time": [0.0, 1.0], "Measurements_measurements_UPu": [1.0, 1.0]}
    )

    report_unserved_requests(variable_translations, df_curves_imported)

    assert recorded_warnings == []


def test_a_sign_convention_entry_is_not_taken_for_a_request(recorded_warnings):
    variable_translations = {"BusPDR_BUS_Voltage": 1, "BusPDR_BUS_ActivePower": -1}
    df_curves_imported = pd.DataFrame({"time": [0.0, 1.0]})

    report_unserved_requests(variable_translations, df_curves_imported)

    assert recorded_warnings == []


def test_create_curves_reports_the_requests_dynawo_did_not_serve(
    monkeypatch, recorded_warnings, tmp_path
):
    input_file = tmp_path / "curves.csv"
    input_file.write_text("time;Measurements_measurements_UPu\n0.0;1.0\n1.0;1.0\n")
    variable_translations = {
        "Measurements_measurements_UPu": ["BusPDR_BUS_Voltage"],
        "BusPDR_BUS_Voltage": 1,
        "Main_Xfmr_transformer_tap": ["Main_Xfmr_XFMR_Tap"],
    }
    monkeypatch.setattr(
        curves_module, "build_output_curves", lambda *args, **kwargs: pd.DataFrame()
    )

    create_curves(variable_translations, input_file, [], 100.0, 100.0)

    assert recorded_warnings == [
        "Dynawo did not provide the requested curves: "
        "Main_Xfmr_transformer_tap (Main_Xfmr_XFMR_Tap)"
    ]


# ---------------------------------------------------------------------------
# Divergence
# ---------------------------------------------------------------------------


_PRODUCER_UNITS = [DummyGenerator("Wind_Turbine"), DummyGenerator("Synch_Gen")]


def _diverging(column: str, value: float) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "time": [0.0, 1.0, 2.0],
            "BusPDR_BUS_Voltage": [1.0, 1.0, 1.0],
            column: [0.5, 0.5, value],
        }
    )


@pytest.mark.parametrize(
    "column, value",
    [
        ("BusPDR_BUS_Voltage", 4.2e6),
        ("Wind_Turbine_GEN_VoltageNode2", -11.0),
        ("BusPDR_BUS_ReactivePower", 1.8e21),
        ("Wind_Turbine_GEN_ActiveCurrentNode2", 101.0),
        ("BusPDR_BUS_ActivePower", float("nan")),
        ("Wind_Turbine_GEN_MagnitudeControlledByAVRPu", float("inf")),
    ],
)
def test_a_magnitude_of_the_producer_beyond_its_limit_has_diverged(column, value):
    divergence = curves_module.find_divergence(
        _diverging(column, value), _PRODUCER_UNITS, 10.0, 100.0
    )

    assert divergence is not None and column in divergence


@pytest.mark.parametrize(
    "column, value",
    [
        ("BusPDR_BUS_Voltage", 2.0e3),
        ("BusPDR_BUS_ReactivePower", 1.4e8),
        ("Wind_Turbine_GEN_ActiveCurrentNode2", float("nan")),
    ],
)
def test_a_divergence_the_curve_recovers_from_has_diverged(column, value):
    curves = pd.DataFrame(
        {
            "time": [0.0, 1.0, 2.0],
            "BusPDR_BUS_Voltage": [1.0, 1.0, 1.0],
            column: [0.5, value, 0.5],
        }
    )

    divergence = curves_module.find_divergence(curves, _PRODUCER_UNITS, 10.0, 100.0)

    assert divergence is not None and column in divergence


@pytest.mark.parametrize(
    "column, value",
    [
        ("SyncCompensator_GEN_TSO_ActivePower", 1.0e4),
        ("SyncCompensator_GEN_ActivePower", 1.0e4),
        ("SyncCompensator_GEN_TSO_FrequencyHz", 50.0),
        ("Load_eq_LOAD_ActivePower", 3.0e3),
        ("Main_load_LOAD_TSO_ReactivePower", float("nan")),
        ("Wind_Turbine_GEN_ActivePowerSetpointPu", 1.0e20),
        ("Main_Xfmr_XFMR_Tap", 33.0),
        ("Synch_Gen_GEN_InternalAngle", 400.0),
        ("Wind_Turbine_GEN_ActiveCurrentNode2", 99.0),
        ("BusPDR_BUS_Voltage", 9.5),
        ("Measurements_BUS_ReactivePower", 110.0),
    ],
)
def test_a_magnitude_of_the_network_that_may_be_large_or_stays_within_its_limit_has_not(
    column, value
):
    """#675: the loads of the network are not in the base of the producer, and the load of a
    load-shedding test reaches thousands of pu; nor are the measurements at the PDR, in the
    base of the network, which a producer of 2.7 GVA brings past 100 pu."""
    assert (
        curves_module.find_divergence(_diverging(column, value), _PRODUCER_UNITS, 10.0, 100.0)
        is None
    )


@pytest.mark.parametrize(
    "unit, column, value, diverged",
    [
        ("Synch_Gen_HighVoltage", "Synch_Gen_HighVoltage_GEN_InternalAngle", 3.14, False),
        ("PV_Array_Power", "PV_Array_Power_GEN_NetworkFrequencyPu", 1.0, False),
        ("Setpoint_WT", "Setpoint_WT_GEN_VoltageNode2", 4.2e6, True),
    ],
    ids=["angle of a unit named Voltage", "frequency of a unit named Power", "named Setpoint"],
)
def test_the_id_of_a_unit_does_not_decide_what_is_bounded(unit, column, value, diverged):
    """#675: the producer names its units, and the topology check only asks the id to hold the
    kind of the unit."""
    divergence = curves_module.find_divergence(
        _diverging(column, value), [DummyGenerator(unit)], 3.0, 0.5
    )

    assert (divergence is not None) is diverged


def test_the_limits_of_a_divergence_are_those_given():
    curves = _diverging("BusPDR_BUS_ActivePower", 3.0)

    assert curves_module.find_divergence(curves, _PRODUCER_UNITS, 10.0, 2.0) is not None
    assert curves_module.find_divergence(curves, _PRODUCER_UNITS, 10.0, 5.0) is None


def _read(monkeypatch, curves, zone=0, limits=None):
    """Reads curves that create_curves gives as the given ones, under the given limits."""
    from dycov.curves.dynawo.runtime.run_types import DynawoRunInputs

    read_from = []

    def create(variable_translations, curves_file, generators, s_nom, s_nref):
        read_from.append(curves_file)
        return curves

    monkeypatch.setattr(curves_module, "create_curves", create)
    if limits:
        config_type = type(curves_module.config)
        get_float = config_type.get_float
        monkeypatch.setattr(
            config_type,
            "get_float",
            lambda self, section, key, default=None: (
                limits[key] if key in limits else get_float(self, section, key, default)
            ),
        )
    run = DynawoRunInputs(
        pcs_name="PCS",
        launcher_dwo=Path("dynawo.sh"),
        curves_dict={},
        generators=_PRODUCER_UNITS,
        s_nom=100.0,
        s_nref=100.0,
        zone=zone,
    )
    simulated = curves_module.read_simulated_curves(run, Path("outputs/curves/curves.csv"))
    assert read_from == [Path("outputs/curves/curves.csv")]
    return simulated


def test_the_curves_of_a_simulation_within_their_limits_are_read_as_they_are(monkeypatch):
    curves = pd.DataFrame({"time": [0.0, 1.0], "BusPDR_BUS_Voltage": [1.0, 0.9]})

    simulated = _read(monkeypatch, curves)

    assert simulated.curves is curves
    assert simulated.divergence is None


def test_the_curves_of_a_simulation_tell_what_diverged(monkeypatch):
    """#675: Dynawo stops on NaN or inf, not on a voltage of 4.2e6 pu."""
    curves = pd.DataFrame({"time": [0.0, 1.0], "BusPDR_BUS_Voltage": [1.0, 4.2e6]})

    simulated = _read(monkeypatch, curves)

    assert simulated.divergence == "BusPDR_BUS_Voltage reached 4.2e+06 pu, beyond 10 pu"


@pytest.mark.parametrize(
    "limits, curve, reached",
    [
        (
            {"divergence_voltage_limit": 0.95, "divergence_power_limit": 50.0},
            "BusPDR_BUS_Voltage",
            "beyond 0.95 pu",
        ),
        (
            {"divergence_voltage_limit": 5.0, "divergence_power_limit": 0.8},
            "BusPDR_BUS_ActivePower",
            "beyond 0.8 pu",
        ),
    ],
    ids=["voltage", "power"],
)
def test_the_limits_of_a_divergence_come_from_the_configuration(
    monkeypatch, limits, curve, reached
):
    curves = pd.DataFrame({"time": [0.0, 1.0], curve: [0.7, 0.99]})

    simulated = _read(monkeypatch, curves, limits=limits)

    assert simulated.divergence == f"{curve} reached 0.99 pu, {reached}"


def test_a_divergence_in_zone_1_names_the_bus_as_the_outputs_do(monkeypatch):
    """#275: PDR is the real connection point; the Zone 1 outputs call this bus InternalNode1."""
    curves = pd.DataFrame({"time": [0.0, 1.0], "BusPDR_BUS_Voltage": [1.0, 2.0e3]})

    simulated = _read(monkeypatch, curves, zone=1)

    assert simulated.divergence == "InternalNode1_BUS_Voltage reached 2e+03 pu, beyond 10 pu"
