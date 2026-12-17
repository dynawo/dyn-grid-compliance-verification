#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# (c) 2026 RTE
# Developed by Grupo AIA
#     marinjl@aia.es
#     omsg@aia.es
#     demiguelm@aia.es
#
"""The entries of the Dynawo dictionaries, and the parameters the TSO and Omega templates set,
against the models of the Dynawo the tool runs.

Dynawo accepts a parameter its model does not have, ignores a read-only parameter a PAR sets, and
drops the request of a curve its model does not have, all without failing: an entry that names
none of what a PAR or a curve can reach goes unnoticed. These tests read the model descriptors of
the installation DYNAWOPATH or the PATH points to, and are skipped without one.
"""

import configparser
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

import dycov
from dycov.curves.dynawo import dictionary
from tests.dycov.utils import _resolve_dynawo_sh

_DICTIONARIES = Path(dictionary.__file__).parent
_TEMPLATES = Path(dycov.__file__).parent / "model_lib"
# The control modes name the parameter sets of a mode, not a model.
_NOT_MODELS = {"Control_Modes.ini"}
_DYNAWO_NS = "{http://www.rte-france.com/dynawo}"
# A flag that no parameter of the model holds is stated in the dictionary itself.
_STATED_FLAGS = {"true", "false"}


def _read_dictionary(path: Path) -> configparser.ConfigParser:
    parser = configparser.ConfigParser(inline_comment_prefixes=("#",), strict=False)
    parser.optionxform = str
    parser.read(path)
    return parser


def _models():
    models = []
    for path in sorted(_DICTIONARIES.glob("*.ini")):
        if path.name in _NOT_MODELS:
            continue
        parser = _read_dictionary(path)
        for lib in parser.sections():
            entries = {
                key: value.lstrip("-")
                for key, value in parser.items(lib)
                if key != "family" and value.lower() not in _STATED_FLAGS
            }
            models.append(pytest.param(lib, entries, id=lib))
    return models


def _reachable_names_of(descriptor: Path) -> set[str]:
    root = ET.parse(descriptor).getroot()
    parameters = {
        element.get("name")
        for element in root.iter(f"{_DYNAWO_NS}parameter")
        if element.get("readOnly") != "true"
    }
    return parameters | {element.get("name") for element in root.iter(f"{_DYNAWO_NS}variable")}


@pytest.fixture(scope="module")
def descriptors() -> Path:
    dynawo_sh = _resolve_dynawo_sh()
    if dynawo_sh is None or not (dynawo_sh.parent / "ddb").is_dir():
        pytest.skip("No Dynawo installation: set DYNAWOPATH or put dynawo.sh on the PATH")
    return dynawo_sh.parent / "ddb"


@pytest.mark.parametrize("lib, entries", _models())
def test_every_entry_names_a_settable_parameter_or_a_variable_of_its_model(
    descriptors, lib, entries
):
    descriptor = descriptors / f"{lib}.desc.xml"
    assert descriptor.exists(), f"Dynawo has no model {lib}"

    names = _reachable_names_of(descriptor)

    assert {key: name for key, name in entries.items() if name not in names} == {}


def _template_sets():
    """Every parameter set a TSO or Omega template gives a model, with the model it is for."""
    sets = []
    for dyd in sorted(_TEMPLATES.rglob("*.dyd")):
        for model in ET.parse(dyd).getroot().iter(f"{_DYNAWO_NS}blackBoxModel"):
            if model.get("parId") is None:
                continue
            par = ET.parse(dyd.parent / model.get("parFile")).getroot()
            for parameter_set in par.iter(f"{_DYNAWO_NS}set"):
                if parameter_set.get("id") == model.get("parId"):
                    names = [element.get("name") for element in parameter_set]
                    sets.append(
                        pytest.param(
                            model.get("lib"),
                            names,
                            id=f"{dyd.parent.name}-{model.get('id')}",
                        )
                    )
    return sets


