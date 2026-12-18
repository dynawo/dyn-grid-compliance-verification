#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# (c) 2026 RTE
# Developed by Grupo AIA
#     marinjl@aia.es
#     omsg@aia.es
#     demiguelm@aia.es
#
"""Tests for the writing of the initial values into the producer PAR."""

import pytest
from lxml import etree

from dycov.configuration.cfg import Config
from dycov.files import par_access, producer_init
from dycov.model.parameters import GenParams, PdrParams, Terminal

_NS = "http://www.rte-france.com/dynawo"
_IEC_PLANT = "IECWPP4ACurrentSource2020"


def _make_root(ns=_NS):
    return etree.Element(f"{{{ns}}}root", nsmap={None: ns})


def _add_parset(par_root, par_id, values):
    parset = etree.SubElement(par_root, f"{{{_NS}}}set", id=par_id)
    for name, value in values.items():
        etree.SubElement(parset, f"{{{_NS}}}par", name=name, value=value)
    return parset


def test_adjust_load_missing_parset_raises():
    par_root = _make_root()

    with pytest.raises(ValueError, match="parameter set with id='Aux_Load' was not found"):
        producer_init._adjust_load(par_root, "Aux_Load", "LoadAlphaBeta", 0.1, 0.05, 1.0, 0.0)


def test_adjust_load_writes_initial_values():
    par_root = _make_root()
    etree.SubElement(par_root, f"{{{_NS}}}set", id="Aux_Load")

    producer_init._adjust_load(par_root, "Aux_Load", "LoadAlphaBeta", 0.1, 0.05, 1.0, 0.2)

    parset = par_root.xpath("//ns:set[@id='Aux_Load']", namespaces={"ns": _NS})[0]
    written = {par.get("name"): float(par.get("value")) for par in parset}
    assert written == {
        "load_P0Pu": 0.1,
        "load_Q0Pu": 0.05,
        "load_U0Pu": 1.0,
        "load_UPhase0": 0.2,
    }


def test_adjust_load_duplicated_parset_raises():
    par_root = _make_root()
    _add_parset(par_root, "Aux_Load", {})
    _add_parset(par_root, "Aux_Load", {})

    with pytest.raises(ValueError, match="Multiple parameter sets with id='Aux_Load' were found"):
        producer_init._adjust_load(par_root, "Aux_Load", "LoadAlphaBeta", 0.1, 0.05, 1.0, 0.0)


def test_adjust_load_applied_twice_updates_values_instead_of_duplicating():
    par_root = _make_root()
    etree.SubElement(par_root, f"{{{_NS}}}set", id="Aux_Load")

    producer_init._adjust_load(par_root, "Aux_Load", "LoadAlphaBeta", 0.1, 0.05, 1.0, 0.2)
    producer_init._adjust_load(par_root, "Aux_Load", "LoadAlphaBeta", 0.3, 0.15, 1.05, 0.4)

    parset = par_root.xpath("//ns:set[@id='Aux_Load']", namespaces={"ns": _NS})[0]
    written = {par.get("name"): float(par.get("value")) for par in parset}
    assert len(parset) == 4
    assert written == {
        "load_P0Pu": 0.3,
        "load_Q0Pu": 0.15,
        "load_U0Pu": 1.05,
        "load_UPhase0": 0.4,
    }


def test_set_parameter_updates_existing_value():
    par_root = _make_root()
    parset = _add_parset(par_root, "parGen", {"generator_P0Pu": "0.5"})

    producer_init._set_parameter([parset], {"ns": _NS}, "generator_P0Pu", -1, 0.75)

    parameter = parset.xpath("ns:par[@name='generator_P0Pu']", namespaces={"ns": _NS})[0]
    assert parameter.get("value") == "-0.75"


def test_set_parameter_creates_parameter_only_when_requested():
    par_root = _make_root()
    parset = _add_parset(par_root, "parGen", {})

    producer_init._set_parameter([parset], {"ns": _NS}, "generator_Q0Pu", 1, 0.25)
    producer_init._set_parameter(
        [parset], {"ns": _NS}, "generator_P0Pu", 1, 0.5, create_if_missing=True
    )

    assert [par.get("name") for par in parset] == ["generator_P0Pu"]
    created = next(par for par in parset if par.get("name") == "generator_P0Pu")
    assert created.get("type") == "DOUBLE"
    assert created.get("value") == "0.5"


def test_set_parameter_without_name_is_noop():
    par_root = _make_root()
    parset = _add_parset(par_root, "parGen", {})

    producer_init._set_parameter([parset], {"ns": _NS}, None, 1, 0.5, create_if_missing=True)

    assert len(parset) == 0


def test_set_parameter_creates_par_in_document_namespace():
    par_root = _make_root()
    parset = etree.SubElement(par_root, f"{{{_NS}}}set", id="parGen")

    producer_init._set_parameter(
        [parset], {"ns": _NS}, "generator_P0Pu", 1, 0.5, create_if_missing=True
    )

    created = parset.xpath("ns:par[@name='generator_P0Pu']", namespaces={"ns": _NS})
    assert len(created) == 1
    assert created[0].tag == f"{{{_NS}}}par"
    assert created[0].get("type") == "DOUBLE"
    assert created[0].get("value") == "0.5"


