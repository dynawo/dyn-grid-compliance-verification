#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# (c) 2023-2026 RTE
# Developed by Grupo AIA
#     marinjl@aia.es
#     omsg@aia.es
#     demiguelm@aia.es
#
"""Checks run on the files supplied as tool inputs."""

import configparser
import logging
import re
from pathlib import Path

import pytest
from lxml import etree

from dycov.configuration.cfg import config
from dycov.files import producer_curves
from dycov.sanity_checks import file_checks
from tests.dycov.utils import listed_in_order

_MODEL_EXTENSIONS = ("dyd", "par", "ini")

_FILLED_METADATA = (
    "[Curves-Metadata]\n"
    "is_field_measurements = False\n"
    "sim_t_event_start = 30.0\n"
    "fault_duration = 0.085\n"
    "frequency_sampling = 15\n"
)

_UNFILLED_METADATA = (
    "[Curves-Metadata]\n"
    "is_field_measurements =\n"
    "sim_t_event_start =\n"
    "fault_duration =\n"
    "frequency_sampling =\n"
)


def _get_resources_path() -> Path:
    return Path(__file__).resolve().parent / "resources"


def _write_model_files(model_path: Path, filename: str = "Producer", **stems: str) -> Path:
    """Writes the .dyd, .par and .ini files of a Dynawo model.

    Parameters
    ----------
    model_path : Path
        Directory to write the model files into.
    filename : str, optional
        Base name shared by the three files. By default, "Producer".
    **stems : str
        Base name to use for a single extension, overriding `filename`.

    Returns
    -------
    Path
        The directory holding the model files.
    """
    model_path.mkdir(parents=True, exist_ok=True)
    for extension in _MODEL_EXTENSIONS:
        (model_path / f"{stems.get(extension, filename)}.{extension}").write_text("")
    return model_path


def _write_curves_dict(curves_path: Path, name: str, metadata: str) -> Path:
    curves_path.mkdir(parents=True, exist_ok=True)
    dict_file = curves_path / f"{name}.dict"
    dict_file.write_text(f"{metadata}\n[Curves-Dictionary]\ntime = time\n")
    return dict_file


@pytest.fixture
def sanity_logs(monkeypatch, caplog):
    """Captures what the sanity checks log."""
    monkeypatch.setattr("dycov.logging.dycov_logging.get_logger", logging.getLogger)
    caplog.set_level(logging.WARNING)
    return caplog


# ---------------------------------------------------------------------------
# XML syntax
# ---------------------------------------------------------------------------


def test_validate_xml_syntax_accepts_a_wellformed_file():
    xml_file = _get_resources_path() / "wellformed.xml"

    assert file_checks.validate_xml_syntax(xml_file) is None


def test_validate_xml_syntax_rejects_a_badformed_file():
    xml_file = _get_resources_path() / "badformed.xml"

    with pytest.raises(etree.XMLSyntaxError) as syntax_error:
        file_checks.validate_xml_syntax(xml_file)

    assert syntax_error.value.code == 76
    assert (
        syntax_error.value.args[0]
        == "Opening and ending tag mismatch: elementwithoutend line 3 and root, line 4, column 8"
    )


# ---------------------------------------------------------------------------
# Dynawo model files
# ---------------------------------------------------------------------------


def test_check_dynawo_model_files_accepts_a_complete_model(tmp_path):
    model_path = _write_model_files(tmp_path / "Dynawo")

    assert file_checks.check_dynawo_model_files(model_path) is None


@pytest.mark.parametrize("missing_extension", _MODEL_EXTENSIONS)
def test_check_dynawo_model_files_rejects_a_model_without_one_file(tmp_path, missing_extension):
    model_path = _write_model_files(tmp_path / "Dynawo")
    (model_path / f"Producer.{missing_extension}").unlink()

    with pytest.raises(FileNotFoundError) as not_found_error:
        file_checks.check_dynawo_model_files(model_path)

    assert str(not_found_error.value) == (
        f"The producer has no .{missing_extension} file in {model_path}"
    )


def test_check_dynawo_model_files_rejects_files_with_different_names(tmp_path):
    model_path = _write_model_files(tmp_path / "Dynawo", par="AnotherProducer")

    with pytest.raises(FileNotFoundError) as not_found_error:
        file_checks.check_dynawo_model_files(model_path)

    assert "do not have the same name" in str(not_found_error.value)


