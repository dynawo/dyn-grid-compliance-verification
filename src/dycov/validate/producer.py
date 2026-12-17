#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# (c) 2023/24 RTE
# Developed by Grupo AIA
#     marinjl@aia.es
#     omsg@aia.es
#     demiguelm@aia.es
#
import configparser
import re
from pathlib import Path
from typing import Optional

from dycov.configuration.cfg import config
from dycov.core.global_variables import (
    ELECTRIC_PERFORMANCE,
    ELECTRIC_PERFORMANCE_BESS,
    ELECTRIC_PERFORMANCE_PPM,
    ELECTRIC_PERFORMANCE_SM,
    MODEL_VALIDATION,
    MODEL_VALIDATION_BESS,
    MODEL_VALIDATION_PPM,
)
from dycov.electrical.generator_variables import generator_variables
from dycov.files import model_parameters
from dycov.files.producer_ini_file import MAGNITUDE_KEYS, RETIRED_SUFFIX
from dycov.logging import dycov_logging
from dycov.model.producer import Producer
from dycov.sanity_checks import file_checks, parameter_checks, topology_checks

_REQUIRED_PARAMETERS = ("u_nom", "q_min", "q_max", "p_max_injection")
_CONSUMPTION_PARAMETER = "p_max_consumption"


def _check_renamed_parameters(producer_config, section):
    for parameter in MAGNITUDE_KEYS:
        if producer_config.has_option(section, f"{parameter}{RETIRED_SUFFIX}"):
            raise ValueError(
                f"The parameter file declares {parameter}{RETIRED_SUFFIX}, a name DyCoV no "
                f"longer reads. Run 'dycov migrate_inputs' on the input files to rename it "
                f"to {parameter}."
            )


def _check_parameters_declared(producer_config, section, parameters):
    for parameter in parameters:
        if not producer_config.has_option(section, parameter):
            raise ValueError(f"The parameter file must specify the {parameter}")


def _has_producer_ini(name: str, directories: list[Path]) -> bool:
    """Whether one of the directories holds the INI of the producer of that name."""
    pattern = re.compile(file_checks.model_file_regex("ini", name))
    return any(
        directory.is_dir() and any(pattern.match(str(file)) for file in directory.iterdir())
        for directory in directories
    )


def _optional_float(producer_config, section: str, key: str, default: float | None = None):
    """A number the INI may leave out or leave empty, *default* then."""
    text = producer_config.get(section, key, fallback="").strip()
    return float(text) if text else default


def _check_parameters_definition(producer_config, section, needs_consumption):
    _check_renamed_parameters(producer_config, section)

    required = _REQUIRED_PARAMETERS
    if needs_consumption:
        required += (_CONSUMPTION_PARAMETER,)
    _check_parameters_declared(producer_config, section, required + ("topology",))


