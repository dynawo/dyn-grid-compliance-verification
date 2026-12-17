#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# (c) 2025 RTE
# Developed by Grupo AIA
#     marinjl@aia.es
#     omsg@aia.es
#     demiguelm@aia.es
#

from pathlib import Path

from dycov.files.replace_placeholders import get_all_variables


def _get_resources_path():
    return (Path(__file__).resolve().parent) / "resources"


def test_par_file():
    path = _get_resources_path()
    variables = get_all_variables(path, "TSOModel.par")
    control_variables = dict.fromkeys(
        {
            "main_P0Pu",
            "main_Q0Pu",
            "main_U0Pu",
            "main_UPhase0",
            "secondary_P0Pu",
            "secondary_Q0Pu",
            "secondary_U0Pu",
            "secondary_UPhase0",
            "event_start",
        },
        0,
    )
    assert len(variables) == len(control_variables)
    assert (
        len(
            {
                k: variables[k]
                for k in variables
                if k in control_variables and variables[k] == control_variables[k]
            }
        )
        == 9
    )


def test_txt_file():
    path = _get_resources_path()
    variables = get_all_variables(path, "TableInfiniteBus.txt")
    control_variables = dict.fromkeys(
        {
            "simulation_start",
            "simulation_stop",
            "start_event",
            "end_event",
            "t_rec2",
            "t_rec3",
        },
        0,
    )
    assert len(variables) == len(control_variables)
    assert (
        len(
            {
                k: variables[k]
                for k in variables
                if k in control_variables and variables[k] == control_variables[k]
            }
        )
        == 6
    )


def test_variables_come_in_the_order_the_template_first_uses_them(tmp_path):
    names = [f"stage_{i:02d}" for i in (7, 3, 11, 0, 5, 9, 1, 12, 4, 8, 2, 10, 6)]
    lines = [f"{{{{ {name} }}}} {{{{ {names[0]} }}}}" for name in names]
    (tmp_path / "Table.txt").write_text("\n".join(lines) + "\n")

    assert list(get_all_variables(tmp_path, "Table.txt")) == names


def test_voltage_stages_of_a_dip_follow_its_table():
    template_dir = (
        Path(__file__).resolve().parents[3]
        / "src/dycov/templates/PCS/model/PPM/PCS_RTE-I16z3/GridVoltageDip"
    )
    variables = get_all_variables(template_dir, "TableInfiniteBus.txt")

    assert [name for name in variables if name.startswith("u_")] == ["u_fault", "u_rec2"]
