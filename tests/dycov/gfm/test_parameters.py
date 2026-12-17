#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# (c) 2026 RTE
# Developed by Grupo AIA
# marinjl@aia.es
# omsg@aia.es
# demiguelm@aia.es
#

import configparser

import pytest

from dycov.configuration.cfg import config
from dycov.gfm.parameters import GFMParameters
from dycov.gfm.producer import GFMProducer
from dycov.logging import dycov_logging

_SECTION = "GFMParametersTest"


class _Producer(GFMProducer):
    def __init__(self, f_nom: float):
        self._f_nom = f_nom


class _Parameters(GFMParameters):
    def __init__(self, f_nom: float):
        self._producer = _Producer(f_nom)
        self._eval_sections = (_SECTION,)


@pytest.fixture
def pcs_base_angular_frequency():
    config._pcs_default_config.read_string(f"[{_SECTION}]\nWb = 314\n")
    yield
    config._pcs_default_config.remove_section(_SECTION)


@pytest.mark.parametrize("f_nom, base_angular_frequency", [(50.0, 314.0), (60.0, 376.8)])
def test_the_base_angular_frequency_follows_the_nominal_frequency(
    pcs_base_angular_frequency, f_nom, base_angular_frequency
):
    parameters = _Parameters(f_nom)

    assert parameters.get_base_angular_frequency() == pytest.approx(base_angular_frequency)


@pytest.fixture
def user_scr_max():
    """A description of the user that names SCRmax for a benchmark of two operating conditions."""
    config._pcs_user_config.read_string(f"[{_SECTION}]\nSCR = SCRmax\n")
    yield
    config._pcs_user_config.remove_section(_SECTION)


def test_a_user_description_naming_scr_max_is_warned_of_once(user_scr_max, caplog):
    parameters = _Parameters(50.0)
    parameters._reported_declarations = set()

    for oc_name in ("OC2", "OC3"):
        dycov_logging.set_test_context(
            pcs="PCS", benchmark=_SECTION, oc=oc_name, producer="Producer"
        )
        parameters._eval_sections = (f"{_SECTION}.{oc_name}", _SECTION)
        parameters.get_scr()
    dycov_logging.clear_test_context()

    assert caplog.text.count(f"The SCR of [{_SECTION}] of the user's configuration") == 1


class _UnitOf100MW(GFMProducer):
    def __init__(self):
        self._f_nom = 50.0
        self._config = configparser.ConfigParser()
        self._config.read_string(
            "[DEFAULT]\np_max_injection = 120\n[GFM Parameters]\nPnom = 100\n"
        )


@pytest.fixture
def pcs(request):
    """A PCS description that sets the given tunnel limits."""
    config._pcs_default_config.read_string(f"[{_SECTION}]\n{request.param}")
    yield
    config._pcs_default_config.remove_section(_SECTION)


@pytest.mark.parametrize(
    "pcs, pmax, pmin",
    [
        ("", 0.95, -0.95),
        ("PmaxMOISTunnel = 0.98\n", 0.98, -0.98),
        ("PmaxMOISTunnel = 0.98*Pnom\n", 0.98, -0.98),
        ("PmaxMOISTunnel = 0.98\nPminMOISTunnel = -0.9\n", 0.98, -0.9),
        ("PminMOISTunnel = 0.5\n", 0.95, 0.5),
    ],
    indirect=["pcs"],
)
def test_the_minimum_of_the_tunnel_defaults_to_the_opposite_of_its_maximum(pcs, pmax, pmin):
    parameters = GFMParameters(None, _UnitOf100MW())
    parameters._eval_sections = (_SECTION,)

    assert parameters.get_pmax_mois_tunnel() == pytest.approx(pmax)
    assert parameters.get_pmin_mois_tunnel() == pytest.approx(pmin)
