#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# (c) 2025 RTE
# Developed by Grupo AIA
#     marinjl@aia.es
#     omsg@aia.es
#     demiguelm@aia.es
#
"""Tests for the ModelProducer helpers."""

import configparser
import re
import shutil
from pathlib import Path

import pytest
from tests.dycov.utils import MODEL, listed_in_order

from dycov.configuration.cfg import Config
from dycov.core.global_variables import (
    ELECTRIC_PERFORMANCE_BESS,
    ELECTRIC_PERFORMANCE_PPM,
    MODEL_VALIDATION,
    MODEL_VALIDATION_BESS,
    MODEL_VALIDATION_PPM,
)
from dycov.model.parameters import GenParams, Terminal
from dycov.validate import producer as producer_module
from dycov.validate.producer import ModelProducer

_PRODUCER_INI = """[DEFAULT]
p_max_injection = 80
u_nom = 225
q_max = 40
q_min = -40
topology = S
"""


def _producer_reading(
    monkeypatch, ini_text: str, sim_type: int = MODEL_VALIDATION_PPM
) -> ModelProducer:
    producer = ModelProducer.__new__(ModelProducer)
    producer._s_nref = 100.0
    producer._sim_type = sim_type
    producer_config = configparser.ConfigParser()
    producer_config.read_string(ini_text)
    monkeypatch.setattr(producer, "_ModelProducer__read_producer_ini", lambda: producer_config)
    producer._ModelProducer__init_parameters()
    return producer


def _make_generator(converter_lv_control: bool, reference_impedance: complex = 0j) -> GenParams:
    return GenParams(
        id="PV_Array",
        lib="",
        terminals=(Terminal(connected_equipment=""),),
        par_id="",
        s_nom=100.0,
        i_max=1.0,
        p=0.0,
        q=0.0,
        voltage_droop=0.0,
        use_voltage_droop=False,
        converter_lv_control=converter_lv_control,
        reference_impedance=reference_impedance,
    )


def _producer_with_curves(curves_path: Path) -> ModelProducer:
    producer = ModelProducer.__new__(ModelProducer)
    producer._producer_model_path = None
    producer._producer_curves_path = curves_path
    return producer


def _curves_tree(root: Path) -> Path:
    curves_path = root / "ProducerCurves"
    for folder in ("Producer", "Zone1", "Zone3"):
        (curves_path / folder).mkdir(parents=True)
    (curves_path / "Zone3" / "Producer.ini").write_text("[DEFAULT]\n")
    return curves_path


def _producer_with_model(*generators: GenParams) -> ModelProducer:
    producer = ModelProducer.__new__(ModelProducer)
    producer._is_dynawo_model = True
    producer.generators = list(generators)
    return producer


def test_the_producer_gives_the_category_of_its_unit(monkeypatch):
    """The DTR of 15/02/2024 makes every unit above 110 kV a type D."""
    producer = _producer_reading(monkeypatch, _PRODUCER_INI)

    assert producer.get_category() == "D"


def test_the_category_of_a_unit_below_110_kv_follows_its_power(monkeypatch):
    ini = _PRODUCER_INI.replace("u_nom = 225", "u_nom = 90")

    assert _producer_reading(monkeypatch, ini).get_category() == "D"
    assert (
        _producer_reading(
            monkeypatch, ini.replace("p_max_injection = 80", "p_max_injection = 20")
        ).get_category()
        == "C"
    )


def test_s_nom_pu_is_snom_over_snref():
    producer = ModelProducer.__new__(ModelProducer)
    producer.s_nom = 180.0
    producer._s_nref = 100.0

    assert producer.s_nom_pu == pytest.approx(1.8)


def test_init_reads_s_nref_from_the_dynawo_section(monkeypatch):
    monkeypatch.setattr(
        Config,
        "get_float",
        lambda self, section, key, default: (
            90.0 if (section, key) == ("Dynawo", "s_nref") else default
        ),
    )

    producer = ModelProducer(None, None, None, -1)

    assert producer._s_nref == pytest.approx(90.0)


