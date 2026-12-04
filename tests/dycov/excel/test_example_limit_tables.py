#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# (c) 2026 RTE
# Developed by Grupo AIA
#     marinjl@aia.es
#     omsg@aia.es
#     demiguelm@aia.es
#
"""The IEC examples spell out the limit tables Dynawo would otherwise fill in unseen — the current
limits of their turbines and, with the 2020 plant controller, the reactive limits of the plant —
in their workbooks and in the PAR files those give, with the values their models take by
default."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
import zipfile
from functools import lru_cache
from pathlib import Path

import pytest
from tests.dycov.utils import _resolve_dynawo_sh

from dycov.excel import workbook as W

EXAMPLES = Path(__file__).resolve().parents[3] / "examples"
CURRENT_TABLES = {"TableIpMaxUwt": 7, "TableIqMaxUwt": 8}
REACTIVE_TABLES = {"TableQwpMaxPwpFiltCom": 3, "TableQwpMinPwpFiltCom": 3}
_DYNAWO_NS = "{http://www.rte-france.com/dynawo}"


def _iec_workbooks() -> list[Path]:
    return sorted(
        book
        for book in EXAMPLES.glob("**/Excel/Producer.xlsx")
        if b'name="Limiteurs"' in zipfile.ZipFile(book).read("xl/workbook.xml")
    )


def _producer_pars(book: Path) -> list[Path]:
    dynawo = book.parent.parent / "Dynawo"
    return sorted(dynawo.glob("Zone*/Producer.par")) or [dynawo / "Producer.par"]


def _libraries(par: Path) -> dict[str, str]:
    """The library of the model each set of the PAR is for."""
    return {
        model.get("parId"): model.get("lib")
        for model in ET.parse(par.with_suffix(".dyd")).getroot().iter()
        if model.get("parId") and model.get("lib")
    }


def _points(par: Path, tables: dict[str, int]) -> dict[str, tuple[str, float]]:
    """The points of *tables* the PAR gives, by parameter name, with the library of the model
    its set is for."""
    libs = _libraries(par)
    point = re.compile(r"\w+_(%s)\d\d" % "|".join(tables))
    return {
        par_element.get("name"): (libs[par_set.get("id")], float(par_element.get("value")))
        for par_set in ET.parse(par).getroot()
        for par_element in par_set
        if point.fullmatch(par_element.get("name") or "")
    }


def _every_point(tables: dict[str, int]) -> set[str]:
    return {
        f"{table}{index}{axis}"
        for table, size in tables.items()
        for index in range(1, size + 1)
        for axis in (1, 2)
    }


def _without_prefix(names) -> set[str]:
    return {re.sub(r"^\w+?_", "", name) for name in names}


def _has_the_2020_plant_controller(par: Path) -> bool:
    return any(re.fullmatch(r"IECWPP\w+2020", lib) for lib in _libraries(par).values())


def _tables(book: Path, sheet: str) -> dict:
    grid = W.read_workbook(book)[sheet]
    return {table.name: table for table in W._find_tables(grid, W._find_header_row(grid))}


@pytest.mark.parametrize(
    "book", _iec_workbooks(), ids=lambda book: str(book.parent.parent.relative_to(EXAMPLES))
)
def test_an_iec_example_gives_every_point_of_the_current_tables(book):
    tables = _tables(book, "Limiteurs")

    for name, size in CURRENT_TABLES.items():
        assert len(tables[name].points) == size
        assert all(x and y for x, y in tables[name].points), name
    for par in _producer_pars(book):
        assert _without_prefix(_points(par, CURRENT_TABLES)) == _every_point(CURRENT_TABLES), par


@pytest.mark.parametrize(
    "book", _iec_workbooks(), ids=lambda book: str(book.parent.parent.relative_to(EXAMPLES))
)
def test_an_iec_example_gives_the_reactive_limits_of_a_2020_plant_controller(book):
    pars = _producer_pars(book)
    edition_2020 = any(_has_the_2020_plant_controller(par) for par in pars)
    tables = _tables(book, "Contrôle de parc")

    for name, size in REACTIVE_TABLES.items():
        assert len(tables[name].points) == size
        assert all(bool(x and y) is edition_2020 for x, y in tables[name].points), name
    in_the_workbook = {
        f"{name}{index}{axis}": float(value)
        for name in REACTIVE_TABLES
        for index, point in enumerate(tables[name].points, start=1)
        for axis, value in enumerate(point, start=1)
        if value
    }
    for par in pars:
        given = {
            re.sub(r"^\w+?_", "", name): value
            for name, (_, value) in _points(par, REACTIVE_TABLES).items()
        }
        expected = in_the_workbook if _has_the_2020_plant_controller(par) else {}
        assert given == expected, par


@pytest.fixture(scope="module")
def descriptors() -> Path:
    dynawo_sh = _resolve_dynawo_sh()
    if dynawo_sh is None or not (dynawo_sh.parent / "ddb").is_dir():
        pytest.skip("No Dynawo installation: set DYNAWOPATH or put dynawo.sh on the PATH")
    return dynawo_sh.parent / "ddb"


@lru_cache
def _defaults(descriptor: Path) -> dict[str, str]:
    return {
        element.get("name"): element.get("defaultValue")
        for element in ET.parse(descriptor).getroot().iter(f"{_DYNAWO_NS}parameter")
    }


@pytest.mark.parametrize(
    "book", _iec_workbooks(), ids=lambda book: str(book.parent.parent.relative_to(EXAMPLES))
)
def test_the_limit_tables_of_an_iec_example_are_the_defaults_of_its_model(book, descriptors):
    for par in _producer_pars(book):
        for name, (lib, value) in _points(par, CURRENT_TABLES | REACTIVE_TABLES).items():
            default = float(_defaults(descriptors / f"{lib}.desc.xml")[name])
            assert value == pytest.approx(default), (par, name)