@pytest.mark.parametrize("reverse", [False, True], ids=["listed first", "listed last"])
@pytest.mark.parametrize("folder", ["WindPark", "Parc_eolien", "Comparaison", "parametres"])
def test_check_dynawo_model_files_ignores_the_name_of_the_folder(
    tmp_path, monkeypatch, folder, reverse
):
    model_path = _write_model_files(tmp_path / folder)
    (model_path / "LHVRT.txt").write_text("")
    listed_in_order(monkeypatch, reverse)

    assert file_checks.check_dynawo_model_files(model_path) is None


@pytest.mark.parametrize("reverse", [False, True], ids=["listed first", "listed last"])
def test_check_dynawo_model_files_checks_the_unit_it_names(tmp_path, monkeypatch, reverse):
    """The files of WG1 do not stand for those of G1, whose name ends that one."""
    model_path = _write_model_files(tmp_path / "Zone1", dyd="G1", par="G1", ini="G1")
    _write_model_files(model_path, dyd="WG1", par="WG1", ini="WG1")
    (model_path / "G1.par").unlink()
    listed_in_order(monkeypatch, reverse)

    with pytest.raises(FileNotFoundError) as not_found_error:
        file_checks.check_dynawo_model_files(model_path, "G1")

    assert "G1.par" in str(not_found_error.value)


@pytest.mark.parametrize(
    "path, filename, extension, matches",
    [
        ("/models/WindPark/Producer.par", None, "par", True),
        ("/models/WindPark/Producer.dyd", None, "par", False),
        ("/models/Parc/Producer.PAR", None, "par", True),
        ("/models/Zone1/G1.dyd", "G1", "dyd", True),
        ("/models/Zone1/WG1.dyd", "G1", "dyd", False),
        ("/models/Zone1/G1.dyd.bak", "G1", "dyd", False),
        ("/models/Zone1/G1xdyd", "G1", "dyd", False),
        ("Producer.ini", "Producer", "ini", True),
        ("C:\\models\\WindPark\\Producer.ini", "Producer", "ini", True),
        ("/models/Unit.1/Unit.1.dyd", "Unit.1", "dyd", True),
        ("/models/Unit.1/UnitX1.dyd", "Unit.1", "dyd", False),
    ],
)
def test_a_model_file_is_matched_by_its_own_name(path, filename, extension, matches):
    pattern = re.compile(file_checks.model_file_regex(extension, filename))

    assert bool(pattern.match(path)) is matches


def test_check_performance_model_accepts_a_complete_model(tmp_path):
    model_path = _write_model_files(tmp_path / "Dynawo")

    assert file_checks.check_performance_model(model_path) is None


# ---------------------------------------------------------------------------
# Curves configuration file
# ---------------------------------------------------------------------------


def test_check_curves_files_accepts_a_path_with_the_configuration():
    curves_path = _get_resources_path() / "Curves"

    assert file_checks.check_curves_files(None, curves_path, "") is None


def test_check_curves_files_without_curves_path_checks_nothing():
    assert file_checks.check_curves_files(None, None, "") is None


def test_check_curves_files_rejects_a_path_without_the_configuration():
    curves_path = _get_resources_path() / "Non-Curves"

    with pytest.raises(FileNotFoundError) as not_found_error:
        file_checks.check_curves_files(None, curves_path, "")

    assert "CurvesFiles.ini" in str(not_found_error.value)


def test_check_curves_files_generates_the_configuration_from_the_model(tmp_path, monkeypatch):
    created_curves = []
    monkeypatch.setattr(
        file_checks,
        "create_producer_curves",
        lambda model_path, curves_path, template, delivery, category: created_curves.append(
            template
        ),
    )
    model_path = _write_model_files(tmp_path / "Dynawo")

    with pytest.raises(FileNotFoundError):
        file_checks.check_curves_files(model_path, tmp_path / "Curves", "performance/SM")

    assert created_curves == ["performance_SM"]