def test_minimum_active_power_is_read_in_pu_of_s_nref(monkeypatch):
    producer = _producer_reading(
        monkeypatch,
        _PRODUCER_INI + "p_min_injection = 8\np_min_consumption = 4\n",
    )

    assert producer.p_min_injection_pu == pytest.approx(0.08)
    assert producer.p_min_consumption_pu == pytest.approx(0.04)


def test_minimum_active_power_is_zero_when_the_ini_does_not_declare_it(monkeypatch):
    producer = _producer_reading(monkeypatch, _PRODUCER_INI)

    assert producer.p_min_injection_pu == 0.0
    assert producer.p_min_consumption_pu == 0.0


def test_a_key_of_the_retired_naming_is_rejected_by_the_name_to_use(monkeypatch):
    ini_text = _PRODUCER_INI.replace("u_nom = 225", "u_nom_at_PDR = 225")

    with pytest.raises(ValueError, match="migrate_inputs.*rename it to u_nom"):
        _producer_reading(monkeypatch, ini_text)


def test_a_missing_magnitude_is_reported_by_its_name(monkeypatch):
    ini_text = _PRODUCER_INI.replace("q_max = 40\n", "")

    with pytest.raises(ValueError, match="must specify the q_max"):
        _producer_reading(monkeypatch, ini_text)


def test_storage_must_declare_the_consumption_limit(monkeypatch):
    with pytest.raises(ValueError, match="must specify the p_max_consumption"):
        _producer_reading(monkeypatch, _PRODUCER_INI, MODEL_VALIDATION_BESS)


def _performance_producer(
    monkeypatch, ini_text: str, model: bool, kinds: tuple, others: dict = None
) -> ModelProducer:
    """A producer whose kind of unit a performance verification is about to read, from its
    model (the generators of its DYD) or from the INI beside its curves. The directory holds
    the producer Producer, described by ini_text, and the others, each described by its text."""
    producer = ModelProducer.__new__(ModelProducer)
    producer._s_nref = 100.0
    producer._sim_type = None
    producer._zone = 0
    producer._filename = None
    producer._installation_category = None
    producer._installation_categories = {}
    producer._is_dynawo_model = model
    producer._producer_model_path = Path("Model") if model else None
    producer._producer_curves_path = None if model else Path("ProducerCurves")
    configs = {}
    for name, text in {"Producer": ini_text, **(others or {})}.items():
        configs[name] = configparser.ConfigParser()
        configs[name].read_string(text)
    monkeypatch.setattr(
        producer,
        "_ModelProducer__read_producer_ini",
        lambda: configs[producer._filename or "Producer"],
    )
    monkeypatch.setattr(producer, "get_filenames", lambda zone=0: sorted(configs))
    monkeypatch.setattr(producer, "get_producer_dyd", lambda: Path("Producer.dyd"))
    monkeypatch.setattr(producer, "get_producer_par", lambda: Path("Producer.par"))
    monkeypatch.setattr(producer_module.file_checks, "check_performance_model", lambda path: None)
    monkeypatch.setattr(producer_module.file_checks, "check_performance_curves", lambda path: None)
    monkeypatch.setattr(
        producer_module.model_parameters, "get_producer_values", lambda *args: ([],) * 6
    )
    monkeypatch.setattr(
        producer_module.parameter_checks, "check_producer_params_consistency", lambda *a, **k: None
    )
    monkeypatch.setattr(producer_module.parameter_checks, "check_generators", lambda gens: kinds)
    return producer


_STORAGE = (0, 0, 1)
_POWER_PARK = (0, 1, 0)


