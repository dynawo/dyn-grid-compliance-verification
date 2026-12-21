#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# (c) 2025 RTE
# Developed by Grupo AIA
#     marinjl@aia.es
#     omsg@aia.es
#     demiguelm@aia.es
#
"""Tests for the producer model parameter extraction helpers."""

import configparser
from pathlib import Path
from types import SimpleNamespace

import pytest
from lxml import etree

from dycov.files import model_parameters, par_access

_NS = "http://www.rte-france.com/dynawo"


def _make_root(ns=_NS):
    return etree.Element(f"{{{ns}}}root", nsmap={None: ns})


def _write_xml(root, path):
    etree.ElementTree(root).write(
        str(path), pretty_print=True, xml_declaration=True, encoding="utf-8"
    )


def _add_parset(par_root, par_id, values):
    parset = etree.SubElement(par_root, f"{{{_NS}}}set", id=par_id)
    for name, value in values.items():
        etree.SubElement(parset, f"{{{_NS}}}par", name=name, value=value)
    return parset


def _add_bbmodel(dyd_root, model_id, lib, par_id):
    return etree.SubElement(
        dyd_root, f"{{{_NS}}}blackBoxModel", id=model_id, lib=lib, parId=par_id
    )


def _add_connect(dyd_root, id1, var1, id2, var2):
    etree.SubElement(dyd_root, f"{{{_NS}}}connect", id1=id1, var1=var1, id2=id2, var2=var2)


def test_no_matching_equipment_models(tmp_path):
    dyd_path = tmp_path / "empty.dyd"
    par_path = tmp_path / "empty.par"
    _write_xml(_make_root(), dyd_path)
    _write_xml(_make_root(), par_path)
    ini_file = configparser.ConfigParser()

    result = model_parameters.get_producer_values(dyd_path, par_path, ini_file, s_nref=90.0)

    generators, group_xfmrs, aux_load, auxload_xfmr, main_xfmr, intline = result
    assert generators == []
    assert group_xfmrs == []
    assert aux_load is None
    assert auxload_xfmr is None
    assert main_xfmr is None
    assert intline is None


def testget_line_values_missing_parset_raises():
    dyd_root = _make_root()
    _add_bbmodel(dyd_root, "IntNetwork_Line", "Line", "missing")
    par_root = _make_root()

    with pytest.raises(ValueError, match="parameter set with id='missing' was not found"):
        model_parameters.get_line_values(dyd_root, par_root, None, None)


def testget_line_values_reads_parameters():
    dyd_root = _make_root()
    _add_bbmodel(dyd_root, "IntNetwork_Line", "Line", "parLine")
    _add_connect(dyd_root, "IntNetwork_Line", "line_terminal1", "BusPDR", "bus_terminal")
    _add_connect(dyd_root, "IntNetwork_Line", "line_terminal2", "StepUp_Xfmr", "term1")
    par_root = _make_root()
    _add_parset(
        par_root,
        "parLine",
        {"line_RPu": "0.01", "line_XPu": "0.1", "line_BPu": "0.02", "line_GPu": "0.005"},
    )

    lines = model_parameters.get_line_values(dyd_root, par_root, None, None)

    assert len(lines) == 1
    line = lines[0]
    assert line.id == "IntNetwork_Line"
    assert line.lib == "Line"
    assert line.par_id == "parLine"
    assert line.r == pytest.approx(0.01)
    assert line.x == pytest.approx(0.1)
    assert line.b == pytest.approx(0.02)
    assert line.g == pytest.approx(0.005)
    assert line.terminals[0].connected_equipment == "BusPDR"
    assert line.terminals[1].connected_equipment == "StepUp_Xfmr"


def testget_line_values_applies_provided_impedances():
    dyd_root = _make_root()
    _add_bbmodel(dyd_root, "IntNetwork_Line", "Line", "parLine")
    par_root = _make_root()
    _add_parset(
        par_root,
        "parLine",
        {"line_RPu": "0.01", "line_XPu": "{{line_XPu}}", "line_BPu": "0", "line_GPu": "0"},
    )

    lines = model_parameters.get_line_values(dyd_root, par_root, 0.02, 0.35)

    assert lines[0].r == pytest.approx(0.02)
    assert lines[0].x == pytest.approx(0.35)


