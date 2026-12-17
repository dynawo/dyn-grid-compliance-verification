#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# (c) 2023/25 RTE
# Developed by Grupo AIA
#     marinjl@aia.es
#     omsg@aia.es
#     demiguelm@aia.es
#

import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import pytest

from dycov.core.parameters import Parameters
from dycov.validate import parameters
from dycov.validate.parameters import ValidationParameters, _requires_zone1


def _get_resources_path():
    return (Path(__file__).resolve().parent) / "resources"


def _parameters_with_producer(is_dynawo_model, is_user_curves, has_reference_curves_path):
    params = ValidationParameters.__new__(ValidationParameters)
    params._producer = SimpleNamespace(
        is_dynawo_model=lambda: is_dynawo_model,
        is_user_curves=lambda: is_user_curves,
        has_reference_curves_path=lambda: has_reference_curves_path,
    )
    return params


def test_parameters():
    with TemporaryDirectory() as tmp_dir:
        path = Path(tmp_dir)
        shutil.copytree(_get_resources_path(), path, dirs_exist_ok=True)

        launcher_dwo = path / "launcher_dwo"
        producer_model = None
        producer_curves_path = path / "curves"
        reference_curves_path = None
        selected_pcs = "selected_pcs"
        output_dir = path / "output_dir"
        only_dtr = True
        verification_type = 0

        # Usamos match para evitar problemas entre Windows/Linux
        with pytest.raises(FileNotFoundError, match="Configuration file is not present"):
            ValidationParameters(
                launcher_dwo,
                producer_model,
                producer_curves_path,
                reference_curves_path,
                selected_pcs,
                output_dir,
                only_dtr,
                verification_type,
            )


def test_model_with_reference_curves_is_valid_and_complete():
    params = _parameters_with_producer(
        is_dynawo_model=True, is_user_curves=False, has_reference_curves_path=True
    )

    assert params.is_valid()
    assert params.is_complete()


def test_model_without_reference_curves_is_valid_but_not_complete():
    params = _parameters_with_producer(
        is_dynawo_model=True, is_user_curves=False, has_reference_curves_path=False
    )

    assert params.is_valid()
    assert not params.is_complete()


def test_without_model_nor_curves_is_not_valid():
    params = _parameters_with_producer(
        is_dynawo_model=False, is_user_curves=False, has_reference_curves_path=True
    )

    assert not params.is_valid()
    assert not params.is_complete()


@pytest.mark.parametrize(
    "selected_pcs, required",
    [
        ("", True),
        (None, True),
        ("PCS_RTE-I16z1", True),
        ("PCS_RTE-I16z3", False),
        ("PCS_RTE-F16z3", False),
    ],
)
def test_zone1_is_required_unless_the_run_is_limited_to_a_pcs_of_zone_3(selected_pcs, required):
    assert _requires_zone1(selected_pcs) is required


@pytest.mark.parametrize("curves_only, required", [(False, True), (True, False)])
def test_only_a_run_that_compares_its_curves_requires_reference_curves(
    monkeypatch, curves_only, required
):
    producers = []
    monkeypatch.setattr(Parameters, "__init__", lambda self, *args: None)
    monkeypatch.setattr(
        parameters, "ModelProducer", lambda *args, **kwargs: producers.append(kwargs)
    )

    ValidationParameters(
        None, Path("Model"), None, Path("Refs"), "", None, False, 10, curves_only=curves_only
    )

    assert producers[0]["reference_curves_required"] is required
