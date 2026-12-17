=============
Configuration
=============

DyCoV uses a layered configuration system where settings can be defined at
different levels, each overriding the one below it. Understanding this
hierarchy is key to knowing where to make changes and how they propagate
through the tool.

The configuration is written in the standard INI format
(`Python flavor <https://docs.python.org/3/library/configparser.html>`_)
and organized into six layers, in decreasing order of priority:

1. **User PCS Description** — the ``PCSDescription.ini`` the user writes under
   ``~/.config/dycov/templates/PCS/``, or delivers with the reference curves of
   a case as ``<ReferenceCurves>/<fiche>Description.ini`` (``F16Description.ini``
   for PCS F16), which takes its place for the PCS the file declares. Being the
   most specific file, it takes precedence over everything else.
2. **User Configuration** — settings provided by the user in
   ``~/.config/dycov/config.ini``.
3. **DTR Revision of the PCS** — what the selected revision of the DTR writes
   differently for the PCS, under ``src/dycov/templates/revisions/<YYYYMMDD>/PCS/``:
   the delta of its description, and the version of the fiche the revision gives
   some categories of unit, when it gives one. That version is a
   ``Type<categories>.ini`` in the directory of the delta, which patches the
   description the revision gives the PCS for the categories it names:
   ``TypeCD.ini`` of ``PCS_RTE-I16z1`` and ``PCS_RTE-I16z3`` in the revision
   ``20260723``, the Fiche I16.2 of a storage installation of type C or D,
   and ``TypeCD.ini`` of the ``PCS_RTE-I5`` of storage, which withdraws the
   fiche from those types by writing ``none`` in place of its benchmarks.
   The category is the one the DTR gives the installation, from the
   connection voltage and the maximum power at injection of the Zone 3 INI
   file of a model validation, or of the INI of each producer of a
   performance verification. The base revision has no delta, and so no
   version either.
4. :ref:`PCS Configuration <pcsconf>` — settings defined per PCS in
   ``src/dycov/templates/PCS/``. These should only be modified when a DTR
   update changes the PCS definition.
5. **DTR Revision** — the rest of what the selected revision writes
   differently, outside any PCS: the ``revision_art_*.ini`` files of its delta
   directory.
6. :ref:`Tool Configuration <toolconf>` — global defaults in
   ``src/dycov/configuration/defaultConfig.ini``. These should only be
   modified when a DTR update changes global conditions.

Each file lands in the layer of its origin, so which one wins is a matter of
precedence and never of the order in which the files happen to be read. The
version of a fiche by category is the one exception: it is part of what its
revision writes for the PCS, so it shares the layer of the delta, and the tool
reads it after the delta, which it patches.


How the layers combine
----------------------

A file in a higher layer is a **patch over** the ones below it, not a
replacement: it only has to carry the keys it changes. Reading an option walks
the layers from the top and returns the first one that defines it with a
non-empty value, so:

* A key a layer does not mention keeps the value of the layer below.
* A key a layer defines **empty** is a way of removing it: the tool treats an
  empty value as "not defined here" and keeps looking down the stack. This is
  how a PCS turns off a report figure that the defaults would otherwise draw.
* Listing the keys of a section gathers them from every layer, so a partial
  override never hides the keys it does not mention.

The three PCS layers describe one PCS at a time and are rebuilt every time the
tool prepares a PCS, so nothing read for one PCS can reach the next. The two
user layers are not: they also hold the settings given on the command line and
the overrides the tool applies at start-up, which belong to the whole run.


.. _pcsconf:

PCS Configuration
------------------

Each PCS has its own ``PCSDescription.ini`` file, located under
``src/dycov/templates/PCS/<workflow>/<technology>/<PCSName>/``. The ``gfm``
workflow has a ``BESS`` and a ``PPM`` technology too, because the DTR Fiche I18
applies to storage alone: the ``generator_type`` of the GFM producer picks the
tree, and the performance verification of a storage given its curves runs the
PCS of ``gfm/BESS`` along with those of ``performance/BESS``. This file
defines the complete structure of the PCS — its benchmarks, operating
conditions, validation tests, and report curves.

These files should only be edited by developers, and only when a DTR update
requires it. A user adapts a PCS by writing the same relative path under
``~/.config/dycov/templates/PCS/``, carrying only the sections and keys to
change; see the *Advanced PCS customization* tutorial.