@pytest.mark.parametrize("model", [True, False], ids=["model", "curves"])
def test_storage_performance_must_declare_the_consumption_limit(monkeypatch, model):
    producer = _performance_producer(
        monkeypatch, _PRODUCER_INI + "generator_type = BESS\n", model, _STORAGE
    )

    with pytest.raises(ValueError, match="must specify the p_max_consumption"):
        producer._ModelProducer__set_electric_performance_type()


@pytest.mark.parametrize("model", [True, False], ids=["model", "curves"])
def test_storage_performance_with_the_retired_name_points_to_the_migration(monkeypatch, model):
    producer = _performance_producer(
        monkeypatch,
        _PRODUCER_INI + "generator_type = BESS\np_max_consumption_at_PDR = 60\n",
        model,
        _STORAGE,
    )

    with pytest.raises(ValueError, match="p_max_consumption_at_PDR.*migrate_inputs"):
        producer._ModelProducer__set_electric_performance_type()


@pytest.mark.parametrize("model", [True, False], ids=["model", "curves"])
def test_storage_performance_runs_with_the_consumption_limit(monkeypatch, model):
    producer = _performance_producer(
        monkeypatch,
        _PRODUCER_INI + "generator_type = BESS\np_max_consumption = 60\n",
        model,
        _STORAGE,
    )

    producer._ModelProducer__set_electric_performance_type()

    assert producer.get_sim_type() == ELECTRIC_PERFORMANCE_BESS


@pytest.mark.parametrize("model", [True, False], ids=["model", "curves"])
@pytest.mark.parametrize("p_max_injection, category", [(15, "B"), (40, "C"), (60, "D")])
def test_storage_performance_takes_the_category_the_dtr_gives_the_installation(
    monkeypatch, model, p_max_injection, category
):
    """The fiches of a storage installation depend on its category, which a performance
    verification reads from the INI of the installation: at 225 kV it is of type B below 18 MW,
    C below 50 MW and D above."""
    producer = _performance_producer(
        monkeypatch,
        _PRODUCER_INI.replace("= 80", f"= {p_max_injection}")
        + "generator_type = BESS\np_max_consumption = 60\n",
        model,
        _STORAGE,
    )

    producer._ModelProducer__set_electric_performance_type()

    assert producer.get_installation_category("Producer") == category


@pytest.mark.parametrize("model", [True, False], ids=["model", "curves"])
def test_each_producer_of_a_performance_directory_takes_the_category_of_its_installation(
    monkeypatch, model
):
    """A directory may hold several producers, each an installation described by the INI of its
    name, so each takes the category of its own."""
    storage = "generator_type = BESS\np_max_consumption = 60\n"
    producer = _performance_producer(
        monkeypatch,
        _PRODUCER_INI.replace("= 80", "= 15") + storage,
        model,
        _STORAGE,
        others={"Other": _PRODUCER_INI.replace("= 80", "= 40") + storage},
    )

    producer._ModelProducer__set_electric_performance_type()

    assert producer.get_installation_category("Producer") == "B"
    assert producer.get_installation_category("Other") == "C"
    assert producer._filename is None


@pytest.mark.parametrize("model", [True, False], ids=["model", "curves"])
def test_the_category_of_another_storage_producer_does_not_ask_for_its_consumption(
    monkeypatch, model
):
    producer = _performance_producer(
        monkeypatch,
        _PRODUCER_INI + "generator_type = BESS\np_max_consumption = 60\n",
        model,
        _STORAGE,
        others={"Other": _PRODUCER_INI.replace("= 80", "= 15") + "generator_type = BESS\n"},
    )

    producer._ModelProducer__set_electric_performance_type()

    assert producer.get_installation_category("Other") == "B"


def test_a_unit_of_a_model_validation_takes_the_category_of_the_installation():
    """Zone 1 holds units, named apart from the installation their Zone 3 describes."""
    producer = ModelProducer.__new__(ModelProducer)
    producer._installation_category = "C"
    producer._installation_categories = {}

    assert producer.get_installation_category("Producer_G1") == "C"
    assert producer.get_installation_category() == "C"