def test_a_line_that_starts_open_is_not_in_service_when_the_simulation_starts():
    dyd_root = _make_root()
    _add_bbmodel(dyd_root, "Line", "Line", "parLine")
    _add_bbmodel(dyd_root, "SwitchedLine", "Line", "parSwitched")
    par_root = _make_root()
    _add_parset(par_root, "parLine", {"line_RPu": "{{line_RPu}}", "line_XPu": "{{line_XPu}}"})
    _add_parset(
        par_root,
        "parSwitched",
        {
            "line_RPu": "{{switched_line_RPu}}",
            "line_XPu": "{{switched_line_XPu}}",
            "line_SwitchOffSignal20": "true",
        },
    )

    lines = model_parameters.get_line_values(dyd_root, par_root, 0.02, 0.35)

    assert [line.id for line in lines] == ["Line"]


def test_the_switched_line_in_service_takes_the_impedance_of_the_test():
    dyd_root = _make_root()
    _add_bbmodel(dyd_root, "Line", "Line", "parLine")
    _add_bbmodel(dyd_root, "SwitchedLine", "Line", "parSwitched")
    par_root = _make_root()
    _add_parset(par_root, "parLine", {"line_RPu": "{{line_RPu}}", "line_XPu": "{{line_XPu}}"})
    _add_parset(
        par_root,
        "parSwitched",
        {"line_RPu": "{{switched_line_RPu}}", "line_XPu": "{{switched_line_XPu}}"},
    )

    lines = model_parameters.get_line_values(dyd_root, par_root, 0.02, 0.35, complex(0.004, 0.04))

    assert [(line.r, line.x) for line in lines] == [
        (pytest.approx(0.02), pytest.approx(0.35)),
        (pytest.approx(0.004), pytest.approx(0.04)),
    ]


def test_get_transformer_values_missing_parset_raises():
    dyd_root = _make_root()
    _add_bbmodel(dyd_root, "StepUp_Xfmr", "TransformerFixedRatio", "missing")
    par_root = _make_root()

    with pytest.raises(ValueError, match="parameter set with id='missing' was not found"):
        model_parameters._get_transformer_values(dyd_root, par_root, s_nref=90.0)


def test_get_transformer_values_reads_pu_parameters():
    dyd_root = _make_root()
    _add_bbmodel(dyd_root, "StepUp_Xfmr", "TransformerFixedRatio", "parXfmr")
    _add_connect(dyd_root, "StepUp_Xfmr", "transformer_terminal1", "IntNetwork_Line", "term2")
    _add_connect(dyd_root, "StepUp_Xfmr", "transformer_terminal2", "Wind_Turbine", "term")
    par_root = _make_root()
    _add_parset(
        par_root,
        "parXfmr",
        {
            "transformer_RPu": "0.003",
            "transformer_XPu": "0.027",
            "transformer_BPu": "0.001",
            "transformer_GPu": "0.0",
            "transformer_rTfoPu": "0.9574",
        },
    )

    transformers = model_parameters._get_transformer_values(dyd_root, par_root, s_nref=90.0)

    assert len(transformers) == 1
    xfmr = transformers[0]
    assert xfmr.id == "StepUp_Xfmr"
    assert xfmr.par_id == "parXfmr"
    assert xfmr.r == pytest.approx(0.003)
    assert xfmr.x == pytest.approx(0.027)
    assert xfmr.b == pytest.approx(0.001)
    assert xfmr.g == pytest.approx(0.0)
    assert xfmr.r_tfo == pytest.approx(0.9574)
    assert xfmr.alpha_tfo == pytest.approx(0.0)
    assert xfmr.terminals[0].connected_equipment == "IntNetwork_Line"
    assert xfmr.terminals[1].connected_equipment == "Wind_Turbine"