The file must be named ``PCSDescription.ini``. A PCS directory that holds an
INI file under any other name is reported as an invalid PCS and skipped,
rather than loading a file whose role the tool cannot tell.


PCS structure parameters
^^^^^^^^^^^^^^^^^^^^^^^^^^

Under ``[PCS-Benchmarks]``:

* ``PCSName``
    Comma-separated list of Benchmarks that belong to the PCS.

Under ``[PCS-OperatingConditions]``:

* ``PCSName.BenchmarkName``
    Comma-separated list of Operating Conditions for the given Benchmark.


Validation tests
^^^^^^^^^^^^^^^^^

Under ``[Performance-Validations]``, define which Performance Validation tests
each Benchmark or Operating Condition must pass. Available tests:

* ``static_diff`` — static difference between the controlled quantity and the
  voltage adjustment setpoint.
* ``time_5U`` — time at which voltage stays within ±5% of its change around
  its final value.
* ``time_10U`` — time at which voltage stays within ±10% of its change around
  its final value.
* ``time_5P`` — time at which P stays within ±5% of its final value.
* ``time_10P`` — time at which P stays within ±10% of its final value.
* ``time_85U`` — time at which voltage at the PDR returns above 0.85 pu.
* ``time_clear`` — time at which the event or fault is cleared.
* ``time_cct`` — fault-clearing time threshold for rotor-angle stability onset.
* ``stabilized`` — checks whether a steady state has been reached.
* ``no_disconnection_gen`` — checks that no generator disconnection occurred.
* ``no_disconnection_load`` — checks that no load disconnection occurred.
* ``AVR_5`` — checks that the magnitude controlled by the plant-level voltage
  regulation never deviates more than 5% from its setpoint.
* ``time_10P_85U`` — time when 10P is achieved, measured from when voltage
  returns above 0.85 pu.
* ``freq_1`` — checks that frequency stays between 49 Hz and 51 Hz.
* ``freq_200`` — draws a ±200 mHz band around the nominal frequency on the
  frequency figure; nothing is checked.
* ``freq_250`` — draws a ±250 mHz band around the nominal frequency on the
  frequency figure; nothing is checked.
* ``time_10Pfloor_85U`` — time when 10P_floor is achieved after voltage
  returns above 0.85 pu.
* ``time_10Pfloor_clear`` — time when 10P_tclear is achieved after voltage
  returns above 0.85 pu.
* ``imax_reac`` — checks that when Imax is reached, reactive support is
  prioritized over active power.

Under ``[Model-Validations]``, define which Model Validation tests each
Benchmark or Operating Condition must pass. Available tests:

* ``reaction_time`` — time from setpoint step until measured value reaches
  10% of step height.
* ``rise_time`` — time between 10% and 90% of the step variation.
* ``response_time`` — time from step command until measured value first enters
  the tolerance range of the target value.
* ``settling_time`` — time from step command until measured value enters the
  tolerance range for the last time.
* ``overshoot`` — how far the response goes beyond its final steady-state
  value in the direction of the step, after the event (the undershoot of a
  downward step).
* ``ramp_time_lag`` — tracking error time.
* ``ramp_error`` — tracking error value.
* ``mean_absolute_error_power_1P`` — P and Q MAE must not exceed 1% of Pmax.
* ``mean_absolute_error_injection_1P`` — active and reactive injection MAE
  must not exceed 1% of Pmax.
* ``mean_absolute_error_voltage`` — voltage MAE.
* ``voltage_dips_active_power`` — P ME, MAE and MXE within thresholds.
* ``voltage_dips_reactive_power`` — Q ME, MAE and MXE within thresholds.
* ``voltage_dips_active_current`` — active injection ME, MAE and MXE within
  thresholds.
* ``voltage_dips_reactive_current`` — reactive injection ME, MAE and MXE
  within thresholds.
* ``setpoint_tracking_controlled_magnitude`` — ME, MAE and MXE of the
  controlled magnitude within thresholds.
* ``setpoint_tracking_active_power`` — ME, MAE and MXE of active power within
  thresholds.
* ``setpoint_tracking_reactive_power`` — ME, MAE and MXE of reactive power
  within thresholds.


Report curves
^^^^^^^^^^^^^^

Under ``[ReportCurves]``, define which figures appear in the PCS report by
listing the Benchmarks or Operating Conditions that should include each graph:

* ``fig_P`` — active power at the PDR bus.
* ``fig_Q`` — reactive power at the PDR bus.
* ``fig_Ip`` — active current at the PDR bus.
* ``fig_Iq`` — reactive current at the PDR bus.
* ``fig_Ustator`` — stator voltage magnitude (pu).
* ``fig_V`` — voltage magnitude at the PDR bus.
* ``fig_W`` — rotor speed.
* ``fig_Theta`` — generator internal angle (pu).
* ``fig_WRef`` — network frequency (Hz).
* ``fig_I`` — injected active and reactive currents.
* ``fig_Tap`` — main transformer tap ratio.
* ``fig_InternalNode1P`` and ``fig_InternalNode1Q`` — active and reactive power at
  InternalNode1, where the DTR sets the operating point of a Zone 1 test (Zone 1 only). No
  check compares them, so they need no reference curve. They always go to the HTML figures,
  and to the PDF only when the converter controls InternalNode2 (``ConverterLVControl =
  true``), since otherwise they repeat the figures of the controlled power.


PCS-level parameters
^^^^^^^^^^^^^^^^^^^^^^

Under ``[PCSName]``:

* ``report_name`` — name of the LaTeX file used for the PCS summary report.
* ``id`` — PCS identifier, used to sort the final report.
* ``zone`` — Zone 1 or Zone 3 (for RMS Model Validation only).

Under ``[PCSName.BenchmarkName]``:

* ``job_name`` — name used to populate the Dynawo JOBS file.
* ``TSO_model`` — Dynawo model name for the TSO network of the PCS.
* ``Omega_model`` — Dynawo model name for the Omega model of the PCS.

Under ``[PCSName.BenchmarkName.OCName]``:

* ``report_name`` — LaTeX file name for the Operating Condition report.
* ``reference_step_size`` — step magnitude for reference tracking tests,
  used to scale the absolute tolerance with which the figures frame the
  response (it plays no part in the compliance checks). Optional.
* ``bolted_fault`` — whether the fault test uses a bolted fault.
* ``hiz_fault`` — whether the fault test uses a Hi-Z fault.
* ``setpoint_change_test_type`` — type of setpoint affected in step tests.

Under ``[PCSName.BenchmarkName.OCName.Model]``:

* ``line_XPu`` — reactance of the line at the PDR, when the Benchmark has a
  single Operating Condition. Optional.
* ``SCR`` — Short-Circuit Ratio. Optional.
* ``line_XFaultPu`` — reactance of the fault of a three-phase fault test,
  bolted without it. Optional.
* ``pdr_P``, ``pdr_Q``, ``pdr_U`` — initial P, Q, and voltage at the PDR.

Every multiplier-based value read from ``PCSDescription.ini`` is written as a
*value definition*: a bare number (per-unit), a base magnitude, or
``multiplier*BaseMagnitude`` (an optional leading sign is allowed). This covers
``pdr_P``/``pdr_Q``/``pdr_U``, ``setpoint_step_value``, ``reference_step_size``,
the islanding ``step_event_PPu``/``step_event_QPu``, and the TSO-load initial
values. All of them resolve against a single registry
(``value_registry.unit_characteristics``) via ``resolve_value_definition``:
``Pmax``/``PmaxInjection``/``PmaxConsumption``, ``Snom`` for power; ``Qmax``,
``Qmin``; ``Udim``, ``Unom`` for voltage; and ``line_XPu`` for the connection line
reactance. Every magnitude in the registry is in the per-unit Dynawo uses for the
network — base SnRef (``s_nref``) for powers and impedances, ``Unom`` for voltages
— which is also the base used in the report figures. Two callers override
``Unom`` with the nominal voltage in kV before resolving: the report (for the
figure ranges) and the TSO-load initialization, which resolves voltages
against a kV variant of the registry and divides by ``u_nom`` afterwards.
Adding a new base magnitude
is a matter of adding an entry to that registry — no per-key parsing code changes.
(GFM keys and the ``line_XPu`` *key*, whose base is a DTR reactance-table entry,
use their own resolution and are not part of this registry.) ``line_XFaultPu``
resolves against the registry plus ``XFaultPu``, the reactance the DTR gives the
impedant three-phase fault.

A definition that cannot be resolved — empty, misspelled magnitude, or malformed
— raises a ``ValueError`` naming the offending option, the configuration file it
was read from and its line number, plus the magnitudes accepted at that point
(``Config.describe_option`` performs the lookup). Callers pass the
``(section, key)`` pair of the option as the ``origin`` argument of
``resolve_value_definition`` to enable that message.