@pytest.mark.parametrize("model", [True, False], ids=["model", "curves"])
def test_a_performance_producer_whose_ini_lacks_the_magnitudes_of_its_category_stops(
    monkeypatch, model
):
    storage = "generator_type = BESS\np_max_consumption = 60\n"
    producer = _performance_producer(
        monkeypatch,
        _PRODUCER_INI + storage,
        model,
        _STORAGE,
        others={"Other": _PRODUCER_INI.replace("u_nom = 225\n", "") + storage},
    )

    with pytest.raises(ValueError, match="must specify the u_nom"):
        producer._ModelProducer__set_electric_performance_type()


@pytest.mark.parametrize("model", [True, False], ids=["model", "curves"])
def test_power_park_performance_needs_no_consumption_limit(monkeypatch, model):
    producer = _performance_producer(
        monkeypatch, _PRODUCER_INI + "generator_type = PPM\n", model, _POWER_PARK
    )

    producer._ModelProducer__set_electric_performance_type()

    assert producer.get_sim_type() == ELECTRIC_PERFORMANCE_PPM


def test_the_operating_mode_selects_the_active_power_limits(monkeypatch):
    producer = _producer_reading(
        monkeypatch,
        _PRODUCER_INI + "p_max_consumption = 60\np_min_injection = 8\np_min_consumption = 4\n",
    )

    producer.set_consumption(False)
    injection = (producer.p_max_pu, producer.p_min_pu)
    producer.set_consumption(True)
    consumption = (producer.p_max_pu, producer.p_min_pu)

    assert injection == pytest.approx((0.8, 0.08))
    assert consumption == pytest.approx((-0.6, -0.04))


@pytest.mark.parametrize("converter_lv_control", [True, False])
def test_the_controlled_node_is_the_converter_lv_control_flag_of_the_model(converter_lv_control):
    producer = _producer_with_model(_make_generator(converter_lv_control))

    assert producer.controls_internal_node2() is converter_lv_control


def test_the_controlled_node_is_internal_node1_when_a_unit_controls_it():
    producer = _producer_with_model(_make_generator(True), _make_generator(False))

    assert producer.controls_internal_node2() is False


def test_a_unit_that_takes_its_references_behind_its_own_transformer_controls_internal_node2():
    """#813: the droop Grid Forming converter of Dynawo keeps its transformer inside, so it needs
    no external one (ConverterLVControl false), and controls the filter capacitor before it."""
    producer = _producer_with_model(_make_generator(False, complex(0.003, 0.15)))

    assert producer.controls_internal_node2() is True


def test_the_controlled_node_keeps_the_flag_default_for_curves_without_a_model():
    producer = ModelProducer.__new__(ModelProducer)
    producer._is_dynawo_model = False

    assert producer.controls_internal_node2() is True


def _model_in(model_path: Path, zone: int = 0, filename=None) -> ModelProducer:
    producer = ModelProducer.__new__(ModelProducer)
    producer._producer_model_path = model_path
    producer._producer_curves_path = None
    producer._zone = zone
    producer._filename = filename
    return producer


@pytest.mark.parametrize("reverse", [False, True], ids=["dyd listed first", "par listed first"])
@pytest.mark.parametrize("folder", ["WindPark", "IECPark", "partage", "Model_dyd"])
def test_the_model_files_are_found_whatever_the_folder_is_called(
    tmp_path, monkeypatch, folder, reverse
):
    model_path = tmp_path / folder
    model_path.mkdir()
    for extension in ("dyd", "par", "ini"):
        (model_path / f"Producer.{extension}").write_text("[DEFAULT]\n")
    (model_path / "LHVRT.txt").write_text("")
    listed_in_order(monkeypatch, reverse)
    producer = _model_in(model_path)

    assert producer.get_producer_dyd().name == "Producer.dyd"
    assert producer.get_producer_par().name == "Producer.par"
    assert producer.get_filenames() == ["Producer"]