def test_check_curves_files_generates_the_index_from_the_root_of_the_references(
    tmp_path, monkeypatch
):
    created_curves = []
    monkeypatch.setattr(
        file_checks,
        "create_producer_curves",
        lambda model_path, curves_path, template, delivery, category: created_curves.append(
            (curves_path, template, delivery)
        ),
    )
    model_path = _write_model_files(tmp_path / "Dynawo")

    with pytest.raises(FileNotFoundError):
        file_checks.check_curves_files(model_path, tmp_path / "References" / "G1", "model/BESS")

    assert created_curves == [(tmp_path / "References", "model_BESS", True)]


_EXAMPLES = Path(__file__).resolve().parents[3] / "examples" / "Model"


def _index(path: Path) -> configparser.ConfigParser:
    parser = configparser.ConfigParser(inline_comment_prefixes=("#",))
    parser.optionxform = str
    parser.read(path, encoding="utf-8")
    return parser


def _tests_of(index: configparser.ConfigParser) -> set:
    return {key.split(".")[0] for key in index["Curves-Files"]}


def test_an_empty_reference_directory_gets_the_index_of_its_model(tmp_path, caplog):
    """The unit of the Zone 1 of this model has the name of the Zone 3 one, so both zones share
    the directory of the reference curves, and one index holds them."""
    references = tmp_path / "References"
    references.mkdir()

    with pytest.raises(FileNotFoundError):
        file_checks.check_curves_files(
            _EXAMPLES / "Wind" / "IECB2015" / "Dynawo", references / "Producer", "model/PPM"
        )

    index = _index(references / "Producer" / "CurvesFiles.ini")
    assert _tests_of(index) == {"PCS_RTE-I16z1", "PCS_RTE-I16z3"}
    assert index.has_section("Curves-Dictionary-Zone1")
    assert index.has_section("Curves-Dictionary-Zone3")
    assert not (references / "Producer" / "Producer").exists()
    assert "complete it" in caplog.text


def test_each_unit_of_zone_1_gets_an_index_of_its_own(tmp_path):
    references = tmp_path / "References"
    references.mkdir()

    with pytest.raises(FileNotFoundError):
        file_checks.check_curves_files(
            _EXAMPLES / "Wind" / "WECC4" / "Dynawo", references / "Producer", "model/PPM"
        )

    zone3 = _index(references / "Producer" / "CurvesFiles.ini")
    assert _tests_of(zone3) == {"PCS_RTE-I16z3"}
    assert zone3.has_section("Curves-Dictionary-Zone3")
    for unit in ("Producer_G1", "Producer_G2"):
        zone1 = _index(references / unit / "CurvesFiles.ini")
        assert _tests_of(zone1) == {"PCS_RTE-I16z1"}
        assert zone1.has_section("Curves-Dictionary-Zone1")


def test_a_storage_model_gets_the_index_of_a_storage_unit(tmp_path):
    references = tmp_path / "References"
    references.mkdir()

    with pytest.raises(FileNotFoundError):
        file_checks.check_curves_files(
            _EXAMPLES / "BESS" / "WECC" / "Dynawo", references / "Producer", "model/BESS"
        )

    index = _index(references / "Producer" / "CurvesFiles.ini")
    assert "PCS_RTE-I16z3.PSetPointStep.Inc40Injection" in index["Curves-Files"]
    assert "PCS_RTE-I16z1.SetPointStep.Active" in index["Curves-Files"]
    assert "PCS_RTE-I16z1.SetPointStep.ActiveConsumption" not in index["Curves-Files"]


_FILLED_INDEX = "[Curves-Files]\nPCS_RTE-I16z1.SetPointStep.Active = Active\n"


def test_a_missing_index_leaves_the_indexes_of_the_other_units_as_they_are(tmp_path):
    references = tmp_path / "References"
    for unit in ("Producer_G1", "Producer_G2"):
        (references / unit).mkdir(parents=True)
        (references / unit / "CurvesFiles.ini").write_text(_FILLED_INDEX)

    with pytest.raises(FileNotFoundError):
        file_checks.check_curves_files(
            _EXAMPLES / "Wind" / "WECC4" / "Dynawo", references / "Producer", "model/PPM"
        )

    for unit in ("Producer_G1", "Producer_G2"):
        assert (references / unit / "CurvesFiles.ini").read_text() == _FILLED_INDEX
    assert _tests_of(_index(references / "Producer" / "CurvesFiles.ini")) == {"PCS_RTE-I16z3"}