The infinite bus table configuration also lives in this section. The tool
replaces placeholders found in the ``TableInfiniteBus.txt`` file with the
values defined here. If a value depends on the generator type, append the
type identifier to the variable name (e.g. ``u_fault_HTB1``,
``fault_duration_HTB1``).

The same placeholder substitution applies to the TSO model files
(``TSOModel.jobs``, ``TSOModel.dyd``, ``TSOModel.par``). Examples used by the
shipped models:

* ``pdr_P``, ``pdr_Q``, ``pdr_U`` — initial conditions of the islanding
  loads.
* ``step_event_PPu``, ``step_event_QPu`` — magnitude of the islanding load
  steps.
* ``line_RPu``, ``line_XPu``, ``line_XFaultPu``, ``bus_UNom``,
  ``event_start`` — grid-side parameters of the benchmark.

Under ``[PCSName.BenchmarkName.OCName.Event]``:

* ``connect_event_to`` — Dynawo model variable where the step is connected.
* ``sim_t_event_start`` — event start time (s).
* ``fault_duration`` — fault duration until line disconnection (s). When this
  depends on generator type, declare ``fault_duration_HTB1``,
  ``fault_duration_HTB2``, ``fault_duration_HTB3`` separately.
* ``setpoint_step_value`` — increment applied after the step trigger.


.. _toolconf:

Tool Configuration
-------------------

The global configuration of DyCoV lives in
``src/dycov/configuration/defaultConfig.ini``. This file should only be
modified by developers, and only when a DTR update changes the global
conditions of an implemented PCS.


Global section
^^^^^^^^^^^^^^

Logging:

* ``file_log_max_bytes`` — maximum log file size in bytes (default: 52428800 = 50 MB).
* ``file_log_level`` — log level for the log file (10=DEBUG, 20=INFO, 30=WARNING,
  40=ERROR, 50=CRITICAL).
* ``file_formatter`` — format string for log file records.
* ``console_log_level`` — log level for console output.
* ``console_formatter`` — format string for console log records.

Path configuration (these paths are relative to the package installation and
should not normally be changed):

* ``latex_templates_path`` — path to PDF templates within the package.
* ``templates_path`` — path to PCS templates within the package.
* ``lib_path`` — path to RTE models within the package.
* ``temporal_path`` — name prefix of the working directory of a run, created
  next to the output directory and moved onto it at the end.

PCS execution scope (empty means "run all"):

* ``electric_performance_verification_pcs`` — SM PCSs to run.
* ``electric_performance_ppm_verification_pcs`` — PPM PCSs to run.
* ``electric_performance_bess_verification_pcs`` — BESS PCSs to run.
* ``model_ppm_validation_pcs`` — PPM model validation PCSs to run.
* ``model_bess_validation_pcs`` — BESS model validation PCSs to run.

Parallel execution:

* ``parallel_pcs_validation`` — enable parallel execution of PCS validation
  across multiple CPU cores (default: True).
* ``parallel_num_processes`` — maximum number of parallel processes (default: 4).

HiZ fault bisection:

* ``hiz_fault_max_impedance`` — maximum impedance value for the HiZ fault bisection
  method.
* ``hiz_fault_min_impedance`` — minimum impedance value.
* ``hiz_fault_rel_tol`` — relative tolerance for bisection convergence.

Bolted fault search:

* ``bolted_fault_max_impedance`` — maximum impedance value for the bolted fault search.
* ``bolted_fault_min_impedance`` — minimum impedance value (the most severe fault, tried
  first; larger values are searched by bisection only on non-convergence).
* ``bolted_fault_rel_tol`` — relative tolerance for search convergence.
* ``bolted_fault_max_voltage_small`` / ``bolted_fault_max_voltage_large`` — maximum
  residual voltage at the PDR bus (pu) for a fault to qualify as bolted, for the
  small and large reference generators. The applicable threshold is interpolated
  linearly on the producer's SNom and clamped outside the reference range.
* ``bolted_fault_snom_small`` / ``bolted_fault_snom_large`` — SNom (MVA) of the
  small and large reference generators anchoring the interpolation.

Initialization:

* ``skip_voltage_droop_adjustment`` — when True, skips voltage droop parameter
  adjustment during initialization, leaving the PAR file unmodified.


Dynawo section
^^^^^^^^^^^^^^