def test_get_transformer_values_takes_a_tap_changer_ratio_from_its_starting_tap():
    dyd_root = _make_root()
    _add_bbmodel(dyd_root, "Main_Xfmr", "TransformerRatioTapChanger", "parXfmr")
    par_root = _make_root()
    _add_parset(
        par_root,
        "parXfmr",
        {
            "transformer_RPu": "0.0",
            "transformer_XPu": "0.0001",
            "transformer_BPu": "0.0",
            "transformer_GPu": "0.0",
            "transformer_AlphaTfo0": "0.0",
            "transformer_RatioTfo0Pu": "1.0",
            "transformer_RatioTfoMinPu": "0.5",
            "transformer_RatioTfoMaxPu": "1.5",
            "transformer_NbTap": "21",
            "transformer_Tap0": "11",
        },
    )

    transformers = model_parameters._get_transformer_values(dyd_root, par_root, s_nref=100.0)

    assert transformers[0].r_tfo == pytest.approx(1.05)


def test_convert_transformer_units_scales_percent_values(monkeypatch):
    dynawo_names = {
        "Resistance": "transformer_R",
        "Reactance": "transformer_X",
        "Conductance": "transformer_G",
        "Susceptance": "transformer_B",
        "SNom": "transformer_SNom",
    }
    translator_stub = SimpleNamespace(
        get_dynawo_variable=lambda lib, name: (1, dynawo_names[name])
    )
    monkeypatch.setattr(model_parameters, "dynawo_translator", translator_stub)
    monkeypatch.setattr(par_access, "dynawo_translator", translator_stub)
    par_root = _make_root()
    parset = _add_parset(
        par_root,
        "parXfmr",
        {
            "transformer_R": "0.5",
            "transformer_X": "12.0",
            "transformer_G": "0.0",
            "transformer_B": "2.0",
            "transformer_SNom": "45.0",
        },
    )

    r, x, g, b = model_parameters._convert_transformer_units(
        [parset], {"ns": _NS}, "AnyLib", s_nref=90.0
    )

    assert r == pytest.approx(2.0 * 0.5 / 100)
    assert x == pytest.approx(2.0 * 12.0 / 100)
    assert g == pytest.approx(0.0)
    assert b == pytest.approx(0.5 * 2.0 / 100)


def testget_load_values_missing_parset_raises():
    dyd_root = _make_root()
    _add_bbmodel(dyd_root, "Aux_Load", "LoadAlphaBeta", "missing")
    par_root = _make_root()

    with pytest.raises(ValueError, match="parameter set with id='missing' was not found"):
        model_parameters.get_load_values(dyd_root, par_root)


def testget_load_values_reads_parameters():
    dyd_root = _make_root()
    _add_bbmodel(dyd_root, "Aux_Load", "LoadAlphaBeta", "parLoad")
    _add_connect(dyd_root, "Aux_Load", "load_terminal", "AuxLoad_Xfmr", "term2")
    par_root = _make_root()
    _add_parset(
        par_root,
        "parLoad",
        {
            "load_P0Pu": "0.02",
            "load_Q0Pu": "0.01",
            "load_U0Pu": "1.05",
            "load_UPhase0": "0.1",
            "load_alpha": "2",
            "load_beta": "2",
        },
    )

    loads = model_parameters.get_load_values(dyd_root, par_root)

    assert len(loads) == 1
    load = loads[0]
    assert load.id == "Aux_Load"
    assert load.lib == "LoadAlphaBeta"
    assert load.par_id == "parLoad"
    assert load.p == pytest.approx(0.02)
    assert load.q == pytest.approx(0.01)
    assert load.u == pytest.approx(1.05)
    assert load.u_phase == pytest.approx(0.1)
    assert load.alpha == pytest.approx(2.0)
    assert load.beta == pytest.approx(2.0)
    assert load.terminals[0].connected_equipment == "AuxLoad_Xfmr"


def test_get_generator_ppc_local_reads_a_declared_true():
    par_root = _make_root()
    parset = _add_parset(par_root, "parGen", {"WTG4B_PPCLocal": "true"})

    ppc_local = model_parameters._get_generator_ppc_local(
        [parset], {"ns": _NS}, "WTG4BWeccCurrentSource"
    )

    assert ppc_local is True


def test_get_generator_ppc_local_reads_a_declared_false():
    par_root = _make_root()
    parset = _add_parset(par_root, "parGen", {"WTG4B_PPCLocal": "false"})

    ppc_local = model_parameters._get_generator_ppc_local(
        [parset], {"ns": _NS}, "WTG4BWeccCurrentSource"
    )

    assert ppc_local is False