class ModelProducer(Producer):
    """Representation of the Producer model.

    Args
    ----
    producer_model_path: Path
        Directory to the Dynamic Model, if it is given
    producer_curves_path: Path
        Directory to the User Curves, if it is given
    verification_type: int
        0 if it is an electrical performance verification
        10 if it is a model validation
    zone1_required: bool
        Whether the model validation needs the Zone 1 model: it does when a PCS of zone 1
        is going to be validated
    reference_curves_required: bool
        Whether the tests are compared with the reference curves: a run that only keeps the
        curves of its simulations simulates without them
    """

    def __init__(
        self,
        producer_model_path: Path,
        producer_curves_path: Path,
        reference_curves_path: Path,
        verification_type: int,
        zone1_required: bool = True,
        reference_curves_required: bool = True,
    ):
        self._s_nref = config.get_float("Dynawo", "s_nref", 100.0)
        self._producer_model_path = producer_model_path
        self._producer_curves_path = producer_curves_path
        self._reference_curves_path = reference_curves_path
        self._zone = 0
        self._zone1_required = zone1_required
        self._reference_curves_required = reference_curves_required

        self._is_dynawo_model = self._producer_model_path is not None
        self._is_user_curves = self._producer_curves_path is not None
        self._has_reference_curves_path = self._reference_curves_path is not None
        self._is_field_measurements = False

        self._filename = None
        self._sim_type = None
        self._installation_category = None
        self._installation_categories = {}

        dycov_logging.get_logger("Producer").debug("Initializing Producer:")
        if self._is_dynawo_model:
            dycov_logging.get_logger("Producer").debug(f"model path: {self._producer_model_path}")
        if self._is_user_curves:
            dycov_logging.get_logger("Producer").debug(
                f"curves path: {self._producer_curves_path}"
            )
        if self._has_reference_curves_path:
            dycov_logging.get_logger("Producer").debug(
                f"reference curves path: {self._reference_curves_path}"
                if self._reference_curves_path
                else ""
            )

        if verification_type == ELECTRIC_PERFORMANCE:
            self.__set_electric_performance_type()
        elif verification_type == MODEL_VALIDATION:
            self.__set_model_validation_type()

        file_checks.check_curves_metadata(self._producer_curves_path, self._reference_curves_path)

    def __set_electric_performance_type(self):
        #  Expected input example:
        #  Dynawo
        #  ├─── Producer.dyd
        #  ├─── Producer.par
        #  └─── Producer.ini

        # By default the tool will search for the curve using a compound name:
        #               - DYDfilename.PCS.benchmark.OC
        # As a second option, it will search for the compound name:
        #               - PCS.benchmark.OC
        # This logic is only used if the user does not inform the file name specifically.
        #  Example of expected curve input:
        # ProducerCurves
        # ├── Producer
        # │   ├── CurvesFiles.ini
        # │   ├── PCS_RTE-I2.USetPointStep.AReactance.csv
        # │   ├── PCS_RTE-I2.USetPointStep.AReactance.dict
        #  ...
        # │   ├── PCS_RTE-I10.Islanding.DeltaP10DeltaQ4.csv
        # │   └── PCS_RTE-I10.Islanding.DeltaP10DeltaQ4.dict
        # └── Producer.ini

        sm_models = 0
        ppm_models = 0
        bess_models = 0
        if self.is_dynawo_model():
            self.__init_parameters()
            file_checks.check_performance_model(self._producer_model_path)
            (
                generators,
                _,
                _,
                _,
                _,
                _,
            ) = model_parameters.get_producer_values(
                self.get_producer_dyd(),
                self.get_producer_par(),
                self.__read_producer_ini(),
                self._s_nref,
            )
            parameter_checks.check_producer_params_consistency(
                generators,
                p_max_pu=self.p_max_injection_pu,
                q_max_pu=self.q_max_pu,
                q_min_pu=self.q_min_pu,
                s_nref=self._s_nref,
            )
            sm_models, ppm_models, bess_models = parameter_checks.check_generators(generators)
        else:
            file_checks.check_performance_curves(self._producer_curves_path)
            default_section = "DEFAULT"
            producer_config = self.__read_producer_ini()
            generator_type = producer_config.get(default_section, "generator_type")
            if "SM" == generator_type:
                sm_models = 1
            elif "PPM" == generator_type:
                ppm_models = 1
            elif "BESS" == generator_type:
                bess_models = 1

        if sm_models > 0:
            self._sim_type = ELECTRIC_PERFORMANCE_SM
        elif ppm_models > 0:
            self._sim_type = ELECTRIC_PERFORMANCE_PPM
        elif bess_models > 0:
            self._sim_type = ELECTRIC_PERFORMANCE_BESS
            # Its consumption tests run at the maximum power it consumes
            producer_config = self.__read_producer_ini()
            _check_renamed_parameters(producer_config, "DEFAULT")
            _check_parameters_declared(producer_config, "DEFAULT", (_CONSUMPTION_PARAMETER,))
        else:
            raise ValueError(
                "Electric performance verification does not support the modeled generator type"
            )

        # Each producer of the directory is an installation of its own, which its INI describes
        self._installation_categories = {
            name: self.__read_installation_category(zone=0, filename=name)
            for name in self.get_filenames()
        }

    def __set_model_validation_type(self):
        #  Expected input example:
        #  Dynawo
        #  ├─── Zone3
        #  │     ├─── Producer.dyd
        #  │     ├─── Producer.par
        #  │     └─── Producer.ini
        #  └─── Zone1
        #        ├─── Producer_G1.dyd
        #        ├─── Producer_G1.par
        #        ├─── Producer_G1.ini
        #        ├─── Producer_G2.dyd
        #        ├─── Producer_G2.par
        #        └─── Producer_G2.ini

        # By default the tool will search for the curve using a compound name:
        #               - DYDfilename.PCS.benchmark.OC
        # As a second option, it will search for the compound name:
        #               - PCS.benchmark.OC
        # This logic is only used if the user does not inform the file name specifically.
        #  Example of expected curve input:
        # ReferenceCurves
        # ├── Producer
        # │   ├── CurvesFiles.ini
        # │   ├── PCS_RTE-I16z3.GridVoltageDip.Qzero.csv
        # │   ├── PCS_RTE-I16z3.GridVoltageDip.Qzero.dict
        #  ...
        # │   ├── PCS_RTE-I16z3.USetPointStep.BReactance.csv
        # │   ├── PCS_RTE-I16z3.USetPointStep.BReactance.dict
        # ├── Producer_G1
        # │   ├── CurvesFiles.ini
        # │   ├── PCS_RTE-I16z1.GridVoltageStep.Drop.csv
        # │   ├── PCS_RTE-I16z1.GridVoltageStep.Drop.dict
        #  ...
        # │   ├── PCS_RTE-I16z1.ThreePhaseFault.TransientHiZTc800.csv
        # │   ├── PCS_RTE-I16z1.ThreePhaseFault.TransientHiZTc800.dict
        # └── Producer_G2
        #     ├── CurvesFiles.ini
        #     ├── PCS_RTE-I16z1.GridVoltageStep.Drop.csv
        #     ├── PCS_RTE-I16z1.GridVoltageStep.Drop.dict
        #  ...
        #     ├── PCS_RTE-I16z1.ThreePhaseFault.TransientHiZTc800.csv
        #     └── PCS_RTE-I16z1.ThreePhaseFault.TransientHiZTc800.dict

        sm_models = 0
        ppm_models = 0
        bess_models = 0
        if self.is_dynawo_model():
            sm_models, ppm_models, bess_models = self.__set_dynawo_model_validation_type()
        else:
            file_checks.check_validation_curves(
                self._producer_curves_path, self._reference_curves_path, self._zone1_required
            )
            sm_models, ppm_models, bess_models = self.__set_curves_model_validation_type()

        if sm_models > 0:
            raise ValueError("Synchronous machine models are not allowed for model validation")
        elif ppm_models > 0:
            self._sim_type = MODEL_VALIDATION_PPM
        elif bess_models > 0:
            self._sim_type = MODEL_VALIDATION_BESS
        else:
            raise ValueError("Model validation does not support the modeled generator type")

        self._installation_category = self.__read_installation_category(
            zone=3, filename=self._filename
        )

    def __read_installation_category(self, zone: int, filename: Optional[str]) -> str:
        """Reads the category of the installation, as the DTR defines it, from the INI file that
        describes the complete installation.

        Parameters
        ----------
        zone: int
            Zone whose INI file describes the installation: 3 in a model validation, whose
            Zone 1 describes a unit, and 0 in a performance verification.
        filename: Optional[str]
            Name of that INI file, without its extension; Producer when None.

        Returns
        -------
        str
            The category of the installation: A, B, C or D.
        """
        previous = self._zone, self._filename
        self._zone, self._filename = zone, filename
        try:
            producer_config = self.__read_producer_ini()
        finally:
            self._zone, self._filename = previous
        _check_parameters_definition(
            producer_config, "DEFAULT", self._sim_type == MODEL_VALIDATION_BESS
        )
        return generator_variables.get_generator_category(
            float(producer_config.get("DEFAULT", "u_nom")),
            float(producer_config.get("DEFAULT", "p_max_injection")),
            self._sim_type in (MODEL_VALIDATION_BESS, ELECTRIC_PERFORMANCE_BESS),
        )

    def __set_dynawo_model_validation_type(self):
        self._zone = 1
        generators_z1 = list()
        for self._filename in self.get_filenames(self._zone):
            self.__init_parameters()
            (
                generators,
                _,
                _,
                _,
                _,
                _,
            ) = model_parameters.get_producer_values(
                self.get_producer_dyd(),
                self.get_producer_par(),
                self.__read_producer_ini(),
                self._s_nref,
            )
            parameter_checks.check_producer_params_consistency(
                generators,
                p_max_pu=self.p_max_injection_pu,
                q_max_pu=self.q_max_pu,
                q_min_pu=self.q_min_pu,
                s_nref=self._s_nref,
            )
            generators_z1 += generators
        self._zone = 3
        file_checks.check_dynawo_model_files(self._producer_model_path / "Zone3")
        generators_z3 = list()
        for self._filename in self.get_filenames(self._zone):
            (
                generators,
                _,
                _,
                _,
                _,
                _,
            ) = model_parameters.get_producer_values(
                self.get_producer_dyd(),
                self.get_producer_par(),
                self.__read_producer_ini(),
                self._s_nref,
            )
            generators_z3 += generators
        self.__init_parameters()
        parameter_checks.check_producer_params_consistency(
            generators_z3,
            p_max_pu=self.p_max_injection_pu,
            q_max_pu=self.q_max_pu,
            q_min_pu=self.q_min_pu,
            s_nref=self._s_nref,
        )
        sm_models, ppm_models, bess_models = parameter_checks.check_generators(
            generators_z1, generators_z3
        )
        self._zone = 0

        file_checks.check_validation_model(
            self._producer_model_path,
            self._reference_curves_path,
            len(generators_z3),
            self.get_filenames(zone=3),
            self.get_filenames(zone=1),
            self._zone1_required,
            self._reference_curves_required,
        )
        return sm_models, ppm_models, bess_models

    def __set_curves_model_validation_type(self):
        generator_types = [self.__generator_type_of_zone(zone) for zone in self.__zones_to_read()]
        return (
            generator_types.count("SM"),
            generator_types.count("PPM"),
            generator_types.count("BESS"),
        )

    def __zones_to_read(self) -> list[int]:
        zone1_delivered = (self._producer_curves_path / "Zone1").is_dir()
        return [1, 3] if self._zone1_required or zone1_delivered else [3]

    def __generator_type_of_zone(self, zone: int) -> str:
        self._zone = zone
        return self.__read_producer_ini().get("DEFAULT", "generator_type")

    def __read_producer_ini(self):
        producer_ini = self.__get_model_file(
            "ini", "Producer" if self._filename is None else self._filename
        )

        producer_config = configparser.ConfigParser(inline_comment_prefixes=("#",))
        producer_config.read(producer_ini)
        return producer_config

    def __init_parameters(self):
        default_section = "DEFAULT"
        producer_config = self.__read_producer_ini()
        _check_parameters_definition(
            producer_config, default_section, self._sim_type == MODEL_VALIDATION_BESS
        )

        self.p_max_injection_pu = (
            float(producer_config.get(default_section, "p_max_injection")) / self._s_nref
        )
        self.p_max_consumption_pu = (
            _optional_float(producer_config, default_section, "p_max_consumption", 0.0)
            / self._s_nref
        )
        self.p_min_injection_pu = (
            _optional_float(producer_config, default_section, "p_min_injection", 0.0)
            / self._s_nref
        )
        self.p_min_consumption_pu = (
            _optional_float(producer_config, default_section, "p_min_consumption", 0.0)
            / self._s_nref
        )
        self.q_max_pu = float(producer_config.get(default_section, "q_max")) / self._s_nref
        self.q_min_pu = float(producer_config.get(default_section, "q_min")) / self._s_nref
        self.u_nom = float(producer_config.get(default_section, "u_nom"))
        self.topology = producer_config.get(default_section, "topology")
        self.s_nom = _optional_float(producer_config, default_section, "s_nom", self._s_nref)
        self.x_eff = _optional_float(producer_config, "GFM Parameters", "Xeff")

    def __init_model(self) -> None:
        """Initializes the Producer-dependent model."""
        # Read producer network
        (
            self.generators,
            self.group_xfmrs,
            self.aux_load,
            self.auxload_xfmr,
            self.main_xfmr,
            self.intline,
        ) = model_parameters.get_producer_values(
            self.get_producer_dyd(),
            self.get_producer_par(),
            self.__read_producer_ini(),
            self._s_nref,
        )
        self.s_nom = sum(gen.s_nom for gen in self.generators)

        # Check sanity of the producer network
        topology_checks.check_topology(
            self._zone,
            self.topology,
            self.generators,
            self.group_xfmrs,
            self.aux_load,
            self.auxload_xfmr,
            self.main_xfmr,
            self.intline,
        )
        parameter_checks.check_trafos(self.group_xfmrs)
        parameter_checks.check_auxiliary_load(self.aux_load)
        parameter_checks.check_trafo(self.auxload_xfmr)
        parameter_checks.check_trafo(self.main_xfmr)
        parameter_checks.check_internal_line(self.intline)
        parameter_checks.check_generators(self.generators)

    def __get_model_file(
        self, extension: str, filename: Optional[str], zone: Optional[int] = None
    ) -> Path:
        """The file of the producer with the given extension, named filename when one is given,
        in the directory of the zone given, or of the zone being read without one.

        Raises
        ------
        FileNotFoundError
            If that directory holds no such file, naming the file and the directory.
        """
        if zone is None:
            zone = self._zone
        if self._producer_model_path is not None:
            producer_path = self._producer_model_path
        elif self._producer_curves_path is not None:
            producer_path = self._producer_curves_path
        else:
            raise ValueError("No producer model has been defined")

        if zone == 0:
            path = producer_path
        elif zone == 1:
            path = producer_path / "Zone1"
        elif zone == 3:
            path = producer_path / "Zone3"
        pattern = re.compile(file_checks.model_file_regex(extension, filename))
        for file in path.resolve().iterdir():
            if pattern.match(str(file)):
                return path.resolve() / file
        raise FileNotFoundError(file_checks.missing_model_file(path, extension, filename))

    def get_filenames(self, zone: int = 0) -> list[str]:
        """Get the filenames of the producer model.

        Parameters
        ----------
        zone: int
            Zone to test, only applies to model validation

        Returns
        -------
        list[str]
            List of filenames.
        """
        if self._producer_model_path is not None:
            if zone == 0:
                path = self._producer_model_path
            elif zone == 1:
                path = self._producer_model_path / "Zone1"
            elif zone == 3:
                path = self._producer_model_path / "Zone3"
            if not path.is_dir():
                return []

            pattern = re.compile(file_checks.model_file_regex("dyd"))
            return sorted(
                [file.stem for file in path.resolve().iterdir() if pattern.match(str(file))]
            )

        elif self._producer_curves_path is not None:
            path = self._producer_curves_path.resolve()
            zone_directories = {"Zone1", "Zone3"}
            candidates = [
                p for p in path.iterdir() if p.name not in zone_directories and p.is_dir()
            ]
            ini_directories = {
                0: [path, path / "Zone1", path / "Zone3"],
                1: [path / "Zone1"],
                3: [path / "Zone3"],
            }
            return sorted(
                p.stem
                for p in candidates
                if self.__is_producer(p, ini_directories[0])
                and _has_producer_ini(p.stem, ini_directories[zone])
            )

        dycov_logging.get_logger("Producer").error("No producer model has been defined")
        return list()

    def __is_producer(self, directory: Path, ini_directories: list[Path]) -> bool:
        """Whether a directory of the curves is the curves of a producer, which has an INI of
        its name; one that is not, such as the results of an earlier run, is skipped."""
        if _has_producer_ini(directory.stem, ini_directories):
            return True
        dycov_logging.warn_once(
            "Producer",
            f"{directory} is skipped: it is no producer, as no {directory.stem}.ini describes it",
        )
        return False

    def set_consumption(self, consumption: bool) -> None:
        """The values of p_max_pu and p_min_pu are defined depending on the
        operating mode: injection or consumption.

        Parameters
        ----------
        consumption: bool
            If True use the maximum and minimum active power consumption.
            If False use the maximum and minimum active power injection.

        """
        if consumption:
            # The active power consumption values must be
            # sign-flipped to adhere to the tool's adopted sign convention.
            self.p_max_pu = -self.p_max_consumption_pu
            self.p_min_pu = -self.p_min_consumption_pu
        else:
            self.p_max_pu = self.p_max_injection_pu
            self.p_min_pu = self.p_min_injection_pu

    @property
    def s_nom_pu(self) -> float:
        """Nominal apparent power in per-unit of s_nref."""
        return self.s_nom / self._s_nref

    def get_element(self, id: str) -> tuple[str | None, str | None]:
        """Get element information by id

        Parameters
        ----------
        id: str
            Element Id

        Returns
        -------
        str | None
            Element id
        str | None
            Dynamic model library
        """
        for gen in self._generators:
            if id == gen.id:
                return gen.id, gen.lib

        for xmfr in self._group_xfmrs:
            if id == xmfr.id:
                return xmfr.id, xmfr.lib

        if self._main_xfmr and id == self._main_xfmr.id:
            return self._main_xfmr.id, self._main_xfmr.lib

        return None, None

    def get_producer_path(self) -> Path:
        """Get the Producer directory.

        Returns
        -------
        Path
            Producer directory
        """
        if self.is_dynawo_model():
            return self._producer_model_path
        else:
            return self._producer_curves_path

    def get_reference_path(self) -> Path:
        """Get the Reference directory.

        Returns
        -------
        Path
            Reference directory
        """
        return self._reference_curves_path

    def set_zone(self, zone: int, filename: str) -> None:
        """Set the zone to test.

        Parameters
        ----------
        zone: int
            Zone to test, only applies to model validation
        filename: str
            Name of the file to validate
        """
        dycov_logging.get_logger("Producer").debug(
            f"Setting zone to {zone} and filename to {filename}"
        )
        self._zone = zone
        self._filename = filename
        self.__init_parameters()
        parameter_checks.check_producer_params(
            self.p_max_injection_pu, self.p_max_consumption_pu, self.u_nom, self._zone
        )

        if self.is_dynawo_model():
            file_checks.validate_xml_syntax(self.get_producer_dyd())
            file_checks.validate_xml_syntax(self.get_producer_par())
            if self.get_sim_type() > MODEL_VALIDATION and self._reference_curves_required:
                file_checks.check_curves_files(
                    self._producer_model_path,
                    self._reference_curves_path / filename,
                    self.get_sim_type_str(),
                    self.get_installation_category(filename),
                )
            self.__init_model()

    def get_zone(self) -> int:
        """Get the zone to test.

        Returns
        ----------
        int
            Zone to test, only applies to model validation
        """
        return self._zone

    def is_dynawo_model(self) -> bool:
        """Check if the producer has a dynamic model.

        Returns
        -------
        bool
            True if has a dynamic model, False otherwise
        """
        return self._is_dynawo_model

    def controls_internal_node2(self) -> bool:
        """Check if the converter controls InternalNode2, the low-voltage side of its
        transformer, rather than InternalNode1.

        Returns
        -------
        bool
            Whether every generating unit of the model takes its references there, or True for
            curves supplied without a model, which do not state it
        """
        if not self.is_dynawo_model():
            return True
        return all(gen.controls_internal_node2 for gen in self.generators)

    def is_user_curves(self) -> bool:
        """Check if the producer has a curves directory.

        Returns
        -------
        bool
            True if has a curves directory, False otherwise
        """
        return self._is_user_curves

    def has_reference_curves_path(self) -> bool:
        """Check if a reference curves directory is defined.

        Returns
        -------
        bool
            True if has a reference curves directory, False otherwise
        """
        return self._has_reference_curves_path

    def get_installation_category(self, producer_name: Optional[str] = None) -> Optional[str]:
        """Gets the category of the installation, as the DTR defines it: in a performance
        verification, that of the producer named, each producer of the directory being an
        installation described by the INI of its name; in a model validation, that of the one
        installation its Zone 3 describes.

        Parameters
        ----------
        producer_name: Optional[str]
            The producer whose installation it is.

        Returns
        -------
        Optional[str]
            'A', 'B', 'C' or 'D', None for a producer the verification does not know.
        """
        return self._installation_categories.get(producer_name, self._installation_category)

    def get_category(self) -> str:
        """Gets the category of the unit, as the DTR defines it.

        Returns
        -------
        str
            Category of the unit: A, B, C or D
        """
        return generator_variables.get_generator_category(
            self.u_nom,
            self.p_max_injection_pu * self._s_nref,
            self._sim_type in (ELECTRIC_PERFORMANCE_BESS, MODEL_VALIDATION_BESS),
        )

    def get_sim_type_str(self) -> str:
        """Gets a string according to the type of validation executed.

        Returns
        -------
        str
            'performance/SM' if it is an electrical performance for a Synchronous Machine Model
            'performance/PPM' if it is an electrical performance for a Power Park Module Model
            'performance/BESS' if it is an electrical performance for a Storage Model
            'model/PPM' if it is a model validation for a Power Park Module Model
            'model/BESS' if it is a model validation for a Storage Model
        """
        if self._sim_type == ELECTRIC_PERFORMANCE_SM:
            return "performance/SM"

        elif self._sim_type == ELECTRIC_PERFORMANCE_PPM:
            return "performance/PPM"

        elif self._sim_type == ELECTRIC_PERFORMANCE_BESS:
            return "performance/BESS"

        elif self._sim_type == MODEL_VALIDATION_PPM:
            return "model/PPM"

        elif self._sim_type == MODEL_VALIDATION_BESS:
            return "model/BESS"

        return ""

    def get_sim_type(self) -> int:
        """Gets the type of validation executed.

        Returns
        -------
        int
            1 if it is an electrical performance for Synchronous Machine Model
            2 if it is an electrical performance for Power Park Module Model
            3 if it is an electrical performance for Storage Model
            11 if it is a model validation for Power Park Module Model
            12 if it is a model validation for Storage Model
        """
        return self._sim_type

    def get_producer_dyd(self) -> Path:
        """Gets the Producer DYD file.

        Returns
        -------
        Path
            Path to the Producer DYD file
        """
        return self.__get_model_file("dyd", self._filename)

    def get_producer_par(self) -> Path:
        """Gets the Producer PAR file.

        Returns
        -------
        Path
            Path to the Producer PAR file
        """
        return self.__get_model_file("par", self._filename)

    def get_producer_ini(self, zone: int, filename: str) -> Path:
        """Gets the INI file of a unit of the producer.

        Parameters
        ----------
        zone: int
            Zone of the unit
        filename: str
            Name of the files of the unit

        Returns
        -------
        Path
            Path to the INI file of the unit, None when it does not exist
        """
        try:
            return self.__get_model_file("ini", filename, zone)
        except FileNotFoundError:
            return None

    def get_producer_curves_path(self) -> Path:
        """Gets the Producer Curves Directory.

        Returns
        -------
        Path
            Path to the Producer Curves Directory
        """
        return self._producer_curves_path.resolve()

    def get_reference_curves_path(self) -> Path:
        """Gets the Reference Curves Directory.

        Returns
        -------
        Path
            Path to the Reference Curves Directory
        """
        return self._reference_curves_path.resolve()

    def set_generators(self, generators: list) -> None:
        """Sets the Producer model generators.

        Parameters
        ----------
        generators: list
            Generators obtained from producer curves or model parsing.
        """
        self._generators = generators

    def get_generators(self) -> list:
        """Gets the Producer model generators.

        Returns
        -------
        list
            Generators defined in the producer model
        """
        return self._generators

    def get_xfmrs(self) -> list:
        """Gets the Producer model transformers.

        Returns
        -------
        list
            Transformers defined in the producer model
        """
        xfmrs = self._group_xfmrs
        if self._auxload_xfmr:
            xfmrs.append(self._auxload_xfmr)
        if self._main_xfmr:
            xfmrs.append(self._main_xfmr)
        return xfmrs

    def set_is_field_measurements(self, is_field_measurements: bool) -> None:
        """Sets if the curves are field measurements.
        Parameters
        ----------
        is_field_measurements: bool
            True if the curves are field measurements, False otherwise
        """
        self._is_field_measurements = is_field_measurements

    def is_field_measurements(self) -> bool:
        """Checks if the curves are field measurements.

        Returns
        -------
        bool
            True if the curves are field measurements, False otherwise
        """
        return self._is_field_measurements