* ``simulation_limit`` — maximum time (s) for the dynamic simulation. DyCoV
  stops the simulator when this limit is exceeded.
* ``divergence_voltage_limit``, ``divergence_power_limit`` — magnitudes beyond
  which a simulation has diverged, even if Dynawo ends it successfully: a
  voltage in pu of Unom (10) and a power or a current (100) in pu of the
  nominal power of the producer, the sum of its units, on the curves of the PDR
  and of the units, told apart by their variable and not by the id of the unit
  (not the ``Measurements_BUS_*`` ones, in SnRef, which the PDR curves repeat
  in the base of the producer); a value that is not finite always counts.
  ``find_divergence`` (``runtime/_curves.py``) checks them on the curves of
  every attempt of the retry strategy that Dynawo ended well, which is then
  retried as a failed one, while what Dynawo reported stays as it was; the CCT
  runs (``run_simple``) are judged on the internal angles instead.
* ``simulation_start`` — simulation start time (s). Before changing this,
  verify that all PCS events fall within the configured simulation window.
* ``simulation_stop`` — simulation end time (s). PCS I7 has an event at t=30s;
  use at least 60 seconds to ensure a stable final result.
* ``simulation_precision`` — simulator step precision.
* ``f_nom`` — grid nominal frequency (fNom) in pu. Must match Dynawo's
  ``Electrical/SystemBase.mo``. If Dynawo is customized, update this too.
* ``s_nref`` — system-wide S base (SnRef) in pu. Same note as above.

Solver selection:

* ``solver_lib`` — solver library to use: ``dynawo_SolverIDA`` (default) or
  ``dynawo_SolverSIM``.
* ``fault_search_solver_lib`` — solver of the simulations of the high-impedance and
  bolted fault searches (default ``dynawo_SolverSIM``). A step that fails is still retried, and
  the simulation of the test runs on ``solver_lib``.
* ``fault_search_time_after_clearing`` — seconds those simulations run after the fault is
  cleared, or after it starts when it is permanent (default 2), within ``simulation_stop``.

Retries of a failed simulation (``SolverRetryStrategy``, ``runtime/retry_strategy.py``), up to
``max_simulation_retries`` of ``[Debug]``. Each retry applies one more remedy to the solver in
use, keeping the ones before it, except that the switch starts the other solver from its
configured settings (``_flip_solver``):

* ``retry_step_divisor`` — divisor of the minimum time step and of the minimal acceptable step
  (default 10).
* ``retry_accuracy_multiplier`` — multiplier of the tolerances, ``absAccuracy`` and
  ``relAccuracy`` of IDA or ``fnormtol`` of SIM (default 10).
* ``retry_add_parameters_small_network`` — whether a retry adds the solver parameters for small
  networks (default true).
* ``retry_solver_flip`` — whether the last remedy switches to the other solver (default true). The
  steps of the fault searches do not switch when ``fault_search_solver_lib`` differs from
  ``solver_lib``, as the solver of the test then simulates again a step that fails.

IDA solver parameters (used when ``solver_lib`` or ``fault_search_solver_lib`` is
``dynawo_SolverIDA``):

* ``ida_order`` — integration order.
* ``ida_initStep`` — initial step size.
* ``ida_minStep`` — minimum step size.
* ``ida_maxStep`` — maximum step size.
* ``ida_absAccuracy`` — absolute accuracy.
* ``ida_relAccuracy`` — relative accuracy.
* ``ida_minimalAcceptableStep`` — minimum acceptable step.

SIM solver parameters (used when ``solver_lib`` or ``fault_search_solver_lib`` is
``dynawo_SolverSIM``):

* ``sim_hMin``, ``sim_hMax`` — minimum and maximum step sizes.
* ``sim_kReduceStep`` — step reduction factor on convergence failure.
* ``sim_maxNewtonTry`` — maximum Newton iterations per step.
* ``sim_linearSolverName`` — linear solver (default: KLU).
* ``sim_fnormtol`` — function norm tolerance.
* ``sim_minimalAcceptableStep`` — minimum acceptable step.

Transition smoothing (for table-based step changes):

* ``transition_enabled`` — enable smoothing of step transitions.
* ``transition_points`` — number of interpolation points around the event.
* ``transition_half_width`` — half-width of the smoothing window (s).


GridCode section
^^^^^^^^^^^^^^^^

Signal processing parameters:

* ``t_com`` — common sampling interval (s). Must satisfy
  ``t_com < 1 / (2 * cutoff)``.
* ``cutoff`` — low-pass filter cut-off frequency (Hz).
* ``t_integrator_tol`` — numerical tolerance for event timing (accounts for
  the fact that Dynawo's integrator may place events slightly off the
  configured time).
* ``t_windowLPF_excl_start``, ``t_windowLPF_excl_end`` — exclusion windows
  at the boundaries of each filtered window, to mitigate LP filtering
  boundary artifacts.
* ``t_faultLPF_excl`` — exclusion window at fault insertion (LP filter
  artifact mitigation).
* ``t_faultQS_excl`` — exclusion window at fault insertion for quasi-static
  transients. Current RTE PCS I16 specifies 20 ms; must not exceed 140 ms
  (IEC 61400-27-2).
* ``t_clearQS_excl`` — exclusion window at fault clearing. Current PCS I16
  specifies 60 ms; must not exceed 500 ms (IEC 61400-27-2).
* ``disable_window_filtering`` — disable windowed signal filtering (filter
  applied to the whole signal instead).
* ``thr_ss_tol`` — numerical tolerance (% of value) for steady-state
  detection. A signal is in steady state when it enters this band and stays
  inside it until the end of the simulation; the band never narrows below
  ``thr_ss_tol`` of the nominal 1 pu magnitude.

Step-response time characteristic thresholds:

* ``thr_reaction_time`` — maximum deviation of the reaction time from the
  reference one, relative to it. ``none`` withdraws the criterion, as the
  revisions of the DTR from 20251013 on do: the deviation is then reported without
  a verdict.
* ``thr_rise_time`` — maximum deviation of the rise time, relative to the
  reference one.
* ``thr_settling_time`` — maximum deviation of the settling time, relative to
  the reference one.
* ``thr_overshoot`` — maximum deviation of the overshoot, relative to the
  reference one.
* ``thr_ramp_time_lag`` — maximum allowed ME on ramp time lag.
* ``thr_ramp_error`` — maximum allowed MXE on ramp error.
* ``thr_final_ss_mae`` — maximum allowed MAE between simulation and reference
  in steady state after the event.

Impedance calculation factors:

* ``XPu_r_factor`` — factor to calculate RPu from XPu (Zone 3 model validation).
* ``SCR_r_factor`` — factor to calculate Rcc from Xcc.
* ``fault_r_factor`` — factor to calculate Rv from Xv.
* ``Ztanphi`` — factor to derive Xcc and Rcc from Zcc.
* ``zcc_voltage`` — voltage of the short-circuit impedance of the dips and
  swells, :math:`Z_{cc} = U^2 / S_{cc}`, as a value definition: ``Udim``, the
  Uc of article 8.3.3 v3.3 and v3.4, or ``Unom``, the Un the revisions
  ``20251013`` and ``20260723`` write.

Signal error thresholds (simulation reference):
    For each signal ``<s>`` in {``P``, ``Q``, ``Ip``, ``Iq``} and each metric
    ``<m>`` in {``mxe``, ``me``, ``mae``}, there is a parameter
    ``thr_<s>_<m>_<w>`` for each window ``<w>`` in {``before``, ``during``,
    ``after``}. For example: ``thr_P_mxe_during``, ``thr_Iq_mae_after``.

Signal error thresholds (field test reference):
    Same structure as above, with the ``FT_`` prefix:
    ``thr_FT_<s>_<m>_<w>``. For example: ``thr_FT_P_mxe_during``.

Setpoint tracking thresholds:
    ``thr_reftrack_<m>_<w>`` for each metric and window.
    For example: ``thr_reftrack_mxe_before``.

Grid connection parameters by generator type (HTB1, HTB2, HTB3):

* ``HTB1_Udims``, ``HTB2_Udims``, ``HTB3_Udims`` — allowed nominal voltages.
* ``HTB1_External_Udims``, ``HTB2_External_Udims``, ``HTB3_External_Udims``
  — allowed external nominal voltages.
* ``HTBx_reactance_a``, ``HTBx_reactance_b_low``, ``HTBx_reactance_b_high``
  — reactance table parameters:

  .. list-table::
     :header-rows: 1

     * - Generator type
       - a
       - b
     * - HTB1
       - 0.05
       - Pmax < 50 MW: 0.2 / Pmax >= 50 MW: 0.3
     * - HTB2
       - 0.05
       - Pmax < 250 MW: 0.3 / Pmax >= 250 MW: 0.54
     * - HTB3
       - 0.05
       - Pmax < 800 MW: 0.54 / Pmax >= 800 MW: 0.6

