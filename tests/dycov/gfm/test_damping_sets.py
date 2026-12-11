#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# (c) 2026 RTE
# Developed by Grupo AIA
# marinjl@aia.es
# omsg@aia.es
# demiguelm@aia.es
#
"""The damping and inertia a Grid Forming unit is given: Dmax, Dmin and H, as RTE names them for
every test, or, for one more release, the former D and H or the set of each regime."""

import configparser
from pathlib import Path

import numpy as np
import pytest

from dycov.configuration.cfg import config
from dycov.gfm.gfm import GridForming, _Calculation, _damping_lines
from dycov.gfm.parameters import DampingSet, GFMParameters
from dycov.gfm.producer import GFMProducer

_SECTION = "GFMDampingSetsTest"
_OC_SECTION = "GFMDampingSetsTest.S_Test.OC1"


class _Producer(GFMProducer):
    def __init__(self, gfm_parameters: str):
        self._producer_ini = Path("Producer.ini")
        self._config = configparser.ConfigParser(inline_comment_prefixes=("#",))
        self._config.read_string(f"[GFM Parameters]\n{gfm_parameters}")


class _Parameters(GFMParameters):
    def __init__(self, gfm_parameters: str):
        self._producer = _Producer(gfm_parameters)
        self._eval_sections = (_OC_SECTION, _SECTION)


@pytest.fixture
def pcs():
    """The description of the PCS, which may fix some of the values of the producer."""

    def describe(settings: str, section: str = _SECTION) -> None:
        config._pcs_default_config.read_string(f"[{section}]\n{settings}")

    yield describe
    for section in (_SECTION, _OC_SECTION):
        config._pcs_default_config.remove_section(section)


def test_the_highest_and_lowest_damping_are_two_sets_of_one_inertia():
    sets = _Parameters("Dmax = 250\nDmin = 80\nH = 5\n").get_damping_sets()

    assert sets == [DampingSet("Dmax", 250, 5), DampingSet("Dmin", 80, 5)]


def test_equal_dampings_are_a_single_set():
    assert _Parameters("Dmax = 152\nDmin = 152\nH = 2\n").get_damping_sets() == [
        DampingSet(None, 152, 2)
    ]


def test_the_former_set_of_each_regime_is_still_read():
    sets = _Parameters(
        "D_Overdamped = 152\nH_Overdamped = 2\nD_Underdamped = 95\nH_Underdamped = 5\n"
    ).get_damping_sets()

    assert sets == [DampingSet("overdamped", 152, 2), DampingSet("underdamped", 95, 5)]


def test_the_former_single_damping_is_still_read():
    assert _Parameters("D = 95\nH = 5\n").get_damping_sets() == [DampingSet(None, 95, 5)]


def test_the_highest_and_lowest_damping_take_precedence_over_the_former_keys():
    sets = _Parameters(
        "Dmax = 250\nDmin = 80\nH = 5\nD = 95\nD_Overdamped = 152\nH_Overdamped = 2\n"
        "D_Underdamped = 95\nH_Underdamped = 5\n"
    ).get_damping_sets()

    assert sets == [DampingSet("Dmax", 250, 5), DampingSet("Dmin", 80, 5)]


def test_a_pcs_that_fixes_the_inertia_overrides_the_producer(pcs):
    pcs("H = 5\n")

    assert _Parameters("Dmax = 250\nDmin = 80\nH = 2\n").get_damping_sets() == [
        DampingSet("Dmax", 250, 5),
        DampingSet("Dmin", 80, 5),
    ]


def test_a_pcs_that_fixes_the_former_single_damping_fixes_both(pcs):
    pcs("D = 120\n")

    assert _Parameters("Dmax = 250\nDmin = 80\nH = 5\n").get_damping_sets() == [
        DampingSet(None, 120, 5)
    ]


def test_a_pcs_that_fixes_one_damping_keeps_the_other_of_the_producer(pcs):
    pcs("Dmax = 300\n")

    assert _Parameters("Dmax = 250\nDmin = 80\nH = 5\n").get_damping_sets() == [
        DampingSet("Dmax", 300, 5),
        DampingSet("Dmin", 80, 5),
    ]


def test_a_pcs_that_fixes_a_highest_damping_below_the_lowest_one_stops_its_tests(pcs):
    pcs("Dmax = 50\n")

    with pytest.raises(
        ValueError,
        match=r"Dmax = 50 in \[GFMDampingSetsTest\] must not be below Dmin = 80 of the producer",
    ):
        _Parameters("Dmax = 250\nDmin = 80\nH = 5\n").get_damping_sets()