def test_set_parameter_repeated_create_updates_instead_of_duplicating():
    par_root = _make_root()
    parset = etree.SubElement(par_root, f"{{{_NS}}}set", id="parGen")

    producer_init._set_parameter(
        [parset], {"ns": _NS}, "generator_P0Pu", 1, 0.5, create_if_missing=True
    )
    producer_init._set_parameter(
        [parset], {"ns": _NS}, "generator_P0Pu", -1, 0.75, create_if_missing=True
    )

    assert len(parset) == 1
    assert parset[0].get("value") == "-0.75"


def test_apply_control_mode_with_valid_parameters(monkeypatch):
    class DummyDynawoTranslator:
        def get_generator_parameters(self, generator, control_mode, zone):
            return ["MwpqMode", "MqG"]

        def is_valid_control_mode(self, generator, generator_control_mode, parameters, zone):
            return True, "USetpoint"

        def get_dynawo_variable(self, lib, name):
            return (1, name)

    monkeypatch.setattr(producer_init, "dynawo_translator", DummyDynawoTranslator())
    monkeypatch.setattr(par_access, "dynawo_translator", DummyDynawoTranslator())

    class DummyGen:
        lib = "IEC"
        id = "Gen1"
        UseVoltageDroop = False
        par_id = "parGen"

    par_root = _make_root()
    parset = etree.SubElement(par_root, f"{{{_NS}}}set", id="parGen")
    etree.SubElement(parset, f"{{{_NS}}}par", name="MwpqMode", value="3")
    etree.SubElement(parset, f"{{{_NS}}}par", name="MqG", value="1")

    is_valid, control_mode_name = producer_init._apply_control_mode(
        DummyGen(), [parset], {"ns": _NS}, "USetpoint", 3
    )

    assert is_valid is True
    assert control_mode_name == "USetpoint"


def test_apply_control_mode_without_parameters(monkeypatch):
    class DummyDynawoTranslator:
        def get_generator_parameters(self, generator, control_mode, zone):
            return ["MwpqMode"]

        def get_dynawo_variable(self, lib, name):
            return (1, name)

    monkeypatch.setattr(producer_init, "dynawo_translator", DummyDynawoTranslator())

    class DummyGen:
        lib = "IEC"
        id = "Gen1"

    parset = etree.SubElement(_make_root(), f"{{{_NS}}}set", id="parGen")

    is_valid, control_mode_name = producer_init._apply_control_mode(
        DummyGen(), [parset], {"ns": _NS}, "USetpoint", 3
    )

    assert is_valid is False
    assert control_mode_name is None


def test_adjust_producer_init_without_group_xfmr(tmp_path, monkeypatch):
    """A generator without a group transformer must still get its init written.

    Regression for the S/ConverterLVControl=False topology: with an empty xfmrs
    list the generator must not be skipped (the transformer step is simply not
    applied).
    """
    ns = "http://www.rte-france.com/dynawo"
    par_root = etree.Element(f"{{{ns}}}root", nsmap={None: ns})
    producer_par = tmp_path / "Producer.par"
    etree.ElementTree(par_root).write(
        str(producer_par), pretty_print=True, xml_declaration=True, encoding="utf-8"
    )

    calls = {"gen": 0, "xfmr": 0}

    def fake_adjust_generator(*args, **kwargs):
        calls["gen"] += 1
        return True

    def fake_adjust_transformer(*args, **kwargs):
        calls["xfmr"] += 1

    monkeypatch.setattr(producer_init, "_adjust_generator", fake_adjust_generator)
    monkeypatch.setattr(producer_init, "_adjust_transformer", fake_adjust_transformer)

    gen = GenParams(
        id="Gen1",
        lib="IEC",
        par_id="parGen",
        terminals=(Terminal(connected_equipment=None),),
        s_nom=90,
        i_max=None,
        p=1,
        q=1,
        voltage_droop=None,
        use_voltage_droop=False,
    )

    is_test_applicable = producer_init.adjust_producer_init(
        tmp_path,
        producer_par,
        [gen],
        [],
        None,
        None,
        None,
        "USetpoint",
        False,
        1,
    )

    assert is_test_applicable is True
    assert calls["gen"] == 1
    assert calls["xfmr"] == 0


def _iec_plant(par_root, turbine_mode, plant_mode):
    _add_parset(par_root, "parGen", {"WPP_MqG": turbine_mode, "WPP_MwpqMode": plant_mode})
    return GenParams(
        id="Wind_Turbine",
        lib=_IEC_PLANT,
        par_id="parGen",
        terminals=(Terminal(connected_equipment=None),),
        s_nom=90,
        i_max=None,
        p=0.75,
        q=0.0,
        voltage_droop=0.3,
        use_voltage_droop=False,
    )


def _adjust_iec_plant(par_root, generator, generator_control_mode, force_voltage_droop):
    pdr = PdrParams(u=1.0, u_phase=0.0, s=0.75, p=0.75, q=0.0)
    return producer_init._adjust_generator(
        par_root,
        generator,
        0.75,
        0.0,
        1.0,
        0.0,
        pdr,
        generator_control_mode,
        force_voltage_droop,
        3,
    )