def test_an_index_left_as_generated_stops_every_test_that_reads_it(tmp_path):
    """The PCS of a run check their units at the same time: the one that generates the index
    stops, and the others must not simulate against it while it names no curve file."""
    references = tmp_path / "References"
    model_path = _EXAMPLES / "Wind" / "IECB2015" / "Dynawo"
    with pytest.raises(FileNotFoundError):
        file_checks.check_curves_files(model_path, references / "Producer", "model/PPM")

    with pytest.raises(ValueError, match="names no curve file yet: complete it"):
        file_checks.check_curves_files(model_path, references / "Producer", "model/PPM")


def test_a_test_reading_the_index_another_is_writing_does_not_accept_it(tmp_path, monkeypatch):
    references = tmp_path / "References"
    model_path = _EXAMPLES / "Wind" / "IECB2015" / "Dynawo"
    readings = []

    def check_the_unit():
        try:
            return file_checks.check_curves_files(model_path, references / "Producer", "model/PPM")
        except (FileNotFoundError, ValueError) as stop:
            return stop

    class ReadWhileWritten:
        def __init__(self, stream):
            self._stream = stream

        def __enter__(self):
            return self

        def __exit__(self, *exception):
            self._stream.close()

        def write(self, text):
            if not readings:
                readings.append(None)
                readings[0] = check_the_unit()
            return self._stream.write(text)

    def open_read_while_written(file, mode="r", *args, **kwargs):
        stream = open(file, mode, *args, **kwargs)
        return ReadWhileWritten(stream) if "w" in mode else stream

    monkeypatch.setattr(producer_curves, "open", open_read_while_written, raising=False)

    written = check_the_unit()

    assert isinstance(written, FileNotFoundError) and written.filename == "CurvesFiles.ini"
    assert isinstance(readings[0], FileNotFoundError) and readings[0].filename == "CurvesFiles.ini"
    assert [path.name for path in (references / "Producer").iterdir()] == ["CurvesFiles.ini"]
    index = references / "Producer" / "CurvesFiles.ini"
    assert producer_curves.is_left_to_complete(index)
    assert _tests_of(_index(index)) == {"PCS_RTE-I16z1", "PCS_RTE-I16z3"}


def test_an_index_generated_and_completed_is_accepted(tmp_path):
    references = tmp_path / "References"
    model_path = _EXAMPLES / "Wind" / "IECB2015" / "Dynawo"
    with pytest.raises(FileNotFoundError):
        file_checks.check_curves_files(model_path, references / "Producer", "model/PPM")
    index = references / "Producer" / "CurvesFiles.ini"
    index.write_text(
        index.read_text().replace(
            "PCS_RTE-I16z3.PSetPointStep.Inc40 = ", "PCS_RTE-I16z3.PSetPointStep.Inc40 = Inc40"
        )
    )

    assert file_checks.check_curves_files(model_path, references / "Producer", "model/PPM") is None


def test_generating_the_index_leaves_the_records_of_the_producer_where_they_are(tmp_path):
    producer = tmp_path / "References" / "Producer"
    producer.mkdir(parents=True)
    for extension in ("csv", "dict"):
        (producer / f"PCS_RTE-I16z1.SetPointStep.Active.{extension}").write_text("")

    with pytest.raises(FileNotFoundError):
        file_checks.check_curves_files(
            _EXAMPLES / "Wind" / "WECC4" / "Dynawo", producer, "model/PPM"
        )

    assert {path.name for path in producer.iterdir()} == {
        "CurvesFiles.ini",
        "PCS_RTE-I16z1.SetPointStep.Active.csv",
        "PCS_RTE-I16z1.SetPointStep.Active.dict",
    }
    for unit in ("Producer_G1", "Producer_G2"):
        assert [path.name for path in (producer.parent / unit).iterdir()] == ["CurvesFiles.ini"]


# ---------------------------------------------------------------------------
# Performance curves
# ---------------------------------------------------------------------------


def test_check_performance_curves_accepts_a_configuration_with_its_directory(tmp_path):
    curves_path = tmp_path / "ProducerCurves"
    curves_path.mkdir()
    (curves_path / "Producer.ini").write_text("")
    (curves_path / "Producer").mkdir()

    assert file_checks.check_performance_curves(curves_path) is None


