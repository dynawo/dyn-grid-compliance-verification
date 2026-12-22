.. _configuration:

=============
Configuration
=============

DyCoV is configured via a ``config.ini`` file, written in the standard INI
format (`Python flavor <https://docs.python.org/3/library/configparser.html>`_).
The file lives in ``$HOME/.config/dycov/``, and is created the first time the
tool runs.

``--user-config <file>`` reads another configuration file on top of
``config.ini`` for one execution: its options take precedence, and those it
does not set keep the value ``config.ini`` gives them. Like ``--debug`` and
``--diagnostic``, it goes before the command or after it: ``dycov --user-config
my.ini validate ...`` and ``dycov validate ... --user-config my.ini`` are the
same. The short ``-d`` of ``--debug`` goes before the command only. A file that does not
exist or cannot be read stops the run with an error, and a value definition of
that file DyCoV cannot use is reported with its line in it.

The generated ``config.ini`` contains the most common options commented out,
each shown with its default value. To change a setting, uncomment the relevant
line and edit the value. We recommend duplicating the line first so you always
have the original default visible as a reminder.

Two profiles are kept next to it, regenerated on every run:

* ``config.ini_BASIC`` — the same curated subset of common options that the
  initial ``config.ini`` is created from.
* ``config.ini_ADVANCED`` — the full set of options, including sections that
  the basic profile does not carry at all (``[Figures]``, ``[Debug]``,
  ``[GFM]``, solver tuning in ``[Dynawo]``, among others).

To switch profiles, copy the desired file over ``config.ini``. Individual
options from the advanced profile may also be copied into ``config.ini``
directly — any option is honored there, whichever profile it comes from.

When a release carries a newer version of the configuration, the first run
rewrites ``config.ini`` from the profile it declares and keeps every setting
the file holds, including the options and sections the profile does not show.
The previous file is left beside it as ``config.ini.OLD.<n>``, and the log says
so. The log also lists, as deprecated, the options the profiles do not carry:
an option the tool no longer reads, but also those it reads all the same and
the profiles leave out, such as a selection of benchmarks or a PCS override.


The revision of the DTR
-----------------------

A verdict only means something against the revision of the DTR it was measured
with, so a run names one. The revision takes the date of the edition of the DTR
that carries it, as ``YYYYMMDD``, and not the date the article inside takes
force.

The ``[DTR]`` section holds it:

* ``current`` — the revision a run validates against. The tool gives it no
  default: set it in ``config.ini`` or in the file given with
  ``--user-config``. A run that finds none stops before doing anything, and
  lists the revisions the tool implements.
* ``available`` — the revisions the tool implements. A run whose ``current``
  is another one stops with the same list; the tool never falls back to
  another norm in silence.

To run the same producer against two revisions, give each run a file with
``--user-config`` that sets its ``current``. The curves of a test both
revisions share need no regeneration; a test one of them adds or changes, such
as those of the Fiche I16.2 of a storage installation of type C or D under the
revision 20260723, needs reference curves of its own.

The revision to use is the one in force at the date of the *Proposition
Technique et Financière* of the installation, because the specifications of
the installation were written with it.


PCS Structure
--------------

DyCoV is structured as a series of independent tests corresponding to the
*PCS I\** fiches in RTE's DTR. Each fiche is organized following this
three-level hierarchy:

* **PCS** — the top-level grouping, containing one or more Benchmarks.
* **Benchmark** — defines the invariant grid-side configuration for a type of
  event. A Benchmark becomes a concrete test once its Operating Conditions
  are specified.
* **Operating Condition (OC)** — defines the initialization and event
  parameters for a specific test instance.

Understanding this hierarchy is key to interpreting both the configuration
file and the results directory.


INI file sections
------------------

Global options
^^^^^^^^^^^^^^

Options that apply regardless of the execution mode.

Basic configuration
"""""""""""""""""""

* ``electric_performance_verification_pcs``

  Comma-separated list of PCSs to run for **Electric Performance Verification
  of synchronous machines**. Leave empty to run all applicable PCSs.