* ``HTB1_p_max``, ``HTB2_p_max``, ``HTB3_p_max`` — active power limit for
  reactance calculation.
* ``HTBx_reactance_b`` — ``b`` in more than two steps, one value more than
  the powers ``HTBx_p_max`` then lists between them; it wins over
  ``_b_low`` and ``_b_high``. A PPM at HTB1 takes four in the base revision,
  0.2, 0.3, 0.54 and 0.6, split at 50, 250 and 800 MW.
* The reactances and their power limits may be given for one technology: a
  key with the suffix ``_SM``, ``_PPM`` or ``_BESS`` wins over the plain one.
  The revisions ``20251013`` and ``20260723`` write them for a PPM and a
  storage unit at HTB1: a PPM takes 0.3, 0.54 and 0.6, split at 250 and
  800 MW, and a storage unit 0.3 for any power.
* ``HTB1_Scc``, ``HTB2_Scc``, ``HTB3_Scc`` — reference short-circuit power
  (MVA) by generator type (400, 1500, 7000 MVA respectively).
* ``Udim_63kV``, ``Udim_66kV``, ``Udim_90kV``, ``Udim_132kV``,
  ``Udim_150kV``, ``Udim_225kV``, ``Udim_400kV`` — nominal voltage for each
  voltage level.


GFM section
^^^^^^^^^^^^

* ``SCRmin``, ``SCRmed``, ``SCRmax`` — the short-circuit ratios of the DTR
  Fiche I18 (2, 10 and 20), which the GFM PCS name in their ``SCR`` keys.

The checks the performance verification of a storage applies to the curves of
its Grid Forming tests (``PCS_RTE-I18z1``):

* ``steady_state_duration`` — time (s) the unit must stay inside the final
  band of the envelope at the end of curves that stop before the end of the
  envelope, after the event, for them to show its steady state (1 s). The
  curves are checked unfiltered: the Fiche I18 sets no filter.
* ``envelope_tolerance`` — tolerance (pu) with which a curve is still inside
  its envelope; it also absorbs the narrowing of the envelopes in their first
  20 ms.
* ``thr_damping_ratio`` — minimum damping ratio of the oscillations of the
  active and reactive currents (0.40).
* ``damping_f_min``, ``damping_f_max`` — band (Hz) of the oscillations whose
  damping is checked.
* ``damping_event_delay``, ``damping_time_step`` — the Matrix Pencil estimate:
  the unfiltered curve is read from 5 ms after the event and sampled every
  5 ms.
* ``damping_rank_tolerance``, ``damping_rank_gap`` — the poles of the fit: those
  of the largest singular values of the pencil, down to the last one above
  1e-4 times the largest that is 10 times the next one, and past it while the
  next drop is steeper, so that noise, the rounding of the values or the kink
  of a curve that ramps up to a limit give none.


CurvesVariables section
^^^^^^^^^^^^^^^^^^^^^^^^

Defines which Dynawo output curves are needed for each workflow:

* ``SM`` — curves for Performance Validation of synchronous machines.
* ``PPM`` — curves for Performance Validation of power park modules.
* ``ModelValidationZ3`` — curves for Zone 3 Model Validation.
* ``ModelValidationZ1`` — curves for Zone 1 Model Validation.


Debug section
^^^^^^^^^^^^^

These parameters are useful during development and debugging:

* ``show_figs_t0`` — extend the time range to include t0 in plots.
* ``show_figs_tend`` — extend the time range to include tend in plots.
* ``plot_all_curves_in_html`` — include all available curves in the HTML
  output, not just those specified by the PCS.
* ``disable_LP_filtering`` — disable low-pass filtering of signals entirely.
* ``max_simulation_retries`` — maximum number of retries for a failed
  simulation (default: 4, covering: base line, reduced step, increased
  precision, small networks, solver switch). These errors in the inputs of a
  model are not retried, as no solver setting settles them, and they end the
  search of a fault impedance: one the PAR and DYD readers, the compiler or the
  parameters of a model raise, a parameter a model does not find in its PAR, a
  variable a connection names that the model lacks and a file the inputs name
  that does not exist (``rejects_inputs``). Any other error is retried, a
  connection the DYD leaves out among them.