def test_check_performance_curves_rejects_a_path_without_configuration(tmp_path):
    curves_path = tmp_path / "ProducerCurves"
    curves_path.mkdir()

    with pytest.raises(FileNotFoundError) as not_found_error:
        file_checks.check_performance_curves(curves_path)

    assert "Configuration file is not present" in str(not_found_error.value)


def test_check_performance_curves_rejects_a_configuration_without_its_directory(tmp_path):
    curves_path = tmp_path / "ProducerCurves"
    curves_path.mkdir()
    (curves_path / "Producer.ini").write_text("")

    with pytest.raises(FileNotFoundError) as not_found_error:
        file_checks.check_performance_curves(curves_path)

    assert "Curves files for Producer" in str(not_found_error.value)


# ---------------------------------------------------------------------------
# Model validation curves
# ---------------------------------------------------------------------------


def _write_zone_curves(curves_path: Path, zone_name: str) -> None:
    zone_path = curves_path / zone_name
    zone_path.mkdir(parents=True)
    (zone_path / "Producer.ini").write_text("")
    (curves_path / "Producer").mkdir(exist_ok=True)


def test_check_zone_curves_and_references_accepts_a_complete_zone(tmp_path):
    curves_path = tmp_path / "ProducerCurves"
    _write_zone_curves(curves_path, "Zone1")
    reference_path = tmp_path / "ReferenceCurves"
    (reference_path / "Producer").mkdir(parents=True)

    assert (
        file_checks.check_zone_curves_and_references("Zone1", curves_path, reference_path) is None
    )


def test_check_zone_curves_and_references_rejects_a_missing_zone(tmp_path):
    curves_path = tmp_path / "ProducerCurves"
    curves_path.mkdir()

    with pytest.raises(FileNotFoundError) as not_found_error:
        file_checks.check_zone_curves_and_references("Zone1", curves_path, tmp_path / "Reference")

    assert "Zone1 configuration files not found" in str(not_found_error.value)


def test_check_zone_curves_and_references_rejects_a_zone_without_configuration(tmp_path):
    curves_path = tmp_path / "ProducerCurves"
    (curves_path / "Zone1").mkdir(parents=True)

    with pytest.raises(FileNotFoundError) as not_found_error:
        file_checks.check_zone_curves_and_references("Zone1", curves_path, tmp_path / "Reference")

    assert "Zone1 configuration files not found" in str(not_found_error.value)


def test_check_zone_curves_and_references_rejects_a_configuration_without_its_directory(tmp_path):
    curves_path = tmp_path / "ProducerCurves"
    (curves_path / "Zone1").mkdir(parents=True)
    (curves_path / "Zone1" / "Producer.ini").write_text("")

    with pytest.raises(FileNotFoundError) as not_found_error:
        file_checks.check_zone_curves_and_references("Zone1", curves_path, tmp_path / "Reference")

    assert "Curves files for Producer" in str(not_found_error.value)


def test_check_zone_curves_and_references_warns_about_missing_references(tmp_path, sanity_logs):
    curves_path = tmp_path / "ProducerCurves"
    _write_zone_curves(curves_path, "Zone1")
    reference_path = tmp_path / "ReferenceCurves"
    reference_path.mkdir()

    file_checks.check_zone_curves_and_references("Zone1", curves_path, reference_path)

    assert any("Reference curves for Producer" in log.message for log in sanity_logs.records)


def test_check_validation_curves_checks_both_zones(tmp_path):
    curves_path = tmp_path / "ProducerCurves"
    _write_zone_curves(curves_path, "Zone1")
    reference_path = tmp_path / "ReferenceCurves"
    (reference_path / "Producer").mkdir(parents=True)

    with pytest.raises(FileNotFoundError) as not_found_error:
        file_checks.check_validation_curves(curves_path, reference_path)

    assert "Zone3 configuration files not found" in str(not_found_error.value)


# ---------------------------------------------------------------------------
# Model validation model
# ---------------------------------------------------------------------------


def _write_validation_model(model_path: Path) -> Path:
    _write_model_files(model_path / "Zone3")
    _write_model_files(model_path / "Zone1", "Producer_G1")
    return model_path


def test_check_validation_model_accepts_a_model_with_one_generator_per_zone(tmp_path):
    model_path = _write_validation_model(tmp_path / "Dynawo")
    reference_path = tmp_path / "ReferenceCurves"
    (reference_path / "Producer").mkdir(parents=True)
    (reference_path / "Producer_G1").mkdir()

    assert (
        file_checks.check_validation_model(
            model_path, reference_path, 1, ["Producer"], ["Producer_G1"]
        )
        is None
    )


