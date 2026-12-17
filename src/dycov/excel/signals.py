#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# (c) 2026 RTE
# Developed by Grupo AIA
#     marinjl@aia.es
#     omsg@aia.es
#     demiguelm@aia.es
#

"""Reference-curve description: the ``Signaux zone 1`` / ``Signaux zone 3`` sheets.

Each sheet carries two tables and one folder cell:

* the signals table, whose rows are the quantities to provide, with the column that holds each
  one in the user's ``.csv`` files;
* the tests table, whose rows are the DTR cases to run, with the ``.csv`` file of each one;
* the folder those ``.csv`` files live in.

What every row *means* to DyCoV — the curve name, and the operating condition a case runs as —
comes from ``excel_names.ini``, so the sheets keep carrying only what the user fills in.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from dycov.excel import names
from dycov.excel import workbook as wb
from dycov.logging import dycov_logging


@dataclass
class Test:
    """One row of the tests table: the DyCoV test, its reference-curve file and its metadata."""

    name: str
    curves_file: str
    metadata: dict = field(default_factory=dict)


@dataclass
class ZoneSignals:
    """One signal sheet: the curve mapping, the tests and the folder holding the ``.csv`` files,
    and the tests of the revision of the DTR the sheet has no row for."""

    zone: str
    curves: dict = field(default_factory=dict)
    tests: list = field(default_factory=list)
    folder: str | None = None
    without_row: list = field(default_factory=list)


def _heads(value, header: str) -> bool:
    """Whether a cell is the header *header*: its text starts with it as a whole word. A cell the
    user fills, a folder such as ``.../Fiches/...`` or ``.../test_cases/...``, merely holds it."""
    return re.match(rf"{re.escape(header)}(?!\w)", names.normalize(value)) is not None


def _header_columns(grid, wanted: dict) -> tuple[int, dict] | None:
    """The first row holding every header in *wanted*, as ``(row, {key -> column})``."""
    for row_idx, row in enumerate(grid):
        found = {}
        for col, value in enumerate(row):
            for key, header in wanted.items():
                if _heads(value, header) and key not in found:
                    found[key] = col
        if len(found) == len(wanted):
            return row_idx, found
    return None


def _column_in_rows(grid, rows: tuple, header: str) -> int | None:
    """The column of the header *header* in the first of *rows* that holds it."""
    for row_idx in rows:
        for col, value in enumerate(grid[row_idx] if 0 <= row_idx < len(grid) else ()):
            if _heads(value, header):
                return col
    return None


def _header_rows(row: int) -> tuple:
    """The rows the header of the tests table spans around the row of its case header: the
    templates put its group headers, the results file among them, on the row above the column
    headers, and a case header merged over both rows keeps its text on the upper one."""
    return row, row - 1, row + 1


@dataclass
class _TestsHeader:
    """Where the tests table is: the row of its case header and the columns of the case and of
    the results file of each test."""

    row: int
    case_column: int
    file_column: int


def _tests_header(grid) -> _TestsHeader | None:
    """The header of the tests table: a case header with the header of the results file in the
    rows of the header, the leftmost of them, the cases being the first column of the table, and
    the topmost in that column. A cell the user fills that merely starts with the word of a
    header has no such neighbour, or lies to the right of the cases or below their header."""
    file_header = names.anchor("test_file")
    case_headers = [names.anchor(key) for key in ("test_case", "test_fiche")]
    candidates = []
    for row_idx, row in enumerate(grid):
        for col, value in enumerate(row):
            if not any(_heads(value, header) for header in case_headers):
                continue
            file_column = _column_in_rows(grid, _header_rows(row_idx), file_header)
            if file_column is not None:
                candidates.append(_TestsHeader(row_idx, col, file_column))
    return min(candidates, key=lambda header: (header.case_column, header.row), default=None)


def _labelled_value(grid, label: str) -> str | None:
    """The value that follows the cell a label starts: to its right, or in the cell just below
    it; None when both are empty, rather than the value of another cell that only mentions the
    label, as the header of the tests table does."""
    for row_idx, row in enumerate(grid):
        for col, value in enumerate(row):
            if not names.normalize(value).startswith(label):
                continue
            right = wb._cell(grid, row_idx, col + 1)
            if right:
                return right.strip()
            below = wb._cell(grid, row_idx + 1, col)
            return below.strip() if below else None
    return None


def _parse_curves(grid, zone: str, generator_id: str) -> dict:
    known = names.curves(zone, generator_id)
    located = _header_columns(
        grid, {"label": names.anchor("signal_label"), "column": names.anchor("signal_column")}
    )
    if located is None:
        return {}
    header_row, columns = located
    mapped = {}
    for row in range(header_row + 1, len(grid)):
        label = wb._cell(grid, row, columns["label"])
        if not label:
            break  # end of the table: the rest of the sheet holds the tests
        curve = known.get(names.normalize(label))
        column = wb._cell(grid, row, columns["column"])
        if curve and column and column != names.marker("not_applicable"):
            mapped[curve] = column.strip()
    return mapped


def _test_key(case: str, seen: dict) -> tuple[str, str]:
    """The two keys a case row may be defined by: its own name, and its name plus its position."""
    ordinal = seen[case] = seen.get(case, 0) + 1
    return f"{case}/{ordinal}", case


def _suffixed(name: str, curves_file: str, suffix: str, metadata: dict) -> Test:
    if not suffix:
        return Test(name=name, curves_file=curves_file, metadata=metadata)
    stem, dot, extension = curves_file.rpartition(".")
    suffixed_file = f"{stem}{suffix}{dot}{extension}" if dot else f"{curves_file}{suffix}"
    return Test(name=name + suffix, curves_file=suffixed_file, metadata=dict(metadata))


def _metadata_columns(grid, header_rows: tuple) -> dict:
    """``{metadata key -> column}`` for the keys whose header the tests table carries."""
    located = {}
    for key, header in names.metadata_columns().items():
        column = _column_in_rows(grid, header_rows, header)
        if column is not None:
            located[key] = column
    return located


def _metadata_of(grid, row: int, columns: dict) -> dict:
    """The metadata one test row fills in; a blank cell leaves its key for the user."""
    booleans, truthy = names.metadata_booleans(), names.metadata_true_values()
    filled = {}
    for key, column in columns.items():
        value = wb._cell(grid, row, column)
        if not value or value.strip() == names.marker("not_applicable"):
            continue
        value = value.strip()
        filled[key] = str(names.normalize(value) in truthy) if key in booleans else value
    return filled


def _parse_tests(grid, zone: str, suffixes: tuple = ("",)) -> tuple[list, list]:
    """The tests the rows of the tests table describe, and those of the revision of the DTR no
    row is there for, as ``(tests, without_row)``."""
    known = names.tests(zone)
    header = _tests_header(grid)
    if header is None:
        return [], []
    metadata_columns = _metadata_columns(grid, _header_rows(header.row))

    tests, seen = [], {}
    for row in range(header.row + 1, len(grid)):
        case = wb._cell(grid, row, header.case_column)
        curves_file = wb._cell(grid, row, header.file_column)
        if not case:
            continue
        with_ordinal, plain = _test_key(names.normalize(case), seen)
        name = known.get(with_ordinal, known.get(plain))
        if not name or not curves_file or curves_file == names.marker("not_applicable"):
            continue
        metadata = _metadata_of(grid, row, metadata_columns)
        tests += [_suffixed(name, curves_file.strip(), suffix, metadata) for suffix in suffixes]
    return tests, _without_row(known, seen, suffixes)


def _without_row(known: dict, seen: dict, suffixes: tuple) -> list:
    """The tests *known* maps to a row the table does not have: ``seen`` counts the rows of
    each case, so ``I7/3`` has a row when ``I7`` has three."""
    rows = set(seen) | {
        f"{case}/{ordinal}" for case, count in seen.items() for ordinal in range(1, count + 1)
    }
    return [name + suffix for key, name in known.items() if key not in rows for suffix in suffixes]


def _names_curve_files(grid) -> bool:
    return any(
        isinstance(value, str) and value.strip().lower().endswith(".csv")
        for row in grid
        for value in row
    )


def parse_zone_signals(
    workbook: dict, zone: str, generator_id: str, storage: bool = False
) -> ZoneSignals:
    """Parse one signal sheet.

    Parameters
    ----------
    workbook: dict
        The whole workbook, as ``{sheet name -> grid}``.
    zone: str
        Zone whose sheet is read, ``Zone1`` or ``Zone3``.
    generator_id: str
        Id of the generator block, which names its own curves.
    storage: bool
        Whether the plant is a storage one, whose every case of Zone 3 runs twice (injecting and
        consuming), so one row of its tests table describes two tests and two ``.csv`` files.

    Returns
    -------
    ZoneSignals
        What the sheet describes; an absent or unfilled sheet describes nothing.
    """
    sheet_name = names.sheet(f"signals_{zone.lower()}")
    if sheet_name not in workbook:
        return ZoneSignals(zone=zone)
    grid = workbook[sheet_name]
    tests, without_row = _parse_tests(grid, zone, names.test_suffixes(zone) if storage else ("",))
    if not tests:
        if _names_curve_files(grid):
            dycov_logging.get_logger("Excel").warning(
                f"The sheet '{sheet_name}' names .csv files but no test of its tests table was "
                f"recognised: its curves are left out. Check the headers and the case of each row."
            )
        return ZoneSignals(zone=zone)
    return ZoneSignals(
        zone=zone,
        curves=_parse_curves(grid, zone, generator_id),
        tests=tests,
        folder=_labelled_value(grid, names.anchor("curves_folder")),
        without_row=without_row,
    )


def parse_signals(workbook: dict, generator_id: str, storage: bool = False) -> dict:
    """Parse both signal sheets.

    Parameters
    ----------
    workbook: dict
        The whole workbook, as ``{sheet name -> grid}``.
    generator_id: str
        Id of the generator block, which names its own curves.
    storage: bool
        Whether the plant is a storage one (see ``parse_zone_signals``).

    Returns
    -------
    dict
        ``{zone -> ZoneSignals}`` for both zones.
    """
    return {
        zone: parse_zone_signals(workbook, zone, generator_id, storage)
        for zone in ("Zone1", "Zone3")
    }
