#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# (c) 2026 RTE
# Developed by Grupo AIA
#     marinjl@aia.es
#     omsg@aia.es
#     demiguelm@aia.es
#
"""The tests a fiche is made of, under the base revision 20240215.

A revision may add or remove an operating condition, and it writes the new list in its
own delta. These are the lists of the base.
"""

import pytest

from dycov.configuration.cfg import config


@pytest.mark.parametrize(
    "technology, benchmark, cases",
    [
        ("SM", "PCS_RTE-I7.GridVoltageSwell", ["QMax", "QMin"]),
        ("PPM", "PCS_RTE-I7.GridVoltageSwell", ["QMax", "QMin"]),
        (
            "BESS",
            "PCS_RTE-I7.GridVoltageSwell",
            ["QMaxInjection", "QMinInjection", "QMaxConsumption", "QMinConsumption"],
        ),
    ],
)
def test_the_overvoltage_is_tested_at_both_ends_of_the_reactive_range(
    description, technology, benchmark, cases
):
    description("performance", technology, "PCS_RTE-I7")

    assert config.get_list("PCS-OperatingConditions", benchmark) == cases


@pytest.mark.parametrize(
    "technology, benchmark, cases",
    [
        ("SM", "PCS_RTE-I6.GridVoltageDip", ["Qzero"]),
        ("PPM", "PCS_RTE-I6.GridVoltageDip", ["Qzero"]),
        ("BESS", "PCS_RTE-I6.GridVoltageDip", ["QzeroInjection", "QzeroConsumption"]),
    ],
)
def test_the_dip_is_tested_at_zero_reactive_power(description, technology, benchmark, cases):
    description("performance", technology, "PCS_RTE-I6")

    assert config.get_list("PCS-OperatingConditions", benchmark) == cases


@pytest.mark.parametrize("technology", ["SM", "PPM", "BESS"])
def test_a_storage_unit_runs_every_test_in_injection_and_in_consumption(description, technology):
    description("performance", technology, "PCS_RTE-I6")
    cases = config.get_list("PCS-OperatingConditions", "PCS_RTE-I6.GridVoltageDip")

    sides = [case for case in cases if case.endswith(("Injection", "Consumption"))]
    assert bool(sides) is (technology == "BESS")


_ZONE1_BENCHMARKS = [
    "PCS_RTE-I16z1.ThreePhaseFault",
    "PCS_RTE-I16z1.SetPointStep",
    "PCS_RTE-I16z1.GridVoltageStep",
]


def _zone1_cases() -> dict:
    return {bm: config.get_list("PCS-OperatingConditions", bm) for bm in _ZONE1_BENCHMARKS}


def test_zone1_of_a_storage_unit_runs_each_case_of_the_table_once(description):
    description("model", "PPM", "PCS_RTE-I16z1")
    cases = _zone1_cases()

    description("model", "BESS", "PCS_RTE-I16z1")

    assert _zone1_cases() == cases


@pytest.mark.parametrize(
    "condition, power",
    [
        pytest.param("ThreePhaseFault.TransientBoltedSCR3", "PmaxInjection", id="case 6, Pn"),
        pytest.param("ThreePhaseFault.TransientBoltedSCR10", "PmaxConsumption", id="case 7, -Pn"),
        pytest.param("ThreePhaseFault.TransientBoltedSCR3Qmin", "PmaxInjection", id="case 8, Pn"),
        pytest.param("ThreePhaseFault.TransientHiZTc800", "PmaxInjection", id="case 9, Pn"),
        pytest.param("ThreePhaseFault.TransientHiZTc500", "PmaxConsumption", id="case 10, -Pn"),
        pytest.param("SetPointStep.Active", "PmaxInjection", id="case 13, Pn"),
        pytest.param("SetPointStep.Voltage", "PmaxConsumption", id="case 15, -Pn"),
        pytest.param("SetPointStep.Reactive", "PmaxInjection", id="case 16, Pn"),
        pytest.param("GridVoltageStep.Rise", "0.5*PmaxInjection", id="case 17, 0.5 Pn"),
        pytest.param("GridVoltageStep.Drop", "0.5*PmaxConsumption", id="case 18, -0.5 Pn"),
        pytest.param("ThreePhaseFault.PermanentHiZ", "PmaxInjection", id="case 23, Pn"),
        pytest.param("ThreePhaseFault.PermanentBolted", "PmaxInjection", id="case 24, Pn"),
    ],
)
def test_pn_of_a_storage_unit_is_its_maximum_in_the_direction_of_the_case(
    description, condition, power
):
    description("model", "BESS", "PCS_RTE-I16z1")

    assert config.get_value(f"PCS_RTE-I16z1.{condition}.Model", "pdr_P") == power