@pytest.mark.parametrize("reverse", [False, True], ids=["listed first", "listed last"])
def test_a_unit_is_not_taken_for_one_whose_name_ends_with_it(tmp_path, monkeypatch, reverse):
    zone1 = tmp_path / "Dynawo" / "Zone1"
    zone1.mkdir(parents=True)
    for unit, p_max in (("G1", 10), ("WG1", 20)):
        for extension in ("dyd", "par", "ini"):
            (zone1 / f"{unit}.{extension}").write_text(f"[DEFAULT]\np_max_injection = {p_max}\n")
    listed_in_order(monkeypatch, reverse)
    producer = _model_in(tmp_path / "Dynawo", zone=1, filename="G1")

    assert producer.get_producer_dyd().name == "G1.dyd"
    assert producer.get_producer_par().name == "G1.par"
    assert producer._ModelProducer__read_producer_ini().get("DEFAULT", "p_max_injection") == "10"


def test_get_filenames_of_a_zone_not_delivered_is_empty(tmp_path):
    (tmp_path / "Zone3").mkdir()
    (tmp_path / "Zone3" / "Producer.dyd").write_text("")
    producer = ModelProducer.__new__(ModelProducer)
    producer._producer_model_path = tmp_path
    producer._producer_curves_path = None

    assert producer.get_filenames(zone=1) == []
    assert producer.get_filenames(zone=3) == ["Producer"]


def test_get_filenames_skips_the_zone_folders_of_the_curves_directory(tmp_path):
    producer = _producer_with_curves(_curves_tree(tmp_path))

    assert producer.get_filenames() == ["Producer"]


@pytest.mark.parametrize("enclosing_folder", ["Zone1_validation_file", "Zone3_case"])
def test_get_filenames_ignores_a_zone_name_above_the_curves_directory(tmp_path, enclosing_folder):
    producer = _producer_with_curves(_curves_tree(tmp_path / enclosing_folder))

    assert producer.get_filenames() == ["Producer"]


_CONSUMPTION = "p_max_consumption = 80\n"


def _producer_reading_its_zone3(tmp_path: Path, zone3_ini: str) -> ModelProducer:
    curves_path = _curves_tree(tmp_path)
    (curves_path / "Zone3" / "Producer.ini").write_text(zone3_ini)
    producer = _producer_with_curves(curves_path)
    producer._filename = None
    producer._zone = 0
    return producer


@pytest.mark.parametrize("p_max_injection, category", [(15, "B"), (40, "C"), (60, "D")])
def test_a_storage_installation_takes_the_category_the_dtr_gives_its_zone3(
    tmp_path, p_max_injection, category
):
    """A storage installation at 225 kV is of type B below 18 MW, C below 50 MW and D above."""
    zone3_ini = _PRODUCER_INI.replace("= 80", f"= {p_max_injection}") + _CONSUMPTION
    producer = _producer_reading_its_zone3(tmp_path, zone3_ini)
    producer._sim_type = MODEL_VALIDATION_BESS

    assert producer._ModelProducer__read_installation_category(zone=3, filename=None) == category


@pytest.mark.parametrize(
    "zone3_ini, message",
    [
        (_PRODUCER_INI.replace("u_nom = 225\n", ""), "must specify the u_nom"),
        (_PRODUCER_INI.replace("u_nom =", "u_nom_at_PDR ="), "dycov migrate_inputs"),
    ],
)
def test_the_category_of_the_installation_asks_for_what_its_zone3_lacks(
    tmp_path, zone3_ini, message
):
    """Curves delivered without a model reach the category before anything else reads their
    Zone 3, so it is there that a missing or retired parameter is told."""
    producer = _producer_reading_its_zone3(tmp_path, zone3_ini)
    producer._sim_type = MODEL_VALIDATION_PPM

    with pytest.raises(ValueError, match=message):
        producer._ModelProducer__read_installation_category(zone=3, filename=None)