* ``electric_performance_ppm_verification_pcs``

  Comma-separated list of PCSs to run for **Electric Performance Verification
  of Power Park Modules**. Leave empty to run all applicable PCSs.

* ``electric_performance_bess_verification_pcs``

  Comma-separated list of PCSs to run for **Electric Performance Verification
  of Battery Energy Storage Systems**. Leave empty to run all applicable PCSs.

* ``model_ppm_validation_pcs``

  Comma-separated list of PCSs to run for **RMS Model Validation of Power
  Park Modules**. Leave empty to run all applicable PCSs.

* ``model_bess_validation_pcs``

  Comma-separated list of PCSs to run for **RMS Model Validation of Battery
  Energy Storage Systems**. Leave empty to run all applicable PCSs.

* ``gridforming_pcs``

  Comma-separated list of PCSs to run for **GFM envelope generation**. Leave
  empty to run all applicable PCSs.

* ``file_log_level``

  Log level for the log file, as a numeric Python logging level: ``50``
  (CRITICAL), ``40`` (ERROR), ``30`` (WARNING), ``20`` (INFO), ``10`` (DEBUG).
  Level names are not accepted; a non-numeric value is reported and the
  default (``20``) is used instead.

* ``console_log_level``

  Log level for the console output. Same accepted values as above.

* ``parallel_pcs_validation``

  When ``True`` (the default), the PCSs are validated in parallel processes,
  potentially reducing the overall validation time on multi-core systems.

* ``parallel_num_processes``

  Maximum number of parallel processes allowed (default: 4).

Advanced configuration
""""""""""""""""""""""

* ``skip_voltage_droop_adjustment``

  When ``true``, the voltage droop adjustment of the generator initialization
  is skipped and the voltage droop parameters of the producer PAR file are
  left as written (default: ``false``).


Dynawo options
^^^^^^^^^^^^^^

Options controlling the Dynawo simulation, applicable to all execution modes.

Basic configuration
"""""""""""""""""""

* ``log_level``

  How much Dynawo writes to its own log, next to the curves of every test:
  ``DEBUG``, ``INFO``, ``WARN`` (the default) or ``ERROR``. ``INFO`` adds one
  line per solver time step — megabytes per test, only useful when looking
  into the solver itself. Running DyCoV with ``--debug`` asks Dynawo for
  ``DEBUG`` whatever this says.

* ``simulation_limit``

  Simulation timeout for Dynawo, in seconds.

* ``divergence_voltage_limit``, ``divergence_power_limit``

  Dynawo may end a simulation successfully after its variables have diverged.
  A simulation whose curves of the producer reach, in absolute value, a
  voltage beyond ``divergence_voltage_limit`` (pu of Unom, default 10) or a
  power or a current beyond ``divergence_power_limit`` (pu of the nominal
  power of the installation, default 100), or a value that is not finite, is
  taken as a failed one: it is retried, and the fault searches treat it as a
  failed step. The search of the critical clearing time keeps its own test on
  the internal angles.

* ``f_nom``

  Grid nominal frequency (fNom), in Hz (default: 50.0). This must match the
  value defined in Dynawo's ``Electrical/SystemBase.mo``. If Dynawo has been
  customized, update this value accordingly. The GFM envelopes follow it too:
  the GFM PCS give the base angular frequency ``Wb`` for 50 Hz, and the tool
  scales it to this frequency.

* ``s_nref``

  System-wide S base (SnRef), in MVA (default: 100.0). Same remark as above.

Advanced configuration
""""""""""""""""""""""