def _models_with_a_pcc():
    """Every model whose dictionary declares an operating point at the PCC, with its prefix."""
    dictionaries = Path(model_parameters.__file__).parents[1] / "curves" / "dynawo" / "dictionary"
    models = []
    for name in ("Power_Park.ini", "Storage.ini"):
        parser = configparser.ConfigParser(inline_comment_prefixes=("#",), strict=False)
        parser.optionxform = str
        parser.read(dictionaries / name)
        for lib in parser.sections():
            if parser.has_option(lib, "ActivePowerPcc0Pu"):
                prefix = parser.get(lib, "ActivePowerPcc0Pu").lstrip("-").split("_")[0]
                models.append((lib, prefix))
    return models


@pytest.mark.parametrize("lib, prefix", _models_with_a_pcc())
def test_get_generator_ppc_local_reads_every_model_with_a_pcc(lib, prefix):
    par_root = _make_root()
    parset = _add_parset(par_root, "parGen", {f"{prefix}_PPCLocal": "false"})

    ppc_local = model_parameters._get_generator_ppc_local([parset], {"ns": _NS}, lib)

    assert ppc_local is False


def _unit_models():
    """Every model whose dictionary names the voltage of the node its control measures, with
    the keys it declares: the models of a unit, with no plant controller."""
    dictionaries = Path(model_parameters.__file__).parents[1] / "curves" / "dynawo" / "dictionary"
    models = []
    for name in ("Power_Park.ini", "Storage.ini"):
        parser = configparser.ConfigParser(inline_comment_prefixes=("#",), strict=False)
        parser.optionxform = str
        parser.read(dictionaries / name)
        models += [
            pytest.param(set(parser.options(lib)), id=lib)
            for lib in parser.sections()
            if parser.has_option(lib, "VoltageControlledNode")
        ]
    return models


@pytest.mark.parametrize("keys", _unit_models())
def test_a_unit_model_declares_nothing_of_a_plant_controller(keys):
    plant_controller_keys = {
        "ActivePowerPcc0Pu",
        "ReactivePowerPcc0Pu",
        "VoltagePcc0Pu",
        "PhasePcc0",
        "PPCLocal",
        "MagnitudeControlledByAVRPu",
    }

    assert not keys & plant_controller_keys


def test_get_generator_ppc_local_defaults_to_true_when_the_parameter_is_absent():
    par_root = _make_root()
    parset = _add_parset(par_root, "parGen", {})

    ppc_local = model_parameters._get_generator_ppc_local(
        [parset], {"ns": _NS}, "IECWT4ACurrentSource2015"
    )

    assert ppc_local is True


def test_get_generator_converter_lv_control_reads_a_declared_false():
    par_root = _make_root()
    parset = _add_parset(par_root, "parGen", {"WTG4B_ConverterLVControl": "false"})

    converter_lv_control = model_parameters._get_generator_converter_lv_control(
        [parset], {"ns": _NS}, "WTG4BWeccCurrentSource"
    )

    assert converter_lv_control is False


def test_get_generator_converter_lv_control_defaults_to_true_when_absent():
    par_root = _make_root()
    parset = _add_parset(par_root, "parGen", {})

    converter_lv_control = model_parameters._get_generator_converter_lv_control(
        [parset], {"ns": _NS}, "WTG4BWeccCurrentSource"
    )

    assert converter_lv_control is True


def test_a_model_without_the_flag_has_the_converter_lv_control_its_dictionary_states():
    par_root = _make_root()
    parset = _add_parset(par_root, "parGen", {})

    converter_lv_control = model_parameters._get_generator_converter_lv_control(
        [parset], {"ns": _NS}, "GridFormingConverterDroopControl"
    )

    assert converter_lv_control is False


def test_the_references_of_the_grid_forming_converter_are_behind_its_transformer():
    par_root = _make_root()
    parset = _add_parset(
        par_root, "parGen", {"converter_RTransformer": "0.01", "converter_LTransformer": "0.2"}
    )

    impedance = model_parameters._get_generator_reference_impedance(
        [parset], {"ns": _NS}, "GridFormingConverterDroopControl"
    )

    assert impedance == pytest.approx(complex(0.01, 0.2))