def test_check_validation_model_rejects_a_generator_count_mismatch(tmp_path):
    model_path = _write_validation_model(tmp_path / "Dynawo")
    reference_path = tmp_path / "ReferenceCurves"
    reference_path.mkdir()

    with pytest.raises(ValueError) as count_error:
        file_checks.check_validation_model(
            model_path, reference_path, 2, ["Producer"], ["Producer_G1"]
        )

    assert "count mismatch" in str(count_error.value)


def test_check_validation_model_warns_about_unexpected_reference_curves(tmp_path, sanity_logs):
    model_path = _write_validation_model(tmp_path / "Dynawo")
    reference_path = tmp_path / "ReferenceCurves"
    (reference_path / "Producer_G2").mkdir(parents=True)

    file_checks.check_validation_model(
        model_path, reference_path, 1, ["Producer"], ["Producer_G1"]
    )

    assert any("Producer_G2 has not Reference" in log.message for log in sanity_logs.records)


def test_check_validation_model_ignores_loose_files_in_the_reference_path(tmp_path, sanity_logs):
    model_path = _write_validation_model(tmp_path / "Dynawo")
    reference_path = tmp_path / "ReferenceCurves"
    reference_path.mkdir(parents=True)
    (reference_path / "README.txt").write_text("")

    file_checks.check_validation_model(
        model_path, reference_path, 1, ["Producer"], ["Producer_G1"]
    )

    assert sanity_logs.records == []


def test_check_validation_model_accepts_a_missing_reference_path_it_does_not_need(tmp_path):
    model_path = _write_validation_model(tmp_path / "Dynawo")

    assert (
        file_checks.check_validation_model(
            model_path,
            tmp_path / "ReferenceCurves",
            1,
            ["Producer"],
            ["Producer_G1"],
            reference_curves_required=False,
        )
        is None
    )


def test_check_validation_model_rejects_a_missing_reference_path_it_needs(tmp_path):
    model_path = _write_validation_model(tmp_path / "Dynawo")

    with pytest.raises(FileNotFoundError, match="ReferenceCurves"):
        file_checks.check_validation_model(
            model_path, tmp_path / "ReferenceCurves", 1, ["Producer"], ["Producer_G1"]
        )

    assert not (tmp_path / "ReferenceCurves").exists()


# ---------------------------------------------------------------------------
# Curves metadata
# ---------------------------------------------------------------------------


def test_check_curves_metadata_accepts_filled_dictionaries(tmp_path):
    curves_path = tmp_path / "ReferenceCurves"
    _write_curves_dict(curves_path / "Producer", "PCS_RTE-I16z3.Bm.Oc", _FILLED_METADATA)

    assert file_checks.check_curves_metadata(curves_path) is None


def test_check_curves_metadata_without_paths_checks_nothing():
    assert file_checks.check_curves_metadata(None, None) is None


def test_check_curves_metadata_names_the_dictionary_and_the_options(tmp_path, sanity_logs):
    """Guards against issue #481: the run aborted without naming file nor option."""
    curves_path = tmp_path / "ReferenceCurves"
    dict_file = _write_curves_dict(
        curves_path / "Producer", "PCS_RTE-I16z3.Bm.Oc", _UNFILLED_METADATA
    )

    with pytest.raises(ValueError):
        file_checks.check_curves_metadata(curves_path)

    reported = "\n".join(log.message for log in sanity_logs.records)
    assert str(dict_file) in reported
    assert "is_field_measurements, sim_t_event_start, fault_duration" in reported


def test_check_curves_metadata_ignores_the_sampling_frequency(tmp_path):
    """The sampling frequency of a CSV file is not read from the dictionary."""
    curves_path = tmp_path / "ReferenceCurves"
    _write_curves_dict(
        curves_path / "Producer",
        "PCS_RTE-I16z3.Bm.Oc",
        _FILLED_METADATA.replace("frequency_sampling = 15", "frequency_sampling ="),
    )

    assert file_checks.check_curves_metadata(curves_path) is None


