#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# (c) 2026 RTE
# Developed by Grupo AIA
#     marinjl@aia.es
#     omsg@aia.es
#     demiguelm@aia.es
#
"""The Grid Forming tests a producer is given follow from what it is: a BESS gets the matrix of
the DTR Fiche I18, a PPM the four PCS agreed with RTE before the fiche existed. The values of the
I18 scenarios are checked against the tables of the fiche, which print them for its typical unit
(Xeff = 0.27 pu)."""

from __future__ import annotations

import configparser
import math
from pathlib import Path

import pytest

import dycov
from dycov.configuration.cfg import config
from dycov.model import pcs_layers

_TEMPLATES = Path(dycov.__file__).resolve().parent / "templates"
_GFM_TEMPLATES = _TEMPLATES / "PCS" / "gfm"
# The Fiche I18 is added by the revision 20260723 of the DTR, whose delta alone describes it
_I18_TEMPLATES = _TEMPLATES / "revisions" / "20260723" / "PCS" / "gfm" / "BESS"
_XEFF = 0.27

# Scenario: (DTR value, SCR) for tests 1 and 2, (initial frequency, RoCoF, duration, SCR) for 4
_PHASE_JUMPS = {
    "S_VolAngStep1": (6.36, 10),
    "S_VolAngStep2": (-6.36, 10),
    "S_VolAngStep3": (13.24, 2),
    "S_VolAngStep4": (-13.24, 2),
    "S_VolAngStep5": (12.72, 10),
    "S_VolAngStep6": (-12.72, 10),
    "S_VolAngStep7": (26.47, 2),
    "S_VolAngStep8": (-26.47, 2),
    "S_VolAngStep9": (5.5, 20),
    "S_VolAngStep10": (-5.5, 20),
    "S_VolAngStep11": (11.0, 20),
    "S_VolAngStep12": (-11.0, 20),
}
_AMPLITUDE_STEPS = {
    "S_VolAmpStep1": (0.116, 2),
    "S_VolAmpStep2": (-0.116, 2),
    "S_VolAmpStep3": (0.056, 10),
    "S_VolAmpStep4": (-0.056, 10),
    "S_VolAmpStep5": (0.048, 20),
    "S_VolAmpStep6": (-0.048, 20),
}
_PROFILES = [(49.5, 0.5, 3.0), (50.5, -0.5, 3.0), (49.5, 2.0, 0.5), (50.5, -2.0, 0.5)]
_ROCOFS = {
    f"S_Rocof{4 * index + number}": (*profile, scr)
    for index, scr in enumerate((2, 10, 20))
    for number, profile in enumerate(_PROFILES, start=1)
}
# The tests of the fiche: the scenarios of each, the settings they inherit and their number of
# operating conditions
_I18_TESTS = {
    "PhaseJumpTest": (list(_PHASE_JUMPS), "PhaseJump", 5),
    "AmplitudeStepTest": (list(_AMPLITUDE_STEPS), "AmplitudeStep", 7),
    "SCRJumpTest": (["S_SCRup1", "S_SCRdown1"], "SCRJump", 5),
    "RoCoFTest": (list(_ROCOFS), "RoCoF", 5),
}
_I18 = "PCS_RTE-I18z1"
_PPM_PCS = ["PCS_RTE-IGFM1", "PCS_RTE-IGFM2", "PCS_RTE-IGFM3", "PCS_RTE-IGFM4"]


def _parser(path: Path) -> configparser.ConfigParser:
    parser = configparser.ConfigParser(interpolation=None)
    parser.optionxform = str
    parser.read(path, encoding="utf-8")
    return parser


def _description(technology: str, pcs: str) -> configparser.ConfigParser:
    templates = _I18_TEMPLATES if technology == "BESS" else _GFM_TEMPLATES / technology
    return _parser(templates / pcs / "PCSDescription.ini")


def _aliases() -> configparser.ConfigParser:
    return _parser(_I18_TEMPLATES / "config_aliases.ini")


def _benchmarks(parser: configparser.ConfigParser, pcs: str) -> list[str]:
    return parser.get("PCS-Benchmarks", pcs).split(",")


def _scr(parser: configparser.ConfigParser, section: str) -> float:
    return config.get_float("GFM", parser.get(section, "SCR"), 0.0)


def _times_total_reactance(definition: str, scr: float) -> float:
    multiplier, factor = definition.split("*")
    assert factor == "(Xeff+Xgrid)"
    return float(multiplier) * (_XEFF + 1 / scr)


def test_a_bess_is_given_the_fiche_as_one_pcs_of_zone_1():
    shipped = sorted(path.name for path in _I18_TEMPLATES.glob("PCS_*"))
    parser = _description("BESS", _I18)

    assert shipped == [_I18]
    assert parser.getint(_I18, "zone") == 1
    assert parser.getint(_I18, "id") == 18


def test_the_fiche_exists_only_under_the_revision_that_adds_it():
    assert not list(_GFM_TEMPLATES.glob(f"*/{_I18}"))
    assert not list((_TEMPLATES / "reports" / "gfm").glob(f"*/{_I18}"))


def test_a_ppm_keeps_the_four_pcs_agreed_before_the_fiche():
    shipped = sorted(path.name for path in (_GFM_TEMPLATES / "PPM").glob("PCS_*"))

    assert shipped == _PPM_PCS