def test_a_model_that_takes_its_references_at_its_terminal_has_no_reference_impedance():
    par_root = _make_root()
    parset = _add_parset(par_root, "parGen", {"BESS_RLvTrPu": "0.01", "BESS_XLvTrPu": "0.1"})

    impedance = model_parameters._get_generator_reference_impedance(
        [parset], {"ns": _NS}, "BESSWeccCurrentSource"
    )

    assert impedance == 0j


def test_append_generator_takes_the_base_of_the_powers_its_dictionary_states():
    """#813: the droop Grid Forming converter gives the powers at its filter capacitor in the base
    of the unit, and a WECC one, in SnRef as Dynawo gives the rest."""
    generators = []
    for lib in ("GridFormingConverterDroopControl", "BESSWeccCurrentSource"):
        dyd_root = _make_root()
        model_parameter = _add_bbmodel(dyd_root, "Bess", lib, "parGen")
        _add_connect(dyd_root, "Bess", "converter_terminal", "BusPDR", "bus_terminal")
        par_root = _make_root()
        _add_parset(par_root, "parGen", {})
        model_parameters.append_generator(dyd_root, par_root, model_parameter, generators)

    assert [generator.powers_in_unit_base for generator in generators] == [True, False]


def testappend_generator_takes_ppc_local_from_the_par_file():
    dyd_root = _make_root()
    model_parameter = _add_bbmodel(dyd_root, "Wind_Turbine", "WTG4BWeccCurrentSource", "parGen")
    _add_connect(
        dyd_root, "Wind_Turbine", "WTG4B_terminal", "StepUp_Xfmr", "transformer_terminal2"
    )
    par_root = _make_root()
    _add_parset(par_root, "parGen", {"WTG4B_PPCLocal": "false"})
    generators = []

    model_parameters.append_generator(dyd_root, par_root, model_parameter, generators)

    assert len(generators) == 1
    assert generators[0].ppc_local is False
    assert generators[0].terminals[0].connected_equipment == "StepUp_Xfmr"


def testappend_generator_defaults_ppc_local_to_true_when_the_par_omits_it():
    dyd_root = _make_root()
    model_parameter = _add_bbmodel(dyd_root, "Wind_Turbine", "IECWT4ACurrentSource2015", "parGen")
    _add_connect(dyd_root, "Wind_Turbine", "WT4A_terminal", "StepUp_Xfmr", "transformer_terminal2")
    par_root = _make_root()
    _add_parset(par_root, "parGen", {})
    generators = []

    model_parameters.append_generator(dyd_root, par_root, model_parameter, generators)

    assert generators[0].ppc_local is True


def test_append_generator_takes_the_power_limits_of_an_iec_plant_from_its_power_reference():
    dyd_root = _make_root()
    model_parameter = _add_bbmodel(dyd_root, "Wind_Turbine", "IECWPP4BCurrentSource2020", "parGen")
    _add_connect(dyd_root, "Wind_Turbine", "WPP_terminal", "Main_Xfmr", "transformer_terminal2")
    par_root = _make_root()
    _add_parset(par_root, "parGen", {"WPP_PRefMaxPu": "0.9", "WPP_PRefMinPu": "0.1"})
    generators = []

    model_parameters.append_generator(dyd_root, par_root, model_parameter, generators)

    assert generators[0].p_max == pytest.approx(0.9)
    assert generators[0].p_min == pytest.approx(0.1)


def test_append_generator_stops_on_a_plant_controller_written_for_an_earlier_dynawo():
    dyd_root = _make_root()
    model_parameter = _add_bbmodel(dyd_root, "Wind_Turbine", "WTG4BWeccCurrentSource", "parGen")
    par_root = _make_root()
    parset = etree.SubElement(par_root, f"{{{_NS}}}set", id="parGen")
    etree.SubElement(parset, f"{{{_NS}}}par", type="BOOL", name="WTG4B_RefFlag", value="true")

    with pytest.raises(ValueError, match="The parameter set parGen of the producer PAR"):
        model_parameters.append_generator(dyd_root, par_root, model_parameter, [])