def test_the_category_of_the_installation_ignores_the_zone_in_preparation(tmp_path):
    """A unit of Zone 1 is smaller than its installation, and the fiche follows the latter."""
    producer = _producer_reading_its_zone3(tmp_path, _PRODUCER_INI + _CONSUMPTION)
    producer._sim_type = MODEL_VALIDATION_BESS
    producer._zone = 1

    assert producer._ModelProducer__read_installation_category(zone=3, filename=None) == "D"
    assert producer._zone == 1


def test_the_effective_reactance_of_a_grid_forming_unit_is_read_from_its_ini(monkeypatch):
    producer = _producer_reading(monkeypatch, _PRODUCER_INI + "[GFM Parameters]\nXeff = 0.27\n")

    assert producer.x_eff == pytest.approx(0.27)


def test_a_unit_that_declares_no_effective_reactance_has_none(monkeypatch):
    producer = _producer_reading(monkeypatch, _PRODUCER_INI)

    assert producer.x_eff is None


def test_the_ini_of_a_producer_is_the_one_named_after_it(tmp_path):
    curves_path = _curves_tree(tmp_path)
    (curves_path / "BigProducer.ini").write_text("")
    producer = _producer_with_curves(curves_path)

    assert producer.get_producer_ini(0, "Producer") is None
    (curves_path / "Producer.ini").write_text("")
    assert producer.get_producer_ini(0, "Producer") == (curves_path / "Producer.ini").resolve()


def test_get_filenames_skips_a_folder_of_the_curves_that_no_ini_describes(tmp_path, caplog):
    """#687: the Results a run leaves next to the INI is no producer, and stops nothing."""
    (tmp_path / "Producer").mkdir()
    (tmp_path / "Producer.ini").write_text("[DEFAULT]\n")
    (tmp_path / "Results").mkdir()
    producer = _producer_with_curves(tmp_path)

    assert producer.get_filenames() == ["Producer"]
    assert producer.get_filenames() == ["Producer"]
    assert caplog.text.count(f"{tmp_path / 'Results'} is skipped") == 1


def test_get_filenames_of_the_curves_reads_the_ini_of_the_zone(tmp_path, caplog):
    curves_path = tmp_path / "ProducerCurves"
    for folder in ("Producer", "Zone3"):
        (curves_path / folder).mkdir(parents=True)
    (curves_path / "Zone3" / "Producer.INI").write_text("[DEFAULT]\n")
    producer = _producer_with_curves(curves_path)

    assert producer.get_filenames(zone=1) == []
    assert producer.get_filenames(zone=3) == ["Producer"]
    assert "is skipped" not in caplog.text


def test_a_missing_producer_ini_is_reported_by_its_name_and_directory(tmp_path):
    (tmp_path / "Producer.dyd").write_text("")
    producer = _model_in(tmp_path, 0)

    with pytest.raises(FileNotFoundError) as error:
        producer._ModelProducer__read_producer_ini()

    assert str(error.value) == f"The producer has no Producer.ini in {tmp_path}"


def test_a_missing_ini_of_a_unit_names_the_unit_and_its_zone(tmp_path):
    zone1 = tmp_path / "Zone1"
    zone1.mkdir()
    (zone1 / "Producer_G2.ini").write_text("[DEFAULT]\n")
    producer = _model_in(tmp_path, 1, "Producer_G1")

    with pytest.raises(
        FileNotFoundError, match=rf"no Producer_G1\.ini in {re.escape(str(zone1))}$"
    ):
        producer._ModelProducer__read_producer_ini()