def test_i18_scenarios_inherit_the_settings_of_their_test():
    parser = _description("BESS", _I18)
    aliases = _aliases()

    assert _benchmarks(parser, _I18) == [
        scenario for scenarios, _, _ in _I18_TESTS.values() for scenario in scenarios
    ]
    for alias, (scenarios, calculator, _) in _I18_TESTS.items():
        assert aliases.get(alias, "calculator") == calculator
        for scenario in scenarios:
            assert parser.get(f"{_I18}.{scenario}", "inherit") == alias


def test_i18_operating_conditions():
    parser = _description("BESS", _I18)

    for scenarios, _, operating_conditions in _I18_TESTS.values():
        expected = ",".join(f"OC{i}" for i in range(1, operating_conditions + 1))
        for scenario in scenarios:
            assert parser.get("PCS-OperatingConditions", f"{_I18}.{scenario}") == expected


def test_i18_phase_jumps():
    parser = _description("BESS", _I18)

    for benchmark, (degrees, scr) in _PHASE_JUMPS.items():
        section = f"{_I18}.{benchmark}"
        jump = _times_total_reactance(parser.get(section, "DeltaPhase"), _scr(parser, section))
        assert _scr(parser, section) == scr
        assert math.degrees(jump) == pytest.approx(degrees, abs=0.01)


def test_i18_phase_jumps_vary_d_and_h_as_the_example_envelopes_the_fiche_links():
    aliases = _aliases()

    assert aliases.getfloat("PhaseJumpTest", "RatioMin") == 0.85
    assert aliases.getfloat("PhaseJumpTest", "RatioMax") == 1.15


def test_i18_amplitude_steps():
    parser = _description("BESS", _I18)

    for benchmark, (step, scr) in _AMPLITUDE_STEPS.items():
        section = f"{_I18}.{benchmark}"
        definition = parser.get(section, "VoltageStepAtGrid")
        assert _scr(parser, section) == scr
        assert _times_total_reactance(definition, scr) == pytest.approx(step, abs=0.001)


def test_i18_scr_jumps():
    parser = _description("BESS", _I18)
    jumps = {
        benchmark: (
            parser.getfloat(f"{_I18}.{benchmark}", "SCRinitial"),
            parser.getfloat(f"{_I18}.{benchmark}", "SCRfinal"),
        )
        for benchmark in _I18_TESTS["SCRJumpTest"][0]
    }

    assert jumps == {"S_SCRup1": (2, 20), "S_SCRdown1": (20, 2)}


def test_i18_rocofs():
    parser = _description("BESS", _I18)

    for benchmark, (frequency, rocof, duration, scr) in _ROCOFS.items():
        section = f"{_I18}.{benchmark}"
        assert parser.getfloat(section, "Frequency0") == frequency
        assert parser.getfloat(section, "RoCoF") == rocof
        assert parser.getfloat(section, "RoCoFDuration") == duration
        assert _scr(parser, section) == scr


def test_i18_operating_points_are_fractions_of_the_rated_active_power():
    aliases = _aliases()
    points = {
        section: (aliases.get(section, "P0"), aliases.get(section, "Q0"))
        for section in aliases.sections()
        if section.startswith("PlantOC")
    }

    assert points == {
        "PlantOC1": ("0", "0"),
        "PlantOC2": ("0.5*Pnom", "0"),
        "PlantOC3": ("-0.5*Pnom", "0"),
        "PlantOC4": ("0.95*Pnom", "0"),
        "PlantOC5": ("-0.95*Pnom", "0"),
        "PlantOC6": ("0", "-Qmax"),
        "PlantOC7": ("0", "Qmax"),
    }


@pytest.fixture
def i18(dtr_revision):
    """The PCS of the fiche as a performance verification loads it, from the delta alone."""
    dtr_revision("20260723")
    config.load_pcs_config(None, None, _I18_TEMPLATES / _I18 / "PCSDescription.ini")
    yield
    config.load_pcs_config(None)


def test_i18_runs_every_test_at_oc2_and_oc3_and_at_the_other_points_when_asked(i18):
    for scenarios, _, _ in _I18_TESTS.values():
        for scenario in scenarios:
            name = f"{_I18}.{scenario}"
            for oc in config.get_list("PCS-OperatingConditions", name):
                point = pcs_layers.optional_operating_point(f"{name}.{oc}")
                assert point == (None if oc in ("OC2", "OC3") else oc), f"{name}.{oc}"


def test_i18_leaves_its_optional_points_out_unless_asked(i18):
    for point in ("OC1", "OC4", "OC5", "OC6", "OC7"):
        assert config.has_option(_I18, f"run_{point}")
        assert not pcs_layers.is_run(_I18, f"{_I18}.S_VolAmpStep1.{point}")
    assert pcs_layers.is_run(_I18, f"{_I18}.S_VolAmpStep1.OC2")
    assert pcs_layers.is_run(_I18, f"{_I18}.S_VolAmpStep1.OC3")


def test_asking_for_an_optional_point_of_i18_runs_it_without_overriding_the_norm(i18):
    user = config._user_config
    had_section = user.has_section(_I18)
    user.read_string(f"[{_I18}]\nrun_OC4 = true\n")
    try:
        assert pcs_layers.is_run(_I18, f"{_I18}.S_Rocof1.OC4")
        assert not pcs_layers.is_run(_I18, f"{_I18}.S_Rocof1.OC5")
        assert (_I18, "run_OC4") not in config.overridden_norm_options()
    finally:
        user.remove_option(_I18, "run_OC4")
        if not had_section:
            user.remove_section(_I18)
