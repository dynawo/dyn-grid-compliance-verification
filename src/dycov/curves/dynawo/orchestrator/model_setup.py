#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# (c) 2026 RTE
# Developed by Grupo AIA
# marinjl@aia.es
# omsg@aia.es
# demiguelm@aia.es
#
import cmath
import math
from pathlib import Path
from typing import Optional

from dycov.configuration.cfg import config
from dycov.core.global_variables import CASE_SEPARATOR
from dycov.curves.curves import ProducerCurves, get_cfg_oc_name
from dycov.curves.dynawo.io import crv
from dycov.curves.dynawo.io.dyd import DydFile
from dycov.curves.dynawo.io.jobs import JobsFile
from dycov.curves.dynawo.io.par import ParFile
from dycov.curves.dynawo.io.solvers import SolversFile
from dycov.curves.dynawo.io.table import TableFile
from dycov.electrical.generator_variables import generator_variables
from dycov.electrical.initialization_calcs import behind_series_impedance, init_calcs
from dycov.electrical.pimodel_parameters import line_pimodel
from dycov.files import (
    omega_file,
    pcs_parameters,
    producer_init,
    simulation_files,
    tso_file,
    value_registry,
)
from dycov.logging import dycov_logging
from dycov.model.parameters import GenParams, LoadInit, LoadParams, PdrParams, PimodelParams

_TSO_PAR = "TSOModel.par"
_TSO_DYD = "TSOModel.dyd"


def compute_rx_from_scr(scr: float, x_over_r: float = 10.0) -> tuple[float, float]:
    """
    Compute R and X, in pu of Pn, from SCR as the DTR gives them:
      X = 1 / SCR
      X / R = x_over_r
    Returns (R, X)

    Parameters
    ----------
    scr : float
        Short-circuit ratio.
    x_over_r : float, optional
        Ratio of X to R, by default 10.0.

    Returns
    -------
    tuple[float, float]
        (R, X) values corresponding to the given SCR and X/R ratio.
    """
    X = 1.0 / scr
    R = X / x_over_r if x_over_r != 0.0 else 0.0
    return R, X


def _hiz_dip(step_value) -> dict:
    """The dip a high-impedance fault search aims at, which its step gives with its sign."""
    try:
        return {"hiz_dip": abs(float(step_value))}
    except (TypeError, ValueError):
        return {}