def test_check_curves_metadata_reports_every_unfilled_dictionary(tmp_path, sanity_logs):
    producer_curves_path = tmp_path / "ProducerCurves"
    reference_curves_path = tmp_path / "ReferenceCurves"
    _write_curves_dict(producer_curves_path / "Producer", "PCS_RTE-I2.Bm.Oc", _UNFILLED_METADATA)
    _write_curves_dict(
        reference_curves_path / "Producer_G1", "PCS_RTE-I16z1.Bm.Oc", _UNFILLED_METADATA
    )
    _write_curves_dict(
        reference_curves_path / "Producer_G2", "PCS_RTE-I16z1.Bm.Oc", _FILLED_METADATA
    )

    with pytest.raises(ValueError):
        file_checks.check_curves_metadata(producer_curves_path, reference_curves_path)

    reported = "\n".join(log.message for log in sanity_logs.records)
    assert "PCS_RTE-I2.Bm.Oc.dict" in reported
    assert "Producer_G1/PCS_RTE-I16z1.Bm.Oc.dict" in reported
    assert "Producer_G2" not in reported


def test_check_curves_metadata_skips_an_unreadable_dictionary(tmp_path):
    """An unreadable dictionary is reported by the importer, for each operating condition."""
    curves_path = tmp_path / "ReferenceCurves" / "Producer"
    curves_path.mkdir(parents=True)
    (curves_path / "PCS_RTE-I16z3.Bm.Oc.dict").write_text("sim_t_event_start =\n")

    assert file_checks.check_curves_metadata(tmp_path / "ReferenceCurves") is None


def test_check_validation_model_accepts_zone3_alone_when_no_pcs_of_zone_1_runs(tmp_path):
    model_path = tmp_path / "Dynawo"
    _write_model_files(model_path / "Zone3")
    reference_path = tmp_path / "ReferenceCurves"
    (reference_path / "Producer").mkdir(parents=True)

    assert (
        file_checks.check_validation_model(
            model_path, reference_path, 2, ["Producer"], [], zone1_required=False
        )
        is None
    )


def test_check_validation_model_demands_zone1_when_a_pcs_of_zone_1_runs(tmp_path):
    model_path = tmp_path / "Dynawo"
    _write_model_files(model_path / "Zone3")
    reference_path = tmp_path / "ReferenceCurves"
    reference_path.mkdir()

    with pytest.raises(FileNotFoundError) as not_found_error:
        file_checks.check_validation_model(model_path, reference_path, 2, ["Producer"], [])

    assert str(not_found_error.value) == (
        f"The producer has no Zone1 model in {model_path / 'Zone1'}: the PCS of zone 1 need it."
    )


def test_check_validation_curves_accepts_zone3_alone_when_no_pcs_of_zone_1_runs(tmp_path):
    curves_path = tmp_path / "ProducerCurves"
    _write_zone_curves(curves_path, "Zone3")
    reference_path = tmp_path / "ReferenceCurves"
    (reference_path / "Producer").mkdir(parents=True)

    assert (
        file_checks.check_validation_curves(curves_path, reference_path, zone1_required=False)
        is None
    )


@pytest.mark.parametrize(
    "category, test, other",
    [("C", "S_Fault4", "ThreePhaseFault"), ("B", "ThreePhaseFault", "S_Fault4")],
)
def test_a_storage_gets_the_index_of_the_fiche_its_category_runs(tmp_path, category, test, other):
    """#835: under the revision 20260723 a storage of type C or D runs the Fiche I16.2 in Zone 1,
    and its generated index has to ask for those tests, not the ones of the Fiche I16.1."""
    selected = config.get_value("DTR", "current", "")
    config.set_value("DTR", "current", "20260723")
    config.load_dtr_delta_config("20260723")
    references = tmp_path / "References"
    references.mkdir()
    try:
        with pytest.raises(FileNotFoundError):
            file_checks.check_curves_files(
                _EXAMPLES / "BESS" / "GridFormingDroop" / "Dynawo",
                references / "Producer",
                "model/BESS",
                category,
            )
    finally:
        config.set_value("DTR", "current", selected)
        config.load_dtr_delta_config(selected)

    zone1 = _index(references / "Producer" / "CurvesFiles.ini")["Curves-Files"]
    assert any(key.startswith(f"PCS_RTE-I16z1.{test}.") for key in zone1)
    assert not any(key.startswith(f"PCS_RTE-I16z1.{other}.") for key in zone1)