* ``retry_step_divisor``, ``retry_accuracy_multiplier``,
  ``retry_add_parameters_small_network``, ``retry_solver_flip``

  A simulation that fails is retried, up to ``max_simulation_retries`` times
  (see `Debug options`_). Each retry makes one more change to the solver in
  use, keeping those made before it, except that the switch starts the other
  solver from its configured settings: it divides its minimum time step and its
  minimal acceptable step by ``retry_step_divisor`` (default 10), multiplies
  its tolerances (``absAccuracy`` and ``relAccuracy`` of IDA, ``fnormtol`` of
  SIM) by ``retry_accuracy_multiplier`` (default 10), adds the solver
  parameters for small networks unless ``retry_add_parameters_small_network``
  is ``false``, and switches to the other solver, IDA or SIM, unless
  ``retry_solver_flip`` is ``false``. The steps of the fault searches do not
  switch when ``fault_search_solver_lib`` differs from ``solver_lib``, as the
  solver of the test then simulates again a step that fails.

* ``simulation_start``

  Simulation start time, in seconds.

  .. note::
     Before changing this value, verify that all PCS events fall within the
     configured simulation window.

* ``simulation_stop``

  Simulation end time, in seconds.

  .. note::
     PCS_RTE-I7 has an event at t=30s. To ensure the final result is stable,
     use a minimum duration of 60 seconds.


Debug options
^^^^^^^^^^^^^

The ``[Debug]`` section (present only in the advanced profile) contains
switches meant for diagnosing the tool itself:

* ``show_figs_t0`` / ``show_figs_tend`` — extend the plotted time range to
  include the start / end of the simulation.
* ``plot_all_curves_in_html`` — in the HTML output, plot all available curves,
  not only the ones dictated by the PCS.
* ``disable_LP_filtering`` — disable the low-pass frequency filtering of the
  signals.
* ``max_simulation_retries`` — maximum number of retries for a failed
  simulation (default: 4). A simulation whose model Dynawo rejects, because its
  PAR lacks a parameter, a PAR or DYD cannot be read or the DYD names a model, a
  connection, a variable or a file Dynawo does not find, is not retried, and the
  search of a fault impedance stops at it.


User templates
^^^^^^^^^^^^^^

Besides ``config.ini`` and its profiles, the configuration directory holds a
``templates/`` tree (``templates/PCS/`` and ``templates/reports/``) where the
packaged PCS definitions and LaTeX report templates can be overridden or
extended. See the *Advanced PCS customization* tutorial for the workflow.

A ``PCSDescription.ini`` placed there needs to carry only the sections and keys
it changes; the rest keeps the packaged value. It is also the most specific
file DyCoV reads, so a PCS section written there wins over the same section
written in ``config.ini``.

A report template placed there replaces the packaged template of the same name,
and the one of the selected DTR revision; a template under a new name is added
to them. So does any other file of the report placed there, such as the logo
``TSO_logo.pdf``. The report of every PCS is compiled in one folder, so a file
that the pages of several PCS share under one name, such as ``commonz3.tex``, a
circuit drawing or the logo, replaces the packaged one for all of them from the
directory of any PCS of the same kind of verification and installation. When
the directories of several PCS hold different copies of it, the report takes
the one of the first PCS by name, and the log says so.

The root of ``templates/reports/`` holds the files every report uses, whatever
PCS it runs: the logo ``TSO_logo.pdf``, the placeholder ``fig_placeholder.pdf``
drawn for a figure that is missing, and the illustration of the appendix,
``step_response_characteristics.png``. A copy placed there replaces the
packaged one, and a file of the same name in the directory of a PCS replaces it
in turn. The initialization leaves none of them there: the copies of the logo
and of the placeholder that earlier releases left there are taken as yours.


Modifying the Benchmarks of a PCS
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

To restrict execution to a subset of Benchmarks within a PCS, uncomment the
``[PCS-Benchmarks]`` section and specify the desired Benchmarks as a
comma-separated list:

.. code-block::

    [PCS-Benchmarks]
    PCS_RTE-I16z1 = ThreePhaseFault,SetPointStep

If a Benchmark is removed from the list, its section in the final report will
be empty. Newly added Benchmarks will not appear in the report unless a
corresponding report template exists for them.

Modifying the Operating Conditions of a Benchmark
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