def test_the_check_of_the_plant_controller_names_the_par_file(tmp_path):
    dyd_root = _make_root()
    model_parameter = _add_bbmodel(dyd_root, "Wind_Turbine", "WTG4BWeccCurrentSource", "parGen")
    par_root = _make_root()
    parset = etree.SubElement(par_root, f"{{{_NS}}}set", id="parGen")
    etree.SubElement(parset, f"{{{_NS}}}par", type="DOUBLE", name="WTG4B_VFrz", value="0")
    _write_xml(par_root, tmp_path / "Producer.par")

    with pytest.raises(ValueError, match=f"The parameter set parGen of {tmp_path}/Producer.par"):
        model_parameters.append_generator(
            dyd_root, etree.parse(tmp_path / "Producer.par").getroot(), model_parameter, []
        )


def _xfmr(id: str) -> SimpleNamespace:
    return SimpleNamespace(id=id)


def test_classify_transformers_routes_each_id_to_its_role():
    group = _xfmr("Group_Xfmr")
    auxload = _xfmr("AuxLoad_Xfmr")
    main = _xfmr("Main_Xfmr")

    by_role = model_parameters._classify_transformers([main, auxload, group])

    assert by_role[model_parameters.GROUP_XFMR_ROLE] == [group]
    assert by_role[model_parameters.AUXLOAD_XFMR_ROLE] == [auxload]
    assert by_role[model_parameters.MAIN_XFMR_ROLE] == [main]


def test_classify_transformers_rejects_the_pre_catalog_unit_id():
    """A pre-catalog StepUp_Xfmr has no role: it is not the Zone-1 group transformer."""
    with pytest.raises(ValueError) as excinfo:
        model_parameters._classify_transformers([_xfmr("StepUp_Xfmr_1")])

    assert "StepUp_Xfmr_1" in str(excinfo.value)


def test_classify_transformers_rejects_an_unknown_id():
    with pytest.raises(ValueError) as excinfo:
        model_parameters._classify_transformers([_xfmr("Some_Xfmr")])

    assert "Some_Xfmr" in str(excinfo.value)
    assert "Group_Xfmr" in str(excinfo.value)


@pytest.mark.parametrize("written", ["TRUE", "True", "1", " true"])
def test_a_boolean_dynawo_does_not_read_as_true_is_false_and_said(written, monkeypatch):
    said = []
    monkeypatch.setattr(par_access.dycov_logging, "warn_once", lambda _, m: said.append(m))
    par_root = _make_root()
    parset = _add_parset(par_root, "parGen", {"WTG4B_ConverterLVControl": written})

    converter_lv_control = model_parameters._get_generator_converter_lv_control(
        [parset], {"ns": _NS}, "WTG4BWeccCurrentSource"
    )

    assert converter_lv_control is False
    assert said == [
        f"WTG4B_ConverterLVControl = {written!r} in the set parGen of the producer's PAR: Dynawo "
        "reads it as false, write true or false."
    ]


@pytest.mark.parametrize("written, read", [("true", True), ("false", False)])
def test_a_boolean_written_as_dynawo_reads_it_says_nothing(written, read, monkeypatch):
    said = []
    monkeypatch.setattr(par_access.dycov_logging, "warn_once", lambda _, m: said.append(m))
    par_root = _make_root()
    parset = _add_parset(par_root, "parGen", {"WTG4B_PPCLocal": written})

    ppc_local = model_parameters._get_generator_ppc_local(
        [parset], {"ns": _NS}, "WTG4BWeccCurrentSource"
    )

    assert ppc_local is read
    assert said == []


def test_a_line_whose_switch_off_signal_dynawo_reads_as_false_is_in_service(monkeypatch):
    monkeypatch.setattr(par_access.dycov_logging, "warn_once", lambda *_: None)
    dyd_root = _make_root()
    _add_bbmodel(dyd_root, "SwitchedLine", "Line", "parSwitched")
    par_root = _make_root()
    _add_parset(
        par_root,
        "parSwitched",
        {"line_RPu": "0.02", "line_XPu": "0.35", "line_SwitchOffSignal20": "TRUE"},
    )

    lines = model_parameters.get_line_values(dyd_root, par_root, 0.02, 0.35)

    assert [line.id for line in lines] == ["SwitchedLine"]