def test_a_pcs_that_fixes_a_damping_over_the_former_single_one_keeps_it_for_the_other(pcs):
    pcs("Dmax = 300\n")

    assert _Parameters("D = 95\nH = 5\n").get_damping_sets() == [
        DampingSet("Dmax", 300, 5),
        DampingSet("Dmin", 95, 5),
    ]


def test_the_most_specific_section_of_the_pcs_prevails_across_the_damping_keys(pcs):
    pcs("Dmax = 300\n")
    pcs("D = 120\n", section=_OC_SECTION)

    assert _Parameters("Dmax = 250\nDmin = 80\nH = 5\n").get_damping_sets() == [
        DampingSet(None, 120, 5)
    ]


@pytest.mark.parametrize(
    "settings, message",
    [
        ("Dmax = nan\n", "Dmax = nan in \\[GFMDampingSetsTest\\] must be a finite number"),
        ("Dmin = abc\n", "Dmin = abc in \\[GFMDampingSetsTest\\] must be a finite number"),
        ("D = -5\n", "D = -5 in \\[GFMDampingSetsTest\\] must be a finite number not below"),
        ("H = 0\n", "H = 0 in \\[GFMDampingSetsTest\\] must be a finite number above zero"),
        (
            "D_Overdamped = 152\n",
            "the PCS fixes D_Overdamped in \\[GFMDampingSetsTest\\], which the damping and",
        ),
        ("D = 100\nDmax = 300\nDmin = 200\n", "fixes D beside Dmax and Dmin"),
    ],
)
def test_a_pcs_that_fixes_an_invalid_damping_or_inertia_stops_its_tests(pcs, settings, message):
    pcs(settings)

    with pytest.raises(ValueError, match=message):
        _Parameters("Dmax = 250\nDmin = 80\nH = 5\n").get_damping_sets()


_FORMER_SETS = "D_Overdamped = 152\nH_Overdamped = 2\nD_Underdamped = 95\nH_Underdamped = 5\n"


def test_a_pcs_may_fix_the_former_set_of_each_regime(pcs):
    pcs("H_Underdamped = 4\n")

    assert _Parameters(_FORMER_SETS).get_damping_sets() == [
        DampingSet("overdamped", 152, 2),
        DampingSet("underdamped", 95, 4),
    ]


@pytest.mark.parametrize("settings", ["D = 120\n", "H = 3\n", "Dmax = 300\nDmin = 100\n"])
def test_a_pcs_that_fixes_the_new_keys_over_the_former_sets_stops_its_tests(pcs, settings):
    pcs(settings)

    with pytest.raises(ValueError, match="give Dmax, Dmin and H in the producer instead"):
        _Parameters(_FORMER_SETS).get_damping_sets()


@pytest.mark.parametrize(
    "gfm_parameters, message",
    [
        ("Dmax = 250\nH = 5\n", "Dmin is missing: Dmax, Dmin and H go together"),
        ("Dmin = 80\n", "Dmax and H are missing: Dmax, Dmin and H go together"),
        ("Dmax = 250\nDmin = 80\n", "H is missing: Dmax, Dmin and H go together"),
        # The former keys are not read once Dmax or Dmin is given
        (
            "Dmax = 250\nDmin = 80\nD_Overdamped = 152\nH_Overdamped = 2\n"
            "D_Underdamped = 95\nH_Underdamped = 5\n",
            "H is missing",
        ),
        ("Dmax = 250\nD = 95\nH = 5\n", "Dmin is missing"),
        ("", "no damping and inertia: give Dmax, Dmin and H"),
        ("H = 5\n", "Dmax and Dmin are missing: Dmax, Dmin and H go together"),
        ("D = 95\n", "H is missing beside D: give Dmax, Dmin and H instead"),
        (
            "D_Overdamped = 152\nH_Overdamped = 2\nD_Underdamped = 95\n",
            "H_Underdamped is missing beside D_Overdamped, H_Overdamped and D_Underdamped",
        ),
    ],
)
def test_an_incomplete_damping_and_inertia_stops_the_run(gfm_parameters, message):
    parameters = _Parameters(gfm_parameters + "Xeff = 0.27\n")

    with pytest.raises(ValueError, match=message):
        parameters.check_producer_values()
    with pytest.raises(ValueError, match=message):
        parameters.get_damping_sets()


@pytest.mark.parametrize(
    "gfm_parameters",
    [
        "Dmax = 250\nDmin = 80\nH = 5\n",
        "D = 95\nH = 5\n",
        "D_Overdamped = 152\nH_Overdamped = 2\nD_Underdamped = 95\nH_Underdamped = 5\n",
    ],
)
def test_a_complete_damping_and_inertia_passes_the_check(gfm_parameters):
    _Parameters(gfm_parameters + "Xeff = 0.27\n").check_producer_values()