To restrict execution to a subset of Operating Conditions within a Benchmark,
uncomment the ``[PCS-OperatingConditions]`` section:

.. code-block::

    [PCS-OperatingConditions]
    PCS_RTE-I16z1.ThreePhaseFault = TransientBoltedSCR3,TransientBoltedSCR10

The same report behavior applies: removed OCs leave empty report sections,
and new ones will not appear unless a template exists.

Modifying the initial conditions of a test
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

To override the initial operating point of a specific test, create a section
named ``PCS.Benchmark.OperatingCondition.Model`` and set the desired values:

* ``pdr_P`` — initial active power flow at the connection bus
* ``pdr_Q`` — initial reactive power flow at the connection bus
* ``pdr_U`` — initial voltage at the connection bus

The connection bus is the PDR bus, or InternalNode1 for Zone 1 of the RMS
model validation (the ``pdr_`` key prefix is kept for both zones).

.. code-block::

    [PCS_RTE-I16z1.ThreePhaseFault.TransientBoltedSCR3.Model]
    pdr_P = 0.5*Pmax
    pdr_Q = 0.0
    pdr_U = Udim

    [PCS_RTE-I16z1.ThreePhaseFault.TransientBoltedSCR10.Model]
    pdr_P = 0.5*Pmax
    pdr_Q = Qmax
    pdr_U = Udim

Each quantity is written as a *value definition*: a bare number (in per-unit), a
base magnitude, or ``multiplier*BaseMagnitude`` (an optional sign is allowed,
e.g. ``-0.5*Pmax``). The base magnitudes are (all names case-sensitive):

* ``Pmax``, ``PmaxInjection``, ``PmaxConsumption`` — the installation's maximum
  active power. The three names resolve to the same value; using
  ``PmaxConsumption`` in ``pdr_P`` additionally marks the operating point as
  consumption (relevant for storage).
* ``Qmax``, ``Qmin`` — the installation's reactive power limits.
* ``Snom`` — the installation's nominal apparent power.
* ``Udim``, ``Unom`` — the dimensioning and nominal voltages.
* ``line_XPu`` — the connection-line reactance, meaningful only for keys
  resolved in a context where that line is defined (elsewhere it resolves
  to 0).

Any base magnitude is accepted in any key — the tool does not restrict, say,
voltage keys to voltage magnitudes. A definition that cannot be parsed, or
that names an unknown magnitude, ends the test that reads it as *Invalid test*,
with an error identifying the configuration file and option it was read from;
the other tests run. ``reference_step_size`` is read only when the report is
drawn, and a rejected one aborts the report of its PCS.

``Snom`` and ``Unom`` use the same base as the HTML and report figures (powers in
per-unit of :math:`S_{nom}`, voltage in per-unit of :math:`U_{nom}`), so the
initial point can be entered exactly as it is read off the plots — for example
``pdr_P = 0.8*Snom`` or ``pdr_U = 1.05*Unom``. The same value definitions (and the
same set of base magnitudes) apply to every other multiplier-based key read from
``PCSDescription.ini`` — ``setpoint_step_value``, ``reference_step_size``, the
islanding ``step_event_PPu``/``step_event_QPu``, and the TSO-load initial values.

Parameter Precedence and Restriction Rules
------------------------------------------

Some parameters are defined both in the Dynawo model (**PAR file**) and in
the **Producer.ini** file.

This overlap exists only for the following parameters:

* :math:`P_{max}`
* :math:`Q_{max}`
* :math:`Q_{min}`

These parameters represent the active and reactive power limits of the
installation at the PDR.

Precedence rule
^^^^^^^^^^^^^^^

When one of these parameters is defined in both files:

* **The value defined in Producer.ini takes precedence over the value defined in the PAR file.**


Restriction rule
^^^^^^^^^^^^^^^^

The value defined in Producer.ini must be **equal to or more restrictive**
than the value defined in the PAR file.

This means:

* :math:`P_{max}` in Producer.ini must be <= PAR value
* :math:`Q_{max}` in Producer.ini must be <= PAR value
* :math:`Q_{min}` in Producer.ini must be >= PAR value

If this condition is not satisfied, DyCoV stops execution with an error.


Interpretation
^^^^^^^^^^^^^^

* The **PAR file defines the physical limits** of the model
* **Producer.ini defines the limits used during validation**

Producer.ini may therefore **restrict** the model capabilities, but never
extend them.


Task-oriented configuration examples
--------------------------------------

Configuring KPI thresholds for validation
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Basic configuration
"""""""""""""""""""

**For voltage dip tests**

The following thresholds define the maximum permissible errors (in pu, base Sn
and In) between simulation and reference signals. Exclusion windows are applied
on transients at fault insertion (20 ms) and clearing (60 ms). For type 3 wind
turbines, broader exclusion windows may be requested, not exceeding 140 ms at
insertion or 500 ms at clearing (see IEC 61400-27-2).

When the reference signals come from simulation results:

+--------+--------------------+--------------------+--------------------+---------------------+
| window | active power       | reactive power     | active current     | reactive current    |
|        +------+------+------+------+------+------+------+------+------+------+------+-------+
|        | MXE  | ME   | MAE  | MXE  | ME   | MAE  | MXE  | ME   | MAE  | MXE  | ME   | MAE   |
+========+======+======+======+======+======+======+======+======+======+======+======+=======+
| Before | 0.05 | 0.02 | 0.03 | 0.05 | 0.02 | 0.03 | 0.05 | 0.02 | 0.03 | 0.05 | 0.02 | 0.03  |
+--------+------+------+------+------+------+------+------+------+------+------+------+-------+
| During | 0.08 | 0.05 | 0.07 | 0.08 | 0.05 | 0.07 | 0.08 | 0.05 | 0.07 | 0.08 | 0.05 | 0.07  |
+--------+------+------+------+------+------+------+------+------+------+------+------+-------+
| After  | 0.05 | 0.02 | 0.03 | 0.05 | 0.02 | 0.03 | 0.05 | 0.02 | 0.03 | 0.05 | 0.02 | 0.03  |
+--------+------+------+------+------+------+------+------+------+------+------+------+-------+

The configurable parameters follow the pattern
``thr_<signal>_<metric>_<window>``, where:

* ``<signal>`` is one of: ``P`` (active power), ``Q`` (reactive power),
  ``Ip`` (active current), ``Iq`` (reactive current)
* ``<metric>`` is one of: ``mxe``, ``me``, ``mae``
* ``<window>`` is one of: ``before``, ``during``, ``after``

For example: ``thr_P_mxe_during``, ``thr_Iq_mae_after``.

When the reference signals come from field test measurements, the permissible
thresholds are slightly relaxed:

+--------+--------------------+--------------------+--------------------+--------------------+
| window | active power       | reactive power     | active current     | reactive current   |
|        +------+------+------+------+------+------+------+------+------+------+------+------+
|        | MXE  | ME   | MAE  | MXE  | ME   | MAE  | MXE  | ME   | MAE  | MXE  | ME   | MAE  |
+========+======+======+======+======+======+======+======+======+======+======+======+======+
| Before | 0.08 | 0.04 | 0.07 | 0.08 | 0.04 | 0.07 | 0.08 | 0.04 | 0.07 | 0.08 | 0.04 | 0.07 |
+--------+------+------+------+------+------+------+------+------+------+------+------+------+
| During | 0.10 | 0.05 | 0.08 | 0.10 | 0.05 | 0.08 | 0.10 | 0.05 | 0.08 | 0.10 | 0.05 | 0.08 |
+--------+------+------+------+------+------+------+------+------+------+------+------+------+
| After  | 0.08 | 0.04 | 0.07 | 0.08 | 0.04 | 0.07 | 0.08 | 0.04 | 0.07 | 0.08 | 0.04 | 0.07 |
+--------+------+------+------+------+------+------+------+------+------+------+------+------+