@pytest.mark.parametrize("extension", ["dyd", "par"])
def test_a_missing_model_file_is_reported_by_its_extension(tmp_path, extension):
    zone3 = tmp_path / "Zone3"
    zone3.mkdir()
    (zone3 / "Producer.ini").write_text("[DEFAULT]\n")
    producer = _model_in(tmp_path, 3)

    with pytest.raises(
        FileNotFoundError, match=rf"no \.{extension} file in {re.escape(str(zone3))}$"
    ):
        getattr(producer, f"get_producer_{extension}")()


def test_the_files_present_are_found_whatever_the_case_of_their_extension(tmp_path):
    (tmp_path / "Producer.INI").write_text("[DEFAULT]\np_max_injection = 80\n")
    (tmp_path / "Plant.Dyd").write_text("")
    producer = _model_in(tmp_path, 0)

    assert producer._ModelProducer__read_producer_ini().get("DEFAULT", "p_max_injection") == "80"
    assert producer.get_producer_dyd() == tmp_path.resolve() / "Plant.Dyd"


def test_a_unit_model_without_its_zone3_dyd_is_told_so_before_any_unit_file(tmp_path):
    examples = Path(__file__).resolve().parents[3] / "examples"
    model = shutil.copytree(examples / "Model" / "Wind" / "WECC4" / "Dynawo", tmp_path / "Dynawo")
    (model / "Zone3" / "Producer.dyd").unlink()
    producer = _model_in(model)
    producer._s_nref = 100.0
    producer._sim_type = MODEL_VALIDATION_PPM

    with pytest.raises(FileNotFoundError) as error:
        producer._ModelProducer__set_dynawo_model_validation_type()

    assert str(error.value) == f"The producer has no .dyd file in {model / 'Zone3'}"


@pytest.mark.parametrize("written", ["", "   "])
def test_an_effective_reactance_left_empty_is_not_given(monkeypatch, written):
    producer = _producer_reading(
        monkeypatch, _PRODUCER_INI + f"[GFM Parameters]\nXeff ={written}\n"
    )

    assert producer.x_eff is None


def test_the_optional_numbers_of_the_ini_left_empty_take_their_defaults(monkeypatch):
    ini = _PRODUCER_INI.replace(
        "[DEFAULT]\n", "[DEFAULT]\np_min_injection =\np_min_consumption =\np_max_consumption =\n"
    )
    producer = _producer_reading(monkeypatch, ini)

    assert (
        producer.p_min_injection_pu,
        producer.p_min_consumption_pu,
        producer.p_max_consumption_pu,
    ) == (0.0, 0.0, 0.0)


def test_a_nominal_power_left_empty_is_the_base_of_the_system(monkeypatch):
    producer = _producer_reading(monkeypatch, _PRODUCER_INI + "s_nom =\n")

    assert producer.s_nom == 100.0


_IEC_MODEL = MODEL / "Wind" / "IECB2015" / "Dynawo"


def test_a_run_that_only_keeps_its_curves_simulates_a_unit_without_reference_curves(tmp_path):
    references = tmp_path / "ReferenceCurves"
    producer = ModelProducer(
        _IEC_MODEL, None, references, MODEL_VALIDATION, reference_curves_required=False
    )

    producer.set_zone(3, "Producer")

    assert not references.exists()


def test_a_validation_stops_at_a_unit_without_reference_curves(tmp_path):
    references = tmp_path / "ReferenceCurves"
    references.mkdir()
    producer = ModelProducer(_IEC_MODEL, None, references, MODEL_VALIDATION)

    with pytest.raises(FileNotFoundError):
        producer.set_zone(3, "Producer")

    assert (references / "Producer" / "CurvesFiles.ini").exists()


def test_a_validation_stops_at_reference_curves_that_do_not_exist(tmp_path):
    references = tmp_path / "ReferenceCurves"

    with pytest.raises(FileNotFoundError, match="ReferenceCurves"):
        ModelProducer(_IEC_MODEL, None, references, MODEL_VALIDATION).set_zone(3, "Producer")

    assert not references.exists()