def _control_mode(par_root):
    parset = par_root.xpath("//ns:set[@id='parGen']", namespaces={"ns": _NS})[0]
    return {
        par.get("name"): par.get("value")
        for par in parset
        if par.get("name") in ("WPP_MqG", "WPP_MwpqMode")
    }


@pytest.mark.parametrize(
    "turbine_mode, plant_mode, droop_in_reference",
    [
        ("0", "2", False),
        ("0", "3", True),
        ("1", "2", False),
        ("1", "3", True),
        ("2", "2", False),
        ("2", "3", True),
    ],
)
def test_voltage_setpoint_test_keeps_the_iec_control_mode(
    turbine_mode, plant_mode, droop_in_reference
):
    par_root = _make_root()
    generator = _iec_plant(par_root, turbine_mode, plant_mode)

    is_valid = _adjust_iec_plant(par_root, generator, "USetpoint", False)

    assert is_valid is True
    assert _control_mode(par_root) == {"WPP_MqG": turbine_mode, "WPP_MwpqMode": plant_mode}
    assert generator.use_voltage_droop is droop_in_reference


def test_forced_voltage_droop_replaces_an_iec_mode_without_droop():
    par_root = _make_root()
    generator = _iec_plant(par_root, "1", "0")

    _adjust_iec_plant(par_root, generator, "Others", True)

    assert _control_mode(par_root) == {"WPP_MqG": "0", "WPP_MwpqMode": "3"}


def test_skip_voltage_droop_adjustment_of_the_global_section_keeps_the_mode(monkeypatch):
    monkeypatch.setattr(
        Config,
        "get_boolean",
        lambda self, section, key, default=False: (
            (section, key) == ("Global", "skip_voltage_droop_adjustment")
        ),
    )
    par_root = _make_root()
    generator = _iec_plant(par_root, "1", "0")

    _adjust_iec_plant(par_root, generator, "Others", True)

    assert _control_mode(par_root) == {"WPP_MqG": "1", "WPP_MwpqMode": "0"}


def _wecc_unit(par_root, flags):
    parset = etree.SubElement(par_root, f"{{{_NS}}}set", id="parGen")
    for name, value in flags.items():
        kind = "INT" if name == "RefFlag" else "BOOL"
        etree.SubElement(parset, f"{{{_NS}}}par", type=kind, name=f"WTG4B_{name}", value=value)
    generator = GenParams(
        id="Wind_Turbine",
        lib="WTG4BWeccCurrentSource",
        par_id="parGen",
        terminals=(Terminal(connected_equipment=None),),
        s_nom=90,
        i_max=None,
        p=0.75,
        q=0.0,
        voltage_droop=0.3,
        use_voltage_droop=False,
    )
    return generator, [parset]


def test_the_control_flags_are_read_as_dynawo_reads_them(monkeypatch):
    monkeypatch.setattr(par_access.dycov_logging, "warn_once", lambda *_: None)
    flags = {"PfFlag": "false", "VFlag": "TRUE", "QFlag": "True", "PFlag": "true"}
    generator, parset = _wecc_unit(_make_root(), flags)

    read = producer_init._get_control_mode_parameters(generator, parset, {"ns": _NS}, 1)

    assert read == {"PfFlag": "false", "VFlag": "false", "QFlag": "false", "PFlag": "true"}


@pytest.mark.parametrize(
    "ref_flag, v_comp_flag, droop",
    [
        ("1", "false", True),
        ("0", "false", False),
        ("1", "true", False),
        ("1", "FALSE", True),
    ],
)
def test_the_plant_runs_in_voltage_droop_under_voltage_control_without_compensation(
    monkeypatch, ref_flag, v_comp_flag, droop
):
    monkeypatch.setattr(par_access.dycov_logging, "warn_once", lambda *_: None)
    generator, parset = _wecc_unit(_make_root(), {"RefFlag": ref_flag, "VCompFlag": v_comp_flag})

    read = producer_init._get_voltage_droop_parameters(generator, parset, {"ns": _NS}, 3)
    producer_init._recalculate_voltage_ref(generator, read)

    assert read == {"RefFlag": ref_flag, "VCompFlag": str(v_comp_flag == "true").lower()}
    assert generator.use_voltage_droop is droop


def test_the_voltage_droop_a_wecc_plant_is_given_writes_its_reference_flag_as_an_integer(
    monkeypatch,
):
    monkeypatch.setattr(par_access.dycov_logging, "warn_once", lambda *_: None)
    generator, parset = _wecc_unit(_make_root(), {"RefFlag": "0", "VCompFlag": "false"})

    producer_init._validate_or_apply_default_voltage_droop(
        generator, parset, {"ns": _NS}, "Others", {"RefFlag": "0", "VCompFlag": "false"}, 3
    )

    written = {par.get("name"): (par.get("type"), par.get("value")) for par in parset[0]}
    assert written == {"WTG4B_RefFlag": ("INT", "1"), "WTG4B_VCompFlag": ("BOOL", "false")}
