#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# (c) 2026 RTE
# Developed by Grupo AIA
#     marinjl@aia.es
#     omsg@aia.es
#     demiguelm@aia.es
#
"""generate_gfm_envelopes with Dmax, Dmin and H, the keys RTE gives every test, and with the former
ones they replace."""

import re
from pathlib import Path

import pandas as pd

RESOURCES = Path(__file__).resolve().parent / "resources" / "baseline"
USER_CONFIG = "[DTR]\ncurrent = 20260723\n"
FORMER_KEYS = re.compile(r"(?m)^[DH]_(Over|Under)damped *=.*\n")


def _generate(run_dycov, tmp_path: Path, name: str, damping: str):
    run, output = _run(run_dycov, tmp_path, name, damping)
    assert run.returncode == 0, run.stdout + run.stderr
    return run.stdout + run.stderr, output


def _run(run_dycov, tmp_path: Path, name: str, damping: str):
    folder = tmp_path / name
    folder.mkdir()
    text = FORMER_KEYS.sub("", (RESOURCES / "Producer.ini").read_text())
    (folder / "Producer.ini").write_text(
        text.replace("[GFM Parameters]\n", f"[GFM Parameters]\n{damping}")
    )
    (folder / "user_config.ini").write_text(USER_CONFIG)
    output = folder / "Results"
    run = run_dycov(
        "--user-config",
        str(folder / "user_config.ini"),
        "generate_gfm_envelopes",
        "-i",
        str(folder / "Producer.ini"),
        "-p",
        "PCS_RTE-IGFM3",
        "-o",
        str(output),
        home=tmp_path / "home",
    )
    return run, output


def _envelopes(output: Path) -> dict[str, pd.DataFrame]:
    return {
        path.relative_to(output).as_posix(): pd.read_csv(path, sep=";")
        for path in sorted(output.rglob("*.csv"))
    }


def test_the_highest_and_lowest_damping_give_the_envelopes_of_both_regimes(tmp_path, run_dycov):
    log, output = _generate(run_dycov, tmp_path, "new", "Dmax = 250\nDmin = 95\nH = 5\n")
    former_log, former_output = _generate(
        run_dycov,
        tmp_path,
        "former",
        "D_Overdamped = 250\nH_Overdamped = 5\nD_Underdamped = 95\nH_Underdamped = 5\n",
    )

    envelopes, former_envelopes = _envelopes(output), _envelopes(former_output)
    assert envelopes and envelopes.keys() == former_envelopes.keys()
    for name, frame in envelopes.items():
        former = former_envelopes[name].rename(
            columns=lambda column: column.replace("overdamped", "Dmax").replace(
                "underdamped", "Dmin"
            )
        )
        assert list(frame.columns) == list(former.columns), name
        assert {"Ip upper_Dmax (pu)", "Ip lower_Dmin (pu)"} <= set(frame.columns)
        pd.testing.assert_frame_equal(frame, former)
    assert sorted(path.name for path in output.rglob("*_ini_dump_*.txt"))[:2] == [
        "PCS_RTE-IGFM3.S_SCRdown1.OC1_ini_dump_Dmax.txt",
        "PCS_RTE-IGFM3.S_SCRdown1.OC1_ini_dump_Dmin.txt",
    ]
    assert "a later one will not read" not in log
    assert "D_Overdamped, H_Overdamped, D_Underdamped, H_Underdamped" in former_log
    assert "a later one will not read: give Dmax, Dmin and H instead" in former_log


def test_equal_dampings_give_the_envelopes_of_a_single_one(tmp_path, run_dycov):
    log, output = _generate(run_dycov, tmp_path, "new", "Dmax = 95\nDmin = 95\nH = 5\n")
    former_log, former_output = _generate(run_dycov, tmp_path, "former", "D = 95\nH = 5\n")

    envelopes, former_envelopes = _envelopes(output), _envelopes(former_output)
    assert envelopes and envelopes.keys() == former_envelopes.keys()
    for name, frame in envelopes.items():
        pd.testing.assert_frame_equal(frame, former_envelopes[name])
    assert not list(output.rglob("*_ini_dump_*.txt"))
    assert "gives D, a key of earlier releases that a later one will not read" in former_log
    assert "a later one will not read" not in log


def test_an_incomplete_damping_and_inertia_stops_the_run(tmp_path, run_dycov):
    run, output = _run(run_dycov, tmp_path, "incomplete", "Dmax = 250\nH = 5\n")

    assert run.returncode != 0
    assert "Dmin is missing: Dmax, Dmin and H go together" in run.stdout + run.stderr
    assert not list(output.rglob("*.csv"))
