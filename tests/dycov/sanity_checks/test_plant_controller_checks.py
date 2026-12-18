#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# (c) 2026 RTE
# Developed by Grupo AIA
#     marinjl@aia.es
#     omsg@aia.es
#     demiguelm@aia.es
#
"""A plant controller REPC-A written for an earlier Dynawo stops the run (#938): RefFlag is an
integer, VFrz is VFrzPu and the lower bound of the frequency deadband, FDbd1Pu, takes its sign."""

from __future__ import annotations

import configparser
from pathlib import Path

import pytest
from lxml import etree

from dycov.curves.dynawo.dictionary.translator import dynawo_translator
from dycov.files import par_access
from dycov.sanity_checks import plant_controller_checks
from dycov.sanity_checks.plant_controller_checks import check_plant_controller

_ROOT = Path(__file__).resolve().parents[3]
_DICTIONARIES = (
    Path(plant_controller_checks.__file__).parents[1] / "curves" / "dynawo" / "dictionary"
)
_PLANT = "WTG4BWeccCurrentSource"
_AS_THIS_DYNAWO_TAKES_IT = {
    "WTG4B_RefFlag": ("INT", "1"),
    "WTG4B_VFrzPu": ("DOUBLE", "0"),
    "WTG4B_FDbd1Pu": ("DOUBLE", "-0.001"),
    "WTG4B_FDbd2Pu": ("DOUBLE", "0.001"),
}


def _given(**changed) -> dict:
    parameters = dict(_AS_THIS_DYNAWO_TAKES_IT)
    for name, value in changed.items():
        if value is None:
            del parameters[name]
        else:
            parameters[name] = value
    return parameters


def test_a_plant_controller_written_for_this_dynawo_passes():
    check_plant_controller(_PLANT, _given(), "The set")


@pytest.mark.parametrize("bound", ["0", "-0.004"])
def test_a_deadband_whose_lower_bound_is_not_positive_passes(bound):
    check_plant_controller(_PLANT, _given(WTG4B_FDbd1Pu=("DOUBLE", bound)), "The set")


@pytest.mark.parametrize(
    "parameters, message",
    [
        (
            _given(WTG4B_RefFlag=("BOOL", "true")),
            "WTG4B_RefFlag is an integer, of type INT in a PAR and integer in a workbook: 1 "
            "(voltage control) where it was true",
        ),
        (
            _given(WTG4B_RefFlag=("INT", "True")),
            "WTG4B_RefFlag is an integer",
        ),
        (
            _given(WTG4B_RefFlag=("INT", "1.0")),
            "WTG4B_RefFlag is an integer",
        ),
        (
            _given(WTG4B_RefFlag=("DOUBLE", "1")),
            "WTG4B_RefFlag is an integer",
        ),
        (
            _given(WTG4B_VFrzPu=None, WTG4B_VFrz=("DOUBLE", "0")),
            "WTG4B_VFrz is now WTG4B_VFrzPu",
        ),
        (
            _given(WTG4B_FDbd1Pu=("DOUBLE", "0.001")),
            "WTG4B_FDbd1Pu, the lower bound of the frequency deadband, is negative: -0.001 where "
            "it was 0.001",
        ),
    ],
)
def test_a_parameter_written_for_an_earlier_dynawo_stops_the_run(parameters, message):
    with pytest.raises(ValueError) as raised:
        check_plant_controller(_PLANT, parameters, "The parameter set GEN")

    assert str(raised.value).startswith(
        "The parameter set GEN writes the plant controller REPC-A of WTG4BWeccCurrentSource "
        "for an earlier Dynawo: "
    )
    assert message in str(raised.value)


def test_every_parameter_written_for_an_earlier_dynawo_is_told_at_once():
    parameters = _given(
        WTG4B_RefFlag=("BOOL", "false"),
        WTG4B_VFrzPu=None,
        WTG4B_VFrz=("DOUBLE", "0.5"),
        WTG4B_FDbd1Pu=("DOUBLE", "0.004"),
    )

    with pytest.raises(ValueError) as raised:
        check_plant_controller(_PLANT, parameters, "The set")

    assert str(raised.value).count("; ") == 2


@pytest.mark.parametrize(
    "lib, parameters",
    [
        ("WT4BWeccCurrentSource", {"WT4B_RefFlag": ("BOOL", "true")}),
        ("PhotovoltaicsWeccCurrentSourceNoPlantControl", {"photovoltaics_VFrz": ("DOUBLE", "0")}),
        ("IECWPP4BCurrentSource2020", {"WPP_FDbd1Pu": ("DOUBLE", "0.001")}),
    ],
)
def test_a_model_without_the_plant_controller_passes_unchecked(lib, parameters):
    check_plant_controller(lib, parameters, "The set")


def _plant_controllers() -> list:
    """Every model whose dictionary names the RefFlag of a plant controller."""
    models = []
    for name in ("Power_Park.ini", "Storage.ini"):
        parser = configparser.ConfigParser(inline_comment_prefixes=("#",), strict=False)
        parser.optionxform = str
        parser.read(_DICTIONARIES / name)
        models += [lib for lib in parser.sections() if parser.has_option(lib, "RefFlag")]
    return models


@pytest.mark.parametrize("lib", _plant_controllers())
def test_every_plant_controller_names_what_the_check_reads_with_its_prefix(lib):
    keys = ("RefFlag", "FDbd1Pu", "VFrzPu")
    names = [dynawo_translator.get_dynawo_variable(lib, key)[1] for key in keys]
    prefix = names[0].removesuffix("RefFlag")

    assert prefix and names == [f"{prefix}{key}" for key in keys]


def _example_parameter_sets() -> list:
    """Every generator of the Dynawo models of the examples, with its parameter set."""
    sets = []
    for dyd in sorted((_ROOT / "examples").glob("**/Dynawo/**/*.dyd")):
        par = dyd.with_suffix(".par")
        if not par.exists():
            continue
        dyd_root, par_root = etree.parse(dyd).getroot(), etree.parse(par).getroot()
        for model in dyd_root.iter(f"{{{etree.QName(dyd_root).namespace}}}blackBoxModel"):
            if model.get("lib") in _plant_controllers():
                sets.append(
                    pytest.param(model.get("lib"), par_root, model.get("parId"), id=str(par))
                )
    return sets


@pytest.mark.parametrize("lib, par_root, par_id", _example_parameter_sets())
def test_every_example_writes_its_plant_controller_for_the_dynawo_the_release_ships(
    lib, par_root, par_id
):
    nsmap = {"ns": etree.QName(par_root).namespace}
    parset = par_access.get_parset(par_root, par_id, nsmap)

    check_plant_controller(lib, par_access.parameters_of(parset, nsmap), par_id)