The corresponding parameters follow the same naming convention but with the
``FT_`` prefix: ``thr_FT_<signal>_<metric>_<window>``. For example:
``thr_FT_P_mxe_during``, ``thr_FT_Iq_mae_after``.

**For setpoint monitoring tests**

The maximum permissible errors on the tracked quantity (in pu, base: setpoint
variation level) depend on the PCS, not on the nature of the reference
signal. For PCS I16, whatever the reference curves are, they are:

+--------+--------------------+
| window | quantity tracked   |
|        +------+------+------+
|        | MXE  | ME   | MAE  |
+========+======+======+======+
| Before | 0.05 | 0.02 | 0.03 |
+--------+------+------+------+
| During | 0.08 | 0.05 | 0.07 |
+--------+------+------+------+
| After  | 0.05 | 0.02 | 0.03 |
+--------+------+------+------+

Configurable parameters: ``thr_reftrack_<metric>_<window>``. For example:
``thr_reftrack_mxe_before``, ``thr_reftrack_mae_after``.

For PCS F16, whose reference curves are on-site measurements, they are:

+--------+--------------------+
| window | quantity tracked   |
|        +------+------+------+
|        | MXE  | ME   | MAE  |
+========+======+======+======+
| Before | 0.05 | 0.03 | 0.04 |
+--------+------+------+------+
| During | 0.10 | 0.05 | 0.07 |
+--------+------+------+------+
| After  | 0.05 | 0.03 | 0.04 |
+--------+------+------+------+

Configurable parameters: ``thr_FT_reftrack_<metric>_<window>``. A PCS
selects this family by naming it in its description,
``setpoint_tracking_thresholds = FT``; a PCS that names none uses the
``thr_reftrack_*`` family.


Configuring graph appearance in reports
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Advanced configuration
""""""""""""""""""""""

All the options in this section belong to the ``[Figures]`` section, present
only in the advanced profile.

The temporal range (xrange) of the plots is computed automatically to show
the window from the event to the point where all curves have settled, plus a
small margin before the event. The key parameters are:

* ``graph_preevent_trange_pct`` (default: 15%) — the pre-event margin, as a
  percentage of the ``[t_event, t_SS]`` window. The figure of a Grid Forming
  test simulated on the model draws the simulated curve over the same share of
  the time it shows after the event, of a second at the least.
* ``graph_postevent_trange_pct`` (default: 20%) — the post-settling margin,
  as a percentage of the same window.

The settling instant ``t_SS`` is determined by checking when signal values
no longer differ from the last value in the curve, using two tolerances:

* ``graph_rel_tol`` — relative tolerance (applied to all curve types).
* ``graph_abs_tol`` — absolute tolerance. For setpoint step tests, this is
  scaled by the step magnitude to reflect the relevant scale of the test.
  For other tests, it is applied directly.

To override the step magnitude used for a specific test (which affects the
absolute tolerance scaling), set ``reference_step_size`` in the corresponding
PCS section:

.. code-block::

   [PCS_RTE-I16z1.SetPointStep.Reactive]
   reference_step_size = 0.05*Qmax

Note that the xrange is first computed independently for each signal, and the
final range used across all figures is the *widest* one.

The **yrange** is handled per-figure. When the signal variation is large
enough, matplotlib's autorange is used. Otherwise, an explicit range is
calculated to avoid over-zooming on nearly flat curves. The threshold is
controlled by:

* ``graph_minvariation_yrange_pct`` (default: 2%) — if
  ``max(curve) - min(curve)`` is smaller than this percentage of the curve's
  midpoint value, autorange is disabled and the yrange is set explicitly using:

  * ``graph_bottom_yrange_pct`` (default: 10%) — lower margin below ``min(curve)``
  * ``graph_top_yrange_pct`` (default: 5%) — upper margin above ``max(curve)``

Setting ``graph_auto_range_yrange`` to ``True`` disables this mechanism
entirely and leaves the yrange of every figure to matplotlib's autorange.