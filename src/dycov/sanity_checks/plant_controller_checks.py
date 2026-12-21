#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# (c) 2026 RTE
# Developed by Grupo AIA
#     marinjl@aia.es
#     omsg@aia.es
#     demiguelm@aia.es
#
"""The plant controller REPC-A of a producer's model against what the Dynawo the tool runs on
takes: ``RefFlag`` as an integer, ``VFrzPu`` under that name and ``FDbd1Pu``, the lower bound of
the frequency deadband, with its sign. Dynawo refuses a model written for an earlier one on the
first two, but runs it with another deadband on the third."""

from __future__ import annotations

from dycov.curves.dynawo.dictionary.translator import dynawo_translator
from dycov.logging import dycov_logging

_FORMER_NAMES = {"VFrzPu": "VFrz"}


def check_plant_controller(lib: str, parameters: dict, where: str) -> None:
    """Stops on a plant controller REPC-A written for an earlier Dynawo.

    Parameters
    ----------
    lib: str
        Dynawo model of the unit; a model without REPC-A passes unchecked.
    parameters: dict
        ``{name: (type, value)}`` of the parameters of its set, under their Dynawo names.
    where: str
        What gives the set, for the message.

    Raises
    ------
    ValueError
        If a parameter of the plant controller follows the convention of an earlier Dynawo.
    """
    errors = (
        _ref_flag_not_integer(lib, parameters)
        + _former_names(lib, parameters)
        + _positive_deadband(lib, parameters)
    )
    if not errors:
        return
    message = (
        f"{where} writes the plant controller REPC-A of {lib} for an earlier Dynawo: "
        + "; ".join(errors)
        + "."
    )
    dycov_logging.get_logger("Model Parameters").error(message)
    raise ValueError(message)


def _ref_flag_not_integer(lib: str, parameters: dict) -> list:
    _, name = dynawo_translator.get_dynawo_variable(lib, "RefFlag")
    if name not in parameters:
        return []
    kind, value = parameters[name]
    if kind == "INT" and _is_integer(value):
        return []
    return [
        f"{name} is an integer, of type INT in a PAR and integer in a workbook: 1 (voltage "
        "control) where it was true and 0 (reactive power control) where it was false"
    ]


def _is_integer(value) -> bool:
    try:
        int(value)
    except (TypeError, ValueError):
        return False
    return True


def _former_names(lib: str, parameters: dict) -> list:
    errors = []
    for current, former in _FORMER_NAMES.items():
        _, name = dynawo_translator.get_dynawo_variable(lib, current)
        if not name or name in parameters:
            continue
        old = name.removesuffix(current) + former
        if old in parameters:
            errors.append(f"{old} is now {name}")
    return errors


def _positive_deadband(lib: str, parameters: dict) -> list:
    _, name = dynawo_translator.get_dynawo_variable(lib, "FDbd1Pu")
    if name not in parameters:
        return []
    value = parameters[name][1]
    try:
        bound = float(value)
    except (TypeError, ValueError):
        return []
    if bound <= 0:
        return []
    return [
        f"{name}, the lower bound of the frequency deadband, is negative: {-bound!r} where it "
        f"was {value}"
    ]
