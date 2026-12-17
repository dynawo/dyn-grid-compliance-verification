#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# (c) 2026 RTE
# Developed by Grupo AIA
#     marinjl@aia.es
#     omsg@aia.es
#     demiguelm@aia.es
#
"""The envelopes of PCS_RTE-I18z1 against the example envelopes the DTR Fiche I18 links.

The example set, under docs/GFM_envelopes_curves/Envelopes, holds the whole matrix of the fiche
for the unit its README describes, with the delay of an EMT simulation. DyCoV gives the same
responses in every test, and the same envelopes in the phase jumps and the steps of the voltage.
The envelopes of the SCR jumps and the RoCoF tests keep the settings of DyCoV, as agreed with RTE,
which are not those of the set: given those, through a description of the user, they are the
same too.
"""

import re
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

EXAMPLE_SET = Path(__file__).resolve().parents[2] / "docs" / "GFM_envelopes_curves" / "Envelopes"

# The unit of the README of the example set, a storage unit of type D, which the fiche covers
PRODUCER = """[DEFAULT]
generator_type = BESS
u_nom = 225
p_max_injection = 120
p_min_injection = -120
q_max = 30
q_min = -30

[GFM Parameters]
Pnom = 100
Dmax = 250
Dmin = 95
H = 5
Xeff = 0.27
"""

# The example set runs every operating point of the fiche, the optional ones included
USER_CONFIG = """[DTR]
current = 20260723

[PCS_RTE-I18z1]
run_OC1 = true
run_OC4 = true
run_OC5 = true
run_OC6 = true
run_OC7 = true
"""

# The values of the files of the example set, below 1.2 pu, are written with four significant
# digits
TOLERANCE = 1e-3
ENVELOPES_COMPARED = ("S_VolAngStep", "S_VolAmpStep")
SCR_JUMPS = ("S_SCRup1", "S_SCRdown1")
ROCOF_TESTS = tuple(f"S_Rocof{k}" for k in range(1, 13))

# The settings of the SCR jumps and the RoCoF tests the example set was generated with, where
# they are not DyCoV's
SETTINGS_OF_THE_SET = "\n".join(
    [
        *(
            f"[PCS_RTE-I18z1.{test}]\nMarginLow = 0.3\n"
            "PmaxMOISTunnel = 0.98*Pnom\nPminMOISTunnel = -0.98*Pnom\n"
            for test in SCR_JUMPS
        ),
        *(
            f"[PCS_RTE-I18z1.{test}]\nMarginLow = 0.3\nRatioMin = 0.85\nRatioMax = 1.15\n"
            for test in ROCOF_TESTS
        ),
    ]
)


def _example_files() -> dict[str, Path]:
    return {path.name.split(".", 1)[1]: path for path in sorted(EXAMPLE_SET.rglob("*.csv"))}


def _generated_files(output: Path) -> dict[str, Path]:
    return {
        path.name.split(".", 1)[1]: path
        for path in sorted((output / "PCS_RTE-I18z1").rglob("*.csv"))
    }


def _columns(path: Path) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """The time, the response and the two envelopes, the lower one first. The magnitude may
    take another name in each file, P or Ip, which are the same in pu at the voltage of 1 pu
    of these tests."""
    data = pd.read_csv(path, sep=";")
    first, second = data.iloc[:, 2].to_numpy(), data.iloc[:, 3].to_numpy()
    return (
        data.iloc[:, 0].to_numpy(),
        data.iloc[:, 1].to_numpy(),
        np.minimum(first, second),
        np.maximum(first, second),
    )


def _generate(tmp_path_factory, run_dycov_in, user_description: str = "") -> dict[str, Path]:
    folder = tmp_path_factory.mktemp("example_set")
    (folder / "Producer.ini").write_text(PRODUCER)
    (folder / "user_config.ini").write_text(USER_CONFIG)
    home = folder / "home"
    if user_description:
        description = (
            home / ".config/dycov/templates/PCS/gfm/BESS/PCS_RTE-I18z1/PCSDescription.ini"
        )
        description.parent.mkdir(parents=True)
        description.write_text(user_description)
    output = folder / "Results"
    run = run_dycov_in(
        folder,
        "--user-config",
        str(folder / "user_config.ini"),
        "generate_gfm_envelopes",
        "-i",
        str(folder / "Producer.ini"),
        "-p",
        "PCS_RTE-I18z1",
        "-e",
        "-o",
        str(output),
        home=home,
    )
    assert run.returncode == 0, run.stdout + run.stderr
    return _generated_files(output)


@pytest.fixture(scope="module")
def generated(tmp_path_factory, run_dycov_in) -> dict[str, Path]:
    return _generate(tmp_path_factory, run_dycov_in)


@pytest.fixture(scope="module")
def generated_with_the_settings_of_the_set(tmp_path_factory, run_dycov_in) -> dict[str, Path]:
    return _generate(tmp_path_factory, run_dycov_in, SETTINGS_OF_THE_SET)


def test_every_test_of_the_example_set_is_generated(generated):
    assert sorted(generated) == sorted(_example_files())


@pytest.mark.parametrize("test", sorted(_example_files()))
def test_the_envelopes_of_the_fiche_reproduce_its_example_set(generated, test):
    example_time, example_response, example_lower, example_upper = _columns(_example_files()[test])
    time, response, lower, upper = _columns(generated[test])

    np.testing.assert_allclose(time, example_time, atol=1e-6)
    np.testing.assert_allclose(response, example_response, atol=TOLERANCE)
    if re.sub(r"\d+$", "", test.split(".")[0]) in ENVELOPES_COMPARED:
        np.testing.assert_allclose(lower, example_lower, atol=TOLERANCE)
        np.testing.assert_allclose(upper, example_upper, atol=TOLERANCE)


@pytest.mark.parametrize(
    "test", [test for test in sorted(_example_files()) if test.startswith(("S_SCR", "S_Rocof"))]
)
def test_given_the_settings_of_the_set_the_scr_jumps_and_rocof_reproduce_it(
    generated_with_the_settings_of_the_set, test
):
    _, _, example_lower, example_upper = _columns(_example_files()[test])
    _, _, lower, upper = _columns(generated_with_the_settings_of_the_set[test])

    np.testing.assert_allclose(lower, example_lower, atol=TOLERANCE)
    np.testing.assert_allclose(upper, example_upper, atol=TOLERANCE)