class ModelSetup:
    """
    Calculates initial conditions and completes all Dynawo input files
    (.jobs, .par, .dyd, .crv, .solvers) for one operating condition.

    This class is purely concerned with model preparation: it reads
    configuration, performs electrical initialization calculations, and
    writes the resulting values into the working directory. It does not
    run any simulations.
    """

    def __init__(self, producer: ProducerCurves, pcs_name: str, s_nref: float):
        """
        Parameters
        ----------
        producer : ProducerCurves
            The ProducerCurves instance that owns this setup object, used to
            access producer data (generators, transformers, etc.) and the
            complete_unit_characteristics / obtain_value helpers.
        pcs_name : str
            Name of the PCS (Power Control System).
        s_nref : float
            Reference apparent power (MVA).
        """
        self._owner = producer
        self._pcs_name = pcs_name
        self._s_nref = s_nref

        # State populated during complete_model; exposed as attributes so that
        # DynawoCurves can read them after the call.
        self.tso_loads: list = []
        self.has_line: bool = False
        self.switched_line: Optional[complex] = None
        self.curves_dict: dict = {}
        self.pdr: Optional[PdrParams] = None
        self.step_value: Optional[float] = None
        self.zcc: Optional[float] = None
        self._oc_section: Optional[str] = None
        self._model_section: Optional[str] = None

        # Dynawo file handlers (re-created per operating condition)
        self._jobs_file = None
        self._par_file = None
        self._dyd_file = None
        self._table_file = None
        self._solvers_file = None

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _cfg_section(self, pcs_name: str, bm_name: str, oc_name: str, suffix: str = "") -> str:
        base = get_cfg_oc_name(pcs_name, bm_name, oc_name)
        return base + suffix if suffix else base

    # ------------------------------------------------------------------
    # Grid impedance
    # ------------------------------------------------------------------

    def _get_lines_for_initial_calcs(self, tso_lines: list) -> PimodelParams:
        """Aggregates pi-model parameters from all TSO lines."""
        if not tso_lines:
            return PimodelParams(math.inf, 0, 0)

        y_tr_sum, y_sh1_sum, y_sh2_sum = 0, 0, 0
        for line in tso_lines:
            pimodel_line = line_pimodel(line)
            y_tr_sum += pimodel_line.y_tr
            y_sh1_sum += pimodel_line.y_sh1
            y_sh2_sum += pimodel_line.y_sh2
        return PimodelParams(y_tr_sum, y_sh1_sum, y_sh2_sum)

    def _get_line(
        self,
        pcs_name: str,
        bm_name: str,
        oc_name: str,
    ) -> tuple[float, float]:
        """
        Calculates line resistance (rpu) and reactance (xpu) from configuration.

        Returns
        -------
        tuple[float, float]
            (line_rpu, line_xpu)
        """
        config_section = self._cfg_section(pcs_name, bm_name, oc_name, ".Model")
        line_rpu = 0.0
        line_xpu = 0.0
        x_grid = None
        self.has_line = False
        self.switched_line = None
        self.zcc = None
        producer = self._owner.get_producer()

        if config.has_option(config_section, "line_XPu"):
            self.has_line = True
            line_xpu_definition = config.get_value(config_section, "line_XPu")
            dycov_logging.get_logger("ModelSetup").debug(f"\tline_XPu={line_xpu_definition}")
            xpu_multiplier = 1.0
            line_xtype = line_xpu_definition
            if "*" in line_xpu_definition:
                parts = line_xpu_definition.split("*")
                xpu_multiplier = float(parts[0])
                line_xtype = parts[1]
            try:
                line_xpu = xpu_multiplier * float(line_xtype)
            except ValueError:
                line_xpu = xpu_multiplier * generator_variables.calculate_line_xpu(
                    line_xtype,
                    abs(producer.p_max_pu) * -1,
                    producer.s_nom,
                    producer.u_nom,
                    self._s_nref,
                    self._technology(),
                )
            if producer.get_zone() == 3:
                xpu_r_factor = config.get_float("GridCode", "XPu_r_factor", 0.0)
                line_rpu = line_xpu / xpu_r_factor if xpu_r_factor != 0.0 else 0.0
            else:
                line_rpu = 0.0

        elif config.has_option(config_section, "SCR"):
            self.has_line = True
            scr = config.get_float(config_section, "SCR", 0.0)
            dycov_logging.get_logger("ModelSetup").debug(f"\tSCR={scr}")
            scr_r_factor = config.get_float("GridCode", "SCR_r_factor", 0.0)
            if scr != 0:
                line_rpu, line_xpu = compute_rx_from_scr(scr, x_over_r=scr_r_factor)
                line_rpu *= self._s_nref / self._pn()
                line_xpu *= self._s_nref / self._pn()
                x_grid = 1 / scr
            self.switched_line = self._get_switched_line(
                config_section, complex(line_rpu, line_xpu), scr_r_factor
            )

        elif config.has_option(config_section, "Zcc"):
            self.has_line = True
            scc = generator_variables.get_scc(producer.u_nom)
            uc_pu = self._zcc_voltage()
            scc_pu = scc / self._s_nref
            ztanphi = config.get_float("GridCode", "Ztanphi", 1.0)
            if ztanphi < 1.0:
                ztanphi = 1.0
            if scc != 0:
                zcc = self.zcc = uc_pu**2 / scc_pu
                dycov_logging.get_logger("ModelSetup").debug(f"\tZcc={zcc}")
                line_xpu = ztanphi * zcc / math.sqrt(1 + ztanphi * ztanphi)
                line_rpu = line_xpu / ztanphi

        if self.has_line and x_grid is None:
            x_grid = line_xpu * self._pn() / self._s_nref
        self._owner.complete_unit_characteristics(
            line_xpu, x_grid, x_eff=self._fixed_x_eff(pcs_name)
        )
        return line_rpu, line_xpu

    def _fixed_x_eff(self, pcs_name: str) -> Optional[float]:
        """The effective reactance the PCS fixes, as the DTR Fiche I18 does with the one of its
        ideal converter, None when the PCS leaves it to the producer."""
        if not config.has_option(pcs_name, "Xeff") or not config.get_value(pcs_name, "Xeff"):
            return None
        return config.get_float(pcs_name, "Xeff", 0.0)

    def _get_switched_line(
        self, config_section: str, line_zpu: complex, x_over_r: float
    ) -> Optional[complex]:
        """
        The impedance of the line a test of the short-circuit ratio switches, in parallel with
        that of the grid, which brings the grid to the ``switched_SCR`` of the test while it
        is in service.

        Returns
        -------
        Optional[complex]
            The impedance (base SnRef), None when the test switches no line.
        """
        if not config.has_option(config_section, "switched_SCR"):
            return None
        switched_scr = config.get_float(config_section, "switched_SCR", 0.0)
        dycov_logging.get_logger("ModelSetup").debug(f"\tswitched_SCR={switched_scr}")
        r_pu, x_pu = compute_rx_from_scr(switched_scr, x_over_r=x_over_r)
        both_zpu = complex(r_pu, x_pu) * self._s_nref / self._pn()
        return line_zpu * both_zpu / (line_zpu - both_zpu)

    def _pn(self) -> float:
        """Pn, in MW, the base the DTR gives the short-circuit ratio of the grid in: the maximum
        active power of the unit, or its maximum at consumption in a test run at it."""
        return abs(self._owner.get_producer().p_max_pu) * self._s_nref

    def _technology(self) -> str:
        """SM, PPM or BESS: the capability specifications of the DTR give the reactances of the
        grid by technology."""
        return self._owner.get_producer().get_sim_type_str().rpartition("/")[2]

    def _zcc_voltage(self) -> float:
        """The voltage the short-circuit impedance Zcc = U²/Scc is computed with, in pu of Unom:
        Udim or Unom, as the revision of the DTR in use writes it."""
        return value_registry.resolve_value_definition(
            config.get_value("GridCode", "zcc_voltage"),
            self._owner.get_unit_characteristics(),
            origin=("GridCode", "zcc_voltage"),
        )

    def _get_fault_xpu(self, pcs_name: str, bm_name: str, oc_name: str) -> float:
        """
        Calculates the reactance of the line fault (pu) from configuration.

        A fault without ``line_XFaultPu`` is bolted. Its definition may reference
        ``XFaultPu``, the reactance the DTR gives to the impedant three-phase fault.

        Returns
        -------
        float
            line_XFaultPu
        """
        config_section = self._cfg_section(pcs_name, bm_name, oc_name, ".Model")
        if not config.has_option(config_section, "line_XFaultPu"):
            return 0.0

        fault_xpu_definition = config.get_value(config_section, "line_XFaultPu")
        dycov_logging.get_logger("ModelSetup").debug(f"\tline_XFaultPu={fault_xpu_definition}")
        producer = self._owner.get_producer()
        characteristics = {
            **self._owner.get_unit_characteristics(),
            "XFaultPu": generator_variables.calculate_fault_xpu(
                abs(producer.p_max_pu) * -1,
                producer.s_nom,
                producer.u_nom,
                self._s_nref,
                self._technology(),
            ),
        }
        return value_registry.resolve_value_definition(
            fault_xpu_definition, characteristics, origin=(config_section, "line_XFaultPu")
        )

    # ------------------------------------------------------------------
    # PDR and load parameters
    # ------------------------------------------------------------------

    def _get_pdr(
        self,
        pcs_name: str,
        bm_name: str,
        oc_name: str,
        u_dim: float,
    ) -> PdrParams:
        """
        Retrieves and calculates PDR (Point of Designate Response) parameters.

        Parameters
        ----------
        pcs_name : str
            PCS.Benchmark name.
        bm_name : str
            Benchmark name.
        oc_name : str
            Operating Condition name.
        u_dim : float
            Dimensionless voltage.

        Returns
        -------
        PdrParams
            PDR parameters (U, complex power, active power, reactive power).
        """
        config_section = self._cfg_section(pcs_name, bm_name, oc_name, ".Model")
        producer = self._owner.get_producer()

        pdr_p_cfg = config.get_value(config_section, "pdr_P")
        dycov_logging.get_logger("ModelSetup").debug(f"\tpdr_P={pdr_p_cfg}")
        pdr_q_cfg = config.get_value(config_section, "pdr_Q")
        dycov_logging.get_logger("ModelSetup").debug(f"\tpdr_Q={pdr_q_cfg}")
        pdr_u_cfg = config.get_value(config_section, "pdr_U")
        dycov_logging.get_logger("ModelSetup").debug(f"\tpdr_U={pdr_u_cfg}")

        producer.set_consumption("PmaxConsumption" in pdr_p_cfg)
        characteristics = value_registry.unit_characteristics(producer, u_dim)
        ini_pdr_p = value_registry.resolve_value_definition(
            pdr_p_cfg, characteristics, -1, (config_section, "pdr_P")
        )
        ini_pdr_q = value_registry.resolve_value_definition(
            pdr_q_cfg, characteristics, -1, (config_section, "pdr_Q")
        )
        ini_pdr_u = value_registry.resolve_value_definition(
            pdr_u_cfg, characteristics, origin=(config_section, "pdr_U")
        )
        return PdrParams(ini_pdr_u, 0.0, complex(ini_pdr_p, ini_pdr_q), ini_pdr_p, ini_pdr_q)

    def _get_tso_loads(
        self,
        pcs_name: str,
        bm_name: str,
        oc_name: str,
        u_dim: float,
    ) -> tuple[LoadParams, LoadParams]:
        """
        Retrieves the TSO-model loads aggregated by network side.

        Loads hanging directly from the PDR bus (connected to BusPDR or to the
        Measurements pseudo-model, as in the Islanding PCS) are separated from
        the loads behind the connection line, on the grid side (as in Pcs I8).

        Parameters
        ----------
        pcs_name : str
            PCS.Benchmark name.
        bm_name : str
            Benchmark name.
        oc_name : str
            Operating Condition name.
        u_dim : float
            Dimensionless voltage.

        Returns
        -------
        tuple[LoadParams, LoadParams]
            (PDR-side load, grid-side load) aggregates; None when absent.
        """
        config_section = self._cfg_section(pcs_name, bm_name, oc_name, ".Model")
        init_loads = self._complete_loads(config_section, u_dim)
        connected_to = {load.id: load.terminals[0].connected_equipment for load in self.tso_loads}
        pdr_bus_equipment = ("BusPDR", "Measurements")
        pdr_loads = [load for load in init_loads if connected_to.get(load.id) in pdr_bus_equipment]
        grid_loads = [
            load for load in init_loads if connected_to.get(load.id) not in pdr_bus_equipment
        ]
        return (
            pcs_parameters.get_grid_load(pdr_loads),
            pcs_parameters.get_grid_load(grid_loads),
        )

    def _complete_loads(
        self,
        config_section: str,
        u_dim: float,
    ) -> list:
        """
        Resolves per-load P/Q/U values from configuration or defaults.

        Parameters
        ----------
        config_section : str
            Configuration section for the model.
        u_dim : float
            Dimensionless voltage.

        Returns
        -------
        list[LoadInit]
        """
        producer = self._owner.get_producer()
        power_chars = value_registry.unit_characteristics(producer, u_dim)
        # Load voltages are normalized by u_nom afterwards, so their bases stay in kV here.
        voltage_chars = {**power_chars, "Udim": u_dim, "Unom": producer.u_nom}

        def _get_load_value(param_name: str, characteristics: dict) -> float:
            try:
                return float(param_name)
            except ValueError:
                cfg_value = config.get_value(config_section, param_name)
                dycov_logging.get_logger("ModelSetup").debug(f"\t{param_name}={cfg_value}")
                return value_registry.resolve_value_definition(
                    cfg_value, characteristics, origin=(config_section, param_name)
                )

        loads = []
        for load in self.tso_loads:
            p = _get_load_value(load.p, power_chars)
            q = _get_load_value(load.q, power_chars)
            u = _get_load_value(load.u, voltage_chars) / producer.u_nom
            uphase = _get_load_value(load.u_phase, power_chars)
            loads.append(LoadInit(load.id, "", p, q, u, uphase))
        return loads

    # ------------------------------------------------------------------
    # Voltage dip Xv parameters
    # ------------------------------------------------------------------

    def _calculate_xv(self, udip: float, zcc: float, uinf: float) -> float:
        """
        Calculates the series reactance Xv that produces a given voltage dip.

        Raises
        ------
        ValueError
            If uinf equals udip (division by zero).
        """
        if uinf == udip:
            dycov_logging.get_logger("ModelSetup").error(
                "Uinf cannot be equal to Udip to avoid division by zero."
            )
            raise ValueError("Uinf cannot be equal to Udip to avoid division by zero.")
        zv = (udip * zcc) / (uinf - udip)
        ztanphi = config.get_float("GridCode", "Ztanphi", 1.0)
        xv = (zv * ztanphi) / math.sqrt(1 + ztanphi * ztanphi)
        if xv == 0.0:
            dycov_logging.get_logger("ModelSetup").warning(
                "Xv is zero, which may indicate an issue with the calculation."
            )
            xv = 1e-3
        return xv

    def _calculate_xv_values(
        self,
        event_params: dict,
        line_xpu: float,
        line_rpu: float,
        tso_gen_u0: float,
        pcs_name: str,
        bm_name: str,
        oc_name: str,
    ) -> None:
        """
        Populates event_params with Xv entries derived from u_* config options.

        Parameters
        ----------
        event_params : dict
            Event parameters dict to update in-place.
        line_xpu : float
            Line reactance (pu).
        line_rpu : float
            Line resistance (pu).
        tso_gen_u0 : float
            RTE generator terminal voltage (pu), used as Uinf.
        pcs_name : str
            PCS.Benchmark name.
        bm_name : str
            Benchmark name.
        oc_name : str
            Operating Condition name.
        """
        zcc = math.sqrt(line_xpu * line_xpu + line_rpu * line_rpu)
        uinf = tso_gen_u0
        model_section = self._cfg_section(pcs_name, bm_name, oc_name, ".Model")
        generator_type = generator_variables.get_generator_type(self._owner.get_producer().u_nom)
        u_list_options = [
            s
            for s in config.get_options(model_section)
            if s.startswith("u_") and s.endswith(generator_type)
        ]
        for option in u_list_options:
            name_xv = f"Xv_{option[2:]}".replace(f"_{generator_type}", "")
            u_value_from_config = config.get_float(model_section, option, -999.0)
            event_params[name_xv] = self._calculate_xv(u_value_from_config, zcc, uinf)

    # ------------------------------------------------------------------
    # Event parameters
    # ------------------------------------------------------------------

    def _get_event_parameters(
        self,
        pcs_name: str,
        bm_name: str,
        oc_name: str,
        pdr: PdrParams,
    ) -> dict:
        """
        Retrieves event parameters (start time, duration, setpoint step, etc.)
        from the configuration.

        Parameters
        ----------
        pcs_name : str
            PCS.Benchmark name.
        bm_name : str
            Benchmark name.
        oc_name : str
            Operating Condition name.
        pdr : PdrParams
            PDR parameters.

        Returns
        -------
        dict
            Event parameters dictionary.
        """
        config_section = self._cfg_section(pcs_name, bm_name, oc_name, ".Event")
        producer = self._owner.get_producer()
        connect_event_to = config.get_value(config_section, "connect_event_to")
        dycov_logging.get_logger("ModelSetup").debug(f"\t{connect_event_to=}")

        pre_value = 1.0
        # The *SetpointPu ports of each Dynawo model instance are expressed in the base
        # of that instance's SNom, so the conversion factor must be per generator.
        if connect_event_to:
            if connect_event_to == "ActivePowerSetpointPu":
                pre_value = [
                    (
                        -pdr.p * self._s_nref / gen.s_nom
                        if not gen.ppc_local
                        else self._reference_operating_point(gen)[0].real
                    )
                    for gen in producer.generators
                ]
            elif connect_event_to == "ReactivePowerSetpointPu":
                pre_value = [
                    (
                        -pdr.q * self._s_nref / gen.s_nom
                        if not gen.ppc_local
                        else self._reference_operating_point(gen)[0].imag
                    )
                    for gen in producer.generators
                ]
            elif connect_event_to == "VoltageSetpointPu":
                pre_value = [
                    (pdr.u if not gen.ppc_local else self._reference_operating_point(gen)[1])
                    for gen in producer.generators
                ]

        start_time = config.get_float(config_section, "sim_t_event_start", 0.0)
        dycov_logging.get_logger("ModelSetup").debug(f"\tsim_t_event_start={start_time}")

        generator_type = generator_variables.get_generator_type(producer.u_nom)
        fault_duration_key = config.find_option(config_section, "fault_duration", generator_type)
        fault_duration = 0.0
        if fault_duration_key is not None:
            fault_duration = config.get_float(config_section, fault_duration_key, 0.0)
        dycov_logging.get_logger("ModelSetup").debug(f"\tfault_duration={fault_duration}")

        step_value = 0.0
        self.step_value = None
        if config.has_option(config_section, "setpoint_step_value"):
            step_value = self.step_value = self._owner.obtain_value(
                str(config.get_value(config_section, "setpoint_step_value")),
                origin=(config_section, "setpoint_step_value"),
            )
            if connect_event_to in ["ActivePowerSetpointPu", "ReactivePowerSetpointPu"]:
                step_value = [step_value * self._s_nref / gen.s_nom for gen in producer.generators]
        dycov_logging.get_logger("ModelSetup").debug(f"\tsetpoint_step_value={step_value}")

        return {
            "start_time": start_time,
            "duration_time": fault_duration,
            "pre_value": pre_value,
            "step_value": step_value,
            "connect_to": connect_event_to,
        }

    def conditions_ran_with(self, working_oc_dir: Path, event_params: dict) -> dict:
        """The conditions the simulation of a test ran with, once its definitions are resolved,
        named after the options of the PCS that define them.

        Parameters
        ----------
        working_oc_dir : Path
            Working directory of the test, whose files the simulation ran.
        event_params : dict
            Event parameters of the test.

        Returns
        -------
        dict
            The operating point at the bus of the test (``pdr_P``, ``pdr_Q`` in pu of SnRef,
            positive when injected, and ``pdr_U``) and the nominal voltage of that bus in kV
            (``u_nom``), the base of the voltages in pu; the definition of the grid, its
            short-circuit ratios or its short-circuit impedance ``Zcc`` in pu of SnRef; the
            impedances of the grid and of the fault, as the PAR file of the TSO model holds
            them once the fault is searched (``simulation_files.grid_impedances``); the start
            and the duration of the event; the setpoint it steps, with its step at the bus in
            pu of SnRef or of the voltage, or the dip a high-impedance fault search aims at
            (``hiz_dip``); and the events of the grid: the sizes of its steps, the one of its
            frequency in pu of the nominal frequency (``grid_frequency_step``), and the voltages
            of the stages of a dip or a swell (``u_*``).
        """
        conditions = {}
        if self.pdr is not None:
            conditions |= {"pdr_P": -self.pdr.p, "pdr_Q": -self.pdr.q, "pdr_U": self.pdr.u}
        conditions["u_nom"] = self._owner.get_producer().u_nom
        conditions |= self._grid_definition()
        conditions |= simulation_files.grid_impedances(working_oc_dir / _TSO_PAR)
        conditions["sim_t_event_start"] = event_params["start_time"]
        if event_params["duration_time"]:
            conditions["fault_duration"] = event_params["duration_time"]
        steps_grid_voltage = self._table_file is not None and self._table_file.steps_grid_voltage
        if self._oc_section and config.get_boolean(self._oc_section, "hiz_fault", False):
            conditions |= _hiz_dip(self.step_value)
        elif event_params.get("connect_to") == "NetworkFrequencyPu":
            conditions["grid_frequency_step"] = self.step_value
        elif event_params.get("connect_to") and not steps_grid_voltage:
            conditions["connect_event_to"] = event_params["connect_to"]
            if self.step_value is not None:
                conditions["setpoint_step_value"] = self.step_value
        if self._table_file is not None:
            conditions |= self._table_file.grid_events | self._table_file.voltage_profile
        return conditions

    def _grid_definition(self) -> dict:
        """The definition of the grid the test took, in the order ``_get_line`` reads them: its
        short-circuit ratio, with that of the switched line, unless the test gives the
        reactance of the line; or else its short-circuit impedance."""
        section = self._model_section
        if section is None or config.has_option(section, "line_XPu"):
            return {}
        if config.has_option(section, "SCR"):
            return {
                key: config.get_float(section, key, 0.0)
                for key in ("SCR", "switched_SCR")
                if config.has_option(section, key)
            }
        return {} if self.zcc is None else {"Zcc": self.zcc}

    def _reference_operating_point(self, gen: GenParams) -> tuple[complex, float]:
        """The power (base SNom, generator convention) and the voltage (base UNom) of a unit
        where it takes its references."""
        terminal = gen.terminals[0]
        v, s = behind_series_impedance(
            cmath.rect(terminal.u0, terminal.u_phase0),
            -complex(terminal.p0, terminal.q0) * self._s_nref / gen.s_nom,
            gen.reference_impedance,
        )
        return s, abs(v)

    def _resolve_pre_value(self, gen: GenParams, pdr: PdrParams) -> float:
        base_u = self._reference_operating_point(gen)[1] if gen.ppc_local else pdr.u
        base_q = gen.terminals[0].q0 if gen.ppc_local else pdr.q

        if not gen.use_voltage_droop:
            return base_u

        return base_u + gen.voltage_droop * base_q

    def _adjust_event_value(self, event_params: dict, pdr: PdrParams) -> None:
        """
        Adjusts event pre_value for VoltageSetpointPu when voltage droop is active.

        Parameters
        ----------
        event_params : dict
            Event parameters dict to update in-place.
        pdr : PdrParams
            PDR parameters.
        """
        if event_params["connect_to"] != "VoltageSetpointPu":
            return

        producer = self._owner.get_producer()
        pre_value = [self._resolve_pre_value(gen, pdr) for gen in producer.generators]
        dycov_logging.get_logger("ModelSetup").debug(
            f"Adjusted pre_value for VoltageSetpointPu: {pre_value}"
        )
        event_params["pre_value"] = pre_value

    def _apply_reference_event_start_time(
        self, event_params: dict, reference_event_start_time: Optional[float]
    ) -> None:
        """
        Overrides the configured event start time with the one measured in the
        reference curves, when available and different. A None value means the
        reference curves could not be imported, so the configured time is kept.

        Parameters
        ----------
        event_params : dict
            Event parameters dict to update in-place.
        reference_event_start_time : Optional[float]
            Instant of time when the event is triggered in the reference curves.
        """
        if (
            reference_event_start_time is None
            or event_params["start_time"] == reference_event_start_time
        ):
            return

        dycov_logging.get_logger("ModelSetup").warning(
            f"The simulation will use the 'sim_t_event_start' value present in the Reference "
            f"Curves ({reference_event_start_time}), instead of the value configured "
            f"({event_params['start_time']}).",
        )
        event_params["start_time"] = reference_event_start_time

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------

    def _sort_group_xfmrs_to_generators(self, producer) -> list:
        """Align each generator with the group transformer it is connected to.

        Returns
        -------
        list
            One entry per generator, in generator order: the StepUp_Xfmr the
            generator's terminal is connected to, or None when it has none.
        """
        xfmr_map = {xfmr.id: xfmr for xfmr in producer.group_xfmrs}
        # Keep a None placeholder for generators with no group transformer: the
        # index of each entry must match its generator so downstream consumers pair
        # them positionally. Filtering the None out would shift the alignment and
        # assign a generator the transformer of another.
        return [xfmr_map.get(gen.terminals[0].connected_equipment) for gen in producer.generators]

    def complete_model(
        self,
        working_oc_dir: Path,
        pcs_name: str,
        bm_name: str,
        oc_name: str,
        reference_event_start_time: float,
    ) -> tuple[bool, dict]:
        """
        Performs the full model setup pipeline for one operating condition:
        reads loads, computes PDR/line/grid-load initial conditions, resolves
        event parameters, writes all Dynawo input files, and populates
        self.curves_dict.

        Parameters
        ----------
        working_oc_dir : Path
            Temporal working path for the simulation.
        pcs_name : str
            PCS name.
        bm_name : str
            Benchmark name.
        oc_name : str
            Operating Condition name.
        reference_event_start_time : float
            Instant of time when the event is triggered in the reference curves.
            When not None and different from the configured value, it overrides the
            configured start time and a warning is emitted.

        Returns
        -------
        bool
            True if the model setup is completed successfully, False if the test is not applicable.
        dict
            Completed event parameters.
        """
        producer = self._owner.get_producer()

        dycov_logging.get_logger("ModelSetup").debug(
            f"Unom: {producer.u_nom}, "
            f"Generator type: {generator_variables.get_generator_type(producer.u_nom)}",
        )
        dycov_logging.get_logger("ModelSetup").debug(
            f"Model definition for '{get_cfg_oc_name(pcs_name, bm_name, oc_name)}':",
        )

        # Read TSO network loads
        self.tso_loads = pcs_parameters.get_pcs_load_params(
            working_oc_dir / _TSO_DYD,
            working_oc_dir / _TSO_PAR,
        )

        self._oc_section = self._cfg_section(pcs_name, bm_name, oc_name)
        self._model_section = self._oc_section + ".Model"
        self._table_file = None
        u_dim = self._owner.get_generator_u_dim()
        pdr = self.pdr = self._get_pdr(pcs_name, bm_name, oc_name, u_dim)
        line_rpu, line_xpu = self._get_line(pcs_name, bm_name, oc_name)
        fault_xpu = self._get_fault_xpu(pcs_name, bm_name, oc_name)

        tso_lines = []
        if self.has_line:
            tso_lines = pcs_parameters.get_pcs_lines_params(
                working_oc_dir / _TSO_DYD,
                working_oc_dir / _TSO_PAR,
                line_rpu,
                line_xpu,
                self.switched_line,
            )

        conn_line = self._get_lines_for_initial_calcs(tso_lines)

        sorted_group_xfmrs = self._sort_group_xfmrs_to_generators(producer)

        pdr_load, grid_load = self._get_tso_loads(pcs_name, bm_name, oc_name, u_dim)
        tso_gen = init_calcs(
            tuple(producer.generators),
            tuple(sorted_group_xfmrs),
            producer.aux_load,
            producer.auxload_xfmr,
            producer.main_xfmr,
            producer.intline,
            pdr,
            conn_line,
            grid_load,
            pdr_load,
        )

        dycov_logging.get_logger("ModelSetup").debug(
            f"Event definition for '{get_cfg_oc_name(pcs_name, bm_name, oc_name)}':",
        )
        event_params = self._get_event_parameters(pcs_name, bm_name, oc_name, pdr)
        self._apply_reference_event_start_time(event_params, reference_event_start_time)

        section = get_cfg_oc_name(pcs_name, bm_name, oc_name)
        control_mode = config.get_value(section, "setpoint_change_test_type")
        force_voltage_droop = config.get_boolean(self._pcs_name, "force_voltage_droop", False)
        is_test_applicable = producer_init.adjust_producer_init(
            working_oc_dir,
            producer.get_producer_par(),
            producer.generators,
            sorted_group_xfmrs,
            producer.aux_load,
            producer.main_xfmr,
            pdr,
            control_mode,
            force_voltage_droop,
            producer.get_zone(),
        )
        if not is_test_applicable:
            dycov_logging.get_logger("ModelSetup").debug(
                f"The selected control mode '{control_mode}' is not valid for all generators. "
                f"Please check the configuration for '{section}' and ensure that the control mode "
                f"is compatible with the generator types."
            )
            return False, event_params

        self._adjust_event_value(event_params, pdr)
        self._calculate_xv_values(
            event_params,
            line_xpu,
            line_rpu,
            tso_gen.u0,
            pcs_name,
            bm_name,
            oc_name,
        )

        # Initialize and write Dynawo file handlers
        pcs_bm_name = f"{pcs_name}{CASE_SEPARATOR}{bm_name}"
        self._jobs_file = JobsFile(self._owner, pcs_bm_name, oc_name)
        self._par_file = ParFile(self._owner, pcs_bm_name, oc_name)
        self._dyd_file = DydFile(self._owner, pcs_bm_name, oc_name)
        self._table_file = TableFile(self._owner, pcs_bm_name, oc_name)
        self._solvers_file = SolversFile(self._owner, pcs_bm_name, oc_name)

        solver = self._owner.get_solver_params()
        self._jobs_file.complete_file(
            working_oc_dir, solver.solver_id, solver.solver_lib, event_params
        )
        self._par_file.complete_file(
            working_oc_dir,
            line_rpu,
            line_xpu,
            fault_xpu,
            tso_gen,
            event_params,
            producer.u_nom,
            producer.p_max_pu * self._s_nref,
            self.switched_line,
        )
        self._dyd_file.complete_file(working_oc_dir, event_params)
        self._table_file.complete_file(working_oc_dir, tso_gen, event_params)
        self._solvers_file.complete_file(working_oc_dir)

        tso_generators = pcs_parameters.get_pcs_generators_params(
            working_oc_dir / _TSO_DYD,
            working_oc_dir / _TSO_PAR,
        )

        dycov_logging.get_logger("ModelSetup").debug("Complete omega file")
        omega_file.complete_omega(
            working_oc_dir,
            "Omega.dyd",
            "Omega.par",
            producer.generators + tso_generators,
            event_params,
        )
        tso_file.complete_setpoint(
            working_oc_dir,
            _TSO_DYD,
            _TSO_PAR,
            producer.generators,
            config.get_value(pcs_bm_name, "TSO_model"),
            event_params,
        )
        simulation_files.write_pdr_comment(
            working_oc_dir,
            producer.get_producer_par().name,
            pdr,
        )
        simulation_files.write_pdr_comment(
            working_oc_dir,
            _TSO_PAR,
            pdr,
        )

        xmfrs = producer.group_xfmrs[:]
        if producer.auxload_xfmr:
            xmfrs.append(producer.auxload_xfmr)
        if producer.main_xfmr:
            xmfrs.append(producer.main_xfmr)

        self.curves_dict = crv.create_curves_file(
            working_oc_dir,
            "TSOModel.crv",
            xmfrs,
            producer.generators,
            self.tso_loads,
            tso_generators,
            producer.get_sim_type(),
            producer.get_zone(),
            control_mode,
        )
        return True, event_params