def _settable_parameters_of(descriptor: Path) -> tuple[set[str], set[str]]:
    """The parameters a PAR may set: the names of the single ones, and those of the arrays,
    which a PAR sets one element at a time, suffixed with its index."""
    singles, arrays = set(), set()
    for element in ET.parse(descriptor).getroot().iter(f"{_DYNAWO_NS}parameter"):
        if element.get("readOnly") == "true":
            continue
        (arrays if element.get("cardinality") == "*" else singles).add(element.get("name"))
    return singles, arrays


def test_the_templates_give_their_models_parameter_sets():
    assert _template_sets()


@pytest.mark.parametrize("lib, names", _template_sets())
def test_every_parameter_a_template_sets_is_a_settable_parameter_of_its_model(
    descriptors, lib, names
):
    descriptor = descriptors / f"{lib}.desc.xml"
    assert descriptor.exists(), f"Dynawo has no model {lib}"

    singles, arrays = _settable_parameters_of(descriptor)

    def is_settable(name: str) -> bool:
        array, _, index = name.rpartition("_")
        return name in singles or (array in arrays and index.isdigit())

    assert [name for name in names if not is_settable(name)] == []


def _iec_models() -> list:
    parser = _read_dictionary(_DICTIONARIES / "Power_Park.ini")
    return [
        pytest.param(lib, dict(parser.items(lib)), id=lib)
        for lib in parser.sections()
        if parser.get(lib, "family", fallback="") == "IEC"
    ]


@pytest.mark.parametrize("lib, entries", _iec_models())
def test_an_iec_model_is_measured_at_node2_on_the_converter_side_of_its_transformer(lib, entries):
    """The low-voltage transformer of an IEC turbine may be inside its model, and the terminal
    of the model is then Node1: Node2 is terminal 1 of its electrical system, the one its
    generator system feeds, where Dynawo gives the voltage and the powers."""
    node2 = {key: value for key, value in entries.items() if "Node2" in key}

    assert {key: value.split("_wT4Injector_")[-1] for key, value in node2.items()} == {
        "ActivePowerNode2": "elecSystem_P1PuSnRef",
        "ReactivePowerNode2": "elecSystem_Q1PuSnRef",
        "VoltageNode2": "elecSystem_U1Pu",
    }


def test_the_generator_system_of_an_iec_turbine_feeds_terminal_1_of_its_electrical_system(
    descriptors,
):
    injector = descriptors / "Dynawo" / "Electrical" / "Sources" / "IEC" / "WT4Injector.mo"
    assert injector.exists(), "Dynawo has no IEC type 4 injector"

    connections = re.findall(r"connect\(\s*([\w.]+)\s*,\s*([\w.]+)\s*\)", injector.read_text())

    assert {frozenset(pair) for pair in connections if "genSystem.terminal" in pair} == {
        frozenset({"genSystem.terminal", "elecSystem.terminal1"})
    }


def test_the_droop_grid_forming_converter_is_measured_at_its_filter_capacitor():
    """#813: its transformer is inside the model, so Node2 and the node it controls are its filter
    capacitor, where it gives the powers in the base of the unit and the voltage on the axes of
    the converter, and not its terminal, which is InternalNode1."""
    entries = dict(
        _read_dictionary(_DICTIONARIES / "Storage.ini").items("GridFormingConverterDroopControl")
    )

    assert {
        key: entries.get(key)
        for key in (
            "ActivePowerNode2",
            "ReactivePowerNode2",
            "ActivePowerControlledNode",
            "ReactivePowerControlledNode",
            "VoltageNode2Re",
            "VoltageNode2Im",
            "VoltageNode2",
            "PowersInUnitBase",
        )
    } == {
        "ActivePowerNode2": "converter_PFilterPu",
        "ReactivePowerNode2": "converter_QFilterPu",
        "ActivePowerControlledNode": "converter_PFilterPu",
        "ReactivePowerControlledNode": "converter_QFilterPu",
        "VoltageNode2Re": "converter_udFilterPu",
        "VoltageNode2Im": "converter_uqFilterPu",
        "VoltageNode2": None,
        "PowersInUnitBase": "true",
    }