def test_a_highest_damping_below_the_lowest_one_stops_the_run():
    with pytest.raises(ValueError, match="Dmax = 80 must not be below Dmin = 250"):
        _Parameters("Dmax = 80\nDmin = 250\nH = 5\nXeff = 0.27\n").check_producer_values()


@pytest.mark.parametrize("option", ["Dmax", "Dmin"])
def test_a_negative_damping_stops_the_run(option):
    values = {"Dmax": "250", "Dmin": "80", option: "-1"}
    with pytest.raises(ValueError, match=f"{option} = -1 must be a finite number not below zero"):
        _Parameters(
            f"Dmax = {values['Dmax']}\nDmin = {values['Dmin']}\nH = 5\n"
        ).check_producer_values()


def test_the_former_keys_are_warned_of(caplog):
    _Parameters(
        "D_Overdamped = 152\nH_Overdamped = 2\nD_Underdamped = 95\nH_Underdamped = 5\n"
    ).warn_of_former_damping_keys()

    assert (
        "gives D_Overdamped, H_Overdamped, D_Underdamped, H_Underdamped, keys of earlier "
        "releases that a later one will not read: give Dmax, Dmin and H instead" in caplog.text
    )


def test_the_former_single_damping_is_warned_of(caplog):
    _Parameters("D = 95\nH = 5\n").warn_of_former_damping_keys()

    assert (
        "gives D, a key of earlier releases that a later one will not read: give Dmax, Dmin "
        "and H instead, Dmax = Dmin for a single damping" in caplog.text
    )


def test_the_former_single_damping_beside_the_set_of_each_regime_is_warned_of_as_ignored(caplog):
    _Parameters(_FORMER_SETS + "D = 95\nH = 5\n").warn_of_former_damping_keys()

    assert "; D is ignored, since it gives the set of each regime" in caplog.text


def test_the_former_keys_beside_the_new_ones_are_warned_of_as_ignored(caplog):
    _Parameters("Dmax = 250\nDmin = 80\nH = 5\nD = 95\n").warn_of_former_damping_keys()

    assert "gives D, which is ignored, since it gives Dmax and Dmin" in caplog.text


def test_the_former_keys_beside_the_new_ones_are_warned_of_as_ignored_all_together(caplog):
    _Parameters(
        "Dmax = 250\nDmin = 80\nH = 5\nD_Overdamped = 152\nH_Overdamped = 2\n"
    ).warn_of_former_damping_keys()

    assert "gives D_Overdamped, H_Overdamped, which are ignored" in caplog.text


def test_the_new_keys_alone_are_not_warned_of(caplog):
    _Parameters("Dmax = 250\nDmin = 80\nH = 5\n").warn_of_former_damping_keys()

    assert "a later one" not in caplog.text and "ignored" not in caplog.text


def _envelopes(upper: list[float], lower: list[float]) -> _Calculation:
    return _Calculation("Ip", np.zeros(len(upper)), np.array(upper), np.array(lower))


def test_the_envelopes_of_every_set_are_merged_into_the_widest_band():
    upper, lower = GridForming._merge_envelopes(
        [
            _envelopes([1.0, 0.5, 0.2], [0.0, 0.1, -0.2]),
            _envelopes([0.8, 0.9, 0.1], [-0.1, 0.2, 0.0]),
            _envelopes([0.7, 0.3, 0.3], [0.2, -0.4, 0.4]),
        ]
    )

    assert upper.tolist() == [1.0, 0.9, 0.4]
    assert lower.tolist() == [-0.1, -0.4, -0.2]


def test_a_single_set_keeps_its_envelopes():
    upper, lower = GridForming._merge_envelopes([_envelopes([1.0, 0.0], [0.0, 0.5])])

    assert upper.tolist() == [1.0, 0.0] and lower.tolist() == [0.0, 0.5]


@pytest.mark.parametrize(
    "sets, lines",
    [
        ([DampingSet(None, 152, 2)], ["D = 152.000", "H = 2.000 s"]),
        (
            [DampingSet("Dmax", 250, 5), DampingSet("Dmin", 80, 5)],
            ["Dmax = 250.000", "Dmin = 80.000", "H = 5.000 s"],
        ),
        (
            [DampingSet("overdamped", 152, 2), DampingSet("underdamped", 95, 5)],
            [
                "D overdamped = 152.000",
                "D underdamped = 95.000",
                "H overdamped = 2.000 s",
                "H underdamped = 5.000 s",
            ],
        ),
    ],
)
def test_the_figures_name_the_damping_and_inertia_of_every_set(sets, lines):
    assert _damping_lines(sets) == lines
